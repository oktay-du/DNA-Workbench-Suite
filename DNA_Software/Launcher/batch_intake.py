import security_paths

"""Explicit file selection → batch checks → reviewed profile storage → typed tools.

No startup scan, implicit archive import, inferred owner or fabricated tool result.
"""
from pathlib import Path
import contextlib, datetime, hashlib, json, os, re, shutil, threading, uuid
import fast_gzip as gzip
import suite_api, source_store, inspector

GUARD = threading.RLock()
ACTIVE = None
OWNER = None
BATCH_PROGRESS = (
    "person",
    "job",
    "created",
    "phase",
    "total",
    "done",
    "notice",
    "error",
)


def assert_idle():
    with GUARD:
        if ACTIVE and OWNER != threading.get_ident():
            raise ValueError("A batch preparation is running. Wait or cancel it first.")


def now():
    return datetime.datetime.now().astimezone().isoformat()


def atomic(p, v):
    import durable_store

    durable_store.write(p, v)


def location(person, job):
    if not re.fullmatch(r"intake_[a-f0-9]{32}", job):
        raise ValueError("Invalid batch ID")
    return suite_api.job_path(person, job)


def read(person, job, *, progress_only=False):
    p = location(person, job)
    value = None
    if progress_only:
        try:
            summary = json.loads((p / "status.json").read_text(encoding="utf-8"))
            progress = summary.get("batch") if isinstance(summary, dict) else None
            if (
                isinstance(progress, dict)
                and progress.get("job") == job
                and progress.get("person") == person
                and all(key in progress for key in ("phase", "total", "done"))
            ):
                value = progress
        except (OSError, ValueError, RecursionError):
            pass
    if value is None:
        value = json.loads((p / "batch.json").read_text(encoding="utf-8"))
    with GUARD:
        live = ACTIVE == (person, job)
    if value["phase"] in ("scanning", "processing") and not live:
        value.update(
            phase="interrupted",
            notice="Interrupted. Select/review again; nothing is restarted automatically.",
        )
    return batch_progress(value) if progress_only else value


def batch_progress(value):
    return {key: value[key] for key in BATCH_PROGRESS if key in value}


def write_batch_log(folder, state):
    try:
        (folder / "auftrag.log").write_text(
            "\n".join(state.get("log", [])[-200:]), encoding="utf-8"
        )
    except OSError:
        pass  # The latest structured snapshot remains readable.


def save(folder, v):
    atomic(folder / "batch.json", v)
    active = v["phase"] in ("scanning", "processing")
    status = (
        "Running"
        if active
        else "Complete"
        if v["phase"] == "completed"
        else "Cancelled"
        if v["phase"] == "cancelled"
        else "Failed"
        if v["phase"] == "failed"
        else "Eingaben erforderlich"
    )
    write_batch_log(folder, v)
    if not active:
        atomic(folder / "Results/batch-summary.json", v)
    atomic(
        folder / "status.json",
        {
            "id": v["job"],
            "task": "batch_intake",
            "person": v["person"],
            "title": "Batch file preparation",
            "status": status,
            "started": v["created"],
            "finished": None if active else now(),
            "batch": batch_progress(v),
            "progress": {
                "completed": v["done"],
                "total": max(1, v["total"]),
                "percent": round(100 * v["done"] / max(1, v["total"]), 1),
                "unit": "files",
            },
            "outputs": [] if active else ["batch-summary.json"],
            **({"error": v["error"]} if v.get("error") else {}),
        },
    )


def _start_worker(folder, state, target, *args):
    # Both callers hold GUARD and have already validated the proposed operation.
    global ACTIVE
    save(folder, state)
    ACTIVE = (state["person"], state["job"])
    try:
        threading.Thread(
            target=target, args=(folder, state, *args), daemon=True
        ).start()
    except RuntimeError as error:
        ACTIVE = None
        state.update(phase="failed", error=str(error))
        save(folder, state)
        raise


def collect(values):
    out = []
    seen = set()

    def linked(p):
        return p.is_symlink() or getattr(p, "is_junction", lambda: False)()

    for raw in values:
        p = security_paths.local_path(raw)
        if linked(p):
            raise ValueError(
                "Choose regular local files/folders, not symbolic links or junctions."
            )
        if p.is_dir():
            candidates = []
            for parent, dirs, files in os.walk(p, followlinks=False):
                dirs[:] = [d for d in dirs if not linked(Path(parent) / d)]
                candidates.extend(Path(parent) / f for f in files)
                if len(candidates) > 10000:
                    raise ValueError(
                        "Limit: 10,000 selected files. Select a smaller folder."
                    )
        else:
            candidates = [p]
        for x in candidates:
            if x.name.endswith(".dna-source.json"):
                continue
            if (
                x.is_file()
                and not linked(x)
                and not any(linked(parent) for parent in x.parents)
            ):
                resolved = x.resolve()
                if resolved not in seen:
                    out.append(str(resolved))
                    seen.add(resolved)
                if len(out) > 10000:
                    raise ValueError(
                        "Limit: 10,000 selected files. Select a smaller folder."
                    )
    return out


def start(r):
    import source_batch

    source_batch.assert_idle()
    person = suite_api.checked_person(r["person"])
    paths = collect(r.get("files", []))
    registered = (
        source_store.listing(person) if r.get("include_registered", False) else []
    )
    wanted = r.get("kinds", [])
    if wanted:
        paths = [p for p in paths if source_store.classify(Path(p).name) in wanted]
        registered = [x for x in registered if x["kind"] in wanted]
    paths = list(dict.fromkeys(paths + [x["path"] for x in registered]))
    if not paths:
        raise ValueError(
            "Choose files or a folder explicitly, or import sources into this profile first. The private archive is never scanned automatically."
        )
    import workflows

    workflows.assert_idle()
    with GUARD:
        if ACTIVE or suite_api.jobs_running():
            raise ValueError("Wait for the running batch/tool first.")
        job = "intake_" + uuid.uuid4().hex
        folder = location(person, job)
        (folder / "Results").mkdir(parents=True)
        v = {
            "person": person,
            "job": job,
            "created": now(),
            "phase": "scanning",
            "done": 0,
            "total": len(paths),
            "items": [],
            "log": [],
            "explicit_selection": r.get("files", []),
            "rules": 1,
        }
        atomic(
            folder / "inputs.json",
            {
                "person": person,
                "task": "batch_intake",
                "inputs": {"files": paths},
                "source_state": "explicit_selection_only",
            },
        )
        _start_worker(folder, v, scan, paths, registered)
    return {"person": person, "job": job}


def scan(folder, v, paths, registered):
    global ACTIVE, OWNER
    OWNER = threading.get_ident()

    def log(s):
        v["log"].append(now() + " " + s)
        write_batch_log(folder, v)

    try:
        known = {Path(x["path"]).resolve(): x for x in registered}
        references = []
        with contextlib.closing(source_store.connect(v["person"])) as db:
            for row in db.execute(
                "SELECT payload FROM inspections ORDER BY checked DESC LIMIT 3"
            ):
                try:
                    references.append(json.loads(row[0]))
                except ValueError:
                    pass
        for i, path in enumerate(paths):
            if (folder / "abbrechen.request").exists():
                v["phase"] = "cancelled"
                break
            log(
                "Checking "
                + str(i + 1)
                + "/"
                + str(len(paths))
                + ": "
                + Path(path).name
            )
            row = known.get(Path(path))
            kind = source_store.classify(Path(path).name)
            item = {
                "id": uuid.uuid4().hex,
                "path": path,
                "name": Path(path).name,
                "kind": kind,
                "person": v["person"],
                "provider": row["provider"] if row else "Unknown",
                "registered_id": row["id"] if row else None,
                "selected": True,
                "state": "checked",
                "build": row["build"] if row else "",
                "steps": [],
                "measurement": row.get("measurement", "Unknown") if row else "Unknown",
                "declared_version": row.get("declared_version", "") if row else "",
            }
            try:
                p = Path(path)
                if p.name.lower().endswith(
                    (".crdownload", ".part", ".tmp", ".importing")
                ):
                    raise ValueError(
                        "Download or file operation is still in progress; finish it first."
                    )
                if kind in ("FASTQ", "FASTA"):
                    st = p.stat()
                    h = inspector.file_sha256(p, log)
                    op = gzip.open if p.name.lower().endswith((".gz", ".bgz")) else open
                    with op(p, "rt", encoding="utf-8-sig") as f:
                        lines = [f.readline(1024 * 1024) for _ in range(4)]
                    if kind == "FASTQ" and (
                        not lines[0].startswith("@")
                        or not lines[2].startswith("+")
                        or len(lines[1].strip()) != len(lines[3].strip())
                    ):
                        raise ValueError(
                            "FASTQ start is malformed or incomplete. Keep this download for review; do not run as a complete read file."
                        )
                    if kind == "FASTA" and not lines[0].startswith(">"):
                        raise ValueError("FASTA header missing.")
                    detail = {
                        "path": path,
                        "name": p.name,
                        "sha256": h,
                        "bytes": st.st_size,
                        "mtime_ns": st.st_mtime_ns,
                        "format": kind,
                        "color": "orange",
                        "verified": False,
                        "issues": [
                            "Header checked; full read/sequence validation is a subsequent routed tool step. No reference build is assumed for unaligned reads."
                        ],
                        "first_read": lines[0].strip() if kind == "FASTQ" else "",
                    }
                elif kind == "Image":
                    from PIL import Image

                    st = p.stat()
                    h = inspector.file_sha256(p, log)
                    with Image.open(p) as im:
                        size = list(im.size)
                        im.verify()
                    detail = {
                        "path": path,
                        "name": p.name,
                        "sha256": h,
                        "bytes": st.st_size,
                        "mtime_ns": st.st_mtime_ns,
                        "format": "Image / report scan",
                        "color": "gray",
                        "verified": False,
                        "issues": [
                            "Image validated; OCR/medical interpretation has not been performed."
                        ],
                        "dimensions": size,
                    }
                elif kind == "Archive":
                    import tool_contracts

                    st = p.stat()
                    h = inspector.file_sha256(p, log)
                    meta = tool_contracts.probe(p)
                    detail = {
                        "path": path,
                        "name": p.name,
                        "sha256": h,
                        "bytes": st.st_size,
                        "mtime_ns": st.st_mtime_ns,
                        "format": "Archive / " + meta["compression"],
                        "color": "orange",
                        "verified": False,
                        "issues": [
                            "Container checked as bytes only; payload validation follows reviewed extraction. Original retained."
                        ],
                        **meta,
                        **inspector.tokens("", p.name),
                    }
                else:
                    detail = inspector.inspect(path, log)
                after = p.stat()
                if (after.st_size, after.st_mtime_ns) != (
                    detail["bytes"],
                    detail["mtime_ns"],
                ):
                    raise ValueError(
                        "File changed during checking; finish the download and check again."
                    )
                detail["technical_color"] = detail["color"]
                comparisons = []
                for ref in references:
                    if (
                        detail.get("sha256") == ref.get("sha256")
                        or not detail.get("build")
                        or detail.get("build") != ref.get("build")
                    ):
                        continue
                    common = set(detail.get("fingerprint", {})) & set(
                        ref.get("fingerprint", {})
                    )
                    if len(common) >= 1000:
                        same = sum(
                            detail["fingerprint"][k] == ref["fingerprint"][k]
                            for k in common
                        )
                        comparisons.append(
                            {
                                "common": len(common),
                                "concordance": same / len(common),
                                "reference_sha256": ref["sha256"],
                            }
                        )
                if comparisons:
                    best = max(comparisons, key=lambda x: x["concordance"])
                    detail["person_comparisons"] = comparisons
                    if best["common"] >= 10000 and best["concordance"] < 0.85:
                        detail.update(
                            color="black", verified=False, assignment_conflict=True
                        )
                        detail["issues"].append(
                            "Strong profile/source conflict. Review person assignment and technical/reference differences before import."
                        )
                    elif best["concordance"] < 0.995:
                        detail.update(color="orange", verified=False)
                        detail["issues"].append(
                            "Source differences need review; this is not an identity or kinship proof."
                        )
                if (
                    len(references) < 3
                    and detail.get("fingerprint")
                    and detail.get("color") not in ("red", "black")
                ):
                    references.append(detail)
                if detail.get("color") == "red" and kind in ("FASTQ", "FASTA"):
                    detail.update(
                        color="orange",
                        verified=False,
                        issues=[
                            "Sequence format: use the routed sequence/FASTQ validator; not a chip genotype table."
                        ],
                    )
                if kind == "Report":
                    detail.update(color="gray", verified=False)
                if row and detail["sha256"] != row["sha256"]:
                    detail.update(color="red", verified=False)
                    detail["issues"].append(
                        "File changed since registration. Replace/review the source; do not silently accept altered bytes."
                    )
                item.update(
                    sha256=detail["sha256"],
                    bytes=detail["bytes"],
                    mtime_ns=detail["mtime_ns"],
                    build=detail.get("build") or item["build"],
                    color=detail["color"],
                    format=detail["format"],
                    issues=detail["issues"],
                    details={
                        k: x
                        for k, x in detail.items()
                        if k not in ("fingerprint", "content_header")
                    },
                )
                if item["provider"] == "Unknown":
                    item["provider"] = detail.get("provider", "Unknown")
                item["selected"] = item["color"] not in ("red", "black")
                atomic(folder / "checks" / (item["id"] + ".json"), detail)
            except Exception as e:
                item.update(
                    state="needs_review", color="red", selected=False, issues=[str(e)]
                )
            v["items"].append(item)
            v["done"] = i + 1
            save(folder, v)
        else:
            v["phase"] = "review"
            v["notice"] = (
                "Review ownership/provider and choose Move or Copy. Checks have not imported, moved or clinically verified any file."
            )
    except Exception as e:
        v.update(phase="failed", error=str(e))
    finally:
        try:
            save(folder, v)
        finally:
            with GUARD:
                ACTIVE = None
                OWNER = None


def route(item, path):
    kind = item["kind"]
    fmt = item.get("format", "")
    if kind == "Archive":
        return ("archive_payloads", {})
    if kind == "BCF":
        return ("variant_convert", {"vcf": path, "output_format": "VCF.gz (BGZF)"})
    if kind == "VCF":
        return ("vcf_qc", {"vcf": path})
    if kind in ("BAM", "CRAM"):
        return ("bam_qc", {"bam": path})
    if kind == "FASTQ":
        return ("fastq_report", {"r1": path, "r2": ""})
    if kind == "FASTA":
        return ("sequence_stats", {"files": [path], "read_limit": "10000"})
    if kind == "Report":
        return ("document", {})
    if kind == "Image":
        return ("image_metadata", {})
    if kind == "GEDCOM":
        return ("gedcom", {})
    if kind == "Index":
        return ("sidecar", {})
    if kind in ("Raw data / text", "Chip / table") and (
        fmt == "Chip/SNP table" or item.get("details", {}).get("called_points", 0)
    ):
        return ("chip_vcf", {"file": path})
    if fmt in ("Chip/SNP table", "VCF") or item.get("details", {}).get(
        "called_points", 0
    ):
        return ("genotype_compare", {})
    if (
        "JSON" in fmt
        or "Match-/Segment" in fmt
        or "Segmentzuordnung" in fmt
        or "Herkunftsbericht" in fmt
    ):
        return (
            "provider_export",
            {"file": path, "export_kind": "Detect automatically"},
        )
    if kind == "Archive":
        return ("archive_payloads", {})
    return ("unsupported", {})


def organize(person, row, log, mode="move"):
    """Move an already registered external/legacy source, preserving IDs and hashes."""
    import profile_identity

    profile_identity.assert_writable(person)
    src = security_paths.input_file(row["path"])
    base = security_paths.contained(source_store.profile_dir(person), "Sources")
    if src.is_relative_to(base):
        return str(src)
    detected_build = source_store.build_hint(src)
    if (
        detected_build
        and row["build"] in ("GRCh37", "GRCh38")
        and detected_build != row["build"]
    ):
        raise ValueError("Build differs from the register; review first.")
    with src.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != row["sha256"]:
        raise ValueError("File changed since registration; source was not moved.")
    provider = source_store.safe_name(row["provider"])
    batch = "Organized_" + uuid.uuid4().hex[:12]
    targetdir = security_paths.contained(base, f"{provider}/{batch}")
    targetdir.mkdir(parents=True)
    dest = targetdir / ("001-" + src.name)
    if dest.exists():
        raise ValueError("Destination exists; nothing overwritten.")
    before = src.stat()
    same = src.stat().st_dev == targetdir.stat().st_dev
    if same and mode == "move":
        src.rename(dest)
    else:
        shutil.copy2(src, dest)
        with dest.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Copy did not verify; source retained.")
    try:
        if (dest.stat().st_size, dest.stat().st_mtime_ns) != (
            before.st_size,
            before.st_mtime_ns,
        ):
            raise ValueError("Moved source metadata changed.")
        with contextlib.closing(source_store.connect(person)) as db:
            db.execute(
                "UPDATE blobs SET stored_rel=? WHERE sha256=?",
                (str(dest.relative_to(source_store.ROOT)), digest),
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS storage_moves(id TEXT PRIMARY KEY,sha256 TEXT,old_path TEXT,new_path TEXT,created TEXT)"
            )
            db.execute(
                "INSERT INTO storage_moves VALUES(?,?,?,?,?)",
                (uuid.uuid4().hex, digest, str(src), str(dest), now()),
            )
            db.commit()
    except BaseException:
        if same and mode == "move" and dest.exists() and not src.exists():
            dest.rename(src)
        raise
    if mode == "move" and not same:
        src.unlink()
    # Attachment rows can refer to exactly the same source bytes.
    import family

    with family.connect() as db:
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='profile_documents'"
        ).fetchone():
            db.execute(
                "UPDATE profile_documents SET path=? WHERE person=? AND path=?",
                (str(dest), person, str(src)),
            )
    log("Organized into profile: " + dest.name)
    return str(dest)


def accept(r):
    global ACTIVE
    owner = suite_api.checked_person(r["person"])
    folder = location(owner, r["job"])
    v = read(owner, r["job"])
    if v["phase"] not in ("review", "completed", "needs_attention"):
        raise ValueError("Wait for the batch check and review its results first.")
    if r.get("confirmed") is not True or r.get("storage_mode") not in ("move", "copy"):
        raise ValueError("Explicitly confirm profile assignments and Move or Copy.")
    choices = r.get("items", [])
    items = {x["id"]: x for x in v["items"]}
    selected = []
    seen = set()
    for c in choices:
        item = items.get(c["id"])
        if c["id"] in seen:
            raise ValueError("Select each checked file only once.")
        seen.add(c["id"])
        if not item or item.get("color") in ("red", "black") or not item.get("sha256"):
            raise ValueError(
                "Only successfully checked, non-conflicting files can be accepted."
            )
        person = suite_api.checked_person(c["person"])
        provider = str(c.get("provider") or item["provider"])
        if provider not in inspector.PROVIDERS:
            raise ValueError("Choose a known provider or Unknown.")
        if person != item["person"]:
            if item["registered_id"]:
                raise ValueError(
                    "A registered file cannot silently change its profile. Review/remove the old assignment explicitly first."
                )
            raise ValueError(
                "Review the destination profile before importing this file."
            )
        build = c.get("declared_build", "Unknown")
        if (
            build in ("GRCh37", "GRCh38")
            and item.get("build") in ("GRCh37", "GRCh38")
            and build != item["build"]
        ):
            raise ValueError(
                "Declared build contradicts the detected/registered build. Review the file instead of relabelling coordinates."
            )
        st = Path(item["path"]).stat()
        if (st.st_size, st.st_mtime_ns) != (item["bytes"], item["mtime_ns"]):
            raise ValueError("File changed after checking. Check again before import.")
        selected.append(
            dict(
                item,
                person=person,
                provider=provider,
                build=build if build in ("GRCh37", "GRCh38") else item.get("build", ""),
                declared_version=str(c.get("version", ""))[:200],
                measurement=c.get("measurement", "Unknown"),
            )
        )
    if not selected:
        raise ValueError("Select at least one checked file.")
    import workflows

    workflows.assert_idle()
    with GUARD:
        if ACTIVE or suite_api.jobs_running():
            raise ValueError("Another tool or batch is running.")
        if read(owner, r["job"]) != v:
            raise ValueError("This batch changed. Review it again before importing.")
        v.update(
            phase="processing",
            done=0,
            total=len(selected),
            accepted=selected,
            storage_mode=r["storage_mode"],
            follow_tools=r.get("follow_tools", True),
            expand_archives=r.get("expand_archives", True),
            results=[],
        )
        _start_worker(folder, v, process)
    return {"person": owner, "job": r["job"]}


def process(folder, v):
    global ACTIVE, OWNER
    OWNER = threading.get_ident()
    cancel = folder / "abbrechen.request"

    def log(s):
        v["log"].append(now() + " " + s)
        save(folder, v)

    try:
        # One provider batch keeps read mates and matching sidecar index names together.
        imported_sources = {}
        dependency_checks = {}
        groups = {}
        for x in v["accepted"]:
            if not x["registered_id"]:
                groups.setdefault(
                    (
                        x["person"],
                        x["provider"],
                        x.get("build", ""),
                        x.get("declared_version", ""),
                    ),
                    [],
                ).append(x)
        for (
            person,
            provider,
            declared_build,
            declared_version,
        ), items in groups.items():
            if cancel.exists():
                v["phase"] = "cancelled"
                return
            paths = [x["path"] for x in items]
            expected = {str(Path(x["path"]).resolve()): x["sha256"] for x in items}
            try:
                batch = source_store.import_batch(
                    person,
                    paths,
                    provider,
                    "Reviewed batch " + v["job"],
                    expected=expected,
                    storage_mode=v["storage_mode"],
                    build=declared_build,
                    version=declared_version,
                    log=log,
                    cancel=cancel.exists,
                )
                fresh = {
                    r["original_path"]: (r["id"], r["path"])
                    for r in source_store.listing(person, file_ids=batch["ids"])
                }
                for x in items:
                    if x["path"] in fresh:
                        imported_sources[x["id"]] = fresh[x["path"]]
            except Exception as e:
                # Partial imports stay registered and source-safe; expose each row below.
                log("Storage group needs review: " + str(e))
                recovered = {
                    (r["sha256"], r["original_path"]): (r["id"], r["path"])
                    for r in source_store.listing(person)
                    if r["available"]
                }
                for x in items:
                    stored = recovered.get((x["sha256"], x["path"]))
                    if stored:
                        imported_sources[x["id"]] = stored
        for item in v["accepted"]:
            if (folder / "abbrechen.request").exists():
                v["phase"] = "cancelled"
                break
            result = {
                "id": item["id"],
                "person": item["person"],
                "name": item["name"],
                "status": "processing",
                "steps": [],
            }
            v["results"].append(result)
            try:
                person = item["person"]
                if item["registered_id"]:
                    registered = source_store.listing(
                        person, file_ids=(item["registered_id"],)
                    )
                    if not registered or registered[0]["sha256"] != item["sha256"]:
                        raise ValueError(
                            "The registered source changed after batch review."
                        )
                    row = registered[0]
                    file_id = row["id"]
                    path = organize(person, row, log, v["storage_mode"])
                else:
                    if item["id"] not in imported_sources:
                        raise ValueError(
                            "Storage/import did not complete for this file; source retained where possible. Review the batch log."
                        )
                    file_id, path = imported_sources[item["id"]]
                checked = json.loads(
                    (folder / "checks" / (item["id"] + ".json")).read_text(
                        encoding="utf-8"
                    )
                )
                checked["path"] = path
                if item.get("build") and not checked.get("build"):
                    checked.update(
                        build=item["build"],
                        build_provenance="user-declared at reviewed batch import",
                    )
                checked.pop("declared_version", None)
                with contextlib.closing(source_store.connect(person)) as db:
                    db.execute(
                        "INSERT OR REPLACE INTO source_metadata VALUES(?,?,?)",
                        (
                            file_id,
                            json.dumps(
                                {
                                    "declared_version": item.get(
                                        "declared_version", ""
                                    ),
                                    "measurement": item.get("measurement", "Unknown"),
                                    "provenance": "user-declared during reviewed batch; not independent quality evidence",
                                }
                            ),
                            now(),
                        ),
                    )
                    db.commit()
                with contextlib.closing(source_store.connect(person)) as db:
                    db.execute(
                        "INSERT OR REPLACE INTO inspections VALUES(?,?,?)",
                        (item["sha256"], json.dumps(checked), now()),
                    )
                    db.commit()
                result["path"] = path
                item["path"] = path
                task, inputs = route(item, path)
                result["route"] = task
                if not v["follow_tools"]:
                    result["status"] = "stored"
                    continue
                if task == "archive_payloads":
                    if not v["expand_archives"]:
                        result.update(
                            status="needs_input",
                            reason="Archive extraction not selected. The original archive is safely stored.",
                        )
                    else:
                        children = expand_archive(person, item, path, folder, log)
                        seen = {x["id"] for x in v["accepted"]}
                        for child in children:
                            if child["id"] not in seen:
                                v["accepted"].append(child)
                                v["total"] += 1
                                seen.add(child["id"])
                        result.update(
                            status="expanded",
                            children=len(children),
                            reason="Archive retained; payloads registered with container provenance, not independent measurements.",
                        )
                elif task == "document":
                    import profile_documents

                    d = profile_documents.index_file(
                        person,
                        path,
                        item["provider"],
                        kind="imported_report",
                        copy=False,
                        log=log,
                    )
                    result.update(status="completed", document=d["id"])
                elif task == "gedcom":
                    import genealogy_research

                    source = security_paths.input_file(path)
                    text = source.read_text(encoding="utf-8-sig")
                    data = genealogy_research.parse(text)
                    atomic(
                        folder / "Results" / ("GEDCOM_" + item["id"] + ".json"), data
                    )
                    result.update(
                        status="completed",
                        notice="GEDCOM parsed and retained. Documented relationships are not DNA verification; graph changes require explicit import review.",
                    )
                elif task in ("sidecar", "genotype_compare", "image_metadata"):
                    result["status"] = "stored"
                elif task in ("archive_review", "unsupported"):
                    result.update(
                        status="needs_attention",
                        reason="Format retained. No safe automatic adapter; review this source. No guessed genotype conversion.",
                    )
                else:
                    import workflows, on_demand

                    plan = workflows.task_plan(person, task)
                    vals = dict(plan["inputs"])
                    vals.update(inputs)
                    spec = next(t for t in suite_api.CAT()["tasks"] if t["id"] == task)
                    missing = [
                        f["key"]
                        for f in spec["fields"]
                        if f.get("required") and not vals.get(f["key"])
                    ]
                    if item["kind"] == "CRAM" and not vals.get("reference"):
                        missing.append("exact_cram_reference")
                    requirements = (task, tuple(on_demand.mapped(task, path)))
                    if requirements not in dependency_checks:
                        dependency_checks[requirements] = on_demand.status(task, path)
                    deps = dependency_checks[requirements]
                    if missing or not deps["ready"]:
                        result.update(
                            status="needs_input",
                            reason="Missing inputs or tool/reference dependencies.",
                            task=task,
                            inputs=vals,
                            missing=missing,
                            dependencies=deps["requirements"],
                        )
                    else:
                        job = suite_api.start(
                            {"person": person, "task": task, "inputs": vals}
                        )
                        result.update(tool_job=job["job"], task=task)
                        state = suite_api.wait_for_job(
                            person, job["job"], folder / "abbrechen.request"
                        )
                        status = state["status"]
                        result["status"] = {
                            "Complete": "completed",
                            "Cancelled": "cancelled",
                        }.get(status, "needs_attention")
                        if state.get("error"):
                            result["reason"] = state["error"]
                        if (
                            task in ("chip_vcf", "variant_convert")
                            and state["status"] == "Complete"
                        ):
                            import derived_sources

                            result["derived_sources"] = derived_sources.register(
                                person,
                                item["sha256"],
                                job["job"],
                                item["provider"],
                                item.get("measurement", "Unknown"),
                                log,
                                operation=task,
                            )

            except Exception as e:
                result.update(status="needs_attention", reason=str(e))
                log(item["name"] + ": " + str(e))
            finally:
                v["done"] += 1
                save(folder, v)
        else:
            # Full source comparison once per profile, after file-specific adapters. No
            # conversion from raw reads is implied by a SNP comparison.
            if v["follow_tools"]:
                for person in sorted({x["person"] for x in v["accepted"]}):
                    if (folder / "abbrechen.request").exists():
                        break
                    if any(
                        x.get("details", {}).get("called_points", 0) > 0
                        and x.get("details", {}).get("variant_types", {}).get("SNV", 1)
                        > 0
                        for x in v["accepted"]
                        if x["person"] == person
                    ):
                        try:
                            job = suite_api.start(
                                {
                                    "person": person,
                                    "task": "profile_analyze",
                                    "inputs": {
                                        "target": "Getrennt belassen",
                                        "chain": "",
                                        "reference": "",
                                    },
                                }
                            )
                            s = suite_api.wait_for_job(
                                person, job["job"], folder / "abbrechen.request"
                            )
                            v.setdefault("source_comparisons", []).append(
                                {
                                    "person": person,
                                    "job": job["job"],
                                    "status": s["status"],
                                }
                            )
                            log(
                                "Source SNP comparison: "
                                + s["status"]
                                + " for "
                                + person
                            )
                        except Exception as e:
                            v.setdefault("comparison_issues", []).append(str(e))
                            v["log"].append("SNP comparison requires review: " + str(e))
            v["phase"] = (
                "needs_attention"
                if v.get("comparison_issues")
                or any(
                    x["status"] != "Complete" for x in v.get("source_comparisons", [])
                )
                or any(
                    x["status"] in ("needs_input", "needs_attention")
                    for x in v["results"]
                )
                else "completed"
            )
        if (folder / "abbrechen.request").exists():
            v["phase"] = "cancelled"
    except Exception as e:
        v.update(phase="failed", error=str(e))
    finally:
        try:
            save(folder, v)
        finally:
            with GUARD:
                ACTIVE = None
                OWNER = None


def _clear_archive_workspace(temp, paths, log):
    """Remove only the outputs and receipts of this extraction."""
    empty = {temp}
    for path in paths:
        try:
            relative = Path(path).relative_to(temp).as_posix()
            owned = security_paths.contained(temp, relative)
            owned.unlink(missing_ok=True)
            empty.update(
                parent for parent in owned.parents if parent.is_relative_to(temp)
            )
        except (ValueError, OSError) as error:
            log("Temporary archive output could not be removed: " + str(error))
    for directory in sorted(empty, key=lambda path: len(path.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


def expand_archive(person, item, path, folder, log):
    parent = item["sha256"]
    cancel = (folder / "abbrechen.request").exists
    rows = source_store.listing(person)
    existing = [
        r for r in rows if r.get("container_sha256") == parent and r["available"]
    ]
    if existing:
        payloads = existing
    else:
        import archive_io

        temp = folder / "ArchiveWork" / (parent + "_" + uuid.uuid4().hex[:8])
        members = archive_io.unpack(path, temp, cancel)
        paths = [p for p in members if source_store.classify(Path(p).name) != "Other"]
        supported = set(paths)
        atomic(
            folder / "checks" / ("archive_" + parent + ".json"),
            {
                "archive_sha256": parent,
                "original_archive_name": item["name"],
                "members": members,
                "skipped": [name for p, name in members.items() if p not in supported],
                "original_retained": True,
            },
        )
        if not paths:
            _clear_archive_workspace(temp, members, log)
            raise ValueError(
                "No supported archive payloads. Original archive retained."
            )
        imported = source_store.import_batch(
            person,
            paths,
            item["provider"],
            "Archive payloads " + parent[:12],
            storage_mode="move",
            log=log,
            cancel=cancel,
        )
        imported_ids = set(imported["ids"])
        payloads = [r for r in source_store.listing(person) if r["id"] in imported_ids]
        with contextlib.closing(source_store.connect(person)) as db:
            for r in payloads:
                db.execute(
                    "INSERT OR REPLACE INTO archive_payloads VALUES(?,?,?,?)",
                    (parent, r["id"], members[r["original_path"]], now()),
                )
            db.commit()
        receipts = [op["receipt"] for op in imported["operations"] if op.get("receipt")]
        _clear_archive_workspace(temp, (*members, *receipts), log)
    children = []
    for r in payloads:
        # Each payload is checked independently, then follows the same typed routing.
        checked = (
            inspector.inspect(r["path"], log)
            if r["kind"] not in ("FASTQ", "FASTA")
            else {
                "sha256": r["sha256"],
                "bytes": r["bytes"],
                "mtime_ns": Path(r["path"]).stat().st_mtime_ns,
                "path": r["path"],
                "name": r["original_name"],
                "format": r["kind"],
                "color": "orange",
                "verified": False,
                "issues": ["Extracted read/sequence payload; full QC pending."],
            }
        )
        id = "payload_" + r["id"]
        atomic(folder / "checks" / (id + ".json"), checked)
        if checked.get("color") in ("red", "black"):
            raise ValueError(
                "Extracted payload failed validation: " + r["original_name"]
            )
        if r["kind"] == "Archive":
            raise ValueError(
                "Nested archive retained; extract it explicitly to avoid recursive archive expansion."
            )
        children.append(
            {
                "id": id,
                "path": r["path"],
                "name": r["original_name"],
                "kind": r["kind"],
                "person": person,
                "provider": item["provider"],
                "registered_id": r["id"],
                "sha256": r["sha256"],
                "bytes": r["bytes"],
                "mtime_ns": Path(r["path"]).stat().st_mtime_ns,
                "build": checked.get("build", ""),
                "format": checked["format"],
                "color": checked["color"],
                "details": {
                    k: v
                    for k, v in checked.items()
                    if k not in ("fingerprint", "content_header")
                },
                "issues": checked.get("issues", []),
                "selected": True,
                "declared_version": item.get("declared_version", ""),
                "measurement": checked.get("measurement", "Unknown")
                if item.get("measurement", "Unknown") == "Unknown"
                else item["measurement"],
            }
        )
    return children


def assign(r):
    with GUARD:
        return _assign(r)


def _assign(r):
    owner = suite_api.checked_person(r["person"])
    destination = suite_api.checked_person(r["destination"])
    folder = location(owner, r["job"])
    v = read(owner, r["job"])
    if v["phase"] != "review":
        raise ValueError("Profile assignments can only change during batch review.")
    item = next((x for x in v["items"] if x["id"] == r["item"]), None)
    if not item or item.get("registered_id"):
        raise ValueError(
            "Only unregistered reviewed files can change destination profile."
        )
    detail = json.loads(
        (folder / "checks" / (item["id"] + ".json")).read_text(encoding="utf-8")
    )
    technical = detail.get("technical_color", detail["color"])
    if technical in ("red", "black"):
        raise ValueError(
            "Technical validation failed; changing a profile does not repair the file."
        )
    detail["color"] = technical
    detail["verified"] = False
    detail["assignment_conflict"] = False
    detail["person_comparisons"] = []
    detail["issues"] = [
        x
        for x in detail.get("issues", [])
        if not x.startswith(
            (
                "Strong profile/source conflict.",
                "Source differences need review;",
                "Destination profile conflict:",
                "Destination manually confirmed:",
            )
        )
    ]
    with contextlib.closing(source_store.connect(destination)) as db:
        for (raw,) in db.execute(
            "SELECT payload FROM inspections ORDER BY checked DESC LIMIT 3"
        ):
            ref = json.loads(raw)
            if not detail.get("build") or detail.get("build") != ref.get("build"):
                continue
            common = set(detail.get("fingerprint", {})) & set(
                ref.get("fingerprint", {})
            )
            if len(common) < 1000:
                continue
            concordance = sum(
                detail["fingerprint"][k] == ref["fingerprint"][k] for k in common
            ) / len(common)
            detail["person_comparisons"].append(
                {
                    "common": len(common),
                    "concordance": concordance,
                    "reference_sha256": ref["sha256"],
                }
            )
    if (
        detail["person_comparisons"]
        and max(x["concordance"] for x in detail["person_comparisons"]) < 0.85
        and max(x["common"] for x in detail["person_comparisons"]) >= 10000
    ):
        detail.update(color="black", assignment_conflict=True)
        detail["issues"].append(
            "Destination profile conflict: check biological ownership and technical differences."
        )
    else:
        detail["issues"].append(
            "Destination manually confirmed: "
            + destination
            + ". This assignment is not a DNA identity proof."
        )
    item.update(
        person=destination,
        color=detail["color"],
        selected=detail["color"] not in ("red", "black"),
        issues=detail["issues"],
        details={
            k: x
            for k, x in detail.items()
            if k not in ("fingerprint", "content_header")
        },
    )
    atomic(folder / "checks" / (item["id"] + ".json"), detail)
    save(folder, v)
    return {"item": item}


def dispatch(action, r):
    if action == "assign":
        return assign(r)
    if action == "collections":
        import profile_collections

        suite_api.checked_person(r["person"])
        return profile_collections.summary(r["person"])
    if action == "list":
        suite_api.checked_person(r["person"])
        rows = []
        candidates = []
        for path in (suite_api.ROOT / "Projects/Launcher" / r["person"]).glob(
            "intake_*/batch.json"
        ):
            try:
                candidates.append((path.stat().st_mtime, path.parent.name))
            except OSError:
                pass
        for _, job in sorted(candidates, reverse=True)[:30]:
            try:
                row = read(r["person"], job, progress_only=True)
                row.pop("notice", None)
                row.pop("error", None)
                rows.append(row)
            except (OSError, ValueError):
                pass
        return {"jobs": rows}
    if action == "start":
        return start(r)
    if action == "read":
        return read(r["person"], r["job"], progress_only=r.get("progress_only", False))
    if action == "accept":
        return accept(r)
    if action == "cancel":
        (location(r["person"], r["job"]) / "abbrechen.request").touch()
        return {"requested": True}
    raise ValueError("Unknown batch preparation command.")
