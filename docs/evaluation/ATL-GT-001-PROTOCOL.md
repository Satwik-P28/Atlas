# ATL-GT-001 -- part 4: prospective protocol with splits, revision 0.9.1

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). Revision 0.2 repairs GT-B8 and GT-B9. The binding eligibility, split, period, replacement and denominator rule is [the validation cohort specification](ATL-GT-001-VALIDATION-COHORT.md) section 2. This document adds no competing rule.

Revision 0.9.1 is a consistency amendment for the GT-M9 review. Step 1 of the validation gate is an evidence-integrity check only: source integrity, frozen identities, record completeness and the frozen issuer membership, with no variance requirement, so a zero-variance record set reaches step 4 and receives the statistical stop that the revision-0.9 counterexample needs. Step 4 records `too_few_clusters`, `nuisance_estimate_undefined` and `zero_sandwich_variance` separately, as `cluster_sandwich` already does. The descriptive validation difference is worded as never a confirmatory efficacy result. No estimator, threshold, comparator contract, human-review method or confirmation-size calculation changed, and nothing was acquired or scored.

Revision 0.9 answers the GT-M8 review. The validation gate is now seven ordered steps, with the estimator-validity and grid check before any size is computed, and with the capacity comparison as the only step that decides whether the gate passes. The validation difference is reported whenever it is validly computable, including when an earlier step stopped the gate. An undefined ICC is defined by a zero denominator or a non-finite input, and is kept apart from a zero issuer-cluster sandwich variance, which is a decision rule. The human-review packet now has two explicit views, and the first-pass record keeps the concept, period, scope and unit of every answer and of both operands of a derived answer. The primary estimand, the statistical thresholds, the historical cohort, the oracle, the certification rules and the accepted confirmation-size calculation are unchanged. Nothing was acquired, certified or scored. Budget spent is $0.

Revision 0.8 answers the GT-M7 review. Section 4.1.3 is now one ordered sequence, so sizing cannot depend on a capacity check that itself depends on the size. Section 2 of the validation specification states the confirmation size as an explicit maximum of the 288-item floor and the computed requirement, defines the discordance and ICC estimates with their edge rules, and separates attempted from accepted issuers. Section 4.7 defines the largest variance contributors by `U_g^2` and states that a variance share is undefined at zero total variance. Section 4.8 lists the mandatory pre-acquisition acceptance conditions, including replacement of the legacy planner. The opposite-tail probability is corrected from 6.6e-5 to 6.6e-7. The primary estimand, the historical pilot, the mechanical authoring rules and the certification boundary are unchanged. Nothing was acquired and nothing was certified. Budget spent is $0.

Revision 0.7 is a methodology amendment for the GT-M review. No outcome has been observed and nothing was acquired, so the three blocking gaps are closed while they are still cheap. Section 4.1.3 turns the validation split into one stated decision function: it stops on an evidence-integrity failure or an unacceptable label or yield record, sizes confirmation from the validation nuisance estimates, and never treats a null or negative validation difference as a verdict. The confirmation size has one binding policy in section 2 of the validation specification: a floor of 288 items, a deterministic recalculation, a proposed ceiling of 768 items and 128 issuers, and a stopping rule for insufficient yield. Section 4.6 freezes the comparator before any scored run: identity, configuration, documents, tools, budgets, retries, answer format, scoring and the selection rule. Section 4.7 prespecifies small-cluster sensitivity analyses and states the complete two-sided power expression. The human-review packet now withholds the mechanical value until the reviewer has recorded an independent extraction, and it separates the scored frame from the diagnostic frame. Revision 0.7 changes no estimator, no cohort rule, no eligibility policy, no test, no historical report, seal or fixture and no certification boundary. Budget spent is $0.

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

**Nuisance estimation, stated once.** `s_hat` is the mean of `|d|` over the 168 validation items. `rho_hat` is the one-way random-effects method-of-moments estimate for six equal-sized items per issuer, `(MSB - MSW) / (MSB + 5 MSW)`. The estimator, the treatment of a negative or undefined estimate, the infeasible raw requirement and the planning transformation are stated in section 2 of the validation specification, which is the single source for them; the raw estimate is always reported and never treated as zero uncertainty.

| Split | Issuers | Items | Use | Detectable difference at 80% power, conditional planning approximation |
| --- | --- | --- | --- | --- |
| Development | 50 | 300 | build and debug; descriptive only | none claimed |
| Validation | 28 | 168 | one gate check; estimate discordance and ICC | about 15.1 points |
| Confirmation | C / 6, at least 48 | C, at least 288 | one scored run, reported whatever it shows | about 11.7 points at 288 items, recomputed at C |

C is fixed by one policy, in section 2 of the validation specification, as `C = max(288, required_items(delta=0.10, discordance=s_plan, rho=rho_plan).items)`. The size is recomputed from the validation nuisance estimates inside a proposed ceiling of 768 items and 128 attempted issuers, and a requirement above that ceiling stops the process. The owner has not authorised that capacity.

Assumptions: two-sided alpha 0.05, power 0.80, six items per issuer, rho 0.15 so DE 1.75, and total discordance s = p10 + p01 = 0.30. The two detectable-effect figures are conditional planning approximations, not detection thresholds: an observed effect smaller than the figure can still occur, and it is reported with its interval.

### 4.1.1 One reproducible power calculation

`docs/evaluation/stats/power_calc.py` produces every number here. Run `python3 docs/evaluation/stats/power_calc.py`.

Two alternatives are kept apart.

- **Planning alternative, for sample size only.** s = 0.30 and delta = 0.10, so p10 = 0.20, p01 = 0.10 and the asymmetry share p10 / s is 2/3. With item variance v = (s - delta^2) / n and SE = sqrt(DE v), the requirement is n = DE (z_a + z_b)^2 (s - delta^2) / delta^2 = 398.3 items, that is 66.4 issuers. Round up to whole issuers of six: **67 issuers, 402 items**. Power at 402 items is 0.804 under either power expression. The **420-item** figure is a power illustration, not a recruitment target: 420 items give 0.8204 under the planning alternative, and section 2 of the validation specification fixes the size actually acquired.
- **Detectable-effect alternative.** s stays at 0.30 and delta varies, so p10 = (s + delta) / 2, p01 = (s - delta) / 2 and the asymmetry share varies. Then delta = sqrt((z_a + z_b)^2 DE s / (n + (z_a + z_b)^2 DE)). At 168 items this gives 15.1 points; at 288 items 11.7 points. Power is the complete two-sided expression Phi(delta / SE - z) + Phi(-delta / SE - z), an approximate normal-theory calculation with no exactness claimed. `power_two_sided` returns it and `power` returns the upper term alone. The second term is the opposite tail: at 420 items under the planning alternative it is 6.6e-7, so both expressions agree to four decimals there.

A fixed total discordance and a fixed asymmetry share cannot both hold while delta varies. Revision 0.3 fixed both, which is why its figures did not follow from its own model.

Revision 0.2 and 0.3 printed 233.1 effective pairs and, by multiplying by 1.75, 407.9 items. No committed code reproduces those estimates, and they are recorded here as superseded planning estimates, not as mathematically impossible ones. The calculation above gives 227.6 effective pairs and 398.3 items, and the 402 items printed here are that number rounded up to 67 whole issuers. The 420-item illustration covers the reference scenario and that rounding; it is not a recruitment target. It does not cover the sensitivity range: three of the nine sensitivity conditions need more than 420 items, and the largest needs 768.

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

The table is a range, not a guarantee. Three conditions need more than 420 items: 0.30 with rho 0.30 needs 570, 0.40 with rho 0.15 needs 540, and 0.40 with rho 0.30 needs 768. The planning grid runs to s 0.40 and rho 0.30, so 768 is the largest requirement inside the grid and not a general ceiling on harder data. Only the reference row at 0.30 and rho 0.15 sits at 402, inside 420.

Rule: if the validation split shows more discordance or more ICC than assumed, the confirmation size is recomputed from validation data only, before the run, and the recomputation is recorded.

The 168-item validation split is not reliably powered to detect a true ten-percentage-point improvement under the stated planning assumptions. Observed effect estimates, including estimates of ten percentage points or less, will be reported with issuer-cluster-aware uncertainty intervals. Failure to detect an effect does not establish its absence.

### 4.1.3 The validation gate, as a decision function

Validation is an evidence-quality and nuisance-parameter stage, not an efficacy test. Its purpose is to show that the data can carry a confirmation run and to supply rho and s for sizing. It is not a test of Atlas against the comparator: under the planning alternative its complete two-sided power is 0.4442 at 168 items (section 4.1.1), so a null or contrary validation difference is the expected result even when a ten-point effect is true. A 168-item gate cannot reject the plan, and it is not asked to.

One function of named inputs is evaluated once, in the order below, after the 168 items exist and before any confirmation issuer is acquired. Each step is recorded with its inputs and its result. A step that stops ends the sizing path, but step 7 still reports the validation difference when it is validly computable.

1. **Validate the frozen evidence and record identities.** Each declared source is read and its digest matches; every frozen item and record is present; the count meets `planned_items`; the 28 validation issuers of the frozen membership are the ones present, with no substitution after the freeze. This step checks integrity, identities, record completeness and issuer membership. It does **not** require nonzero variance and makes no statistical stop: a record set with zero variance is still a complete record set, and its classification belongs to step 4. A failure here is an evidence-integrity failure: STOP. Report it. No reclassification, no recalculation and no acquisition.
2. **Check the prespecified label agreement and authoring yield.** Scored-frame agreement must be at least 0.90 and authoring yield at least 0.60. Agreement is the three-way statistic in section 5.5 of the human-review part: the share of all 24 scored items on which both reviewers independently agree with the proposed gold. Yield counts every attempted validation issuer, including every unsuccessful replacement, in the denominator; missing evidence never improves the denominator. A value below either floor is an unacceptable record: STOP and review the methodology. No confirmation size is computed in that case, and the stop does not suppress step 7. The floors are planning conventions fixed before acquisition, not estimates; a change is permitted only before acquisition and is recorded in the gate record. The rule is not edited in response to validation data; a repair needs a new revision and a fresh review.
3. **Estimate the discordance and the ICC.** Compute `s_hat` and `rho_hat` from all 168 items by the estimator in section 2 of the validation specification.
4. **Check statistical validity and grid feasibility.** Apply the statistical stops, and record which one applied. *Insufficient clusters:* fewer than two issuers carry a usable cluster, recorded as `too_few_clusters`, the same distinction `cluster_sandwich` makes between too few clusters and zero observed variance. *Undefined ICC:* `MSB + 5 * MSW = 0`, or an input is not finite, recorded as `nuisance_estimate_undefined`. *Zero sandwich variance:* the observed issuer-cluster sandwich variance is exactly zero, recorded as `zero_sandwich_variance`, with the ICC reported on its own terms because it can be defined there. Then check the grid: stop when `s_hat` + 0.05 or `max(rho_hat, 0)` + 0.05 would leave the planning grid, so that no out-of-grid value ever reaches `required_items`. No confirmation size is computed in any of these cases.
5. **Compute R and apply the floor.** With `R = required_items(delta=0.10, discordance=s_plan, rho=rho_plan).items` from `stats/power_calc.py`, set `C = max(288, R)`. Record `s_hat`, `rho_hat`, `s_plan`, `rho_plan`, R, `binding`, C, and the raw-estimate requirement or its `infeasible` or `unsupported` mark.
6. **Compare with capacity.** If C exceeds the proposed 768-item capacity, the sizing path stops, or the owner is asked for separate approval of a larger budget; no silent expansion. Otherwise the gate passes, C is fixed and recorded, and the process waits for the owner's acquisition authorisation. This is the only step that decides whether the gate passes, and it reads a C already computed from steps 3 and 5, never a size implied by the capacity.
7. **Report the validation difference descriptively whenever it is validly computable.** Report `delta_hat` and its issuer-cluster 95 per cent interval, whatever their direction and whatever the interval contains. This report is made even when step 2, 4 or 6 stopped the gate: a stop on yield, on an invalid estimate or on capacity limits acquisition, and does not license withholding the validation result. A null difference is neither an automatic rejection nor an automatic acceptance. A negative difference is reported in full with its interval. No futility rule applies at revision 0.9.1; a futility rule would have to be prespecified, with its own effect on confirmation power, before any confirmation outcome exists. The validation difference is never reported as a confirmatory efficacy result.

**ICC estimation uncertainty.** `rho_hat` from 28 issuers is noisy, and substituting that point estimate into a sample-size formula does not guarantee 80 per cent confirmation power. The policy in section 2 of the validation specification is the response: each estimate moves up to the next planning cell with a 0.05 allowance before C is computed, and any move out of the grid stops the process. The residual risk is reported, not assumed away. The gate record states `s_hat`, `rho_hat`, `s_plan`, `rho_plan`, R, `binding`, C, and the raw-estimate requirement or its `infeasible` or `unsupported` mark.

Ordinary item-level exact McNemar, which ignores the clusters, is a descriptive secondary analysis only. It is never the primary test. Pairing accounts for both systems answering the same question; it does not account for several questions from one issuer being correlated.

## 4.2 Selection that does not depend on Atlas

1. Eligibility and exclusion follow section 2 of the validation specification: the 11 development and 12 holdout CIKs, the 20 `phase9/sec` CIKs, the FinanceBench issuers in `artifacts/phase9_6_corpus_manifest.json`, PR #81 issuers if merged, financial SIC codes, and issuers without annual USD XBRL.
2. Rank by `sha256(seed || cik)`, seed `atl-gt-001-2026-12`. The first 50 eligible issuers are development, the next 28 validation, then confirmation in the same order at the size fixed by section 2 of the validation specification. The three sets are disjoint and their hashes are committed before gold.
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

No item is certified gold in revision 0.9.1. Certification is disabled until a trusted manifest commitment, a binding to original source bytes, a concept and period check for each printed cell, and a two-operand evidence check exist. The extract path reports consistency, and the run script must not label a consistent extract as certified. The oracle also verifies declared source hashes, so a changed payload is a source-integrity problem, not a silent pass.

If it completes, the strongest sentence is:

> On C mechanical, issuer- and period-disjoint items whose gold was derived from a printed cell and its same-accession XBRL fact, system X achieved a combined exact-answer rate of N/C, delta of D points against the frozen comparator, with an issuer-cluster 95% interval of [a, b].

C is the acquired confirmation size from section 2 of the validation specification, stated as a number in every report. `288` is never used as a fixed stand-in once C is known.

No margin is asserted in revision 0.9.1. A result is reported with its interval whatever its sign and whatever it contains. The sentence claims no superiority and no non-inferiority, because no margin, alpha split or power calculation for a margin exists in these documents.

Not permitted: "independent human verification", general financial accuracy, narrative questions, or any issuer and period outside the cohort.

## 4.6 The comparator, frozen before any scored run

The primary estimand is the paired difference against one named comparator. "The other system" is a placeholder until this section is filled in, and no scored run may start while it is a placeholder.

**Identity.** Name, vendor, model or software version, the dated API model identifier or the released build, an immutable commit or image digest, and, for open weights, the weight-file hash and the quantisation. A service that changes under the same name is not allowed: a new version is a new comparator and needs a new freeze.

**Configuration.** Temperature, top-p, maximum output tokens, seed if the interface exposes one, the hashed text of the system prompt, the retrieval strategy (none, lexical, dense or hybrid, with the index and its document set), the document set itself (the same frozen accessions, unless the record states the asymmetry), and the tool permissions (none, calculator, Python, filing search). The configuration is committed and its hash enters the freeze.

**Budget and interface.** Maximum context tokens, maximum tokens or cost per item, wall-clock cap, retry policy (how many attempts, whether a retry counts against the budget, and how the retry is recorded), and answer format (free text with a final numeric answer, or a constrained field). Both systems answer the same frozen items in the same order with the same answer budget.

**Scoring.** One correctness rule for both systems: exact value, tolerance zero for amounts, percent to two decimals half away from zero, unit stated. An abstention, an empty answer and a crash are scored as incorrect for the affected system, as in section 4.1. Citation behaviour is scored separately and never enters the primary metric.

**Selection rule.** The comparator is chosen by a written rule before any Atlas output on the validation or confirmation items is observed. The rule names the family, the reason, and the minimum strength the comparator must have: it is the strongest configuration of that family the frozen budget allows, it is not a weaker configuration of Atlas itself, and any downgrade for cost or access is recorded as a limitation with its expected direction. One comparator is frozen. A second comparator may be added later only as a labelled sensitivity analysis, and it never replaces the frozen one.

**No margin is binding.** Revision 0.9.1 asserts no non-inferiority or superiority margin in percentage points. The 0.50 percentage point figure that appears in a different evaluation is not carried into these documents and is not a threshold here. The primary quantity is the paired difference with its issuer-cluster interval, reported whatever it shows. If a margin is introduced later, the hypothesis, the alpha and the power calculation are restated and reviewed before the run; until then no threshold is claimed.

## 4.7 Small-cluster sensitivities, prespecified

Few clusters make the primary interval fragile, so three sensitivities are fixed now, before any outcome exists. They are reported beside the primary result, never in place of it.

1. **t-reference interval.** The same sandwich variance with a Student t critical value on G - 1 degrees of freedom. At 28 issuers that is 27 degrees of freedom, t = 2.052 against z = 1.960, so the interval is about 4.7 per cent wider; at 128 issuers it is 127 degrees of freedom. Both intervals are printed.
2. **Issuer-level bootstrap.** Issuers are resampled with replacement, 10,000 replications, fixed seed `atl-gt-001-2026-12`, percentile 95 per cent interval on delta. The seed and the replication count are part of the freeze, so the interval reproduces.
3. **Issuer-level contributions.** The distribution of U_g is reported, not only its sum: minimum, quartiles, maximum, the count of issuers whose items are all +1 or all -1, and the share of the variance from the three largest issuers. An issuer's variance contribution is `U_g^2`, and the three largest are taken by `U_g^2`, not by the signed `U_g`: a large negative contribution adds as much variance as a large positive one. A variance share is undefined when the total variance is zero, and it is reported as `undefined`, never as 0 or 1. One issuer that moves every item can dominate a 28-cluster variance, and the reader must see it.

Descriptive secondary statistics, including ordinary item-level exact McNemar, are labelled exploratory. They become confirmatory only if they are preregistered with a multiplicity policy in a later revision, before the run.

The planning power expression is stated in both tails: Phi(delta / SE - z) + Phi(-delta / SE - z). The second term is 6.6e-7 at 420 items under the planning alternative, so the earlier upper-tail figures are unchanged to four decimals; the expression itself now omits nothing.

## 4.8 Mandatory pre-acquisition acceptance conditions

The prospective protocol is not ready for acquisition or scored validation at revision 0.9.1. These conditions bind before any issuer is acquired, and each needs its own review:

1. **Confirmation membership after validation.** The planner must allocate confirmation issuers after the validation gate, at the C that section 2 of the validation specification computes, continuing from the ranked sequence, with no fixed confirmation block and no reserve shared across splits. The committed `POOL_SIZES` planner is a legacy offline demonstration of revision 0.6 and cannot govern revision 0.9.1 acquisition. Replacing or adapting it is a condition of acquisition, not a documentation amendment.
2. **Nuisance estimates in code.** One implementation must compute `s_hat`, `rho_hat` and C with the edge rules of section 2, and reproduce the gate record.
3. **Gate script.** One script must evaluate the ordered sequence of section 4.1.3 and emit the recorded gate record, including the label-agreement numerator and denominator and the yield denominator over attempted issuers.
4. **Comparator freeze.** Section 4.6 must be filled in with a named comparator, its configuration and its hash before a scored run.

Certification infrastructure stays a separate workstream under owner authorisation, with its four requirements unchanged: a trusted manifest commitment, a binding to original source bytes, a concept and period verification of each printed cell, and complete evidence for both operands of a derived answer. Implementing that infrastructure alone does not close the sampling and gate conditions above.

No acquisition, scored validation or certification starts while any condition above is open.
