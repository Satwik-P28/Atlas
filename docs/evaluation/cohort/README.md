# Cohort authoring

Frozen rule for the ATL-GT-001 evaluation cohorts. It reads committed fixtures only.

## Run

    python docs/evaluation/cohort/cohort_author.py author --out /tmp/pilot.json
    python docs/evaluation/cohort/cohort_author.py author --exclude-used --out /tmp/eligible.json
    python docs/evaluation/cohort/cohort_author.py verify --cohort /tmp/pilot.json
    python -m pytest docs/evaluation/cohort/test_cohort_author.py -q

`author` prints the item count and the SHA-256 of the output. `verify` re-derives every item and exits non-zero on any disagreement.

## The rule, in order

1. Discover issuers from `fixtures/sec*/companyfacts_CIK*.json` (full) and `fixtures/phase9/sec/*/companyfacts.json` (filtered). A full snapshot wins a duplicate CIK.
2. Drop issuers used by the answer-semantics development or v1 cohort when `exclude_used` is true.
3. Rank issuers by `sha256("atl-gt-001-2026-12"|cik)`, ascending.
4. Choose the latest fiscal year where revenue, net income and total assets all pass the two-accession check. A failing year is skipped; it is never repaired.
5. Fill six slots: revenue, net income, total assets, gross profit else operating income, one margin, one revenue change.
6. Refuse any slot the checks cannot support, with a fixed reason code.

A fact passes only when two or more 10-K accessions report the same value for the same tag and period end, in USD, with form `10-K` and period `FY`. One accession is not enough. Two distinct values is a restatement conflict and a refusal.

Tie-breaks: revenue tags in the order `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `SalesRevenueNet`; if two of those carry different checked values for the same year the slot is refused as `tag_ambiguity`. Percentages are rounded half up to two decimals.

## Determinism contract

The same inputs and the same seed give byte-identical output. The output records the SHA-256 of every input file, uses sorted keys and compact separators, and contains no timestamp, no absolute path and no locale-dependent formatting.

The pilot hash is frozen in the test suite:

    18e98cd8f681db8606f4cd499235abc180c3ff6468390d9b6677dfcffb9c8a9c

A change to the seed, the rule or a snapshot breaks that test on purpose.

## What it does not prove

- It does not prove a printed cell agrees with XBRL. These snapshots carry XBRL only; every item records `printed: unavailable`.
- It does not make an item human-verified.
- It does not acquire, download or add data.

The pilot result is in `../ATL-GT-001-PILOT-REPORT.md`; the refusals are in `../ATL-GT-001-PILOT-REFUSALS.md`; the 168-item specification is in `../ATL-GT-001-VALIDATION-COHORT.md`.
