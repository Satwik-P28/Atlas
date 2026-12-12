# ATL-GT-001 validation cohort, revision 0.4

Status: specification. Nothing acquired, fetched or reviewed. Revision 0.2 repairs GT-B8 and GT-B9: one statistical model, one binding eligibility and split rule.

Revision 0.4 repairs the statistical finding GT-R2-B6. Section 3 now specifies a cluster-robust primary comparison with an issuer-cluster 95% interval, keeps ordinary item-level exact McNemar as a descriptive secondary analysis, states the meaning of the ICC, gives a sensitivity table over discordance and ICC, separates the planning alternative from the alternative used for the detectable effect, and points to committed code in `docs/evaluation/stats/power_calc.py` that reproduces every printed number. The 233.1-pair and 407.9-item inversion is replaced by 227.6 effective pairs, 398.3 items, and 402 items after rounding up to whole issuers. The sentence that forbade reporting an observed 10-point estimate is replaced. Revision 0.4 is offline code and documentation work only. Eligibility, rank, split membership, period, replacement and denominators are unchanged from revision 0.2. No historical pilot result, seal, manifest or fixture was touched, no filing was fetched, no gold was certified and no Atlas evaluation was run.

Revision 0.3 was a documentation correction, now superseded. Its two detectable-effect figures did not follow from the stated model. It changed nothing else.

## 1. Contents

168 items over 28 issuers, six items each. Slots are frozen: S1 revenue, S2 net income, S3 total assets, S4 gross profit else operating income, S5 margin, S6 revenue change.

Every item carries (a) a printed cell bound to page, table, row and column; (b) the same-accession XBRL fact; (c) the full fact identity: issuer, taxonomy, concept, accession, start, end, instant or duration, unit, scope and dimensions. Printed and XBRL must agree exactly. An issuer that cannot fill all six checked slots is skipped whole, and the next issuer in rank order supplies six. The count of skipped issuers is reported. An item is never downgraded to a weaker slot.

## 2. One binding rule

This section is the single source of truth. The protocol points here and adds nothing.

**Eligibility.** Take the SEC issuer universe from the committed `company_tickers.json`. Drop: every CIK in the answer-semantics development set or v1 cohort; every CIK in `fixtures/phase9/sec/`; every FinanceBench issuer in `artifacts/phase9_6_corpus_manifest.json`; any PR #81 issuer if it merges; every financial issuer (SIC 6000-6799); every issuer without annual XBRL in USD for the chosen year.

**Rank.** `order = sha256(seed || cik)`, seed `atl-gt-001-2026-12`, ascending. Walk the list. The rank reads no Atlas output, no model, no score, no analyst judgement.

**Split membership.** The first 50 eligible issuers form development (300 items). The next 28 form validation (168). The next 48 form confirmation (288). Blocks are disjoint by construction and their SHA-256 is published before any run. No issuer is reused across splits, and no period is shared by two splits through the same issuer.

**Period.** One fiscal year per issuer: the latest year that has printed and XBRL agreement, closed at least 12 months before the freeze, and a prior year in the same accession for S6. The same rule applies to all three splits. There is no split-specific year.

**Replacement.** An issuer that cannot fill six checked slots is removed and the next issuer in rank order takes its place. Issuers do not share split membership after replacement. The number removed and the number ranked are both reported.

**Denominators.** The denominator of an accuracy rate is the number of items drawn for that split before the run. A slot that could not be filled is not drawn, so it is yield, not failure, and is reported separately. A system that abstains, errors or crashes counts as incorrect. A complete-case rate is a labelled sensitivity analysis only.

## 3. The statistical model, used everywhere

The primary comparison is a **cluster-robust test on the paired difference**. Both systems answer the same items, and the items cluster in issuers.

For item i, d = +1 when Atlas is correct and the other system is wrong, -1 when the other system is correct and Atlas is wrong, and 0 when the two agree. Then delta is the mean of d. Its standard error is the issuer-cluster (linearisation) sandwich variance, computed from each issuer's total of (d - delta); the 95% interval is delta +/- 1.96 standard errors. The test is the corresponding score/Wald z test. No exactness is claimed, and no item-level independence is assumed. Ordinary item-level exact McNemar, which ignores the clusters, is a descriptive secondary analysis only.

rho is the intra-issuer correlation of d inside one issuer. It is a nuisance planning parameter, estimated from the validation split, not a fixed truth. With six items per issuer, DE = 1 + 5 rho.

- Two-sided alpha 0.05, power 0.80.
- Six items per issuer, rho 0.15, design effect 1.75.
- Total discordance s = p10 + p01 = 0.30 for planning.
- 168 items over 28 issuers (effective 96) detect about **15.1 points** at 80% power.
- 288 items over 48 issuers (effective 164.6) detect about **11.7 points**.
- 10 points needs **398.3 items**, that is 66.4 issuers, rounded up to **67 issuers, 402 items**. Recruitment is rounded to 70 issuers, 420 items.

The two detectable-effect figures are conditional planning approximations under the convention in section 3.1, not detection thresholds. An observed effect smaller than the figure can occur, and it is reported with its interval. `docs/evaluation/stats/power_calc.py` produces every number in this section; run `python3 docs/evaluation/stats/power_calc.py`.

### 3.1 One reproducible calculation, and the two alternatives

**Planning alternative, for sample size only.** s = 0.30 and delta = 0.10, so p10 = 0.20, p01 = 0.10 and the asymmetry share p10 / s is 2/3. With item variance v = (s - delta^2) / n and SE = sqrt(DE v), n = DE (z_a + z_b)^2 (s - delta^2) / delta^2 = 398.3 items = 66.4 issuers. Rounded up to whole issuers of six: 67 issuers, 402 items, where power is 0.804.

**Detectable-effect alternative.** s stays at 0.30 and delta varies, so p10 = (s + delta) / 2, p01 = (s - delta) / 2 and the asymmetry share varies. Then delta = sqrt((z_a + z_b)^2 DE s / (n + (z_a + z_b)^2 DE)). At 168 items this is 15.1 points; at 288 items 11.7 points.

A fixed total discordance and a fixed asymmetry share cannot both hold while delta varies. Revision 0.3 fixed both, which is why its printed figures did not follow from its own model. Revision 0.2 and 0.3 printed 233.1 effective pairs and, by multiplying by 1.75, 407.9 items. No committed code reproduces that inversion. This calculation gives 227.6 effective pairs and 398.3 items, and 402 is that number rounded up to 67 whole issuers. The 420-item recruitment target covers the rounding and the range of the sensitivity table. Revision 0.3's 15.5 and 11.9 points, and revision 0.2's 12 and 9, are retired. Every printed figure is a planning approximation, never a detection threshold.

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

1. **Fetch the validation filings.** 28 issuers, about 112 documents across two years, plus same-accession XBRL. No money; network, storage, SEC User-Agent, ten requests per second. Confirmation later needs 48 more issuers.
2. **Bind the printed cells.** Page, table, row, column and scale for each of 168 items. Time only.
3. **Run the 40-item human review.** About four hours at six minutes each. No payment. Until it is done, no item is independently human-verified.
4. **Freeze and publish the manifest hash** before any Atlas run.
5. **Run Atlas on the cohort.** Compute only.

## 6. What is built

`cohort_author.py` implements the seed, slots, strata, refusal codes and tie-breaks. Revision 0.4 produces 88 provisional items over 16 issuers with hash `58dd9f2ac7113425fcaec14bc44961079a160261413061207aa7be30e56af56a`; that result is recorded in `ATL-GT-001-PILOT-REPORT-0.4.md`. The revision-0.2 hash `5c195ae76d51f7d8f9b07f2267c0ece9291ddf1e33e26cf5dc73615d348230ed` stays in its own report, which is a historical result and is unchanged. `cohort_oracle.py` re-derives every item without importing the authoring code and certifies none, because no sealed filing extract and no dimensional context exist. The committed snapshot also yields no eligible issuer under the binding exclusion rule, so the three pools are empty and the shortfall is reported.
