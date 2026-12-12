# ATL-GT-001 -- part 4: prospective protocol with splits

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). All items are mechanically derived,
so size is limited by engineering, not money.

## 4.1 Splits, fixed before authoring

| Split | Items | Issuers | Use | Inference |
| --- | --- | --- | --- | --- |
| Development | 300 | 50 | build and debug; error analysis | none, descriptive |
| Validation | 168 | 28 | one gate check; estimate discordance and ICC | detects 25 points at about 80% power |
| Confirmation | 288 | 48 | one scored run, reported whatever it shows | detects 15 points at 82% power |

Assumptions: two-sided exact McNemar, alpha 0.05, power 0.80, discordant rates
p10 = 2 x p01, 6 items per issuer, intra-issuer correlation 0.15, so design effect
1 + 5 x 0.15 = 1.75. Items needed before the design effect: 5 points 469, 10 points 234,
15 points 155, 20 points 116, 25 points 92. After it: 820, 408, 271, 202, 161.

**State the limit.** A 10-point effect needs 408 items after clustering (70 issuers). This
plan does not buy that. If validation shows more discordance than assumed, the confirmation
size is recomputed **before** the run from validation data only, and the recomputation is
recorded. If it shows less, the study is underpowered and must say so.

## 4.2 Selection that does not depend on Atlas

1. Draw issuers by a committed rule: `order = sha256(seed || cik)`, seed
   `atl-gt-001-2026-12`, first N that pass the filters. No model, resolver or difficulty
   judgement.
2. **Exclude every used issuer**: the 11 development and 12 holdout issuers in
   `fixtures/answer_semantics/`, the 20 in `fixtures/phase9/sec/`, the FinanceBench issuers in
   `artifacts/phase9_6_corpus_manifest.json`, and any PR #81 issuer if it merges. A committed
   script does the set comparison and its result is committed.
3. **Assign periods before the draw**: development 2019-2021, validation 2023, confirmation
   2024-2025. 2022 is skipped because cohort v1 used it.
4. Six fixed slots per issuer in a fixed concept order: revenue; net income; total assets;
   gross profit else operating income; one ratio; one period change. An unfillable slot is
   recorded with a code and is **not** replaced by a hand-picked question.
5. Questions are templated from the printed label and period end. They never name a row
   label, column, tag, accession or table number.
6. Item selection reads only filings, facts and the slot rule, never an Atlas output, score,
   ranking or error list.

## 4.3 Awkward cases

| Case | Rule |
| --- | --- |
| Amendment / restatement | Level items are accession-scoped and use the original 10-K. A pre-drawn vintage stratum (>= 12 confirmation items) names two accessions; the latest acceptance strictly before the cutoff governs. A 10-K/A accepted after the cutoff is invisible. Form and acceptance time are recorded. |
| Segment scope | Level facts use undimensioned consolidated facts only. Segment-share items name the axis and divide by the consolidated parent from the same accession. Changed segment membership excludes the item, counted. |
| Currency | `USD` only. Non-USD is excluded with code `non_usd`, counted, reported. No FX conversion. |
| Units and scale | Scale from the banner; an unrecognised banner refuses (`unit_unresolved`). Percent answers are exact ratios x 100 to two decimals; tolerance zero. |
| Fiscal boundaries | Every question states the period end date. A 52/53-week year is allowed when the XBRL `end` matches exactly. The issuer fiscal label is never the key. |
| Unanswerable | Structural absence only, proven by exhaustive search, at most one probe per issuer, pre-drawn. Definitional ambiguity is a separate class (`ambiguous`), not a refusal. |
| Inconsistent gold | printed != XBRL, or two distinct dimensional facts: excluded from every denominator, counted, never repaired. |
| Missing data | Error items stay in the denominator with no credit. Complete-case results are a labelled sensitivity analysis only. |

## 4.4 Freeze and one run

Commit order: `protocol` -> `gold` (items, values, facts, exclusions) -> `freeze` (SHA-256 of
every input, code file and issuer set) -> `run`. The run script refuses unless every hash
matches, the tree is clean and no first-run artifact exists. One scored run; labels then
freeze forever. Later defects get a sensitivity table, not a new headline.

## 4.5 What confirmation may claim

If it completes, the strongest sentence is:

> On 288 mechanical, issuer- and period-disjoint items whose gold was derived by two
> independent computations from the filing and its same-accession XBRL, system X achieved a
> combined exact-answer rate of N/288 with an issuer-cluster 95% interval of [a, b].

Not permitted: "independent human verification", general financial accuracy, narrative
questions, or any issuer and period outside the cohort.
