"""Small JSON state writes survive interrupted replacement without truncating live files.

Copyright 2026 Oktay Du / OD. PolyForm Noncommercial 1.0.0.
"""

from pathlib import Path
from contextlib import contextmanager
import errno
import json
import os
import threading
import time
import uuid

LOCK = threading.RLock()


@contextmanager
def exclusive_file(path):
    """Acquire a nonblocking interprocess lock until the handle closes."""
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise BlockingIOError(
                errno.EAGAIN,
                "Another operation is using this asset. Retry when it finishes.",
            ) from error
        # Keep the lock file so every process locks the same file, even after a failure.
        yield


def publish_new(source, destination):
    """Publish a completed file without replacing an existing destination."""
    if os.name == "nt":
        source.rename(destination)
    else:
        os.link(source, destination)
        source.unlink()


def _replace(source, destination):
    # Windows readers/antivirus can briefly hold a handle without delete sharing.
    # A persistent denial still fails and leaves the live state untouched.
    for attempt in range(7):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == 6:
                raise
            time.sleep(0.01 * (2**attempt))


def write(path, value, backup=False):
    path = Path(path)
    payload = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode(
        "utf-8"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        if path.is_symlink():
            raise ValueError("Refusing a linked JSON destination")
        previous = path.with_name(path.name + ".bak")
        if backup and previous.is_symlink():
            raise ValueError("Refusing a linked backup destination")
        temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
        backup_temp = temp.with_suffix(".backup-partial")
        try:
            with temp.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            if temp.read_bytes() != payload:
                raise OSError("JSON write read-back mismatch; existing state preserved")
            if backup and path.exists():
                old = path.read_bytes()
                json.loads(old)
                if old != payload:
                    with backup_temp.open("xb") as stream:
                        stream.write(old)
                        stream.flush()
                        os.fsync(stream.fileno())
                    _replace(backup_temp, previous)
            _replace(temp, path)
            if os.name != "nt":
                directory = os.open(
                    path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                )
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            temp.unlink(missing_ok=True)
            backup_temp.unlink(missing_ok=True)
