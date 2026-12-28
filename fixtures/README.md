# Fixtures and their provenance

Everything under `fixtures/` is either **archived real data** or **explicitly synthesised**
data. Nothing here is a hand-typed approximation of a real company's numbers, and nothing
synthetic is ever presented as observed.

## Real SEC data (public domain)

Retrieved from `data.sec.gov` on **2026-11-04** with
`User-Agent: AtlasQuant/0.1 hardening@example.com`, in accordance with SEC fair-access
policy (≤10 requests/second). The exact URL, byte size and SHA-256 of every retrieved
document are recorded in [`sec_multi_manifest.json`](sec_multi_manifest.json).

| Directory | Issuer | CIK | Filings stored | XBRL elements | Why this issuer |
|---|---|---|---|---|---|
| `sec/` | Apple Inc. | 0000320193 | 2,272 (1,001 recent + 1,271 archive) | 505 | large accelerated filer, long history, one class |
| `sec_msft/` | Microsoft Corp. | 0000789019 | 4,539 (1,002 + 2,005 + 1,532) | 578 | software, June fiscal year end |
| `sec_wmt/` | Walmart Inc. | 0000104169 | 4,440 (1,004 + 2,000 + 1,436) | 494 | retail, **January** fiscal year end |
| `sec_googl/` | Alphabet Inc. | 0001652044 | 2,726 (1,000 + 1,726) | 564 | **multi-class** issuer (GOOGL/GOOG/…) |

Each directory contains:

```
submissions_CIK<10 digits>.json       # filings.recent + issuer metadata
companyfacts_CIK<10 digits>.json      # every XBRL fact the registrant has reported
history/CIK…-submissions-00N.json     # the filings.files archives, verbatim
```

The history archives are kept verbatim because their layout differs from
`filings.recent`: the live files are a flat map of **parallel arrays at the top level**,
with no `filings` wrapper. `tests/test_history.py` asserts that layout against all four
issuers, so a parser that only understands `recent` cannot silently ingest nothing.

## Synthetic data (clearly labelled)

| Directory | Contents | Purpose |
|---|---|---|
| `sec_restatement/` | CIK 0001999999, "Atlas Synthetic Restatement Corp": one 10-Q and one 10-Q/A restating revenue 100M → 90M; an EUR-denominated observation; a shares-denominated observation under a monetary concept | exercise amendments, supersession, currency separation and unit-kind rejection deterministically |
| `market/aapl_split_bars.csv` | 8 daily bars around a 4:1 split; prices, volumes and dates are illustrative | split adjustment and total-return mathematics (hand-checked: 499.23/4 = 124.8075; (110+5)/100 = 1.15) |

The synthetic issuer's CIK is intentionally outside the real CIK space used by these
fixtures. Its values are round numbers so that an accidental real-world interpretation is
obvious.

## Regenerating

The real payloads are immutable archives; re-downloading is only necessary to extend the
set. Use a contact User-Agent, respect the rate limit, and update
`sec_multi_manifest.json` with the new hash. The synthetic fixtures are static,
hand-authored JSON (no generator script), with every value and its purpose documented in
the table above so their construction can be audited by reading them.

## What is not here

* No licensed market prices, ISINs, FIGIs or CUSIPs. Redistribution and licensing are not
  ours to grant.
* No XBRL instance documents (`.xml`) or Financial Report (`R`) files. Reconciliation
  therefore compares against `companyfacts`, which is SEC's own derived view. See
  `docs/VALIDATION.md` §Limits.
* No pre-1994 filings (EDGAR's submissions API does not provide them).

## Market fixtures (Phase 9.2.2)

`fixtures/market/` now contains **only project-authored synthetic data**. The Nasdaq
quote-history CSVs and the archived Alpha Vantage demo responses were removed because their
terms did not permit redistribution in a repository; a private repository is not a licence.
Their bytes remain in Git history, and no published history was rewritten.

| File | Purpose |
|---|---|
| `synthetic_prices.csv` | 10 deterministic daily bars for the fictional issuer `ATLS` |
| `synthetic_daily_bars.json` | the same values in a vendor-shaped payload, labelled synthetic |
| `synthetic_splits.json`, `synthetic_dividends.json` | generated corporate actions for the adjustment path |
| `synthetic_import_edge_cases.csv` | 12 hand-written rows for the CSV importer: duplicates, blanks, invalid dates and numbers, and scale problems (see below) |
| `manifest.json` | declares `synthetic: true`, `contains_vendor_data: false`, public-domain terms |
| `synthetic_manifest.json` | SHA-256 of every tracked market fixture |

`synthetic_import_edge_cases.csv` holds one case per line. Line numbers count the header as
line 1, which is how the importer reports them. The lines marked "skipped" never become bars.

| Line | Case | Result |
|---|---|---|
| 2 | normal bar | imported |
| 3 | same session as line 2, other prices | skipped, `duplicate_row_in_source` |
| 4 | same session again, written `12/02/2024` | skipped, `duplicate_row_in_source` |
| 5 | blank open | skipped, `missing_ohlc` |
| 6 | blank date | skipped, no issue recorded (known gap) |
| 7 | impossible date, `2024-02-30` | skipped, `unparsable_timestamp` |
| 8 | close is `n/a` | skipped, `unparsable_number` and `missing_ohlc` |
| 9 | thousands separators, `"1,000.50"` | imported as 1000.5 |
| 10 | decimal comma, `"100,50"` | imported as 10050, 100 times too large (known limitation) |
| 11 | prices in cents | imported as written, 100 times too large (known limitation) |
| 12 | blank volume | imported, volume unknown |
| 13 | normal bar | imported |

`tests/test_market_csv_edge_cases.py` checks each line.

A user who holds a licensed feed imports their own file with
`python scripts/import_phase9_2_prices.py --csv ... --ticker ... --licence ...`; Atlas never
fetches it, never guesses its terms, and never exports it unless redistribution was granted.
