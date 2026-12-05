# Suite 2.0 migration roadmap

Working branch: `migration/suite-v2`  
Do not merge to `main` or cut a release until the maintainer accepts a completed phase set.

## Baseline

| Field | Value |
| --- | --- |
| Remote base branch | `origin/main` |
| Base SHA | `d014415bbbdb512bb833dc38f18b32797215b69a` |
| Latest release at start | `v1.0.13` (Tool compatibility and performance) |
| GitHub CI on base | Build and synthetic checks / Security / Project website — success on that SHA |
| Cloud host | Cursor Cloud Ubuntu, Python 3.12, Node 26.13.0, Rust/cargo 1.83.0 present |
| Open PRs at start | none |

## Phase status

| Phase | Delivery | Status | Result SHA | Verify command | Result | Known deviation | Follow-up |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | Reproducible cloud start and bootstrap | complete on branch | `1b554ef` | `bash scripts/cloud-setup.sh` | Maintainer squash of the cloud setup onto `d014415` | Windows-only tests skipped on Linux; GATK/GrampsWeb/ARM64 limits retained | Phase B |
| B | Rust read-only report metadata (`reports.metadata`) with Python parity and explicit fallback | complete on branch | see Phase B tip | `cargo test --locked`; `python3 -m unittest discover -s DNA_Software/Launcher -p test_report_metadata.py` | Payloads match. Rust process median ~0.99 ms vs in-process Python ~0.07 ms on one synthetic report | Process startup dominates this small read; cache and AI stream are Phase C | Phase C |
| C | Shared API, data access, FTS, cache; AI dialog stream | pending | — | — | — | — | — |
| D | New UI/services, Tauri preview, headless + web preview | pending | — | — | — | — | — |
| E | Port remaining Python/C# by priority; tool adapters on platforms | pending | — | — | — | — | — |
| F | Upgrade/rollback, packaging, signable artifacts, docs | pending | — | — | — | — | — |

## First integrated slice (after Phase A)

Synthetic project: select profile → report overview → same read contract → AI answer with source. Requires Rust report-metadata read, parity with the Python response, profile-scoped query cache, first browser view, cache hit on second fetch, fixture revision bump for third fetch. CI may simulate the AI stream; a real local model run needs a separate evidence note.

## Inventory snapshot

```bash
python3 scripts/Build-FeatureInventory.py
```

The script writes `quality-reports/feature-inventory.json` (not committed). After Phase B the counts are 80 catalog tasks, 9 workflows, 47 tools, 279 typed commands, 31 UI routes, and 36 languages.

## Cloud bootstrap

```bash
bash scripts/cloud-setup.sh
```

Repository copy of the Cursor install entry: `.cursor/environment.json` (calls the setup script). The dashboard environment may still be DB-managed until the maintainer saves a proposed update.
