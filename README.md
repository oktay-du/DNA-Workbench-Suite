# DNA Workbench Suite

[![Latest release](https://img.shields.io/github/v/release/oktay-du/DNA-Workbench-Suite)](https://github.com/oktay-du/DNA-Workbench-Suite/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/DNA-Workbench-Suite/total)](https://github.com/oktay-du/DNA-Workbench-Suite/releases) [![Quality](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml) [![CodeQL](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml)

**Compare DNA files across a family tree**

Link files to relatives, inspect shared segments and keep the source of each observation visible. Explore the included synthetic examples before importing personal data.

[Windows x64 · EXE](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench-suite-2.1.10-x64.exe) · [Debian · DEB](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench_2.1.10-4_all.deb)

[Website](https://oktay-du.github.io/DNA-Workbench-Suite/) · [Release v2.1.10-build.4](https://github.com/oktay-du/DNA-Workbench-Suite/releases/tag/v2.1.10-build.4) · [SHA-256](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/SHA256SUMS.txt) · [Deutsch](README.de.md)

[![DNA Workbench Suite · Windows](docs/images/workspace-view-1.png)](https://oktay-du.github.io/DNA-Workbench-Suite/#tour)

## Windows

Run the EXE and review the destination and licenses in SharedSetup. The installer includes the desktop, CLI and MCP server. To update, back up your settings, close the app and run the new EXE. Clear **SharedSetup Network** if you do not want its optional per-user startup component.

Start with the synthetic example profiles. Use only data you have permission to process. A matching segment alone cannot establish a relationship or provide a diagnosis.

Run these separately in PowerShell from the installation folder. The second command starts the app’s stdio MCP server.

```powershell
& ".\DNA.cmd" commands
& ".\DNA.cmd" mcp
```

## Debian

Use the command registry or the local service. Some analyses need additional data and runtimes. Keep personal DNA files out of issue reports.

```sh
sudo apt install ./dna-workbench_2.1.10-4_all.deb
dna-workbench commands
dna-workbench mcp
```

[Debian · CLI & MCP](packaging-deb/HOWTO.md)

<details>
<summary>Install or update from the CLI or an MCP client</summary>

From the download folder, review the plan for an empty destination.

```powershell
$setup = ".\dna-workbench-suite-2.1.10-x64.exe"
$ziel = "$env:LOCALAPPDATA\Programs\DNA-Workbench-Suite"
$env:SHAREDSETUP_REPORT = "$env:TEMP\workspace-plan.txt"
Start-Process $setup -Wait -ArgumentList "--plan install `"$ziel`" --no-network"
Get-Content $env:SHAREDSETUP_REPORT
```

Run the next command only after reviewing the plan and accepting the licenses shown in the wizard.

```powershell
Start-Process $setup -Wait -PassThru -ArgumentList "--apply install `"$ziel`" --confirm --accept --no-network"
```

To update, use the registered directory and replace `install` with `update` in both commands. For MCP, launch the downloaded installer with `--setup-mcp`. `setup_plan` identifies the operation. `setup_install` / `setup_update` apply it after local review and confirmation.

</details>

[Tour · 36 languages](https://oktay-du.github.io/DNA-Workbench-Suite/guide.html#tour) · [Translations](docs/readme/) · [Privacy](docs/PRIVACY.md) · [Command reference](docs/reference/APP_CONTROL.md)

<details>
<summary>Source and packaging</summary>

Every Windows release must be an installable SharedSetup EXE. Validate the desktop, CLI, MCP and runtime files against the pinned [SharedSetup catalog](https://github.com/oktay-du/SharedSetup/tree/fa5fb37b516e22ccc8295265cbfc7be0e0c46109/catalog). The Debian builder reads the same repository using `SHAREDSETUP_COMMIT=fa5fb37b516e22ccc8295265cbfc7be0e0c46109`.

[Feature list](docs/reference/FEATURES.md)

[Development](docs/DEVELOPMENT.md)

</details>

[License](LICENSE) · [Issues](https://github.com/oktay-du/DNA-Workbench-Suite/issues) · [Security](https://github.com/oktay-du/DNA-Workbench-Suite/security/policy)
