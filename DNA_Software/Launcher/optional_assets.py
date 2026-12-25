# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# Required Notice: Copyright 2026 Oktay Du / OD — DNA Workbench
"""Guided, rights-reviewed asset staging. Never executes imported files."""

from pathlib import Path
import datetime, hashlib, json, os, shutil, urllib.request, uuid
import durable_store, network_io, security_paths

APP = Path(__file__).resolve().parent
ROOT = APP.parents[1]


def catalog():
    lock = json.loads((APP / "install-lock.json").read_text(encoding="utf-8"))
    audits = json.loads((APP / "project-audit.json").read_text(encoding="utf-8"))[
        "projects"
    ]
    import on_demand

    declarations = {
        r["asset_id"]: r
        for r in json.loads(
            (APP / "third-party-inventory.json").read_text(encoding="utf-8")
        )["items"]
        if r.get("asset_id")
    }
    result = []
    for item in lock["items"]:
        project = next((a for a in audits if a.get("url") == item.get("source")), {})
        license = (
            item.get("license")
            or project.get("license")
            or item.get("license_notice")
            or "Unknown; review upstream terms"
        )
        declaration = declarations.get(item["id"], {})
        license = declaration.get("license") or license
        source = item.get("source", "").lower()
        if "python-build-standalone" in source:
            license = "PSF-2.0 and included runtime dependency licenses"
        elif "webview2" in item["id"].lower():
            license = "Microsoft WebView2 terms and included third-party notices"
        elif item["id"] == "ubuntu-wsl":
            license = "Individual Ubuntu package licenses; retain installed copyright/source notices"
        restricted = bool(item.get("license_notice")) or any(
            s in license.lower()
            for s in (
                "academic",
                "noncommercial",
                "non-commercial",
                "noassertion",
                "unknown",
                "stanford",
            )
        )
        tool = next((k for k, v in on_demand.TOOLS.items() if v[1] == item["id"]), "")
        result.append(
            {
                "id": item["id"],
                "name": item["name"],
                "group": item["group"],
                "source": item.get("source") or item["url"],
                "license": license,
                "license_url": declaration.get("license_url")
                or project.get("license_url")
                or item.get("source")
                or item["url"],
                "restricted": restricted,
                "notice": item.get(
                    "license_notice",
                    "Review the upstream terms. Import/storage does not grant permission to use or redistribute an asset.",
                ),
                "cache_relative": item["relative_path"],
                "target": item.get("target")
                or "See the tool installer; staging alone is not installation",
                "expected_sha256": item.get("expected_sha256"),
                "tool": tool,
                "automatic_available": bool(
                    tool
                    and "unknown" not in license.lower()
                    and "noassertion" not in license.lower()
                    and on_demand.TOOLS[tool][2] not in ("manual", "windows-manual")
                ),
            }
        )
    return {
        "items": result,
        "notice": "Separate tools and datasets keep their own licenses. A checkbox or manual import does not override them.",
    }


def plan(asset):
    row = next((r for r in catalog()["items"] if r["id"] == asset), None)
    if row is None:
        raise ValueError("Choose a known asset")
    row = dict(row)
    staging = security_paths.contained(
        ROOT / "DNA_Software/ManualAssets", security_paths.identifier(asset)
    )
    if row["group"] == "references":
        staging = security_paths.contained(
            ROOT, "References/ManualAssets/" + security_paths.identifier(asset)
        )
    cache = security_paths.contained(ROOT, row["cache_relative"])
    row.update(
        staging_folder=str(staging),
        cache_path=str(cache),
        import_is_installation=False,
        exact_filename=cache.name,
    )
    if "rfmix" in asset.lower():
        row["license_text"] = (APP / "Notices/RFMIX-LICENSE.txt").read_text(
            encoding="utf-8"
        )
    return row


def stage(args):
    if args.get("rights_reviewed") is not True:
        raise ValueError(
            "Review upstream terms and confirm your necessary rights first"
        )
    row = plan(args["asset"])
    src = security_paths.input_file(args["file"])
    if args["mode"] not in ("copy", "move"):
        raise ValueError("Choose Copy or Move")
    before = src.stat()
    with src.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if row["expected_sha256"] and digest != row["expected_sha256"]:
        raise ValueError("Checksum differs from the pinned asset; source unchanged")
    if row["expected_sha256"]:
        dest = Path(row["cache_path"])
    else:
        dest = security_paths.contained(
            Path(row["staging_folder"]), digest[:16] + "-" + src.name
        )
    import on_demand

    with on_demand.archive_lock(dest):
        return _stage_file(args["mode"], row, src, before, digest, dest)


def _file_state(info):
    ctime_ns = info.st_ctime_ns if os.name == "nt" else 0
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, ctime_ns


def _stage_file(mode, row, src, before, digest, dest):
    if dest.exists():
        with dest.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(
                    "Destination contains different bytes; nothing overwritten"
                )
    elif src != dest:
        temp = dest.with_name(dest.name + "." + uuid.uuid4().hex + ".importing")
        missing = before.st_size - shutil.disk_usage(dest.parent).free
        if missing > 0:
            raise OSError(f"The staging folder needs {missing:,} more free bytes.")
        try:
            with src.open("rb") as incoming, temp.open("xb") as output:
                shutil.copyfileobj(incoming, output, length=1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            with temp.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Copied asset failed checksum validation")
            if _file_state(before) != _file_state(src.stat()):
                raise ValueError("Source changed; no import completed")
            durable_store.publish_new(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
    if mode == "move" and src != dest:
        if _file_state(before) != _file_state(src.stat()):
            raise ValueError(
                "Source changed; validated destination retained and source not removed"
            )
        # Make the verified destination visible after a crash before removing the source.
        if os.name != "nt":
            descriptor = os.open(
                dest.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
            )
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        receipt = record(row, dest, digest)
        if _file_state(before) != _file_state(src.stat()):
            raise ValueError(
                "Source changed; verified copy kept and source not removed"
            )
        src.unlink()
        return receipt
    return record(row, dest, digest)


def download(args):
    if args.get("rights_reviewed") is not True:
        raise ValueError(
            "Review upstream terms and confirm your necessary rights first"
        )
    row = plan(args["asset"])
    lock = json.loads((APP / "install-lock.json").read_text(encoding="utf-8"))
    item = next(i for i in lock["items"] if i["id"] == row["id"])
    expected = row["expected_sha256"]
    cache = Path(row["cache_path"])
    if expected:
        import on_demand

        pinned = item | {"expected_sha256": expected}
        saved = on_demand.fetch_verified(
            pinned, cache, reuse=on_demand.staged_reference(ROOT, pinned, cache.name)
        )
        return record(row, saved, expected.lower())

    folder = Path(row["staging_folder"])
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / ("." + uuid.uuid4().hex + ".part")
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False) if item.get("expected_md5") else None
    size = 0
    expected_size = item.get("expected_bytes")
    free = shutil.disk_usage(folder).free
    if expected_size and expected_size > free:
        raise OSError(
            f"The download folder needs {expected_size - free:,} more free bytes."
        )
    try:
        with (
            network_io.open_https(
                urllib.request.Request(
                    item["url"],
                    headers={"User-Agent": "DNAWorkbench-explicit-optional-download"},
                ),
                timeout=90,
            ) as response,
            part.open("xb") as output,
        ):
            headers = getattr(response, "headers", {})
            media_type = (
                headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            )
            if media_type in ("text/html", "application/xhtml+xml"):
                raise ValueError(
                    "The provider returned a web page instead of a download"
                )
            raw_length = headers.get("Content-Length", "")
            advertised = int(raw_length) if raw_length.isdecimal() else None
            if advertised is not None:
                if advertised > free:
                    raise OSError("The download does not fit in the staging folder.")
                if expected_size and advertised != expected_size:
                    raise ValueError("Download size differs from the catalog")
            while block := response.read(1024 * 1024):
                size += len(block)
                if size > free:
                    raise OSError("The download does not fit in the staging folder.")
                if expected_size and size > expected_size:
                    raise ValueError("Download size differs from the catalog")
                if advertised is not None and size > advertised:
                    raise ValueError("Download size differs from the provider response")
                sha256.update(block)
                if md5 is not None:
                    md5.update(block)
                output.write(block)
            output.flush()
            os.fsync(output.fileno())
        if not size or (expected_size and size != expected_size):
            raise ValueError("Download size differs from the catalog")
        if advertised is not None and size != advertised:
            raise ValueError("Download size differs from the provider response")
        digest = sha256.hexdigest()
        if md5 is not None and md5.hexdigest() != item["expected_md5"]:
            raise ValueError("Download checksum differs from the catalog")
        dest = security_paths.contained(folder, digest[:16] + "-" + cache.name)
        try:
            durable_store.publish_new(part, dest)
        except FileExistsError:
            with dest.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(
                        "Destination contains different bytes; nothing overwritten"
                    ) from None
        return record(row, dest, digest)
    finally:
        part.unlink(missing_ok=True)


def record(row, dest, digest):
    receipt = {
        "asset": row["id"],
        "sha256": digest,
        "bytes": dest.stat().st_size,
        "path": str(dest),
        "created": datetime.datetime.now().astimezone().isoformat(),
        "rights_reviewed": True,
        "license": row["license"],
        "installed": False,
        "executed": False,
        "status": "Verified bytes cached"
        if row["expected_sha256"]
        else "Stored for manual review; no trusted publisher hash",
    }
    receipts = security_paths.contained(
        ROOT / "DNA_Software/UserData/Launcher/AssetReceipts",
        security_paths.identifier(row["id"]) + ".json",
    )
    durable_store.write(receipts, receipt)
    return receipt
