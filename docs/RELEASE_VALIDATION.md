# Release 1.0.12 validation and remaining security work

Windows x64 (AMD64, AMD and Intel CPUs) is the primary target. Linux, macOS and ARM packages remain compatibility previews. Package builds, command/help checks and complete calculations are different kinds of evidence. No clinical validation is claimed.

## Jetty removal and Gramps Web containment

The managed GATK profile supports CreateSequenceDictionary, IndexFeatureFile and ValidateVariants. All Jetty classes and their corresponding dependency metadata are removed, including Spark and Hadoop relocated copies. The original manufacturer archive is retained. A package-wide tripwire rejects an output containing any unreviewed Jetty namespace. The managed shell launcher rejects other commands before Java runs; Spark/HTTP services are intentionally unavailable in this profile. Separate pipeline-supplied GATK/Spark images do not inherit this profile or its security proof.

Windows x64 validation succeeds without Jetty. The local offline container also creates a sequence dictionary, validates 100 synthetic records and indexes a BGZF VCF. An unsupported Spark command exits with code 64. Trivy reports no Jetty finding in these actual artifacts; the one remaining high version record is the separately tested Guava 14 source backport. The new [containment audit](../security/containment-audit-1.0.12.json) retains the raw inventory and limits.

Gramps Web uses the verified manufacturer 26.11.3 image. Web, worker and broker run without root, with a read-only system filesystem, all capabilities dropped, no-new-privileges and CPU/RAM/process/file-descriptor limits. Only the existing seven Gramps data directories and a shared temporary volume are mounted. Their host locations are unchanged; the database mount destination inside the container moves under the non-root home. Folder preflight does not read records, migrate files or change ownership. Existing inaccessible data blocks startup; there is no root fallback.

The service binds to 127.0.0.1:5055, validates Host headers, restricts CORS, disables server telemetry/Sentry, limits request/media sizes, and uses a dedicated internal bridge with external DNS forwarding disabled. SMTP and server-side remote integrations are unavailable in this sandbox. The user's browser is separate from this container network. Internal Docker networking is not a VM boundary and does not guarantee isolation from every host/bridge service.

Actual checks used only an isolated synthetic database: login, create/read one synthetic person, background-task execution and persistence after a restart. Internet TCP and external DNS probes fail, internal Redis succeeds, an untrusted Host gets HTTP 400, an untrusted browser origin receives no CORS allow header, and writes to the system image fail. Runtime inspection checks the applied settings after start; missing mandatory controls stop the managed stack without removing data.

This WSL host enforces CPU, RAM, PID and file-descriptor controls but reports no container swap-limit support. Its cgroup memory.max is 1 GiB and memory.swap.max remains max. The requested no-swap limit is therefore not presented as enforced; startup reports this host limitation. Global WSL, swap, TLS and antivirus settings are unchanged.

Gramps Web still contains vulnerable FFmpeg/libsoup/libxml2 packages: containment reduces exposure but does not patch those native parsers. A successful exploit could still access or modify the family files that the service legitimately mounts. Host-kernel/container-runtime defects remain separate risks. The manufacturer image still embeds API 3.26.0; the newer API 3.26.2 Sentry fix is not a fix for these native-library CVEs. No production family database or personal DNA was opened for these tests.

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

PharmCAT, repaired Nextflow, repaired IGV and the refreshed VEP image have no reported high/critical inventory findings in the checked artifacts. The restricted GATK validation profile reports the backported Guava 14 version; its Jetty code is excluded as described above. DeepVariant still reports the backported Protobuf 4.25.8 version. These specific fixes do not justify hiding unrelated findings. Medium/low findings remain in the audit.

The previous Gramps Web pin reports 742 high and 15 critical inventory records. The now selected manufacturer 26.11.3 image reports 672 high and 15 critical records in the recorded scan of the same immutable digest. The critical records concern FFmpeg, libsoup and libxml2 and have no fix offered by the configured repositories. The hardened runtime does not make these package findings disappear or establish safe parsing of hostile media. See the containment audit for the restrictions and synthetic service evidence.

Beagle/Haplogrep JARs with incomplete dependency metadata have limited scanner coverage. Source-built Samtools/HTSlib identification is established by its verified archive and executed version/FASTA-index checks; an OS package scanner alone cannot certify that source-built code. Other host Samtools installations and optional images are source/version-inventoried; they do not inherit the calculation proofs above. Host OS updates, drivers and an updated container host remain separate from application package updates. No TLS/AVG protection or scanner gate is disabled.
