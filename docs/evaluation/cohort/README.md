# Cohort authoring, revision 0.5

Frozen rule for the ATL-GT-001 cohorts. It reads committed fixtures only. No
filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.5 answers the GT-R3 review. **Certification is disabled.** The
revision-0.4 path is now called extract consistency verification, because it
cannot establish a trusted manifest commitment, a binding to original source
bytes, the concept and period of a printed cell, or the evidence for both
operands of a derived answer.

The revision-0.2 and revision-0.4 pilot results are historical results and are
not rewritten. Their reports keep their own hashes.

## Run

    python docs/evaluation/cohort/cohort_author.py --out /tmp/pilot.json
    python docs/evaluation/cohort/cohort_author.py --exclude-used --out /tmp/eligible.json
    python docs/evaluation/cohort/cohort_author.py --recruit --out /tmp/recruited.json
    python docs/evaluation/cohort/cohort_oracle.py --cohort /tmp/pilot.json
    python docs/evaluation/stats/power_calc.py
    python -m pytest docs/evaluation/cohort docs/evaluation/mechanical_check docs/evaluation/stats -q

`cohort_oracle` re-derives every item, reports problems, reports extract
consistency, and certifies nothing. It exits non-zero on any problem.

## The rule

1. Discover issuers from `fixtures/sec*/companyfacts_CIK*.json` (full) and `fixtures/phase9/sec/*/companyfacts.json` (filtered). A full copy wins a duplicate CIK.
2. Choose the latest fiscal year where revenue, net income and total assets all pass in one frozen 10-K accession whose acceptance instant is strictly before `2026-12-12T00:00:00Z`. The whole cutoff day is excluded. `acceptanceDateTime` decides; `filed` alone means the start of that date; a `10-K/A` is invisible.
3. Fill six slots: revenue, net income, total assets, gross profit else operating income, one margin, one revenue change.
4. Refuse any slot the checks cannot support, with a fixed code. An issuer that cannot fill all six is removed whole and the next reserve issuer in rank order takes its place. At most three reserve issuers are tried per removed member, and that cap is the rule's, not a caller's.
5. A fact is identified by issuer, taxonomy, concept, accession, start, end, instant, unit and scope. A record with an incompatible unit refuses; it is never filtered out. Two records with the same value but a different context refuse.
6. The concept and the tag are one pair: `gross_profit` with `GrossProfit`, `operating_income` with `OperatingIncomeLoss`, and the same for both margins. A gross-profit question backed by an operating-income tag is refused.

## What the oracle checks, and what it cannot

The oracle re-parses the payload itself and:

- binds the payload CIK and the payload entity name to the cohort identity, so the question's issuer name comes from the source;
- compares every identity field the source can establish: issuer, taxonomy, concept, accession, start, end, instant, unit;
- refuses a mixed-unit or mixed-context record instead of choosing one;
- re-derives every value with `Decimal`, checks the operand roles, the operand periods, the question template and the arithmetic;
- recomputes the accession the frozen rule would choose, by full timestamp and then accession, and refuses an item that points elsewhere;
- keeps scope `unverified` and dimensions `not_in_companyfacts`. A verified-scope claim is a problem, because `companyfacts` has no dimension member.

What it cannot do: establish that a printed cell is the right row of the right
filing for the right period. That needs the filing itself.

## Certification is disabled

`cohort_evidence.py` reports extract consistency. It checks that a manifest maps
a source path to a digest, that the extract bytes match, that the accession and
context match the item, and that the named cell exists once with a printed
amount times scale equal to the derived value.

Consistency is not authenticity. The manifest can be chosen by the caller, the
extract is our own text format rather than the filing, the row label is not
proven to be the requested concept, and only one cell is checked. So `certified`
is always 0, `certification_status` is `disabled`, and every item is reported as
`certification_disabled`. `CERTIFICATION_REQUIREMENTS` names the four things a
future path must add.

## The files

- `cohort_author.py` builds the cohort. It imports `cohort_rules.py` and `cohort_sources.py`.
- `cohort_sources.py` discovers snapshot issuers, cuts the pilot pools, and adds `prospective_plan` for future recruitment.
- `cohort_oracle.py` verifies the cohort and imports none of the authoring files.
- `cohort_evidence.py` holds the extract consistency path and the disabled certification contract.

## Findings, revision 0.5

| Finding | State | Where |
| --- | --- | --- |
| GT-R3-B1 | closed: source issuer, complete identity, unit refusal, scope claims | `cohort_oracle._parse`, `_locate`, `verify`; `test_a_payload_with_the_wrong_cik_is_caught`, `test_a_mixed_unit_record_is_refused_not_filtered`, `test_a_verified_scope_claim_is_a_problem` |
| GT-R3-B2 | resolved by disabling certification and renaming the path | `cohort_evidence.CERTIFICATION_ENABLED`, `extract_consistency`; `test_a_fabricated_manifest_and_extract_never_certify` |
| GT-R3-B3 | closed for semantics; operand evidence counted but not certifiable | `cohort_oracle.CONCEPT_TAGS`, `_check_operands`; `test_a_gross_profit_question_backed_by_operating_income_is_caught` |
| GT-R3-B4 | closed: targeted controls for each GT-R3 defect | `test_revision_0_5.py` |
| GT-R3-B5 | closed: empirical estimator, planning interval, corrected 420 claim, approximate power | `stats/power_calc.cluster_sandwich`, `planning_interval`; `test_cluster_sandwich_matches_a_hand_calculation`, `test_the_sensitivity_range_is_not_covered_by_420_items` |
| GT-R3-B6 | partial: prospective plan, period rule, hard cap and accounting implemented; no certified slot can exist while certification is disabled | `cohort_sources.prospective_plan`, `period_eligible`; `cohort_author.fill_pool`, `recruit` |
| GT-R3-B7 | closed: strict UTC cutoff, full timestamps, date fallback, amendment rule, accession recomputation | `cohort_rules.acceptance_stamp`, `common_accession`; `test_same_day_filings_are_ordered_by_full_timestamp`, `test_the_whole_cutoff_day_is_excluded` |
| GT-R3-B8 | closed in the PR body, not in code | pull request #86 description |

## What the pilot proves

88 items over 16 issuers, deterministic, hash `61aa5a8e550a6ae339839a87b5696b179fb4883331cf39e29f317269a05c1219`. The oracle re-derives all 88 with 0 problems, reports all 88 extracts missing, and certifies 0. The committed snapshot yields no eligible issuer under the binding exclusion rule, so the three pools are empty and `plan_issuers` reports the shortfall.

## What it does not prove

- That any answer is correct for the question asked. No item is certified.
- That a printed cell agrees with the right row and period of a filing.
- That the prospective universe can fill the pools. `prospective_plan` is tested on synthetic metadata only.
- That the human review happened. It has not.
