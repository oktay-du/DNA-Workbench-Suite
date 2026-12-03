# Release 1.0.10 validation and remaining security work

Windows x64 (AMD64, AMD and Intel CPUs) is the primary desktop target. Linux, macOS and ARM packages remain compatibility previews. A successful package build does not prove that every external tool runs on that platform. GPU support requires a successful runtime probe; it is not inferred from a graphics-card name.

## Executed locally

| Check | Evidence and scope |
| --- | --- |
| Windows x64 Beagle | Native patched Temurin 21.0.13.1+2, 24 synthetic samples and 100 variants; output has 100 phased records. |
| Windows x64 GATK ValidateVariants | Native Java execution processed the same 100 synthetic variants. REF/IDS validation was excluded because this fixture has no reference/dbSNP input. |
| VEP container | Patched Linux x64 image annotated a synthetic variant offline with CSQ output; existing shared VEP 116 GRCh38 cache mounted read-only, network disabled and host user UID selected. |
| Nextflow container | Patched Linux x64 image starts Nextflow 26.10.7 and Docker CLI 29.9.3 without network access. This is a startup check, not a complete Sarek/PGS run. |
| DeepVariant CPU container | Patched Linux x64 image starts the 1.10.0 CLI and imports TensorFlow. No complete variant-calling run or GPU execution is claimed. |
| Browser report isolation | Real Chromium, synthetic reports: parent access denied; attempted fetch, image and frame-navigation requests to another loopback origin blocked. |
| POSIX credential storage | Linux tests cover atomic private-key publication, interrupted writes and recovery on saving a new credential. |

Windows CI also executes the native Beagle/GATK fixtures in `scripts/Smoke-Windows-X64.py`. CI jobs separately report synthetic tests, source quality, native contracts and package builds. macOS/ARM build results must not be presented as complete scientific workflow validation. No real Kiri endpoint or macOS/ARM GPU was available for this local validation; local Linux containers used the WSL Docker engine on this computer.

## Security changes

Interactive reports run in a sandbox without same-origin access, with restrictive content security policies. Desktop service stderr is drained with bounded storage to prevent pipe deadlocks. AppImage updates validate and refresh managed code files while preserving local configuration and reference links. AppImage build tools and WebView2 downloads have explicit checksum pins. Java runtimes use a version-specific installation path. Linux Python packages no longer share the Windows wheel directory.

Managed container tags were renewed so old image caches are not silently reused. Recipes upgrade OS packages; the Nextflow recipe replaces its obsolete embedded Docker client with a checksum-pinned source build. VEP and DeepVariant use patched local recipes. Windows x64 setup can build the DeepVariant CPU recipe in the suite's WSL Docker engine as well as Kiri, and checks its version offline; WSL host preparation remains explicit. DeepVariant omits unused Pillow image-file loading because upstream Python 3.10 cannot install the fixed Pillow 13 series. This does not constitute end-to-end DeepVariant validation.

## Remaining upstream findings

The package inventory was scanned with Trivy 0.77.0 on 2026-12-03. Counts are inventory findings, not a count of confirmed exploitable application defects. A sanitized inventory is in [the audit record](../security/runtime-audit-1.0.10.json). Database updates can change these counts.

| Current component | Remaining high / critical findings | Qualification |
| --- | --- | --- |
| PharmCAT 3.4.0 | 2 high | Bundled Guava and Beanutils. Latest checked official release still contains them. |
| GATK 4.7.0.0 | 52 high, 1 critical | Several bundled dependencies need an upstream rebuild. |
| IGV 2.19.9 | 12 high, 1 critical | Updating IGV did not replace all flagged bundled dependencies. |
| Patched Nextflow 26.10.7 | 1 high, 0 critical | Bundled Guava; obsolete Docker CLI findings removed. |
| Patched DeepVariant CPU 1.10.0 | 667 high, 35 critical | All critical records concern linux-libc-dev kernel headers; remaining high records include Python dependencies. |
| Patched VEP 116.1 | 633 high, 35 critical | All critical records concern linux-libc-dev kernel headers; no high/critical package fix was offered by the configured repositories at scan time. |

GATK/IGV's critical Netty finding is [CVE-2026-75595](https://github.com/advisories/GHSA-c4c3-7fpv-j4q5), an SNI/mTLS server-routing bypass under the conditions described by the advisory. The registered local validation command and IGV client are not configured as that server. This narrows that finding's relevance; it does not dismiss unrelated findings or declare these tools vulnerability-free. Containers share the host kernel: kernel-header inventory records are not evidence that the container runs a separate vulnerable kernel. The host still needs OS updates.

Vendor JARs were not repacked with arbitrarily substituted dependencies. Such changes require compatibility and scientific regression testing. The suite cannot promise that every external tool is free of vulnerabilities; the remaining vendor findings stay visible. Beagle/Haplogrep JARs without recognized dependency metadata have limited scanner coverage, even when the reported finding count is zero. GPU images and the other refreshed optional recipes require their own build/workflow checks before production use.

## Reference storage

Updates preserve `References` and `DNA_Software/UserData/Launcher/reference-location.json`. On the configured installation this resolves to `D:/DNA_Workbench/References`. Synthetic checks use this shared cache read-only and do not duplicate references into the checkout or container layers. Personal DNA, medical records and result files are outside this audit.
