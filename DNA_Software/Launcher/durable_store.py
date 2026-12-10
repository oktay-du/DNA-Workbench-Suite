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

_LOCKS = tuple(threading.RLock() for _ in range(64))


def lock_for(path):
    """Serialize updates to the same destination without blocking unrelated files."""
    key = os.path.normcase(os.path.realpath(path))
    return _LOCKS[hash(key) % len(_LOCKS)]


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
        rename(source, destination)
    else:
        os.link(source, destination)
        source.unlink()


def rename(source, destination):
    _retry_move(os.rename, source, destination)


def _replace(source, destination):
    _retry_move(os.replace, source, destination)


def _retry_move(operation, source, destination):
    # Windows readers/antivirus can briefly hold a handle without delete sharing.
    # A persistent denial still fails and leaves the live state untouched.
    for attempt in range(7):
        try:
            operation(source, destination)
            return
        except PermissionError:
            if attempt == 6:
                raise
            time.sleep(0.01 * (2**attempt))


def _verify(path, payload):
    view = memoryview(payload)
    step = 256 * 1024
    with path.open("rb") as stream:
        for offset in range(0, len(view), step):
            block = view[offset : offset + step]
            if stream.read(len(block)) != block:
                raise OSError("JSON write read-back mismatch; existing state preserved")
        if stream.read(1):
            raise OSError("JSON write read-back mismatch; existing state preserved")


def _sync_parent(directory):
    if os.name == "nt":
        return
    try:
        descriptor = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError as error:
        # Some mounted filesystems only support syncing regular files.
        if error.errno not in (
            errno.EINVAL,
            errno.ENOSYS,
            errno.ENOTSUP,
            errno.EOPNOTSUPP,
        ):
            raise


def write(path, value, backup=False):
    path = Path(path)
    payload = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode(
        "utf-8"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock_for(path):
        if path.is_symlink() or path.is_junction():
            raise ValueError("Refusing a linked JSON destination")
        previous = path.with_name(path.name + ".bak")
        if backup and (previous.is_symlink() or previous.is_junction()):
            raise ValueError("Refusing a linked backup destination")
        old = None
        if backup and path.exists():
            old = path.read_bytes()
            json.loads(old)
            if old == payload:
                return
        temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
        backup_temp = temp.with_suffix(".backup-partial")
        try:
            with temp.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            _verify(temp, payload)
            if old is not None:
                with backup_temp.open("xb") as stream:
                    stream.write(old)
                    stream.flush()
                    os.fsync(stream.fileno())
                _replace(backup_temp, previous)
            _replace(temp, path)
            _sync_parent(path.parent)
        finally:
            temp.unlink(missing_ok=True)
            backup_temp.unlink(missing_ok=True)
