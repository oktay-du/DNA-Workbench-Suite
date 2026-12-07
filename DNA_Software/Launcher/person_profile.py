"""Personal metadata is independent of computed DNA evidence and family links."""

import base64, datetime, hashlib, re
import portable_json as json
import family, profile_identity

FIELDS = {
    "name",
    "birth_date",
    "death_date",
    "residence",
    "birth_place",
    "notes",
    "chromosomes",
    "pronunciation",
    "occupation",
}


def _read(db, person):
    db.execute(
        "CREATE TABLE IF NOT EXISTS profile_details(person TEXT PRIMARY KEY,data TEXT NOT NULL)"
    )
    row = db.execute(
        "SELECT label,synthetic FROM people WHERE id=?", (person,)
    ).fetchone()
    if not row:
        raise ValueError("Unknown profile / Unknown profile")
    detail = db.execute(
        "SELECT data FROM profile_details WHERE person=?", (person,)
    ).fetchone()
    data = json.loads(detail[0]) if detail else {}
    data.update(person=person, name=row[0], hypothetical=bool(row[1]))
    data.pop("identity", None)  # Older records included a copy of the identity.
    return data


def read(person):
    with family.connect() as db:
        data = _read(db, person)
        data["identity"] = profile_identity.ensure(person, db=db)
    return data


def _write(db, person, data):
    db.execute(
        "INSERT OR REPLACE INTO profile_details VALUES(?,?)",
        (person, json.dumps(data, ensure_ascii=False)),
    )
    return profile_identity.touch(person, db=db)


def save(person, values):
    if set(values) - FIELDS:
        raise ValueError("Unknown profile fields")
    cleaned = {}
    for key, value in values.items():
        if not isinstance(value, str) or len(value) > 10000:
            raise ValueError("Invalid profile value")
        value = value.strip()
        if key.endswith("_date") and value:
            datetime.date.fromisoformat(value)
        if key == "name" and not value:
            raise ValueError("Name required / Name erforderlich")
        if key == "chromosomes" and value not in ("", "Unknown", "XX", "XY", "Other"):
            raise ValueError("Invalid chromosome description")
        cleaned[key] = value
    with family.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        profile_identity.assert_writable(person)
        data = _read(db, person)
        data.update(cleaned, updated=profile_identity.now())
        if "name" in cleaned:
            db.execute("UPDATE people SET label=? WHERE id=?", (data["name"], person))
        data["identity"] = _write(db, person, data)
    return data


def photo(person, data_url):
    match = re.fullmatch(
        r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=\r\n]+)", data_url
    )
    if not match:
        raise ValueError("Use a PNG or JPEG photo / PNG or JPEG photo")
    raw = base64.b64decode(match[2], validate=True)
    if not 0 < len(raw) <= 3 * 1024 * 1024:
        raise ValueError("Photo limit: 3 MB")
    if not (
        raw.startswith(b"\x89PNG\r\n\x1a\n")
        if match[1] == "png"
        else raw.startswith(b"\xff\xd8\xff")
    ):
        raise ValueError("Invalid image header")
    digest = hashlib.sha256(raw).hexdigest()
    with family.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        profile_identity.assert_writable(person)
        data = _read(db, person)
        data.update(photo=data_url, photo_sha256=digest)
        _write(db, person, data)
    return {"person": person, "photo_sha256": digest}
