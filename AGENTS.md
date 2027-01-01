# Repository instructions

For an explicitly requested autonomous improvement task, follow [AI_CONTRIBUTING.md](AI_CONTRIBUTING.md). Select one bounded improvement, inspect existing PRs and stop after opening the PR. Reading this file alone does not authorize a new task.

## Boundaries

Publish application source, synthetic Samples, reviewed screenshots and documentation only. Never commit personal DNA, medical reports, profiles, secrets, WSL disks, downloaded datasets or runtime caches. Do not scan a user archive implicitly. Imports, file moves and BestDataset renewal are explicit actions. Do not close unrelated browsers or interrupt downloads.

Preserve source hashes, reference builds, versions and measured/imputed distinctions. Do not claim a perfect genome, diagnosis, exact ancestry or reliable facial reconstruction. Preserve manually entered profile and family information during DNA refreshes.

## Architecture and development

C# / WebView2 hosts the Windows application. Python runs local services and typed commands; HTML, CSS and JavaScript implement embedded views. GUI, CLI, JSON and MCP share the command registry. See docs/AGENTS.md and docs/DEVELOPMENT.md.

Inspect git status before editing. Use focused branches and commits. Do not discard another contributor's work. Generated source ZIPs are distribution artifacts: never unpack one over the working checkout.

Run relevant synthetic tests with `python -m unittest discover -s DNA_Software/Launcher -p "test_*.py"`. Build with `powershell -NoProfile -File DNA_Software/Launcher/build.ps1`. Scientific validation and clean-host installation are separate checks.

Version 1.0 is research software. Consult LICENSE and component notices before reusing or distributing code or data.

## Portable development

Use Python 3.12 on Linux. The Windows launcher, `DNA_Software/Launcher/build.ps1`, and `scripts/Test-NativeContracts.ps1` run in Windows CI. On this VM, use the Python core.

- Bootstrap: `bash scripts/cloud-setup.sh`. The script checks free disk space, installs Python/Node quality deps from existing lockfiles, and pins Bun when missing.
- Use the tool versions pinned in the bootstrap script and lockfiles.
- Synthetic tests: `python3 -m unittest discover -s DNA_Software/Launcher -p "test_*.py"`. Investigate platform failures and confirm Windows-specific behavior on Windows. API credential encryption runs on Linux with AES-GCM and on Windows with DPAPI.
- Quality: `ruff check DNA_Software/Launcher scripts fuzz`, `ruff format --check DNA_Software/Launcher scripts fuzz`, and `node tools/quality/run.mjs`.
- Headless workspace: `python3 DNA_Software/Launcher/dna_cli.py serve`, then open `http://127.0.0.1:<port>/app`. `commands` and `schema` work without the service. `DNA_Software/UserData/Launcher/control.json` holds the loopback credential; do not print, screenshot, or commit it. `sample.create` adds the four synthetic demo profiles (Alex, Robin, Sam, and Taylor Example).
- Desktop-only actions, including Family tree, report `NO_GUI` until `DNA_Launcher.exe` is attached on Windows or `dna_cli.py desktop` is running on Linux. Leave the headless process running in its own tmux session when you still need the UI.

## Feature discovery and review

Start with docs/reference/FEATURES.md. Use `python scripts/Build-FeatureInventory.py --search TERM` for JSON discovery.
For interface changes, update the owning registry and run `python scripts/Build-FeatureInventory.py --write-docs` followed by `--check`.
A listed action still requires its runtime permissions. Keep personal data out of schemas and fixtures.
Check for overlapping PRs, preserve unique work and verify failing jobs against the current base before closing obsolete proposals.

## Windows release downloads

Publish one Windows x64 EXE for both installation and updates. Use exactly `dna-workbench-suite-<version>-x64.exe`. Include the app version once, matching the release tag without its leading `v`. Omit any separate installer or updater version. Never retain an obsolete version in a filename to preserve a URL.

Use the exact release asset URL for every Windows download button in the README, project website and release notes. Refresh SHA256SUMS.txt and any affected manifests. Verify the live buttons by downloading the EXE and comparing its SHA-256 with the approved build. When publishing the shared GitHub Pages site, pin both companion websites to commits containing the current download URLs.
