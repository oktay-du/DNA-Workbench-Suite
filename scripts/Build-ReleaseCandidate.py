#!/usr/bin/env python3
"""Assemble Suite 2.0 release-candidate metadata without publishing.

Writes versioned checksums, a CycloneDX-ish SBOM summary and draft notes under
DNAWorkbench_Release/<version>/rc/. Does not sign packages and does not upload
GitHub Releases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "DNA_Software/Launcher/install-lock.json"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def collect_artifacts(folder: Path):
    rows = []
    if not folder.is_dir():
        return rows
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        relative = str(path.relative_to(folder)).replace("\\", "/")
        if relative == "rc" or relative.startswith("rc/"):
            continue
        # Ignore smoke scratch trees if a host left them under the stage folder.
        if relative == "_smoke_source" or relative.startswith("_smoke_source/"):
            continue
        if path.name.endswith(".sha256") or path.name in {
            "SBOM.json",
            "RELEASE-NOTES.md",
            "candidate-manifest.json",
            "SHA256SUMS",
        }:
            continue
        rows.append(
            {
                "path": relative,
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
        )
    return rows


def build_sbom(version: str):
    components = [
        {
            "type": "application",
            "name": "DNA-Workbench-Suite",
            "version": version,
            "bom-ref": "app:" + version,
        }
    ]
    crates = {}
    for lock in (ROOT / "Cargo.lock", ROOT / "apps/desktop/src-tauri/Cargo.lock"):
        for package in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]:
            ref = f"pkg:cargo/{package['name']}@{package['version']}"
            component = {
                "type": "library",
                "name": package["name"],
                "version": package["version"],
                "bom-ref": ref,
                "purl": ref,
            }
            if "checksum" in package:
                component["hashes"] = [
                    {"alg": "SHA-256", "content": package["checksum"]}
                ]
            crates[ref] = component
    components.extend(crates.values())
    # Record locked Python quality pins when present.
    req = ROOT / "tools/requirements/requirements-dev.txt"
    if req.is_file():
        for line in req.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "==" not in line:
                continue
            pkg, ver = line.split("==", 1)
            components.append(
                {
                    "type": "library",
                    "name": pkg.strip(),
                    "version": ver.strip().split()[0],
                    "bom-ref": "pypi:" + pkg.strip(),
                    "scope": "optional",
                }
            )
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tools": [{"vendor": "DNA Workbench", "name": "Build-ReleaseCandidate.py"}],
            "component": components[0],
            "properties": [
                {"name": "host.platform", "value": platform.platform()},
                {"name": "host.python", "value": platform.python_version()},
            ],
        },
        "components": components[1:],
    }


def notes(version: str, base: str, commit: str) -> str:
    return f"""# DNA Workbench Suite {version}

Candidate commit: `{commit}`  
Upgrade baseline: `{base}`

## Highlights

- Suite 2.0 TypeScript preview UI (`/v2`) and Tauri 2 desktop host (Windows x64 prioritized)
- Profile-scoped SQLite FTS5 search via `reports.search`
- Incremental local report answers in the browser and the Tauri preview, with a buffered CLI compatibility path
- Native headless command client and offline WebView2 bootstrap for the Windows preview installer
- Legacy `/app` and DNA_Launcher remain the default host until replacement flows are proven

## Validation

- The staging smoke validates the package layout and available commands.
- Record actual GUI, upgrade and local-model results against the binaries and commit used for each test.

## Release blockers

- Authenticode / notarization signing key is not available in this environment
- Confirm installer startup and native dialogs on a clean Windows desktop before promotion
- Maintainer approval required before merge to main or GitHub Release publication
"""


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--version",
        default=None,
        help="RC version (default: install-lock app_version)",
    )
    parser.add_argument(
        "--base",
        default="1.0.13",
        help="Previous released version for upgrade notes",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=None,
        help="Optional folder of built packages to checksum",
    )
    args = parser.parse_args(argv)
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    version = args.version or lock["app_version"]
    commit = (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    )
    out = ROOT / "DNAWorkbench_Release" / version / "rc"
    out.mkdir(parents=True, exist_ok=True)
    artifact_root = args.artifacts or (ROOT / "DNAWorkbench_Release" / version)
    files = collect_artifacts(artifact_root)
    checksums = out / "SHA256SUMS"
    checksums.write_text(
        "\n".join(f"{row['sha256']}  {row['path']}" for row in files)
        + ("\n" if files else ""),
        encoding="utf-8",
    )
    manifest = {
        "version": version,
        "commit": commit,
        "base_version": args.base,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "signing": {
            "status": "blocked",
            "detail": "No Authenticode/notarization signing key in this environment",
        },
        "files": files,
    }
    (out / "candidate-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (out / "SBOM.json").write_text(
        json.dumps(build_sbom(version), indent=2) + "\n", encoding="utf-8"
    )
    (out / "RELEASE-NOTES.md").write_text(
        notes(version, args.base, commit), encoding="utf-8"
    )
    print(json.dumps({"rc_dir": str(out), "files": len(files), "commit": commit}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
