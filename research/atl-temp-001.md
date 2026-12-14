# ATL-TEMP-001 — Is the fiscal year in the question? A provenance split and the price of using it

| Field | Value |
| --- | --- |
| Record | ATL-TEMP-001 |
| Branch | `research/atl-temp-001` |
| Base commit | `dc17b73` (ATL-ORDER-001 tip; `main` never checked out) |
| Date | 2026-12-14 |
| Status | Research only. No product change, no manuscript work. One protocol frozen for the sealed set; R1 withdrawn; preflight passed; not run. |
| Inputs | `artifacts/phase9_6_1_evaluation.json` (git object `0ff74a7a9e18fe2af6b783b3d79754e3451ab335`, SHA-256 `9a87b08f…a91f9`), `artifacts/phase9_6_corpus_manifest.json` (git object `d7ad68170a6a7226ce727de01de9134156f32805`, SHA-256 `ecdf938c…cf2b56`) |
| Inputs (question text) | file `financebench_merged.jsonl` at dataset commit `e04404e3a97f69f79c14d42f24981a1c9c3bcd18` (a commit sha, not a branch), 150 rows, **958,087 bytes**, content SHA-256 `7a1c81789e0fd2f1c37057a7ec0097756d726b05e7228e68e57db8e18c54fd0b` — the digest the repository already records in `research/atl-r003c1/scripts/fetch_pinned.py`. Read locally as `.local/inputs/financebench_pinned.jsonl`, not committed. See §1.1. |
| Prior-art record | `research/atl-order-001/prior-art-temporal.md`, commit `6f845b87c0326b250e553db73cdd7084f84c4976` (parent `3469525`), blob `d30710bf228b3edf721120c8a87f302b081e320b`, 18,658 bytes. Read in full; see §1.2.5. |
| Scripts | `research/atl-temp-001/temporal_common.py`, `temporal_split.py`, `mechanisms.py` |
| Outputs | `research/atl-temp-001/results/temporal_split.json`, `results/mechanisms.json` |
| Sealed set | `research/atl-order-002/` — **not read, not scored**. Only its manifest was hashed, for the preflight (§7A). See §7. |
| Revision | r3, 2026-12-14. Adds the supersession record, the prior-art reconciliation, the preflight and the pinned-text identity. Steps 2–4, the M1 rule, its metrics, thresholds and stopping rule are unchanged from r1/r2 (`97ac760`, `c9bb83e`). |

## Supersession record — R1 withdrawn, M1 is the only rule for the sealed set

**Recorded 2026-12-14, before any sealed question was read. This is the first entry in the record on purpose.**

The independent consultant ruled on the two points this record had left open:

1. **M1 supersedes R1 for the ATL-ORDER-002 sealed set.** R1 is **withdrawn** and **must never be run on that
   set**. It is not a fallback, not a comparison arm, and not a second attempt if M1 fails.
2. **The single M1 run is authorised**, on one condition: this preflight (§7A). If any preflight check fails,
   the run does not start.

What the ruling changes, exactly:

| Instrument | Before | After |
| --- | --- | --- |
| `research/atl-order-001.md` §5.2 (rule under test) | R1 only | **M1** (`mechanisms.py::m1_candidate_vote`) |
| `research/atl-order-001.md` §5.3 (four thresholds) | `+6.0 / +6.0 / −6.0 / −6.0` | **§7.4 of this record**: `+10.0 / +6.0 / −8.0 / −5.0` plus `broken ≤ 3` |
| prior-art record `6f845b8` §4.3 E1 | “planned one rule, R1” | **M1**; R1 withdrawn |
| prior-art record `6f845b8` §4.3 E6 | “all four thresholds from ATL-ORDER-001 §5.3, unchanged” | **§7.4 of this record** |
| ATL-ORDER-001 R1's measured numbers | a result | **unchanged.** R1 stays a measured in-sample result in ATL-ORDER-001; only its use as the sealed-set protocol is withdrawn |

The reason, on the exposed data: M1 is at least as good as R1 on all four endpoints (`document@1` +23.21 vs
+24.11, `mrr` +15.32 vs +15.76, `ev@1` −6.25 vs −7.14, `ev@5` −3.57 vs −6.25), and R1 cannot gain on
`asked-older` questions except by preferring the newest year, which is the confound the sealed set exists to
test. One rule, one run, no double dip.

**Nothing has been run.** §7A is the preflight that had to pass first.

## 0. What this record answers

The owner asked one question: **can the fiscal-year ordering failure be fixed without knowing the gold year?**
The answer this record supports is three-part.

1. **The year is not missing.** On the exposed set, 26 of the 27 failures state the asked fiscal year in the
   question text: 20 with all four digits, 6 as a two-digit `FY` form whose century the candidate list fixes on
   its own. One failure needs knowledge outside both (a question that asks about FY2023 while the right
   document is the FY2022 10-K). This fact is **not** this record's contribution: Shon & Chang select their 809
   primary cases on exactly that property (§1.2.4). What is new is the split of what does *not* reduce to it,
   and the evidence price of using the year at all.
2. **A rule that reads only the question and the candidate list recovers 26 of 27 and breaks none** of the 85
   lists that were already right. It gives `document@1` +23.21 pp against a +24.11 pp gold-year ceiling.
3. **The price is evidence.** Every mechanism that fixes order loses `evidence_proxy@1`, from −2.68 pp to
   −7.14 pp. The best mechanism loses less evidence than the gold-year oracle at one question less document
   gain. No mechanism fixes the failure for free, and none fixes the last case.

## 1.1 The one deviation from the rules, stated first

The rules say: zero new dataset collection beyond what is committed. **The 112 questions' text is not
committed.** I checked before acting: no committed artifact carries a `question` field — the 9.6.1
evaluation record has 23 per-question fields and none of them is text (`keys union`, §2.1), and no `.jsonl`
under `research/` or `artifacts/` holds question strings except `research/atl-r003/results/sample_raw.jsonl`,
which is FinQA and one row per item. ATL-ORDER-001 §5.4 already recorded this as the "A2 blocker".

Without the text, step 2 of the brief — the split by "recoverable from the question text alone" — cannot be
computed at all, and mechanism M2 ("a rule that uses only the date language present in the question") cannot
be built. So I read the text from the dataset the repository **already pins and hash-checks**: the same
revision, the same 150 rows, fetched with `curl` into `.local/inputs/` and verified against the digest in
`fetch_pinned.py`. No spend, no new source, no labels, nothing committed, `.local/` is untracked. This is a
re-fetch of a pinned input, not a new corpus. It is still a departure from the literal rule, and the owner
should confirm it: if the answer is no, steps 2 and 3 of this record are void and only steps 1, 4 and 5 stand.

**Pinned text identity, by sha.** The text this record used is one file at one commit, not a branch:

| Field | Value |
| --- | --- |
| Repository | `PatronusAI/financebench` (Hugging Face dataset) |
| Dataset commit sha | `e04404e3a97f69f79c14d42f24981a1c9c3bcd18` |
| Path inside that commit | `financebench_merged.jsonl` |
| Size | 958,087 bytes, 150 rows |
| Content SHA-256 | `7a1c81789e0fd2f1c37057a7ec0097756d726b05e7228e68e57db8e18c54fd0b` |
| Same digest recorded in the repo | `research/atl-r003c1/scripts/fetch_pinned.py` (`PINNED["financebench"]["sha256"]`) |
| Local copy | `.local/inputs/financebench_pinned.jsonl`, untracked, re-hashed 2026-12-14 before this commit |

The two shas mean different things and both matter: `e04404e3…` fixes **which commit** of the dataset, and
`7a1c8178…` fixes **which bytes**. The fetch URL in §10 names the commit, so it cannot drift to a branch tip.

## 1.2 Prior art and contribution boundary

The brief binds this record to two priors. I read both myself, from the published primary texts. What follows
is what I could read, what I could not, and what that leaves as this record's contribution.

### 1.2.1 Shon & Chang 2026 — full text read, Korean body included

| Field | Verified value |
| --- | --- |
| Title (KO) | 금융공시 RAG의 연도 혼동에 따른 수치 질의 오검색: 원인 분석과 완화 방안 |
| Title (EN) | Year Confusion in Financial RAG: Understanding and Mitigating Wrong-Year Retrieval for Numerical Queries |
| Authors | Jeongheon Shon, Hyokyung Chang (Hannam University; Chang corresponding) |
| Venue | Journal of Software Forensics (JSF), Korea Software Assessment and Valuation Society, Vol. 22, No. 3, pp. 229–239 |
| Dates | received 2026-09-02, accepted 2026-09-20, published 2026-09-30 |
| DOI | `10.29056/jsf.2026.09.20` |
| What I read | the **full published PDF** on the publisher's site (`journal.kci.go.kr/ksavs/archive/articlePdf?artiId=ART003383276`): Korean body, English abstract, Tables 1–6, references, author notes |
| What I did not read | nothing in the article. I did not read the papers it cites, except where noted in §1.2.2 |

Verified content, in their terms:

* **Definition.** “Year confusion” (연도 혼동) is a filing from a different reporting year outranking the
  target filing for a numerical question about a stated year. Their motivating case is a later filing that
  repeats the earlier year's comparative figures, so content similarity favours the wrong vintage.
* **Task.** Controlled **reranking inside a pre-built candidate pool** that always contains the target: one
  target plus distractors chosen by relation (same company adjacent year, same company far year, other company
  same year, other company different year, mixed). They state plainly that this is not Stage-1 corpus retrieval.
* **Data.** DocFinQA (Reddy et al., ACL 2024). 7,437 questions → 7,431 usable (6 dropped for an undeterminable
  company) → test split 1,193 → **982 with an explicit target year in the question** → **809 primary**
  (140 with K=2, 669 with K=3). Company-level split by provisional ticker, 124 ticker groups.
* **Method.** Soft reranking, **no hard filter** on a wrong-year document. A single score per document from 2
  retrieval features (Equal RRF score, inverse rank) and **10 temporal features** (year-expression count in the
  question, candidate header year, minimum absolute year distance, signed year distance, question-year
  occurrence ratio in the document, year–metric in the same table / adjacent row / same window, adjacent-year
  dominance, relative-period expression compatibility), standardised, L2-normalised, combined by **logistic
  regression trained on train**, fixed on validation, applied once to test. Leakage fields (answer, program,
  `gold_inds`, target role, review verdict, target document id) are excluded from the inputs.
* **Result on the 809 primaries.** BM25 HR@1 0.5946, MRR@10 0.7789, wrong-period rank-1 0.4054. Hier. MaxP
  0.4190 / 0.6722. Direct512 0.3869 / 0.6545. Equal RRF 0.4932 / 0.7241. **Temporal 0.7157 / 0.8463,
  wrong-period rank-1 0.2843.** ΔHR@1 = **+12.11 pp** over BM25 (ticker-cluster bootstrap 95 % CI
  [0.0788, 0.1496], exact McNemar Holm-adjusted p = 8.409e-10) and +22.25 pp over Equal RRF (CI
  [0.1565, 0.2559], p = 3.766e-27).
* **Residual and damage, which they report.** 230 of 809 still miss rank 1 after Temporal. **177 questions
  fixed, 79 questions broken.** On the larger different-company same-year pool (1,132 questions) Temporal is
  **worse** than BM25: 0.7385 vs 0.7580, −1.94 pp.
* **What they explicitly do not measure.** Wrong-period rank-1 is a document-selection number. In their words it
  “does not mean the error rate of the final numeric answer or of the evidence inside the filing”, and their
  future work is to measure “the evidence inclusion rate inside the filing and the final numeric answer accuracy”
  separately. **No evidence-level or passage-level metric appears anywhere in the article.**
