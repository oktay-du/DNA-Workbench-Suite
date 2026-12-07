from system_tools import windows_executable
import network_io

"""Curated local plugins. Project discovery never supplies executable commands."""
from portable_paths import distro_name
from pathlib import Path
import urllib.error
import concurrent.futures, datetime, hashlib, os, re, shutil, subprocess, sys, tempfile, threading, urllib.request, uuid, zipfile
import portable_json as json
import on_demand, visual_tools
import durable_store, security_paths

APP = Path(__file__).parent
ROOT = APP.parents[1]
STATE = ROOT / "DNA_Software/UserData/Launcher/Plugins"
SOURCES = ROOT / "DNA_Software/SourceArchives"
POOL = concurrent.futures.ThreadPoolExecutor(max_workers=1)
GUARD = threading.Lock()
ACTIVE = {}
TASKS = {
    "snps": "chip_vcf",
    "peddy": "peddy",
    "whatshap": "whatshap",
    "truvari": "truvari",
    "sarek": "sarek",
    "pgsc-calc": "pgs",
    "pharmcat": "pharmcat",
    "hap-ibd": "ibd",
    "rfmix": "rfmix",
    "gramps": "gramps",
}
TASKS.update(
    {
        "biopython": "sequence_stats",
        "pyfastx": "sequence_extract",
        "seqviz": "seqviz_view",
        "gatk": "gatk_validate",
        "ugene": "ugene",
    }
)
RESTRICTED = {"rfmix"}


def now():
    return datetime.datetime.now().astimezone().isoformat()


def audit():
    return json.loads((APP / "project-audit.json").read_text(encoding="utf-8"))


def project(id):
    row = next((x for x in audit()["projects"] if x["id"] == id), None)
    if not row:
        raise ValueError("No audited project with this identifier.")
    return row


def atomic(path, obj):
    durable_store.write(path, obj)


def cached(name, default=None):
    try:
        value = json.loads((STATE / name).read_text(encoding="utf-8"))
        if isinstance(value, dict):
            return value
    except (OSError, ValueError, RecursionError):
        pass
    return {} if default is None else default


def listing():
    rows = []
    probes = cached("probes.json")
    updates = cached("updates.json")
    audit_record = audit()
    for item in audit_record["projects"]:
        id = item["id"]
        visual = id in visual_tools.LOCK
        visual_ready = visual_tools.installed(id) if visual else False
        probe_result = probes.get(id, {})
        if not isinstance(probe_result, dict):
            probe_result = {}
        visual_installable = visual and (
            os.name == "nt" or visual_tools.LOCK[id]["kind"] != "pip"
        )
        tool = id in on_demand.TOOLS
        recipe = (
            "visual"
            if visual_installable
            else "on-demand"
            if not visual
            and tool
            and on_demand.TOOLS[id][2] not in ("manual", "windows-manual")
            else ""
        )
        receipt = cached("source-" + id + ".json")
        source_ok = False
        if receipt:
            path = Path(receipt.get("path", ""))
            source_ok = path.is_file() and receipt.get("commit") == item.get("commit")
        rows.append(
            dict(
                item,
                recipe=recipe,
                installable=bool(recipe),
                installed=visual_ready and probe_result.get("installed", True)
                if visual
                else probe_result.get("installed"),
                installed_version=visual_tools.LOCK[id]["version"]
                if visual_ready
                else probe_result.get("version", "Not tested"),
                task=TASKS.get(id, ""),
                visual=visual,
                source_downloaded=source_ok,
                source_receipt=receipt,
                update=updates.get(id, {}),
                restriction=on_demand.LICENSE if id in RESTRICTED else "",
                probe=probe_result,
            )
        )
    return {
        "projects": rows,
        "checked": audit_record["checked"],
        "jobs": jobs(),
        "linux": on_demand.linux_state(),
        "note": "Installed libraries and their licenses remain independent. A plugin or separate download does not cancel terms of use. No personal data is sent for updates or source retrievals.",
    }


def archive(id, rights=False):
    row = project(id)
    if id in RESTRICTED and not rights:
        raise ValueError(on_demand.LICENSE)
    commit = row.get("commit", "")
    repo = row["repo"]
    if not re.fullmatch("[a-f0-9]{40}", commit) or not re.fullmatch(
        "[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo
    ):
        raise ValueError("No recorded source status available.")
    cache_root = security_paths.local_path(SOURCES)
    cache_root.mkdir(parents=True, exist_ok=True)
    path = security_paths.contained(cache_root, id + "-" + commit + ".zip")
    receipt_name = "source-" + id + ".json"
    with on_demand.archive_lock(path):
        receipt = cached(receipt_name)
        if path.exists():
            if not path.is_file() or receipt.get("path") != str(path):
                raise ValueError("An existing source archive has no matching receipt.")
            with path.open("rb") as stream:
                sha = hashlib.file_digest(stream, "sha256").hexdigest()
            if sha != receipt.get("sha256"):
                raise ValueError("Source archive changed; checksum is not correct.")
            return receipt
        limit = min(150 * 1024 * 1024, shutil.disk_usage(cache_root).free)
        if limit <= 0:
            raise OSError("No free space in the source archive folder.")
        with tempfile.TemporaryDirectory(
            prefix=".source-download-", dir=cache_root
        ) as folder:
            part = Path(folder) / "source.zip"
            sha = hashlib.sha256()
            total = 0
            with (
                network_io.open_https(
                    urllib.request.Request(
                        row["source_url"],
                        headers={"User-Agent": "DNAWorkbench-source-archive/1"},
                    ),
                    timeout=90,
                ) as response,
                part.open("xb") as output,
            ):
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    total += len(chunk)
                    if total > limit:
                        if limit < 150 * 1024 * 1024:
                            raise OSError("Not enough space for the source archive.")
                        raise ValueError(
                            "Source archive over 150 MiB; use project page."
                        )
                    sha.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            with zipfile.ZipFile(part) as zipped:
                members = zipped.infolist()
                if len(members) > 100000:
                    raise ValueError("Too many archive entries.")
                if sum(entry.file_size for entry in members) > 1024**3:
                    raise ValueError("Unpacked source code too large.")
                for entry in members:
                    visual_tools.safe_member(entry.filename)
            receipt = {
                "id": id,
                "path": str(path),
                "commit": commit,
                "sha256": sha.hexdigest(),
                "bytes": total,
                "source_url": row["source_url"],
                "license": row.get("license", "Unresolved"),
                "downloaded": now(),
                "note": "Archive from captured commit; SHA-256 documented after HTTPS download, no independent upstream signature; not executed and not included in the public app package.",
            }
            atomic(STATE / receipt_name, receipt)
            durable_store.publish_new(part, path)
    return receipt


def probe(id):
    item = project(id)
    if id in visual_tools.LOCK:
        result = {
            "installed": visual_tools.installed(id),
            "version": visual_tools.LOCK[id]["version"],
            "checked": now(),
            "detail": "Installation manifest and entry point checksum",
        }
        entry = visual_tools.LOCK[id]
        if entry["kind"] == "pip" and result["installed"]:
            code = (
                "import "
                + entry.get("module", id)
                + "; import importlib.metadata as m; print(m.version("
                + repr(entry["package"])
                + "))"
            )
            check = subprocess.run(
                [str(visual_tools.BASE / id / entry["entry"]), "-c", code],
                capture_output=True,
                timeout=45,
                env=dict(os.environ, PYTHONNOUSERSITE="1", MPLBACKEND="Agg"),
            )
            version = check.stdout.decode("utf-8", errors="replace").strip()
            result.update(
                installed=check.returncode == 0 and version == entry["version"],
                version=version or entry["version"],
                detail="Library import and package version checked"
                if check.returncode == 0
                else check.stderr.decode("utf-8", errors="replace")[-1500:],
            )
    elif id in on_demand.TOOLS:
        if os.name != "nt" or id in on_demand.WINDOWS:
            task = next(
                (
                    t["id"]
                    for t in on_demand.CAT["tasks"]
                    if id in on_demand.mapped(t["id"])
                ),
                None,
            )
            report = on_demand.status(task) if task else {}
            requirement = next(
                (row for row in report.get("requirements", []) if row["id"] == id), None
            )
            if requirement is None and os.name != "nt":
                present = on_demand.host_tool_available(id)
                requirement = {
                    "installed": present,
                    "state": "Executable or library found" if present else "Missing",
                }
            requirement = requirement or {}
            result = {
                "installed": requirement.get("installed"),
                "version": requirement.get("version", "Not tested"),
                "checked": now(),
                "detail": requirement.get("state", "No test prescription"),
            }
        elif not on_demand.linux_state()["running"]:
            result = {
                "installed": None,
                "version": "Not tested",
                "checked": now(),
                "detail": "WSL is stopped; not started by this test.",
            }
        else:
            modules = {
                "snps": "snps",
                "peddy": "peddy",
                "whatshap": "whatshap",
                "truvari": "truvari",
            }
            executable = {
                "rfmix": "rfmix",
                "pharmcat": "pharmcat",
                "hap-ibd": "hap-ibd",
                "sarek": "nextflow",
                "pgsc-calc": "nextflow",
            }.get(id, id)
            code = (
                "import json,shutil,importlib.util,importlib.metadata as m; module="
                + repr(modules.get(id))
                + "; tool="
                + repr(executable)
                + "; exists=bool(importlib.util.find_spec(module)) if module else bool(shutil.which(tool)); version=m.version(module) if module and exists else ''; print(json.dumps({'installed':exists,'version':version,'executable':shutil.which(tool)}))"
            )
            runtime = (
                "/opt/dna/envs/" + id + "/bin/python"
                if id in ("peddy", "whatshap", "truvari")
                else "/opt/dna/envs/analysis/bin/python"
            )
            args = [
                windows_executable("wsl.exe"),
                "-d",
                distro_name(ROOT),
                "-u",
                "dna",
                "--",
                "env",
                "PATH=/opt/dna/bin:/opt/dna/envs/analysis/bin:/usr/local/bin:/usr/bin:/bin",
                runtime,
                "-c",
                code,
            ]
            r = subprocess.run(args, capture_output=True, timeout=30)
            if r.returncode:
                raise ValueError(
                    "WSL test failed:" + r.stderr.decode(errors="replace")[-1000:]
                )
            result = json.loads(r.stdout)
            if (
                not isinstance(result, dict)
                or type(result.get("installed")) is not bool
            ):
                raise ValueError("WSL tool check returned an invalid response.")
            result.update(
                checked=now(),
                detail="Library import / executable entry point; no scientific proof of validation.",
            )
            if not result.get("version"):
                receipt = next(
                    (
                        x
                        for x in on_demand.LOCK["items"]
                        if x.get("source") == item["url"]
                    ),
                    {},
                )
                result["version"] = (
                    receipt.get("version")
                    or receipt.get("commit")
                    or "Presence; version not determined"
                )
    else:
        result = {
            "installed": None,
            "version": "Not an execution adapter",
            "checked": now(),
            "detail": "Only research archive; no local operational readiness claimed.",
        }
    values = cached("probes.json")
    values[id] = result
    atomic(STATE / "probes.json", values)
    return result


def updates(ids):
    results = cached("updates.json")
    for id in ids:
        row = project(id)
        repo = row["repo"]
        rec = {"checked": now()}
        try:
            if (
                id in visual_tools.LOCK and visual_tools.LOCK[id]["kind"] == "pip"
            ) or id in on_demand.PIP:
                package = (
                    visual_tools.LOCK[id]["package"]
                    if id in visual_tools.LOCK
                    else on_demand.PIP[id].split("==")[0]
                )
                url = "https://pypi.org/pypi/" + package + "/json"
                with network_io.open_https(url, timeout=30) as response:
                    data = json.load(response)
                rec.update(
                    latest=data["info"]["version"], url=data["info"]["project_url"]
                )
            else:
                url = "https://api.github.com/repos/" + repo + "/releases/latest"
                try:
                    with network_io.open_https(
                        urllib.request.Request(
                            url, headers={"User-Agent": "DNAWorkbench-public-updates"}
                        ),
                        timeout=30,
                    ) as response:
                        data = json.load(response)
                    rec.update(latest=data["tag_name"], url=data["html_url"])
                except urllib.error.HTTPError as error:
                    if error.code != 404:
                        raise
                    with network_io.open_https(
                        urllib.request.Request(
                            "https://api.github.com/repos/"
                            + repo
                            + "/commits?per_page=1",
                            headers={"User-Agent": "DNAWorkbench-public-updates"},
                        ),
                        timeout=30,
                    ) as response:
                        data = json.load(response)
                    rec.update(
                        latest=data[0]["sha"],
                        url=data[0]["html_url"],
                        kind="Sourcecommit; no tested release",
                    )
            rec["status"] = (
                "Public metadata checked. Installation remains on the tested state; check new version separately."
            )
        except Exception as error:
            rec.update(status="Online verification failed", error=str(error))
        results[id] = rec
    atomic(STATE / "updates.json", results)
    return results


def jobs():
    with GUARD:
        paths = list(STATE.glob("job-*.json"))
        active = set(ACTIVE)
    recent = []
    for path in paths:
        try:
            recent.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    result = []
    for _, path in sorted(recent, reverse=True):
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(rec, dict)
                or rec.get("id") != path.stem.removeprefix("job-")
                or not isinstance(rec.get("state"), str)
            ):
                continue
            if rec["state"] == "running" and rec["id"] not in active:
                rec.update(
                    state="interrupted",
                    detail="The previous service stopped before recording the outcome. Check the installation and any saved log before retrying.",
                )
            result.append(rec)
        except (OSError, ValueError):
            continue
        if len(result) == 30:
            break
    return result


def _finish(path, record):
    try:
        atomic(path, record)
    finally:
        with GUARD:
            ACTIVE.pop(record["id"], None)


def submit(r):
    action = r.get("action")
    id = r.get("id", "")
    rights = r.get("rights") is True
    if action not in (
        "install",
        "install-tool",
        "source",
        "probe",
        "updates",
        "start-linux",
    ):
        raise ValueError("Unbekannte Plugin-Aktion.")
    if action == "install-tool":
        if id not in on_demand.TOOLS:
            raise ValueError("Unknown dependence.")
    elif action != "start-linux":
        project(id)
    if (
        id in RESTRICTED
        and action in ("install", "install-tool", "source")
        and not rights
    ):
        raise ValueError(on_demand.LICENSE)
    with GUARD:
        if ACTIVE:
            raise ValueError(
                "A plugin job is already running. Wait until it is completed."
            )
        job = uuid.uuid4().hex
        path = STATE / ("job-" + job + ".json")
        record = {
            "id": job,
            "plugin": id,
            "action": action,
            "state": "running",
            "started": now(),
            "detail": "Waiting for background execution",
        }
        atomic(path, record)
        ACTIVE[job] = record

    def work():
        try:
            if action == "source":
                result = archive(id, rights)
            elif action == "probe":
                result = probe(id)
            elif action == "updates":
                result = updates([id])
            elif action == "start-linux":
                result = on_demand.start_linux()
            else:
                if id in visual_tools.LOCK:
                    command = [
                        sys.executable,
                        str(APP / "visual_tools.py"),
                        "install",
                        id,
                    ]
                elif id in on_demand.TOOLS and on_demand.TOOLS[id][2] not in (
                    "manual",
                    "windows-manual",
                ):
                    command = [
                        sys.executable,
                        str(APP / "on_demand.py"),
                        "install",
                        id,
                    ] + (["--license-reviewed"] if rights else [])
                else:
                    raise ValueError(
                        "Not yet a verified installation recipe for this project. Source archive / Project page use."
                    )
                log = STATE / ("job-" + job + ".log")
                timeout = (
                    14400
                    if id in {"vep", "vep-cache", "open-cravat", "opencravat-models"}
                    else 3600
                )
                try:
                    with log.open("xb") as output:
                        p = subprocess.run(
                            command,
                            stdin=subprocess.DEVNULL,
                            stdout=output,
                            stderr=subprocess.STDOUT,
                            timeout=timeout,
                            env=dict(
                                os.environ,
                                PYTHONIOENCODING="utf-8",
                                PYTHONNOUSERSITE="1",
                                PYTHONUNBUFFERED="1",
                            ),
                        )
                except subprocess.TimeoutExpired as error:
                    raise RuntimeError(
                        f"Installation timed out after {timeout // 60} minutes. Log saved at {log}"
                    ) from error
                with log.open("rb") as output:
                    size = output.seek(0, os.SEEK_END)
                    output.seek(max(0, size - 64 * 1024))
                    log_tail = output.read(64 * 1024).decode("utf-8", errors="replace")
                if p.returncode:
                    raise ValueError(
                        "Installation fehlgeschlagen. "
                        + str(log)
                        + "\n"
                        + log_tail[-1000:]
                    )
                if action == "install-tool":
                    task = next(
                        (
                            t["id"]
                            for t in on_demand.CAT["tasks"]
                            if id in on_demand.mapped(t["id"])
                        ),
                        None,
                    )
                    checked = (
                        on_demand.status(task)
                        if task
                        else {
                            "state": "Installation completed; no assigned function check."
                        }
                    )
                else:
                    checked = probe(id)
                result = {
                    "installation": log_tail,
                    "installation_truncated": size > 64 * 1024,
                    "probe": checked,
                    "log": str(log),
                }
            record.update(
                state="complete",
                finished=now(),
                detail="Operation complete",
                result=result,
            )
        except Exception as error:
            record.update(state="failed", finished=now(), detail=str(error))
        finally:
            _finish(path, record)

    try:
        POOL.submit(work)
    except RuntimeError as error:
        record.update(
            state="failed",
            finished=now(),
            detail="Background execution could not start.",
        )
        _finish(path, record)
        raise RuntimeError(
            "The plugin job could not start. Retry after restarting the service."
        ) from error
    return {"job": job, "status": "Started in the background"}


def dispatch(action, r):
    if action == "list":
        return listing()
    if action == "submit":
        return submit(r)
    if action == "jobs":
        return {"jobs": jobs()}
    raise ValueError("Unbekannte Plugin-Funktion.")
