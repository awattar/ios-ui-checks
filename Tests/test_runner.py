from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

import check


class RunnerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = self.root / "Book.xcodeproj"
        self.project.mkdir()
        self.config = self.root / "checks.json"
        self.options = dict(project=self.project.name, scheme="Book", target="UITests",
                            cases={"BookTests/testOpen": ["open"]})
        self.device = str(uuid.uuid4()).upper()
        self.key = "iOS-20.1/iPhone"
        self.inventory = {"devices": {"com.apple.CoreSimulator.SimRuntime.iOS-20-1": [
            dict(name="iPhone", deviceTypeIdentifier="iPhone", udid=self.device)
        ]}}
        self.image = self.root / "result.png"
        self.image.write_bytes(b"fixture")
        self.test = {"testIdentifier": "BookTests/testOpen()", "attachments": [
            dict(suggestedHumanReadableName="check-open_0_ABC.png",
                 deviceId=self.device, exportedFileName=self.image.name)
        ]}

    def settings(self, **changes):
        self.config.write_text(json.dumps({**self.options, **changes}))
        return check.settings(self.config)

    def test_reads_expected_captures(self):
        self.assertEqual(self.settings(), (self.project, "Book", "UITests", {"open": "BookTests/testOpen"}))

    def test_rejects_bad_names_and_selectors(self):
        for changes in (dict(target="-target"), dict(scheme="../move"), dict(cases={}),
                        dict(cases={"Bad/Selector": ["open"]}), dict(unknown=True),
                        dict(cases={"BookTests/testOpen": ["open", "open"]}),
                        dict(cases={"BookTests/testOpen": ["../outside"]})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.settings(**changes)

    def test_duplicate_json_keys(self):
        self.config.write_text('{"cases": {}, "cases": {}}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check.settings(self.config)

    def test_rejects_absolute_paths_traversal_and_symlinks(self):
        (self.root / "link").symlink_to(self.project, target_is_directory=True)
        for path in (self.project, "link/file", "test/../file", ".", ""):
            with self.subTest(path=path), self.assertRaises(ValueError):
                check.checked_path(self.root, path)

    def test_matches_runtime_and_device(self):
        self.assertEqual(check.select_devices(self.inventory, ["iPhone"], "20.1"), {self.key: self.device})
        with self.assertRaises(ValueError):
            check.select_devices(self.inventory, ["iPhone"], "21.0")

    def test_rejects_ambiguous_or_repeated_devices(self):
        with self.assertRaises(ValueError):
            check.select_devices(self.inventory, [self.device, "iPhone"], None)
        phones = next(iter(self.inventory["devices"].values()))
        phones.append(dict(phones[0], udid=str(uuid.uuid4())))
        with self.assertRaises(ValueError):
            check.select_devices(self.inventory, ["iPhone"], None)

    def export(self):
        (self.root / "manifest.json").write_text(json.dumps([self.test]))
        check.export_captures(self.root, self.root / "captures", self.device, {"open": "BookTests/testOpen"})

    def test_only_exports_declared_captures(self):
        self.test["attachments"].append(dict(suggestedHumanReadableName="diagnostic.png"))
        self.export()
        files = list((self.root / "captures").iterdir())
        self.assertEqual(files, [self.root / "captures/open.png"])
        self.assertEqual(files[0].read_bytes(), self.image.read_bytes())

    def test_wrong_device_name_or_path(self):
        item = self.test["attachments"][0]
        for change in (dict(deviceId=str(uuid.uuid4())), dict(exportedFileName="../result.png"),
                       dict(suggestedHumanReadableName="check-other.png"),
                       dict(suggestedHumanReadableName="check-../open.png")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.test["attachments"] = [{**item, **change}]
                self.export()
        self.assertFalse((self.root / "captures").exists())

    def test_wrong_test_or_missing_duplicate_capture(self):
        items = self.test["attachments"]
        for attachments in (items * 2, []):
            self.test["attachments"] = attachments
            with self.assertRaises(ValueError):
                self.export()
        self.test.update(attachments=items, testIdentifier="BookTests/testOther()")
        with self.assertRaises(ValueError):
            self.export()

    def test_symlink_attachment(self):
        alias = self.root / "alias.png"
        alias.symlink_to(self.image)
        self.test["attachments"][0]["exportedFileName"] = alias.name
        with self.assertRaises(ValueError):
            self.export()

    def test_validation_failure_preserves_existing_references(self):
        ref = self.root / "References" / "Book" / self.key / "a.png"
        ref.parent.mkdir(parents=True)
        ref.write_bytes(b"original")
        work = self.root / "run"
        folder = work / self.key / "captures"
        folder.mkdir(parents=True)
        (folder / "a.png").write_bytes(b"new")
        (folder / "b.png").write_bytes(b"invalid")
        with patch("check.subprocess.run", side_effect=[None, None, subprocess.CalledProcessError(2, "compare")]):
            with self.assertRaises(subprocess.CalledProcessError):
                names = {"a": "BookTests/testOpen", "b": "BookTests/testOpen"}
                items = list(check.plan(self.root, "Book", [self.key], names))
                check.compare(work, self.root, {"results": items}, SimpleNamespace(record=True))
        self.assertEqual(ref.read_bytes(), b"original")
        self.assertFalse((ref.parent / "b.png").exists())

    def invoke(self, *args, device="iPhone"):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = check.main(["--json", "--config", str(self.config), "--device", device, *args])
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn(str(self.root), out.getvalue())
        self.assertNotIn(self.device, out.getvalue())
        self.assertNotIn("sensitive", out.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report["version"], 1)
        return code, report

    def fake_run(self, command, **options):
        self.assertIs(options["stdin"], subprocess.DEVNULL)
        self.assertNotIn("AGENT_SECRET", options["env"])
        if command[1] == "simctl":
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(self.inventory))
        if command[1] == "build-for-testing":
            work = Path(command[command.index("-derivedDataPath") + 1])
            products = work / "Build/Products"
            products.mkdir(parents=True)
            (products / "Sample.xctestrun").touch()
        elif command[1] == "test-without-building":
            self.assertIn("-only-testing:UITests/BookTests/testOpen", command)
            self.assertNotIn("-only-testing:UITests/BookTests/testSkipped", command)
            if self.fail_test:
                print("sensitive xcode diagnostics", file=options["stdout"])
                raise subprocess.CalledProcessError(65, command)
        elif command[1] == "xcresulttool":
            export = Path(command[-1])
            export.mkdir()
            (export / "manifest.json").write_text(json.dumps([self.test]))
            (export / "result.png").write_bytes(self.image.read_bytes())
        elif command[1] == "swiftc":
            return
        elif len(command) == 5:
            return subprocess.CompletedProcess(command, self.delta, stdout="1 of 2 pixels changed")
        else:
            self.assertEqual(len(command), 2)
        return subprocess.CompletedProcess(command, 0)

    def simulate(self, *args, delta=0, fail_test=False):
        self.settings(cases={"BookTests/testOpen": ["open"], "BookTests/testSkipped": ["skipped"]})
        self.delta, self.fail_test = delta, fail_test
        with patch.dict("os.environ", {"AGENT_SECRET": "sensitive"}), \
                patch("check.subprocess.run", side_effect=self.fake_run):
            return self.invoke("--test", "BookTests/testOpen", *args)

    def test_plan_is_selective_and_creates_no_outputs(self):
        code, report = self.simulate("--plan")
        self.assertEqual((code, report["status"]), (0, "planned"))
        self.assertEqual([x["name"] for x in report["results"]], ["open"])
        self.assertFalse(report["results"][0]["reference_exists"])
        self.assertFalse((self.root / ".ui-checks").exists())
        self.assertFalse((self.root / "References").exists())

    def test_invalid_args_and_unknown_selectors_cannot_launch(self):
        self.settings()
        with patch("check.subprocess.run") as run:
            for args in [("--rec",), ("--test", "BookTests/testMissing"), ("--record", "--plan"),
                         ("--record", "--capture-only"), ("--max-fraction", "nan")]:
                with self.subTest(args=args):
                    code, report = self.invoke(*args)
                    self.assertEqual((code, report["status"]), (2, "error"))
            run.assert_not_called()

    def test_unknown_device_keeps_input_out_of_json(self):
        self.settings()
        with patch("check.subprocess.run", side_effect=self.fake_run):
            code, report = self.invoke("--plan", device="sensitive")
        self.assertEqual((code, report["phase"]), (2, "devices"))

    def test_capture_is_not_a_pass_and_does_not_create_baselines(self):
        code, report = self.simulate("--capture-only")
        self.assertEqual((code, report["status"]), (0, "captured"))
        self.assertTrue((self.root / report["results"][0]["actual"]).is_file())
        self.assertFalse((self.root / "References").exists())

    def test_missing_reference_is_a_failure(self):
        code, report = self.simulate()
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertEqual(report["results"][0]["status"], "missing_reference")
        self.assertFalse((self.root / "References").exists())

    def test_record_match_mismatch_and_decode_error(self):
        code, report = self.simulate("--record")
        self.assertEqual((code, report["status"]), (0, "recorded"))
        ref = self.root / report["results"][0]["reference"]
        original = ref.read_bytes()
        for delta, status, result in [(0, "passed", "matched"), (1, "failed", "different"),
                                      (2, "error", "comparison_error")]:
            with self.subTest(delta=delta):
                code, report = self.simulate(delta=delta)
                self.assertEqual((code, report["status"]), (delta, status))
                self.assertEqual(report["results"][0]["status"], result)
                self.assertEqual(ref.read_bytes(), original)

    def test_test_failure_provides_local_log_only(self):
        code, report = self.simulate(fail_test=True)
        self.assertEqual((code, report["status"], report["phase"]), (2, "error", "test"))
        self.assertEqual(report["device"], self.key)
        self.assertIn("sensitive xcode diagnostics", (self.root / report["log"]).read_text())
