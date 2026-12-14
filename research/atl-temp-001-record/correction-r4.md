# ATL-TEMP-001 — correction of the sealed-run result description

| Field | Value |
| --- | --- |
| Record | ATL-TEMP-001, addendum r4 |
| Date | 2026-12-14 |
| Sealed run | commit `d2694123f44cea3b1ea9731ad6f77f7603882bfe`, `Atlas-development`, branch `research/atl-temp-001` |
| Review | `39098d1be50dc56ce4619ba51699f97d8901bafb`, `Satwik-P28/Atlas`, branch `review/atl-temp-001`, file `research/atl-temp-001-review.md` |
| Supersedes | the result wording in commit `ea2ebc83` and in the summary file `sealed-m1-run.json` (6,197 bytes) |
| Rule runs | one. M1 was not run again for this addendum, and will not be. The set is spent. |
| `main` | untouched, `3469525f49ad660493fd9c289dc0d02ff9535d95` before and after. |

The review returned **CHANGES REQUIRED**. This addendum makes the changes it asks for that do
not need a new run. It adds no number from the sealed set.

## 1. The only permitted description of the result

The record now uses this sentence, and no other, for the result:

> One run of M1 on 180 generated questions over 90 unseen filings, against a random
> 10-document order, where every question states the target year, raised `document@1` from
> 20/180 to 63/180; this is a gain over a random list, not over Atlas or BM25, and it is not
> independent confirmation.

The following statements are withdrawn and must not be repeated:

* that the run is an improvement over retrieval;
* that it confirms the exposed-set result in the strong sense;
* that it reproduces or approaches the exposed `0.7589` baseline;
* that evidence is harmed by the rule on this set;
* that "0 broken" shows the rule is safe.

## 2. What the numbers are, and what they are not

| Endpoint | Baseline | After | Δ pp | Status |
| --- | --- | --- | --- | --- |
| `document@1` | 20/180 = 0.1111 | 63/180 = 0.3500 | +23.8889 | REVIEWED |
| `mrr` | 0.3093 | 0.4677 | +15.8413 | PUBLISHED |
| `ev@1` | 19/180 = 0.1056 | 62/180 = 0.3444 | +23.8889 | REVIEWED |
| `ev@5` | 90/180 = 0.5000 | 98/180 = 0.5444 | +4.4444 | REVIEWED |
| asked-older `document@1` | 13/120 | 43/120 | +25.0 | REVIEWED from the full output |
| asked-older `ev@5` | 61/120 | 66/120 | +4.1667 | REVIEWED from the full output |

The baseline is **not** a retrieval baseline. The candidate list of every question is ordered by
`sha256("{question_id}:{accession}")`, a deterministic pseudo-random sort. A random 10-document
list puts the target first about 1 time in 10, or 18 times in 180. The measured 20 is that
number, not a ranker's number. It is not BM25, not Atlas, and not the exposed `0.7589`.

So `+23.8889 pp` is a gain over a random list. It says nothing about a deployed ranker, and it
cannot be compared with the exposed `+23.21 pp`, which was measured against Atlas retrieval.

## 3. The evidence-harm claim is not confirmed on this set

`ev@1` rose 23.9 pp and `ev@5` rose 4.4 pp, and no evidence hit was lost at either cutoff
(`@1`: 43 gained, 0 lost; `@5`: 8 gained, 0 lost). The exposed-set claim that fixing order costs
evidence (A3) therefore **fails on this set**. The record says so plainly and does not present
the run as support for A3. The cause of the reversal is the random baseline: on a random order
there is almost no evidence position to lose.

## 4. Structural limits of this set

1. **Random baseline.** The order is hash-random, so every gain is relative to chance.
2. **The year is present by construction.** The generator inserts `asked_fiscal_year` into every
   template. All 180 questions state the year because they were built that way. The 180/180
   preflight cannot fail, so it is not a finding. The set tests M1 only on the population the
   prior art selects on.
3. **0 broken is structural, not a safety result.** Each question has one target: the
   asked-year filing. M1 moves only the first candidate whose label matches the asked year. A
   target already at slot 1 is never demoted, so the `broken ≤ 3` criterion could not fail on
   this design. 0 broken is reported as a count, not as evidence.
4. **The target is not declared for 112 of 180 questions.** Those questions have more than one
   `gold_accession_numbers` entry, and the set has no `target_accession` field. The run used
   `asked_year_filing.accession` as the target. That choice was made in the record before the
   run, but the dataset itself does not declare it. 43 fixed and 0 broken are counts against
   that derived target, not against a gold document named by the set.
5. **The questions are synthetic templates.** They are five XBRL question kinds over 90 filings,
   not natural user questions. "Unseen filings" is true. "Unseen questions" is not.
6. **V3 is not met by the dataset.** See `v3-fields.md`. The run's `checks.v3_fields: true`
   refers to fields derived by the runner, not to fields in `questions.jsonl`. Read as a schema
   check on the dataset, V3 is false.

## 5. Per-question before and after ranks

The runner wrote per-question **outcomes**, not per-question ranks: `fixed_ids` (43),
`broken_ids` (0), `still_wrong_ids` (117), and the evidence flips at `@1` and `@5`. The full
8,518-byte output is published beside this file as `sealed-m1-run-full.json`, and the
asked-older `+25.0 pp` can be recomputed from it.

The numeric before rank of each target is the target's position in the recorded candidate order.
The numeric after rank is 1 for the 43 fixed questions and greater than 1 for the 117 still-wrong
questions. Ranks beyond 1 were never written to the output. To produce them, M1 must run again on
the sealed set. That is refused: the set is spent once. The write is therefore absent, and stays
absent.

## 6. The withdrawn briefing figure

A briefing figure for the ordering share of the measured loss appeared once in `d269412`, at
`research/atl-order-001.md:42`, quoted only to reject it. The rule was that it appears nowhere.
The quotation is removed in the correction commit on `Atlas-development`. That text now says the
figure is not used and is not repeated. No claim in the record depends on it.

## 7. What this would take to confirm

A confirming result needs all of the following. None of it is built in this round.

1. A **fresh held-out set**, sealed before any rule is written, with no part of it read during
   rule design.
2. A **candidate order from real retrieval**: BM25 and Atlas, each recorded, so the comparison is
   against a ranker and not against chance.
3. **Questions that do not state the year**, so the year-in-question property is measured rather
   than built in.
4. **One declared target accession per question**, so fixed and broken counts attach to a gold
   document named by the set.
5. **A pre-registered evidence slot per question**, so `ev@1` and `ev@5` use the exposed
   convention and not a document-level proxy.

## 8. Status of the claims

| Claim | Status |
| --- | --- |
| One M1 run on 180 questions over 90 filings, order hash-random, year in every question | REVIEWED |
| Baseline 20/180 = 0.1111 | REVIEWED, not ACCEPTED as a retrieval baseline |
| `document@1` +23.8889 pp | REVIEWED, not ACCEPTED as an improvement over retrieval |
| asked-older +25.0 pp | REVIEWED from the full output |
| `ev@1` +23.8889 pp, `ev@5` +4.4444 pp | REVIEWED; evidence harm not confirmed |
| 43 fixed / 117 still wrong / 0 broken | REVIEWED; 0 broken is structural |
| Decision ACCEPT under §7.4 | REVIEWED as arithmetic; not ACCEPTED as a result |
| 112 of 180 questions have more than one gold accession | REVIEWED |
| Year stated in 180/180 | REVIEWED, by construction |
| Confirmation on unseen filings | not ACCEPTED |
