"""Optional ISA-L gzip reads; writes and other gzip APIs retain stdlib semantics.

No threads, file copies, downloads or global monkey-patching. The standard
reader remains available on unsupported hosts and via DNA_GZIP_BACKEND=stdlib.
"""

from functools import lru_cache
import gzip as _gzip
import io
import os


class _CheckedReader(io.BufferedIOBase):
    """Keep malformed-deflate errors inside the existing gzip/OSError contract."""

    def __init__(self, stream, decode_error):
        self._stream = stream
        self._decode_error = decode_error

    def _call(self, name, *args):
        try:
            return getattr(self._stream, name)(*args)
        except self._decode_error as exc:
            raise _gzip.BadGzipFile("Invalid deflate stream") from exc

    def read(self, size=-1):
        return self._call("read", size)

    def read1(self, size=-1):
        return self._call("read1", size)

    def readinto(self, buffer):
        return self._call("readinto", buffer)

    def readinto1(self, buffer):
        return self._call("readinto1", buffer)

    def readline(self, size=-1):
        return self._call("readline", size)

    def peek(self, size=-1):
        return self._call("peek", size)

    def seek(self, offset, whence=io.SEEK_SET):
        return self._call("seek", offset, whence)

    def tell(self):
        return self._stream.tell()

    def readable(self):
        return self._stream.readable()

    def seekable(self):
        return self._stream.seekable()

    def fileno(self):
        return self._stream.fileno()

    def close(self):
        try:
            self._stream.close()
        finally:
            super().close()


@lru_cache(maxsize=1)
def _reader():
    try:
        import isal
        from isal import igzip, isal_zlib
    except (ImportError, OSError):
        return None
    if isal.__version__ != "1.9.1":
        return None

    def checked_open(filename, mode, encoding=None, errors=None, newline=None):
        if mode != "rt" and any(v is not None for v in (encoding, errors, newline)):
            raise ValueError("Text arguments are not supported in binary mode")
        stream = _CheckedReader(igzip.open(filename, "rb"), isal_zlib.IsalError)
        if mode == "rt":
            try:
                return io.TextIOWrapper(stream, encoding, errors, newline)
            except BaseException:
                stream.close()
                raise
        return stream

    return checked_open


def open(
    filename, mode="rb", compresslevel=9, encoding=None, errors=None, newline=None
):
    reader = None
    if (
        mode in ("r", "rb", "rt")
        and os.environ.get("DNA_GZIP_BACKEND", "auto") == "auto"
    ):
        reader = _reader()
    if reader is not None:
        # ISA-L's compression levels differ from zlib's. Only reads use it.
        # Decoder errors propagate; a corrupt stream is never retried/accepted.
        return reader(filename, mode, encoding=encoding, errors=errors, newline=newline)
    return _gzip.open(filename, mode, compresslevel, encoding, errors, newline)


def __getattr__(name):
    return getattr(_gzip, name)
