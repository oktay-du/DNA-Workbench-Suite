import security_sql

"""Read legacy metadata through a bounded mapping; original evidence stays intact."""
from pathlib import Path
import functools, json, sqlite3, contextlib


@functools.lru_cache(maxsize=1)
def layout():
    return json.loads(
        Path(__file__).with_name("legacy-layout.json").read_text(encoding="utf-8")
    )


def relative(value):
    if not isinstance(value, str):
        return value
    mapping = layout()["directories"] | layout()["files"]
    separator = "\\" if "\\" in value else "/"
    parts = value.replace("\\", "/").split("/")
    result = []
    original = False
    for part in parts:
        result.append(part if original else mapping.get(part, part))
        if part in ("Imports", "Launcher_Importe"):
            original = True
    return separator.join(result)


def path(value, root):
    if not isinstance(value, str):
        return value
    normalized = value.replace("\\", "/")
    prefix = str(root).replace("\\", "/").rstrip("/") + "/"
    if normalized.lower().startswith(prefix.lower()):
        return relative(value)
    if normalized.split("/")[0] in (
        "Profiles",
        "DNA_Software",
        "Projects",
        *layout()["directories"],
    ):
        return relative(value)
    return value


_updated = set()

# These are evidence values/IDs in the source-store and comparison calls tables,
# not workspace paths. Valid sample/contig names may contain slashes and words
# from the old UI; never reinterpret or translate them as directories.
CALL_EVIDENCE_COLUMNS = {
    "file_id",
    "sample",
    "build",
    "chrom",
    "pos",
    "ref",
    "alt",
    "gt",
    "dp",
    "gq",
    "filter",
    "info_dp",
    "source",
    "rsid",
    "high",
    "valid",
}


def path_candidates(columns, root):
    """Filter in SQLite before transferring possible paths to Python.

    The existing path() function remains the authority for actual changes.
    Normal genotype/text cells cannot be workspace paths. Scan each table once
    rather than loading every TEXT column separately into the Python process.
    """
    normalized_root = str(root).replace("\\", "/")
    if not normalized_root.startswith("/") and normalized_root[1:2] != ":":
        return " OR ".join(
            "typeof(" + security_sql.identifier(column) + ")='text'"
            for column in columns
        ), []
    prefixes = ("Profiles", "DNA_Software", "Projects", *layout()["directories"])
    clauses, parameters = [], []
    for column in columns:
        field = security_sql.identifier(column)
        normalized = "replace(" + field + ",char(92),'/')"
        first = "substr(" + normalized + ",1,instr(" + normalized + "||'/','/')-1)"
        clauses.append(
            "(typeof("
            + field
            + ")='text' AND (substr("
            + normalized
            + ",1,1)='/' OR substr("
            + normalized
            + ",2,1)=':' OR "
            + first
            + " IN ("
            + ",".join("?" for _ in prefixes)
            + ")))"
        )
        parameters.extend(prefixes)
    return " OR ".join(clauses), parameters


def candidate_query(table, columns, root):
    # Only validated schema identifiers enter SQL. Prefixes and updates stay bound.
    if not 1 <= len(columns) <= 64:
        raise ValueError("Invalid migration column count")
    projection = ",".join(map(security_sql.identifier, columns))
    where, parameters = path_candidates(columns, root)
    return " ".join(
        (
            "SELECT rowid,",
            projection,
            "FROM",
            security_sql.identifier(table),
            "WHERE",
            where,
        )
    ), parameters


def database(connection, root):
    """Upgrade only stored app paths, backing up the database before its first edit."""
    info = connection.execute("PRAGMA database_list").fetchone()
    file = info[2]
    if not file or file in _updated:
        return
    changes = []
    for (table,) in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ):
        try:
            security_sql.identifier(table)
        except ValueError:
            continue
        columns = [
            row[1]
            for row in connection.execute(
                "SELECT * FROM pragma_table_info(?)", (table,)
            )
            if "TEXT" in row[2].upper()
        ]
        safe_columns = []
        for column in columns:
            if (
                table.casefold() == "calls"
                and column.casefold() in CALL_EVIDENCE_COLUMNS
            ):
                continue
            try:
                security_sql.identifier(column)
            except ValueError:
                continue
            safe_columns.append(column)
        # Keep bind counts below older SQLite limits, even for wide tables.
        for offset in range(0, len(safe_columns), 64):
            columns = safe_columns[offset : offset + 64]
            query, parameters = candidate_query(table, columns, root)
            for row in connection.execute(query, parameters):
                rowid = row[0]
                for column, value in zip(columns, row[1:]):
                    updated = path(value, root)
                    if updated != value:
                        changes.append((table, column, rowid, updated))
    if changes:
        backup = Path(file).with_name(Path(file).name + ".before-english-migration.bak")
        if not backup.exists():
            with contextlib.closing(sqlite3.connect(backup)) as target:
                connection.backup(target)
        for table, column, rowid, value in changes:
            query = " ".join(
                (
                    "UPDATE",
                    security_sql.identifier(table),
                    "SET",
                    security_sql.identifier(column),
                    "=? WHERE rowid=?",
                )
            )
            connection.execute(
                query,
                (value, rowid),
            )
        connection.commit()
    _updated.add(file)
