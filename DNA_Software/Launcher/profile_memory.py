"""Explicitly saved local AI context attached to one managed profile."""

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


def entries(person):
    person = security_paths.identifier(person)
    with family.connect() as db:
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
