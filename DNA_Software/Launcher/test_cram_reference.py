import gzip
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import cram_reference as cram
from test_fast_gzip import bgzf


def _short_itf8(n):
    if n < 128:
        return bytes([n])
    return (0x8000 | n).to_bytes(2, "big")


def header_fixture(text, major=3, method=0):
    """Make a bounded CRAM file-header container, without alignment data."""
    data = struct.pack("<I", len(text)) + text
    content = gzip.compress(data) if method == 1 else data
    block = bytes([method, 0, 0]) + _short_itf8(len(content)) + _short_itf8(len(data))
    block += content
    if major == 3:
        block += struct.pack("<I", zlib.crc32(block))
    container = struct.pack("<I", len(block)) + b"\0" * 6 + b"\1\0"
    if major == 3:
        container += struct.pack("<I", zlib.crc32(container))
    return b"CRAM" + bytes([major, 1]) + bytes(20) + container + block


class CramReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "reads.cram"

    def write_header(self, name, sequence, major=3, method=0, with_md5=True):
        digest = hashlib.md5(sequence.upper(), usedforsecurity=False).hexdigest()
        m5 = f"\tM5:{digest}" if with_md5 else ""
        sam = f"@HD\tVN:1.6\n@SQ\tSN:{name}\tLN:{len(sequence)}{m5}\n".encode()
        self.path.write_bytes(header_fixture(sam, major=major, method=method))
        return digest

    def test_reads_raw_and_gzip_sam_headers_for_cram_2_and_3(self):
        for major in (2, 3):
            for method in (0, 1):
                with self.subTest(major=major, method=method):
                    digest = self.write_header("1", b"ACGT", major, method)
                    self.assertEqual(
                        cram.sequence_dictionary(self.path),
                        {"1": cram.Sequence(4, digest)},
                    )

    def test_rejects_truncated_headers_and_corrupt_header_crc(self):
        self.write_header("1", b"ACGT")
        original = self.path.read_bytes()
        for damaged, diagnostic in (
            (original[:-1], "Truncated CRAM header"),
            (original[:-2] + bytes([original[-2] ^ 1]) + original[-1:], "checksum"),
        ):
            self.path.write_bytes(damaged)
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    cram.sequence_dictionary(self.path)

    def test_checks_plain_fasta_and_revalidates_its_cache_after_change(self):
        self.write_header("chr1", b"ACGTNNAC")
        fasta = self.root / "fixture.fa"
        fasta.write_bytes(b">chr1\r\nacgt\r\nnnac\r\n")
        sequence = cram.FastaSequence("chr1", 8, 7, 4, 6)
        with patch.object(cram, "_scan_reference", wraps=cram._scan_reference) as scan:
            for _ in range(2):
                self.assertIn(
                    "matches", cram.verify_reference(self.path, fasta, sequence)
                )
            scan.assert_called_once()
            old = fasta.stat()
            fasta.write_bytes(b">chr1\r\nactt\r\nnnac\r\n")
            os.utime(fasta, ns=(old.st_atime_ns, old.st_mtime_ns + 5_000_000))
            with self.assertRaisesRegex(ValueError, "checksum.*does not match"):
                cram.verify_reference(self.path, fasta, sequence)
            self.assertEqual(scan.call_count, 2)

    def test_bgzf_seeks_to_selected_contig_using_gzi(self):
        leading = b">other\n" + (b"T" * 80 + b"\n") * 1800 + b">chr1\n"
        lines = (b"acgt" * 20 + b"\n") * 1300
        data = leading + lines
        self.write_header("chr1", b"ACGT" * 20 * 1300, method=1)
        fasta = self.root / "fixture.fa.gz"
        gzi = self.root / "fixture.fa.gz.gzi"
        chunk_size = 60000
        parts = [
            bgzf(data[offset : offset + chunk_size])
            for offset in range(0, len(data), chunk_size)
        ]
        fasta.write_bytes(b"".join(parts) + bgzf(b""))
        offsets = [
            (sum(map(len, parts[:i])), i * chunk_size) for i in range(1, len(parts))
        ]
        gzi.write_bytes(
            struct.pack("<Q", len(offsets))
            + b"".join(struct.pack("<QQ", *pair) for pair in offsets)
        )
        sequence = cram.FastaSequence("chr1", 80 * 1300, len(leading), 80, 81)
        self.assertIn("matches", cram.verify_reference(self.path, fasta, sequence, gzi))
        gzi.write_bytes(struct.pack("<Q", 0))
        with self.assertRaisesRegex(ValueError, "GZI does not cover"):
            cram.verify_reference(self.path, fasta, sequence, gzi)

    def test_distinguishes_length_alias_and_valid_empty_contig(self):
        self.write_header("chr1", b"ACGT")
        fasta = self.root / "fixture.fa"
        with self.assertRaisesRegex(ValueError, "length.*does not match"):
            cram.verify_reference(
                self.path, fasta, cram.FastaSequence("chr1", 5, 6, 5, 6)
            )
        with self.assertRaisesRegex(ValueError, "different name"):
            cram.verify_reference(self.path, fasta, cram.FastaSequence("1", 4, 3, 4, 5))
        self.assertIn(
            "declares no sequence named chr2",
            cram.verify_reference(
                self.path, fasta, cram.FastaSequence("chr2", 4, 6, 4, 5)
            ),
        )
        self.write_header("chr1", b"ACGT", with_md5=False)
        self.assertIn(
            "does not declare a reference checksum",
            cram.verify_reference(
                self.path, fasta, cram.FastaSequence("chr1", 4, 6, 4, 5)
            ),
        )
