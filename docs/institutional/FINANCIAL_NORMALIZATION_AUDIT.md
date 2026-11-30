# Financial normalisation audit (Phase 11.2)

This report answers one question: **when the same economic fact appears more than once in a filing,
does Atlas produce one value or two, and is any apparent disagreement a financial error?**

It is a measurement over real filings, not a demonstration over invented ones. Every number below
comes from `experiments/phase11_2/contradiction_audit.py` and is recorded, with the candidate groups
and their evidence, in `artifacts/phase11_2/contradiction_audit.json`.

## Corpus

| Item | Value |
| --- | --- |
| Issuers evaluated | 29 (of 30 in the corpus; WFC excluded, see below) |
| Facts parsed | 146,213 |
| Candidate duplicate groups | 216 |
| Reference parser | Arelle 2.47.5 |
| Source | SEC EDGAR 10-K filings, fetched to a temporary cache |

The corpus is the Phase 11 measurement (`artifacts/phase11_1/xbrl_corpus.json`): thirty large US
issuers across software, retail, banking, insurance, energy, industrials and REITs. It is not a
random sample and the results do not generalise to small filers or to foreign private issuers.

## Why grouping is done on context, not on concept

A first, naive pass grouped facts by `(concept, unit)` alone and reported between 189 and 920
"conflicts" per issuer. Those are almost entirely legitimate: the same concept is reported for
several periods (FY2025, FY2024, FY2023) and several dimensions (by segment, by geography, by
class of stock). Two facts are candidates for comparison only when their **contexts are equivalent**:
same entity, same period, same dimensional members, same unit. The audit applies that rule before
any reconciliation, which is why the candidate count falls from tens of thousands to 216.

## Categories and their determinations

| Category | Count | Determination |
| --- | --- | --- |
| `identical_duplicate` | 0 | The same value repeated. Not a contradiction. |
| `parser_transform_error` | 7 | Arelle recorded `(ixTransformValueError)`; the *parser* failed, the filing is not shown to contain two quantities. |
| `precision_consistent` | 209 | Different numerals whose declared `decimals` intervals overlap. |
| `missing_precision_consistent` | 0 | Exact agreement where at least one fact declares no precision. |
| `scale_or_magnitude_mismatch` | 0 | One value is an exact power-of-ten multiple of the other. |
| `sign_conflict` | 0 | One value is the negation of the other. |
| `nil_and_value` | 0 | A nil fact alongside a valued fact for the same context. |
| `non_numeric_values` | 0 | Text facts sharing a context (trading symbols, security titles). |
| `extension_concept_unresolved` | 0 | An issuer extension element whose two values do not reconcile. |
| `genuine_contradiction` | **0** | Same context, same unit, values that cannot both be true. |

**There are no genuine contradictions in this corpus.** That is the finding, and it is a negative
result: the audit did not find the defect it was built to find. It is not evidence that no filing
anywhere contains one, and the corpus is too small and too skewed to large filers to support that.

## The tolerance, and why it is that value

XBRL `decimals="d"` on a fact means the true value lies within `0.5 × 10^(-d)` of the reported one.
Two facts for the same context are therefore consistent when

    |a − b| ≤ 0.5 × 10^(−d_a) + 0.5 × 10^(−d_b)

Example from the corpus (AAPL, `us-gaap:UnrecognizedTaxBenefits`, FY2026 instant): `22,487,000,000`
with `decimals="-6"` and `22,500,000,000` with `decimals="-8"`. The first declares precision to the
million (±500,000); the second to the hundred million (±50,000,000). The difference is 13,000,000,
and the allowance is 500,000 + 50,000,000 = 50,500,000, so the intervals **do** overlap: a single
true value consistent with both facts exists.

`INF` declares exactness and contributes no allowance, so two `INF` facts must agree exactly. Where
a group cannot be reconciled under this rule it is left `unresolved` rather than forced into
`genuine_contradiction`; none of the 216 groups needed that treatment.

`precision_consistent` therefore means "a single value is consistent with both reported numerals",
not "the tolerance is loose". The tolerance is derived from each fact's own declared precision and
is never widened to make a group pass. The same arithmetic is unit-tested in
`tests/test_fact_consistency.py`, including the boundary case where the difference equals the
allowance exactly.

## The `parser_transform_error` groups

Seven groups carry `(ixTransformValueError)` as one of their values. They are real defects, but on
the parser side: Arelle 2.47.5 cannot evaluate the SEC's inline formats `ixt-sec:duryear` and
`ixt-sec:durwordsen`. A `us-gaap:PropertyPlantAndEquipmentUsefulLife` tagged `P1Y` in the filing is
recorded by Arelle as the placeholder string, next to an untransformed `"40"` (years) from a second
fact. Atlas treats these groups as *not assessed*, not as contradictions, and reports them as a
reference-implementation limitation. Affected issuers: COST, JPM, O, ORCL, SO.

A second parser defect was found while building this audit: Arelle's `model.errors` collection mixes
error objects with bare strings (for example `ix11.12.1.2:missingReferenceTargets`,
`lxml.SCHEMAV_ELEMENT_CONTENT`). The Phase 11 extraction dropped non-object entries silently, so
those diagnostics never reached the report. `atlas.institutional.arelle_adapter._messages` now
records both, and `tests/test_arelle_adapter.py` pins it.

## Canonical mapping: five classifications, not two

`src/atlas/core/equivalence.py` declares 62 tags over 33 concepts with a completeness check that
fails the build when a declared tag has no concept. Each tag→concept relation carries one of five
classifications, because "the tag means the same thing" is not a binary:

| Class | Meaning | Example |
| --- | --- | --- |
| `exact` | The taxonomy defines the two tags as the same quantity. | `SalesRevenueNet` / `RevenueFromContractWithCustomerExcludingAssessedTax` are *not* exact; `Assets` / `Assets` is trivially exact. |
| `conditional` | Equivalent only under a stated condition. | `OperatingIncomeLoss` vs `IncomeLossFromContinuingOperationsBeforeIncomeTaxes…` differ by non-operating items; usable only when those are zero or disclosed. |
| `issuer_specific` | An extension element Atlas maps for one issuer, with the mapping recorded against that issuer. | `o:EquityMethodInvestmentNumberOfRelatedProperties`. |
| `different_definition` | Similar name, different quantity; must not be merged. | `Revenues` in a pre-606 utility vs post-606 revenue. |
| `unresolved` | No decision; the value is carried but never combined. | Extension elements with no declared equivalence. |

The audit's numbers above are stated at tag level. Atlas never merges `different_definition` or
`unresolved` tags into a single series, which is why the audit can report zero genuine
contradictions without having merged anything it should not have.

## WFC: a defect found, fixed, and excluded from the count

The Phase 11.1 corpus recorded WFC with 54 facts and **zero contexts**, which is impossible for an
inline XBRL instance. `experiments/phase11_2/wfc_instance_defect.py` established the cause: the
corpus loader ranked documents by size and picked a cover page rather than the filing's XBRL
instance; 2 of the filing's 202 documents carry contexts, and the selected one carried none.

`score_document` / `select_instance` in `src/atlas/ingestion/xbrl_instance.py` now ranks documents by
*content* (context count, fact count, presence of a `link:schemaRef`), with `fixtures/xbrl_instance_selection/`
covering cover page, embedded instance, exhibit, index and two contradictory plain instances. The
corpus loader self-repairs on a zero-context document. Re-running WFC alone:

| Measure | Phase 11.1 (pre-fix) | Phase 11.2 |
| --- | --- | --- |
| Facts | 54 | **7,544** |
| Contexts | 0 | **1,810** |
| Extension facts | — | 1,539 |

The pre-fix record is deliberately left in `artifacts/phase11_1/xbrl_corpus.json`; the repaired
measurement is `artifacts/phase11_2/xbrl_corpus_wfc.json`. WFC stays excluded from the contradiction
count in this report so that the 29-issuer figure is comparable with Phase 11.1.

## Limits

- 29 large US filers, one 10-K each. No small filers, no foreign private issuers, no 20-F/40-F, no
  quarterly filings.
- "No genuine contradiction" is a statement about this corpus under the stated tolerance rule.
- Seven groups are unassessed because the reference parser cannot evaluate two SEC transforms.
- Duplicate detection is exact on context content; a filing that expresses the same period two ways
  (for example a 52/53-week fiscal calendar) is treated as two contexts and never compared.
