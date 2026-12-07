"""Explicitly saved local AI context attached to one managed profile."""

import contextlib
import datetime
import secrets

import family
import profile_identity
import security_paths

MAX_ENTRIES = 64
MAX_TEXT = 4000
KINDS = ("note", "exchange")


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS profile_ai_memory (
        id TEXT PRIMARY KEY, person TEXT NOT NULL, kind TEXT NOT NULL,
        text TEXT NOT NULL, job TEXT NOT NULL, updated TEXT NOT NULL
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS profile_ai_memory_person
        ON profile_ai_memory(person, updated DESC, id DESC)""")


def _owned(db, person):
    if not db.execute("SELECT 1 FROM people WHERE id=?", (person,)).fetchone():
        raise ValueError("Select an existing profile.")


def entries(person, *, db=None):
    person = security_paths.identifier(person)
    with family.connect() if db is None else contextlib.nullcontext(db) as db:
        schema(db)
        _owned(db, person)
        return [
            dict(row)
            for row in db.execute(
                """SELECT id, kind, text, job, updated FROM profile_ai_memory
                   WHERE person=? ORDER BY updated DESC, id DESC""",
                (person,),
            )
        ]


def backup_entries(value):
    """Validate the optional version-1 transfer field before activation."""
    if not isinstance(value, list) or len(value) > MAX_ENTRIES:
        raise ValueError("Invalid saved AI context in the profile backup.")
    rows = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError("Invalid saved AI context in the profile backup.")
        kind, text, job, updated = (
            entry.get(k) for k in ("kind", "text", "job", "updated")
        )
        if (
            kind not in KINDS
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > MAX_TEXT
            or not isinstance(job, str)
            or not isinstance(updated, str)
            or len(updated) > 64
        ):
            raise ValueError("Invalid saved AI context in the profile backup.")
        if job:
            security_paths.identifier(job)
        datetime.datetime.fromisoformat(updated)
        rows.append((kind, text, job, updated))
    return rows


def restore(db, person, rows):
    schema(db)
    _owned(db, person)
    db.execute("DELETE FROM profile_ai_memory WHERE person=?", (person,))
    db.executemany(
        "INSERT INTO profile_ai_memory VALUES (?,?,?,?,?,?)",
        ((secrets.token_hex(16), person, *row) for row in rows),
    )


def save(person, text, kind="note", entry="", job=""):
    person = security_paths.identifier(person)
    profile_identity.assert_writable(person)
    text = text.strip()
    if kind not in KINDS or not text or len(text) > MAX_TEXT:
        raise ValueError("Enter a note or saved exchange of up to 4,000 characters.")
    stamp = profile_identity.now()
    entry = security_paths.identifier(entry) if entry else ""
    job = security_paths.identifier(job) if job else ""
    with family.connect() as db:
        schema(db)
        db.execute("BEGIN IMMEDIATE")
        _owned(db, person)
        if entry:
            updated = db.execute(
                """UPDATE profile_ai_memory SET text=?, updated=?
                   WHERE person=? AND id=? AND kind=? AND job=?""",
                (text, stamp, person, entry, kind, job),
            )
            if updated.rowcount != 1:
                raise ValueError("No matching saved entry in this profile.")
        else:
            count = db.execute(
                "SELECT COUNT(*) FROM profile_ai_memory WHERE person=?", (person,)
            ).fetchone()[0]
            if count >= MAX_ENTRIES:
                raise ValueError("This profile already has 64 saved entries.")
            entry = secrets.token_hex(16)
            db.execute(
                "INSERT INTO profile_ai_memory VALUES (?,?,?,?,?,?)",
                (entry, person, kind, text, job, stamp),
            )
    return {"id": entry, "kind": kind, "text": text, "job": job, "updated": stamp}


def delete(person, entry):
    person = security_paths.identifier(person)
    profile_identity.assert_writable(person)
    entry = security_paths.identifier(entry)
    with family.connect() as db:
        schema(db)
        db.execute("PRAGMA secure_delete=ON")
        _owned(db, person)
        deleted = db.execute(
            "DELETE FROM profile_ai_memory WHERE person=? AND id=?", (person, entry)
        )
        if deleted.rowcount != 1:
            raise ValueError("No matching saved entry in this profile.")
    return {"deleted": entry}
