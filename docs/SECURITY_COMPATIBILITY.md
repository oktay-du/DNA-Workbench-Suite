# Security repairs with preserved functionality (unreleased)

## Open security status checked on 2026-12-04

GitHub API pagination was followed through the last page: zero open Dependabot alerts and 144 open code-scanning alerts (66 Bandit and 78 Bearer). Bandit supplies 59 low and 7 medium severity labels; the 78 Bearer alerts have no GitHub security-severity field. This is not a claim that the source has no exploitable defects. Open scanner alerts and confirmed unpatched runtime vulnerabilities are different inventories; no alerts were dismissed or comments posted during this check.

| Runtime | Remaining unpatched finding | Status / evidence |
| --- | --- | --- |
| Restored GATK Jetty 9.4 | CVE-2026-2332: HTTP chunk-extension parser/request smuggling | [Manufacturer advisory](https://github.com/jetty/jetty.project/security/advisories/GHSA-355h-qmc2-wpwf). Full Jetty remains available; no local parser backport is certified. |
| Restored GATK Jetty 9.4 | CVE-2026-10050: lossy Digest-authentication encoding | [Manufacturer advisory](https://github.com/jetty/jetty.project/security/advisories/GHSA-2fvj-hgj9-j2gr). Do not replace the 9.x ABI with 12.x jars blindly. |
| Gramps FFmpeg | CVE-2026-135736: deband runtime-command heap corruption | [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-135736) still marks the relevant trixie package vulnerable. The trigger's reachability is separate from package presence. |
| Gramps libsoup | CVE-2026-102560 and CVE-2026-2369: WebSocket compression overflow / content buffer overread | [Compression tracker](https://security-tracker.debian.org/tracker/CVE-2026-102560), [overread tracker](https://security-tracker.debian.org/tracker/CVE-2026-2369). Newer upstream/unstable packages exist, but the pinned trixie image is not thereby repaired. |
| Gramps libxml2 | CVE-2026-6653: XML parser use-after-free | [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653) still lists the pinned trixie version as vulnerable. No ABI-sensitive replacement is presented as tested. |

The latest recorded immutable Gramps image scan is dated 2026-12-03: 672 high and 15 critical package records, including four distinct critical CVEs above. Those counts are historical inventory records, not 687 demonstrated attacks or a fresh scan of this working tree. Other high findings remain in the full audit. GATK's relocated Guava allocation issue and DeepVariant's Protobuf recursion issue have recorded source-bound backports; the old version strings still generate scanner records and should not be confused with the unpatched Jetty/media cases. Metadata-poor JARs, optional GPU images and untested routes still have coverage limits.

The seven medium GitHub source alerts refer to fixed container `/tmp` paths and the two checksum-pinned Python-package downloads. They require source-bound review; their labels alone do not establish an exploitable host temporary-file or arbitrary-URL flaw. Fresh full CI scanning is still required before release. See [performance work](PERFORMANCE.md) for the separate synthetic database measurements.

## Scope and evidence

This source review compares the security changes after `cd3d20a98c229c14f143cf86b7b54aec5cdd1114` (1.0.10), including the working-tree corrections after `7560e89`. All 47 tool IDs, 74 main download IDs and 21 container recipes remain present. The task catalog is byte-identical to that baseline. The foundation Python lock retains every previously declared package name; it adds five dependency pins. The current source inventory contains 401 distinct component records. These checks establish inventory coverage, not successful execution of every scientific workflow or architecture.

The audit reads source, manifests and generated synthetic fixtures only. It does not inspect personal DNA, family records, references or model files. No third-party patched binary or image is uploaded. Reference storage configuration is unchanged.

## Functional regressions found and corrected

| Area | Correction |
| --- | --- |
| GATK commands | Restore Spark/Jetty libraries and forward all commands. Remove the validation-only allowlist and forced Spark UI disablement from 1.0.12. |
| GATK dependency packaging | Include the compatible Jackson Scala module and retain resource directory entries required by Spark's UI. The prior local synthetic Spark calculation preserved 100 read records. |
| Other Java modules | Replace Jackson packages at artifact-specific boundaries. Updating core/databind must not erase unrelated format/modules, including relocated Parquet copies. A synthetic regression verifies both preservation and removal of the obsolete code being replaced. |
| Gramps online functions | Restore outbound networking and normal Docker DNS. Preserve loopback inbound HTTP, Host/CORS checks and the service sandbox. SMTP/remote-service availability is not an end-to-end integration test. |
| Larger Gramps jobs | Allow positive, finite configurable resource limits instead of rejecting every setting above 2 CPUs, 1 GiB RAM, 256 PIDs or 1024 descriptors. Reject unlimited/invalid values and retain non-root/read-only/capability protections. |
| DeepVariant GPU | The repair guard follows an already working managed GPU route without demanding an unrelated CPU image or engine first. No GPU runtime is certified by this mocked route regression. |
| Existing native/WSL routes | Repair the installed route that the job will actually use before considering a different Kiri engine. Avoid installing duplicate images in a second engine solely for the security check. |
| macOS / ARM Linux host tools | Keep package-manager GATK/PharmCAT installations usable. Record them as `host-managed`, with no claim that a suite JAR repair was applied. Do not require a nonexistent suite repair receipt after a successful host-package installation. |

Pillow's removal in the earlier 1.0.10 DeepVariant image was a functional regression; 1.0.11 already restored image support with a local Pillow build and a complete synthetic CPU comparison. The current compatibility corrections retain that repair. The current changes remove no tool, task, download or container recipe.

## Local repairs after download

| Runtime | Existing repair method and boundary |
| --- | --- |
| PharmCAT | Exact original archive plus pinned Guava/Beanutils replacements; original retained, notices preserved. |
| GATK | Pinned dependency replacements and an exact-source relocated Guava allocation backport. The complete command set remains available. Jetty findings are not hidden by deleting Jetty. |
| Windows IGV | Replace only reviewed library files, including the required additional Guava module; preserve unrelated configuration and reject unrecognized library modifications. Native host-package IGV is separate. |
| Nextflow | Manufacturer edge update plus pinned Jackson repair. Retain the Docker client and pipeline capabilities. A small workflow is not certification of every Sarek/PGS calculation. |
| DeepVariant | Local image recipe applies a version-bound Protobuf recursion fix and compatible Pillow/Keras repairs while retaining the vendor TensorFlow/model stack. CPU comparison evidence does not establish GPU compatibility. |
| VEP | Manufacturer version update and OS package updates. Reference caches remain mounted from their existing shared storage. |

The repair receipt binds the input hash, recipe, builder, replacement hashes and result hash. Unknown/signed originals, changed cached outputs and unrecognized managed-launcher modifications are not overwritten. A failed integrity check is not permission to execute a tampered cached program. An externally owned package is explicitly reported as such, rather than relabelled as patched.

The DeepVariant/VEP recipes also remove build-time kernel headers, and DeepVariant removes an installed build-source tree. These removals are separate from vulnerability backports and must not be used as evidence that the host kernel is fixed. Registered runtime calculation evidence is recorded in RELEASE_VALIDATION.md; arbitrary native-extension/plugin compilation inside the final runtime image has not been certified. Developer builds should retain their required build dependencies rather than silently dropping a requested capability.

## Isolation without disabling required features

The existing analysis-container runner uses read-only input mounts, a separate job output directory, read-only system files, dropped capabilities, no-new-privileges and offline networking for local calculations. POSIX analysis jobs use the caller's UID/GID. Writable temporary/cache locations are supplied for workflows that require them. Output validation rejects unexpected links. Cancelling a job targets its named container, not unrelated work.

Nextflow orchestration needs network access and a container-engine socket to launch pipeline tasks. It is not equivalent to the offline analysis sandbox: that socket grants substantial authority over its engine. Restrict its inputs and use a local dedicated engine/VM; do not describe it as a sandbox against a malicious pipeline. Removing the socket would break its Docker executor.

Gramps Web, its worker and its broker retain a non-root identity, read-only system files, dropped capabilities, no-new-privileges, bounded resources and scoped data mounts. The broker and worker publish no host ports. Only the web service publishes loopback HTTP. Outbound traffic remains available because mail and remote integrations may require it. A compromised Gramps process could still modify the family data that it legitimately mounts; these controls do not make vulnerable media parsers harmless.

For larger Gramps jobs, set bounded values in the application root's private `.env` file (not tracked or packaged), for example:

```dotenv
GRAMPS_CPUS=4
GRAMPS_MEMORY=4g
GRAMPS_PIDS=1024
GRAMPS_NOFILE=8192
GRAMPS_BROKER_MEMORY=512m
```

Use values supported by the host. A larger limit does not add physical RAM. `GRAMPS_MEMORY` also sets the requested total memory/swap bound; startup reports hosts that cannot enforce swap limits. Upload/image bounds remain configurable through the existing `GRAMPSWEB_*` variables. No host TLS, antivirus, firewall, WSL swap or global Docker context is disabled or changed by this correction.

## Unresolved upstream work and validation limits

Jetty's current public 9.4 line and the newer 12.x line cannot be exchanged blindly in GATK/Spark: API/Servlet compatibility and all relocated copies matter. The manufacturer advisories describe the [chunk parser issue](https://github.com/jetty/jetty.project/security/advisories/GHSA-355h-qmc2-wpwf) and [Digest authentication issue](https://github.com/jetty/jetty.project/security/advisories/GHSA-2fvj-hgj9-j2gr). A local backport needs exact-source checks and parser/authentication regressions in addition to a successful calculation. No new Jetty CVE backport is claimed here.

Gramps' remaining FFmpeg/libsoup/libxml2 inventory findings require matching native-library fixes or a compatible vendor rebuild. Replacing ABI-sensitive libraries solely to reduce scan counts is not a validated repair. [Gramps Web API 3.26.2](https://github.com/gramps-project/gramps-webapi/releases/tag/v3.26.2) also constrains its Sentry extra below SDK 3; that is an upstream compatibility fix, not a fix for these media-library CVEs. The pinned service image has not been silently relabelled as the newer API.

Current checks include synthetic repair/route/isolation regressions and real Docker Compose configuration expansion with 4 CPUs and 4 GiB, accepted by the preflight guard. The registered DNA-SSD distribution cannot currently mount its configured D: VHDX, and the previous software-only runtime cache is unavailable at its recorded path. New live container calculations and scanner counts therefore remain unverified. No distribution is unregistered, no replacement VM is created, and no dataset is downloaded to work around that missing disk.

See [release validation](RELEASE_VALIDATION.md) for historical native calculations and their exact limits. Passing the source tests does not establish that every external tool, OS, CPU or GPU combination works, nor that an unpatched tool cannot cause harm.

The earlier compatibility correction at commit `20507d2` completed 566 tests with 21 explicitly skipped. All 23 runtime/security repair regressions pass. Ruff passes. A targeted Bandit run on the four changed production Python files reports 32 low and 2 medium findings and no high findings; these are retained for review, not suppressed or treated as zero vulnerabilities. The complete release security pipeline and new live container calculations have not been rerun for this unreleased source.
