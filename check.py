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


def run_tool(command, **options):
    # Keep shell credentials out of build phases and close stdin for unattended runs.
    keep = {"PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "DEVELOPER_DIR",
            "TMPDIR", "__CF_USER_TEXT_ENCODING", "SHELL", "XCODE_SELECT_DEVELOPER_DIR"}
    env = {key: value for key, value in os.environ.items() if key in keep}
    return subprocess.run(command, env=env, stdin=subprocess.DEVNULL, **options)


def logged(command, root, report, phase, log):
    report.update(phase=phase, log=str(log.relative_to(root)))
    with log.open("a") as out:
        run_tool(command, cwd=root, stdout=out, stderr=subprocess.STDOUT, check=True)


def run_tests(work, root, project, scheme, target, expected, devices, report, quiet):
    build = work / "DerivedData"
    selectors = [f"-only-testing:{target}/{method}" for method in sorted(set(expected.values()))]
    destination = "platform=iOS Simulator,id="
    command = ["xcodebuild", "build-for-testing", "-project", project, "-scheme", scheme,
               "-configuration", "Debug", "-derivedDataPath", build, "-quiet",
               "-destination", destination + next(iter(devices.values())), "ONLY_ACTIVE_ARCH=YES"]
    logged(command, root, report, "build", work / "build.log")
    plans = list((build / "Build/Products").glob("*.xctestrun"))
    require(len(plans) == 1 and not plans[0].is_symlink(), "Expected one test plan in a fresh build")
    for key, device in devices.items():
        report["device"] = key
        if not quiet:
            print(f"Testing {key}", flush=True)
        folder = work / key
        folder.mkdir(parents=True)
        bundle = folder / "Run.xcresult"
        logged(["xcodebuild", "test-without-building", "-xctestrun", plans[0],
                "-destination", destination + device, "-parallel-testing-enabled", "NO",
                "-resultBundlePath", bundle, *selectors], root, report, "test", folder / "test.log")
        export = folder / "export"
        logged(["xcrun", "xcresulttool", "export", "attachments", "--path", bundle,
                "--output-path", export], root, report, "export", folder / "export.log")
        export_captures(export, folder / "captures", device, expected)
    report.pop("device", None)


def plan(root, scheme, devices, names):
    for key in devices:
        folder = checked_path(root, Path("References") / scheme / key)
        for name in sorted(names):
            ref = checked_path(folder, name + ".png")
            require(not ref.exists() or ref.is_file(), "Invalid reference file")
            yield dict(device=key, test=names[name], name=name, status="pending",
                       reference=str(ref.relative_to(root)), reference_exists=ref.is_file())


def compare(work, root, report, args):
    comparator = work / "compare"
    log = work / "compare.log"
    logged(["xcrun", "swiftc", "-O", "-module-cache-path", work / "Modules",
            TOOLS / "Compare.swift", "-o", comparator], root, report, "compile", log)
    updates = []
    failed = []
    report["phase"] = "compare"
    for item in report["results"]:
        key, name = item["device"], item["name"]
        actual = checked_path(work, Path(key) / "captures" / (name + ".png"))
        item["actual"] = str(actual.relative_to(root))
        ref = checked_path(root, item["reference"])
        if args.record or args.capture_only:
            item["status"] = "validating"
            logged([comparator, actual], root, report, "validate", log)
            item["status"] = "captured"
            if args.record:
                updates.append((actual, ref, item))
        elif not ref.is_file():
            item["status"] = "missing_reference"
            failed.append(f"Missing reference {key}/{name}")
        else:
            with log.open("a") as out:
                result = run_tool([comparator, ref, actual, str(args.tolerance), str(args.max_fraction)],
                                  text=True, stdout=subprocess.PIPE, stderr=out)
            if result.returncode not in (0, 1):
                item["status"] = "comparison_error"
                raise ValueError(f"Could not compare {key}/{name}")
            item["status"] = "different" if result.returncode else "matched"
            if result.returncode:
                item["detail"] = result.stdout.strip()
                failed.append(f"{key}/{name} {item['detail']}")
    if failed:
        report["status"] = "failed"
        if not args.json:
            print("\n".join(failed), file=sys.stderr)
        return 1
    # Write only after every requested test and PNG validation passed.
    if updates:
        report["phase"] = "record"
    for actual, ref, item in updates:
        ref.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=ref.parent, delete=False) as tmp:
            with actual.open("rb") as src:
                shutil.copyfileobj(src, tmp)
        os.replace(tmp.name, ref)
        item["status"] = "recorded"
    report["status"] = "recorded" if args.record else "captured" if args.capture_only else "passed"
    if not args.json:
        print("Recorded" if args.record else "Captured" if args.capture_only else "Matched",
              len(report["results"]), "screenshots")
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def execute(argv, report):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--config", type=Path, default=Path("checks.json"))
    parser.add_argument("--device", required=True, action="append", help="iPhone name or UDID, repeatable")
    parser.add_argument("--os", help="Installed iOS runtime, e.g. 18.5")
    parser.add_argument("--test", action="append", help="Configured Class/testMethod, repeatable")
    parser.add_argument("--json", action="store_true", help="Emit one versioned result on stdout")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--plan", action="store_true", help="List checks and reference availability without building")
    modes.add_argument("--capture-only", action="store_true", help="Run and validate captures without comparing or recording")
    modes.add_argument("--record", action="store_true", help="Replace named references after all checks pass")
    parser.add_argument("--tolerance", type=int, default=8, help="Maximum per-channel delta, 0 to 254")
    parser.add_argument("--max-fraction", type=float, default=0.0001, help="Allowed fraction of changed pixels")
    args = parser.parse_args(argv)
    require(0 <= args.tolerance < 255 and 0 <= args.max_fraction < 1, "Invalid comparison thresholds")
    report.update(mode="plan" if args.plan else "capture" if args.capture_only else "record" if args.record else "compare",
                  phase="config")
    require(not args.config.is_symlink(), "Specify a regular configuration file")
    path = args.config.resolve(strict=True)
    root = path.parent
    project, scheme, target, names = settings(path)
    if args.test:
        require(set(args.test) <= set(names.values()), "Choose an exact test method from the configuration")
        names = {name: test for name, test in names.items() if test in args.test}
    report["phase"] = "devices"
    inventory = run_tool(["xcrun", "simctl", "list", "devices", "available", "-j"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    devices = select_devices(json.loads(inventory.stdout), args.device, args.os)
    report["phase"] = "plan"
    report["results"] = list(plan(root, scheme, devices, names))
    if args.plan:
        report["status"] = "planned"
        if not args.json:
            for item in report["results"]:
                state = "present" if item["reference_exists"] else "missing"
                print(item["test"], item["reference"], state)
        return 0
    report["phase"] = "workspace"
    artifacts = checked_path(root, ".ui-checks")
    artifacts.mkdir(exist_ok=True, mode=0o700)
    work = Path(tempfile.mkdtemp(dir=artifacts, prefix="run-"))
    report["run"] = str(work.relative_to(root))
    if not args.json:
        print(f"Local results in {work}", flush=True)
    run_tests(work, root, project, scheme, target, names, devices, report, args.json)
    return compare(work, root, report, args)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    report = dict(version=1, phase="arguments", status="error", results=[])
    try:
        code = execute(argv, report)
        report.pop("log", None)
        report["phase"] = "complete"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
            subprocess.CalledProcessError) as error:
        # Keep raw tool output, device identifiers, absolute paths and invalid input out of JSON.
        code = 2
        report["error"] = type(error).__name__
        if "--json" not in argv:
            print(f"UI checks failed during {report['phase']}: {error}", file=sys.stderr)
            if "log" in report:
                print("Local log:", report["log"], file=sys.stderr)
    if "--json" in argv:
        print(json.dumps(report, sort_keys=True))
    return code


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
