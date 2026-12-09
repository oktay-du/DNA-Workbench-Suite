"""Profile-scoped RAM cache and a local source-cited query over report metadata.

The cache stores the document returned by report_metadata.read. A hit is
valid only for the same profile and the same file revision. Python remains
available by passing backend="python". The query adapter does not call a
model and does not turn report metadata into a diagnosis.
"""

from pathlib import Path
import copy
import hashlib
import os
import stat
import threading

import report_metadata

SCOPE = "reports.metadata"
_CACHE = None
_CACHE_LOCK = threading.Lock()


def _link_token(path):
    """Describe a symlink without opening its target."""
    try:
        target = os.readlink(path)
    except OSError:
        target = "unreadable"
    return "symlink:" + target


def _file_token(path):
    """Stamp one path from lstat. Never follow a link or read a large file."""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return "unreadable"
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        return _link_token(path)
    if not stat.S_ISREG(info.st_mode):
        return "other"
    if info.st_size > report_metadata.MAX_BYTES:
        return "too_large:" + str(info.st_size) + ":" + str(info.st_mtime_ns)
    try:
        with path.open("rb") as stream:
            content = stream.read(report_metadata.MAX_BYTES + 1)
    except OSError:
        return "unreadable"
    if len(content) > report_metadata.MAX_BYTES:
        return "grew:" + str(info.st_size) + ":" + str(info.st_mtime_ns)
    return "file:" + str(len(content)) + ":" + hashlib.sha256(content).hexdigest()


def revision(root, person):
    """Fingerprint report paths for one profile without bypassing reader guards."""
    if not report_metadata.valid_identifier(person):
        return "invalid"
    root_path = Path(root)
    if not root_path.is_dir():
        return "root_missing"
    projects = root_path / "Projects"
    launcher = projects / "Launcher"
    profile = launcher / person
    parts = []
    for label, path in (
        ("Projects", projects),
        ("Launcher", launcher),
        ("profile", profile),
    ):
        if report_metadata._link(path):
            parts.append(label + ":" + _link_token(path))
            return _stamp(parts)
    if not profile.is_dir():
        return _stamp(parts)
    try:
        names = sorted(item.name for item in profile.iterdir())
    except OSError:
        parts.append("profile:unreadable")
        return _stamp(parts)
    for name in names:
        if not report_metadata.valid_identifier(name):
            continue
        job_path = profile / name
        results = job_path / "Results"
        report = results / "local-analysis-report.json"
        if report_metadata._link(job_path):
            parts.append(name + ":" + _link_token(job_path))
            continue
        if report_metadata._link(results):
            parts.append(name + "/Results:" + _link_token(results))
            continue
        token = _file_token(report)
        if token is not None:
            parts.append(name + ":" + token)
    return _stamp(parts)


def _stamp(parts):
    """Hash length-prefixed path bytes so newlines and non-UTF-8 cannot collide."""
    digest = hashlib.sha256()
    for part in parts:
        raw = os.fsencode(part)
        digest.update(len(raw).to_bytes(8, "big"))
        digest.update(raw)
    return digest.hexdigest()


class ReportMetaCache:
    def __init__(self, max_entries=8, max_entry_bytes=65536, max_bytes=262144):
        self.max_entries = max_entries
        self.max_entry_bytes = max_entry_bytes
        self.max_bytes = max_bytes
        self._items = {}
        self._order = []
        self._bytes = 0
        self._lock = threading.Lock()

    def cached_read(self, root, person, backend=None):
        selected = report_metadata.reader_backend(backend)
        workspace = str(Path(root).resolve())
        for _ in range(2):
            stamp = revision(root, person)
            key = (workspace, person, SCOPE, stamp, selected)
            with self._lock:
                cached = self._items.get(key)
                if cached is not None:
                    self._touch(key)
                    document = copy.deepcopy(cached)
                    document["cache"] = "hit"
                    return document
            document = report_metadata.read(root, person, backend=selected)
            if revision(root, person) == stamp:
                break
        else:
            raise report_metadata.ReportMetaError(
                "reports_changed",
                "Local reports changed during reading. Retry the request.",
            )
        stored = copy.deepcopy(document)
        stored["revision"] = stamp
        stored.pop("cache", None)
        encoded = len(repr(stored).encode("utf-8"))
        with self._lock:
            cached = self._items.get(key)
            if cached is not None:
                self._touch(key)
                fresh = copy.deepcopy(cached)
                fresh["cache"] = "hit"
                return fresh
            if encoded <= self.max_entry_bytes:
                self._items[key] = stored
                self._order.append(key)
                self._bytes += encoded
                self._evict()
        result = copy.deepcopy(stored)
        result["cache"] = "miss"
        return result

    def drop_profile(self, person):
        with self._lock:
            for key in [key for key in self._items if key[1] == person]:
                self._discard(key)

    def _touch(self, key):
        self._order = [item for item in self._order if item != key]
        self._order.append(key)

    def _discard(self, key):
        stored = self._items.pop(key, None)
        self._order = [item for item in self._order if item != key]
        if stored is not None:
            self._bytes -= len(repr(stored).encode("utf-8"))

    def _evict(self):
        while self._order and (
            len(self._items) > self.max_entries or self._bytes > self.max_bytes
        ):
            self._discard(self._order[0])


def cache():
    global _CACHE
    with _CACHE_LOCK:
        if _CACHE is None:
            _CACHE = ReportMetaCache()
        return _CACHE


def cached_read(root, person, backend=None, store=None):
    return (store or cache()).cached_read(root, person, backend=backend)


def ask(root, person, question, backend=None, store=None):
    """Answer from cached report metadata and cite the jobs that were read."""
    text = str(question or "").strip()
    if not text:
        raise report_metadata.ReportMetaError("empty_question", "Enter a question.")
    document = cached_read(root, person, backend=backend, store=store)
    sources = [
        {
            "person": person,
            "job": report.get("job"),
            "task": report.get("task"),
            "completed": report.get("completed"),
        }
        for report in document.get("reports") or []
    ]
    if not sources:
        answer = (
            "No completed local report metadata is available for this profile. "
            "This is not a diagnosis."
        )
    else:
        cited = "; ".join(
            str(item["job"]) + " (" + str(item["task"]) + ")" for item in sources
        )
        answer = (
            "Local report metadata for "
            + person
            + ": "
            + cited
            + ". Sources are the completed job records. This is not a diagnosis."
        )
    return {
        "schema": 1,
        "adapter": "local-report-metadata",
        "person": person,
        "question": text[:500],
        "answer": answer,
        "sources": sources,
        "revision": document.get("revision"),
        "cache": document.get("cache"),
        "backend": document.get("backend"),
        "confirmed": False,
    }


def stream_events(
    root,
    person,
    question,
    backend=None,
    store=None,
    cancel=None,
    *,
    document=None,
    metadata_only=False,
):
    """Stream a local test-adapter answer grounded in one profile's reports.

    The adapter sees only the already loaded sources. It cannot run commands.
    Every generated sentence stays an unconfirmed guess.
    """
    text = str(question or "").strip()
    if not text:
        raise report_metadata.ReportMetaError("empty_question", "Enter a question.")
    if cancel is not None and cancel.is_set():
        yield {"event": "cancelled", "person": person, "confirmed": False}
        return
    if document is None:
        document = cached_read(root, person, backend=backend, store=store)
    adapter = "local-report-metadata" if metadata_only else "local-test-adapter"
    sources = [
        {
            "person": person,
            "job": report.get("job"),
            "task": report.get("task"),
            "completed": report.get("completed"),
        }
        for report in document.get("reports") or []
        if report.get("person", person) == person
    ]
    yield {
        "event": "start",
        "person": person,
        "adapter": adapter,
        "cache": document.get("cache"),
        "revision": document.get("revision"),
        "confirmed": False,
    }
    for source in sources:
        if cancel is not None and cancel.is_set():
            yield {"event": "cancelled", "person": person, "confirmed": False}
            return
        if source["person"] != person:
            continue
        yield {"event": "source", "source": source, "confirmed": False}
    words = []
    if sources:
        words.append(
            (
                "Completed local report records for "
                if metadata_only
                else "Unconfirmed guess based on local report metadata for "
            )
            + person
            + "."
        )
        for source in sources:
            words.append(
                "Source " + str(source["job"]) + " (" + str(source["task"]) + ")."
            )
    else:
        words.append(
            (
                "No completed local report metadata for "
                if metadata_only
                else "Unconfirmed guess: no completed local report metadata for "
            )
            + person
            + "."
        )
    words.append("This is not a diagnosis and not a confirmed fact.")
    pieces = []
    for index, word in enumerate(words):
        if cancel is not None and cancel.is_set():
            yield {"event": "cancelled", "person": person, "confirmed": False}
            return
        piece = word if index == 0 else " " + word
        pieces.append(piece)
        yield {"event": "token", "text": piece, "confirmed": False}
    if cancel is not None and cancel.is_set():
        yield {"event": "cancelled", "person": person, "confirmed": False}
        return
    yield {
        "event": "done",
        "person": person,
        "answer": "".join(pieces),
        "sources": sources,
        "adapter": adapter,
        "cache": document.get("cache"),
        "revision": document.get("revision"),
        "confirmed": False,
        "kind": "report_metadata" if metadata_only else "model_guess",
        "actions": [],
    }


def stream(root, person, question, backend=None, store=None, cancel=None):
    return list(
        stream_events(
            root, person, question, backend=backend, store=store, cancel=cancel
        )
    )
