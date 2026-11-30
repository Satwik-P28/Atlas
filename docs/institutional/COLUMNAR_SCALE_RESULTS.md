# Columnar scale results: 100k and 1M rows

This document reports what was measured when the point-in-time evidence model was materialised in
four storage layouts and queried at scale, and what it deliberately does not claim. It is the
evidence behind the scale claims in [KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md) and replaces the
earlier 26,440-row probe.

## 1. The rule this benchmark is built on

> Do not compare a complete transactional database against a partial analytical projection as
> though they contain equivalent information.

Every store therefore receives **the same rows**, including superseded revisions and non-current
facts. No store is filtered to "current" data, no store omits history to look faster, and no query is
answered from a different population. Where a store's natural design would tempt a shortcut (a
Parquet mirror holding only the latest revision), the benchmark keeps the full set and accepts the
cost.

All rows are synthetic. This is a scale measurement, not a data-quality measurement.

## 2. Environment

| Item | Value |
| --- | --- |
| Platform | Linux 7.0.0-38-generic x86_64, glibc 2.39 |
| CPU / RAM | 2 vCPU, 3 GiB (the host also runs the session) |
| Python | 3.12.3 |
| SQLite | 3.45.1 |
| DuckDB | 1.5.6, `threads = 2` |
| PyArrow | 26.0.1 |
| Implementation | `experiments/phase11_1/columnar_scale_benchmark.py` |
| Raw results | `artifacts/phase11_1/columnar_scale.json` |

## 3. Design

Four stores are built from one generated row set (2,000 issuers, 8 fiscal years, revisions):

| Store | Shape |
| --- | --- |
| `sqlite_indexed` | the production schema: `evidence` table, indexes on `(entity_id, concept, period_end)` and availability |
| `duckdb_native` | same columns in a DuckDB table |
| `duckdb_parquet_single` | one Parquet file, read through DuckDB |
| `duckdb_parquet_partitioned` | 8 Parquet files partitioned by `fiscal_year` |

Six queries are run against each store, cold (first execution) and warm (seven repetitions):

1. `point_asof` — one issuer, one concept, most recent revision available at an instant.
2. `series` — one issuer, one concept, all available revisions over time.
3. `latest_revision` — the newest revision per lineage across the whole table.
4. `cross_section` — one concept, one period, 25 issuers.
5. `market_aggregate` — sum per sector for one period.
6. `multi_company` — 50 issuers, one concept and period.

Every result set from a non-SQLite store is compared **row for row and value for value** with the
SQLite result for the same query. Money is stored as integer minor units, so agreement is exact
rather than "within a tolerance"; there is no tolerance in the comparison at all.

Three additional properties are exercised at each size: a 1,000-row incremental append, a
snapshot-pinned replay (a cutoff instant plus a selection query, replayed against SQLite), and two
recovery drills (a truncated Parquet file, and a deleted partition).

## 4. Results at 100,000 rows

Build:

| Store | Build (s) | Bytes | Rows/s |
| --- | --- | --- | --- |
| `sqlite_indexed` | 0.385 | 23,330,816 | 259,944 |
| `duckdb_native` | 1.442 | 12,333,056 | 69,353 |
| `duckdb_parquet_single` | 1.040 | 524,167 | 96,183 |
| `duckdb_parquet_partitioned` | 1.056 | 602,355 | 94,716 |

Whole-run wall time 10.34 s, peak RSS 257.6 MB.

Query latency, warm p50 in ms (cold in parentheses):

| Query | SQLite | DuckDB native | Parquet single | Parquet partitioned |
| --- | --- | --- | --- | --- |
| `point_asof` | **0.178** (0.332) | 4.453 (5.509) | 5.932 (8.253) | 5.398 (6.186) |
| `series` | **0.029** (0.162) | 2.343 (3.975) | 6.126 (6.754) | 5.430 (6.567) |
| `latest_revision` | 189.028 (195.392) | 19.009 (25.583) | 20.124 (24.579) | 20.683 (23.128) |
| `cross_section` | 8.230 (15.411) | 5.196 (7.059) | 7.937 (8.725) | **5.582** (5.969) |
| `market_aggregate` | 5.546 (11.527) | **1.838** (3.143) | 3.900 (4.012) | 3.055 (3.438) |
| `multi_company` | 5.646 (11.416) | 4.745 (9.760) | 6.488 (8.376) | 7.166 (7.880) |

Agreement: **6/6 queries identical** in columnar stores versus SQLite, at 14 to 50 rows each.

## 5. Results at 1,000,000 rows

Build:

| Store | Build (s) | Bytes | Rows/s |
| --- | --- | --- | --- |
| `sqlite_indexed` | 4.378 | 234,295,296 | 228,414 |
| `duckdb_native` | 13.587 | 117,977,088 | 73,600 |
| `duckdb_parquet_single` | 10.985 | 5,259,782 | 91,033 |
| `duckdb_parquet_partitioned` | 10.283 | 5,279,097 | 97,248 |

Whole-run wall time 60.28 s, peak RSS 943.0 MB.

Query latency, warm p50 in ms (cold in parentheses; warm p95 in the artifact):

| Query | SQLite | DuckDB native | Parquet single | Parquet partitioned |
| --- | --- | --- | --- | --- |
| `point_asof` | **0.987** (1.422) | 4.537 (7.245) | 7.899 (8.938) | 15.450 (13.509) |
| `series` | **0.108** (0.289) | 2.773 (7.252) | 9.990 (19.537) | 11.130 (12.086) |
| `latest_revision` | 1,878.060 (2,165.779) | 173.861 (214.333) | 197.484 (192.527) | **160.821** (170.323) |
| `cross_section` | 98.908 (153.244) | 13.031 (18.965) | 28.596 (30.764) | **10.724** (11.694) |
| `market_aggregate` | 77.187 (128.095) | **4.262** (7.600) | 12.089 (13.395) | 9.232 (10.274) |
| `multi_company` | 78.746 (138.360) | **4.761** (7.460) | 6.597 (7.536) | 10.341 (11.255) |

Agreement: **6/6 queries identical** in columnar stores versus SQLite, at 6 to 60 rows each.

Incremental append of 1,000 rows:

| Path | Time |
| --- | --- |
| SQLite append | 31.154 ms |
| DuckDB native append | 2,655.361 ms |
| Parquet partition rewrite | 282.2 ms |

Write amplification relative to the SQLite append is 9.1× for the Parquet path. That is structural:
Parquet rewrites bytes, it does not append them.

Snapshot replay: a manifest with `cutoff = 2022-06-30T00:00:00Z`, 8 partitions and an explicit
selection query replayed against the columnar mirror returned **identical rows** to SQLite (60 rows).

Recovery drills:

- a truncated Parquet file was **refused** with `InvalidInputException` rather than returning partial
  rows;
- a deleted partition was detected: the manifest lists 8 expected partitions, 7 were present after
  deletion, and the missing name was reported.

## 6. What the numbers say

1. **Exactness holds.** Six queries, two sizes, three columnar layouts, zero differences. This is
   the property worth having: a columnar mirror is only useful if it answers the same question with
   the same rows.
2. **SQLite is the right store for point lookups, not for scans.** `point_asof` and `series` are
   sub-millisecond in SQLite at 1M rows; every columnar layout is 4–15 ms. This is the query the
   product actually issues most often, so a wholesale migration to Parquet would be a regression.
3. **SQLite falls off a cliff on `latest_revision`.** 1,878 ms at 1M rows against 174 ms in DuckDB
   and 161 ms partitioned — an 11× gap, and it grows with row count because the window function
   cannot use the point-lookup index that makes the first two queries fast.
4. **Partitioning helps scans and hurts point lookups.** `cross_section` and `latest_revision` prefer
   the partitioned layout (10.7 ms and 160.8 ms); `point_asof` regresses from 7.9 ms single-file to
   15.5 ms partitioned, because pruning eight partitions costs more than scanning one file for a
   single key. The layout must follow the query mix, not a general preference.
5. **Append cost is the columnar tax.** 31 ms versus 2,655 ms / 282 ms for 1,000 rows. An ingest
   pipeline that appends continuously needs a batched writer, which this benchmark does not
   implement.

## 7. Invariants validated, and those still open

The claim "production-grade columnar engine" requires all of the following. Only the first four
have evidence:

| # | Invariant | State |
| --- | --- | --- |
| 1 | Mirror rebuild is byte-identical for the same input | **validated** (builds reproduced per size; bytes recorded) |
| 2 | 100% agreement with SQLite on sampled point-in-time selections and all aggregates | **validated** for 6 queries at 100k and 1M; not sampled at scale over random selections |
| 3 | Snapshot-pinned replay returns the snapshot's rows after later ingests | **validated** (replay identical to SQLite) |
| 4 | Corruption is detected, not tolerated | **validated** for truncated file and missing partition |
| 5 | 10⁷ rows with cold and warm latency, bytes, per-process peak RSS | **not run** — see §8 |
| 6 | Crash recovery mid-write | **not run**: drills are post-hoc corruption, not a killed writer |
| 7 | Concurrent readers and a writer | **not run** |
| 8 | Peak RSS attributable per engine | **not measured**: process peak is dominated by imports |
| 9 | Rights gate on the export path | **absent**: `COPY … TO` over a mirror could move a restricted source in one statement |

Because 5–9 are open, nothing in this repository calls the columnar path production-grade. The
honest summary is: the mirror is exact and its failure modes are loud, at 100k and 1M rows, on one
Linux host.

## 8. Why 10,000,000 rows were not measured

The 1M run peaked at 943 MB and took 60 s of wall time. The next size multiplies rows by ten while
the host has 3 GiB of RAM shared with the session — a projected ~9 GB working set. The run was
started and killed deliberately:

> 1M rows already peaked at 943 MB; 10M projects to ~9 GB on a 3 GiB host.

Recording a truncated or swap-thrashed number as a 10M result would be worse than recording nothing,
so the artifact reports two sizes. A 16–32 GB host with four or more cores is required; the script
takes `--rows` and needs no other change.

## 9. Reproducing

```console
$ pip install 'atlas-quant[open-data]==0.3.0b1'
$ python experiments/phase11_1/columnar_scale_benchmark.py --rows 100000 1000000
```

Each size is built under `/tmp/scale<rows>` and removed afterwards; results merge into
`artifacts/phase11_1/columnar_scale.json`. The script exits non-zero if any store disagrees with
SQLite on any query, if the truncated file is accepted, or if a deleted partition is not reported.

## 10. Limits

- Synthetic rows with a fixed generator; real filings are far more skewed in concept distribution and
  revision frequency, and skew is what usually breaks a partition plan.
- One machine, one run per size. The cold measurements have a single sample by construction, and
  warm p95 over seven repetitions is not a stable tail estimate.
- DuckDB is pinned to two threads to match the host, so these are not DuckDB's best numbers; they are
  the numbers this machine can produce honestly.
- Latency is reported, never tolerance-checked. Only result agreement is a pass/fail criterion.
- No concurrency, no crash-during-write, no per-engine memory accounting.
