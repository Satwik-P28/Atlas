# ATL-GT-001 -- part 4: prospective protocol with splits, revision 0.4

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). Revision 0.2 repairs GT-B8 and GT-B9. The binding eligibility, split, period, replacement and denominator rule is [the validation cohort specification](ATL-GT-001-VALIDATION-COHORT.md) section 2. This document adds no competing rule.

Revision 0.4 repairs the statistical finding GT-R2-B6. The primary comparison is now cluster-robust, with an issuer-cluster 95% interval; ordinary item-level exact McNemar is a descriptive secondary analysis only. The power calculation has committed code in `docs/evaluation/stats/power_calc.py`; the meaning of the ICC and a sensitivity table over discordance and ICC are stated; the planning alternative is separated from the alternative used for the detectable effect; the 233.1-pair and 407.9-item inversion is replaced by 227.6 effective pairs, 398.3 items, and 402 items after rounding up to whole issuers; and the sentence that forbade reporting an observed 10-point estimate is replaced. Revision 0.4 is offline code and documentation work only. Eligibility, rank, split membership, period, replacement and denominators are unchanged from revision 0.2. No historical pilot result, seal, manifest or fixture was touched, no filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.3 was a documentation correction, now superseded. Its two detectable-effect rows did not follow from the stated model. It changed nothing else.

## 4.1 One statistical model

Every split uses the same primary comparison: a **cluster-robust test on the paired difference**. Both systems answer the same items, and the items cluster in issuers.

For item i let d = +1 when Atlas is correct and the other system is wrong, -1 when the other system is correct and Atlas is wrong, and 0 when the two agree. Then delta is the mean of d, the paired difference in exact-answer rate. Its standard error is the issuer-cluster (linearisation) sandwich variance, computed from each issuer's total of (d - delta). The 95% interval is delta +/- 1.96 standard errors. The test is the corresponding score/Wald z test. No exactness is claimed, and no item-level independence is assumed.

The assumed ICC, rho, is the intra-issuer correlation of d inside one issuer. It is a nuisance planning parameter, estimated from the validation split, not a fixed property of the data. With six items per issuer the design effect is DE = 1 + 5 rho.

| Split | Issuers | Items | Use | Detectable difference at 80% power, conditional planning approximation |
| --- | --- | --- | --- | --- |
| Development | 50 | 300 | build and debug; descriptive only | none claimed |
| Validation | 28 | 168 | one gate check; estimate discordance and ICC | about 15.1 points |
| Confirmation | 48 | 288 | one scored run, reported whatever it shows | about 11.7 points |

Assumptions: two-sided alpha 0.05, power 0.80, six items per issuer, rho 0.15 so DE 1.75, and total discordance s = p10 + p01 = 0.30. The two detectable-effect figures are conditional planning approximations, not detection thresholds: an observed effect smaller than the figure can still occur, and it is reported with its interval.

### 4.1.1 One reproducible power calculation

`docs/evaluation/stats/power_calc.py` produces every number here. Run `python3 docs/evaluation/stats/power_calc.py`.

Two alternatives are kept apart.

- **Planning alternative, for sample size only.** s = 0.30 and delta = 0.10, so p10 = 0.20, p01 = 0.10 and the asymmetry share p10 / s is 2/3. With item variance v = (s - delta^2) / n and SE = sqrt(DE v), the requirement is n = DE (z_a + z_b)^2 (s - delta^2) / delta^2 = 398.3 items, that is 66.4 issuers. Round up to whole issuers of six: **67 issuers, 402 items**. Recruitment is rounded to **70 issuers, 420 items**. Power at 402 items is 0.804.
- **Detectable-effect alternative.** s stays at 0.30 and delta varies, so p10 = (s + delta) / 2, p01 = (s - delta) / 2 and the asymmetry share varies. Then delta = sqrt((z_a + z_b)^2 DE s / (n + (z_a + z_b)^2 DE)). At 168 items this gives 15.1 points; at 288 items 11.7 points.

A fixed total discordance and a fixed asymmetry share cannot both hold while delta varies. Revision 0.3 fixed both, which is why its figures did not follow from its own model.

Revision 0.2 and 0.3 printed 233.1 effective pairs and, by multiplying by 1.75, 407.9 items. No committed code reproduces that inversion. The calculation above gives 227.6 effective pairs and 398.3 items, and the 402 items printed here are that number rounded up to 67 whole issuers. The 420-item recruitment target covers the rounding and the range of the sensitivity table.

Revision 0.3 also printed 15.5 and 11.9 points, and revision 0.2 printed 12 and 9. Those figures are retired. The reproducible calculation gives 15.1 and 11.7 under the convention stated above. All of them were planning approximations, never detection thresholds.

### 4.1.2 Sensitivity

`power_calc.py` prints this table. Effects are in percentage points. The last three columns are the effective pairs, items and issuers needed for a ten-point effect.

| s | rho | DE | Detectable at 168 | Detectable at 288 | Effective pairs for 10 points | Items for 10 points | Issuers |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.20 | 0.00 | 1.00 | 9.4 | 7.3 | 149.1 | 150 | 25 |
| 0.20 | 0.15 | 1.75 | 12.3 | 9.5 | 149.1 | 264 | 44 |
| 0.20 | 0.30 | 2.50 | 14.5 | 11.3 | 149.1 | 378 | 63 |
| 0.30 | 0.00 | 1.00 | 11.6 | 8.9 | 227.6 | 228 | 38 |
| 0.30 | 0.15 | 1.75 | 15.1 | 11.7 | 227.6 | 402 | 67 |
| 0.30 | 0.30 | 2.50 | 17.7 | 13.8 | 227.6 | 570 | 95 |
| 0.40 | 0.00 | 1.00 | 13.4 | 10.3 | 306.1 | 312 | 52 |
| 0.40 | 0.15 | 1.75 | 17.4 | 13.5 | 306.1 | 540 | 90 |
| 0.40 | 0.30 | 2.50 | 20.5 | 16.0 | 306.1 | 768 | 128 |

Rule: if the validation split shows more discordance or more ICC than assumed, the confirmation size is recomputed from validation data only, before the run, and the recomputation is recorded.

The 168-item validation split is not reliably powered to detect a true ten-percentage-point improvement under the stated planning assumptions. Observed effect estimates, including estimates of ten percentage points or less, will be reported with issuer-cluster-aware uncertainty intervals. Failure to detect an effect does not establish its absence.

Ordinary item-level exact McNemar, which ignores the clusters, is a descriptive secondary analysis only. It is never the primary test. Pairing accounts for both systems answering the same question; it does not account for several questions from one issuer being correlated.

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

The primary reported quantity is the paired difference delta with its issuer-cluster 95% interval. The item-level exact McNemar p-value is reported as a descriptive secondary statistic only.

If it completes, the strongest sentence is:

> On 288 mechanical, issuer- and period-disjoint items whose gold was derived from a printed cell and its same-accession XBRL fact, system X achieved a combined exact-answer rate of N/288 with an issuer-cluster 95% interval of [a, b].

Not permitted: "independent human verification", general financial accuracy, narrative questions, or any issuer and period outside the cohort.
