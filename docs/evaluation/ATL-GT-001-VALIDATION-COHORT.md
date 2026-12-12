# ATL-GT-001 validation cohort, revision 0.3

Status: specification. Nothing acquired, fetched or reviewed. Revision 0.2 repairs GT-B8 and GT-B9: one statistical model, one binding eligibility and split rule.

Revision 0.3 is a documentation correction. The two detectable-effect figures in section 3 did not follow from the stated model and were too optimistic; they are now 15.5 points and 11.9 points. Nothing else changed: eligibility, rank, split membership, period, replacement, denominators and the statistical model are as in revision 0.2, and no evidence, seal, manifest or committed result file was touched.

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

The comparison is **paired exact McNemar**: both systems answer the same items. Items cluster in issuers.

- Two-sided alpha 0.05, power 0.80.
- Six items per issuer, intra-issuer correlation 0.15, design effect 1 + 5 x 0.15 = 1.75.
- Discordance p10 + p01 = 0.30, with p10 = 2 x p01, so p10 = 0.20 and p01 = 0.10.
- 168 items over 28 issuers give an effective sample of 96 and detect about **15.5 points**.
- 288 items over 48 issuers give an effective sample of 165 and detect about **11.9 points**.
- 10 points needs **402 items**, which is 67 issuers at six each. Recruitment is rounded to 70 issuers, 420 items.

168 items are not reliably powered for a 10-point effect. A test that fails to detect one does not show that it is absent. The validation split is a feasibility gate and a large-effect check, not a 10-point claim. The validation split is weaker than revision 0.2 claimed: it detects about a 15-point effect, not a 12-point effect. If validation shows more discordance than assumed, the confirmation size is recomputed from validation data only, before the run, and the recomputation is recorded.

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

`cohort_author.py` implements the seed, slots, strata, refusal codes and tie-breaks. On the committed snapshot it produces 88 provisional items over 16 issuers with hash `5c195ae76d51f7d8f9b07f2267c0ece9291ddf1e33e26cf5dc73615d348230ed`. `cohort_oracle.py` re-derives every item without importing the authoring code and certifies none, because the snapshot has no printed cells and no dimensional context.
