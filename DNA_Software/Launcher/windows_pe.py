"""Read the CPU architecture recorded in a Windows executable."""

from pathlib import Path
import struct
import sys


AMD64 = 0x8664
ARM64 = 0xAA64
NAMES = {AMD64: "AMD64", ARM64: "ARM64"}


def machine(binary):
    if binary[:2] != b"MZ" or len(binary) < 64:
        raise ValueError("Missing DOS executable header")
    offset = struct.unpack_from("<I", binary, 0x3C)[0]
    if offset + 6 > len(binary) or binary[offset : offset + 4] != b"PE\x00\x00":
        raise ValueError("Missing PE signature")
    return struct.unpack_from("<H", binary, offset + 4)[0]


def machine_of(path):
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) < 64:
            return machine(header)
        offset = struct.unpack_from("<I", header, 0x3C)[0]
        end = offset + 6
        if end <= len(header):
            return machine(header)
        if end > 1024 * 1024:
            raise ValueError("Missing PE signature")
        stream.seek(0)
        return machine(stream.read(end))


def require(path, expected):
    actual = machine_of(path)
    found = NAMES.get(actual, f"{actual:#06x}")
    if actual != expected:
        raise SystemExit(f"{path.name}: expected {NAMES[expected]}, found {found}")
    print(f"{path.name}: {NAMES[expected]} PE")


def main(argv):
    expected = {"--amd64": AMD64, "--arm64": ARM64}.get(argv[0] if argv else "")
    paths = argv[1:] if expected else argv
    if expected is None:
        expected = AMD64
    if not paths:
        raise SystemExit("Usage: windows_pe.py [--amd64|--arm64] FILE...")
    for argument in paths:
        require(Path(argument), expected)


if __name__ == "__main__":
    main(sys.argv[1:])
