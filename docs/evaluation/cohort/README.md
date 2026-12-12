# Cohort authoring, revision 0.6

Frozen rule for the ATL-GT-001 cohorts. It reads committed fixtures only. No
filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.6 is one narrow pass on the GT-R4 review. **Certification stays
disabled.** The result is an offline provisional cohort-construction framework:
it builds provisional items and it certifies none.

## Run

    python docs/evaluation/cohort/cohort_author.py --out /tmp/pilot.json
    python docs/evaluation/cohort/cohort_author.py --exclude-used --out /tmp/eligible.json
    python docs/evaluation/cohort/cohort_author.py --recruit --out /tmp/recruited.json
    python docs/evaluation/cohort/cohort_oracle.py --cohort /tmp/pilot.json
    python docs/evaluation/stats/power_calc.py
    python -m pytest docs/evaluation -q

`cohort_oracle` re-derives every item, reports problems, reports extract
consistency, and certifies nothing. It exits non-zero on any problem.

## The rule

1. Discover issuers from `fixtures/sec*/companyfacts_CIK*.json` (full) and `fixtures/phase9/sec/*/companyfacts.json` (filtered). A full copy wins a duplicate CIK.
2. Choose the latest fiscal year that closes on or before the same date one year before the freeze (`2026-12-12`; Feb 29 maps to Feb 28), has a prior year in the same accession, and has revenue, net income and total assets in one frozen 10-K accession accepted strictly before `2026-12-12T00:00:00Z`. Only original annual 10-K filings are eligible; an amendment is outside the scored population.
3. Fill six unique slots: revenue, net income, total assets, gross profit else operating income, one margin, one revenue change. Six items with a duplicate slot are not accepted.
4. Refuse any slot the checks cannot support, with a fixed code. An issuer that cannot fill all six is removed whole and the next reserve issuer in rank order takes its place. At most three reserve issuers are tried per removed member, and that cap is the rule's, not a caller's. A rejected member keeps its refusals.
5. A fact is identified by issuer, taxonomy, concept, accession, start, end, instant, unit and scope. A record with an incompatible unit refuses; it is never filtered out. Two records with the same value but a different context refuse.
6. The concept and the tag are one pair: `gross_profit` with `GrossProfit`, `operating_income` with `OperatingIncomeLoss`, and the same for both margins.
7. The instant of an accession is its latest usable row stamp. Both the authoring path and the oracle use that one rule.

## Acceptance time

`CUTOFF_UTC` is `2026-12-12T00:00:00Z`. `2026-12-12T00:00:00.000Z` is the same
instant and is excluded. An offset is converted to UTC. An unsupported stamp
makes the row unusable and is recorded as unknown, not compared as a string.
A date-only payload falls back to the start of that date.

## What the oracle checks, and what it cannot

The oracle re-parses the payload itself and:

- verifies every declared input hash before parsing, so a changed payload is `source_digest_mismatch` and an unlisted source is `source_digest_unrecorded`;
- rejects a structurally invalid payload as one `source_unreadable`, not a crash;
- binds the payload CIK and the payload entity name to the cohort identity;
- compares every identity field the source can establish, plus the redundant top-level `period_start`, `period_end` and `instant`;
- refuses a mixed-unit or mixed-context record instead of choosing one;
- requires the unavailable-scope convention on the item and on every operand;
- binds the current operand to the item's selected fact, and requires the prior operand to end 330-400 days earlier with its own complete annual period;
- re-derives every value with `Decimal` and checks the arithmetic;
- recomputes the chosen accession by instant and then accession.

What it cannot do: establish that a printed cell is the right row of the right
filing for the right period. That needs the filing itself.

## Certification is disabled

`cohort_evidence.py` reports extract consistency. It checks that a manifest maps
a source path to a digest, that the extract bytes match, that the accession and
context match the item, and that the named cell exists once with a printed
amount times scale equal to the derived value.

Consistency is not authenticity. The manifest can be chosen by the caller, the
extract is our own text format, the row label is not proven to be the requested
concept, and only one cell is checked. So `certified` is always 0,
`certification_status` is `disabled`, and `CERTIFICATION_REQUIREMENTS` names the
four missing pieces.

## The files

- `cohort_author.py` builds the cohort and the three pools.
- `cohort_sources.py` discovers snapshot issuers, cuts the pilot pools, and holds `prospective_plan` and the period rule.
- `cohort_oracle.py` verifies the cohort and imports none of the authoring files.
- `cohort_evidence.py` holds the extract consistency path and the disabled certification contract.
- `stats/power_calc.py` holds every printed planning figure and the empirical estimator.

## Findings, revision 0.6

| Finding | State | Where |
| --- | --- | --- |
| GT-R4-B1 | closed: declared source hashes, operand scope, redundant period fields | `cohort_oracle.verify`, `_check_operands`; `test_revision_0_6.py` |
| GT-R4-B2 | closed: structural source errors, timestamp ordering, identity mutations | `cohort_oracle._require_shape`; `test_same_day_filings_are_ordered_by_time_not_by_accession`, structural parameter tests |
| GT-R4-B3 | closed for the contract: normal-reference wording, frozen denominators, zero-variance interpretation | `power_calc.cluster_sandwich`; protocol 4.1; validation 3 |
| GT-R4-B4 | closed for the components: period age in authoring, exclusion provenance, unique slots, refusal accounting, planner wiring | `cohort_author`, `cohort_sources`; `test_revision_0_6.py` |
| GT-R4-B5 | closed: UTC comparison, one accession-level rule, amendment policy stated | `cohort_rules.parse_instant`, `accession_instant`; `test_revision_0_6.py` |
| GT-R4-B6 | closed by this README and the PR body | pull request #86 description |

## What the pilot proves

88 items over 16 issuers, deterministic, hash `03a51dad74005cfade32e9fee0f7811753e3fff1df73334ab03a9e1bb02273c5`. The oracle re-derives all 88 with 0 problems, verifies the declared source hashes, reports all 88 extracts missing, and certifies 0. The committed snapshot yields no eligible issuer under the binding exclusion rule, so the three pools are empty and `plan_issuers` reports the shortfall.

## What it does not prove

- That any answer is correct for the question asked. No item is certified.
- That a printed cell agrees with the right row and period of a filing.
- That the prospective universe can fill the pools. `prospective_plan` is tested on synthetic metadata only.
- That the human review happened. It has not.
