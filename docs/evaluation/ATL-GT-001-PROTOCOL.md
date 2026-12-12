# ATL-GT-001 -- part 4: prospective protocol with splits, revision 0.6

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). Revision 0.2 repairs GT-B8 and GT-B9. The binding eligibility, split, period, replacement and denominator rule is [the validation cohort specification](ATL-GT-001-VALIDATION-COHORT.md) section 2. This document adds no competing rule.

Revision 0.4 repairs the statistical finding GT-R2-B6. The primary comparison is now cluster-robust, with an issuer-cluster 95% interval; ordinary item-level exact McNemar is a descriptive secondary analysis only. The power calculation has committed code in `docs/evaluation/stats/power_calc.py`; the meaning of the ICC and a sensitivity table over discordance and ICC are stated; the planning alternative is separated from the alternative used for the detectable effect; the 233.1-pair and 407.9-item inversion is replaced by 227.6 effective pairs, 398.3 items, and 402 items after rounding up to whole issuers; and the sentence that forbade reporting an observed 10-point estimate is replaced. Revision 0.4 is offline code and documentation work only. Eligibility, rank, split membership, period, replacement and denominators are unchanged from revision 0.2. No historical pilot result, seal, manifest or fixture was touched, no filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.5 answers the GT-R3 review. **Certification is disabled**: the extract path now reports consistency only, because no trusted manifest commitment, no binding to original source bytes, no concept binding of a printed cell and no two-operand evidence exist yet. The planning interval is renamed and separated from the primary inference; the empirical issuer-cluster sandwich estimator is specified with a worked example and edge rules. The 420-item claim is corrected: it covers the reference scenario and the rounding, not the sensitivity range, whose largest condition needs 768 items. The power function is labelled an approximate normal-theory calculation. The question templates state the period end only, and the 330-400 day rule fixes the start. The acceptance cutoff is one strict UTC instant; the whole cutoff day is excluded, the full timestamp is compared, and a date-only payload falls back to the start of its date only when no acceptance stamp is supplied. The concept-to-tag pair is explicit, and the oracle recomputes the chosen accession. Revision 0.5 is offline work only: no filing was fetched, no gold was certified, no Atlas evaluation ran, and no historical pilot report, seal or fixture was changed.

Revision 0.6.2 repairs one declared-input read path and one contradictory sentence. A declared input that cannot be read during digest verification is cached, so the parsing path cannot retry it and parse bytes that were never hashed. The paired-outcome rule is stated once, in the reviewer's wording. No model, cohort rule, eligibility policy, statistical parameter, recruitment policy, historical report or certification boundary changed, and the cohort output is identical. No filing was fetched, no gold was certified, no Atlas evaluation ran, and budget spent is $0.

Revision 0.6.1 repairs implementation defects found in the review of 0.6. Every declared input is hashed and the same bytes are parsed; an unreadable source gives one error per issuer; a non-finite value or a malformed row field is a structural source error; an entirely missing record set is an integrity failure before the empty-sample case; exclusion provenance follows the input path; a malformed acceptance stamp is unusable rather than replaced by the filing date; and an out-of-range offset is refused. No model, cohort rule, eligibility policy, historical report or certification boundary changed. No filing was fetched, no gold was certified, no Atlas evaluation ran, and budget spent is $0.

Revision 0.6 is one narrow pass on the GT-R4 findings. The interval is now described exactly as implemented: a normal-reference Wald interval with a finite-cluster variance correction, not a t interval on G - 1 degrees of freedom. Frozen denominators are stated: an abstention, a crash or an empty answer is an outcome, a missing record is an evidence-integrity failure, and complete-case analysis is a labelled sensitivity result only. Zero variance is recorded as `not_established`, not as zero uncertainty. Source integrity, operand scope, redundant period fields, structural source errors, time-ordered acceptance, one accession-level rule and the twelve-month period age are enforced in code and tested. The cohort is an offline provisional framework: it constructs items, and it certifies none.

## 4.1 One statistical model

Every split uses the same primary comparison: a **cluster-robust test on the paired difference**. Both systems answer the same items, and the items cluster in issuers.

For item i let d = +1 when Atlas is correct and the other system is wrong, -1 when the other system is correct and Atlas is wrong, and 0 when the two agree. Then delta is the mean of d, the paired difference in exact-answer rate.

The primary inference is the **empirical issuer-cluster sandwich**. For issuer g, U_g is the sum over its items of (d - delta). Then Var(delta) = G / (G - 1) * sum over g of U_g^2 / n^2, with G issuers, n items and the finite-cluster correction G / (G - 1). The interval is a **normal-reference Wald interval** with that corrected variance: the critical value is z, and G - 1 is used only in the variance correction, not as degrees of freedom. The 168-item validation split has 28 issuers, which is few, so the validation interval is descriptive of precision only.

The denominator is frozen. Every drawn item stays in the primary analysis. An abstention, crash or empty answer is scored as incorrect for the affected system. The paired difference is +1 when only system A is correct, -1 when only system B is correct, and 0 when both systems have the same correctness outcome. Every frozen item remains in the primary analysis. A missing evaluation record is an evidence-integrity failure that stops the primary analysis, not a dropped pair. Complete-case analysis is a separately labelled sensitivity result only. An empty sample is an error and fewer than two issuers reports no variance. Zero observed variance reports a zero-width interval with `significance: not_established`; it is not evidence of zero population uncertainty and it does not support an ordinary Wald significance claim. A planned item count is a numerical safeguard, not a record-identity check.

The planning interval is a different quantity. It uses the assumed ICC and the total discordance, not issuer-level data, so two datasets with the same discordance and the same effect get the same planning interval. It is used to size a split, never reported as the result. No exactness is claimed, and no item-level independence is assumed.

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
- **Detectable-effect alternative.** s stays at 0.30 and delta varies, so p10 = (s + delta) / 2, p01 = (s - delta) / 2 and the asymmetry share varies. Then delta = sqrt((z_a + z_b)^2 DE s / (n + (z_a + z_b)^2 DE)). At 168 items this gives 15.1 points; at 288 items 11.7 points. Power is Phi(delta / SE - z), an approximate normal-theory power for the positive alternative. The opposite-tail rejection probability is omitted; it is negligible near the planning point, so the figures stand, but this is not exact two-sided test power.

A fixed total discordance and a fixed asymmetry share cannot both hold while delta varies. Revision 0.3 fixed both, which is why its figures did not follow from its own model.

Revision 0.2 and 0.3 printed 233.1 effective pairs and, by multiplying by 1.75, 407.9 items. No committed code reproduces those estimates, and they are recorded here as superseded planning estimates, not as mathematically impossible ones. The calculation above gives 227.6 effective pairs and 398.3 items, and the 402 items printed here are that number rounded up to 67 whole issuers. The 420-item recruitment target covers the reference scenario and that rounding. It does not cover the sensitivity range: three of the nine sensitivity conditions need more than 420 items, and the largest needs 768.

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

The table is a range, not a guarantee. Three conditions need more than the 420 recruited items: 0.30 with rho 0.30 needs 570, 0.40 with rho 0.15 needs 540, and 0.40 with rho 0.30 needs 768. Only the reference row at 0.30 and rho 0.15 sits at 402, inside 420.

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
| Amendment / restatement | Only original annual 10-K filings are eligible; an amendment is outside the scored population. This is a restricted research policy and does not resolve amendment authority. The answer is bound to one frozen accession chosen by the cutoff policy: the latest 10-K accepted strictly before the cutoff. The instant of an accession is its latest usable row stamp, and both the authoring path and the oracle use that one rule. Agreement across filing vintages is a diagnostic, recorded with every value, never a gate. Two vintages that disagree are preserved and flagged; that is not by itself proof of an accounting error or a restatement. |
| Segment scope | Level facts need an undimensioned consolidated fact. `companyfacts` carries no dimension member, so scope is `unverified` and no item is certified until the filing instance is read. Segment-share items name the axis and divide by the consolidated parent from the same accession. |
| Currency | `USD` only. Non-USD refuses with code `non_usd`, is counted and reported. No FX conversion. |
| Units and scale | Scale from the banner; an unrecognised banner refuses (`scale_unresolved`). Percent answers are exact ratios times 100, half away from zero, two decimals, tolerance zero. |
| Fiscal boundaries | Every annual question states its period end ("for the fiscal year ended DATE"). The 330-400 day duration rule fixes the start, so a fourth quarter cannot pass as a year. A 52/53-week year is allowed when the XBRL dates match. |
| Unanswerable | Structural absence under the fixed lookup procedure only: no printed cell and no same-accession fact. It is not proof that no human could answer from another source. Definitional ambiguity is a separate class. |
| Inconsistent gold | Printed != XBRL, or two distinct same-accession values: excluded from every denominator, counted, never repaired. |
| Missing data | Error items stay in the denominator with no credit. Complete-case results are a labelled sensitivity analysis only. |

## 4.4 Freeze and one run

Commit order: `protocol` -> `gold` (items, values, facts, exclusions) -> `freeze` (SHA-256 of every input, code file and issuer set) -> `run`. The run script refuses unless every hash matches, the tree is clean and no first-run artifact exists. One scored run; labels then freeze forever. Later defects get a sensitivity table, not a new headline.

## 4.5 What confirmation may claim

The primary reported quantity is the paired difference delta with its empirical issuer-cluster 95% interval, computed from issuer-level totals as in section 4.1. The item-level exact McNemar p-value is reported as a descriptive secondary statistic only.

No item is certified gold in revision 0.6. Certification is disabled until a trusted manifest commitment, a binding to original source bytes, a concept and period check for each printed cell, and a two-operand evidence check exist. The extract path reports consistency, and the run script must not label a consistent extract as certified. The oracle also verifies declared source hashes, so a changed payload is a source-integrity problem, not a silent pass.

If it completes, the strongest sentence is:

> On 288 mechanical, issuer- and period-disjoint items whose gold was derived from a printed cell and its same-accession XBRL fact, system X achieved a combined exact-answer rate of N/288 with an issuer-cluster 95% interval of [a, b].

Not permitted: "independent human verification", general financial accuracy, narrative questions, or any issuer and period outside the cohort.
