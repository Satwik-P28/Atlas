# ATL-GT-001 pilot cohort report, revision 0.2

Status: pipeline proof only. No new data, no spend, no human review, no gold.

Revision 0.2 repairs GT-B1, GT-B3, GT-B4, GT-B5, GT-B6, GT-B7 and GT-B10 in the rule and the verifier. The pilot numbers changed because the rule did.

## What ran

`cohort_author.py` read committed snapshots only: 25 `companyfacts` files (5 full SEC copies plus 20 filtered `phase9/sec/*` copies), 25 `submissions` files, seed `atl-gt-001-2026-12`, cutoff `2026-12-12`.

Five CIKs appear in both sets (AAPL, GOOGL, IBM, MSFT, WMT). The full copy wins. That is **20 unique issuers**, not 4 plus 20 and not 24 (GT-B1).

## Result

| Field | Value |
| --- | --- |
| Items | 88 |
| Refusals | 32 |
| Slots attempted | 120 (20 issuers x 6) |
| Issuers with at least one item | 16 |
| Class mix | 60 lookup, 12 ratio, 16 change |
| Per slot | S1 16, S2 16, S3 16, S4 12, S5 12, S6 16 |
| Fiscal years covered | 2024, 2025 |
| Year strata | 16 at `>=2024`, 0 at `<=2020`, 0 at `2021-2023`, 4 with no year |
| Item status | 88 provisional, 0 certified |

Every item records issuer, taxonomy, concept, accession, start, end, instant or duration, unit, scope and dimensions. Scope is `unverified` because `companyfacts` carries no dimension member, so no item can be certified from the snapshot alone. Ratios and changes carry unit `percent`; lookups carry `USD`.

A quarterly and an annual fact can share an end date, and this snapshot has one (Apple FY2018 Q4 labelled `fp: FY`). The rule now requires a 330-400 day duration, so only annual facts can pass.

## Determinism

Two clean processes wrote identical bytes:

    sha256 = 5c195ae76d51f7d8f9b07f2267c0ece9291ddf1e33e26cf5dc73615d348230ed

The cohort hashes every input file. A changed snapshot, seed or cutoff changes the hash, and the test suite pins this value.

## Independent oracle

`cohort_oracle.py` imports nothing from the authoring code. It re-parses the payload and recomputes every value with `Decimal`.

| Result | Count |
| --- | --- |
| Items checked | 88 |
| Problems (missing fact, identity, value, arithmetic, printed, cutoff) | 0 |
| Certified | 0 |
| Uncertified: no printed cell | 88 |
| Uncertified: scope unverified | 88 |

So the 88 values are reproducible and self-consistent. They are **not** gold. Two things are missing: a bound printed cell, and a known consolidated scope.

## What the snapshot cannot do

- No printed cells. Producer and verifier both read XBRL only.
- No dimensional context, so scope cannot be established.
- 11 of 20 issuers are already used by a prior cohort; the exclusion rule removes them.
- Periods sit at 2024-2025 only. No item lands at or before 2020.
- Four issuers yield nothing: Caterpillar and Goldman Sachs have no year where net income and revenue share a filing; Chevron and Walmart report two different revenue concepts for every year, so the rule refuses rather than choosing one.

## Two disagreements that are not restatements

Pfizer 2023 revenue appears as 58,496,000,000 and 59,553,000,000; Johnson & Johnson 2023 appears as 21,395,000,000 and 85,159,000,000. Under revision 0.2 these are a **vintage diagnostic**, not a refusal and not a finding. Each item keeps its frozen accession and records the other values. Nothing here shows an accounting error.

## What this does not establish

It does not establish that any answer is correct for the question asked. It establishes that the pipeline is deterministic, that identity is recorded, that arithmetic uses one accession, and that a separate implementation reproduces every value. Independent semantic verification still needs the printed cells, the filing instance and the human review.
