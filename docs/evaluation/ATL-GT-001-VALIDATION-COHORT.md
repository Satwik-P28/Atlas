# ATL-GT-001 validation cohort, revision 0.9.1

Status: specification. Nothing acquired, fetched or reviewed. Revision 0.2 repairs GT-B8 and GT-B9: one statistical model, one binding eligibility and split rule.

Revision 0.4 repairs the statistical finding GT-R2-B6. Section 3 now specifies a cluster-robust primary comparison with an issuer-cluster 95% interval, keeps ordinary item-level exact McNemar as a descriptive secondary analysis, states the meaning of the ICC, gives a sensitivity table over discordance and ICC, separates the planning alternative from the alternative used for the detectable effect, and points to committed code in `docs/evaluation/stats/power_calc.py` that reproduces every printed number. The 233.1-pair and 407.9-item inversion is replaced by 227.6 effective pairs, 398.3 items, and 402 items after rounding up to whole issuers. The sentence that forbade reporting an observed 10-point estimate is replaced. Revision 0.4 is offline code and documentation work only. Eligibility, rank, split membership, period, replacement and denominators are unchanged from revision 0.2. No historical pilot result, seal, manifest or fixture was touched, no filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.5 answers the GT-R3 review. **Certification is disabled**: the extract path reports consistency only, because no trusted manifest commitment, no binding to original source bytes, no concept binding of a printed cell and no two-operand evidence exist yet. The primary inference is the empirical issuer-cluster sandwich, specified with a worked example and edge rules; the planning interval is renamed and kept separate. The 420-item claim is corrected: it covers the reference scenario and the rounding, not the sensitivity range, whose largest condition needs 768 items. Power is labelled an approximate normal-theory calculation. The question templates state the period end only. The acceptance cutoff is one strict UTC instant: the whole cutoff day is excluded, the full timestamp is compared, and a date-only payload falls back to the start of its date. The concept-to-tag pair is explicit, and the oracle recomputes the chosen accession. Revision 0.5 is offline work only: no filing was fetched, no gold was certified, no Atlas evaluation ran, and no historical pilot report, seal or fixture was changed.

Revision 0.9.1 is a consistency amendment for the GT-M9 review. Step 1 of the validation gate no longer requires nonzero variance: it checks source integrity, frozen identities, record completeness and issuer membership, and the statistical variance stops belong to step 4, where `too_few_clusters`, `nuisance_estimate_undefined` and `zero_sandwich_variance` are recorded separately. Section 2 now states that the gate stops on zero sandwich variance, and it separates a capacity stop, which a larger budget can resolve, from a statistical stop, which it cannot. Three rho 0.00 sensitivity rows are named, not two. No estimator, threshold, historical cohort, oracle, certification rule or confirmation-size calculation changed.

Revision 0.9 answers the GT-M8 review. Section 2 separates two quantities that were conflated: an undefined ICC, now defined only by a zero denominator or a non-finite input, and a zero issuer-cluster sandwich variance, which is a separate stopping rule and is labelled as such. Section 2 also stops conditioning the recalculation on the gate having passed, because the gate needs the computed size for its own capacity check. Section 3.2 marks the rho 0.00 rows as illustrations, since the planning rule cannot select them. No estimator, threshold, historical cohort, oracle, certification rule or accepted confirmation-size calculation changed, and nothing was acquired or certified. Budget spent is $0.

Revision 0.8 answers the GT-M7 review. Section 2 states C as an explicit maximum of the 288-item floor and the computed requirement, defines the discordance and ICC estimates with their edge rules, separates attempted from accepted issuers, applies the no-score rule to every unsuccessful stopping condition, and calls the capacity proposed rather than approved. Several permitted planning cells need fewer than 288 items, so the floor is now part of the calculation and not a claim about it. Section 3.1 corrects the opposite-tail probability from 6.6e-5 to 6.6e-7. Section 6 records that the committed planner is a legacy offline demonstration that cannot govern revision 0.8 acquisition. No estimator, cohort rule, eligibility rule, test, historical report, seal or fixture and no certification boundary changed, and nothing was acquired. Budget spent is $0.

Revision 0.7 is a methodology amendment for the GT-M review. Section 2 now holds one binding confirmation-size policy in place of the fixed 48-issuer, 70-issuer and 420-item figures that contradicted each other: a 288-item floor, a deterministic recalculation from the validation split, a proposed ceiling of 768 items and 128 issuers, the recruitment order and the insufficient-yield stopping rule. Section 5 states the same quantity. No estimator, cohort rule, eligibility rule, test, historical report, seal or fixture and no certification boundary changed, and nothing was acquired.

Revision 0.6.3 corrects one contradictory paired-outcome sentence in section 3. Documentation only. No estimator, cohort implementation, test, eligibility rule, historical artifact or certification policy changed.

Revision 0.6.1 repairs implementation defects only: every declared input is hashed and the same bytes are parsed, an unreadable source is one error per issuer, a non-finite value or a malformed row field is a structural source error, an entirely missing record set is an integrity failure, exclusion provenance follows the input path, a malformed acceptance stamp is unusable, and an out-of-range offset is refused. No model, cohort rule, eligibility policy or certification boundary changed.

Revision 0.6 is one narrow pass on the GT-R4 findings. The interval is described exactly as implemented: a normal-reference Wald interval with a finite-cluster variance correction, not a t interval on G - 1 degrees of freedom. The denominator is frozen: an abstention, a crash or an empty answer is an outcome, a missing record is an integrity failure, and complete-case analysis is a labelled sensitivity result. Zero variance is `not_established`, not zero uncertainty. The period rule is enforced in authoring selection with a date-based twelve-month test and a stated leap-day rule. Acceptance instants are parsed and compared as times, and one accession-level rule is reproduced in both paths. Only original annual 10-K filings are eligible. The result is an offline provisional cohort-construction framework; it certifies nothing.

## 1. Contents

168 items over 28 issuers, six items each. Slots are frozen: S1 revenue, S2 net income, S3 total assets, S4 gross profit else operating income, S5 margin, S6 revenue change.

Every item carries (a) a printed cell bound to page, table, row and column; (b) the same-accession XBRL fact; (c) the full fact identity: issuer, taxonomy, concept, accession, start, end, instant or duration, unit, scope and dimensions. Printed and XBRL must agree exactly. An issuer that cannot fill all six checked slots is skipped whole, and the next issuer in rank order supplies six. The count of skipped issuers is reported. An item is never downgraded to a weaker slot.

## 2. One binding rule

This section is the single source of truth. The protocol points here and adds nothing.

**Eligibility.** Take the SEC issuer universe from the committed `company_tickers.json`. Drop: every CIK in the answer-semantics development set or v1 cohort; every CIK in `fixtures/phase9/sec/`; every FinanceBench issuer in `artifacts/phase9_6_corpus_manifest.json`; any PR #81 issuer if it merges; every financial issuer (SIC 6000-6799); every issuer without annual XBRL in USD for the chosen year.

**Rank.** `order = sha256(seed || cik)`, seed `atl-gt-001-2026-12`, ascending. Walk the list. The rank reads no Atlas output, no model, no score, no analyst judgement.

**Split membership.** The first 50 eligible issuers form development (300 items). The next 28 form validation (168). Confirmation follows at size C, fixed by the policy below, and the ranked list continues from there. Blocks are disjoint by construction and their SHA-256 is published before any run. No issuer is reused across splits, and no period is shared by two splits through the same issuer.

**Confirmation size.** One policy fixes C. No other number binds.

1. **Floor.** C is at least 288 items, that is 48 issuers. This is a bound on C itself, not a separate check after the computation; step 7 puts it inside the calculation.
2. **Planning estimates.** `s_hat` is the observed total discordance: the mean of `|d|` over all 168 validation items, where `d` is the paired difference of section 3. `rho_hat` is the one-way random-effects method-of-moments estimate of the intra-issuer correlation of `d` for six equal-sized items per issuer: `rho_hat = (MSB - MSW) / (MSB + (m - 1) * MSW)` with `m = 6`, where MSB and MSW are the between-issuer and within-issuer mean squares of `d`. The design is balanced, so each mean square is computed from the same number of items per issuer. Balance does not prevent a zero denominator, so it does not guarantee that the estimate is defined. No item is dropped from either estimate. Both are nuisance planning quantities and neither is a reported result.
3. **The ICC domain.** The raw estimates are always reported. An ICC is **undefined** only in two cases: the denominator `MSB + 5 * MSW` is zero, which needs both mean squares to be zero, or an input to the estimator is not finite. Otherwise the estimate is defined, including a negative value. A negative `rho_hat` stays negative in the record and is clipped to `max(rho_hat, 0)` for planning only.
4. **Zero sandwich variance is a different quantity.** It is the observed variance of the paired difference, not the ICC, and the two can disagree. Take issuers whose items are all `(-1, 0, 0, 0, 0, +1)`. The between-issuer mean square is 0, the within-issuer mean square is 0.4, the ICC is `(0 - 0.4) / (0 + 5 * 0.4)` = -0.20 and the issuer-cluster sandwich variance is 0. The ICC is defined there. The gate stops when the observed sandwich variance is exactly zero, and that stop is recorded as `zero_sandwich_variance`: a decision rule, not a statement that the ICC is undefined. Only a zero denominator or a non-finite input is recorded as `nuisance_estimate_undefined`. Neither an undefined estimate nor a zero variance is ever read as zero uncertainty.
5. **Infeasible and unsupported raw requirements.** If `s_hat` < 0.10, the ten-point alternative is infeasible at the raw estimate because `p01 = (s_hat - 0.10) / 2` would be negative: the raw requirement is reported as `infeasible` and is not computed. A raw estimate outside the domain `required_items` supports is reported as `unsupported` in the same way. A raw-estimate value never replaces the planning cell, so C stays defined even when the raw requirement is not.
6. **Recalculation.** It runs after steps 1 and 2 of protocol section 4.1.3 and before any confirmation issuer is acquired. It does not wait for the gate to pass: the gate needs the computed size for its own capacity check, so a rule that waited for the gate would depend on itself. Each estimate moves up to the next planning cell: `s_plan` is the smallest value in {0.20, 0.30, 0.40} that is at least `s_hat` + 0.05, and `rho_plan` is the smallest value in {0.00, 0.15, 0.30} that is at least `max(rho_hat, 0)` + 0.05. The 0.05 is a conservative allowance for estimation error on 28 issuers, not a confidence bound. The grid minimum is 0.20 for `s_plan`, so the planning cell is always inside the domain `required_items` supports.
7. **Computation.** With `R = required_items(delta=0.10, discordance=s_plan, rho=rho_plan).items` from `stats/power_calc.py`, rounded up to whole issuers of six, the binding size is `C = max(288, R)`. The floor is part of the calculation: a permitted cell can give R below 288, and s 0.20 with rho 0.15 gives 264, so C is 288 there. The rho 0.00 rows of the sensitivity table would give 150, 228 and 312; they are illustrations, because section 3.2 explains that the planning rule cannot select rho 0.00. `confirmation_items` computes this maximum. The gate record states `s_hat`, `rho_hat`, `s_plan`, `rho_plan`, R, `binding` as `floor` or `calculation`, C, the raw-estimate requirement or its `infeasible` or `unsupported` mark, and the commit that produced them.
8. **No reserve rounding.** C is acquired as computed. There is no 70-issuer or 420-item target: 420 items is a power illustration, not a recruitment quantity.

**Proposed acquisition capacity, not authorised.** No approval has occurred. The capacity proposed for owner authorisation is at most 128 attempted issuers and 768 items, zero dollars, one original annual 10-K per issuer plus its same-accession XBRL, and the SEC fair-access limit of ten requests per second. The issuer cap limits attempts, not accepted issuers: 128 attempts give 768 items only at a 100 per cent authoring yield, and give 612 items at 80 per cent and 462 items at 60 per cent. The cap is therefore a budget limit and not an assurance that 768 items can be recruited. 768 is the largest requirement inside the planning grid s <= 0.40 and rho <= 0.30; it is not a general ceiling on harder data. Two kinds of stop are kept apart. A **capacity stop** occurs when C exceeds 768 items; only the owner can resolve it, by authorising a larger budget before any confirmation item is acquired. A **statistical stop** occurs when `s_hat` + 0.05 > 0.40, when `max(rho_hat, 0)` + 0.05 > 0.30, when `rho_plan` cannot be assigned, when an estimate is undefined, or when the observed sandwich variance is zero; it needs a methodology review, and increasing the budget cannot repair an undefined ICC. No automatic expansion above 768 items is permitted.

**Recruitment order and stopping rule.** Confirmation issuers are taken in rank order from the position after the last validation issuer, each with six checked slots and the replacement rule below. An issuer is attempted when its authoring starts and accepted when it fills all six checked slots; the two counts are recorded separately. Acquisition stops at the first of: C items accepted; the ranked eligible list exhausted; 128 issuers attempted; or an evidence-integrity failure. **If acquisition stops for any reason other than reaching C accepted items, no scored confirmation run starts.** A short cohort is never scored, whether the stop is exhaustion, the attempt cap, a shortfall from an integrity failure or any other unsuccessful condition. The shortfall C minus accepted items is reported with the yield per attempted issuer. No issuer is taken from outside the ranked list, no eligibility rule is relaxed and no slot is downgraded to reach C.

**Period.** One fiscal year per issuer: the latest year that has printed and XBRL agreement, closed at least 12 months before the freeze, and a prior year in the same accession for S6. The same rule applies to all three splits. There is no split-specific year. The twelve-month test is a date comparison against the same calendar date one year before the freeze, with Feb 29 mapping to Feb 28. Only original annual 10-K filings are eligible; an amendment is outside the scored population, and that restricted policy does not resolve amendment authority.

**Replacement.** An issuer that cannot fill six checked slots is removed and the next issuer in rank order takes its place. Issuers do not share split membership after replacement. The number removed and the number ranked are both reported.

**Denominators.** The denominator of an accuracy rate is the number of items drawn for that split before the run. A slot that could not be filled is not drawn, so it is yield, not failure, and is reported separately. A system that abstains, errors or crashes counts as incorrect: the failed system receives an incorrect outcome, but the paired difference for that item is -1, 0 or +1 depending on whether the other system also failed. A complete-case rate is a labelled sensitivity analysis only. A planned item count is a numerical safeguard, not a record-identity check, so count matching does not prevent every missing-record scenario; enforcing record identity belongs to the evaluation ingestion, which does not exist yet.

## 3. The statistical model, used everywhere

The primary comparison is a **cluster-robust test on the paired difference**. Both systems answer the same items, and the items cluster in issuers.

For item i, d = +1 when Atlas is correct and the other system is wrong, -1 when the other system is correct and Atlas is wrong, and 0 when the two agree. Then delta is the mean of d.

The primary inference is the **empirical issuer-cluster sandwich**. For issuer g, U_g is the sum over its items of (d - delta). Then Var(delta) = G / (G - 1) * sum over g of U_g^2 / n^2, with G issuers, n items and the finite-cluster correction G / (G - 1). The interval is a **normal-reference Wald interval** with that corrected variance: the critical value is z, and G - 1 is used only in the variance correction, not as degrees of freedom. Twenty-eight issuers is few, so the validation interval describes precision only.

Every drawn item stays in the denominator. An abstention, crash or empty answer is scored as incorrect for the affected system. The paired difference is +1 when only system A is correct, -1 when only system B is correct, and 0 when both systems have the same correctness outcome. Every frozen item remains in the primary analysis. A missing evaluation record is an evidence-integrity failure that stops the primary analysis. Complete-case analysis is a labelled sensitivity result only. Zero observed variance reports `significance: not_established` and is not evidence of zero population uncertainty.

The planning interval uses the assumed ICC and total discordance, not issuer-level data, so it cannot separate two datasets with the same discordance and effect. It sizes a split and is never reported as the result. No exactness is claimed, and no item-level independence is assumed. Ordinary item-level exact McNemar, which ignores the clusters, is a descriptive secondary analysis only.

rho is the intra-issuer correlation of d inside one issuer. It is a nuisance planning parameter, estimated from the validation split, not a fixed truth. With six items per issuer, DE = 1 + 5 rho.

- Two-sided alpha 0.05, power 0.80.
- Six items per issuer, rho 0.15, design effect 1.75.
- Total discordance s = p10 + p01 = 0.30 for planning.
- 168 items over 28 issuers (effective 96) detect about **15.1 points** at 80% power.
- 288 items over 48 issuers (effective 164.6) detect about **11.7 points**. This is the confirmation floor, not its size: C is fixed in section 2.
- 10 points needs **398.3 items**, that is 66.4 issuers, rounded up to **67 issuers, 402 items**. Under the planning alternative, 420 items give 82 per cent power; 420 was printed as a recruitment target in earlier revisions and is not one now, because the size policy in section 2 has no reserve rounding.

The two detectable-effect figures are conditional planning approximations under the convention in section 3.1, not detection thresholds. An observed effect smaller than the figure can occur, and it is reported with its interval. `docs/evaluation/stats/power_calc.py` produces every number in this section; run `python3 docs/evaluation/stats/power_calc.py`.

### 3.1 One reproducible calculation, and the two alternatives

**Planning alternative, for sample size only.** s = 0.30 and delta = 0.10, so p10 = 0.20, p01 = 0.10 and the asymmetry share p10 / s is 2/3. With item variance v = (s - delta^2) / n and SE = sqrt(DE v), n = DE (z_a + z_b)^2 (s - delta^2) / delta^2 = 398.3 items = 66.4 issuers. Rounded up to whole issuers of six: 67 issuers, 402 items, where power is 0.804.

**Detectable-effect alternative.** s stays at 0.30 and delta varies, so p10 = (s + delta) / 2, p01 = (s - delta) / 2 and the asymmetry share varies. Then delta = sqrt((z_a + z_b)^2 DE s / (n + (z_a + z_b)^2 DE)). At 168 items this is 15.1 points; at 288 items 11.7 points.

A fixed total discordance and a fixed asymmetry share cannot both hold while delta varies. Revision 0.3 fixed both, which is why its printed figures did not follow from its own model. Revision 0.2 and 0.3 printed 233.1 effective pairs and, by multiplying by 1.75, 407.9 items. No committed code reproduces those estimates; they are recorded as superseded planning estimates, not as mathematically impossible ones under every convention. This calculation gives 227.6 effective pairs and 398.3 items, and 402 is that number rounded up to 67 whole issuers. The 420-item illustration covers the reference scenario and that rounding, not the sensitivity range. Revision 0.3's 15.5 and 11.9 points, and revision 0.2's 12 and 9, are retired. Every printed figure is a planning approximation, never a detection threshold. Power is the complete two-sided expression Phi(delta / SE - z) + Phi(-delta / SE - z), an approximate normal-theory calculation. The opposite tail is 6.6e-7 at 420 items under the planning alternative, so both expressions agree to four decimals at the planning point.

### 3.2 Sensitivity

The script prints this table. Effects are in percentage points. The last three columns are the effective pairs, items and issuers needed for a ten-point effect.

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

The table is a range, not a guarantee. Three conditions need more than 420 items: 0.30 with rho 0.30 needs 570, 0.40 with rho 0.15 needs 540, and 0.40 with rho 0.30 needs 768. The grid ends at s 0.40 and rho 0.30, so 768 is the largest requirement inside the grid and not a general ceiling on harder data. Only the reference row sits at 402, inside 420.

**The rho 0.00 rows are illustrations.** A clipped ICC plus the 0.05 allowance is at least 0.05, and the smallest planning cell that satisfies it is 0.15, so the planning rule in section 2 cannot select rho 0.00. The three rho 0.00 rows show the formula at that value; they are not reachable planning cells.

Rule: if the validation split shows more discordance or more ICC than assumed, the confirmation size is recomputed from validation data only, before the run, and the recomputation is recorded.

The 168-item validation split is not reliably powered to detect a true ten-percentage-point improvement under the stated planning assumptions. Observed effect estimates, including estimates of ten percentage points or less, will be reported with issuer-cluster-aware uncertainty intervals. Failure to detect an effect does not establish its absence.

## 4. What the cohort cannot detect

- Per-class effects: 28 ratio items and 28 change items.
- Sector effects: 28 issuers, one year each.
- Restatement behaviour: vintages that disagree are preserved and flagged, not scored as a separate class.
- Any semantic question that needs a human decision about definition, scope or materiality.
- Speed, cost or latency.
- General filing-question answering. Six filled slots per issuer selects issuers with simple standard-taxonomy facts; any claim is conditional on mechanical authorability. Both authoring yield and accuracy conditional on eligibility must be reported.

## 5. Approvals needed from the owner

None has happened. Each acquires data or spends human time.

1. **Fetch the validation filings.** 28 issuers, about 112 documents across two years, plus same-accession XBRL. No money; network, storage, SEC User-Agent, ten requests per second. Confirmation later needs C / 6 accepted issuers, from section 2: at least 48, from at most 128 attempted issuers. That capacity is proposed, not authorised.
2. **Bind the printed cells.** Page, table, row, column and scale for each of 168 items. Time only.
3. **Run the 40-item human review.** About four hours at six minutes each. No payment. Until it is done, no item is independently human-verified.
4. **Freeze and publish the manifest hash** before any Atlas run.
5. **Run Atlas on the cohort.** Compute only.

## 6. What is built

`cohort_author.py` implements the seed, slots, strata, refusal codes and tie-breaks. Revision 0.6.1 keeps the same cohort output; it repairs the oracle, the estimator's planned-count order, the provenance record and the timestamp parsers. Revision 0.6 produces 88 provisional items over 16 issuers with hash `03a51dad74005cfade32e9fee0f7811753e3fff1df73334ab03a9e1bb02273c5`; the revision-0.5 hash `61aa5a8e550a6ae339839a87b5696b179fb4883331cf39e29f317269a05c1219`; the revision-0.4 hash `58dd9f2ac7113425fcaec14bc44961079a160261413061207aa7be30e56af56a` and the revision-0.2 hash `5c195ae76d51f7d8f9b07f2267c0ece9291ddf1e33e26cf5dc73615d348230ed` stay in their own reports, which are historical results and are unchanged. `cohort_oracle.py` re-derives every item, rejects an incompatible unit instead of filtering it, binds the question name and the issuer CIK to the source payload, pairs each concept with its tag, recomputes the chosen accession, and certifies nothing, because certification is disabled. The committed snapshot also yields no eligible issuer under the binding exclusion rule, so the three pools are empty and the shortfall is reported. `prospective_plan` is the recruitment path: it reads the `company_tickers.json` universe, rebuilds the prior-cohort, `phase9/sec` and FinanceBench exclusions from committed evidence, records PR #81 as `not_merged`, marks unknown fact eligibility as unverified, and reports its input provenance. The authoring period loop calls the twelve-month rule, acceptance requires the exact six unique slots, and rejected candidates keep their refusals. `recruit` consumes the prospective plan when a universe file exists and records `plan_source`; with the committed snapshot it records `snapshot`.

**The committed planner is legacy, and it cannot govern acquisition.** `cohort_sources.POOL_SIZES` still fixes confirmation at 48 issuers, both planning paths still cut a fixed confirmation block, and `fill_pool` still processes the three pools against one shared reserve. That is a revision-0.6 offline demonstration of the pool mechanism. It does not implement section 2, where membership follows validation at the computed size C, and it is not an acquisition instrument for revision 0.9.1. Replacing or adapting it is a mandatory pre-acquisition acceptance condition, listed in protocol section 4.8: confirmation membership must be allocated after the validation gate, at the C that section 2 computes, continuing from the ranked sequence. No confirmation issuer may be acquired while the planner contradicts section 2.
