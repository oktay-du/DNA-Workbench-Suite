# Phase B — Rust report metadata

Read-only metadata for `Projects/Launcher/<profile>/<job>/Results/local-analysis-report.json`.

## Contract

| Item | Value |
| --- | --- |
| Command | `reports.metadata` (`person` required, read-only) |
| Rust binary | `dna-report-meta --root <workspace> --person <id>` |
| Python | `report_metadata.collect` is the reference reader |
| Selection | `DNA_REPORT_META_BACKEND=auto` (default), `python`, or `rust` |
| Fallback | Missing binary, non-zero exit, or payload mismatch returns the Python document with `backend=python-fallback` and `fallback` set. `backend=rust` raises instead of falling back. |

Fatal cases (`invalid_person`, `root_missing`, `profile_symlink`) use the same messages in both implementations. Per-file problems stay in `errors` and do not hide other reports. Symbolic links under the profile path are refused.

## Checks

| Command | Result |
| --- | --- |
| `cargo fmt --check` | Pass |
| `cargo clippy --all-targets --locked -- -D warnings` | Pass |
| `cargo test --locked` | Pass (2) |
| `python3 -m unittest discover -s DNA_Software/Launcher -p test_report_metadata.py` | Pass (8, including Rust parity) |

## Timing (this Cloud VM, one synthetic report, 11 runs)

| Path | Median | Min | Max |
| --- | --- | --- | --- |
| Python `collect` in-process | 0.071 ms | 0.068 ms | 0.158 ms |
| Rust release process, including startup, via `read(backend=rust)` | 0.991 ms | 0.632 ms | 1.162 ms |

Payloads matched. The Rust process is slower here because startup dominates a tiny JSON read. It stays opt-in behind parity; `auto` uses Rust only when the binary exists and the document matches Python. GNU `time` was not installed, so peak RSS was not recorded.

## Not in this phase

Profile-scoped query cache, streaming AI answers, and the new browser view remain later phases. GPU and Kiri were not run.
