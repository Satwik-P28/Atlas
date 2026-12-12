# Cohort authoring, revision 0.4

Frozen rule for the ATL-GT-001 cohorts. It reads committed fixtures only. No
filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.4 closes the eight bounded offline findings GT-R2-B1 to GT-R2-B8.
The revision-0.2 pilot result is a historical result and is not rewritten: it
stays in [`../ATL-GT-001-PILOT-REPORT.md`](../ATL-GT-001-PILOT-REPORT.md) with
its own hash. The revision-0.4 output is recorded in
[`../ATL-GT-001-PILOT-REPORT-0.4.md`](../ATL-GT-001-PILOT-REPORT-0.4.md).

## Run

    python docs/evaluation/cohort/cohort_author.py --out /tmp/pilot.json
    python docs/evaluation/cohort/cohort_author.py --exclude-used --out /tmp/eligible.json
    python docs/evaluation/cohort/cohort_author.py --recruit --out /tmp/recruited.json
    python docs/evaluation/cohort/cohort_oracle.py --cohort /tmp/pilot.json
    python -m pytest docs/evaluation/cohort docs/evaluation/mechanical_check docs/evaluation/stats -q

`cohort_author` prints the item count and the SHA-256 of the output.
`cohort_oracle` re-derives every item, reports problems and certification, and
exits non-zero on any problem.

## The rule

1. Discover issuers from `fixtures/sec*/companyfacts_CIK*.json` (full) and `fixtures/phase9/sec/*/companyfacts.json` (filtered). A full copy wins a duplicate CIK.
2. Record one exclusion reason list for every discovered CIK: `used_prior_cohort`, `phase9_snapshot`, `financebench_issuer`, `financial_sic`, or `sic_unavailable`. The lists are complete: a CIK is in exactly one pool, in the reserve, or excluded with at least one code.
3. Rank every issuer by `sha256(seed|cik)`, seed `atl-gt-001-2026-12`, and cut one ranking into three disjoint blocks: development 50, validation 28, confirmation 48. The rest form the reserve, in rank order.
4. Choose the latest fiscal year where revenue, net income and total assets all pass **in one frozen 10-K accession accepted on or before the cutoff** `2026-12-12`. `acceptanceDateTime` decides the cutoff; `filed` is only a fallback.
5. Fill six slots: revenue, net income, total assets, gross profit else operating income, one margin, one revenue change.
6. Refuse any slot the checks cannot support, with a fixed code. An issuer that cannot fill all six is removed whole and the next reserve issuer in rank order takes its place; at most three reserve issuers are tried per removed member, so replacement is bounded and recorded.

A fact is identified by issuer, taxonomy, concept, accession, start, end,
instant, unit and scope. Two records with the same value but a different
period, unit or taxonomy refuse as `conflicting_identity`; the first record is
never picked. A duration must run 330-400 days. A non-USD fact refuses. Two
same-accession values that differ refuse. Two revenue concepts that differ
refuse. Percentages carry unit `percent` and round half away from zero; a zero
or negative denominator refuses, and a negative numerator is valid. The margin
or change operands share one accession and each carries its role: `numerator`
and `denominator`, or `current` and `prior`.

A vintage that disagrees is preserved as a diagnostic, not refused and not
called a restatement. Only rows with the same taxonomy, start, end, instant and
unit are compared; a row from another context is reported as incompatible and
never enters the agreement test.

## The evidence contract (reason nothing is certified)

A printed cell is not a field an item may assert. The oracle accepts a cell
only through a committed filing extract and a committed manifest:

- the manifest `docs/evaluation/cohort/evidence_manifest.json` maps a source
  path to a SHA-256 digest, and is committed before the run;
- the extract is a tab-separated file with `SCHEMA`, `ACCESSION`, `CONTEXT` and
  `CELL` records, and the oracle parses it itself;
- the accession must match, the context must be the item's period with
  `dimensions` `none`, the cell must exist exactly once at the named page,
  table, row and column, the scale must be the extract's scale, and the printed
  amount times that scale must equal the derived XBRL value;
- the file bytes must match the sealed digest. A supplied `scope` string or a
  supplied `printed_value` string is never used.

No manifest and no extract are committed, because no filing fetch is
authorized. The pilot therefore reports `printed_missing`, `scope_unverified`
and `evidence_manifest` `missing`, and certifies 0 of 88 items.

## The four files

- `cohort_author.py` builds the cohort. It imports `cohort_rules.py` and `cohort_sources.py`.
- `cohort_sources.py` discovers issuers, applies the complete exclusion map and cuts the disjoint pools.
- `cohort_oracle.py` verifies it and imports none of the authoring files. It uses `Decimal`, its own parser, its own duration check and its own question templates, so one defect cannot hide in both.
- `cohort_evidence.py` holds the only certification path: the sealed extract, the manifest and the printed-amount check. It trusts no item assertion either.

## Findings closed in revision 0.4

| Finding | Repair | Where |
| --- | --- | --- |
| GT-R2-B1 | complete fact identity, no first-record pick | `cohort_rules.check_fact`, `cohort_oracle._locate`; `test_two_rows_with_equal_values_but_different_periods_refuse`, `test_identity_ambiguity_is_a_problem_not_a_first_record_pick` |
| GT-R2-B2 | negative numerator allowed; denominator and unit rules checked independently | `cohort_author.itemise_issuer`, `cohort_oracle._percent` and `verify`; `test_a_negative_numerator_is_a_valid_margin`, `test_zero_and_negative_denominators_refuse_with_a_negative_numerator`, `test_units_and_denominator_are_checked_independently` |
| GT-R2-B3 | certification needs a sealed, hash-checked extract; supplied printed value and scope are ignored | `cohort_oracle._read_extract`, `_verify_evidence`, `_scope_from_extract`; seven evidence tests from `test_a_scope_assertion_alone_never_certifies` to `test_a_missing_cell_is_caught` |
| GT-R2-B4 | question semantics, operand roles, periods and complete provenance verified | `cohort_oracle._expected_question` and the operand block of `verify`; `test_a_question_that_does_not_match_the_slot_is_caught`, `test_swapped_operand_roles_are_caught`, `test_a_ratio_operand_outside_the_item_period_is_caught`, `test_incomplete_operand_provenance_is_caught` |
| GT-R2-B5 | four misleading controls replaced by real controls | `test_failure_modes.py` header and the evidence, identity, missing-document and digest tests |
| GT-R2-B6 | cluster-robust primary comparison, reproducible power code, ICC meaning, sensitivity | `stats/power_calc.py`, `stats/test_power_calc.py`, PROTOCOL section 4.1, VALIDATION-COHORT section 3 |
| GT-R2-B7 | disjoint pools, complete exclusions, bounded replacement | `cohort_sources.plan_issuers`, `exclusion_reasons`, `cohort_author.fill_pool`, `recruit`; `test_pools_are_disjoint_and_every_issuer_is_accounted_once`, `test_bounded_replacement_is_recorded_and_finite`, `test_replacement_stops_at_the_attempt_bound` |
| GT-R2-B8 | acceptance-time cutoff; context-compatible vintage comparison | `cohort_rules.acceptance_date`, `accepted_by_cutoff`, `filings`, `vintage`; `test_an_acceptance_after_the_cutoff_is_invisible`, `test_an_acceptance_on_the_cutoff_day_is_visible`, `test_vintage_ignores_an_incompatible_context` |

## What the pilot proves

88 items over 16 issuers, deterministic, hash `58dd9f2ac7113425fcaec14bc44961079a160261413061207aa7be30e56af56a`. The oracle re-derives all 88 with 0 problems and certifies 0. The committed snapshot yields no eligible issuer under the binding exclusion rule, so all three pools are empty and `plan_issuers` reports the shortfall. That is the honest result, not a pool result.

## What it does not prove

- That a selected figure answers the question asked, when the concept is ambiguous.
- That the fact is consolidated. Scope is `unverified`; the snapshot has no dimensional context.
- That a printed cell agrees with XBRL. The snapshot has no printed cells, so every item is `provisional`.
- That any item is human-verified.
- That the pools can be filled. That needs the authorized validation fetch.
