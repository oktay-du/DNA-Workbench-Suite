"""Synthetic compressed-input compatibility; never read personal datasets."""

import gzip
import builtins
import io
import os
import struct
import unittest
import zlib
from unittest.mock import patch
from pathlib import Path

import fast_gzip


def bgzf(data):
    compressor = zlib.compressobj(wbits=-15)
    body = compressor.compress(data) + compressor.flush()
    header = b"\x1f\x8b\x08\x04" + b"\0" * 4 + b"\0\xff\x06\0BC\x02\0"
    return (
        header
        + struct.pack("<H", len(body) + 25)
        + body
        + struct.pack("<II", zlib.crc32(data), len(data))
    )


class FastGzipTests(unittest.TestCase):
    def test_repack_gzip_as_bgzf_keeps_bytes_across_full_size_blocks(self):
        from linux_helpers import repack_gzip_as_bgzf
        from random import Random
        from tempfile import TemporaryDirectory

        content = Random(23).randbytes(180_000)
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input.dat.gz"
            target = Path(folder) / "output.dat.bgz"
            source.write_bytes(gzip.compress(content))
            repack_gzip_as_bgzf(source, target)
            raw = target.read_bytes()
            offset = 0
            blocks = []
            while offset < len(raw):
                self.assertEqual(raw[offset + 12 : offset + 16], b"BC\x02\x00")
                next_offset = offset + 1 + struct.unpack_from("<H", raw, offset + 16)[0]
                blocks.append(gzip.decompress(raw[offset:next_offset]))
                offset = next_offset
            self.assertEqual(blocks[-1], b"")
            self.assertEqual(b"".join(blocks), content)
            self.assertEqual(gzip.decompress(source.read_bytes()), content)

    def test_standalone_container_helper_needs_no_sibling_or_deep_path(self):
        original_import = builtins.__import__

        def standalone(name, *args, **kwargs):
            if name == "fast_gzip":
                raise ModuleNotFoundError(name)
            return original_import(name, *args, **kwargs)

        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "standalone_helper", Path(__file__).with_name("linux_helpers.py")
        )
        helper = importlib.util.module_from_spec(spec)
        helper.__file__ = "/helpers.py"
        with patch.object(builtins, "__import__", side_effect=standalone):
            spec.loader.exec_module(helper)
        self.assertIs(helper.gzip, gzip)
        self.assertIsNone(helper._host_packages)

    def setUp(self):
        self.environment = patch.dict(os.environ, {"DNA_GZIP_BACKEND": "auto"})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def openers(self):
        yield "fallback", patch.object(fast_gzip, "_reader", return_value=None)
        if fast_gzip._reader() is not None:
            yield "native", patch.dict(os.environ, {"DNA_GZIP_BACKEND": "auto"})

    def test_multimember_bgzf_unicode_and_seek(self):
        raw = "\ufeff##fileformat=VCFv4.2\r\n日本語\r\nTürkçe\n".encode()
        for packed in [
            gzip.compress(raw, mtime=0),
            gzip.compress(raw[:17], mtime=0) + gzip.compress(raw[17:], mtime=0),
            bgzf(raw[:17]) + bgzf(raw[17:]) + bgzf(b""),
        ]:
            for name, context in self.openers():
                with self.subTest(backend=name), context:
                    with fast_gzip.open(io.BytesIO(packed), "rb") as stream:
                        self.assertEqual(stream.read(4), raw[:4])
                        self.assertEqual(stream.seek(0), 0)
                        buf = bytearray(len(raw))
                        self.assertEqual(stream.readinto(buf), len(raw))
                        self.assertEqual(bytes(buf), raw)
                    with fast_gzip.open(
                        io.BytesIO(packed), "rt", encoding="utf-8-sig", errors="strict"
                    ) as stream:
                        self.assertEqual(
                            list(stream),
                            ["##fileformat=VCFv4.2\n", "日本語\n", "Türkçe\n"],
                        )

    def test_crc_size_deflate_and_truncation_are_rejected(self):
        packed = gzip.compress(b"ACGT synthetic variants\n" * 300, mtime=0)
        invalid = [packed[:-5], b"not gzip"]
        for offset in [-8, -4, 12, 15]:
            bad = bytearray(packed)
            bad[offset] ^= 0xFF
            invalid.append(bytes(bad))
        for name, context in self.openers():
            with context:
                for bad in invalid:
                    with (
                        self.subTest(backend=name, bad=bad[:16]),
                        self.assertRaises((OSError, EOFError, zlib.error)),
                    ):
                        with fast_gzip.open(io.BytesIO(bad), "rb") as stream:
                            stream.read()

    def test_text_validation_and_binary_arguments(self):
        packed = gzip.compress(b"\xff invalid UTF-8", mtime=0)
        for name, context in self.openers():
            with self.subTest(backend=name), context:
                with self.assertRaises(UnicodeDecodeError):
                    with fast_gzip.open(
                        io.BytesIO(packed), "rt", encoding="utf-8"
                    ) as stream:
                        stream.read()
                with self.assertRaises(ValueError):
                    fast_gzip.open(io.BytesIO(packed), "rb", encoding="utf-8")

    def test_writes_use_the_standard_backend_and_apis(self):
        with patch.object(fast_gzip, "_reader") as reader:
            for mode in ["wb", "ab", "wt"]:
                target = io.BytesIO()
                with fast_gzip.open(target, mode, compresslevel=9) as stream:
                    stream.write("synthetic" if mode == "wt" else b"synthetic")
                self.assertEqual(gzip.decompress(target.getvalue()), b"synthetic")
            reader.assert_not_called()
        self.assertIs(fast_gzip.GzipFile, gzip.GzipFile)
        self.assertIs(fast_gzip.compress, gzip.compress)

    def test_opt_out_and_missing_dependency_keep_standard_reader(self):
        with patch.dict(os.environ, {"DNA_GZIP_BACKEND": "stdlib"}):
            with patch.object(fast_gzip, "_reader") as reader:
                with fast_gzip.open(io.BytesIO(gzip.compress(b"synthetic"))) as stream:
                    self.assertEqual(stream.read(), b"synthetic")
                reader.assert_not_called()
        with patch.object(fast_gzip, "_reader", return_value=None):
            with fast_gzip.open(io.BytesIO(gzip.compress(b"fallback"))) as stream:
                self.assertEqual(stream.read(), b"fallback")

    def test_read_stream_does_not_close_the_supplied_file(self):
        for name, context in self.openers():
            with self.subTest(backend=name), context:
                source = io.BytesIO(gzip.compress(b"synthetic"))
                with fast_gzip.open(source) as stream:
                    self.assertEqual(stream.read(), b"synthetic")
                self.assertFalse(source.closed)


if __name__ == "__main__":
    unittest.main()
