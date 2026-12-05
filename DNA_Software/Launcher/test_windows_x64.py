"""Check that the Windows x64 launcher and its Core pins stay AMD64."""

import json
from pathlib import Path
import struct
import tempfile
import unittest

import windows_pe


class WindowsX64Tests(unittest.TestCase):
    def test_core_pins_are_x64(self):
        items = {
            row["id"]: row
            for row in json.loads(
                (Path(__file__).parent / "install-lock.json").read_text(encoding="utf-8")
            )["items"]
        }
        python = items["python-windows"]
        self.assertIn("x86_64-pc-windows-msvc", python["name"])
        self.assertIn("x86_64", python["url"])
        self.assertIn("windows-x86_64", python["target"])
        self.assertNotIn("aarch64", python["url"].lower())
        self.assertIn(".x64.cab", items["webview2-runtime"]["name"])

    def test_machine_reads_coff_value_and_rejects_a_bad_header(self):
        data = bytearray(70)
        data[:2] = b"MZ"
        struct.pack_into("<I", data, 0x3C, 64)
        data[64:68] = b"PE\x00\x00"
        struct.pack_into("<H", data, 68, windows_pe.AMD64)
        self.assertEqual(windows_pe.machine(data), windows_pe.AMD64)
        with self.assertRaises(ValueError):
            windows_pe.machine(data[:-1])
        with self.assertRaises(ValueError):
            windows_pe.machine(b"MZ" + b"\x00" * 62)

    def test_file_reader_matches_the_header_parser(self):
        data = bytearray(80)
        data[:2] = b"MZ"
        struct.pack_into("<I", data, 0x3C, 70)
        data[70:74] = b"PE\x00\x00"
        struct.pack_into("<H", data, 74, windows_pe.AMD64)
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            handle.write(data)
            name = handle.name
        path = Path(name)
        try:
            self.assertEqual(windows_pe.machine_of(path), windows_pe.AMD64)
        finally:
            path.unlink()


if __name__ == "__main__":
    unittest.main()
