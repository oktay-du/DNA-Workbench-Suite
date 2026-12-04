# Performance work (unreleased)

## Measured local improvements

The comparison uses synthetic inputs on this Windows x64 laptop, Python 3.13. Source before the change is commit `20507d2`. Timings are medians of three warm local runs. They are not whole-app, multi-user server or scientific accuracy benchmarks. No personal database or reference dataset was read.

| Workload | Before | After | Scope |
| --- | --- | --- | --- |
| Legacy path-migration check | 3.147 s | 0.0018 s | 100,000 synthetic variant rows with eight TEXT columns; the known evidence columns no longer need a path scan |
| Document search | 0.162 s | 0.124 s | 5,000 synthetic passages, around 2 KiB each, eight results; approximately 23% less elapsed time |
| Search peak Python allocation | 13,096,248 bytes | 33,802 bytes | `tracemalloc` during that search; around 99.7% reduction in traced Python allocation, not total process RSS or SQLite cache usage |

The ranked search results are identical in the fixture. The original source documents, full text, provenance, translations and scientific calculations remain available.

### Path migration

The previous routine transferred every TEXT cell to Python, including genotype data, once per column. It could also reinterpret a valid path-like sample/contig identifier as a legacy directory. Known evidence columns in the source/comparison `calls` tables are now excluded from path translation, including case variations in SQLite identifiers. Extra path metadata columns remain eligible. The benchmark above is this path-migration check, not a 100,000-variant scientific analysis sped up by the same factor. The new routine filters possible paths inside SQLite and reads each normal table in one pass. Very wide tables use batches of up to 64 TEXT columns to retain compatibility with older SQLite bind/expression limits. The existing path translator decides which values actually change; both path separators, relative paths, the preservation of imported names and before-edit backups retain their semantics. Mixed-value and 999-bind-limit regressions cover this boundary.

This still needs a database scan; it does not claim that migration is independent of database size. The existing per-process migration cache and backup policy remain unchanged. No persistent marker is added that could overlook legacy paths subsequently imported by another app version.

### Document retrieval

Search now retains only the best requested hits, bounded to the existing maximum of twenty, instead of accumulating and sorting every matching passage. Each passage is case-folded once. Ranking, query expansion, result limits, citations and review labels are retained. The SQLite cursor remains inside its connection lifetime.

Composite indexes on `(person, updated DESC)` and `(person, created DESC)` serve document/fact listings. A synthetic query-plan check confirms use of the document index without a temporary sort. Index creation is additive and idempotent; no table, record or canonical database format is replaced.

## Database selection

| Component | Current choice / candidate | Decision |
| --- | --- | --- |
| Local profile, family and document metadata | SQLite | Keep the embedded format and optimize access patterns first. It needs no separate database service. |
| Large read-heavy variant aggregations | DuckDB candidate | Benchmark the actual analysis and disk-spill workload before adding an optional backend. No duplicate variant database or automatic migration is introduced. |
| Many simultaneous editing users | PostgreSQL candidate | Potential server option, not an automatic lower-RAM replacement for the desktop database. Account for the server, connection pools, backups and extension compatibility. |
| Gramps family trees | SQLite by default; manufacturer SharedPostgreSQL option | Changing the backend requires a checked tree migration. The old single-tree PostgreSQL addon is deprecated; use the manufacturer's current guidance. |
| Gramps task broker/cache | Valkey | Already used by this suite. Keep the existing Celery/result/rate-limit semantics until a replacement is measured and tested. |

SQLite's [application-local design](https://www.sqlite.org/whentouse.html) and [query-planner guidance](https://www.sqlite.org/queryplanner.html) support the current first step. DuckDB's default buffer-manager limit is [80% of RAM](https://duckdb.org/docs/current/operations_manual/limits), and some allocations bypass that limit; see its [out-of-memory guidance](https://duckdb.org/docs/current/guides/performance/oom). A switch alone is not a low-memory setting. PostgreSQL's [resource settings](https://www.postgresql.org/docs/current/runtime-config-resource.html) also require workload-specific tuning. Gramps documents [SharedPostgreSQL](https://www.grampsweb.org/install_setup/postgres/) for existing server deployments or many simultaneous editors; no family database is converted by this change.

## Optional Gramps low-memory worker configuration

The default remains two web and two task workers. A private application-root `.env` may now set:

```dotenv
GRAMPS_WEB_WORKERS=1
GRAMPS_TASK_WORKERS=1
```

Fewer processes can reduce duplicated worker state, at the cost of less parallelism. This is a configuration option, not a measured improvement for the user's real tree. The real Docker Compose CLI successfully expands this single-worker configuration and the existing isolation preflight accepts it. Runtime RAM/throughput measurements remain blocked by the unavailable configured DNA-SSD VHDX. Resource bounds, background tasks and service functionality remain present.

## Candidates retained for later investigation

Keep Redis/Valkey, Dragonfly and Microsoft Garnet on the cache comparison list. Test the exact Celery commands, transactions, expiration, persistence, reconnects and cancellation semantics before switching. [Dragonfly's throughput/resource claims](https://github.com/dragonflydb/dragonfly) and [Garnet's benchmarks](https://microsoft.github.io/garnet/docs/benchmarking/results-resp-bench) describe particular workloads, not guaranteed improvements for Gramps.

Go/PHP comparisons may instead concern [FrankenPHP](https://frankenphp.dev/), [RoadRunner](https://docs.roadrunner.dev/docs) or web-framework benchmarks. Those are different layers from the profile database or task cache. Languages and components may be replaced where workload measurements and compatibility checks support the change; the current Python/C#/WebView2 architecture is not a permanent constraint.

## Shared JSON and path helpers

The next comparison uses synthetic metadata on this Windows x64 laptop, CPython 3.13.17, against commit `e2d5b9e`. Medians use seven samples. No personal records were read.

| Workload | Before | After | Scope |
| --- | --- | --- | --- |
| Cold portable-metadata decoding | 46.908 ms | 21.009 ms | 500 synthetic job rows; decoded values checked equal, around 55% less elapsed time |
| Retained parsed-cache allocation | 48,110,530 bytes | 16,688,600 bytes | After 300 distinct roughly 80 kB JSON documents; `tracemalloc`, not whole-process RSS |

Path rebasing now prepares the install root and aliases once per document instead of once per nested value. The parsed cache uses LRU eviction and a 16 MiB estimated payload budget as well as the existing entry/input limits. The budget counts retained inputs and parsed Python containers; caller copies, allocator overhead and other application memory are outside that estimate. Cache clearing invalidates in-flight insertions, and cached return values remain independent mutable copies.

An optional, version-pinned `msgspec==0.23.0` decoder accelerates plain reads. It is included in `requirements-desktop.txt`; minimal Windows embedded environments without it retain the standard decoder and still receive the path/cache improvements. Custom hooks, unsupported encodings and parser edge cases fall back to the standard library. Writers and source hashes retain their existing byte format. Regression cases cover large integers, Unicode, nonfinite values, error types, hooks, eviction and cache invalidation. The desktop requirements audit reported no known advisories for msgspec or cryptography on 2026-12-04; that is not a guarantee against future findings.

Parser-only comparisons were faster with both msgspec and orjson, but the original full transformation improved by under 2%. Such small repeatable gains remain eligible: their value depends on how often the operation runs. They must not be added as percentages of unrelated workloads or advertised as whole-app gains. `orjson` was rejected as a general replacement because a synthetic integer larger than 64 bits became a float; msgspec retained that integer exactly.

## Optional Bun quality runner

With existing quality dependencies and no reinstall, three interleaved runs per runtime produced the following medians. All runs returned the same checks: 22 JavaScript, 8 CSS and 9 HTML files, zero duplicate blocks, positive controls passed, no errors.

| Runtime | Median elapsed | Scope |
| --- | --- | --- |
| Node 26.13.1 | 7.125 s | Complete source-quality runner |
| Bun 1.4.5 | 6.136 s | Same runner and checks, around 14% less elapsed time |

This is a small local warm-run comparison, not a RAM, production-server or DNA-calculation benchmark. `npm run check --prefix tools/quality` now selects installed stable Bun 1.4.5 or newer, otherwise Node. `DNA_QUALITY_RUNTIME=node` or `npm run check:node --prefix tools/quality` forces Node; `check:bun` explicitly requires Bun. A failed quality check remains failed and is not hidden by retrying under another runtime. Bun is optional and is not downloaded by the runner.

| Bun capability | Suite decision |
| --- | --- |
| Run | Adopted for the checked quality workload with Node fallback. |
| Install | Optional frozen Bun lock, checked against npm's versions/integrities and overrides; npm remains the default after local fresh-install measurements favored it. |
| Test | Bun now runs dependency/override and runner-policy contracts in CI. Python scientific/unit tests and Windows native contract checks retain their roles. |
| Build/type-check | No current TypeScript/bundler pipeline that warrants replacement; these commands do not compile Python or C#. |
| Format | Keep existing format/lint/security gates until an alternative passes their output and policy contracts. |
| HTTP, SQL, Redis, S3 | Backend migration candidates requiring real application measurements and API compatibility checks, rather than a runtime-only switch. |

See [Bun's Node compatibility documentation](https://bun.sh/docs/runtime/nodejs-compat) and [1.4.5 security fixes](https://bun.sh/blog/bun-v1.4.5). A manufacturer's benchmark is not evidence that every suite function becomes faster.

## Compressed input and sequence validation

The next local change routes gzip reads in fifteen import, inspection, archive, reference, sequence and viewer modules through optional [python-isal](https://github.com/pycompression/python-isal), pinned to 1.9.1. The dependency is limited to supported CPython/platform combinations; other hosts retain stdlib gzip. It is installed with desktop requirements, not automatically downloaded on application startup. Minimal Windows embedded installs without the wheel also retain stdlib. `DNA_GZIP_BACKEND=stdlib` disables the fast reader. Container jobs mounting only `linux_helpers.py` retain a standalone stdlib path; root-level helper mounts no longer assume three parent directories.

Only reads change backend. Compression levels, GzipFile constructors and compression APIs retain stdlib behavior so generated archive bytes are not silently changed. Native invalid-deflate exceptions are translated to the existing gzip/OSError contract. Invalid CRCs, size trailers, deflate blocks and truncated streams remain rejected; decoder errors do not trigger a retry that could accept a damaged input. Bounded previews remain previews rather than full-file integrity checks. Concatenated gzip members, BGZF blocks, UTF-8/BOM/newline behavior, seeking, caller-owned streams and the no-dependency path have synthetic regression coverage. No extra decompressed copy or worker thread is created.

FASTA/FASTQ nucleotide validation uses the native `str.translate` deletion table instead of constructing a set for every sequence. Allowed symbols, Unicode normalization order, errors and scientific methods retain their prior meaning. Randomized Unicode/invalid-symbol cases compare against the original alphabet rule.

Seven interleaved warm samples on the same Windows x64/CPython 3.13 laptop, before source `6107975`, give these medians. Inputs are synthetic and temporary; complete outputs/event digests were compared, and input copies were removed after measurement.

| Workload | Before | After | Scope |
| --- | --- | --- | --- |
| Gzipped VCF text-line traversal | 113.23 ms | 71.68 ms | 300,000 records, 10,817,840 decompressed bytes, 1,405,969 compressed bytes; around 37% less time |
| Gzip block traversal plus SHA-256 | 37.22 ms | 17.14 ms | Same data, 8 MiB read requests; around 54% less time |
| Complete FASTA event validation | 414.09 ms | 263.24 ms | 1,000 records, 8,114,890 decompressed bytes; around 36% less time |
| FASTA validation with stdlib gzip | 414.09 ms | 287.64 ms | Isolates the native string-operation change, around 31% less time |

These are complete synthetic read/validation loops, not whole-workflow genotype analysis or a total-process RAM benchmark. `pip-audit` found no known advisory for the three pinned desktop requirements on 2026-12-04; that does not certify vulnerability-free native code or clean-host compatibility. Actual clean-host/other-architecture execution remains necessary.

## Sequence-statistics aggregation

Sequence statistics now stores a frequency table of read/contig lengths instead of an expanded Python list. N50 still weights lengths by the number of bases, including repeated lengths. Record counts and sampling boundaries are retained. The space needed for this table depends on distinct lengths rather than the number of reads; this is not a constant-memory promise for arbitrary unique lengths.

FASTQ quality validation uses a native deletion table for the exact Phred+33 range (ASCII 33 through 126). Quality characters are counted directly and mapped to numeric scores once per input file, replacing the per-read integer list and repeated conversions. Mean Phred, Q30 and invalid-symbol rejection retain their semantics. For nucleotide chunks of at least 128 characters, ordered distinct symbols and native `str.count` replace per-base counter increments; shorter chunks keep the previous counter path. First-occurrence key order is retained as well as counts.

Seven alternating warm complete `sequence_tools.stats` runs per variant on Windows x64, CPython 3.13 and the existing pinned Biopython 1.88 compare against `bfc2415`. Each case has 20,000 synthetic records with lengths 300, 310, 320 and 330. FASTQ inputs are 13,008,890 bytes each; FASTA is 6,648,890 bytes. Both the entire JSON and HTML output were checked byte-for-byte equal. Inputs and temporary output files were removed after measurement; no personal records were accessed.

| Complete statistics workload | Before | After | Peak traced Python allocation before / after |
| --- | --- | --- | --- |
| FASTQ, uniform quality character | 1.699 s | 0.843 s | 959,242 / 39,632 bytes |
| FASTQ, all 94 allowed quality characters | 1.732 s | 0.943 s | 966,575 / 45,709 bytes |
| FASTA | 0.602 s | 0.443 s | 1,034,528 / 37,647 bytes |

These are around 50%, 46% and 26% less elapsed time, respectively, and around 95ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“96% lower traced Python peaks in these fixtures. Allocation measurements use a separate tracemalloc run after imports; they are not whole-process RSS or a guarantee for every file. Independent regressions cover mixed/repeated/unique lengths, base-weighted N50, all quality scores, invalid Unicode/control characters, nucleotide counts/order, sampling limits and input hashes. No parser, scientific algorithm or optional-tool requirement is replaced.

## Further Bun integration

The code-quality CI job now pins Bun 1.4.5 and runs its quality checks, native JSONC lock verification and five contract tests under Bun. The npm audit remains enabled. npm and Bun lockfiles are checked for identical root requirements, nested security overrides, package versions and SHA-512 integrity values. Installed inventory must contain all required versions and no unlocked versions; optional binaries for other platforms remain locked without needing installation. These contracts pass against both npm-installed and Bun-installed node_modules on Windows. The same directory is reused, rather than maintaining parallel persistent installations. The new GitHub workflow passes local actionlint; it has not yet run remotely.

Three alternating fresh-install samples per installer used separate temporary directories, disabled lifecycle scripts and warm local caches in offline mode. Each install passed the installed inventory and override checks. npm ci's median was 5.458 s; Bun install's was 9.432 s on this Windows x64 laptop. Both installed 127 package versions for the host. Temporary installations were removed. The slower Bun result is why npm remains the default installer; this does not establish a Linux/macOS result or a network-download benchmark. Bun remains an explicitly supported optional installer.

The opt-in `check:bun:smol` script forwards `--smol` to the actual scanner and requires supported Bun rather than silently using Node. Three alternating full quality runs per mode returned identical summaries. Medians were 6.276 s normally and 6.192 s with smol, within the observed timing variation. Sampled parent working-set peaks were 324,947,968 and 324,251,648 bytes respectively, with substantially overlapping ranges. Summed process-family peaks varied more, and shared pages can be counted twice. These measurements do not establish a reliable RAM reduction; ordinary Bun remains the default. No quality gate is removed by either mode.

See [Bun's lock migration](https://bun.sh/docs/pm/lockfile), [nested overrides](https://bun.sh/docs/pm/overrides) and [installation controls](https://bun.sh/docs/pm/cli/install). The prior measured runtime improvement applies to running the quality tools, not automatically to package installation or DNA calculations.

## Bun runner overhead and configuration parsing

The next comparison combines direct use of jscpd's public `runJscpd` API with once-per-source ESLint declaration extraction. It eliminates a JavaScript wrapper child process while keeping the vendor's native Rust scanner and platform selection. The ESLint metadata cache retains only separate local/shared name sets; it does not retain complete syntax trees or persist across invocations. The generated ESLint configurations compare deeply equal before and after.

Three alternating complete warm Bun quality runs per variant on the same Windows x64 laptop compare against `e1b245d`. Both variants scan the same current sources, including 26 JavaScript/tool files, 8 CSS and 9 HTML files. Full scan summaries and both duplicate reports were compared equal, excluding only detection timestamps. The legacy runner/configuration were loaded from that commit with import locations adjusted for temporary placement; no old checkout or dependency copy was made.

| Full quality-run measurement | Before | After |
| --- | --- | --- |
| Median elapsed | 6.120 s | 5.284 s |
| Maximum concurrent child processes | 2 | 1 |
| Median peak summed private committed bytes, process family | 769,941,504 | 701,665,280 |
| Median peak summed working sets, process family | 412,835,840 | 356,618,240 |

This is around 14% less elapsed time and 9% lower private committed peak in this fixture. Windows process memory was sampled every 20 ms; private committed bytes are not resident physical RAM, and summed working sets can double-count shared pages. Parent-only working-set peaks were essentially unchanged (327,487,488 versus 328,531,968 bytes). These are development-tool measurements, not a claim that scientific calculations or the whole desktop app become faster by the same percentages. No check is skipped: duplicate detection, invalid-input positive controls, UI regression checks and error propagation remain active. Node remains supported and is verified separately.

## Coverage and language choices

The generated [optimization worklist](OPTIMIZATION_MATRIX.md) accounts for all 47 registered tools, 80 catalog functions and 9 workflows. It is a measurement backlog, not a claim that every row has already been optimized or run on every OS/architecture. Native code, Rust, Go, Python extensions, streaming and tool-specific runtimes are all eligible; choose by complete-task latency, RAM, installation size and preserved results. Keep compatible fallback routes where needed.

[PyPy](https://pypy.org/features.html) is a candidate for long-running pure-Python work, not an automatic replacement for extension-heavy scientific/model environments. [Free-threaded CPython](https://docs.python.org/3/howto/free-threading-python.html), Numba and compiled extensions likewise need per-tool dependency and scientific regression checks. Do not exchange scientific algorithms, disable durability or reduce validation for an attractive isolated benchmark. Real container/scientific runs remain blocked on this laptop by the missing configured DNA-SSD VHDX and runtime cache; no replacement VM or reference-data copy is created by these changes.

## Remaining measurement targets

Next candidates are repeated family/profile summary queries, import/index write batching, concurrent read/write behavior, first-run schema work and thumbnail/media worker memory. Measure cold/warm latency, total process RAM, disk traffic and output equality separately. Do not trade away fsync/durability, source hashes, validation, backups or scientific methods to improve a benchmark. No WAL-mode change, server migration, personal-data scan, archive cleanup or additional reference copy is performed by this work.
