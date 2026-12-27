# ATL-GT-001 pilot cohort report, revision 0.4

Status: pipeline proof only. No new data, no spend, no human review, no gold, no
Atlas run. This report records the revision-0.4 rule on the same committed
snapshot. The revision-0.2 result keeps its own report and its own hash and is
not rewritten.

## What changed, and what did not

Revision 0.4 closes GT-R2-B1 to GT-R2-B8. The rule changed, so the cohort hash
changed. The item and refusal counts did not change: the same 88 items and 32
refusals come out of the same snapshot.

The changed bytes are the new provenance fields, the operand roles, the pool
and exclusion records, the acceptance-time cutoff and the compatible-context
vintage diagnostic. No fixture, manifest, seal or historical result file was
modified.

## What ran

`cohort_author.py` read committed snapshots only: 25 `companyfacts` files (5
full SEC copies plus 20 filtered `phase9/sec/*` copies), 25 `submissions` files,
seed `atl-gt-001-2026-12`, cutoff `2026-12-12`.

Five CIKs appear in both sets (AAPL, GOOGL, IBM, MSFT, WMT). The full copy wins.
That is **20 unique issuers**.

## Result

| Field | Value |
| --- | --- |
| Items | 88 |
| Refusals | 32 |
| Slots attempted | 120 (20 issuers x 6) |
| Issuers with at least one item | 16 |
| Class mix | 60 lookup, 12 ratio, 16 change |
| Per slot | S1 16, S2 16, S3 16, S4 12, S5 12, S6 16 |
| Item status | 88 provisional, 0 certified |
| Refusal reasons | `no_common_year` 24, `no_gross_profit_or_operating_income` 8 |

Every item records issuer, taxonomy, concept, accession, start, end, instant or
duration, unit, scope and dimensions. Scope is `unverified` because
`companyfacts` carries no dimension member, so no item can be certified from
the snapshot alone. Ratios and changes carry unit `percent`; lookups carry
`USD`. A margin or change states the role of each operand.

## Recruitment plan on this snapshot

The binding exclusion rule removes all 20 issuers from recruitment:

| Exclusion reason | Issuers |
| --- | --- |
| `phase9_snapshot` | 20 |
| `used_prior_cohort` | 11 |
| `financebench_issuer` | 8 |
| `financial_sic` | 3 |

The reasons overlap. All 20 discovered CIKs are accounted for exactly once:
0 eligible, 0 in any pool, 0 in the reserve, 20 excluded. The development,
validation and confirmation pools are therefore empty on this snapshot, and
the shortfall is reported: development 50, validation 28, confirmation 48. This
is a property of the fixtures, not a defect in the pool rule. Filling the pools
needs the validation fetch, which is not authorized.

## Determinism

    sha256 = 58dd9f2ac7113425fcaec14bc44961079a160261413061207aa7be30e56af56a

The cohort hashes every input file. A changed snapshot, seed or cutoff changes
the hash, and the test suite pins this value.

## Independent oracle

`cohort_oracle.py` imports nothing from the authoring code. It re-parses the
payload, recomputes every value with `Decimal`, and checks the question
template, the operand roles, the operand periods and the complete provenance.

| Result | Count |
| --- | --- |
| Items checked | 88 |
| Problems | 0 |
| Certified | 0 |
| Uncertified: no printed cell | 88 |
| Uncertified: scope unverified | 88 |
| Evidence manifest | missing |

So the 88 values are reproducible and self-consistent. They are **not** gold.
Two things are missing: a sealed printed cell and a verified consolidated
context. B3 is closed as a contract, not as data: a supplied printed value or a
supplied scope string no longer certifies anything, and a sealed extract is now
the only path to certification.

## What the snapshot cannot do

- No printed cells, no filing extract and no manifest, so certification cannot run.
- No dimensional context, so scope cannot be established from the payload.
- Every fixture issuer is inside an excluded set, so the three pools stay empty.
- Periods sit at 2024-2025 only. No item lands at or before 2020.
- Four issuers yield nothing: Caterpillar and Goldman Sachs have no year where net income and revenue share a filing; Chevron and Walmart report two different revenue concepts for every year, so the rule refuses rather than choosing one.

## Two disagreements that are not restatements

Pfizer 2023 revenue appears as 58,496,000,000 and 59,553,000,000; Johnson &
Johnson 2023 appears as 21,395,000,000 and 85,159,000,000. Under revision 0.4
these are a **vintage diagnostic**, not a refusal and not a finding. Each item
keeps its frozen accession and records the other values, and rows from a
different context are reported separately. Nothing here shows an accounting
error.

## What this does not establish

It does not establish that any answer is correct for the question asked. It
establishes that the pipeline is deterministic, that identity is complete, that
operand roles and periods are checked, that arithmetic uses one accession, that
replacement is bounded and disjoint, and that a separate implementation
reproduces every value. Independent semantic verification still needs the
sealed printed cells, the filing instance, the human review and the owner's
approval to fetch.
