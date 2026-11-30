# Columnar integrity report (Phase 11.2)

The columnar store (`atlas.open_data.columnar`) turns an SEC company-facts archive into partitioned
Parquet with a pinned manifest. Phase 11.1 measured its scale and left one gap: a row could not be
traced back to the evidence record it came from. This phase closes that gap and tests the invariants
an analyst would be relying on.

**12 of 12 executed checks pass; 1 check was not executed and is reported as such.**

Evidence: `experiments/phase11_2/columnar_integrity.py` → `artifacts/phase11_2/columnar_integrity.json`,
on a synthetic five-company archive (60 observations, 2,195 bytes) written through the public
`build_from_archive` path.

## The change

`evidence_id` is now the first column of the projection. It is not a new identifier: it is the id the
evidence kernel already assigns, so the same fact has the same id in the transactional store and in
Parquet, and the two can be joined. The original element name is kept beside the canonical key in
`source_concept`, so a row never loses which us-gaap tag it came from.

## Invariants and results

| Invariant | Result |
| --- | --- |
| `evidence_identifier_uniqueness` | 60 rows, 60 distinct ids, 60 source observations |
| `evidence_identifier_preservation` | 0 source observations missing, 0 invented |
| `numeric_precision_parity` | 0 of 60 values differ from the source exactly; 0 source values have no row |
| `source_taxonomy_identifier_preserved` | every row carries its original element name |
| `point_in_time_selection_agreement` | cutoff 2025-06-30: 45 selected in SQL, 45 in Python from the source records |
| `snapshot_pinned_replay` | 5 members replayed and hash-verified |
| `atomic_manifest_publication` | 5 files bound by SHA-256; no temporary manifest left behind |
| `truncated_manifest_is_refused` | a half-written manifest raises instead of being read as a shorter one |
| `interrupted_write_detection` | the detector names the missing partition; the engine silently reads 48 of 60 rows |
| `corrupted_partition_detection` | one flipped byte is caught by the manifest hash |
| `concurrent_readers` | 4 concurrent readers each returned 60 rows |
| `rights_aware_export` | publish allowed for `permissive`, `public_domain`, `redistributable_conditions`; blocked for missing redistribution, stale review, no commercial use, and `restricted` |
| `ten_million_row_run` | **not executed** (see below) |

The `interrupted_write_detection` row records a property of the engine worth stating plainly:
DuckDB's `read_parquet` over a glob **does not fail** when a partition is missing; it reads fewer
files and returns a smaller, plausible-looking answer. The detector has to compare the manifest
against the directory, and that is what the check does.

`rights_aware_export` is not a formality. It exercises `atlas.open_data.rights.evaluate` for every
rights class plus an unknown one, and four fail-closed variants. A package is permitted only when the
class allows distribution **and** the registry asserts redistribution, commercial use, a review
within 365 days, and cleared third-party exclusions. Every one of those must be removed
individually to be sure the gate is not passing for the wrong reason.

## Range tests

New in `tests/test_open_data_columnar.py` and `tests/test_columnar_evidence_identity.py` (4 tests):
the id is a declared column, unique per row, equal to the kernel's id for the same fact, and the
source tag survives next to the canonical key.

## The ten-million-row invariant

Not executed here, and **no result is extrapolated**. Phase 11.1 measured approximately 943 MB of
resident memory at 1M rows, which projects to roughly 9 GB at 10M; this host has 3 GiB and 2 vCPU.
The reproducible entry point is:

```bash
python experiments/phase11_1/columnar_scale_benchmark.py --rows 10000000
```

Running that on a machine with at least 16 GiB is the only way to make a claim about 10M rows. The
harness marks the check `not_executed` rather than `pass`, and the summary counts it separately
(12/12 executed, 1 not executed) so that a reader cannot mistake a skip for a result.

## Limits

- The archive is synthetic: five invented companies with three concepts each. It exercises the
  plumbing — partitioning, manifest hashing, selection, rights — not the variety of real filer data.
- Concurrency is four readers in one process; it is not a multi-writer test.
- Point-in-time selection is compared against the source records, not against a filing-by-filing
  as-filed reconstruction.
- The projection is a *derived* dataset: `numeric_precision_parity` proves the values survive the
  round trip unchanged, not that the source values are correct.
