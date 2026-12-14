# ATL-TEMP-001 — independent review of the sealed M1 run

| Field | Value |
| --- | --- |
| Sealed output commit | `d2694123f44cea3b1ea9731ad6f77f7603882bfe` (`Atlas-development`, parent `e9ece7e`, branch tip) |
| Reviewed branch tip | `ea2ebc83b24e287da8869a716b5930e0ee64703a` (`Satwik-P28/Atlas`, `research/atl-temp-001`) |
| Canonical record | `e9ece7e:research/atl-temp-001.md`, 55,046 bytes, blob `96b09bdf32f05f096a736f7d57cdb5151a1fcc34`, SHA-256 `f16ddc5ad09bd048c7cdacd3a07859a48b12d72fcb609762024f17837fe0c950` |
| Sealed set | `d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a`, sealed 2026-12-14T01:15:37Z |
| Scope | Read only. No edit to `research/atl-temp-001`, no merge, no push to `main`, no rule run on the sealed set. |

Status words: **LOCAL** = exposed 112, in-sample; **PUBLISHED** = stated, not independently recomputed; **REVIEWED** = bytes or arithmetic checked here; **ACCEPTED** = accepted as a result at the stated scope.

## 1. Six parts reproduce the canonical file — PASS

Concatenating `part-01.md` … `part-06.md` in order gives 55,046 bytes, blob `96b09bdf32f05f096a736f7d57cdb5151a1fcc34`, SHA-256 `f16ddc5ad09bd048c7cdacd3a07859a48b12d72fcb609762024f17837fe0c950`. `cmp` against `e9ece7e:research/atl-temp-001.md` is byte-identical.

The Git trees API for `ea2ebc83` returns exactly the six README blobs: `63861d2…`, `de28441…`, `0c028f2…`, `0333d80…`, `9f05b8a…`, `5d19955…` (counts 9,477 / 9,500 / 9,481 / 9,398 / 9,500 / 7,690). The private repo is read through the GitHub app; public API returns 404. **REVIEWED.**

## 2. Was the output sealed before it was read? — PARTIAL

`d269412` is a child of `e9ece7e` and adds the full run (8,518 bytes, blob `5392d31e…`) and the sealed subset (6,197 bytes, blob `61c207f1…`). The record with §7.4 thresholds is older; the dataset `d01fc6a` is older still. No later commit changes the rule, thresholds, metric code, or dataset: `d269412` is the tip of `Atlas-development/research/atl-temp-001`, `d01fc6a` is the dataset tip, and `ea2ebc83` only copies the record and sealed subset.

Git cannot show that no person read a number before committing. The commit is unsigned and its message asserts "before reading any number"; that is self-attestation. The preflight `a86af67` read the sealed text before the run (allowed by §7A). **PUBLISHED, not proven.**

## 3. Endpoints — PARTIAL

| Endpoint | Recompute | Verdict |
| --- | --- | --- |
| `document@1` 0.1111 → 0.3500, Δ +23.8889 pp | 20/180 → 63/180 | follows |
| `ev@1` 0.1056 → 0.3444, Δ +23.8889 pp | 19/180 → 62/180 | follows |
| `ev@5` 0.5000 → 0.5444, Δ +4.4444 pp | 90/180 → 98/180 | follows |
| asked-older Δ +25.0 pp | 13/120 → 43/120 (full output) | follows, not from published file |
| asked-older `ev@5` Δ +4.1667 pp | 61/120 → 66/120 (full output) | follows |
| 43 fixed / 117 still wrong / 0 broken | 43 + 117 = 160; 20 unlisted = baseline-correct; 20 + 43 = 63 | consistent |

The 43 fixed and 117 still-wrong ids are disjoint and cover 160 of q001–q180; the 20 unlisted match the 20/180 baseline. `ev@1` gained exactly the 43 fixed ids; `ev@5` gained 8, lost 0.

The published `sealed-m1-run.json` omits the `asked_older`/`asked_latest` blocks, V2/V3/V4 checks, and `evidence_slot_missing: 7`; the full `d269412` output has them. So +25.0 pp cannot be recomputed from the published file, and the published file does not meet §7.5's complete-output requirement. **REVIEWED arithmetic; per-question before/after ranks are absent.**

## 4. Boundary against prior work — PARTIAL

The record correctly attributes the definition, a period-aware rerank, year-in-question selection, 177 fixed / 79 broken, and HR@1 to Shon & Chang. Loss decomposition, oracle ceiling and evidence harm are exposed-set results.

Two lines are crossed:

1. **"A supervised-free rule"** is presented as a contribution. It is still a period-aware rerank; "unfitted" is a variant, not a new phenomenon.
2. **The sealed set is not independent of the prior art's selection property.** `questions.py` inserts `asked_fiscal_year` into every template, and all 180 texts contain the asked year. The preflight's 180/180 is guaranteed by the build, not a finding. This set tests M1 only where the year is present — the population Shon & Chang select on. It cannot support a claim about the year being stated, and cannot separate "asked year" from "newest" better than the prior art.

The evidence-harm claim is **not confirmed** here: `ev@1` rises 23.9 pp and `ev@5` rises 4.4 pp. That reversal follows from the random baseline, but the sealed run cannot be cited as confirmation of A3. **PARTIAL.**

## 5. Baseline — FAIL

`document@1` 0.1111 is 20/180 correct. That is not a retrieval baseline. `questions.py` orders each candidate list by `sha256("{question_id}:{accession}")`, a deterministic pseudo-random sort (code near line 505). 20/180 is 11.1%, close to the 10% chance of a random 10-document list. It is not BM25, Atlas, or the exposed 0.7589 baseline.

The frozen protocol says "recorded order", and the stored order is this hash order, so the arithmetic is correct under the letter of the protocol. But +23.9 pp is a gain over a random list, not a deployed ranker, and is not comparable to the exposed +23.21 pp. The record does not name this. The set was not selected after seeing M1 in the narrow sense: it was sealed at 01:16, before the M1 commits at 01:30/01:38, and the build uses no score. But it was selected **for** M1's mechanism, because every question states the asked year. **FAIL as a retrieval baseline; selection is pre-M1 but mechanism-selected.**

## 6. The 98.6% number — FAIL

The figure appears at `d269412:research/atl-order-001.md:42`: "The briefing's \"98.6% of the measured loss is ordering error\" is not a number I can find". It is quoted only to reject it, and appears nowhere in the record or public parts. But "must appear nowhere" is literal, so the check fails. **REVIEWED, FAIL.**

## 7. Defects the record does not name — FAIL

1. **Random baseline.** The 10-document order is hash-random, not a ranker. The sealed gain is not an Atlas improvement.
2. **Year present by construction.** All 180 templates insert `asked_fiscal_year`; 180/180 cannot fail. The set is selected on M1's input mechanism.
3. **V3 is not met.** `questions.jsonl` has no `evidence_proxy_rank`, `cutoff`, or `availability_time`, and only document-level candidates. The run's `checks.v3_fields: true` is contradicted by the schema. The evidence proxy is document-level, not the exposed slot-identity proxy; `evidence_slot_missing: 7` is unexplained.
4. **Runner not committed.** Only the output is. The code that builds the baseline, picks the target, assigns evidence slots, and evaluates V2/V3/V4 is absent. §10 "Reproduce" does not include the sealed run.
5. **Published output incomplete.** 6,197 bytes versus 8,518 at `d269412`; §7.5 requires the complete output. Subgroup baselines and check details are not published.
6. **Target ambiguous.** 112 of 180 questions have more than one `gold_accession_numbers`; the dataset has no `target_accession`; the output has no target ids. 43 fixed and 0 broken cannot be tied to a declared gold document.
7. **0 broken is structural, not safety.** If the target is the asked-year filing, every question states its year and M1 moves only the first matching label; a target at slot 1 cannot be demoted. The broken≤3 criterion could not fail, yet 0 broken is presented as evidence.
8. **Synthetic questions.** The 180 questions are templates over five XBRL kinds, not natural user questions. "Unseen filings" is true; "unseen questions" is not.

Not defects: one rule (M1); no threshold change (§7.4 matches); `asked-older` pre-registered; zero overlap of 30 companies / 90 accessions with prior exclusions.

## Claim status

| Claim | Status |
| --- | --- |
| Six parts = canonical 55,046 bytes / blob / SHA-256 | **REVIEWED** |
| Output sealed before read | **PUBLISHED** (self-attested) |
| Baseline 20/180 = 0.1111 | **REVIEWED**; not **ACCEPTED** as a retrieval baseline |
| `document@1` +23.8889 pp | **REVIEWED**; not **ACCEPTED** (random baseline) |
| asked-older +25.0 pp | **REVIEWED** from full output, not published file |
| `ev@1` +23.8889 / `ev@5` +4.4444 pp | **REVIEWED**; contradicts the evidence-harm claim |
| 43 fixed / 117 still wrong / 0 broken | **REVIEWED**; per-question outcomes not published |
| Decision ACCEPT under §7.4 | **REVIEWED**; not **ACCEPTED** as a result |
| Loss decomposition / oracle ceiling / evidence harm | **LOCAL** exposed results |
| Year stated in 180/180 | **REVIEWED**, but by construction; not a finding |
| Confirmation on filings not used before | **REVIEWED** zero overlap; not **ACCEPTED** as independent confirmation |

## Verdict

**CHANGES REQUIRED** for sealed commit `d2694123f44cea3b1ea9731ad6f77f7603882bfe` and reviewed branch tip `ea2ebc83b24e287da8869a716b5930e0ee64703a`.

The result may **not** be described as an independent confirmation on unseen filings in the strong sense. The 90 filings are unseen, but all 180 questions are generated with the asked year, and the baseline is a hash-random order. It may be described only as: one run of M1 on 180 generated questions over 90 unseen filings, against a random 10-document order, where every question states the target year. The 43 fixed / 0 broken counts are arithmetically consistent; 0 broken is not evidence of safety. Before acceptance, the record needs the committed runner, V3 fields, full output, a real retrieval baseline, and a statement that the year-in-question property is a design condition, not a confirmation.