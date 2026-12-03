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

Go/PHP comparisons may instead concern [FrankenPHP](https://frankenphp.dev/), [RoadRunner](https://docs.roadrunner.dev/docs) or web-framework benchmarks. Those are different layers from the profile database or task cache. The specific comparison that prompted this investigation is not identified. No PHP/Go server is installed and the Python/C# launcher is not rewritten on the strength of such a comparison.

## Remaining measurement targets

Next candidates are repeated family/profile summary queries, import/index write batching, concurrent read/write behavior, first-run schema work and thumbnail/media worker memory. Measure cold/warm latency, total process RAM, disk traffic and output equality separately. Do not trade away fsync/durability, source hashes, validation, backups or scientific methods to improve a benchmark. No WAL-mode change, server migration, personal-data scan, archive cleanup or additional reference copy is performed by this work.
