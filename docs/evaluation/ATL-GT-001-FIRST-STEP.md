# ATL-GT-001 -- part 7: the smallest first step

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md).

**One bounded piece of work:** finish the mechanical gold deriver and its test suite on
committed fixtures, as two independent implementations, and record the result.

1. Implement the printed path and the XBRL path with exact rational arithmetic.
2. Run both on the 47 answerable committed items and the 7 absence items.
3. Require 59/59 pairs to agree, 12/12 arithmetic results to recompute, 7/7 absences to prove.
4. Require every planted defect to fail closed.
5. Commit the result and the failure modes.

Cost: zero. Standard library only. No network, model or annotation.

Acceptance: the test file in `docs/evaluation/mechanical_check/` passes with 11 tests, and the
deriver's command-line entry point processes 47 items with zero reconciliations.

**Claim it unlocks:** on 47 committed answerable items, gold can be regenerated from the
filing and its same-accession XBRL by two independent computations that agree exactly, and
the procedure refuses rather than guesses when the authorities disagree or a fact is
ambiguous. That is a method claim. It does not claim accuracy, independence from the author,
human verification, or coverage beyond the classes in part 3.

**Then, in order:** author the 168-item validation cohort with the frozen rule (no payment, but
not zero cost: it fetches 28 issuers' filings and needs owner authorisation, network and
storage. Corrected 2026-12-14: the earlier text said zero cost, and section 5 of
[the validation cohort specification](ATL-GT-001-VALIDATION-COHORT.md) lists that fetch as an
approval the owner has not given);
run the 40-item human review packet; only then freeze and run the confirmation cohort
once, at the size fixed by section 2 of the validation specification: at least 288 items,
recomputed from validation, at most 768 items from at most 128 attempted issuers. The committed
planner is a legacy demonstration that cannot govern acquisition; replacing it is a mandatory
pre-acquisition acceptance condition.

## 8. What would make this plan wrong

- If printed cells and same-accession facts often disagree in a fresh sample, the yield
  collapses. Report a low yield; do not lower the rule.
- If clustering is stronger than ICC 0.15, 288 items are underpowered. Validation estimates
  ICC and discordance, and the size is recomputed before the run inside the proposed ceiling
  of 768 items and 128 attempted issuers, which the owner has not authorised. A requirement
  above the ceiling stops the plan; it does not expand it.
- If a licence reading in part 6 is wrong, drop the source; do not reinterpret it.
- If human review is skipped, the word "verified" must not appear.

Part 9, the frozen wording, is in [`ATL-GT-001-WORDING.md`](ATL-GT-001-WORDING.md).
