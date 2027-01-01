# DNA Workbench Suite

[![Latest release](https://img.shields.io/github/v/release/oktay-du/DNA-Workbench-Suite)](https://github.com/oktay-du/DNA-Workbench-Suite/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/DNA-Workbench-Suite/total)](https://github.com/oktay-du/DNA-Workbench-Suite/releases) [![Quality](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml) [![CodeQL](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml)

**Compare DNA files across a family tree**

Link files to relatives, inspect shared segments and keep the source of each observation visible. Explore the included synthetic examples before importing personal data.

[Windows x64 · EXE](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench-suite-2.1.10-x64.exe) · [Debian · DEB](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench_2.1.10-4_all.deb)

[Website](https://oktay-du.github.io/DNA-Workbench-Suite/) · [Release v2.1.10-build.4](https://github.com/oktay-du/DNA-Workbench-Suite/releases/tag/v2.1.10-build.4) · [SHA-256](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/SHA256SUMS.txt) · [Deutsch](README.de.md)

[![DNA Workbench Suite · Windows](docs/images/workspace-view-1.png)](https://oktay-du.github.io/DNA-Workbench-Suite/#tour)

## Features · Explore DNA Workbench

Organize several providers’ files for one person, trace a finding back to its source and share a report with the family. The Windows workspace connects the tools below. Optional programs and reference data are separate downloads.

<details>
<summary>Family tree, profiles and matching</summary>

Start with Alex, Robin, Sam and Taylor Example. Create a profile for each relative, link records and compare shared stretches of DNA. Gramps Desktop and Gramps Web support family records and GEDCOM exchange. The local comparison uses the profiles you supply. It cannot search commercial matching databases or prove a relationship.

</details>

<details>
<summary>Imports, conflicting files and BestDataset</summary>

Review a file, folder or archive before copying or moving anything. The file manager groups provider exports, documents and results by person. Check the provider, date, reference version and file fingerprints when two sources disagree. BestDataset saves a versioned selection and keeps measured values distinct from estimates. You can revisit earlier results, export selected files and restore items from the profile trash.

</details>

<details>
<summary>Ancestry estimates, family lines and inheritance</summary>

Explore a map, compare reference groups and see which records support a family history. PLINK and Peddy offer relationship and family consistency checks. Beagle, WhatsHap and hap-IBD support chromosome and shared-segment comparisons. Haplogrep and yhaplo cover maternal and paternal line estimates. RFMix and ADMIXTOOLS offer reference-based ancestry comparisons. Estimates depend on the people and reference data represented.

</details>

<details>
<summary>Viewers, charts and the GenoCAT gallery</summary>

IGV and JBrowse display several tracks side by side. UGENE and SeqViz offer sequence views. GenomeSpy and Plotly provide interactive charts, and JupyterLab opens notebooks. Browse the historical GenoCAT gallery by name, file type or layout. Only entries with a supported integration have Workbench controls.

</details>

<details>
<summary>Optional applications for file quality and research</summary>

Check the tool library for availability, versions, required downloads and job history. SAMtools and BCFtools handle file inspection, fastp and mosdepth provide quality and coverage reports, and MultiQC collects results. GATK and Truvari cover file validation and comparison. The catalogue also lists Nextflow, nf-core Sarek and DeepVariant for advanced research. Some entries require separate datasets, Linux tools, Java or a container runtime.

</details>

<details>
<summary>Research reports, documents and creative exports</summary>

Follow a finding back to its original file, report or manually entered note. OpenCRAVAT, Ensembl VEP, PharmCAT and the PGS Catalog Calculator are optional research integrations. Reports cannot diagnose a condition or determine a treatment. Export results with their source records, create an illustrated family-line PDF or a 3D helix, or prepare a portrait concept based on a supplied photo.

</details>

<details>
<summary>Local assistant, saved notes and privacy</summary>

The optional llama.cpp assistant can explain a report and save notes for a specific profile. Document tools support text recognition and translation. Keep AI suggestions separate from the source evidence. Check permissions before using an external AI provider and review exports for personal details.

</details>

<details>
<summary>CLI, MCP and central AI control across home PCs</summary>

From the Windows installation folder, run `& ".\DNA.cmd" commands` to list operations or `& ".\DNA.cmd" schema sample.info` to inspect the synthetic sample command. `& ".\DNA.cmd" mcp` starts a local stdio server. An MCP client can call `capabilities` to see available actions. `dna_sample__info` reads the sample manifest while the app service is running. Family tree navigation needs an attached desktop. Debian provides `dna-workbench commands` and `dna-workbench mcp`.

**One AI client for the suite.** [SharedSetup](https://github.com/oktay-du/SharedSetup) provides the optional SharedApps bridge. Use `apps_find` with `dna` to discover local tools. For paired Windows PCs on the home network, select the target PC explicitly to check app status or request a launch. The target PC’s permissions and confirmations still apply. App-specific MCP calls stay local.

</details>

See the [application catalogue](docs/FEATURES.md), [supported file formats](docs/TOOL_FORMATS.md) and [CLI and MCP reference](docs/reference/FEATURES.md).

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
