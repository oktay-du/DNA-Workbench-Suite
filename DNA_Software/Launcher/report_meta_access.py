"""Profile-scoped RAM cache and a local source-cited query over report metadata.

The cache stores the document returned by report_metadata.read. A hit is
valid only for the same profile and the same file revision. Python remains
available by passing backend="python". The query adapter does not call a
model and does not turn report metadata into a diagnosis.
"""

from pathlib import Path
import copy
import hashlib
import threading

import report_metadata

SCOPE = "reports.metadata"
_CACHE = None
_CACHE_LOCK = threading.Lock()


def revision(root, person):
    """Fingerprint completed report JSON files for one profile."""
    if not report_metadata.valid_identifier(person):
        return "invalid"
    profile = Path(root) / "Projects" / "Launcher" / person
    parts = []
    if profile.is_symlink():
        parts.append("symlink")
    elif profile.is_dir():
        for job_path in sorted(profile.iterdir(), key=lambda item: item.name):
            if job_path.is_symlink() or not report_metadata.valid_identifier(
                job_path.name
            ):
                continue
            report = job_path / "Results" / "local-analysis-report.json"
            if report.is_symlink() or not report.is_file():
                continue
            digest = hashlib.sha256(report.read_bytes()).hexdigest()
            parts.append(job_path.name + ":" + digest)
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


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
        selected = backend or "auto"
        workspace = str(Path(root).resolve())
        stamp = revision(root, person)
        key = (workspace, person, SCOPE, stamp, selected)
        with self._lock:
            cached = self._items.get(key)
            if cached is not None:
                self._touch(key)
                document = copy.deepcopy(cached)
                document["cache"] = "hit"
                return document
        document = report_metadata.read(root, person, backend=backend)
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
    }
