# DNA Workbench Suite

[![Latest release](https://img.shields.io/github/v/release/oktay-du/DNA-Workbench-Suite)](https://github.com/oktay-du/DNA-Workbench-Suite/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/DNA-Workbench-Suite/total)](https://github.com/oktay-du/DNA-Workbench-Suite/releases) [![Quality](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml) [![CodeQL](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml)

[![DNA Workbench Suite · Compare DNA across your family tree](docs/images/workspace-cover.png)](https://oktay-du.github.io/DNA-Workbench-Suite/)

**Compare DNA across your family tree.** Link DNA files to relatives, compare shared segments and trace each result back to its source. Your research stays on your computer.

[Download for Windows x64 · v2.1.10](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10/dna-workbench-suite-2.1.10-x64.exe) · [Project website](https://oktay-du.github.io/DNA-Workbench-Suite/) · [Release notes](https://github.com/oktay-du/DNA-Workbench-Suite/releases/tag/v2.1.10) · [SHA-256](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10/SHA256SUMS.txt)

**Windows 2.1.10.** Open the desktop launcher and try the synthetic samples. Local report delivery uses smaller writes on Windows. Some analyses require separate runtimes or containers. The installer is unsigned. Verify its SHA-256 before running it. The public source snapshot and the packaged Windows build are versioned separately.

![DNA Workbench Suite desktop tour showing four synthetic sample profiles, research workflows, profile file manager, settings](docs/images/workspace-demo.gif)

[Get started](#get-started) · [Desktop gallery](#desktop-gallery) · [Feature inventory](docs/reference/FEATURES.md) · [CLI and MCP](docs/reference/APP_CONTROL.md) · [License](LICENSE)

## Explore the workspace

Keep family records, source files and research reports together. Follow one profile from intake to export.

These views use synthetic profiles. Review every export for personal information before sharing it. Research results do not provide a clinical diagnosis.

![DNA Workbench Suite · profile overview, files and profiles, reports and export](docs/images/workspace-walkthrough.gif)

[Profile overview](docs/images/workspace-view-1.png) · [Files and profiles](docs/images/workspace-view-2.png) · [Reports and export](docs/images/workspace-view-3.png)

## Get started

1. Download the **Windows x64 updater** above. It supports a new installation and an update. Python is included for setup.
2. Close the running app, review the destination and choose whether to create desktop and Start menu shortcuts. The standalone installer uses German prompts.
3. Open **DNA_Launcher.exe**. Under **Settings → General → Language**, choose English, Deutsch, Türkçe or العربية. Arabic uses a right-to-left layout. The language is saved locally.

Use **Settings → Update** to check for a newer release online. The Matrix effect, reduced motion, contrast and text size are configurable. Technical logs and system dialogs can use their original language.

The public examples contain synthetic data. Keep real profiles and credentials outside the repository. Review permissions before using optional online services.

## Desktop gallery

Four synthetic sample profiles | Research workflows
--- | ---
[![Four synthetic sample profiles](docs/images/dna-dashboard.png)](docs/images/dna-dashboard.png) | [![Research workflows](docs/images/dna-workflows.png)](docs/images/dna-workflows.png)

Profile file manager | Settings
--- | ---
[![Profile file manager](docs/images/dna-file-manager.png)](docs/images/dna-file-manager.png) | [![Settings](docs/images/dna-settings.png)](docs/images/dna-settings.png)

[Animated tour and platform downloads](https://oktay-du.github.io/DNA-Workbench-Suite/#tour) · [Installation guide](docs/GETTING_STARTED.md) · [Translations](#translations)

<details>
<summary><strong>What's new in 2.1.7</strong></summary>

- **Explore synthetic data.** Start with Alex, Robin, Sam and Taylor Example. Learn the tools without importing personal data.
- **Organize evidence.** Inspect file types and reference builds, check sample quality and keep measured values distinct from imputed ones.
- **Connect family records.** Review GEDCOM, manage people and documents and compare compatible profiles. Keep hypotheses separate from confirmed relationships.
- **Plan a workflow.** Review prerequisites, select compatible inputs and follow queued jobs. Some scientific tools and data require additional installation.
- **Trace results.** Link findings, reports and exports to their input files and review the recorded limitations. Research results are not medical diagnoses.
- **Control optional services.** Manage the local assistant, provider permissions and integrations. Check what leaves the computer before approving an external request.

</details>

## What you can do

- Import DNA files, folders and supported archives. Review the provider, format and reference build before you copy or move anything.
- Group datasets, documents and results by profile. Record each file's origin. Keep direct measurements separate from inferred values and note when variants have been assigned to chromosome copies.
- Check sample quality and compare sources. Build a versioned BestDataset for workflows that can use the same reference build.
- Explore variants and sequence files with genome viewers. Compare DNA profiles and connect research notes with family records and GEDCOM files.
- Save results with their inputs and logs. Export reports and back up profiles for later use.
- Use the optional local assistant to navigate the workspace. You can configure external AI separately.

[Full feature catalogue](docs/FEATURES.md) · [Supported formats](docs/TOOL_FORMATS.md)

## Tools and what they do

These are selected tools the suite integrates or can launch. Availability varies by workflow and operating system. Some modules and reference data are separate downloads.

| Tool | What it does |
| --- | --- |
| [SAMtools](https://www.htslib.org/) | Reads, indexes and inspects aligned sequencing files in SAM, BAM and CRAM formats. |
| [BCFtools](https://samtools.github.io/bcftools/) | Filters, normalizes, combines and inspects variant files in VCF and BCF formats. |
| [fastp](https://github.com/OpenGene/fastp) | Checks FASTQ read quality and can trim or filter reads. |
| [mosdepth](https://github.com/brentp/mosdepth) | Measures read coverage from BAM and CRAM files. |
| [MultiQC](https://seqera.io/multiqc/) | Combines reports from multiple quality-control tools into one view. |
| [PLINK](https://www.cog-genomics.org/plink/2.0/) | Works with genotype data for tasks such as variant filtering, relatedness and principal component analysis. |
| [Beagle](https://faculty.washington.edu/browning/beagle/beagle.html) | Uses genotype data to infer which variants lie on the same copy of a chromosome. |
| [hap-ibd](https://github.com/browning-lab/hap-ibd) | Finds matching DNA segments inherited from a common ancestor. It uses genotype data with variants assigned to chromosome copies. |
| [WhatsHap](https://github.com/whatshap/whatshap) | Uses sequencing reads to assign variants to chromosome copies. |
| [Truvari](https://github.com/ACEnglish/truvari) | Compares structural variants in VCF files. |
| [IGV](https://igv.org/doc/desktop/) | Displays aligned reads, variants and other genome tracks at specific locations. |
| [JBrowse](https://jbrowse.org/jb2/) | Lets you browse reference sequences and linked tracks interactively. |
| [GenomeSpy](https://genomespy.app/) | Renders interactive genomic charts with browser graphics acceleration. |
| [Gramps](https://www.gramps-project.org/) | Organizes genealogy records, family trees and GEDCOM data. |
| [OpenCRAVAT](https://docs.opencravat.org/en/latest/Home.html) | Annotates variants using selectable sources and annotators. |
| [Ensembl VEP](https://www.ensembl.org/info/docs/tools/vep/index.html) | Predicts how variants may affect genes, transcripts and proteins. |
| [PharmCAT](https://pharmcat.org/) | Produces pharmacogenetics research reports from supported genotype inputs. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Runs the optional local language model on compatible CPU and GPU runtimes. |

[Tool versions and prerequisites](docs/VERSIONS.md)

## Alternative installation options

**Windows x64 (AMD64, AMD and Intel CPUs) is the primary desktop target.** Linux, macOS and ARM packages remain compatibility previews. Package builds, command-help checks and executed workflows are reported separately in the [validation record](docs/RELEASE_VALIDATION.md).

1. For the alternative Windows ZIP, extract it and run the launcher. Complete Core setup when prompted.
2. On Linux, start the included shell launcher with Python, GTK and WebKitGTK installed.
3. On macOS, keep the app beside the extracted workspace files. The preview requires macOS 13 or later and Python 3.12 or later.
4. Start with the included synthetic samples to try the workflows without using personal files.

[Windows x64 2.1.10](https://github.com/oktay-du/DNA-Workbench-Suite/releases/tag/v2.1.10) · [SHA-256 checksums](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10/SHA256SUMS.txt) · [Installation guide](docs/GETTING_STARTED.md)

## Command line and automation

Use the same command registry through the desktop interface, CLI, JSON-RPC and MCP. The headless service runs on the local machine. You can list commands and read their schemas without opening a desktop window.

```text
python DNA_Software/Launcher/dna_cli.py commands
python DNA_Software/Launcher/dna_cli.py serve
```

The optional assistant can help you navigate results. Its answers do not replace the source data or a verified analysis.

> Research software. Results depend on the input, method and references. DNA Workbench Suite does not provide a clinical diagnosis.

## Project and support

Maintained by Oktay Du / OD with AI assistance.

[Privacy](docs/PRIVACY.md) · [Security](SECURITY.md) · [Project license](LICENSE) · [Report a problem](https://github.com/oktay-du/DNA-Workbench-Suite/issues/new/choose)

Support the project · [Buy Me a Coffee](https://buymeacoffee.com/okioki) · [NOWPayments](https://nowpayments.io/donation/oktayd) · [Patreon](https://www.patreon.com/Oktaydu/gift)

<a name="translations"></a>

## Translations

The app includes 36 offline interface languages. Choose a translation of this project page below.

[Deutsch](README.de.md) · [English](README.md) · [Türkçe](docs/readme/README.tr.md) · [Español](docs/readme/README.es.md) · [Français](docs/readme/README.fr.md) · [Português](docs/readme/README.pt.md) · [Italiano](docs/readme/README.it.md) · [Nederlands](docs/readme/README.nl.md) · [Svenska](docs/readme/README.sv.md) · [Ελληνικά](docs/readme/README.el.md) · [Čeština](docs/readme/README.cs.md) · [Română](docs/readme/README.ro.md) · [Magyar](docs/readme/README.hu.md) · [Polski](docs/readme/README.pl.md) · [Українська](docs/readme/README.uk.md) · [Русский](docs/readme/README.ru.md) · [العربية](docs/readme/README.ar.md) · [فارسی](docs/readme/README.fa.md) · [اردو](docs/readme/README.ur.md) · [हिन्दी](docs/readme/README.hi.md) · [नेपाली](docs/readme/README.ne.md) · [ქართული](docs/readme/README.ka.md) · [Հայերեն](docs/readme/README.hy.md) · [Монгол](docs/readme/README.mn.md) · [简体中文](docs/readme/README.zh-Hans.md) · [日本語](docs/readme/README.ja.md) · [한국어](docs/readme/README.ko.md) · [Bahasa Indonesia](docs/readme/README.id.md) · [Bahasa Melayu](docs/readme/README.ms.md) · [Tiếng Việt](docs/readme/README.vi.md) · [ไทย](docs/readme/README.th.md) · [Filipino](docs/readme/README.fil.md) · [አማርኛ](docs/readme/README.am.md) · [Kiswahili](docs/readme/README.sw.md) · [Soomaali](docs/readme/README.so.md) · [Hausa](docs/readme/README.ha.md)

## Common app control v1

Use `capabilities` to discover portable commands and `schema` for their arguments.
Use `mcp-config --namespaced` when combining several servers in one client.
[CLI and MCP reference, local model configuration and error codes](docs/reference/APP_CONTROL.md).
