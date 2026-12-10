from system_tools import windows_executable
import durable_store
import network_io
import security_paths
import hardware

"""Public metadata and immutable update staging. No personal DNA is transmitted."""
from portable_paths import distro_name
from pathlib import Path
import datetime, hashlib, os, re, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request, uuid
from contextlib import nullcontext, suppress
from concurrent.futures import ThreadPoolExecutor
import fast_gzip as gzip
import portable_json as json

ROOT = Path(__file__).resolve().parents[2]
APP = Path(__file__).parent
STATE = ROOT / "DNA_software/user data/launcher/dependencies"
STATE.mkdir(parents=True, exist_ok=True)
LOCK = json.loads((APP / "install-lock.json").read_text(encoding="utf-8"))
NOW = lambda: datetime.datetime.now().astimezone().isoformat()
UPDATE_GUARD = threading.Lock()
UPDATE_JOB = {}
UPDATE_REVIEW = {}
UPDATE_CHECKING = False
REVIEW_LIFETIME = 600
RELEASE_METADATA_LIMIT = 4 * 1024 * 1024


def write(path, obj):
    durable_store.write(path, obj)


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def get(url, method="GET"):
    if not url.startswith("https://"):
        raise ValueError("Updater only accepts HTTPS sources.")
    return network_io.open_https(
        urllib.request.Request(
            url,
            method=method,
            headers={
                "User-Agent": "DNAWorkbench/0.3-local-updater",
                "Accept": "application/json",
            },
        ),
        timeout=30,
    )


def version(value):
    return tuple(int(n) for n in re.findall(r"\d+", value)[:4])


def app_version(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.(\d+))?", value)
    if not match:
        raise ValueError("Unsupported application release version")
    major, minor, patch, channel, sequence = match.groups()
    rank = {"alpha": 0, "beta": 1, "rc": 2, None: 3}
    return (int(major), int(minor), int(patch), rank[channel], int(sequence or 0))


def app_get(url):
    return network_io.open_windows_release(url) if os.name == "nt" else get(url)


def app_asset(release):
    repo = LOCK["release_repository"]
    tag = urllib.parse.quote(release["tag_name"], safe="")
    url = f"https://github.com/{repo}/releases/download/{tag}/DNA_Launcher.exe"
    assets = release.get("assets")
    for asset in assets if isinstance(assets, list) else ():
        if not isinstance(asset, dict):
            continue
        digest = asset.get("digest")
        if (
            asset.get("name") == "DNA_Launcher.exe"
            and asset.get("browser_download_url") == url
            and isinstance(digest, str)
            and re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)
            and type(asset.get("size")) is int
            and 0 < asset["size"] <= 256 * 1024 * 1024
        ):
            return asset
    return None


def read_release_metadata(response):
    raw = response.read(RELEASE_METADATA_LIMIT + 1)
    if len(raw) > RELEASE_METADATA_LIMIT:
        raise ValueError("Release metadata exceeds the supported size")
    return json.loads(raw)


def check_app(item, result, include_preview):
    repo = LOCK.get("release_repository", "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("No valid public release repository has been configured")
    endpoint = f"https://api.github.com/repos/{repo}/releases"
    with app_get(
        endpoint + ("?per_page=20" if include_preview else "/latest")
    ) as response:
        data = read_release_metadata(response)
    if not isinstance(data, list if include_preview else dict):
        raise ValueError("Unexpected application release metadata")
    eligible = []
    for release in data if include_preview else [data]:
        if (
            not isinstance(release, dict)
            or release.get("draft")
            or (release.get("prerelease") and not include_preview)
        ):
            continue
        try:
            key = app_version(release["tag_name"])
        except (KeyError, ValueError, TypeError):
            continue
        eligible.append((key, release))
    installed = app_version(item["version"])
    result["status"] = (
        "No newer release found" if include_preview else "No newer stable release found"
    )
    if not eligible:
        return
    key, release = max(eligible, key=lambda candidate: candidate[0])
    asset = app_asset(release)
    if include_preview and not asset and key > installed:
        for candidate_key, candidate in sorted(
            eligible, key=lambda entry: entry[0], reverse=True
        ):
            if candidate_key <= installed:
                break
            candidate_asset = app_asset(candidate)
            if candidate_asset:
                key, release, asset = candidate_key, candidate, candidate_asset
                break
    result.update(latest=release["tag_name"], release_url=release.get("html_url", ""))
    if key > installed:
        if asset is None:
            result["status"] = "Release has no verified Windows x64 launcher"
        else:
            result.update(status="Newer version available", assets=[asset])


def all_items():
    repo = LOCK.get("release_repository", "").strip()
    app = {
        "id": "app",
        "name": "DNA_Launcher.exe",
        "relative_path": "DNA_Launcher.exe",
        "source": "https://github.com/" + repo if repo else "",
        "group": "core",
        "version": LOCK["app_version"],
    }
    return [app] + LOCK["items"]


def snapshot():
    tested = load(ROOT / "DNA_Software/Logs/installation-verification.json", {})
    checks = tested.get("checks", {})
    updates = load(STATE / "updates.json", {}).get("items", {})
    rows = []
    for item in all_items():
        p = ROOT / item["relative_path"]
        installed = ""
        state = "Not loaded"
        ready = False
        source = item.get("source", "")
        probe = next(
            (
                key
                for key in checks
                if key.lower() in item["id"]
                or key.lower() in source.rsplit("/", 1)[-1].lower()
            ),
            None,
        )
        if probe:
            rec = checks[probe]
            installed = rec.get("detail", "").splitlines()[0][:140]
            ready = rec.get("ready", False)
            state = "Recently successfully tested" if ready else "Test not successful"
        if item["id"] == "python-windows":
            installed = "Python " + sys.version.split()[0]
            state = "Aktiv"
            ready = True
        if item["id"] == "app":
            installed = LOCK["app_version"]
            state = "Aktive App"
            ready = True
        if item["id"] == "webview2-runtime":
            exes = list((ROOT / item["target"]).glob("**/msedgewebview2.exe"))
            installed = "156.0.4314.58" if exes else ""
            ready = bool(exes)
            state = "Portable runtime is available" if ready else "Missing"
        if p.is_file() and not ready:
            state = "Archive / data file available (not confirmed as a running tool)"
        update = updates.get(item["id"], {})
        rows.append(
            {
                "id": item["id"],
                "name": item["name"],
                "group": item["group"],
                "locked_version": item.get("version", item.get("commit", "Unknown")),
                "installed_version": installed
                or ("Datendatei" if p.is_file() else "Not tested"),
                "latest_version": update.get("latest", "Not checked online"),
                "status": state,
                "update_status": update.get("status", ""),
                "available": p.is_file(),
                "path": str(p),
                "license": item.get(
                    "license", item.get("license_notice", "Siehe Projektquelle")
                ),
                "source": source,
                "checked_at": tested.get("checked_at", ""),
                "optional": item["group"] not in ["core"],
            }
        )
    return {
        "app_version": LOCK["app_version"],
        "release_repository": LOCK.get("release_repository", ""),
        "app_update_status": "No public release repository configured yet"
        if not LOCK.get("release_repository")
        else "Releasequelle konfiguriert",
        "checked": NOW(),
        "items": rows,
    }


def check_updates(ids, include_preview=False):
    selected = [i for i in all_items() if i["id"] in ids]
    started = NOW()
    previous = load(STATE / "updates.json", {}).get("items", {})

    def repository(item):
        if item["id"] == "app":
            return None
        match = re.fullmatch(
            r"https://github.com/([^/]+/[^/]+)/*", item.get("source", "")
        )
        return match[1].lower() if match else None

    def one(item, repo, releases):
        old = previous.get(item["id"], {})
        r = {
            "id": item["id"],
            "checked": started,
            "latest": item.get("version", "Unknown"),
        }
        try:
            if item["id"] == "app":
                check_app(item, r, include_preview)
                return item["id"], r
            if repo:
                if repo not in releases:
                    try:
                        with get(
                            "https://api.github.com/repos/" + repo + "/releases/latest"
                        ) as response:
                            releases[repo] = read_release_metadata(response)
                    except (OSError, ValueError) as error:
                        releases[repo] = error
                release = releases[repo]
                if isinstance(release, Exception):
                    raise release
                r.update(
                    latest=release["tag_name"],
                    release_url=release["html_url"],
                    assets=[
                        {
                            k: a.get(k)
                            for k in ["name", "size", "browser_download_url", "digest"]
                        }
                        for a in release.get("assets", [])
                    ],
                )
                r["status"] = (
                    "Newer version available"
                    if version(r["latest"]) > version(item.get("version", ""))
                    else "No newer stable release found"
                )
            elif item["group"] == "references":
                with get(item["url"], "HEAD") as response:
                    headers = response.headers
                    r.update(
                        etag=headers.get("ETag", ""),
                        last_modified=headers.get("Last-Modified", ""),
                        bytes=headers.get("Content-Length", ""),
                    )
                r["latest"] = r.get("last_modified") or item.get(
                    "version", "Data version unknown"
                )
                r["status"] = (
                    "Source metadata modified; new version load separately"
                    if old
                    and any(
                        old.get(k) != r.get(k)
                        for k in ["etag", "last_modified", "bytes"]
                    )
                    else "Source metadata collected; no automatic reassessment"
                )
            else:
                r["status"] = "Set version; check current release source manually"
            if item.get("license_notice"):
                r["status"] = item["license_notice"]
        except Exception as e:
            r["status"] = "Online verification failed:" + str(e)
        return item["id"], r

    # Check separate sources concurrently, but fetch a shared repository only once.
    groups = {}
    for item in selected:
        repo = repository(item)
        key = ("repository", repo) if repo else ("item", item["id"])
        groups.setdefault(key, []).append((item, repo))

    def check_group(group):
        releases = {}
        return [one(item, repo, releases) for item, repo in group]

    if len(groups) > 1:
        with ThreadPoolExecutor(max_workers=4) as executor:
            found = dict(
                row
                for group in executor.map(check_group, groups.values())
                for row in group
            )
    else:
        found = dict(check_group(next(iter(groups.values()), ())))
    results = {item["id"]: found[item["id"]] for item in selected}
    # Another check may have completed while these requests were in flight.
    update_state = STATE / "updates.json"
    with durable_store.lock_for(update_state):
        current = load(update_state, {}).get("items", {})
        for key, value in results.items():
            if value["checked"] >= str(current.get(key, {}).get("checked", "")):
                current[key] = value
        write(update_state, {"checked": NOW(), "items": current})
    return {"checked": len(results), "items": results}


def _verified_reference(path, expected, version, url, publisher_hash_verified):
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest.lower() != expected.lower():
        raise ValueError("Existing reference checksum differs; nothing overwritten")
    return {
        "status": "Verified reference reused",
        "path": str(path),
        "version": version,
        "sha256": digest,
        "bytes": path.stat().st_size,
        "source": url,
        "publisher_hash_verified": publisher_hash_verified,
    }


def stage(ids, *, checked=None):
    import durable_store

    if checked is None:
        checked = load(STATE / "updates.json", {}).get("items", {})
    results = []
    done_clinvar = set()
    for item in [i for i in all_items() if i["id"] in ids]:
        result = {"id": item["id"], "status": "Failed"}
        owned_part = None
        try:
            is_app = item["id"] == "app"
            if item.get("license_notice"):
                raise ValueError(item["license_notice"])
            item_url = item.get("url", "")
            if item_url.startswith("https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_"):
                base = item_url.removesuffix(".tbi")
                if base not in done_clinvar:
                    results.append(stage_clinvar(item))
                    done_clinvar.add(base)
                continue
            update = checked.get(item["id"], {})
            latest = update.get("latest", "")
            asset = None
            if is_app:
                if update.get("status") != "Newer version available" or app_version(
                    latest
                ) <= app_version(item["version"]):
                    raise ValueError(
                        "Check for a newer Windows application release first"
                    )
                asset = app_asset(
                    {"tag_name": latest, "assets": update.get("assets", [])}
                )
                if asset is None:
                    raise ValueError(
                        "No verified Windows launcher in the selected release"
                    )
                url = asset["browser_download_url"]
                expected = asset["digest"].split(":", 1)[1]
                name, size, v = asset["name"], asset["size"], latest
            elif update.get("status") == "Newer version available":
                target_name = item["name"].replace(
                    item.get("version", "").lstrip("v"), latest.lstrip("v")
                )
                asset = next(
                    (
                        a
                        for a in update.get("assets", [])
                        if a["name"] == target_name
                        and (a.get("digest") or "").startswith("sha256:")
                    ),
                    None,
                )
                if not asset:
                    raise ValueError(
                        "Not a clearly matching release artifact with Publisher-SHA256. source and installation recipe check."
                    )
                url = asset["browser_download_url"]
                expected = asset["digest"].split(":", 1)[1]
                name = asset["name"]
                size = asset["size"]
                v = latest
            else:
                url = item["url"]
                expected = item.get("expected_sha256")
                name = Path(item["relative_path"]).name
                size = item.get("expected_bytes")
                v = item.get("version", "snapshot")
            if name in [".", ".."] or any(c in name for c in "\\/:"):
                raise ValueError("Inadmissible artifact name.")
            reference = item.get("group") == "references"
            if reference and not asset and expected:
                existing = security_paths.contained(ROOT, item["relative_path"])
                reused = _verified_reference(
                    existing, expected, v, url, not bool(item.get("checksum_origin"))
                )
                if reused:
                    result.update(reused)
                    results.append(result)
                    continue
            if reference:
                key = (
                    expected.lower()
                    if expected
                    else datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                    + "_"
                    + os.urandom(3).hex()
                )
                if expected and not re.fullmatch(r"[a-f0-9]{64}", key):
                    raise ValueError("Invalid reference checksum")
                dest = security_paths.contained(
                    ROOT,
                    "References/Updates/"
                    + security_paths.identifier(item["id"])
                    + "/"
                    + key
                    + "/"
                    + name,
                )
                reused = (
                    _verified_reference(
                        dest,
                        expected,
                        v,
                        url,
                        bool(asset or not item.get("checksum_origin")),
                    )
                    if expected
                    else None
                )
                if reused:
                    result.update(reused)
                    results.append(result)
                    continue
            else:
                dest = (
                    ROOT
                    / "DNA_Software/Updates"
                    / item["id"]
                    / (
                        datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                        + "_"
                        + os.urandom(3).hex()
                    )
                    / name
                )
            if reference and expected:
                import on_demand

                pinned = {
                    "url": url,
                    "expected_sha256": expected,
                    "expected_bytes": size,
                }
                if not asset and item.get("expected_md5"):
                    pinned["expected_md5"] = item["expected_md5"]
                with nullcontext() if asset else on_demand.archive_lock(existing):
                    # A guided import or tool installer may have filled the same
                    # catalog cache between the first check and acquiring the lock.
                    if not asset:
                        reused = _verified_reference(
                            existing,
                            expected,
                            v,
                            url,
                            not bool(item.get("checksum_origin")),
                        )
                        if reused:
                            result.update(reused)
                            results.append(result)
                            continue
                    on_demand.fetch_verified(pinned, dest)
                result.update(
                    status="Separately loaded; setup/data verification still required",
                    path=str(dest),
                    version=v,
                    sha256=expected.lower(),
                    publisher_hash_verified=bool(
                        asset or not item.get("checksum_origin")
                    ),
                    bytes=dest.stat().st_size,
                    source=url,
                )
                durable_store.write(dest.parent / "manifest.json", result)
                results.append(result)
                continue
            # Legacy publisher MD5 detects transfer errors only; it is not authentication.
            dest.parent.mkdir(parents=True, exist_ok=reference)
            part = dest.with_name(dest.name + ".part")
            limit = int(size) if size else None
            if limit is not None:
                missing = limit - shutil.disk_usage(dest.parent).free
                if missing > 0:
                    raise OSError(
                        f"The download folder needs {missing:,} more free bytes."
                    )
            sha = hashlib.sha256()
            expected_md5 = None if asset else item.get("expected_md5")
            md5 = hashlib.md5(usedforsecurity=False) if expected_md5 else None
            count = 0
            download = app_get if is_app else get
            with download(url) as response, part.open("xb") as out:
                owned_part = part
                while block := response.read(8 * 1024 * 1024):
                    count += len(block)
                    if limit is not None and count > limit:
                        raise ValueError("Download exceeded its published size")
                    out.write(block)
                    sha.update(block)
                    if md5 is not None:
                        md5.update(block)
                out.flush()
                os.fsync(out.fileno())
            if limit is not None and count != limit:
                raise ValueError("Download size is different.")
            if expected and sha.hexdigest().lower() != expected.lower():
                raise ValueError("SHA256 is not true.")
            if md5 is not None and md5.hexdigest() != expected_md5.lower():
                raise ValueError("MD5 is not true.")
            if not count:
                raise ValueError("Empty download.")
            part.replace(dest)
            result.update(
                status="Separately loaded; setup/data verification still required",
                path=str(dest),
                version=v,
                sha256=sha.hexdigest(),
                publisher_hash_verified=bool(
                    expected and (asset or not item.get("checksum_origin"))
                ),
                bytes=count,
                source=url,
            )
            write(dest.parent / "manifest.json", result)
        except Exception as e:
            result["error"] = str(e)
        finally:
            if owned_part is not None:
                try:
                    owned_part.unlink(missing_ok=True)
                except OSError as error:
                    result["cleanup_warning"] = str(error)
        results.append(result)
    durable_store.write(STATE / "downloads.json", {"finished": NOW(), "items": results})
    return {
        "items": results,
        "note": "Active versions and personal DNA were not overwritten.",
    }


def launcher_machine(path):
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise ValueError("Update is not a Windows executable")
        stream.seek(int.from_bytes(header[60:64], "little"))
        signature = stream.read(6)
    if len(signature) != 6 or signature[:4] != b"PE\x00\x00":
        raise ValueError("Update is not a Windows executable")
    return int.from_bytes(signature[4:], "little")


def bootstrap_launcher(launcher):
    subprocess.run(
        [str(launcher), "--bootstrap-check"],
        cwd=ROOT,
        check=True,
        timeout=90,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def launcher_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def preserve_launcher(source, destination):
    try:
        os.link(source, destination)
    except FileExistsError:
        raise
    except OSError:
        with source.open("rb") as incoming, destination.open("xb") as outgoing:
            try:
                shutil.copyfileobj(incoming, outgoing)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            except OSError:
                with suppress(OSError):
                    outgoing.close()
                with suppress(OSError):
                    destination.unlink(missing_ok=True)
                raise


def installed_app_version():
    lock = load(APP / "install-lock.json", {})
    installed = lock.get("app_version") if isinstance(lock, dict) else None
    if not isinstance(installed, str):
        raise ValueError("The installed application version could not be verified.")
    return app_version(installed)


def record_upgrade(manifest, result):
    try:
        write(manifest, result)
    except OSError as error:
        result["manifest_warning"] = str(error)


def activate_launcher(launcher, staged, update, result):
    original_version = installed_app_version()
    if app_version(update["latest"]) <= original_version:
        raise ValueError(
            "The selected release is no longer newer than the installed version."
        )

    original_digest = launcher_digest(launcher)
    backup = staged.with_name("DNA_Launcher.previous.exe")
    manifest = staged.parent / "manifest.json"
    result["backup"] = str(backup)
    try:
        preserve_launcher(launcher, backup)
        if launcher_digest(backup) != original_digest:
            raise ValueError("The recovery launcher failed its SHA-256 check.")
        staged.replace(launcher)
    except (OSError, ValueError) as error:
        result.update(status="Application upgrade could not start", error=str(error))
        record_upgrade(manifest, result)
        raise RuntimeError(
            f"Could not replace the current launcher: {error}"
        ) from error

    try:
        bootstrap_launcher(launcher)
        if installed_app_version() != app_version(update["latest"]):
            raise ValueError(
                "The installed version does not match the selected release"
            )
    except Exception as error:
        try:
            if launcher_digest(backup) != original_digest:
                raise ValueError("The recovery launcher failed its SHA-256 check.")
            restore = staged.with_name("DNA_Launcher.restore.exe")
            preserve_launcher(backup, restore)
            if launcher_digest(restore) != original_digest:
                raise ValueError(
                    "The staged recovery launcher failed its SHA-256 check."
                )
            restore.replace(launcher)
            if launcher_digest(launcher) != original_digest:
                raise ValueError("The restored launcher failed its SHA-256 check.")
            bootstrap_launcher(launcher)
            if installed_app_version() != original_version:
                raise ValueError("The application version could not be restored.")
        except Exception as recovery_error:
            message = (
                f"Update failed: {str(error).rstrip('.')}. Recovery could not be verified: "
                f"{str(recovery_error).rstrip('.')}. Recovery launcher: {backup}"
            )
            result.update(status="Application recovery required", error=message)
            record_upgrade(manifest, result)
            raise RuntimeError(message) from recovery_error
        message = f"Update failed: {str(error).rstrip('.')}. The previous version was restored."
        result.update(
            status="Application update rolled back", path=str(launcher), error=message
        )
        record_upgrade(manifest, result)
        raise RuntimeError(message) from error

    result.update(status="Application upgraded", path=str(launcher))
    record_upgrade(manifest, result)
    return result


def upgrade_app(include_preview=False, *, reviewed=None):
    if os.name != "nt":
        raise ValueError("The launcher upgrade requires Windows x64")
    import msvcrt

    launcher = security_paths.contained(ROOT, "DNA_Launcher.exe")
    if launcher_machine(launcher) != 0x8664:
        raise ValueError("The launcher upgrade requires Windows x64")
    lock = security_paths.contained(ROOT, "DNA_Software/Updates/app/.upgrade.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+b") as handle:
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("A launcher upgrade is already running") from error
        update = check_updates(["app"], include_preview)["items"]["app"]
        if reviewed is not None and (
            update["status"] != "Newer version available"
            or update["latest"] != reviewed["latest"]
            or update["assets"][0]["digest"] != reviewed["digest"]
            or update["assets"][0]["size"]
            != reviewed.get("size", update["assets"][0]["size"])
        ):
            raise ValueError("The available update changed. Check for updates again.")
        if update["status"] != "Newer version available":
            return update
        result = stage(["app"], checked={"app": update})["items"][0]
        if not result.get("publisher_hash_verified"):
            raise RuntimeError(
                result.get("error", "Launcher update could not be verified")
            )
        staged = security_paths.contained(
            ROOT, Path(result["path"]).relative_to(ROOT).as_posix()
        )
        if (
            launcher_digest(staged) != result["sha256"]
            or launcher_machine(staged) != 0x8664
        ):
            raise ValueError("Staged launcher failed its SHA-256 or x64 check")
        if reviewed is not None:
            assert_workspace_idle()
        return activate_launcher(launcher, staged, update, result)


def update_status():
    import agent_control

    installed = load(APP / "install-lock.json", {})
    installed = installed.get("app_version") if isinstance(installed, dict) else None
    blocked = ""
    try:
        app_version(installed)
    except (TypeError, ValueError):
        installed = ""
        blocked = "The installed application version could not be verified."
    if installed and os.name != "nt":
        blocked = "Application updates here require Windows x64."
    elif installed and agent_control.GUI:
        blocked = "Close the classic launcher and connect this preview to the headless workspace to install updates."
    elif installed:
        try:
            launcher = security_paths.contained(ROOT, "DNA_Launcher.exe")
            if launcher_machine(launcher) != 0x8664:
                blocked = "Application updates here require Windows x64."
        except (OSError, ValueError):
            blocked = "No Windows x64 launcher was found in this workspace."
    with UPDATE_GUARD:
        return {
            "installed": installed,
            "instance": agent_control.INSTANCE,
            "blocked": blocked,
            "job": dict(UPDATE_JOB),
        }


def assert_workspace_idle():
    import batch_intake, plugin_hub, profile_transfer, source_batch, suite_api, workflows

    batch_intake.assert_idle()
    source_batch.assert_idle()
    workflows.assert_idle()
    if profile_transfer.has_active_worker():
        raise RuntimeError("Wait for profile transfers before installing an update.")
    with suite_api.LOCK:
        if suite_api.jobs_running():
            raise RuntimeError("Wait for running jobs before installing an update.")
    with plugin_hub.GUARD:
        if plugin_hub.ACTIVE:
            raise RuntimeError("Wait for running jobs before installing an update.")


def review_update(include_preview):
    global UPDATE_CHECKING
    status = update_status()
    if status["blocked"] or status["installed"] != LOCK["app_version"]:
        raise ValueError(status["blocked"] or "Restart the workspace to continue.")
    with UPDATE_GUARD:
        if UPDATE_JOB.get("phase") == "running":
            raise ValueError("An application update is already running.")
        if UPDATE_CHECKING:
            raise ValueError("An application update check is already running.")
        UPDATE_CHECKING = True
        UPDATE_REVIEW.clear()
    try:
        online = check_updates(["app"], include_preview)["items"]["app"]
        if online["status"].startswith("Online verification failed:"):
            raise ValueError(online["status"])
        available = online["status"] == "Newer version available"
        asset = online["assets"][0] if available else None
        result = {
            "installed": status["installed"],
            "instance": status["instance"],
            "latest": online["latest"],
            "available": available,
            "status": online["status"],
        }
        if asset:
            result.update(
                review_id=uuid.uuid4().hex, size=asset["size"], digest=asset["digest"]
            )
        with UPDATE_GUARD:
            if UPDATE_JOB.get("phase") == "failed":
                UPDATE_JOB.clear()
            if asset:
                UPDATE_REVIEW[include_preview] = {
                    "latest": online["latest"],
                    "digest": asset["digest"],
                    "size": asset["size"],
                    "id": result["review_id"],
                    "expires": time.monotonic() + REVIEW_LIFETIME,
                }
        return result
    finally:
        with UPDATE_GUARD:
            UPDATE_CHECKING = False


def install_reviewed_update(include_preview, target, confirmed, review_id=None):
    if not confirmed:
        raise ValueError("Confirm the selected update before installing.")
    status = update_status()
    if status["blocked"] or status["installed"] != LOCK["app_version"]:
        raise ValueError(status["blocked"] or "Restart the workspace to continue.")
    assert_workspace_idle()
    with UPDATE_GUARD:
        review = UPDATE_REVIEW.get(include_preview)
        if (
            UPDATE_CHECKING
            or UPDATE_JOB.get("phase") == "running"
            or not review
            or review["latest"] != target
            or review.get("expires", 0) <= time.monotonic()
            or (review_id is not None and review_id != review["id"])
        ):
            raise ValueError("Check for updates again before installing.")
        UPDATE_REVIEW.clear()
        UPDATE_JOB.update(phase="running", target=target, error="")

    def run():
        try:
            upgrade_app(include_preview, reviewed=review)
        except Exception as error:
            with UPDATE_GUARD:
                UPDATE_JOB.update(phase="failed", error=str(error))
        else:
            with UPDATE_GUARD:
                UPDATE_JOB.update(phase="installed")

    try:
        threading.Thread(target=run, name="launcher-update").start()
    except RuntimeError as error:
        with UPDATE_GUARD:
            UPDATE_JOB.update(phase="failed", error=str(error))
        raise
    return update_status()


def stage_clinvar(item):
    import durable_store
    import on_demand

    base = item["url"].removesuffix(".tbi")
    urls = [base, base + ".tbi"]
    checks = {}

    def checksum(url):
        with get(url + ".md5") as response:
            text = response.read(2048).decode()
        m = re.search(r"\b[a-fA-F0-9]{32}\b", text)
        if not m:
            raise ValueError("ClinVar publisher MD5 is missing.")
        return m[0].lower()

    for url in urls:
        checks[url] = checksum(url)
    snapshot = hashlib.sha256(
        "|".join(checks[url] for url in urls).encode()
    ).hexdigest()
    folder = security_paths.contained(
        ROOT,
        "References/Updates/ClinVar/"
        + ("GRCh38" if "GRCh38" in base else "GRCh37")
        + "/"
        + snapshot,
    )
    manifest = security_paths.contained(folder, "manifest.json")
    with on_demand.archive_lock(manifest):
        result = _complete_clinvar_snapshot(item, base, folder, checks, checksum)
        durable_store.write(manifest, result)
    return result


def _clinvar_hashes(stream, output=None, *, free_bytes=None, expected_size=None):
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    size = 0
    while block := stream.read(8 * 1024 * 1024):
        size += len(block)
        if output is not None:
            if expected_size is not None and size > expected_size:
                raise ValueError("ClinVar download exceeded its announced size.")
            if size > free_bytes:
                raise OSError(
                    f"The reference folder needs {size - free_bytes:,} more free bytes."
                )
            output.write(block)
        md5.update(block)
        sha.update(block)
    return md5.hexdigest(), sha.hexdigest(), size


def _download_clinvar_artifact(url, pending):
    with get(url) as response:
        headers = getattr(response, "headers", {})
        length = headers.get("Content-Length")
        expected_size = (
            int(length) if length and re.fullmatch(r"[0-9]{1,20}", length) else None
        )
        free_bytes = shutil.disk_usage(pending.parent).free
        if expected_size is not None and expected_size > free_bytes:
            raise OSError(
                f"The reference folder needs {expected_size - free_bytes:,} more free bytes."
            )
        with pending.open("xb") as output:
            result = _clinvar_hashes(
                response, output, free_bytes=free_bytes, expected_size=expected_size
            )
            if expected_size is not None and result[2] != expected_size:
                raise ValueError(
                    "ClinVar download size differs from the announced size."
                )
            output.flush()
            os.fsync(output.fileno())
    return result


def _complete_clinvar_snapshot(item, base, folder, checks, checksum):
    import tempfile

    import durable_store

    artifacts = []
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        for url, expected_md5 in checks.items():
            dest = security_paths.contained(folder, url.rsplit("/", 1)[-1])
            pending = None
            if dest.exists():
                if not dest.is_file():
                    raise ValueError("ClinVar destination is not a regular file.")
                with dest.open("rb") as stream:
                    md5, sha, size = _clinvar_hashes(stream)
            else:
                pending = Path(temporary) / dest.name
                md5, sha, size = _download_clinvar_artifact(url, pending)
            if not size or md5 != expected_md5:
                raise ValueError(
                    "ClinVar publisher MD5 differs; snapshot was not confirmed."
                )
            if checksum(url) != expected_md5:
                raise ValueError("ClinVar changed during the download.")
            if pending is not None:
                durable_store.publish_new(pending, dest)
            artifacts.append(
                {
                    "file": dest.name,
                    "sha256": sha,
                    "publisher_md5": expected_md5,
                    "bytes": size,
                }
            )
    with gzip.open(folder / "clinvar.vcf.gz", "rb") as f:
        if not f.readline(1024).startswith(b"##fileformat=VCF"):
            raise ValueError("No readable ClinVar VCF found.")
    return {
        "id": item["id"],
        "status": "ClinVar snapshot and index downloaded; validation required before activation",
        "path": str(folder),
        "version": NOW(),
        "artifacts": artifacts,
        "source": base,
        "publisher_hash_verified": False,
        "publisher_md5_matches": True,
        "integrity_note": "Downloaded over HTTPS. Publisher MD5 checks detect transfer errors; they do not authenticate the publisher. SHA-256 is recorded locally, not independently publisher-verified.",
    }


def foundation():
    import on_demand

    # Public recipe for the selected core scientific tools; no licensed RFMix.
    archives = {"samtools-1-25-tar-bz2", "bcftools-1-25-tar-bz2"}
    if not hardware.windows_arm64():
        archives.add("mosdepth")
    items = [i for i in LOCK["items"] if i["id"] in archives]
    plan = STATE / "foundation-plan.json"
    write(plan, items)
    for item in items:
        path = security_paths.contained(ROOT, item["relative_path"])
        on_demand.fetch_verified(item, path)
    mount = "/mnt/" + ROOT.drive[0].lower() + ROOT.as_posix()[2:].rstrip("/")
    cmd = [
        windows_executable("wsl.exe"),
        "-d",
        distro_name(ROOT),
        "-u",
        "root",
        "--",
        "bash",
        mount + "/DNA_Software/Launcher/install-foundation.sh",
        mount,
    ]
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    (STATE / "foundation.log").write_text(result.stdout, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(
            "Foundation installation failed; see " + str(STATE / "foundation.log")
        )
    return {
        "status": "Linux-Analysegrundlage eingerichtet",
        "log": str(STATE / "foundation.log"),
    }


if __name__ == "__main__":
    try:
        import argparse

        parser = argparse.ArgumentParser(
            description="Inspect, download, or upgrade the Windows launcher."
        )
        parser.add_argument(
            "action",
            choices=("snapshot", "check", "stage", "install-foundation", "upgrade"),
        )
        parser.add_argument("ids", nargs="*")
        parser.add_argument(
            "--include-preview",
            action="store_true",
            help="Include opt-in prereleases in app discovery",
        )
        args = parser.parse_intermixed_args()
        action, ids = args.action, args.ids
        if action == "upgrade" and ids not in ([], ["app"]):
            parser.error("upgrade supports only the Windows application")
        result = (
            snapshot()
            if action == "snapshot"
            else check_updates(ids, args.include_preview)
            if action == "check"
            else stage(ids)
            if action == "stage"
            else upgrade_app(args.include_preview)
            if action == "upgrade"
            else foundation()
            if action == "install-foundation"
            else None
        )
        if result is None:
            raise ValueError("Unbekannte Aktion")
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)
