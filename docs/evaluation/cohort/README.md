# Cohort authoring, revision 0.2

Frozen rule for the ATL-GT-001 cohorts. It reads committed fixtures only.

## Run

    python docs/evaluation/cohort/cohort_author.py --out /tmp/pilot.json
    python docs/evaluation/cohort/cohort_author.py --exclude-used --out /tmp/eligible.json
    python docs/evaluation/cohort/cohort_oracle.py --cohort /tmp/pilot.json
    python -m pytest docs/evaluation/cohort docs/evaluation/mechanical_check -q

`cohort_author` prints the item count and the SHA-256 of the output. `cohort_oracle` re-derives every item, reports problems and certification, and exits non-zero on any problem.

## The rule

1. Discover issuers from `fixtures/sec*/companyfacts_CIK*.json` (full) and `fixtures/phase9/sec/*/companyfacts.json` (filtered). A full copy wins a duplicate CIK.
2. Drop issuers used by the answer-semantics development or v1 cohort when `--exclude-used` is given.
3. Rank by `sha256(seed|cik)`, seed `atl-gt-001-2026-12`.
4. Choose the latest fiscal year where revenue, net income and total assets all pass **in one frozen 10-K accession accepted on or before the cutoff** `2026-12-12`.
5. Fill six slots: revenue, net income, total assets, gross profit else operating income, one margin, one revenue change.
6. Refuse any slot the checks cannot support, with a fixed code.

A fact must carry issuer, taxonomy, concept, accession, start, end, instant/duration, unit and scope. A duration must run 330-400 days. A non-USD fact refuses. Two same-accession values that differ refuse. Two revenue concepts that differ refuse. Percentages carry unit `percent` and round half away from zero; zero and negative denominators refuse.

Operands of a margin or change must share one accession. A vintage that disagrees is preserved as a diagnostic, not refused and not called a restatement.

## The two files

- `cohort_author.py` builds the cohort. It imports `cohort_rules.py` and `cohort_sources.py`.
- `cohort_oracle.py` verifies it and imports none of them. It uses `Decimal`, its own parser and its own duration check, so one defect cannot hide in both.

## What the pilot proves

88 items over 16 issuers, deterministic, hash `5c195ae76d51f7d8f9b07f2267c0ece9291ddf1e33e26cf5dc73615d348230ed`. The oracle re-derives all 88 with 0 problems and certifies 0.

## What it does not prove

- That a selected figure answers the question asked, when the concept is ambiguous.
- That the fact is consolidated. Scope is `unverified`; the snapshot has no dimensional context.
- That a printed cell agrees with XBRL. The snapshot has no printed cells, so every item is `provisional`.
- That any item is human-verified.
