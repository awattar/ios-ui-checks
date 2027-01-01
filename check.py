#!/usr/bin/env python3
"""Run a trusted iOS UI-test scheme locally and compare named XCTest captures."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

TOOLS = Path(__file__).resolve().parent / "Tools"
NAME = r"[a-z][a-z0-9-]{0,63}"
TOKEN = r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,95}"
LIMIT = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def checked_path(root, relative):
    """Use only non-symlink descendants. Callers must control the workspace."""
    relative = Path(relative)
    require(relative.parts and not relative.is_absolute() and ".." not in relative.parts,
            "Expected a path inside the workspace")
    path = root
    for part in relative.parts:
        path = path / part
        require(not path.is_symlink(), "Symlinks are not allowed in input or output paths")
    return path


def settings(path):
    require(path.is_file() and path.stat().st_size <= 1024 * 1024, "Expected a small configuration file")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)
    require(isinstance(data, dict) and set(data) == {"project", "scheme", "target", "cases"}, "Unexpected configuration keys")
    project = checked_path(path.parent, data["project"])
    require(project.suffix == ".xcodeproj" and project.is_dir(), "Expected an Xcode project")
    for key in ["scheme", "target"]:
        require(re.fullmatch(TOKEN, data[key]), "Invalid scheme or target")
    require(isinstance(data["cases"], dict) and data["cases"], "Missing test cases")
    names = {}
    for method, captures in data["cases"].items():
        require(re.fullmatch(r"[a-zA-Z_]\w*/test\w+", method, re.ASCII), "Invalid test selector")
        require(isinstance(captures, list) and captures, "Each test needs a capture")
        for name in captures:
            require(re.fullmatch(NAME, name) and name not in names, "Invalid or duplicate capture name")
            names[name] = method
    return project, data["scheme"], data["target"], names


def select_devices(inventory, requested, version):
    phones = []
    for key, entries in inventory["devices"].items():
        match = re.fullmatch(r"com\.apple\.CoreSimulator\.SimRuntime\.iOS-(\d+(?:-\d+)+)", key)
        if not match:
            continue
        os_version = match[1].replace("-", ".")
        if version and version != os_version:
            continue
        for phone in entries:
            if "iPhone" not in phone["deviceTypeIdentifier"] or not phone.get("isAvailable", True):
                continue
            phones.append((phone["name"], str(uuid.UUID(phone["udid"])).upper(), os_version))
    selected = {}
    for label in requested:
        matches = [p for p in phones if label in p[:2]]
        require(len(matches) == 1, f"Expected one available iPhone for {label!r}. Use a UDID or --os.")
        name, device, runtime = matches[0]
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _().-]{0,95}", name), "Use a simple alphanumeric simulator name")
        key = f"iOS-{runtime}/{name.replace(' ', '-')}"
        require(key.casefold() not in {k.casefold() for k in selected}, "Duplicate simulator output directory")
        selected[key] = device
    require(selected, "Select a simulator")
    return selected


def export_captures(export, captures, device, expected):
    manifest = checked_path(export, "manifest.json")
    require(manifest.is_file() and manifest.stat().st_size <= LIMIT, "Missing or oversized manifest")
    result = {}
    for test in json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs):
        for item in test["attachments"]:
            label = item["suggestedHumanReadableName"]
            if not label.startswith("check-"):
                continue
            match = re.fullmatch(r"check-(" + NAME + r")(?:_[a-zA-Z0-9_-]+)?\.png", label)
            require(match is not None, "Malformed screenshot attachment")
            name = match[1]
            require(name in expected and name not in result, f"Unexpected or duplicate screenshot {name}")
            require(item["deviceId"].upper() == device, f"Wrong simulator for {name}")
            require(test["testIdentifier"].removesuffix("()") == expected[name],
                    f"Wrong test for {name}")
            source = item["exportedFileName"]
            require(re.fullmatch(r"[A-Za-z0-9_-]+\.png", source), "Unsafe attachment path")
            image = checked_path(export, source)
            require(image.is_file() and 0 < image.stat().st_size <= LIMIT, "Missing or oversized screenshot")
            result[name] = image
    require(result.keys() == expected.keys(), f"Missing screenshots {sorted(set(expected) - set(result))}")
    captures.mkdir(parents=True)
    for name, image in result.items():
        shutil.copyfile(image, captures / (name + ".png"))


def run_tests(work, root, project, scheme, target, expected, devices):
    build = work / "DerivedData"
    selectors = [f"-only-testing:{target}/{method}" for method in sorted(set(expected.values()))]
    destination = "platform=iOS Simulator,id="
    command = ["xcodebuild", "build-for-testing", "-project", project, "-scheme", scheme,
               "-configuration", "Debug", "-derivedDataPath", build, "-quiet",
               "-destination", destination + next(iter(devices.values())), "ONLY_ACTIVE_ARCH=YES"]
    subprocess.run(command, cwd=root, check=True)
    plans = list((build / "Build/Products").glob("*.xctestrun"))
    require(len(plans) == 1 and not plans[0].is_symlink(), "Expected one test plan in a fresh build")
    for key, device in devices.items():
        print(f"Testing {key}", flush=True)
        folder = work / key
        folder.mkdir(parents=True)
        bundle = folder / "Run.xcresult"
        with (folder / "test.log").open("w") as log:
            subprocess.run(["xcodebuild", "test-without-building", "-xctestrun", plans[0],
                            "-destination", destination + device, "-parallel-testing-enabled", "NO",
                            "-resultBundlePath", bundle, *selectors], cwd=root,
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        export = folder / "export"
        subprocess.run(["xcrun", "xcresulttool", "export", "attachments", "--path", bundle,
                        "--output-path", export], check=True, stdout=subprocess.DEVNULL)
        export_captures(export, folder / "captures", device, expected)


def compare(work, root, scheme, devices, names, args):
    comparator = work / "compare"
    subprocess.run(["xcrun", "swiftc", "-O", "-module-cache-path", work / "Modules",
                    TOOLS / "Compare.swift", "-o", comparator], check=True)
    updates = []
    failed = []
    for key in devices:
        folder = checked_path(root, Path("References") / scheme / key)
        for name in sorted(names):
            actual = checked_path(work, Path(key) / "captures" / (name + ".png"))
            ref = checked_path(folder, name + ".png")
            if args.record:
                require(not ref.exists() or ref.is_file(), "Invalid reference file")
                subprocess.run([comparator, actual], check=True)
                updates.append((actual, ref))
            elif not ref.is_file():
                failed.append(f"Missing reference {key}/{name}")
            else:
                result = subprocess.run([comparator, ref, actual, str(args.tolerance),
                                         str(args.max_fraction)], text=True, stdout=subprocess.PIPE)
                if result.returncode:
                    failed.append(f"{key}/{name} {result.stdout.strip() or 'comparison failed'}")
    require(not failed, "\n".join(failed))
    # Write only after every requested test and PNG validation passed.
    for actual, ref in updates:
        ref.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=ref.parent, delete=False) as tmp:
            with actual.open("rb") as src:
                shutil.copyfileobj(src, tmp)
        os.replace(tmp.name, ref)
    print("Recorded" if args.record else "Matched", len(devices) * len(names), "screenshots")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("checks.json"))
    parser.add_argument("--device", required=True, action="append", help="iPhone name or UDID, repeatable")
    parser.add_argument("--os", help="Installed iOS runtime, e.g. 18.5")
    parser.add_argument("--record", action="store_true", help="Replace named references after all checks pass")
    parser.add_argument("--tolerance", type=int, default=8, help="Maximum per-channel delta, 0 to 254")
    parser.add_argument("--max-fraction", type=float, default=0.0001, help="Allowed fraction of changed pixels")
    args = parser.parse_args()
    # Do not forward unrelated shell credentials to build and test subprocesses.
    keep = {"PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "DEVELOPER_DIR",
            "TMPDIR", "__CF_USER_TEXT_ENCODING", "SHELL", "XCODE_SELECT_DEVELOPER_DIR"}
    for key in set(os.environ) - keep:
        del os.environ[key]
    require(0 <= args.tolerance < 255 and 0 <= args.max_fraction < 1, "Invalid comparison thresholds")
    require(not args.config.is_symlink(), "Specify a regular configuration file")
    path = args.config.resolve(strict=True)
    root = path.parent
    project, scheme, target, names = settings(path)
    inventory = json.loads(subprocess.check_output(["xcrun", "simctl", "list", "devices", "available", "-j"]))
    devices = select_devices(inventory, args.device, args.os)
    artifacts = checked_path(root, ".ui-checks")
    artifacts.mkdir(exist_ok=True, mode=0o700)
    work = Path(tempfile.mkdtemp(dir=artifacts, prefix="run-"))
    print(f"Local results in {work}", flush=True)
    run_tests(work, root, project, scheme, target, names, devices)
    compare(work, root, scheme, devices, names, args)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"UI checks failed: {error}")
