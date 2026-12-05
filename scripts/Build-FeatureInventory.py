#!/usr/bin/env python3
"""Build a machine-readable Suite 2.0 migration feature inventory.

Reads catalog.json, command_bus definitions, workflows.RECIPES, on_demand.TOOLS,
UI hash routes and documented C# dialog entry points. Writes JSON only — no
personal profile data.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "DNA_Software" / "Launcher"
sys.path.insert(0, str(LAUNCHER))

import command_bus  # noqa: E402
import on_demand  # noqa: E402
import workflows  # noqa: E402

# Stable C# dialog entry points observed in Launcher.cs / ModernShell.cs.
# These remain transitional until Tauri replaces the Windows shell.
CSHARP_DIALOGS = [
    {
        "id": "csharp.new_person",
        "title": "Neue Person",
        "file": "DNA_Software/Launcher/Launcher.cs",
        "user_task": "Create a profile",
        "new_entry": "pending:ui.profiles",
    },
    {
        "id": "csharp.check_files",
        "title": "Check files and import them locally",
        "file": "DNA_Software/Launcher/Launcher.cs",
        "user_task": "Pre-import recognition and checksum check",
        "new_entry": "pending:ui.intake",
    },
    {
        "id": "csharp.import_files",
        "title": "Import DNA files locally",
        "file": "DNA_Software/Launcher/Launcher.cs",
        "user_task": "Import selected local DNA files",
        "new_entry": "pending:ui.intake",
    },
    {
        "id": "csharp.source_database",
        "title": "Source database",
        "file": "DNA_Software/Launcher/Launcher.cs",
        "user_task": "Browse registered sources for the active profile",
        "new_entry": "pending:ui.sources",
    },
    {
        "id": "csharp.folder_browser",
        "title": "Select local data folder",
        "file": "DNA_Software/Launcher/ModernShell.cs",
        "user_task": "Choose a local folder via native dialog",
        "new_entry": "tauri:dialog.open.directory",
    },
    {
        "id": "csharp.open_files",
        "title": "Select local files",
        "file": "DNA_Software/Launcher/ModernShell.cs",
        "user_task": "Choose local files via native dialog",
        "new_entry": "tauri:dialog.open.file",
    },
]


_REF_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]*$")
_SHA_OK = re.compile(r"^[0-9a-f]{40}$")


def _git_dirs() -> tuple[Path | None, Path | None]:
    """Return (git_dir, common_dir). common_dir holds shared refs for worktrees."""
    git = ROOT / ".git"
    git_dir: Path | None = None
    if git.is_dir():
        git_dir = git
    elif git.is_file():
        text = git.read_text(encoding="utf-8").strip()
        if text.startswith("gitdir:"):
            target = Path(text.split(":", 1)[1].strip())
            if not target.is_absolute():
                target = (ROOT / target).resolve()
            git_dir = target if target.is_dir() else None
    if git_dir is None:
        return None, None
    common = git_dir
    marker = git_dir / "commondir"
    if marker.is_file():
        raw = marker.read_text(encoding="utf-8").strip()
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = (git_dir / candidate).resolve()
        if candidate.is_dir():
            common = candidate
    return git_dir, common


def _packed_ref(common_dir: Path, name: str) -> str | None:
    packed = common_dir / "packed-refs"
    if not packed.is_file():
        return None
    for line in packed.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("#") or line.startswith("^"):
            continue
        parts = line.split(" ", 1)
        if len(parts) == 2 and parts[1] == name and _SHA_OK.fullmatch(parts[0]):
            return parts[0]
    return None


def _resolve_ref_file(
    git_dir: Path, common_dir: Path, name: str, depth: int = 0
) -> str | None:
    if depth > 8 or not _REF_OK.fullmatch(name):
        return None
    for base in (git_dir, common_dir):
        path = base / name
        if path.is_file():
            value = path.read_text(encoding="utf-8").strip()
            if value.startswith("ref: "):
                return _resolve_ref_file(
                    git_dir, common_dir, value[5:].strip(), depth + 1
                )
            if _SHA_OK.fullmatch(value):
                return value
            return None
    return _packed_ref(common_dir, name)


def git_sha(ref: str = "HEAD") -> str:
    """Resolve a git ref by reading .git only — no process spawn."""
    if not _REF_OK.fullmatch(ref):
        return "unknown"
    git_dir, common_dir = _git_dirs()
    if git_dir is None or common_dir is None:
        return "unknown"
    candidates = [ref]
    if ref == "HEAD":
        candidates = ["HEAD"]
    elif not ref.startswith("refs/"):
        candidates = [
            f"refs/remotes/{ref}",
            f"refs/heads/{ref}",
            f"refs/tags/{ref}",
            ref,
        ]
    for name in candidates:
        resolved = _resolve_ref_file(git_dir, common_dir, name)
        if resolved:
            return resolved
    return "unknown"


def load_catalog() -> dict:
    return json.loads((LAUNCHER / "catalog.json").read_text(encoding="utf-8"))


def ui_routes() -> list[dict]:
    text = (LAUNCHER / "app.js").read_text(encoding="utf-8")
    match = re.search(r"const nav\s*=\s*\[(.*?)\];", text, re.S)
    routes: list[dict] = []
    if match:
        for route_id, icon in re.findall(
            r'\["([^"]+)"\s*,\s*"([^"]*)"', match.group(1)
        ):
            routes.append(
                {
                    "id": route_id,
                    "icon": icon,
                    "hash": f"#{route_id}",
                    "legacy_entry": f"webview:{route_id}",
                    "new_entry": f"pending:web.route.{route_id}",
                    "status": "inventory",
                }
            )
    # Aliases handled by the router but not always listed in nav.
    for alias in ("import", "reports", "variants", "health", "plugins"):
        if not any(item["id"] == alias for item in routes):
            if re.search(rf'route === ["\']{re.escape(alias)}["\']', text):
                routes.append(
                    {
                        "id": alias,
                        "icon": "",
                        "hash": f"#{alias}",
                        "legacy_entry": f"webview:{alias}",
                        "new_entry": f"pending:web.route.{alias}",
                        "status": "inventory",
                    }
                )
    return routes


def command_rows(definitions: list[dict]) -> list[dict]:
    rows = []
    for item in definitions:
        command_id = item["id"]
        rows.append(
            {
                "user_task": item.get("description") or command_id,
                "legacy_entry": f"command:{command_id}",
                "new_entry": f"pending:contract:{command_id}",
                "command": command_id,
                "schema": item.get("inputSchema") or {},
                "read_only": bool(item.get("readOnly")),
                "effects": list(item.get("effects") or []),
                "output": "json-rpc / CLI / MCP shared response",
                "data_ownership": "active profile when person/task required; else workspace",
                "platform_requirements": "python-service",
                "test": "python -m unittest discover -s DNA_Software/Launcher -p 'test_*.py'",
                "status": "baseline-compatible",
            }
        )
    return rows


def catalog_rows(catalog: dict) -> list[dict]:
    rows = []
    for task in catalog.get("tasks") or []:
        task_id = task["id"]
        tools = list(task.get("tools") or [])
        rows.append(
            {
                "user_task": task.get("title") or task_id,
                "legacy_entry": f"catalog:{task_id}",
                "new_entry": f"pending:ui.task.{task_id}",
                "command": f"workflow/task:{task_id}",
                "schema": {
                    "fields": task.get("fields") or [],
                    "kind": task.get("kind"),
                    "action": task.get("action"),
                },
                "output": "job folder / report assets under profile",
                "data_ownership": "selected profile",
                "platform_requirements": {
                    "platform": task.get("platform"),
                    "tools": tools,
                },
                "test": "synthetic catalog/workflow tests",
                "status": "inventory",
                "category": task.get("category"),
                "step": task.get("step"),
            }
        )
    return rows


def workflow_rows() -> list[dict]:
    rows = []
    for recipe, meta in workflows.RECIPES.items():
        title, title_de, icon, steps = meta
        rows.append(
            {
                "user_task": title,
                "legacy_entry": f"workflow:{recipe}",
                "new_entry": f"pending:ui.workflow.{recipe}",
                "command": f"workflows.start:{recipe}",
                "schema": {"recipe": recipe, "steps": list(steps)},
                "output": "multi-step job track",
                "data_ownership": "selected profile",
                "platform_requirements": "per-step catalog tools",
                "test": "scripts/Benchmark-Workflows.py + workflow unit tests",
                "status": "inventory",
                "title_de": title_de,
                "icon": icon,
            }
        )
    return rows


def tool_rows() -> list[dict]:
    rows = []
    # REQUIREMENTS is keyed by catalog task id, not installable tool id.
    # TOOLS stores (source, artifact, recipe) for each tool.
    for tool in sorted(on_demand.TOOLS):
        source, artifact, recipe = on_demand.TOOLS[tool]
        rows.append(
            {
                "user_task": f"Install or launch tool {tool}",
                "legacy_entry": f"tool:{tool}",
                "new_entry": f"pending:adapter:{tool}",
                "command": f"on_demand:{tool}",
                "schema": {
                    "tool": tool,
                    "source": source,
                    "artifact": artifact,
                    "recipe": recipe,
                },
                "output": "installed binary / container / package path",
                "data_ownership": "workspace Downloads / Sources / managed images",
                "platform_requirements": {"recipe": recipe, "artifact": artifact},
                "test": "tool_runtime / on_demand / smoke fixtures where present",
                "status": "inventory",
            }
        )
    return rows


def known_limitations() -> list[dict]:
    return [
        {
            "id": "gatk-jetty",
            "area": "GATK",
            "summary": (
                "Restored GATK 4.7.0.0 ships Jetty 9.4 again; CVE-2026-2332 and "
                "CVE-2026-10050 are recorded, not locally backported. Spark beyond "
                "the registered validation route is not certified."
            ),
            "evidence": [
                "docs/RELEASE_VALIDATION.md",
                "docs/SECURITY_COMPATIBILITY.md",
            ],
            "migration_note": "Preserve typed adapter; do not claim GPU/Kiri/Spark parity without a host run.",
        },
        {
            "id": "grampsweb-sentry-network",
            "area": "GrampsWeb",
            "summary": (
                "Gramps Web keeps pinned image hardening; manufacturer API 3.26.0 "
                "Sentry limitation remains. Outbound networking/DNS restored for "
                "SMTP-style integrations is not proof of a live family service."
            ),
            "evidence": [
                "docs/RELEASE_VALIDATION.md",
                "docs/SECURITY_COMPATIBILITY.md",
            ],
            "migration_note": "Keep isolated origin for embedded reports; service manager owns lifecycle.",
        },
        {
            "id": "arm64-tool-runs",
            "area": "portability",
            "summary": (
                "Most installable tools remain route-only on ARM64; RFMix has an "
                "executed AArch64 process run. Shared workflows lack a complete ARM64 track run."
            ),
            "evidence": ["docs/TOOL_RUNTIME.md"],
            "migration_note": "Mark emulated ARM64 paths explicitly; prefer verified native routes.",
        },
        {
            "id": "linux-path-case",
            "area": "cloud-tests",
            "summary": (
                "Some synthetic tests assume Windows drive letters or case-insensitive "
                "Results/results paths; those skips/failures are expected on Linux Cloud."
            ),
            "evidence": ["AGENTS.md"],
            "migration_note": "Record platform skips separately from regressions in Phase A baseline.",
        },
    ]


def build_inventory(base_ref: str = "origin/main") -> dict:
    catalog = load_catalog()
    definitions = command_bus.definitions()
    languages = json.loads(
        (LAUNCHER / "Locales" / "languages.json").read_text(encoding="utf-8")
    )
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_sha": git_sha(base_ref),
        "generated_on_sha": git_sha("HEAD"),
        "base_ref": base_ref,
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "counts": {
            "catalog_tasks": len(catalog.get("tasks") or []),
            "catalog_categories": len(catalog.get("categories") or []),
            "shared_workflows": len(workflows.RECIPES),
            "installable_tools": len(on_demand.TOOLS),
            "typed_commands": len(definitions),
            "ui_routes": len(ui_routes()),
            "csharp_dialogs": len(CSHARP_DIALOGS),
            "languages": len(languages),
        },
        "languages": languages,
        "modules_target": {
            "domain_core": "crates/dna-core",
            "cli": "crates/dna-cli",
            "service": "crates/dna-service",
            "desktop": "apps/desktop",
            "web": "apps/web",
            "adapters": "adapters",
            "legacy_python": "DNA_Software/Launcher",
            "legacy_csharp": "DNA_Software/Launcher/*.cs",
        },
        "known_limitations": known_limitations(),
        "features": {
            "catalog_tasks": catalog_rows(catalog),
            "workflows": workflow_rows(),
            "tools": tool_rows(),
            "commands": command_rows(definitions),
            "ui_routes": ui_routes(),
            "csharp_dialogs": CSHARP_DIALOGS,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "quality-reports" / "feature-inventory.json",
    )
    parser.add_argument(
        "--base-ref",
        default="origin/main",
        help="Git ref whose SHA is recorded as the migration baseline",
    )
    args = parser.parse_args()
    inventory = build_inventory(base_ref=args.base_ref)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "base_sha": inventory["base_sha"],
                "generated_on_sha": inventory["generated_on_sha"],
                "counts": inventory["counts"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
