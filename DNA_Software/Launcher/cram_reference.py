"""Verify the reference selected for the local CRAM viewer."""

from collections import OrderedDict
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
import gzip
import hashlib
import os
import re
import struct
from threading import Lock
import zlib


MAX_HEADER_BYTES = 8 * 1024 * 1024
MAX_HEADER_LANDMARKS = 8192
MAX_REFERENCE_BYTES = 512 * 1024 * 1024
FASTA_UPPER = bytes(range(256)).upper()
MD5_CACHE = OrderedDict()
MD5_CACHE_LOCK = Lock()


@dataclass(frozen=True)
class Sequence:
    length: int
    md5: str | None


@dataclass(frozen=True)
class FastaSequence:
    name: str
    length: int
    offset: int
    bases: int
    width: int

    @property
    def end_offset(self):
        line, column = divmod(self.length - 1, self.bases)
        return self.offset + line * self.width + column + 1


def _stamp(info):
    ctime_ns = info.st_ctime_ns if os.name == "nt" else 0
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, ctime_ns


def _check_stamp(stream, stamp):
    if _stamp(os.fstat(stream.fileno())) != stamp:
        raise ValueError(
            "The reference or one of its indices changed during validation."
        )


def _read(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Truncated CRAM header.")
    return data


def _leading_ones(value):
    return 8 - (value ^ 255).bit_length()


def _itf8(stream):
    first = _read(stream, 1)[0]
    extra = min(_leading_ones(first), 4)
    tail = _read(stream, extra)
    if extra == 4:
        return (
            ((first & 15) << 28)
            | (int.from_bytes(tail[:3], "big") << 4)
            | (tail[3] & 15)
        )
    return ((first & (127 >> extra)) << (extra * 8)) | int.from_bytes(tail, "big")


def _skip_ltf8(stream):
    _read(stream, _leading_ones(_read(stream, 1)[0]))


def _sam_header(stream):
    definition = _read(stream, 26)
    major = definition[4]
    if not definition.startswith(b"CRAM") or major not in (2, 3):
        raise ValueError("Unsupported CRAM header.")
    container = stream.tell()
    container_bytes = int.from_bytes(_read(stream, 4), "little", signed=True)
    for _ in range(4):
        _itf8(stream)
    if major == 2:
        _itf8(stream)  # CRAM 2 uses an ITF8 record counter.
    else:
        _skip_ltf8(stream)
    _skip_ltf8(stream)  # Bases.
    blocks, landmarks = _itf8(stream), _itf8(stream)
    if not blocks or container_bytes < 1:
        raise ValueError("Missing CRAM header block.")
    if landmarks > MAX_HEADER_LANDMARKS:
        return None
    for _ in range(landmarks):
        _itf8(stream)
    if major == 3:
        _validate_crc(stream, container)
    block = stream.tell()
    method, content = _read(stream, 2)
    _itf8(stream)  # Content ID is only used to identify external streams.
    packed, unpacked = _itf8(stream), _itf8(stream)
    if content != 0 or method not in (0, 1) or unpacked < 4:
        raise ValueError("Invalid CRAM file header block.")
    if stream.tell() - block + packed + (4 if major == 3 else 0) > container_bytes:
        raise ValueError("CRAM header block extends outside its container.")
    if max(packed, unpacked) > MAX_HEADER_BYTES:
        return None
    data = _read(stream, packed)
    if major == 3:
        _validate_crc(stream, block)
    if method == 1:
        try:
            gzip = zlib.decompressobj(wbits=31)
            data = gzip.decompress(data, unpacked + 1)
            if not gzip.eof:
                raise ValueError("Truncated or oversized compressed CRAM header.")
        except zlib.error as error:
            raise ValueError("Invalid compressed CRAM header.") from error
    if len(data) != unpacked:
        raise ValueError("CRAM header decompressed size does not match.")
    length = struct.unpack_from("<i", data)[0]
    if not 0 <= length <= len(data) - 4:
        raise ValueError("Invalid CRAM SAM header length.")
    return data[4 : 4 + length]


def _validate_crc(stream, start):
    end = stream.tell()
    expected = int.from_bytes(_read(stream, 4), "little")
    stream.seek(start)
    actual = zlib.crc32(_read(stream, end - start))
    stream.seek(end + 4)
    if actual != expected:
        raise ValueError("CRAM header checksum does not match.")


def sequence_dictionary(path):
    with Path(path).open("rb") as stream:
        header = _sam_header(stream)
    if header is None:
        return None
    sequences = {}
    for line in header.split(b"\n"):
        if not line.startswith(b"@SQ\t"):
            continue
        fields = {}
        for field in line.rstrip(b"\r").split(b"\t")[1:]:
            key, separator, value = field.partition(b":")
            if separator:
                fields[key] = value
        try:
            name, length = fields[b"SN"].decode("utf-8"), int(fields[b"LN"])
            digest = fields.get(b"M5")
            if digest is not None and not re.fullmatch(rb"[0-9a-fA-F]{32}", digest):
                raise ValueError("Invalid CRAM M5 sequence checksum.")
            if not name or name in sequences or length < 1:
                raise ValueError("Invalid CRAM sequence dictionary.")
        except (KeyError, ValueError) as error:
            raise ValueError("Invalid CRAM sequence dictionary.") from error
        sequences[name] = Sequence(
            length, digest.decode("ascii").lower() if digest else None
        )
    return sequences


def chromosome_aliases(name):
    short = name.removeprefix("chr")
    if re.fullmatch(r"[0-9]+|X|Y", short):
        return {short, "chr" + short}
    if short in ("M", "MT"):
        return {"M", "MT", "chrM", "chrMT"}
    return {name}


def _bgzf_origin(index, stamp, target):
    data = index.read(8)
    count = int.from_bytes(data, "little")
    if len(data) != 8 or stamp[2] != 8 + count * 16:
        raise ValueError("Invalid BGZF reference index.")
    low, high = 0, count
    origin = (0, 0)
    while low < high:
        mid = (low + high) // 2
        index.seek(8 + mid * 16)
        row = index.read(16)
        if len(row) != 16:
            raise ValueError("Truncated BGZF reference index.")
        packed, unpacked = struct.unpack("<QQ", row)
        if unpacked > target:
            high = mid
        else:
            origin = (packed, unpacked)
            low = mid + 1
    _check_stamp(index, stamp)
    if target - origin[1] > 65536:
        raise ValueError("The GZI does not cover the selected reference sequence.")
    return origin


def _scan_reference(stream, sequence):
    digest = hashlib.md5(usedforsecurity=False)
    remaining = sequence.end_offset - sequence.offset
    bases = 0
    while remaining:
        block = stream.read(min(remaining, 1024 * 1024))
        if not block:
            raise ValueError("The FAI extends beyond the reference FASTA.")
        remaining -= len(block)
        data = block.translate(FASTA_UPPER, b" \t\r\n\v\f")
        bases += len(data)
        digest.update(data)
    if bases != sequence.length:
        raise ValueError("The selected reference sequence does not agree with its FAI.")
    return digest.hexdigest()


def _fasta_md5(path, sequence, gzi):
    with ExitStack() as stack:
        source = stack.enter_context(path.open("rb"))
        index = stack.enter_context(gzi.open("rb")) if gzi else None
        stamp = _stamp(os.fstat(source.fileno()))
        index_stamp = _stamp(os.fstat(index.fileno())) if index else None
        key = (path, stamp, sequence, gzi, index_stamp)
        with MD5_CACHE_LOCK:
            cached = MD5_CACHE.get(key)
            if cached is not None:
                MD5_CACHE.move_to_end(key)
                return cached
        if index is None:
            source.seek(sequence.offset)
            result = _scan_reference(source, sequence)
        else:
            packed, unpacked = _bgzf_origin(index, index_stamp, sequence.offset)
            if packed >= stamp[2]:
                raise ValueError("The GZI points outside the selected BGZF reference.")
            source.seek(packed)
            try:
                with gzip.GzipFile(fileobj=source) as stream:
                    stream.seek(sequence.offset - unpacked)
                    result = _scan_reference(stream, sequence)
            except (OSError, EOFError, zlib.error) as error:
                raise ValueError(
                    "The BGZF reference is unreadable at the GZI offset."
                ) from error
        _check_stamp(source, stamp)
    with MD5_CACHE_LOCK:
        MD5_CACHE[key] = result
        MD5_CACHE.move_to_end(key)
        while len(MD5_CACHE) > 32:
            MD5_CACHE.popitem(last=False)
    return result


def verify_reference(path, fasta, sequence, gzi=None):
    entries = sequence_dictionary(path)
    if entries is None:
        return "The CRAM header exceeded the local reference-check limit."
    expected = entries.get(sequence.name)
    if expected is None:
        if chromosome_aliases(sequence.name) & entries.keys():
            raise ValueError(
                f"The CRAM uses a different name for {sequence.name}. Select the FASTA with the original sequence names."
            )
        return f"The CRAM declares no sequence named {sequence.name}."
    if sequence.length != expected.length:
        raise ValueError(
            f"The selected FASTA length for {sequence.name} does not match the CRAM reference."
        )
    if expected.md5 is None:
        return f"The CRAM does not declare a reference checksum for {sequence.name}."
    if sequence.end_offset - sequence.offset > MAX_REFERENCE_BYTES:
        return f"Reference length matched for {sequence.name}. The checksum scan exceeded its size limit."
    actual = _fasta_md5(Path(fasta), sequence, Path(gzi) if gzi else None)
    if actual != expected.md5:
        raise ValueError(
            f"The selected FASTA checksum for {sequence.name} does not match the CRAM reference."
        )
    return f"The FASTA checksum for {sequence.name} matches the CRAM reference."
