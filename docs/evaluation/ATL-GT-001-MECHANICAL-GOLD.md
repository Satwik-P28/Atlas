# ATL-GT-001 -- part 3: the mechanical-check route, revision 0.2

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). This is the cheapest route and the rest of the plan depends on it. Revision 0.2 repairs GT-B3, GT-B4, GT-B5 and GT-B7.

## 3.1 The rule

For a question whose answer is a number in a statement:

1. **Printed path.** Read the printed amount as text, apply its printed scale, keep an exact rational: `59,427 x 10^6` is 59,427,000,000, never a float.
2. **XBRL path.** Select the fact with the same accession, tag, period and `USD` unit, with no dimensional member. Two distinct values is a refusal.
3. **Identity.** Record issuer, taxonomy, concept, accession, start, end, instant or duration, unit, scope and dimensions. A duration must run 330-400 days, so a fourth quarter cannot pass as a year. Assets are instant facts; revenue and income are duration facts.
4. **Agreement.** The paths must be exactly equal. Otherwise the item is `gold_inconsistent`, excluded from every denominator, and never repaired.
5. **Derived answers.** Change and margin use two operands from the same accession, each with its own identity, and the accession must be common to both. A mismatch refuses.
6. **Absence.** Structural unanswerability needs both: no printed row and no same-accession fact. The search must be exhaustive; a partial search is not evidence.

## 3.2 Coverage

| Class | Covered | How gold is produced | Limit |
| --- | --- | --- | --- |
| Level fact: revenue, net income, assets, gross profit, operating income | **Yes** | printed cell x scale = same-accession XBRL | needs filing HTML and fact |
| Period change | **Yes** | subtraction of two same-accession operands | prior year must sit in the same accession |
| Growth, margin, ratio | **Yes** | exact rational, two decimals, half away from zero | zero or negative denominator refuses |
| Segment share | **Yes, narrow** | dimensional segment fact / consolidated fact | needs the instance document for scope |
| Unit and scale conversion | **Yes** | scale from the printed banner | banner in the fixed vocabulary |
| Restatement detection | **Yes** | same concept/period, two accessions, different values: detected and preserved | choosing the accession is a policy, not a computation |
| Structural absence | **Yes** | exhaustive negative search | absence under the fixed procedure, not proven unanswerability |
| Definitional ambiguity (consolidated vs attributable; two revenue rows) | **No** | -- | a human decides, or records `ambiguous` |
| Narrative, qualitative, "why" | **No** | -- | no numeric gold |
| Metric choice, materiality, economic significance | **No** | -- | human judgement |
| Answers needing prices, rates or non-filing data | **No** | -- | outside the filing |

## 3.3 What the 47-item check proves

The committed check reads 47 answerable items and 59 printed/XBRL pairs from `fixtures/answer_semantics/`. It proves **numerical consistency conditional on an earlier selection**. It does not prove that selection (GT-B3).

- The printed cells were located and read by one author, then recorded. The check does not search the filing HTML for the cell.
- Five of 28 fact selectors used the reviewed amount to choose among dimensions. Those selectors are not independent of the answer.
- `companyfacts` carries no dimension member, so scope is never verified from that payload.
- Therefore two paths can agree while pointing at the wrong row, period, scope or filing.

`mechanical_check/derive_gold.py` also implements the rounding rule. It tested wrong until revision 0.2: negative halfway values were mishandled. The convention is now explicit and tested in `mechanical_check/test_rounding.py`.

## 3.4 Two independent implementations

- **Path A** parses the printed cell from the filing HTML: row label, column header, scale banner; multiplies exactly.
- **Path B** reads the XBRL fact from `companyfacts` (or `num.txt`), filtered by accession, period, unit and absence of dimensions.
- A third check recomputes derived answers from the two printed operands and compares them with the same computation over XBRL.

Neither path may read the other's output while deriving. A disagreement is a refusal, never a reconciliation.

For the cohort, the verifier is `cohort/cohort_oracle.py`. It imports nothing from the authoring code, re-parses the payload and recomputes with `Decimal`. On the pilot it finds 0 problems and certifies 0 items, because no printed cell and no known scope exist (GT-B7).

## 3.5 What a mechanical item still cannot establish

- That the selected row answers the question asked, when two legitimate rows exist.
- That the fact is consolidated rather than a segment or parent-only value, without the instance document.
- That the question is unanswerable rather than hard, when the concept appears in another scope or another filing.
- That the accession policy is right for the question.
- That a citation names the right row and period to a reader.

These need the human review. Everything else is computed.
