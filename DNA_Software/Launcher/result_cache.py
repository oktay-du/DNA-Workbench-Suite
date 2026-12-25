"""Exact, selection-scoped reuse of completed analyses. Never runs tools on lookup."""

from pathlib import Path
import hashlib, json, os, stat
import security_paths

# Imports, activation, exports and service launches are actions, never cached tests.
ACTIONS = {
    "import",
    "archive_index",
    "variant_index",
    "profile_activate",
    "profile_refresh",
    "export",
    "report",
}
MAX_INVENTORY = 20000
HASH_LIMIT = 1024 * 1024
METADATA_LIMIT = 8 * 1024 * 1024
APP_VERSION = json.loads(
    Path(__file__).with_name("install-lock.json").read_text(encoding="utf-8")
)["app_version"]


def eligible(task):
    return task.get("kind") == "analysis" and task["id"] not in ACTIONS


def _stamp(metadata):
    ctime_ns = metadata.st_ctime_ns if os.name == "nt" else 0
    return metadata.st_size, metadata.st_mtime_ns, ctime_ns, metadata.st_ino


def _file_state(path, hashes=None):
    before = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Cached inputs and outputs must be regular files")
    data = {"bytes": before.st_size, "mtime_ns": before.st_mtime_ns}
    if before.st_size <= HASH_LIMIT:
        identity = (before.st_dev, *_stamp(before)) if before.st_ino else None
        if hashes is not None and identity in hashes:
            data["sha256"] = hashes[identity]
            return data
        with path.open("rb") as stream:
            content = stream.read(before.st_size + 1)
        if len(content) != before.st_size or _stamp(before) != _stamp(
            path.stat(follow_symlinks=False)
        ):
            raise ValueError("Cached file changed during inspection")
        data["sha256"] = hashlib.sha256(content).hexdigest()
        if hashes is not None and identity is not None:
            hashes[identity] = data["sha256"]
    else:
        ctime_ns = before.st_ctime_ns if os.name == "nt" else 0
        data["revision"] = [before.st_dev, before.st_ino, ctime_ns]
    return data


def _tree(folder):
    """List regular files without traversing links or unbounded directory trees."""
    files, pending = [], [folder]
    count = 0
    complete = True
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    count += 1
                    if count > MAX_INVENTORY:
                        return sorted(files), False
                    path = Path(entry.path)
                    try:
                        if entry.is_symlink() or path.is_junction():
                            complete = False
                        elif entry.is_dir(follow_symlinks=False):
                            pending.append(path)
                        elif entry.is_file(follow_symlinks=False):
                            files.append(path)
                        else:
                            complete = False
                    except OSError:
                        complete = False
        except OSError:
            complete = False
    return sorted(files), complete


def _metadata(folder, name):
    path = security_paths.contained(folder, name)
    with path.open("rb") as stream:
        raw = stream.read(METADATA_LIMIT + 1)
    if len(raw) > METADATA_LIMIT:
        raise ValueError("Cache metadata exceeds the supported size")
    value = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Cache metadata must be an object")
    return value


def fingerprint(root, person, task, values):
    files = []
    complete = True
    hashes = {}

    def file(p, field):
        nonlocal complete
        try:
            p = security_paths.local_path(p)
            files.append({"field": field, "path": str(p), **_file_state(p, hashes)})
            return p
        except (OSError, ValueError):
            complete = False
            files.append({"field": field, "path": str(p), "missing": True})
            return None

    def companions(path, field):
        suffix = path.suffix.lower()
        if suffix == ".pgen":
            compressed = path.with_suffix(".pvar.zst")
            file(path.with_suffix(".psam"), field)
            file(
                compressed if compressed.is_file() else path.with_suffix(".pvar"), field
            )
            index = path.with_name(path.name + ".pgi")
            if index.exists() or index.is_symlink():
                file(index, field)
        extensions = {
            ".bam": (".bai", ".csi"),
            ".cram": (".crai", ".csi"),
            ".bcf": (".csi",),
            ".fa": (".fai",),
            ".fasta": (".fai",),
            ".fna": (".fai",),
        }.get(suffix, ())
        name = path.name.lower()
        if name.endswith((".vcf.gz", ".vcf.bgz")):
            extensions = (".tbi", ".csi")
        elif suffix in (".gz", ".bgz") and path.with_suffix("").suffix.lower() in (
            ".fa",
            ".fasta",
            ".fna",
        ):
            extensions = (".fai", ".gzi")
        for extension in extensions:
            candidates = [path.with_name(path.name + extension)]
            if suffix in (".bam", ".cram"):
                candidates.append(path.with_suffix(extension))
            for candidate in candidates:
                if candidate.exists() or candidate.is_symlink():
                    file(candidate, field)

    for f in task.get("fields", []):
        if f["kind"] not in ("file", "folder"):
            continue
        value = values.get(f["key"])
        paths = value if isinstance(value, list) else [value]
        for p in paths:
            if not p:
                continue
            if f["kind"] == "file":
                path = file(p, f["key"])
                if path is not None:
                    companions(path, f["key"])
            else:
                try:
                    folder = security_paths.local_path(p)
                except (OSError, ValueError):
                    complete = False
                    continue
                tree, scanned = _tree(folder)
                complete = complete and scanned
                for item in tree:
                    file(item, f["key"])
    # Workflows with implicit profile inputs need the actual source state, not name/age.
    if task["id"] in (
        "profile_analyze",
        "profile_generate",
        "best_dataset",
        "research_synthesis",
        "avatar_pack",
        "storybook",
    ):
        import source_store

        for row in source_store.listing(person):
            if row.get("origin") != "own_generated":
                file(row["path"], "profile_source")
    context = None
    if task["id"] == "best_dataset":
        import best_assets, source_store

        context = {
            "assets": best_assets.snapshot(person)["assets"],
            "metadata": [
                {
                    k: r.get(k)
                    for k in (
                        "id",
                        "sha256",
                        "declared_version",
                        "measurement",
                        "qc_color",
                        "versions",
                    )
                }
                for r in source_store.listing(person)
                if r.get("origin") != "own_generated"
            ],
        }
    if task["id"] == "research_synthesis":
        import profile_documents, visual_store, person_profile

        context = {
            "facts": profile_documents.facts(person),
            "profile": {
                k: v
                for k, v in person_profile.read(person).items()
                if k in ("name", "residence", "birth_date")
            },
            "visual": visual_store.listing(person),
            "documents": [
                {k: r.get(k) for k in ("id", "sha256", "status", "updated")}
                for r in profile_documents.listing(person)
                if r["kind"] != "calculated_research"
                and "research_synthesis" not in r.get("provider", "")
            ],
        }
    if task["id"] == "storybook":
        import visual_store, person_profile, workflows

        context = {
            "ancestry": visual_store.listing(person),
            "profile": {
                k: v
                for k, v in person_profile.read(person).items()
                if k in ("name", "residence", "birth_date")
            },
            "inheritance": workflows.inheritance_latest(person),
            "artwork": __import__("story_art").fingerprint(person),
        }
    data = {
        "context": context,
        "schema": 3,
        "app_version": APP_VERSION,
        "person": person,
        "task": task["id"],
        "inputs": values,
        "files": files,
        "recipe": hashlib.sha256(
            json.dumps(task, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
    }
    if task["id"] in {"fastq_qc", "fastq_report"}:
        # Earlier adapters could report zero input reads for valid compressed files.
        data["fastp_recipe"] = 1
    return {
        "key": hashlib.sha256(
            json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "complete": complete,
        "state": data,
    }


def outputs_unchanged(folder, expected):
    """Resolve and stat each sealed artifact once; reject links, escapes and edits."""
    if not expected:
        return False
    for name, item in expected.items():
        path = security_paths.contained(folder / "Results", name.replace("\\", "/"))
        try:
            actual = _file_state(path)
        except (OSError, ValueError):
            return False
        if any(
            key not in item or item[key] != actual.get(key)
            for key in ("bytes", "mtime_ns")
        ):
            return False
        if any(
            key in item and item[key] != actual.get(key)
            for key in ("sha256", "revision")
        ):
            return False
    return True


def sealed_outputs_unchanged(folder, seal):
    if (
        not isinstance(seal, dict)
        or seal.get("schema") not in (1, 2)
        or seal.get("complete") is False
    ):
        return False
    items = seal.get("files")
    if (
        not isinstance(items, list)
        or not items
        or not all(
            isinstance(item, dict) and isinstance(item.get("name"), str)
            for item in items
        )
    ):
        return False
    expected = {item["name"].replace("\\", "/"): item for item in items}
    if seal["schema"] == 2 and (
        seal.get("complete") is not True
        or any(
            not isinstance(item.get("bytes"), int)
            or (item["bytes"] <= HASH_LIMIT and not isinstance(item.get("sha256"), str))
            for item in items
        )
    ):
        return False
    if len(expected) != len(items) or not outputs_unchanged(folder, expected):
        return False
    base = Path(folder) / "Results"
    paths, complete = _tree(base)
    return complete and set(expected) == {
        path.relative_to(base).as_posix() for path in paths
    }


def lookup(root, person, task, values, history=(), *, current=None):
    if current is None:
        current = fingerprint(root, person, task, values)
    result = {
        "key": current["key"],
        "complete": current["complete"],
        "previous": None,
        "status": "first_run",
        "verified": False,
    }
    if task["id"] == "profile_analyze":
        import source_store

        if not source_store.listing(person):
            result.update(status="no_imported_sources", complete=False)
            return result
    if not eligible(task):
        result["status"] = "action"
        return result
    if not current["complete"]:
        return result
    from workflow_sources import result_files

    known = {j["job"]: j for j in history}
    base = security_paths.profile_jobs(root, person)
    for path in base.glob("*/status.json"):
        try:
            job_id = security_paths.identifier(path.parent.name)
            if job_id in known:
                continue
            row = _metadata(base, f"{job_id}/status.json")
            if row.get("task") == task["id"]:
                known.setdefault(job_id, dict(row, job=job_id))
        except (ValueError, OSError):
            pass
    history = list(known.values())
    for job in sorted(
        history,
        key=lambda j: str(j.get("finished") or j.get("started") or ""),
        reverse=True,
    ):
        if job.get("task") != task["id"] or job.get("status") != "Complete":
            continue
        folder = security_paths.job(root, person, job["job"])
        try:
            req = _metadata(folder, "inputs.json")
            saved = req.get("result_identity")
            if not saved or not saved.get("complete") or saved["key"] != current["key"]:
                continue
            seal = _metadata(folder, "result-seal.json")
            if not sealed_outputs_unchanged(folder, seal):
                continue
            outputs = result_files(root, person, job["job"])
            # Recheck after the output scan in case an input changed in the meantime.
            original = fingerprint(root, person, task, req["inputs"])
            if not original["complete"] or original["key"] != saved["key"]:
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        result.update(
            previous=dict(job, artifacts=outputs), status="completed", verified=True
        )
        return result
    return result


def seal(folder):
    import durable_store

    folder = Path(folder)
    target = security_paths.contained(folder, "result-seal.json")
    rows = []
    try:
        safe_base = security_paths.contained(folder, "Results")
    except ValueError:
        complete = False
    else:
        paths, complete = _tree(safe_base)
        for path in paths:
            try:
                rows.append(
                    {
                        "name": path.relative_to(safe_base).as_posix(),
                        **_file_state(path),
                    }
                )
            except (OSError, ValueError):
                complete = False
    durable_store.write(target, {"schema": 2, "complete": complete, "files": rows})
