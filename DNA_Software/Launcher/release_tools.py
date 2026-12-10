"""Public release staging from an explicit allowlist. No personal workspace exports."""

from pathlib import Path
import hashlib, json, os, platform, plistlib, shutil, subprocess, sys, zipfile, urllib.parse

ROOT = Path(__file__).resolve().parents[2]
APP = Path(__file__).parent


def info():
    value = json.loads((APP / "project_info.json").read_text(encoding="utf-8"))
    for url in value.get("support_links", {}).values():
        parsed = urllib.parse.urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Support links must be public HTTPS URLs")
    return value


def verify():
    path = APP / "release-integrity.json"
    if not path.exists():
        return {
            "available": False,
            "status": "No release integrity manifest installed",
            "authenticated": False,
        }
    manifest = json.loads(path.read_text(encoding="utf-8"))
    results = []
    for row in manifest["files"]:
        p = (ROOT / row["path"]).resolve()
        if not p.is_relative_to(ROOT.resolve()) or p.is_symlink():
            raise ValueError("Invalid release manifest path")
        actual = None
        if p.is_file():
            with p.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
        results.append({"path": row["path"], "matches": actual == row["sha256"]})
    return {
        "available": True,
        "version": manifest["version"],
        "matches": all(x["matches"] for x in results),
        "files": results,
        "authenticated": False,
        "notice": "Unsigned checksums detect accidental changes against this local manifest. They do not prove publisher identity or resist replacement of both file and manifest.",
    }


LINUX_LAUNCHER = """#!/bin/sh
set -eu
cd "$(dirname "$(readlink -f "$0")")"
exec python3 DNA_Software/Launcher/dna_cli.py desktop
"""


MAC_LAUNCHER = """#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export PATH
PYTHON=$(command -v python3.12 || command -v python3 || true)
if [ -z "$PYTHON" ] || ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    /usr/bin/osascript -e 'display alert "DNA Workbench needs Python 3.12 or later."'
    exit 1
fi
exec "$PYTHON" DNA_Software/Launcher/dna_cli.py desktop
"""


def zip_entry(bundle, name, data, mode=0o644):
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (0o100000 | mode) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    bundle.writestr(info, data)


def build_desktop_zip(archive, mac_viewer=None):
    """Package native desktop entry points and the public workspace source."""
    import public_package

    archive = Path(archive)
    archive.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        if mac_viewer is None:
            zip_entry(bundle, "DNA-Workbench.sh", LINUX_LAUNCHER, 0o755)
            seen.add("DNA-Workbench.sh")
        else:
            prefix = "DNA-Workbench.app/Contents/"
            zip_entry(bundle, prefix + "MacOS/DNAWorkbench", MAC_LAUNCHER, 0o755)
            zip_entry(bundle, prefix + "MacOS/DNAWorkbenchWebView", mac_viewer, 0o755)
            zip_entry(
                bundle,
                prefix + "Info.plist",
                plistlib.dumps(
                    {
                        "CFBundleIdentifier": "io.github.oktay-du.DNAWorkbenchSuite",
                        "CFBundleExecutable": "DNAWorkbench",
                        "CFBundleName": "DNA Workbench",
                        "CFBundlePackageType": "APPL",
                        "CFBundleShortVersionString": json.loads(
                            (APP / "install-lock.json").read_text(encoding="utf-8")
                        )["app_version"],
                        "LSMinimumSystemVersion": "13.0",
                        "NSHighResolutionCapable": True,
                        "NSAppTransportSecurity": {
                            "NSExceptionDomains": {
                                "127.0.0.1": {
                                    "NSExceptionAllowsInsecureHTTPLoads": True
                                },
                            },
                        },
                    }
                ),
            )
        payload = list(public_package.entries(native=True))
        selected = payload + list(public_package.presentation_entries())
        for name in (
            "README.md",
            "LICENSE",
            "THIRD_PARTY.md",
            "SECURITY.md",
            "RELEASING.md",
        ):
            selected.append((APP / "Public" / name, name))
        for source, target in selected:
            if target in seen or not source.is_file():
                continue
            seen.add(target)
            if target == "DNA_Software/Launcher/release-integrity.json":
                zip_entry(
                    bundle,
                    target,
                    public_package.integrity_manifest(payload),
                )
            else:
                bundle.write(source, target)
    return archive


def build_linux_zip(archive):
    return build_desktop_zip(archive)


def desktop_arch(machine):
    try:
        return {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}[
            machine.lower()
        ]
    except KeyError:
        raise ValueError(f"Unsupported desktop architecture: {machine}") from None


def stage_desktop(target, arch):
    version = json.loads((APP / "install-lock.json").read_text(encoding="utf-8"))[
        "app_version"
    ]
    dest = ROOT / "DNAWorkbench_Release" / version
    if target == "macos":
        if sys.platform != "darwin":
            raise ValueError(
                "Building the macOS application requires macOS and Xcode tools."
            )
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(prefix="dna-macos-build-") as folder:
            binary = Path(folder) / "DNAWorkbenchWebView"
            swift_arch = "x86_64" if arch == "x64" else "arm64"
            subprocess.run(
                [
                    "/usr/bin/xcrun",
                    "swiftc",
                    "-O",
                    "-target",
                    swift_arch + "-apple-macos13.0",
                    str(APP / "MacWebView.swift"),
                    "-o",
                    str(binary),
                ],
                check=True,
            )
            archive = build_desktop_zip(
                dest / f"DNAWorkbench-macOS-{arch}.zip", binary.read_bytes()
            )
    else:
        archive = build_linux_zip(dest / f"DNAWorkbench-Linux-{arch}.zip")
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    files = [{"path": archive.name, "sha256": digest, "bytes": archive.stat().st_size}]
    (dest / "release.json").write_text(
        json.dumps(
            {
                "version": version,
                "author": "OD",
                "target": target,
                "architecture": arch,
                "files": files,
                "signed": False,
                "publication_status": "Prepared locally; not uploaded to GitHub",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (dest / "SHA256SUMS.txt").write_text(
        digest + "  " + archive.name + "\n", encoding="ascii"
    )
    return str(dest)


def prepare(arch="x64"):
    import public_package, command_bus

    version = json.loads((APP / "install-lock.json").read_text(encoding="utf-8"))[
        "app_version"
    ]
    dest = ROOT / "DNAWorkbench_Release" / version
    if arch == "arm64":
        dest = dest / "windows-arm64"
    dest.mkdir(parents=True, exist_ok=True)
    launcher = "DNA_Launcher_ARM64.exe" if arch == "arm64" else "DNA_Launcher.exe"
    selected = [
        (ROOT / launcher, "DNA_Launcher.exe"),
        (ROOT / "DNAWorkbench_Source.zip", "DNAWorkbench_Source.zip"),
    ]
    if arch == "arm64":
        config = ROOT / (launcher + ".config")
        if config.is_file():
            selected.append((config, "DNA_Launcher.exe.config"))
    selected += [
        (APP / "Public" / name, name)
        for name in [
            "README.md",
            "LICENSE",
            "THIRD_PARTY.md",
            "SECURITY.md",
            "RELEASING.md",
        ]
    ]
    selected += list(public_package.presentation_entries())
    selected += [
        (src, target)
        for src, target in public_package.entries()
        if target.startswith("Samples/")
    ]
    files = []
    for src, name in selected:
        if not src.is_file():
            raise ValueError("Build/public source package missing: " + name)
        data = src.read_bytes()
        (dest / name).parent.mkdir(parents=True, exist_ok=True)
        (dest / name).write_bytes(data)
        files.append(
            {
                "path": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    # All command schemas, including new workflows, are generated from the live registry.
    commands = command_bus.manifest()
    commands["app"].pop("root", None)
    (dest / "commands.json").write_text(
        json.dumps(commands, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    files.append(
        {
            "path": "commands.json",
            "sha256": hashlib.sha256((dest / "commands.json").read_bytes()).hexdigest(),
            "bytes": (dest / "commands.json").stat().st_size,
        }
    )
    (dest / "release.json").write_text(
        json.dumps(
            {
                "version": version,
                "author": "OD",
                "files": files,
                "signed": False,
                "publication_status": "Prepared locally; not uploaded to GitHub",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (dest / "SHA256SUMS.txt").write_text(
        "\n".join(x["sha256"] + "  " + x["path"] for x in files) + "\n",
        encoding="ascii",
    )
    archive = dest / f"DNAWorkbench-Windows-{arch}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for row in files:
            if row["path"] != "DNAWorkbench_Source.zip":
                z.write(dest / row["path"], row["path"])
    with archive.open("rb") as stream:
        archive_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    files.append(
        {"path": archive.name, "sha256": archive_hash, "bytes": archive.stat().st_size}
    )
    (dest / "release.json").write_text(
        json.dumps(
            {
                "version": version,
                "author": "OD",
                "files": files,
                "signed": False,
                "publication_status": "Prepared locally; not uploaded to GitHub",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (dest / "SHA256SUMS.txt").write_text(
        "\n".join(x["sha256"] + "  " + x["path"] for x in files) + "\n",
        encoding="ascii",
    )
    return str(dest)


def stage_appimage_payload(destination):
    """Seal the files copied into this AppImage, independent of earlier builds."""
    import public_package

    manifest = destination / "DNA_Software/Launcher/release-integrity.json"
    staged = []
    for source, name in public_package.entries(native=True):
        target = destination / name
        if target == manifest:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        staged.append((target, name))
    manifest.write_bytes(public_package.integrity_manifest(staged))


def _file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install_appimage_payload(source, destination):
    """Refresh only checksum-allowlisted application files; preserve runtime data."""
    import security_paths
    import stat
    import tempfile

    source, destination = Path(source).resolve(), Path(destination).resolve()
    manifest_path = source / "DNA_Software/Launcher/release-integrity.json"
    manifest_bytes = manifest_path.read_bytes()
    digest = hashlib.sha256(manifest_bytes).hexdigest()
    marker = security_paths.contained(
        destination, "DNA_Software/UserData/Launcher/appimage-payload.sha256"
    )
    manifest = json.loads(manifest_bytes)
    entries = manifest["files"] + [
        {"path": "DNA_Software/Launcher/release-integrity.json", "sha256": digest}
    ]
    validated = []
    repair_mode = []
    existing = set()
    for row in entries:
        name = row["path"]
        if name in existing:
            raise ValueError("AppImage contains a duplicate destination")
        existing.add(name)
        if not (
            name.startswith(
                (
                    "DNA_Software/Launcher/",
                    "DNA_Software/Start/",
                    "Samples/",
                    "crates/dna-core/",
                    "crates/dna-cli/",
                )
            )
            or name
            in (
                "DNA.cmd",
                "requirements-desktop.txt",
                "Cargo.lock",
                "Cargo.toml",
                "apps/web/dist/assets/main.js",
                "apps/web/dist/assets/main.css",
                "apps/web/dist/assets/dist-js.js",
                "bin/dna-report-meta",
                "bin/dna-workbench",
            )
        ):
            raise ValueError("AppImage update contains an unmanaged destination")
        src = security_paths.contained(source, name)
        target = security_paths.contained(destination, name)
        expected = row["sha256"]
        mode = 0o755 if src.stat().st_mode & 0o111 else 0o644
        if target.is_file() and _file_digest(target) == expected:
            if os.name != "nt" and stat.S_IMODE(target.stat().st_mode) != mode:
                repair_mode.append((target, mode))
            continue
        if _file_digest(src) != expected:
            raise ValueError("AppImage payload checksum mismatch")
        validated.append((src, target, name, expected, mode))
    for target, mode in repair_mode:
        target.chmod(mode)
    for src, target, name, expected, mode in validated:
        if target.is_file():
            backup = security_paths.contained(
                destination, "DNA_Software/Backups/AppImage/" + digest[:16] + "/" + name
            )
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                shutil.copyfile(target, backup)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".appimage-update-", dir=target.parent)
        try:
            with os.fdopen(fd, "w+b") as stream, src.open("rb") as incoming:
                shutil.copyfileobj(incoming, stream, length=1024**2)
                stream.flush()
                stream.seek(0)
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("AppImage payload checksum mismatch")
                if os.name != "nt":
                    os.fchmod(stream.fileno(), mode)
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)
    if (
        not marker.is_file()
        or marker.read_text(encoding="ascii", errors="replace") != digest
    ):
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(digest, encoding="ascii")
    return str(destination)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="Stage the native release zip")
    parser.add_argument(
        "--install-appimage", nargs=2, metavar=("SOURCE", "DESTINATION")
    )
    parser.add_argument(
        "--target",
        choices=("auto", "windows", "linux", "macos"),
        default="auto",
        help="auto builds the package for this operating system",
    )
    parser.add_argument(
        "--arch", choices=("x64", "arm64"), help="Target desktop architecture"
    )
    args = parser.parse_args(argv)
    if args.install_appimage:
        print(install_appimage_payload(*args.install_appimage))
        return 0
    target = args.target
    if target == "auto":
        target = (
            "windows"
            if os.name == "nt"
            else "macos"
            if sys.platform == "darwin"
            else "linux"
        )
    if target == "windows":
        print(prepare(args.arch or "x64"))
    else:
        print(stage_desktop(target, args.arch or desktop_arch(platform.machine())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
