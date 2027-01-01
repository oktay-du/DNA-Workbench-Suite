# Code quality and performance

The build workflow checks Python, C#, JavaScript, HTML, CSS, PowerShell, Shell, workflow definitions and the optional R adapter. Development tools are separate from the end-user runtime.

| Tool | Version / configuration | Purpose |
| --- | --- | --- |
| Ruff | 0.17.6, hash-locked | Python errors, unused bindings and consistent formatting |
| .NET analyzers | .NET 8 recommended rules, warnings fail the build | C# correctness, culture-safe protocols and allocation/lookup issues |
| ESLint | 10.16.0 | Recommended JavaScript checks with classic-script globals derived from actual page script groups |
| Prettier | 3.10.2 | JavaScript, HTML and CSS readability |
| Stylelint | 18.2.0 | CSS syntax, unknown properties, invalid colors and duplicate declarations |
| HTML Validate | 11.25.0 | HTML structure, IDs and required attributes |
| jscpd | 5.4.3 | Exact duplicate blocks of at least 12 lines and 100 tokens |
| Bun | 1.4.5 in CI | Quality runtime, native JSONC lock parsing and lock-contract tests |
| Atheris | 3.1.0, hash-locked | Coverage-guided parser fuzzing with synthetic seeds |

PSScriptAnalyzer, ShellCheck, actionlint, CodeQL, Bandit, Bearer and dependency audits are described in [Security checks](SECURITY_CHECKS.md). Positive controls verify that the web checks and duplicate detector actually reject invalid examples. Native tests verify catalog serialization and startup defaults after C# changes.

## Run locally

```powershell
python -m pip install --require-hashes -r tools/requirements/requirements-quality.txt
ruff check DNA_Software/Launcher scripts fuzz
ruff format --check DNA_Software/Launcher scripts fuzz
npm ci --prefix tools/quality --ignore-scripts
npm audit --prefix tools/quality
bun tools/quality/lock-contract.mjs
bun test --cwd tools/quality
bun run --cwd tools/quality check:bun
python scripts/Benchmark-Workflows.py --output quality-reports/benchmarks.json
```

Use Node 26, Python 3.12 and Bun 1.4.5. Without Bun, use `npm run check:node --prefix tools/quality` for the quality runner. Install the dependencies in `tools/requirements/requirements-dev.txt` for the complete synthetic regression suite. On Windows, build with `DNA_Software/Launcher/build.ps1`, then run `scripts/Test-NativeContracts.ps1` using Windows PowerShell. The native compiler remains compatible with C# 5 / .NET Framework 4.8; analyzers are enabled in the SDK project. On Linux, `sh DNA_Software/Launcher/build_linux.sh` writes `DNAWorkbench-Linux-x64.zip`.

Web reports are written to `quality-reports/`. Formatting and fixes are reviewed changes, not automatic modifications to DNA-processing algorithms. The ESLint/config-array minimatch overrides select patched 11.0.10 for GHSA-g3hv-75wg-m249; npm audit and positive-control checks cover the locked tool graph.

## Bun installation and lock contracts

The npm lock remains the source for dependency updates and npm audit. The migrated `bun.lock` records the same package versions and SHA-512 integrity values, including optional platform variants. Five Bun tests reject version/integrity changes, missing/extra packages, root-dependency drift and changed security overrides. Installed inventory checks require every non-optional locked version, reject unlocked versions and resolve both ESLint minimatch overrides to 11.0.10. Optional binaries for other platforms need not be installed.

An optional Bun installation uses the same node_modules directory:

```powershell
bun install --cwd tools/quality --frozen-lockfile --ignore-scripts --use-system-ca --linker hoisted
bun tools/quality/lock-contract.mjs
```

Keep lifecycle scripts disabled and integrity verification enabled. TLS uses the system trust store; do not disable certificate validation. On Windows with a locally trusted HTTPS inspection CA, npm audit may need Node's `--use-system-ca` option as well. After a deliberate npm dependency update, regenerate the Bun lock and run the contracts before committing both locks.

CI pins the setup-bun action by commit and Bun to 1.4.5. It retains npm ci and npm audit, then runs the Bun contracts/tests and the full quality runner under Bun. Local clean-install measurements favored npm; see [performance evidence](PERFORMANCE.md). This workflow change has been linted locally, not executed on GitHub yet.

`bun run --cwd tools/quality check:bun:smol` additionally forwards Bun's memory-oriented `--smol` mode to the actual scanner process. It is an opt-in comparison mode; measurements did not establish a reliable parent-process RAM improvement for this workload. The normal runtime remains the default. Neither mode skips lint, formatting, duplicate detection, UI regression checks or their positive controls.

## Performance evidence

The duplicate check uses jscpd 5.4.3's `runJscpd` API in the current Bun/Node process. The vendor still selects the same native Rust binary for the host; the extra JavaScript CLI wrapper process is unnecessary. Formats, exclusions, thresholds and both the real scan and deliberately duplicated positive control are retained. Launch errors, signals and nonzero exit statuses fail the check. A prior report is removed before each scan, so even a zero exit without a fresh report cannot silently accept stale results. Two additional Bun tests exercise real duplicate detection/exclusions and scanner failure/stale-output cases.

ESLint's derived classic-script declaration metadata is computed once per source file. Only name sets are retained, not full syntax trees; local and window-exported names remain separate. The cache lasts for one configuration import and subsequent quality invocations rebuild it from source. The full generated configuration was compared against the previous implementation and is deeply equal. See [the measured runner comparison](PERFORMANCE.md) for scope and limits.

The job view reads profile and transfer lists once per request. It does not persist a cache of profile results: added jobs, progress and deleted files are refreshed on subsequent requests. Tests enforce both freshness and bounded query counts.

A synthetic local benchmark with eight profiles and 96 jobs measured a median of 486 ms before and 327 ms after this change (three repeats). Profile queries fell from 105 to 1 per view; transfer-list reads fell from 9 to 1. These figures describe that fixture and machine. CI publishes its own timings rather than enforcing a hardware-dependent speed threshold.

## Parser fuzzing

CI copies the two checked-in synthetic seeds into an artifact directory before fuzzing. Atheris runs for 30 seconds with input, time and memory limits. Crashes and the generated corpus are retained as artifacts; the source corpus is never overwritten. The harness imports only local parsers and never reads profiles or starts scientific tools. It complements the deterministic regression tests.
