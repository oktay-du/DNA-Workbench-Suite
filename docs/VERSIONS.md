# Software, reference data and model versions

Pins, archive presence, package metadata and successful execution are different evidence. No private DNA or local account paths are exported. Reference and model licenses remain separate.

Catalog snapshot: 2026-11-04 · app 2.0.0-rc.2

Large files are optional and downloaded separately. Retrieval labels are not source publication dates. Unknown sizes/checksums are intentionally left unknown.

## Where the programs run

Reference files are the same on both hosts. A program uses the same project on both hosts when that project publishes both builds. The host then uses its own file. When a project publishes only one operating system, the other host gets the named alternative. Wine is not used. `DNA_Software/Launcher/tool_hosts.py` is the source of this table.

| Pinned id | Windows | Linux | What that means |
|---|---|---|---|
| `python-windows` | native | host Python 3.12 | Windows CPython archive. Linux uses the system Python because the desktop needs GTK bindings. |
| `webview2-runtime` | native | WebKitGTK | Windows WebView2 runtime. Linux uses WebKitGTK 4.1. |
| `grampsaio-6-0-8-1-win64-exe` | native | same release, other file | Windows installer. Linux uses the official gramps_6.0.8 amd64 snap from this release. |
| `jbrowse-desktop-v4-3-0-win-exe` | native | same release, other file | Windows installer. Linux uses the official JBrowse 4.3.0 desktop AppImage. |
| `jbrowse-web-v4-3-0-zip` | browser | browser | Web bundle for both hosts. The desktop app has a separate file per host. |
| `haplogrep3-3-3-2-windows-tar-gz` | native | same release, other file | Windows Haplogrep 3.3.2. Linux uses the Linux tar from the same release. |
| `pharmcat-3-4-0-all-jar` | Java on the host | Java on the host | One jar for both hosts. Windows uses the Temurin Windows JRE. Linux uses the Temurin Linux JRE. |
| `pharmcat-pipeline-3-4-0-tar-gz` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `ubuntu-wsl` | WSL guest | not used | Windows can run a Linux-only program inside this Ubuntu image. A Linux desktop does not install WSL. |
| `igv-2-19-8` | Java on the host | Java on the host | One Java desktop zip for both hosts, with the Temurin JRE for that host. |
| `plink2-windows` | native | same release, other file | Windows PLINK 2. Linux uses the Linux zip from the same build. |
| `openjdk21u-jre-x64-windows-hotspot-21-0-13-9-zip` | native | same release, other file | Windows Temurin 21 JRE. Linux uses java21-linux from the same Adoptium release. |
| `beagle-5-5` | Java on the host | Java on the host | One jar for both hosts, with the Temurin JRE for that host. |
| `samtools-1-25-tar-bz2` | Windows bundle is 1.23.1 | native source | Official samtools 1.25 source. Linux builds it. Windows uses the Win-NGS 1.23.1 bundle because samtools publishes no Windows binary. |
| `bcftools-1-25-tar-bz2` | Windows bundle is 1.23.1 | native source | Official bcftools 1.25 source. Linux builds it. Windows uses the Win-NGS 1.23.1 bundle because bcftools publishes no Windows binary. |
| `mosdepth` | samtools depth | native | Linux static binary. mosdepth publishes no Windows build. Windows coverage uses samtools depth from the Windows samtools bundle. |
| `karchinlab-open-cravat` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `ensembl-ensembl-vep` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `gramps-project-gramps-web` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `gramps-project-gramps-web-api` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `samtools-samtools` | Windows bundle is 1.23.1 | native source | Source checkout of samtools 1.25. Same host split as the release tarball. |
| `samtools-bcftools` | Windows bundle is 1.23.1 | native source | Source checkout of bcftools 1.25. Same host split as the release tarball. |
| `apriha-snps` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `multiqc-multiqc` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `brentp-mosdepth` | samtools depth | native source | mosdepth source. The runnable file is the Linux binary. Windows uses samtools depth. |
| `browning-lab-hap-ibd` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `slowkoni-rfmix` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `23andme-yhaplo` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `pgscatalog-pgsc-calc` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `nextflow-io-nextflow` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `nf-core-sarek` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `google-deepvariant` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `uqrmaie1-admixtools` | WSL or the Windows alternative when one is pinned | native | Linux program or source build. Linux runs it on the host. Windows uses the pinned Windows file when one exists, otherwise WSL. |
| `haplogrep3-3-3-2-linux-tar-gz` | same release, other file | native | Linux Haplogrep 3.3.2. Windows uses the Windows tar from the same release. |
| `plink2-linux` | same release, other file | native | Linux PLINK 2. Windows uses the Windows zip from the same build. |
| `java21-windows` | native | same release, other file | Windows Temurin 21 JRE. Linux uses java21-linux from the same Adoptium release. |
| `nextflow-dist` | Java on the host | Java on the host | One Nextflow distribution for both hosts, with the Temurin JRE for that host. |
| `gatk-4-7-0-0` | Java on the host | Java on the host | One zip for both hosts, with the Temurin JRE for that host. |
| `ugene-53-1-windows` | native | same release, other file | Windows UGENE 53.1. Linux uses the official Linux tar from this release. |
| `gramps-6-0-8-1-amd64-snap` | same release, other file | native | Official Linux snap of Gramps 6.0.8. Windows uses the AIO installer. The snap needs snapd. |
| `jbrowse-desktop-v4-3-0-linux-appimage` | same release, other file | native | Official Linux AppImage of JBrowse desktop 4.3.0. Windows uses the exe installer. |
| `ugene-53-1-linux` | same release, other file | native | Official Linux UGENE 53.1. Windows uses the Windows zip from this release. |
| `java21-linux` | same release, other file | native | Linux Temurin 21 JRE. The SHA-256 is the publisher file from this release. Windows uses the zip. |
| `samtools-1-23-1-windows` | native alternative | official 1.25 source | Unofficial Win-NGS bundle of samtools 1.23.1 for Windows. Not an htslib release. Linux keeps the official 1.25 source. |
| `bcftools-1-23-1-windows` | native alternative | official 1.25 source | Unofficial Win-NGS bundle of bcftools 1.23.1 for Windows. Not an htslib release. Linux keeps the official 1.25 source. |

| Component | Pin / data snapshot | Category | Download size | License / source |
|---|---|---|---|---|
| [cpython-3.12.16+20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz](https://github.com/astral-sh/python-build-standalone) | 3.12.16 | core | 0.02 GiB | [See upstream project](https://github.com/astral-sh/python-build-standalone) |
| [Microsoft.WebView2.FixedVersionRuntime.156.0.4314.58.x64.cab](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) | 156.0.4314.58 | core | 0.29 GiB | [See upstream project](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) |
| [GrampsAIO-6.0.8--1_win64.exe](https://github.com/gramps-project/gramps) | v6.0.8 | tools | 0.11 GiB | [GPL-2.0](https://github.com/gramps-project/gramps/blob/e9c09a44791def6a6b81079dc7f8cbe8c7e69cc0/COPYING) |
| [jbrowse-desktop-v4.3.0-win.exe](https://github.com/GMOD/jbrowse-components) | v4.3.0 | tools | 0.14 GiB | [Apache-2.0](https://github.com/GMOD/jbrowse-components/blob/6a83698a567eb4119df8afab98b3e5e32632db0f/LICENSE) |
| [jbrowse-web-v4.3.0.zip](https://github.com/GMOD/jbrowse-components) | v4.3.0 | tools | 0.02 GiB | [Apache-2.0](https://github.com/GMOD/jbrowse-components/blob/6a83698a567eb4119df8afab98b3e5e32632db0f/LICENSE) |
| [haplogrep3-3.3.2-windows.tar.gz](https://github.com/genepi/haplogrep3) | v3.3.2 | tools | 0.05 GiB | [See upstream project](https://github.com/genepi/haplogrep3) |
| [pharmcat-3.4.0-all.jar](https://github.com/PharmGKB/PharmCAT) | v3.4.0 | tools | 0.03 GiB | [MPL-2.0](https://github.com/PharmGKB/PharmCAT/blob/8e6f81b9372da54f9281d452cd171253c6a8974f/LICENSE) |
| [pharmcat-pipeline-3.4.0.tar.gz](https://github.com/PharmGKB/PharmCAT) | v3.4.0 | tools | 0.03 GiB | [MPL-2.0](https://github.com/PharmGKB/PharmCAT/blob/8e6f81b9372da54f9281d452cd171253c6a8974f/LICENSE) |
| [pharmcat_positions_3.4.0.uniallelic.vcf.bgz](https://github.com/PharmGKB/PharmCAT) | v3.4.0 | tools | 0.00 GiB | [MPL-2.0](https://github.com/PharmGKB/PharmCAT/blob/8e6f81b9372da54f9281d452cd171253c6a8974f/LICENSE) |
| [pharmcat_positions_3.4.0.uniallelic.vcf.bgz.csi](https://github.com/PharmGKB/PharmCAT) | v3.4.0 | tools | 0.00 GiB | [MPL-2.0](https://github.com/PharmGKB/PharmCAT/blob/8e6f81b9372da54f9281d452cd171253c6a8974f/LICENSE) |
| [pharmcat_positions_3.4.0.vcf.bgz](https://github.com/PharmGKB/PharmCAT) | v3.4.0 | tools | 0.00 GiB | [MPL-2.0](https://github.com/PharmGKB/PharmCAT/blob/8e6f81b9372da54f9281d452cd171253c6a8974f/LICENSE) |
| [pharmcat_positions_3.4.0.vcf.bgz.csi](https://github.com/PharmGKB/PharmCAT) | v3.4.0 | tools | 0.00 GiB | [MPL-2.0](https://github.com/PharmGKB/PharmCAT/blob/8e6f81b9372da54f9281d452cd171253c6a8974f/LICENSE) |
| [Ubuntu-24.04-WSL](https://github.com/microsoft/WSL) | Ubuntu 24.04 LTS | linux | Unknown | [See upstream project](https://github.com/microsoft/WSL) |
| [IGV_2.19.9](https://igv.org/doc/desktop/DownloadPage/) | 2.19.9 | tools | 0.04 GiB | [See upstream project](https://igv.org/doc/desktop/DownloadPage/) |
| [PLINK2_Windows](https://www.cog-genomics.org/plink/2.0/) | b1.3-20261031 | tools | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/) |
| [ClinVar_GRCh37](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) | retrieved-2026-11-03 | references | Unknown | [See upstream project](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) |
| [ClinVar_GRCh37.tbi](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) | retrieved-2026-11-03 | references | Unknown | [See upstream project](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) |
| [ClinVar_GRCh38](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) | retrieved-2026-11-03 | references | Unknown | [See upstream project](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) |
| [ClinVar_GRCh38.tbi](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) | retrieved-2026-11-03 | references | Unknown | [See upstream project](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) |
| [OpenJDK21U-jre_x64_windows_hotspot_21.0.13.1_2.zip](https://github.com/adoptium/temurin21-binaries) | 21.0.13.1+2 | tools | 0.05 GiB | [See upstream project](https://github.com/adoptium/temurin21-binaries) |
| [Beagle_5.5](https://faculty.washington.edu/browning/beagle/beagle.html) | 5.5-27Feb25.75f | tools | Unknown | [See upstream project](https://faculty.washington.edu/browning/beagle/beagle.html) |
| [all_hg38.pgen.zst](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [all_hg38_rs_noannot.pvar.zst](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [hg38_corrected.psam](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [hgdp_statphase.pgen.zst](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [hgdp_statphase.pvar.zst](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [hgdp.psam](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [hs37d5.fa.zst](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [GRCh38_full_analysis_set_plus_decoy_hla.fa.zst](https://www.cog-genomics.org/plink/2.0/resources) | download-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.cog-genomics.org/plink/2.0/resources) |
| [samtools-1.25.tar.bz2](https://github.com/samtools/samtools) | 1.25 | tools | 0.01 GiB | [See upstream project](https://github.com/samtools/samtools) |
| [bcftools-1.25.tar.bz2](https://github.com/samtools/bcftools) | 1.25 | tools | 0.01 GiB | [See upstream project](https://github.com/samtools/bcftools) |
| [mosdepth](https://github.com/brentp/mosdepth) | v0.3.15 | tools | 0.02 GiB | [See upstream project](https://github.com/brentp/mosdepth) |
| [Haplogrep_default_tree](https://github.com/genepi/phylotree-fu-rcrs) | 1.3 | references | Unknown | [See upstream project](https://github.com/genepi/phylotree-fu-rcrs) |
| [KarchinLab/open-cravat](https://github.com/KarchinLab/open-cravat) | 3.2.4 | sources | Unknown | [MIT](https://github.com/KarchinLab/open-cravat) |
| [Ensembl/ensembl-vep](https://github.com/Ensembl/ensembl-vep) | release/116.3 | sources | Unknown | [Apache-2.0](https://github.com/Ensembl/ensembl-vep) |
| [gramps-project/gramps-web](https://github.com/gramps-project/gramps-web) | v26.11.0 | sources | Unknown | [AGPL-3.0](https://github.com/gramps-project/gramps-web) |
| [gramps-project/gramps-web-api](https://github.com/gramps-project/gramps-web-api) | v3.25.1 | sources | Unknown | [AGPL-3.0](https://github.com/gramps-project/gramps-web-api) |
| [samtools/samtools](https://github.com/samtools/samtools) | 1.25 | sources | Unknown | [NOASSERTION](https://github.com/samtools/samtools) |
| [samtools/bcftools](https://github.com/samtools/bcftools) | 1.25 | sources | Unknown | [NOASSERTION](https://github.com/samtools/bcftools) |
| [apriha/snps](https://github.com/apriha/snps) | v2.12.1 | sources | Unknown | [BSD-3-Clause](https://github.com/apriha/snps/blob/f9a7443c3075b2187f788cf3a4c18979576f4513/LICENSE.txt) |
| [MultiQC/MultiQC](https://github.com/MultiQC/MultiQC) | v1.35 | sources | Unknown | [GPL-3.0](https://github.com/MultiQC/MultiQC) |
| [brentp/mosdepth](https://github.com/brentp/mosdepth) | v0.3.15 | sources | Unknown | [MIT](https://github.com/brentp/mosdepth) |
| [browning-lab/hap-ibd](https://github.com/browning-lab/hap-ibd) | master | sources | Unknown | [Apache-2.0](https://github.com/browning-lab/hap-ibd/blob/a3fdd2d6294903387ee29d2f67ce6260593b681f/LICENSE-2.0.txt) |
| [slowkoni/rfmix](https://github.com/slowkoni/rfmix) | master | sources | Unknown | [Stanford noncommercial academic research; separate license otherwise](https://github.com/slowkoni/rfmix/blob/09599c19c69f81571c7a7aab4cd2d847a9e0633a/README.md) |
| [23andMe/yhaplo](https://github.com/23andMe/yhaplo) | 2.1.17 | sources | Unknown | [NOASSERTION](https://github.com/23andMe/yhaplo) |
| [PGScatalog/pgsc_calc](https://github.com/PGScatalog/pgsc_calc) | v2.3.0 | sources | Unknown | [Apache-2.0](https://github.com/PGScatalog/pgsc_calc/blob/72ee54f2119d2fe65ac671327342dfc412bd0a3b/LICENSE) |
| [nextflow-io/nextflow](https://github.com/nextflow-io/nextflow) | v26.11.0-edge | sources | 0.01 GiB | [Apache-2.0](https://github.com/nextflow-io/nextflow) |
| [nf-core/sarek](https://github.com/nf-core/sarek) | 3.11.0 | sources | Unknown | [MIT](https://github.com/nf-core/sarek/blob/6e9b164daa2a54c98f7dda538645d340c561ac24/LICENSE) |
| [google/deepvariant](https://github.com/google/deepvariant) | v1.10.0 | sources | Unknown | [BSD-3-Clause](https://github.com/google/deepvariant) |
| [uqrmaie1/admixtools](https://github.com/uqrmaie1/admixtools) | v2.0.1 | sources | Unknown | [See upstream project](https://github.com/uqrmaie1/admixtools) |
| [PGS_Catalog_Metadata](https://www.pgscatalog.org/downloads/) | metadata-snapshot-2026-11-03 | references | Unknown | [See upstream project](https://www.pgscatalog.org/downloads/) |
| [GRCh37_to_GRCh38_chain](https://genome.ucsc.edu/) | downloaded-2026-11-03 | references | Unknown | [See upstream project](https://genome.ucsc.edu/) |
| [GRCh38_to_GRCh37_chain](https://genome.ucsc.edu/) | downloaded-2026-11-03 | references | Unknown | [See upstream project](https://genome.ucsc.edu/) |
| [Beagle_map_GRCh37](https://faculty.washington.edu/browning/beagle/beagle.html) | GRCh37 | references | Unknown | [See upstream project](https://faculty.washington.edu/browning/beagle/beagle.html) |
| [Beagle_map_GRCh38](https://faculty.washington.edu/browning/beagle/beagle.html) | GRCh38 | references | Unknown | [See upstream project](https://faculty.washington.edu/browning/beagle/beagle.html) |
| [VEP_cache_116_GRCh38](https://www.ensembl.org/info/docs/tools/vep/script/vep_cache.html) | 116-GRCh38 | references | 25.75 GiB | [Ensembl terms of use](https://www.ensembl.org/info/docs/tools/vep/script/vep_cache.html) |
| [aadr_v66.p1__README.docx](https://doi.org/10.7910/DVN/FFIDCW) | Dataverse-v14-AADR-v66.p1 | references | 0.00 GiB | [See upstream project](https://doi.org/10.7910/DVN/FFIDCW) |
| [v66.p1_1240K.aadr.patch.PUB.geno](https://doi.org/10.7910/DVN/FFIDCW) | Dataverse-v14-AADR-v66.p1 | references | 6.63 GiB | [See upstream project](https://doi.org/10.7910/DVN/FFIDCW) |
| [v66.p1_1240K.aadr.patch.PUB.ind](https://doi.org/10.7910/DVN/FFIDCW) | Dataverse-v14-AADR-v66.p1 | references | 0.00 GiB | [See upstream project](https://doi.org/10.7910/DVN/FFIDCW) |
| [v66.p1_1240K.aadr.patch.PUB.snp](https://doi.org/10.7910/DVN/FFIDCW) | Dataverse-v14-AADR-v66.p1 | references | 0.07 GiB | [See upstream project](https://doi.org/10.7910/DVN/FFIDCW) |
| [v66.p1_1240K.aadr.PUB.anno](https://doi.org/10.7910/DVN/FFIDCW) | Dataverse-v14-AADR-v66.p1 | references | 0.01 GiB | [See upstream project](https://doi.org/10.7910/DVN/FFIDCW) |
| [v66.p1__files.md5sum](https://doi.org/10.7910/DVN/FFIDCW) | Dataverse-v14-AADR-v66.p1 | references | 0.00 GiB | [See upstream project](https://doi.org/10.7910/DVN/FFIDCW) |
| [haplogrep3-3.3.2-linux.tar.gz](https://github.com/genepi/haplogrep3/releases/download/v3.3.2/haplogrep3-3.3.2-linux.tar.gz) | Unknown | tools | 0.05 GiB | [See upstream project](https://github.com/genepi/haplogrep3/releases/download/v3.3.2/haplogrep3-3.3.2-linux.tar.gz) |
| [plink2_linux_x86_64_20261031.zip](https://www.cog-genomics.org/plink/2.0/) | b1.3-20261031 | tools | 0.01 GiB | [See upstream project](https://www.cog-genomics.org/plink/2.0/) |
| [OpenJDK21U-jre_x64_windows_hotspot_21.0.13.1_2.zip](https://github.com/adoptium/temurin21-binaries) | 21.0.13.1+2 | tools | 0.05 GiB | [See upstream project](https://github.com/adoptium/temurin21-binaries) |
| [nextflow-26.11.0-edge-dist](https://github.com/nextflow-io/nextflow) | 26.11.0-edge | pipelines | 0.04 GiB | [Apache-2.0](https://github.com/nextflow-io/nextflow) |
| [gatk-4.7.0.0.zip](https://github.com/broadinstitute/gatk) | 4.7.0.0 | tools | 0.65 GiB | [Apache-2.0](https://github.com/broadinstitute/gatk/blob/0cde69eed30339f5978cbb1ac6e5cf3662f9e1f8/LICENSE.TXT) |
| [ugene-53.1-win-x86-64.zip](https://github.com/ugeneunipro/ugene) | 53.1 | tools | 0.35 GiB | [GPL-2.0](https://github.com/ugeneunipro/ugene/blob/559b098575cd281e30f86ff72a5ceea065a700bd/LICENSE.txt) |
| [gramps_6.0.8-1_amd64.snap](https://github.com/gramps-project/gramps) | v6.0.8 | tools | 0.09 GiB | [GPL-2.0](https://github.com/gramps-project/gramps/blob/e9c09a44791def6a6b81079dc7f8cbe8c7e69cc0/COPYING) |
| [jbrowse-desktop-v4.3.0-linux.AppImage](https://github.com/GMOD/jbrowse-components) | v4.3.0 | tools | 0.11 GiB | [Apache-2.0](https://github.com/GMOD/jbrowse-components/blob/6a83698a567eb4119df8afab98b3e5e32632db0f/LICENSE) |
| [ugene-53.1-linux-x86-64.tar.gz](https://github.com/ugeneunipro/ugene) | 53.1 | tools | 0.47 GiB | [GPL-2.0](https://github.com/ugeneunipro/ugene/blob/559b098575cd281e30f86ff72a5ceea065a700bd/LICENSE.txt) |
| [OpenJDK21U-jre_x64_linux_hotspot_21.0.13.1_2.tar.gz](https://github.com/adoptium/temurin21-binaries) | 21.0.13.1+2 | tools | 0.05 GiB | [See upstream project](https://github.com/adoptium/temurin21-binaries) |
| [samtools-1.23.1-windows-ucrt64.zip](https://github.com/win-ngs/samtools-windows-bundle) | 1.23.1 | tools | 0.01 GiB | [See upstream project](https://github.com/win-ngs/samtools-windows-bundle) |
| [bcftools-1.23.1-windows-ucrt64.zip](https://github.com/win-ngs/bcftools-windows-bundle) | 1.23.1 | tools | 0.02 GiB | [See upstream project](https://github.com/win-ngs/bcftools-windows-bundle) |
| [@genome-spy/core](https://github.com/genome-spy/genome-spy) | 1.2.0 | visualization | Unknown | [MIT](https://github.com/genome-spy/genome-spy) |
| [igv](https://github.com/igvteam/igv.js) | 3.8.10 | visualization | Unknown | [MIT](https://github.com/igvteam/igv.js) |
| [jbrowse](https://github.com/GMOD/jbrowse-components) | 4.3.0 | visualization | Unknown | [Apache-2.0](https://github.com/GMOD/jbrowse-components) |
| [pygenomeviz](https://github.com/moshi4/pyGenomeViz) | 1.7.0 | visualization | Unknown | [MIT](https://github.com/moshi4/pyGenomeViz) |
| [pycirclize](https://github.com/moshi4/pyCirclize) | 1.10.1 | visualization | Unknown | [MIT](https://github.com/moshi4/pyCirclize) |
| [dna_features_viewer](https://github.com/Edinburgh-Genome-Foundry/DnaFeaturesViewer) | 3.1.5 | visualization | Unknown | [MIT](https://github.com/Edinburgh-Genome-Foundry/DnaFeaturesViewer) |
| [seqviz](https://github.com/Lattice-Automation/seqviz) | 3.10.26 | visualization | Unknown | [MIT](https://github.com/Lattice-Automation/seqviz) |
| [ctranslate2](https://pypi.org/project/ctranslate2/) | 4.8.5 | document translation runtime | 0.02 GiB | [MIT](https://pypi.org/project/ctranslate2/) |
| [sentencepiece](https://pypi.org/project/sentencepiece/) | 0.2.2 | document translation runtime | 0.00 GiB | [Apache-2.0](https://pypi.org/project/sentencepiece/) |
| [numpy](https://pypi.org/project/numpy/) | 2.5.4 | document translation runtime | 0.01 GiB | [BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0](https://pypi.org/project/numpy/) |
| [PyYAML](https://pypi.org/project/PyYAML/) | 6.0.3 | document translation runtime | 0.00 GiB | [See upstream](https://pypi.org/project/PyYAML/) |
| [argostranslate](https://pypi.org/project/argostranslate/) | 1.11.0 | document translation runtime | 0.00 GiB | [See official distribution license](https://pypi.org/project/argostranslate/) |
| [sacremoses](https://pypi.org/project/sacremoses/) | 0.2.0 | document translation runtime | 0.00 GiB | [See official distribution license](https://pypi.org/project/sacremoses/) |
| [click](https://pypi.org/project/click/) | 8.5.0 | document translation runtime | 0.00 GiB | [BSD-3-Clause](https://pypi.org/project/click/) |
| [joblib](https://pypi.org/project/joblib/) | 1.6.0 | document translation runtime | 0.00 GiB | [BSD-3-Clause](https://pypi.org/project/joblib/) |
| [regex](https://pypi.org/project/regex/) | 2026.9.29 | document translation runtime | 0.00 GiB | [Apache-2.0 AND CNRI-Python](https://pypi.org/project/regex/) |
| [tqdm](https://pypi.org/project/tqdm/) | 4.70.1 | document translation runtime | 0.00 GiB | [See official distribution license](https://pypi.org/project/tqdm/) |
| [colorama](https://pypi.org/project/colorama/) | 0.4.6 | document translation runtime | 0.00 GiB | [See official distribution license](https://pypi.org/project/colorama/) |
| [cloudpickle](https://pypi.org/project/cloudpickle/) | 3.1.2 | document translation runtime | 0.00 GiB | [See distribution license](https://pypi.org/project/cloudpickle/) |
| [Argos ar to en](https://github.com/argosopentech/argospm-index) | 1.0 | offline translation model (disabled) | 0.08 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos en to de](https://github.com/argosopentech/argospm-index) | 1.3 | offline translation model | 0.14 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos fr to en](https://github.com/argosopentech/argospm-index) | 1.9 | offline translation model | 0.06 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos de to en](https://github.com/argosopentech/argospm-index) | 1.3 | offline translation model | 0.14 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos pl to en](https://github.com/argosopentech/argospm-index) | 1.9 | offline translation model | 0.07 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos ru to en](https://github.com/argosopentech/argospm-index) | 1.9 | offline translation model | 0.15 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos es to en](https://github.com/argosopentech/argospm-index) | 1.9 | offline translation model | 0.27 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [Argos tr to en](https://github.com/argosopentech/argospm-index) | 1.5 | offline translation model | 0.11 GiB | [See model package/upstream terms; weights are not redistributed](https://github.com/argosopentech/argospm-index) |
| [llama.cpp CPU runtime](https://github.com/ggml-org/llama.cpp) | b12939 | optional-ai | Unknown | [MIT](https://github.com/ggml-org/llama.cpp) |
| [Qwen3-0.6B · Q8_0](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) | 23749fefcc72300e3a2ad315e1317431b06b590a | optional-ai | 0.60 GiB | [Apache-2.0](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) |

## Python distribution inventory

Versions below were read from this installation’s distribution metadata. They are an environment snapshot, not a required bundled installation or proof that every package was exercised.

| Package | Version | Declared license |
|---|---|---|
