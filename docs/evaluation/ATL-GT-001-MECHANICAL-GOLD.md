# ATL-GT-001 -- part 3: the mechanical-check route

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). This is the cheapest and strongest
option, and the rest of the plan depends on it.

## 3.1 The rule

For a question whose answer is a number in a statement:

1. **Printed path.** Read the printed amount as text, apply its printed scale, keep an exact
   rational: `59,427 x 10^6` is 59,427,000,000, never a float.
2. **XBRL path.** Select the fact with the same accession, tag, period end and `USD` unit,
   with no dimensional member. Two distinct values is a refusal.
3. **Agreement.** The paths must be exactly equal. Otherwise the item is `gold_inconsistent`,
   excluded from every denominator, and never repaired by preferring one authority.
4. **Derived answers.** Change, margin, ratio, segment share and delta come from two
   confirmed operands sharing accession, unit, scale, period convention and scope. A
   mismatch refuses with a reason code.
5. **Absence.** Structural unanswerability needs both: no printed row and no same-accession
   fact. The search must be exhaustive; a partial search is not evidence.

## 3.2 Coverage

| Class | Covered | How gold is produced | Limit |
| --- | --- | --- | --- |
| Level fact: revenue, net income, assets, gross profit, operating income, cash flow | **Yes** | printed cell x scale = same-accession XBRL | needs filing HTML and fact |
| Period change, delta | **Yes** | subtraction of two confirmed operands | same accession, unit, scale |
| Growth, margin, ratio | **Yes** | exact rational, two-decimal rendering | zero denominator refuses |
| Segment share | **Yes, narrow** | dimensional segment fact / consolidated fact | unique member and unambiguous parent only |
| Unit and scale conversion | **Yes** | scale from the printed banner | banner in the fixed vocabulary |
| Restatement detection | **Yes** | same concept/period, two accessions, different values: a conflict is detected | choosing "latest before cutoff" is a policy, not a computation |
| Structural absence | **Yes** | exhaustive negative search | not the same as "evidence does not settle it" |
| Definitional ambiguity (consolidated vs attributable; two revenue rows) | **No** | -- | a human decides which definition, or records "ambiguous" |
| Narrative, qualitative, "why", "what drove it" | **No** | -- | no numeric gold |
| Metric choice | **No** | -- | analyst judgement |
| Contested restatement authority | **No** | -- | only the mechanical precedence rule is automatic |
| Materiality or economic significance | **No** | -- | human judgement |
| Answers needing prices, rates or non-filing data | **No** | -- | outside the filing |

## 3.3 Two independent implementations

- **Path A** parses the printed cell from the filing HTML: row label, column header, scale
  banner; multiplies exactly.
- **Path B** reads the XBRL fact from `companyfacts` (or `num.txt`), filtered by accession,
  period, unit and absence of dimensions.
- A third check recomputes each derived answer from the two printed operands and compares it
  with the same computation over XBRL.

The paths must be written from different specifications, and neither may read the other's
output while deriving. A disagreement is a refusal, never a reconciliation.

`mechanical_check/derive_gold.py` implements this on committed fixtures only: 47 answerable
items, 59 printed/XBRL pairs, 12 arithmetic items, 7 absence items. `test_derive_gold.py`
requires every pair to agree, every arithmetic result to recompute, every absence to be
genuine, and every planted defect to fail closed. It reads no network resource and writes no
fixture.

## 3.4 What only a human can decide

- Which of two legitimate rows answers the question (consolidated vs attributable; net sales
  vs total revenues; segment vs group).
- Whether a question is unanswerable rather than hard, when the concept appears in another
  scope.
- Whether "latest filing governs" is the right policy for the question asked.
- Whether a citation names the right row and the right period in a way a reader can check.
- Every narrative or causal claim.

These are the items in [the human review](ATL-GT-001-HUMAN-REVIEW.md). Everything else is
computed.
