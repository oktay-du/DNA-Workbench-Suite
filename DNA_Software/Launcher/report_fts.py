"""Profile-scoped SQLite FTS5 index over local report metadata.

Each profile owns a separate database under Projects/Launcher/<person>/.dna/.
Queries always open only that profile's database, so hits cannot cross profiles.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import re
import sqlite3
import time

import report_meta_access
import report_metadata

_TOKEN = re.compile(r"[\w]{2,}", re.UNICODE)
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


def _connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    # DELETE journal avoids lingering -wal/-shm handles on Windows test cleanup.
    db.execute("PRAGMA journal_mode=DELETE")
    db.execute("PRAGMA synchronous=NORMAL")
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
    return db


def _fts_query(raw):
    tokens = []
    for token in _TOKEN.findall(str(raw or "").casefold()):
        cleaned = token.replace('"', "")
        if len(cleaned) < 2 or cleaned in _STOP:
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
        body = "\n".join(parts)
        rows.append({"job": job, "task": task, "body": body})
    return rows


def sync(root, person, backend=None, store=None):
    """Rebuild the profile FTS index when the report revision changes."""
    document = report_meta_access.cached_read(
        root, person, backend=backend, store=store
    )
    path = db_path(root, person)
    revision = str(document.get("revision") or "")
    with closing(_connect(path)) as db:
        current = db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()
        if current and current["value"] == revision:
            return {
                "person": person,
                "revision": revision,
                "indexed": int(
                    db.execute("SELECT count(*) AS n FROM report_fts").fetchone()["n"]
                ),
                "changed": False,
                "path": str(path),
            }
        db.execute("DELETE FROM report_fts")
        rows = _document_rows(document)
        db.executemany(
            "INSERT INTO report_fts(job, task, body) VALUES (?, ?, ?)",
            [(row["job"], row["task"], row["body"]) for row in rows],
        )
        db.execute(
            "INSERT INTO meta(key, value) VALUES('revision', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (revision,),
        )
        db.commit()
        return {
            "person": person,
            "revision": revision,
            "indexed": len(rows),
            "changed": True,
            "path": str(path),
        }


def _unlink_retry(path):
    if not path.is_file():
        return
    last = None
    for _ in range(8):
        try:
            path.unlink()
            return
        except OSError as error:
            last = error
            time.sleep(0.05)
    if last is not None:
        raise last


def drop(root, person):
    """Remove the profile's FTS database entirely."""
    path = db_path(root, person)
    if path.is_file():
        with closing(_connect(path)) as db:
            db.execute("DELETE FROM report_fts")
            db.execute("DELETE FROM meta")
            db.commit()
        _unlink_retry(path)
    _unlink_retry(Path(str(path) + "-wal"))
    _unlink_retry(Path(str(path) + "-shm"))
    return {"person": person, "removed": True, "path": str(path)}


def search(root, person, query, limit=8, backend=None, store=None):
    """Return FTS hits for one profile only."""
    if not report_metadata.valid_identifier(person):
        raise report_metadata.ReportMetaError("invalid_person", "Invalid profile id.")
    text = str(query or "").strip()
    if not text:
        raise report_metadata.ReportMetaError("empty_query", "Enter a search query.")
    info = sync(root, person, backend=backend, store=store)
    match = _fts_query(text)
    hits = []
    if match:
        with closing(_connect(db_path(root, person))) as db:
            for row in db.execute(
                """
                SELECT job, task, body, bm25(report_fts) AS rank
                FROM report_fts
                WHERE report_fts MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (match, max(1, min(int(limit), 20))),
            ):
                hits.append(
                    {
                        "person": person,
                        "job": row["job"],
                        "task": row["task"],
                        "snippet": row["body"][:240],
                        "score": float(row["rank"]),
                    }
                )
    return {
        "schema": 1,
        "person": person,
        "query": text[:200],
        "revision": info["revision"],
        "indexed": info["indexed"],
        "hits": hits,
        "sources": [
            {"person": person, "job": hit["job"], "task": hit["task"]} for hit in hits
        ],
    }
