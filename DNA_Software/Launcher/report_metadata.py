"""Read-only report metadata with an explicit Rust path and Python fallback.

The Rust binary `dna-report-meta` and `collect()` share one JSON shape.
`read()` prefers Rust when the binary is present and its payload matches
`collect()`. A missing binary, a crash, or a payload mismatch returns the
Python result and records why.
"""

from pathlib import Path
import json
import os
import re
import stat
import subprocess

MAX_BYTES = 2 * 1024 * 1024
MAX_ARTIFACTS = 1000
_IDENT = re.compile(r"[A-Za-z0-9_-]{1,120}\Z")
_RESERVED = re.compile(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")


class ReportMetaError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def valid_identifier(value):
    return (
        isinstance(value, str)
        and _IDENT.fullmatch(value) is not None
        and _RESERVED.fullmatch(value) is None
    )


def _link(path):
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _file_error(job, code, message):
    return {"job": job, "code": code, "message": message}


def _optional_string(payload, key, job):
    if key not in payload or payload[key] is None:
        return None
    if not isinstance(payload[key], str):
        raise ReportMetaError(
            "invalid_field",
            "Report metadata field is missing or has the wrong type",
        )
    return payload[key]


def _artifacts(payload, job):
    if "artifacts" not in payload:
        return []
    items = payload["artifacts"]
    if not isinstance(items, list):
        raise ReportMetaError(
            "invalid_field",
            "Report metadata field is missing or has the wrong type",
        )
    if len(items) > MAX_ARTIFACTS:
        raise ReportMetaError("too_many", "Report lists more than 1000 artifacts")
    artifacts = []
    for item in items:
        if not isinstance(item, dict):
            raise ReportMetaError(
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            )
        raw_name = item.get("name")
        name = raw_name.replace("\\", "/") if isinstance(raw_name, str) else ""
        if (
            ":" in name
            or "\x00" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
        ):
            raise ReportMetaError(
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            )
        size = item.get("bytes")
        if type(size) is not int or size < 0:
            raise ReportMetaError(
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            )
        digest = item.get("sha256")
        artifact = {"name": name, "bytes": size}
        if digest is not None:
            if not isinstance(digest, str) or _SHA.fullmatch(digest) is None:
                raise ReportMetaError(
                    "invalid_field",
                    "Report metadata field is missing or has the wrong type",
                )
            artifact["sha256"] = digest
        artifacts.append(artifact)
    artifacts.sort(key=lambda row: row["name"])
    return artifacts


def _read_job(profile, job):
    job_dir = profile / job
    if _link(job_dir):
        return _file_error(job, "symlink", "Report path is a symbolic link")
    if not job_dir.is_dir():
        return None
    results = job_dir / "Results"
    report_path = results / "local-analysis-report.json"
    if _link(results) or _link(report_path):
        return _file_error(job, "symlink", "Report path is a symbolic link")
    if not report_path.is_file():
        return None
    try:
        if report_path.stat().st_size > MAX_BYTES:
            return _file_error(job, "too_large", "Report metadata exceeds 2 MiB")
        with report_path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except OSError:
        return _file_error(job, "unreadable", "Report metadata could not be read")
    if len(raw) > MAX_BYTES:
        return _file_error(job, "too_large", "Report metadata exceeds 2 MiB")
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return _file_error(job, "invalid_json", "Report metadata is not valid JSON")
    if not isinstance(payload, dict):
        return _file_error(job, "not_object", "Report metadata must be a JSON object")
    recorded = payload.get("person")
    if recorded is not None and recorded != profile.name:
        return _file_error(
            job,
            "person_mismatch",
            "Report person does not match the requested profile",
        )
    recorded_job = payload.get("job")
    if recorded_job is not None and recorded_job != job:
        return _file_error(job, "job_mismatch", "Report job does not match its folder")
    try:
        task = payload.get("task")
        if not isinstance(task, str):
            raise ReportMetaError(
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            )
        artifacts = _artifacts(payload, job)
        return {
            "job": job,
            "task": task,
            "completed": _optional_string(payload, "completed", job),
            "profile_uuid": _optional_string(payload, "profile_uuid", job),
            "review": _optional_string(payload, "review", job),
            "kind": _optional_string(payload, "kind", job),
            "artifact_count": len(artifacts),
            "artifacts": artifacts,
        }
    except ReportMetaError as error:
        return _file_error(job, error.code, str(error))


def collect(root, person):
    """Return report metadata without starting Rust."""
    if not valid_identifier(person):
        raise ReportMetaError("invalid_person", "Invalid managed identifier")
    root = Path(root)
    if not root.is_dir():
        raise ReportMetaError("root_missing", "Workspace root is not a directory")
    projects = root / "Projects"
    launcher = projects / "Launcher"
    profile = launcher / person
    for path in (projects, launcher, profile):
        if _link(path):
            raise ReportMetaError(
                "profile_symlink", "Profile path must not be a symbolic link"
            )
    reports = []
    errors = []
    if profile.is_dir():
        for job_path in sorted(profile.iterdir(), key=lambda item: item.name):
            job = job_path.name
            if not valid_identifier(job):
                continue
            row = _read_job(profile, job)
            if row is None:
                continue
            if "code" in row and "task" not in row:
                errors.append(row)
            else:
                reports.append(row)
    reports.sort(key=lambda row: row["job"])
    errors.sort(key=lambda row: (row["job"], row["code"]))
    return {"schema": 1, "person": person, "reports": reports, "errors": errors}


def _executable(path):
    """Resolve the reader for this host, including shared Windows/WSL checkouts."""
    candidate = Path(path)
    if os.name == "nt" and candidate.suffix.lower() != ".exe":
        candidate = candidate.with_suffix(".exe")
    elif os.name != "nt" and candidate.suffix.lower() == ".exe":
        return None
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate
    return None


def binary_path():
    override = os.environ.get("DNA_REPORT_META_BIN", "")
    if override:
        return _executable(override)
    root = Path(__file__).resolve().parents[2]
    for relative in (
        "bin/dna-report-meta",
        "target/debug/dna-report-meta",
        "target/release/dna-report-meta",
    ):
        found = _executable(root / relative)
        if found is not None:
            return found
    return None


def _payload(document):
    return {
        "schema": document.get("schema"),
        "person": document.get("person"),
        "reports": document.get("reports"),
        "errors": document.get("errors"),
    }


def reader_backend(backend=None):
    selected = backend or os.environ.get("DNA_REPORT_META_BACKEND", "auto")
    if selected not in {"auto", "python", "rust"}:
        raise ReportMetaError("invalid_backend", "Unknown report metadata backend")
    return selected


def read(root, person, backend=None):
    """Read report metadata. `backend` is auto, python, or rust."""
    selected = reader_backend(backend)
    python_doc = collect(root, person)
    if selected == "python":
        python_doc["backend"] = "python"
        return python_doc
    binary = binary_path()
    if binary is None:
        if selected == "rust":
            raise ReportMetaError("rust_missing", "Rust report reader is not installed")
        python_doc["backend"] = "python"
        python_doc["fallback"] = "rust_binary_missing"
        return python_doc
    try:
        # This disable covers only the following call. The program is the
        # workspace dna-report-meta binary, shell is off, and --person is a
        # managed identifier. See docs/SECURITY_CHECKS.md.
        # bearer:disable python_lang_os_command_injection
        completed = subprocess.run(
            [str(binary), "--root", str(root), "--person", person],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        timed_out = isinstance(error, subprocess.TimeoutExpired)
        reason = "rust_timeout" if timed_out else "rust_unavailable"
        if selected == "rust":
            message = (
                "Rust report reader timed out"
                if timed_out
                else "Rust report reader could not be started"
            )
            raise ReportMetaError(reason, message) from error
        python_doc.update(backend="python-fallback", fallback=reason)
        return python_doc
    if completed.returncode != 0:
        if selected == "rust":
            raise ReportMetaError(
                "rust_failed",
                completed.stderr.decode("utf-8", errors="replace")[:400]
                or completed.stdout.decode("utf-8", errors="replace")[:400]
                or "Rust report reader failed",
            )
        python_doc["backend"] = "python-fallback"
        python_doc["fallback"] = "rust_failed"
        python_doc["rust_exit"] = completed.returncode
        return python_doc
    try:
        rust_doc = json.loads(completed.stdout.decode("utf-8"))
        if not isinstance(rust_doc, dict):
            raise ValueError("Expected a JSON object")
    except (ValueError, RecursionError) as error:
        if selected == "rust":
            raise ReportMetaError(
                "rust_failed", "Rust report reader returned invalid JSON"
            ) from error
        python_doc["backend"] = "python-fallback"
        python_doc["fallback"] = "rust_failed"
        return python_doc
    if _payload(rust_doc) != _payload(python_doc):
        if selected == "rust":
            raise ReportMetaError(
                "rust_python_mismatch",
                "Rust and Python report metadata differ",
            )
        python_doc["backend"] = "python-fallback"
        python_doc["fallback"] = "rust_mismatch"
        return python_doc
    rust_doc["backend"] = "rust"
    return rust_doc
