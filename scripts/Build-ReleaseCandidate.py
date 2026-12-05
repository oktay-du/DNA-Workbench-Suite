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


def python_sbom(version: str):
    components = [
        {
            "type": "application",
            "name": "DNA-Workbench-Suite",
            "version": version,
            "bom-ref": "app:" + version,
        }
    ]
    for name, path in (
        ("dna-core", ROOT / "crates/dna-core/Cargo.toml"),
        ("dna-cli", ROOT / "crates/dna-cli/Cargo.toml"),
        ("dna-desktop", ROOT / "apps/desktop/src-tauri/Cargo.toml"),
    ):
        if path.is_file():
            components.append(
                {
                    "type": "library",
                    "name": name,
                    "version": version,
                    "bom-ref": "crate:" + name,
                }
            )
    # Record locked Python quality pins when present.
    req = ROOT / "requirements-dev.txt"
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
        "components": components,
    }


def notes(version: str, base: str, commit: str) -> str:
    return f"""# DNA Workbench Suite {version}

Candidate commit: `{commit}`  
Upgrade baseline: `{base}`

## Highlights

- Suite 2.0 TypeScript preview UI (`/v2`) and Tauri 2 desktop host (Windows x64 prioritized)
- Profile-scoped SQLite FTS5 search via `reports.search`
- `ai.report_stream` local-model adapter with explicit missing-model fallback
- Legacy `/app` and DNA_Launcher remain the default host until replacement flows are proven

## Validation

- Synthetic Python/Rust/Bun tests on the candidate branch
- Windows package smoke confirms staging layout only (not a clean-desktop GUI tour)
- Local llama.cpp `ai.report_stream` measured on Linux cloud host with synthetic reports
  (Qwen3-0.6B Q8_0; sources, profile isolation, cancel); Windows desktop re-measure still open
- Side-by-side package checks remain documented separately from an in-place 1.0.13 upgrade

## Release blockers

- Authenticode / notarization signing key is not available in this environment
- Clean Windows desktop host required for GUI dialog tour and 1.0.13 → RC upgrade retention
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
        json.dumps(python_sbom(version), indent=2) + "\n", encoding="utf-8"
    )
    (out / "RELEASE-NOTES.md").write_text(
        notes(version, args.base, commit), encoding="utf-8"
    )
    print(json.dumps({"rc_dir": str(out), "files": len(files), "commit": commit}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
