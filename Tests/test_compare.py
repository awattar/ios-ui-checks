"""Exercise the actual Swift executable against small, synthetic PNG fixtures."""
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest
import zlib


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def fixture(width=2, red=0, alpha=255):
    # One row, with the first pixel variable and the other pixels opaque black.
    header = struct.pack(">IIBBBBB", width, 1, 8, 6, 0, 0, 0)
    row = bytes([0, red, 0, 0, alpha]) + bytes([0, 0, 0, 255]) * (width - 1)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(row)) + chunk(b"IEND", b""))


class ComparatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.tool = cls.root / "compare"
        source = Path(__file__).resolve().parents[1] / "Tools" / "Compare.swift"
        subprocess.run(["xcrun", "swiftc", "-module-cache-path", cls.root / "modules",
                        source, "-o", cls.tool], check=True)

    def compare(self, data, tolerance=0, fraction=0):
        before, after = self.root / "before.png", self.root / "after.png"
        before.write_bytes(fixture())
        after.write_bytes(data)
        return subprocess.run([self.tool, before, after, str(tolerance), str(fraction)],
                              text=True, capture_output=True)

    def test_exact_and_channel_tolerance(self):
        self.assertEqual(self.compare(fixture()).returncode, 0)
        self.assertEqual(self.compare(fixture(red=8), tolerance=8).returncode, 0)
        self.assertEqual(self.compare(fixture(red=9), tolerance=8).returncode, 1)

    def test_changed_pixel_fraction(self):
        self.assertEqual(self.compare(fixture(red=255), fraction=0.5).returncode, 0)
        result = self.compare(fixture(red=255), fraction=0.49)
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 of 2 pixels", result.stdout)

    def test_alpha_difference(self):
        self.assertEqual(self.compare(fixture(alpha=0)).returncode, 1)

    def test_different_sizes(self):
        result = self.compare(fixture(width=3))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Size changed", result.stdout)

    def test_malformed_or_oversized_image(self):
        for data in (b"invalid", fixture(width=8193), fixture()[:16]):
            with self.subTest(length=len(data)):
                self.assertEqual(self.compare(data).returncode, 2)

    def test_invalid_thresholds(self):
        for tolerance, fraction in [(-1, 0), (255, 0), (0, 1), (0, "nan")]:
            with self.subTest(tolerance=tolerance, fraction=fraction):
                self.assertEqual(self.compare(fixture(), tolerance, fraction).returncode, 2)
