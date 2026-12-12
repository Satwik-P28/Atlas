# ATL-GT-001 -- part 4: prospective protocol with splits, revision 0.3

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). Revision 0.2 repairs GT-B8 and GT-B9. The binding eligibility, split, period, replacement and denominator rule is [the validation cohort specification](ATL-GT-001-VALIDATION-COHORT.md) section 2. This document adds no competing rule.

Revision 0.3 is a documentation correction. The two detectable-effect rows in the table of section 4.1 did not follow from the stated model and were too optimistic; they are now 15.5 points and 11.9 points. Nothing else changed: eligibility, rank, split membership, period, replacement, denominators and the statistical model are as in revision 0.2, and no evidence, seal, manifest or committed result file was touched.

## 4.1 One statistical model

Every split uses the same model: paired exact McNemar, because both systems answer the same items, with clustering by issuer.

| Split | Issuers | Items | Use | Detectable difference at 80% power |
| --- | --- | --- | --- | --- |
| Development | 50 | 300 | build and debug; descriptive only | none claimed |
| Validation | 28 | 168 | one gate check; estimate discordance and ICC | about 15.5 points |
| Confirmation | 48 | 288 | one scored run, reported whatever it shows | about 11.9 points |

Assumptions: two-sided alpha 0.05, power 0.80, six items per issuer, ICC 0.15, design effect 1.75, discordance p10 + p01 = 0.30 with p10 = 2 x p01, so p10 = 0.20 and p01 = 0.10.

Ten points needs 402 items, that is 67 issuers at six each; recruitment is rounded to 70 issuers, 420 items. 168 items are not reliably powered for 10 points. A failure to detect 10 points does not show the effect is absent, and no result from 168 items may be reported as a 10-point estimate. The validation split is weaker than revision 0.2 claimed: it detects about a 15-point effect, not a 12-point effect.

## 4.2 Selection that does not depend on Atlas

1. Eligibility and exclusion follow section 2 of the validation specification: the 11 development and 12 holdout CIKs, the 20 `phase9/sec` CIKs, the FinanceBench issuers in `artifacts/phase9_6_corpus_manifest.json`, PR #81 issuers if merged, financial SIC codes, and issuers without annual USD XBRL.
2. Rank by `sha256(seed || cik)`, seed `atl-gt-001-2026-12`. The first 50 eligible issuers are development, the next 28 validation, the next 48 confirmation. The three sets are disjoint and their hashes are committed before gold.
3. One period rule for all splits: the latest year with printed and XBRL agreement, closed 12 months before the freeze, with a prior year in the same accession.
4. Six fixed slots per issuer. An issuer that cannot fill all six is skipped whole and the next in rank order takes its place. No hand-picked replacement item.
5. Questions are templated from the concept and period end. They never name a row label, column, tag, accession or table number.
6. Selection reads only filings, facts and the slot rule, never an Atlas output, score, ranking or error list.

## 4.3 Awkward cases

| Case | Rule |
| --- | --- |
| Amendment / restatement | The answer is bound to one frozen accession chosen by the cutoff policy: the latest 10-K accepted strictly before the cutoff. A 10-K/A accepted after the cutoff is invisible. Agreement across filing vintages is a diagnostic, recorded with every value, never a gate. Two vintages that disagree are preserved and flagged; that is not by itself proof of an accounting error or a restatement. |
| Segment scope | Level facts need an undimensioned consolidated fact. `companyfacts` carries no dimension member, so scope is `unverified` and no item is certified until the filing instance is read. Segment-share items name the axis and divide by the consolidated parent from the same accession. |
| Currency | `USD` only. Non-USD refuses with code `non_usd`, is counted and reported. No FX conversion. |
| Units and scale | Scale from the banner; an unrecognised banner refuses (`scale_unresolved`). Percent answers are exact ratios times 100, half away from zero, two decimals, tolerance zero. |
| Fiscal boundaries | Every question states the period start and end. A duration must run 330-400 days, so a fourth quarter cannot pass as a year. A 52/53-week year is allowed when the XBRL dates match. |
| Unanswerable | Structural absence under the fixed lookup procedure only: no printed cell and no same-accession fact. It is not proof that no human could answer from another source. Definitional ambiguity is a separate class. |
| Inconsistent gold | Printed != XBRL, or two distinct same-accession values: excluded from every denominator, counted, never repaired. |
| Missing data | Error items stay in the denominator with no credit. Complete-case results are a labelled sensitivity analysis only. |

## 4.4 Freeze and one run

Commit order: `protocol` -> `gold` (items, values, facts, exclusions) -> `freeze` (SHA-256 of every input, code file and issuer set) -> `run`. The run script refuses unless every hash matches, the tree is clean and no first-run artifact exists. One scored run; labels then freeze forever. Later defects get a sensitivity table, not a new headline.

## 4.5 What confirmation may claim

If it completes, the strongest sentence is:

> On 288 mechanical, issuer- and period-disjoint items whose gold was derived from a printed cell and its same-accession XBRL fact, system X achieved a combined exact-answer rate of N/288 with an issuer-cluster 95% interval of [a, b].

Not permitted: "independent human verification", general financial accuracy, narrative questions, or any issuer and period outside the cohort.
