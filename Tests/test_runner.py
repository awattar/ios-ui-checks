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
                check.compare(work, self.root, "Book", [self.key], ["a", "b"], SimpleNamespace(record=True))
        self.assertEqual(ref.read_bytes(), b"original")
        self.assertFalse((ref.parent / "b.png").exists())
