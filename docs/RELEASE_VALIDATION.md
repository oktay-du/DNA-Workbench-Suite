# Release 1.0.12 validation and remaining security work

Windows x64 (AMD64, AMD and Intel CPUs) is the primary target. Linux, macOS and ARM packages remain compatibility previews. Package builds, command/help checks and complete calculations are different kinds of evidence. No clinical validation is claimed.

## Functionality restoration after 1.0.12 (unreleased)

The 1.0.12 managed GATK validation-only profile was too restrictive. The current source restores the complete command launcher and Jetty/Spark libraries while retaining the other version-bound security repairs. No commands are rejected by a suite allowlist, and Spark UI is no longer forcibly disabled. A missing Jackson Scala module in the earlier dependency replacement is also restored at the compatible 2.18 version line, pinned by SHA-256 and size. Installed 1.0.12 container profiles are recognized for upgrade to the new GATK image tag.

Gramps Web retains its pinned manufacturer image, non-root execution, read-only system filesystem, dropped capabilities, no-new-privileges, bounded resources, loopback HTTP binding, Host/CORS checks and existing data mounts. The dedicated bridge now permits outbound connections and Docker DNS resolution, restoring the network prerequisites for SMTP and remote integrations. Telemetry/Sentry and positive upload/image limits are configurable rather than mandatory fixed values. An available network or accepted configuration is not proof of a particular external integration; the manufacturer's API 3.26.0 Sentry limitation remains.

The historical [1.0.12 containment audit](../security/containment-audit-1.0.12.json) describes the restricted artifacts from that release, not the restored runtime. Its absence-of-Jetty finding and blocked Internet probes do not apply to the current source. Jetty and Gramps Web upstream findings remain visible; restoring functionality is not a vulnerability fix. No personal DNA or production family database was opened.

Restoration verification on Windows x64: the native Beagle, GATK validation (100 variants), PharmCAT and IGV fixtures pass, as do the Windows launcher build and native startup contracts. In a local WSL Docker container, the restored GATK JAR and launcher run PrintReadsSpark with local[2], start the Jetty UI on loopback and preserve all 100 generated read records. The test uses no external network or personal data. This is not a Kiri, distributed Spark, GPU or cross-platform certification. The rendered Gramps Compose configuration passes preflight with outbound networking and normal DNS; no production family service was started. Sixteen runtime/security regressions and five release-package tests pass. Historical scan counts remain historical until the restored artifacts are rescanned.

See the [suite-wide compatibility review](SECURITY_COMPATIBILITY.md) for additional corrections to repair routing, host-package ownership, dependency preservation and configurable Gramps resource limits. These corrections are unreleased.

## Whole-suite upstream check

The 1.0.11 baseline check on December 3, 2026 inventories all 47 installable tools, 74 main download entries, Windows ARM64 companion pins, 21 local container recipes, service images and 400 distinct component/source records. It includes Python lockfiles, Java repair libraries, browser packages, AI runtimes, NuGet, CI actions and quality tools. GitHub releases, prereleases, recent tags and exact development commits are retained; PyPI, npm, NuGet and Maven candidates are checked separately. Manufacturer updates have priority over local repairs.

Run `python scripts/Check-Upstream.py --output <private-output.json>` with the development requirements and an authenticated GitHub CLI. `--inventory-only` performs no network requests. It does not install candidates, alter pins, import application modules or inspect profiles/references. Failed queries are errors. The sanitized [upstream audit](../security/upstream-audit-1.0.11.json) distinguishes source/version discovery from runtime validation. Scientific datasets and model weights retain their existing pinned revisions; discovery of a newer snapshot is not permission to replace evidence.

Selected updates include llama.cpp b12939, Nextflow 26.11.0-edge, VEP 116.3, cryptography 51.0.0, ReportLab 5.1.3, SeqViz 3.10.26, the optional Manifold pin and resolved foundation dependencies. Browser/build tooling also receives compatible updates. The pinned Windows CPython 3.12.16 archive uses the December 1 manufacturer rebuild. This manifest change does not certify every pre-existing installation as already upgraded.

Preview availability alone is not a promotion criterion. Gramps 6.1 beta, JBrowse 5 beta, PGS Calculator 3 alpha, JupyterLab 4.7 beta and IGV 3 beta remain candidates for adapter/workflow validation. GenomeSpy 1.3 was inspected but its isolated browser module request was repeatedly reset on this host; the existing 1.2 pin is retained. Kiri 0.3.0 is a host security-update candidate; this work does not install/restart Kiri or claim that AVG certificate interception is repaired.

## Executed locally

Only disposable synthetic inputs were used. No personal DNA or family data was scanned, moved or uploaded.

| Check | Evidence and scope |
| --- | --- |
| Windows x64 Beagle | Patched Temurin 21.0.13.1+2; 24 synthetic samples and 100 variants produce 100 phased records. |
| Windows x64 GATK | Original and repaired 4.7.0.0 create a sequence dictionary and validate 100 synthetic SNPs against their generated reference. CI also validates its 100-record fixture. Spark workflows beyond the registered validation route are not certified. |
| Managed GATK image | Temurin 21.0.13.1+2 on Noble; checksum-pinned manufacturer Samtools/HTSlib 1.25 creates the synthetic FASTA index and GATK validates 100 records. Both source licenses are retained. The final image uses the vendor JRE and its CA trust store; build-only compiler dependencies are absent. |
| GATK relocated Guava | A locally compiled MapMaker backport deserializes a one-entry synthetic map with a maximum claimed initial capacity under a 64 MiB heap. This check also runs before each repaired JAR is published locally. |
| Windows x64 PharmCAT | Original and repaired 3.4.0 generate matcher, phenotype and HTML reports from synthetic reference genotypes at the public PharmCAT positions. JSON matches after excluding timestamps only. |
| Windows x64 IGV | Original and repaired 2.19.9 index the same synthetic VCF; index bytes match. The new Guava module requires an additional pinned failureaccess JAR, which is included. This is not a complete interactive viewer test. |
| Nextflow | Official edge and repaired edge execute the same offline local-executor workflow and produce ACGT. The final Noble image also starts Docker CLI 29.9.3, contains curl/procps and retains the vendor Java CA trust store. Sarek 3.11 and PGS 2.3 help/startup checks also passed; these are not complete calculations. Complete Sarek/PGS workflows on the new edge runtime are not certified. |
| DeepVariant CPU | Complete WGS make-examples, small/main-model inference, postprocessing, VCF/gVCF and report generation on 100 synthetic reads around one locus. Output records match the unchanged official 1.10.0 CPU image. The low-confidence synthetic locus remains a NoCall; no biological accuracy claim is inferred. |
| VEP 116.3 | Offline annotation of a synthetic GRCh38 variant produces a CSQ record using the existing shared release-116 reference cache mounted read-only. No cache copy is created. |
| Protobuf | Ordinary Any decoding succeeds; nested Any input is rejected at the configured recursion cap. The exact-source backport runs this regression during the local image build. |
| Local AI | Native Windows x64 llama.cpp b12939 loads the existing checksum-verified public Qwen model and answers through the authenticated loopback chat-completions API. Accelerator/GPU execution is not claimed. |
| SeqViz | Real headless Chromium renders a synthetic 16-base sequence through 3.10.26. |

Local Linux containers use this computer's WSL Docker engine, not a real Kiri endpoint. No macOS/ARM GPU was available. CPU evidence must not be presented as validation of the GPU recipe. Native Java smoke tests are reproducible through `scripts/Smoke-Windows-X64.py --store <software-only-cache>` and run in Windows CI.

The 1.0.10 CLI/import checks missed a DeepVariant regression: removing Pillow broke actual calculations. This release restores image support using current security code and adds a full synthetic comparison. An unused-looking dependency must not be removed on the strength of a help check.

The final local source checks passed Ruff, web quality and the native Windows serialization/startup contracts. The 1.0.11 baseline regression run contains 553 tests with 21 explicitly skipped; 1.0.12 adds containment regressions. The baseline source scan reports 107 Bandit findings and 217 Bearer findings; the new containment audit records the current scan. All reported source sites receive an exact-source boundary review in `security/ReviewedFindings.json`; raw findings are retained. These reviews do not suppress third-party runtime findings. The 15 declared Python dependency reports and the complete npm audit report no known vulnerabilities in their checked pins.

## Local repair behavior

Original vendor archives remain unchanged. `runtime-patches.json` binds each Java repair to the exact original SHA-256, replacement-library size/hash and builder code. A mismatched original, signed application JAR, changed cached output or unknown local launcher/library modification blocks automatic repair. New upstream notices remain in the result. Locally modified vendor JARs, wheels and container images are not published as release assets.

Installed managed tools are checked on a background worker; previews remain read-only. Known previous managed images can be rebuilt on an already available local Kiri endpoint. WSL is not started merely for a check. The worker does not install every optional tool or read DNA. Execution guards verify the selected repaired route before a job starts. `app.runtime_security` and `app.repair_runtime` expose finite, typed repairs through the shared CLI/JSON/MCP registry. The managed Windows IGV launch also checks its repair. Non-Windows host IGV remains under its package manager.

AI runtimes use release-specific directories on Windows x64 as well as other targets. Existing installations can update the runtime in the background while reusing the same verified model file. Changed/custom model bytes are retained and block automatic replacement; a fresh installation does not download an optional model on startup.

DeepVariant retains the vendor TensorFlow/model stack. Pillow 13 native security code is compiled locally for Python 3.10; Keras 3.15.1 receives a locally recorded Python compatibility metadata adaptation without changing its code. Protobuf 4.25.8 receives the upstream Any recursion fix rather than forcing an incompatible major dependency. GATK's relocated Guava 14 retains its ABI and version while receiving the bounded-allocation source backport. The older version metadata stays visible to scanners.

References remain outside images and use the configured shared location. These changes do not migrate references, create new Linux/C: reference copies or remove user files.

## Remaining findings and limits

The [runtime audit](../security/runtime-audit-1.0.11.json) preserves raw inventory counts, artifact hashes and specific backport evidence. Counts are not a count of confirmed exploitable application defects. A zero scanner result is not a security guarantee.

PharmCAT, repaired Nextflow, repaired IGV and the refreshed VEP image have no reported high/critical inventory findings in the checked artifacts. The restored GATK runtime includes Jetty again; the earlier full-runtime audit retains its Jetty findings and the separately tested Guava 14 backport record. DeepVariant still reports the backported Protobuf 4.25.8 version. These specific fixes do not justify hiding unrelated findings. Medium/low findings remain in the audit.

The previous Gramps Web pin reports 742 high and 15 critical inventory records. The now selected manufacturer 26.11.3 image reports 672 high and 15 critical records in the recorded scan of the same immutable digest. The critical records concern FFmpeg, libsoup and libxml2 and have no fix offered by the configured repositories. The hardened runtime does not make these package findings disappear or establish safe parsing of hostile media. See the containment audit for the restrictions and synthetic service evidence.

Beagle/Haplogrep JARs with incomplete dependency metadata have limited scanner coverage. Source-built Samtools/HTSlib identification is established by its verified archive and executed version/FASTA-index checks; an OS package scanner alone cannot certify that source-built code. Other host Samtools installations and optional images are source/version-inventoried; they do not inherit the calculation proofs above. Host OS updates, drivers and an updated container host remain separate from application package updates. No TLS/AVG protection or scanner gate is disabled.
