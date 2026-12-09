"""Profile-scoped SQLite FTS5 index over local report metadata.

Each profile owns a separate database under Projects/Launcher/<person>/.dna/.
Queries always open only that profile's database, so hits cannot cross profiles.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3
import time
import unicodedata

import report_meta_access
import report_metadata

_TOKEN = re.compile(r"[\w]{2,}", re.UNICODE)
_INDEX_FORMAT = "3"
_STOP = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "this",
    "that",
    "which",
    "what",
    "when",
    "where",
    "who",
    "how",
    "are",
    "is",
    "was",
    "were",
    "have",
    "has",
    "had",
    "does",
    "did",
    "can",
    "could",
    "should",
    "would",
    "about",
    "into",
    "over",
    "under",
    "reports",
    "report",
    "exist",
    "exists",
    "profile",
    "local",
    "welche",
    "welchen",
    "diese",
    "dieser",
    "gibt",
    "laut",
    "eine",
    "einen",
    "oder",
    "nicht",
}


def _profile_dir(root, person):
    if not report_metadata.valid_identifier(person):
        raise report_metadata.ReportMetaError("invalid_person", "Invalid profile id.")
    return Path(root) / "Projects" / "Launcher" / person


def db_path(root, person):
    return _profile_dir(root, person) / ".dna" / "report-fts.sqlite"


def _index_path(root, person):
    path = db_path(root, person)
    profile = path.parent.parent
    for candidate in (
        profile.parent.parent,
        profile.parent,
        profile,
        path.parent,
        path,
        *(
            path.with_name(path.name + suffix)
            for suffix in ("-journal", "-wal", "-shm")
        ),
    ):
        if report_metadata._link(candidate):
            raise report_metadata.ReportMetaError(
                "index_link", "Linked report index paths are not supported."
            )
    return path


@contextmanager
def _connect(path):
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    location = path if path is not None else ":memory:"
    with closing(sqlite3.connect(location, timeout=20)) as db, db:
        db.row_factory = sqlite3.Row
        # A search and the index revision it reports must share a transaction.
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
        )
        db.execute(
            """
        CREATE VIRTUAL TABLE IF NOT EXISTS report_fts USING fts5(
            job UNINDEXED,
            task UNINDEXED,
            body,
            tokenize = 'porter unicode61'
        )
        """
        )
        yield db


def _fts_query(raw):
    tokens = []
    # unicode61 folds the Turkish dotted capital I to 'i' without splitting the word.
    normalized = (
        unicodedata.normalize("NFC", str(raw or "")).lower().replace("i\u0307", "i")
    )
    for match in _TOKEN.finditer(normalized):
        cleaned = match.group()
        if cleaned in _STOP or not any(letter.isalnum() for letter in cleaned):
            continue
        if cleaned not in tokens:
            tokens.append(cleaned)
        if len(tokens) >= 12:
            break
    if not tokens:
        return ""
    # OR keeps ordinary question text usable; ranked by bm25.
    return " OR ".join('"' + token + '"' for token in tokens)


def _document_rows(document):
    rows = []
    for report in document.get("reports") or []:
        job = str(report.get("job") or "")
        task = str(report.get("task") or "")
        parts = [
            "job " + job,
            "task " + task,
            "person " + str(document.get("person") or ""),
        ]
        for artifact in report.get("artifacts") or []:
            if isinstance(artifact, dict) and artifact.get("name"):
                parts.append("artifact " + str(artifact["name"]))
        completed = report.get("completed")
        if completed:
            parts.append("completed " + str(completed))
        body = unicodedata.normalize("NFC", "\n".join(parts))
        rows.append({"job": job, "task": task, "body": body})
    return rows


def sync(root, person, backend=None, store=None):
    """Rebuild the profile FTS index when the report revision changes."""
    path = _index_path(root, person)
    with _connect(path) as db:
        document = report_meta_access.cached_read(
            root, person, backend=backend, store=store
        )
        return _sync(db, path, person, document)


def _current_index(db, path, person, revision):
    meta = dict(
        db.execute("SELECT key, value FROM meta WHERE key IN ('revision', 'indexed')")
    )
    if meta.get("revision") != _INDEX_FORMAT + ":" + revision:
        return None
    try:
        indexed = int(meta["indexed"])
    except (KeyError, ValueError):
        return None
    if indexed < 0:
        return None
    return {
        "person": person,
        "revision": revision,
        "indexed": indexed,
        "changed": False,
        "path": str(path),
    }


def _sync(db, path, person, document):
    revision = str(document.get("revision") or "")
    current = _current_index(db, path, person, revision)
    if current is not None:
        return current
    index_stamp = _INDEX_FORMAT + ":" + revision
    db.execute("DELETE FROM report_fts")
    rows = _document_rows(document)
    db.executemany(
        "INSERT INTO report_fts(job, task, body) VALUES (?, ?, ?)",
        [(row["job"], row["task"], row["body"]) for row in rows],
    )
    db.executemany(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        [("revision", index_stamp), ("indexed", str(len(rows)))],
    )
    return {
        "person": person,
        "revision": revision,
        "indexed": len(rows),
        "changed": True,
        "path": str(path),
    }


def _unlink_retry(path):
    last = None
    for _ in range(8):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError as error:
            last = error
            time.sleep(0.05)
    if last is not None:
        raise last


def drop(root, person):
    """Remove the profile's FTS database entirely."""
    path = _index_path(root, person)
    _unlink_retry(path)
    _unlink_retry(Path(str(path) + "-journal"))
    _unlink_retry(Path(str(path) + "-wal"))
    _unlink_retry(Path(str(path) + "-shm"))
    return {"person": person, "removed": True, "path": str(path)}


def _hits(db, person, match, count):
    if not match:
        return []
    return [
        {
            "person": person,
            "job": row["job"],
            "task": row["task"],
            "snippet": row["excerpt"][:240],
            "score": float(row["rank"]),
        }
        for row in db.execute(
            """
            SELECT job, task, snippet(report_fts, 2, '', '', ' … ', 24) AS excerpt, bm25(report_fts) AS rank
            FROM report_fts
            WHERE report_fts MATCH ?
            ORDER BY rank, job
            LIMIT ?
            """,
            (match, count),
        )
    ]


def _read_current_index(path, person, revision, match, count):
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect(
            path.absolute().as_uri() + "?mode=ro", uri=True, timeout=20
        )
    except sqlite3.OperationalError:
        if not path.is_file():
            return None
        raise
    with closing(connection) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
            return None
        info = _current_index(db, path, person, revision)
        if info is not None:
            return info, _hits(db, person, match, count)
    return None


def _search_index(path, person, read_revision, read_document, match, count):
    if path is not None and path.is_file():
        indexed = _read_current_index(path, person, read_revision(), match, count)
        if indexed is not None:
            return indexed
    with _connect(path) as db:
        # Another request may have rebuilt the index while we waited.
        info = _sync(db, path, person, read_document())
        return info, _hits(db, person, match, count)


def search(root, person, query, limit=8, backend=None, store=None):
    """Return FTS hits for one profile only."""
    if not report_metadata.valid_identifier(person):
        raise report_metadata.ReportMetaError("invalid_person", "Invalid profile id.")
    text = str(query or "").strip()
    if not text:
        raise report_metadata.ReportMetaError("empty_query", "Enter a search query.")
    try:
        count = max(1, min(int(limit), 20))
    except (ValueError, TypeError, OverflowError) as error:
        raise report_metadata.ReportMetaError(
            "invalid_limit", "Invalid report search limit."
        ) from error
    path = _index_path(root, person)
    match = _fts_query(text)
    selected = report_metadata.reader_backend(backend)

    def read_document():
        return report_meta_access.cached_read(
            root, person, backend=selected, store=store
        )

    def read_revision():
        if selected == "rust":
            # A caller requesting Rust must still receive its explicit reader errors.
            return str(read_document().get("revision") or "")
        return report_meta_access.revision(root, person)

    try:
        info, hits = _search_index(
            path, person, read_revision, read_document, match, count
        )
        index_storage = "disk"
    except sqlite3.DatabaseError as error:
        primary_code = getattr(error, "sqlite_errorcode", 0) & 0xFF
        if primary_code not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            raise
        # Report files are authoritative. Keep the damaged index intact and
        # answer from an isolated, temporary index for this profile.
        info, hits = _search_index(
            None, person, read_revision, read_document, match, count
        )
        index_storage = "memory"
    return {
        "schema": 1,
        "person": person,
        "query": text[:200],
        "revision": info["revision"],
        "indexed": info["indexed"],
        "index_storage": index_storage,
        "hits": hits,
        "sources": [
            {"person": person, "job": hit["job"], "task": hit["task"]} for hit in hits
        ],
    }
