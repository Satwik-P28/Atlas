# ATL-GT-001 validation cohort specification

Status: specification. Nothing here has been acquired, fetched or reviewed. It needs the owner approvals listed at the end.

## What the cohort is

168 items over 28 issuers, six items each. The six slots are frozen:

| Slot | Class | Question |
| --- | --- | --- |
| S1 | lookup | revenue for the fiscal year |
| S2 | lookup | net income for the fiscal year |
| S3 | lookup | total assets at the fiscal year end |
| S4 | lookup | gross profit, or operating income when gross profit is absent |
| S5 | ratio | gross margin, or operating margin when S4 used operating income |
| S6 | change | revenue change against the prior fiscal year |

A slot the deriver cannot check is not filled by a weaker item. The next issuer in rank order supplies all six of its slots instead. The cohort stops at 28 issuers with 168 checked items.

Every item carries a printed cell and the same-accession XBRL fact, and must agree exactly. That is the rule in `ATL-GT-001-MECHANICAL-GOLD.md`. The pilot had XBRL only, so it could not test that rule; this cohort does.

## How issuers are chosen, without Atlas

1. Take the SEC issuer universe from the committed `company_tickers.json` snapshot, not from anything Atlas scored.
2. Drop every CIK that appears in the answer-semantics development set or the v1 cohort. The pilot found 11 of 20 snapshot issuers in that set; a real cohort must drop them.
3. Drop financial issuers (SIC 6000-6799). Their XBRL revenue is not comparable with an industrial issuer's, and a margin on interest income is not the concept S5 asks for.
4. Rank the rest by `sha256(seed|cik)` and walk down the list.
5. Publish the seed and the resulting 28-CIK manifest, with its SHA-256, before any Atlas run.

The rank is a hash of a published seed and a CIK. It reads no Atlas output, no model, no analyst preference, no performance result. Anyone can recompute it. That is what makes the choice independent of Atlas.

## How periods are chosen

One fiscal year per issuer: the latest fiscal year that has printed and XBRL agreement, is closed at least 12 months before the freeze date, and has a prior year for S6. The period goes into the manifest with the issuer. No period is chosen after a score is seen.

The 28 issuers must cover at least three fiscal year-end months and at least two of the period strata the pilot defines (`<=2020`, `2021-2023`, `>=2024`). The pilot snapshot could not do this: 15 of its 16 itemised issuers sat at `>=2024`. The manifest is rejected if the strata rule fails.

## What the power calculation assumes

- Two independent proportions, two-sided alpha 0.05, 80% power.
- Items are clustered in issuers: intra-class correlation 0.15, design effect 1.75.
- 168 items over 28 issuers gives an effective sample of about 96 items.
- Baseline agreement is taken from the development set, not chosen after the fact.

At this size the cohort detects a difference of about **25 points** (for example 70% to 95%) with roughly 80% power. It cannot detect smaller effects.

**A 10-point effect is not detectable at this size.** Detecting 70% against 80% needs about 408 items. No result from this cohort can support a claim of a 10-point improvement, and any report that makes one is wrong.

## What the cohort cannot detect

- Per-class effects: 28 ratio items and 28 change items cannot support a class-level claim.
- Sector or industry effects: 28 issuers, one year each.
- Restatement handling: conflicts are refused, so they are absent from the scored set by design. Restatement behaviour needs a separate probe.
- Anything that needs human adjudication of ambiguity, materiality or narrative. Those questions are out of scope for the mechanical route.
- Speed or cost: this is an accuracy cohort only.

## Approval steps needed from the owner

None of these has happened. Each one either acquires data or spends human time.

1. **Approve fetching the filings for the 28 issuers.** About 112 documents (four per issuer across two years), plus the same-accession XBRL. No money, but network access, storage and a User-Agent declaration to SEC. This is the step that turns a manifest into a cohort.
2. **Approve binding the printed cells.** A person or a script must locate each printed row and cell, with the page and row label, so the second authority exists. Time only, no money.
3. **Approve the 40-item human review.** About four hours of a named reviewer at roughly six minutes per item, to check the binding and the question wording. No payment is proposed. Until it is done, no item may be called independently human-verified.
4. **Approve freezing and publishing the manifest hash** before any Atlas run on the cohort.
5. **Approve running Atlas on the cohort.** Compute only, on the owner's machine or this workspace.

The first three are the ones the instruction means by acquiring data or spending human review time. Steps 4 and 5 need approval because they commit the result to a public record before the outcome is known.

## What is already built

`docs/evaluation/cohort/cohort_author.py` implements the seed, the six slots, the strata, the refusal rule and the tie-breaks. It runs today on committed snapshots and produces 86 items over 16 issuers with a fixed hash. The same code, with `--exclude-used` and a larger issuer universe, produces this cohort once step 1 is approved.
