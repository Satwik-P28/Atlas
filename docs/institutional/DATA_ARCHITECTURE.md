# Data architecture: evidence kernel + immutable columnar mirror

Question this document answers: how does Atlas keep the guarantees that make it trustworthy
(identity, revisions, availability, rights) while becoming fast enough to serve institutional
research workloads? The answer is a layered architecture with **one system of record** and
**derived, disposable, immutable** query layers — not a migration.

The design is supported by measurements from `experiments/phase11_columnar_probe.py` at this
commit (§6). It is not supported by claims about market-scale performance, which were not
measured.

## 1. Invariants that the architecture may not break

These are the reason a naive "move to Parquet" would be wrong. They come from the existing
kernel and its tests, and any new layer must preserve them exactly.

| # | Invariant | Where it lives today |
| --- | --- | --- |
| 1 | Evidence is immutable; restatements append and preserve history | `evidence` with `content_hash` UNIQUE, `supersedes`, `revision_kind` |
| 2 | Availability is recorded, never guessed; unevidenced timing is excluded | `availability_time`, `availability_precision`, `availability_basis` |
| 3 | Money is exact: no float storage for source values | `value_numeric` is canonical decimal **text** |
| 4 | Identity is stable and separable from tickers | `EV-`, `MOB-`, `ISS-CIK…`, issuer→security→listing |
| 5 | Rights are enforced, not documented | source rights class; unknown permits nothing |
| 6 | Ingestion is idempotent and restart-safe | transactional writes, `sync_checkpoint`, uniqueness constraints |
| 7 | Selections record their policy, version and rejected alternatives | `MarketObservation`/`PriceSelection` contracts |

A columnar mirror is therefore **read-only derived state**. If it is deleted, the kernel and the
source snapshots must be able to rebuild it exactly.

## 2. Layers

```
L0  immutable source snapshots      content-addressed bytes + manifests (SHA-256, URL, retrieved_at,
                                    ETag/Last-Modified, licence, redistribution flag)
L1  SQLite evidence kernel          transactional system of record; identities, revisions,
                                    availability, rights, dependencies
L2  derived Parquet snapshots       one immutable directory per ingest run, sorted by
                                    (entity_id, concept, period_end), zstd, row group 131,072
L3  DuckDB read views               read-only queries over L2; no writes, no catalogue of its own
L4  rights-gated exports            bounded extracts, refusal when a cited source is not
                                    redistributable
```

Bridge rule: **L2/L3 never become authoritative.** Every mirrored row keeps `evidence_id` and
`content_hash`, so a mirror row can always be checked against the kernel row it came from.

### L0 — source snapshots

Files are written as `<dataset>/<retrieved_at>/<sha256-prefix>/…`, with a manifest written
**after** the bytes are durable (the open-data engine already implements this shape). The manifest
records URL, retrieval instant, HTTP validators, size, SHA-256, declared licence and the exact
rights decision. A restatement creates a *new* snapshot; nothing is overwritten. Compressed
archives are bounded and integrity-checked before storage (an existing kernel rule).

### L1 — evidence kernel

Unchanged SQLite schema v14. It remains the only writer-facing store and the only place where
identity, revision chains and rights are decided. Point-in-time reads stay here: they are
selective and benefit from index order.

### L2 — Parquet snapshot layout

Mirror schema: the evidence columns plus `snapshot_id` and `rights_class`, so an export can be
filtered by rights without consulting another table.

| Decision | Choice | Reason |
| --- | --- | --- |
| Numeric type | `decimal128(38, s)` where `s` = widest observed scale (2 in the reference data) | exact money; rescaling a smaller decimal up to `s` is lossless |
| Sort order | `(entity_id, concept, period_end)` | matches the dominant predicates, tightens row-group min/max statistics |
| Row group | 131,072 rows | DuckDB parallelises per row group; its guidance is 100K–1M rows, and ≥60K is within a few percent of ideal |
| File size target | 100 MB–1 GB per part | avoids small-file blowup while keeping one writer's part file cheap to append |
| Compression | `zstd` level 3 | ratio at scan-friendly decode cost; gzip would be paid on every scan |
| Partitioning | by **ingest snapshot date**, not by `cik` or `fiscal_year` | partitioning by issuer explodes into thousands of tiny directories; restatements make fiscal-year partitions unstable |
| Immutability | each run writes new parts; no in-place update | readers never coordinate with the writer |

### L3 — DuckDB

Read-only views (`CREATE VIEW facts AS SELECT * FROM read_parquet('<dir>/*.parquet')`). One writer
process owns L2; readers open read-only. `memory_limit` should be set to 50–60% of RAM rather
than the 80% default, because some operators bypass the buffer manager; spilling goes to a
`temp_directory` that must be sized. The 2.0 line added page-index pruning and `COPY … ORDER_BY`,
both relevant to this layout and both version-pinned.

### L4 — export gate

Exports run against L3 but are filtered by `rights_class` and refused when a cited source is not
redistributable. A columnar mirror makes leakage *easier* (one `COPY … TO` and a whole dataset
leaves), so the gate belongs in the export path, not in the query layer.

## 3. Write protocol and interrupted-write recovery

1. Acquire bytes, verify hash and bounds, write to `*.tmp`, `fsync`, rename.
2. Append kernel rows in one SQLite transaction (idempotent by `content_hash`).
3. Build mirror parts in a new snapshot directory, each written as `part-*.parquet.tmp` and
   renamed on success.
4. Write the snapshot manifest **last**. The manifest is the commit point: a directory without a
   manifest is invisible to queries.

Measured behaviour at this commit (see §6): a truncated Parquet file is **refused**
(`InvalidInputException`) rather than silently returning partial rows, and a leftover
`part-*.parquet.tmp` is not matched by the reader glob, so a crash mid-write cannot corrupt a
published snapshot.

## 4. Incremental updates

* **New facts:** new snapshot directory; no rewrite of prior parts.
* **Restatements:** new evidence rows with `supersedes`; the mirror carries both, and queries use
  the same window/latest-revision rule as the kernel — the mirror never picks a winner itself.
* **Corrections to a published snapshot:** written as a new snapshot that references the
  superseded one; the old snapshot stays readable for replay.
* **Compaction:** optional merge of small parts, producing a *new* snapshot id; never an in-place
  rewrite. Retain the pre-compaction set until the new snapshot's hashes are verified.

## 5. Rights-aware acquisition

| Source family | Rights posture | What may be stored | What may be redistributed |
| --- | --- | --- | --- |
| SEC EDGAR JSON APIs (`companyfacts`, `submissions`) | factual data from public filings; registrant documents are not US-government works, so "public domain" is the wrong label | derived facts + accession identifiers + hashes | conditional: the open-data registry classifies `sec.companyfacts` as `redistributable_conditions`, not unrestricted |
| SEC bulk data sets (Financial Statement, Notes, 13F, N-PORT, N-CEN, insider) | as-filed extracts; SEC warns of extraction errors | registered, hashed, validated structurally | conditional, same as above |
| GLEIF LEI golden copy | CC0 1.0 | full records | yes |
| EIA-930, NOAA GHCN | US government works, public domain | observations + hashes | yes |
| FRED/ALFRED, vendor market data | restricted; ALFRED vintages are the only defensible way to reconstruct availability | local cache only | no |
| FinanceBench | CC BY-NC 4.0 sample; full set licensed | evaluation output only, outside the repository | sample: non-commercial with attribution; full set: no |

Availability for public APIs is the **retrieval instant** unless the source publishes vintages
(ALFRED). Atlas already refuses to invent a 2023 vintage for a 2026 archive download; that rule
must survive into the mirror, which is why `observed_at` and `availability_time` are separate
mirrored columns.

## 6. Measured results (executed at this commit)

`experiments/phase11_columnar_probe.py`; database from `scripts/build_phase9_db.py`
(34,086,912 bytes, 26,440 evidence rows, 20 issuers); DuckDB 1.5.6, PyArrow 26.0.1, SQLite 3.45.1,
Python 3.12.3, Linux.

| Query | SQLite warm median | Parquet + DuckDB warm median | Result |
| --- | ---: | ---: | --- |
| `point_asof` — one issuer's facts available at a cutoff | 1.862 ms | 1.497 ms | parity (1.24× DuckDB) |
| `series` — one concept's ordered history | 0.989 ms | 2.412 ms | **SQLite wins 2.4×** |
| `latest_revision` — window over one concept | 8.597 ms | 8.007 ms | parity |
| `scan_aggregate` — group by concept, all facts | 13.432 ms | 3.425 ms | **DuckDB wins 3.9×** |

Cold latency (new process, includes import): 433–459 ms for both. Cold self-RSS: 232.9 MB for
both — the measurement cannot attribute memory to an engine, because interpreter plus
pyarrow/duckdb imports dominate. **No memory claim is made.**

| Storage / write | Value |
| --- | --- |
| SQLite database | 34,086,912 bytes (holds filings, raw docs, market and research tables too) |
| Parquet mirror (evidence only) | 1,673,172 bytes, 1 row group, zstd |
| Mirror write throughput | ~508,000 rows/s (26,440 rows in 0.0515 s) |
| One appended revision, SQLite | 3.38 ms, file size unchanged at page granularity |
| One appended revision, naive Parquet rewrite | 0.0605 s to rewrite all 26,441 rows |
| Truncated Parquet read | refused (`InvalidInputException`) |
| Temp part file present | ignored; 26,440 rows read from committed parts |

Interpretation, stated conservatively:

1. **Do not replace the kernel.** Bounded lookups are as fast or faster in SQLite, and it holds
   the transactional guarantees.
2. **Serve analytic scans from the mirror.** The full-scan aggregation is ~4× faster and the
   gap widens with rows per query-thread, not with table size alone.
3. **Append, never rewrite.** Rewriting the mirror per revision is O(n) per row; the snapshot
   directory design makes an append O(1) in parts and still exact.
4. **This is not a scale test.** 26,440 rows locate a crossover on this corpus only. A credible
   market-scale claim needs ≥10⁷ synthetic fact rows and ≥10⁸ bar rows, measured on the same
   hardware, before any capacity statement.

## 7. What to build, in order

| Step | Deliverable | Acceptance |
| --- | --- | --- |
| 1 | `atlas.mirror` builder: L1 → L2 snapshot with manifest, `evidence_id`/`content_hash` retained | rebuild from a clean kernel reproduces identical Parquet bytes for the same snapshot |
| 2 | Differential query harness | 100% agreement on sampled point-in-time selections and on every aggregate vs SQLite |
| 3 | Snapshot registry and replay | a query pinned to a snapshot id returns that snapshot's rows after later ingests |
| 4 | Rights-filtered export | export refuses a snapshot containing a non-redistributable source; refusal names the source |
| 5 | Scale benchmark | ≥10⁷ fact rows: cold/warm p50/p95, bytes, peak RSS per process, build throughput, crash-recovery drill |
| 6 | Compaction | merged snapshot verifies hashes against its predecessors and deletes nothing before verification |

Step 5 is the gate for any performance statement in public documentation.
