# Historical data coverage (Phase 11.3, Stage 4)

What an acquisition run actually brings in, measured on 50 named issuers rather than projected from a
synthetic benchmark.

Evidence: `artifacts/phase11_3/historical_coverage.json`, produced by
`experiments/phase11_3/historical_coverage.py --issuers 50`.

## Measured

| Measure | Value |
| --- | ---: |
| Issuers acquired | **50** |
| Filings listed by SEC (all form types) | **648,019** |
| Annual reports (`10-K`, `20-F`, `40-F`) | **1,341** |
| Quarterly reports (`10-Q`) | **4,419** |
| Amendments (`…/A`) | **18,386** |
| Downloaded | 38.7 MB |
| Wall clock | 16.1 s |
| Throughput | 3.1 issuers/s |
| Failed acquisitions | **0** |

The population is the union of the issuers resolvable from the FinanceBench case file and the
Phase 11 XBRL corpus, sorted by name and truncated to 50; it is a real, named set of large U.S.
registrants, not a synthetic generator. Per-issuer detail (first and last annual period, form mix)
is in the artifact.

## Strategy comparison: per-company vs bulk

| | Per-company submissions API | Bulk Financial Statement Data Sets |
| --- | --- | --- |
| Unit | one issuer | one quarter, all issuers |
| Size | ~0.8 MB per issuer for full history | hundreds of MB per quarter |
| Freshness | on demand, one request | quarterly release, lagging |
| Incremental | re-read one index; new filings only | re-download the quarter |
| Rights | SEC public access terms | same |
| Used here | **yes** | **no — size, see below** |

The bulk archive is the better path for *initial* population of a warehouse and the worse path for
keeping it current. It was not downloaded: a single quarter is hundreds of megabytes against 5 GB of
scratch space on this host, and the per-company path already covers the issuers measured above. The
URLs are checked and recorded in the artifact so the comparison is reproducible rather than asserted.

## Incremental acquisition

`SecClient` caches by URL and replays cached bodies; `SubmissionsHistoryStore` upserts by accession
and reports coverage per issuer. Nothing in the run re-downloaded a document that was already cached,
which is why 50 issuers took 16 seconds and 38 MB rather than hundreds of MB per refresh. Failed
fetches are recorded with the issuer and the error, never skipped silently — the run reported zero.

## Coverage beyond filings

- **Reporting periods**: annual periods per issuer are recorded; the range spans decades for the
  older registrants.
- **Revision coverage**: amendments are counted separately (18,386 across the sample). A restatement
  is not inferred from an amendment's existence; it is established by comparing facts, as in
  `FINANCIAL_NORMALIZATION_AUDIT.md`.
- **Concept coverage** is *not* measured here. It requires a case-level concept evaluation, which is
  deliberately excluded from this release (see [known limitations](../KNOWN_LIMITATIONS.md)).

## What was not attempted

- **500 issuers.** Not run. At the measured rate it is roughly ten times this population and the
  binding cost is the company-facts download (not exercised here), which is an order of magnitude
  larger per issuer than the submissions index. Reporting it as "pending" rather than extrapolating
  is the only honest option; the entry point is `--issuers 500`.
- **Financial Statement and Notes Data Sets, institutional holdings (13F) and economic vintages.**
  Not implemented. They are separate schemas with separate rights questions, and none of them is
  needed for the questions measured in this phase.
- **A storage footprint estimate.** The cache size on this host is not a production figure.

## Distinction that matters

Filing counts are **SEC's own inventory**, not documents Atlas has parsed, validated or normalised.
Parsing coverage is measured separately (30 issuers in the Phase 11 corpus, 78 FinanceBench cases in
this phase) and is far lower. No number in this report should be read as "Atlas has ingested 648,019
filings".
