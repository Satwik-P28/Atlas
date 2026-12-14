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

### 1.2.2 Choe, Kim & Jung 2025 — full text read

| Field | Verified value |
| --- | --- |
| Title | Hierarchical Retrieval with Evidence Curation for Open-Domain Financial Question Answering on Standardized Documents |
| Authors | Jaeyoung Choe, Jihoon Kim, Woohwan Jung (Hanyang University) |
| Venue | Findings of the Association for Computational Linguistics: ACL 2025, **pp. 16663–16681** (page range checked in the published PDF) |
| DOIs | `10.18653/v1/2025.findings-acl.855`; arXiv `2505.20368` (v1 2025-05-26, v3 2025-11-06) |
| What I read | the **full ACL Anthology PDF**, body and appendix, including Tables 1–24 |
| What I did not read | nothing in the paper; I did not read the LOFin dataset itself |

Verified content:

* **What the paper is.** HiREC = hierarchical retrieval (document level: LLM cover-page summary → E5
bi-encoder → DeBERTa-v3 cross-encoder; pass level: DeBERTa-v3 fine-tuned on FinQA tables) plus evidence
curation (passage filter, answerability check, complementary query, ≤ 3 iterations). Metrics are **page-level
recall and precision** plus **answer accuracy**.
* **Benchmark.** LOFin: 145,897 SEC reports from 516 S&P 500 companies (Oct 2001–Apr 2025), 1,595 QA pairs
(FinQA 1,112, SEC-QA 333, **Financebench 150**); main results on LOFin-1.4k (1,389). Reported: page recall
45.35, answer accuracy 42.36 on 1.4k.
* **What “confusion” means in this paper.** Near-duplicate and boilerplate text — the same table or sentence
recurring across filings and companies — causing duplicate or wrong-passage retrieval. It is **not** the
wrong-year phenomenon as a defined failure, and the paper proposes **no period-aware rerank**.
* **What it does say about time.** A case study (their Table 22) shows a multi-year aggregation question over
BAC dividends where only the 2023 filing is retrieved, which they name “difficulty in reasoning over temporal
scope”; some SEC-QA templates are multi-year (“in the last {num_year} years”); the expanded LOFin-1.6k adds
questions described as “temporal reasoning”. Temporal scope is therefore acknowledged as a failure mode, but
it is not defined, isolated, or mitigated.
* **Evaluation object.** Five documents are retrieved first (`k_D = 5`), then passages inside them. Cross-vintage
filing ranking is not the thing being scored.

### 1.2.3 Where this differs from the owner's summary

| The owner's summary said | What I verified | Effect on this record |
| --- | --- | --- |
| Shon & Chang “already defines year confusion and temporal rerank … HR@1 0.7157, +12.11 pp over BM25 on 809 cases” | Correct, and now checked against the full article, including the Korean body | The three claims are confirmed; no revision needed |
| “the Korean full text was not read”, so the 809-case setting rests on the abstract | **I read the Korean full text.** It is an open PDF on the publisher's site, not paywalled | That limit is lifted for this record. I add their baseline numbers, CI and p-values, the 230 residual failures, the 177-fixed/79-broken split, and the 1,132-case subset where Temporal loses to BM25 |
| (nothing said about supervision or data) | Their rerank is a **logistic regression trained on DocFinQA**, and their primary set is **selected for an explicit target year in the question** (982 → 809) | Important for §3: “the year is stated in the question” is **not** new information, since they select on exactly that property. See §1.2.4 |
| (nothing said about evidence metrics) | They report **no** evidence-level or passage-level metric, and they name evidence inclusion inside the filing as future work | The evidence cost of a period rerank is now a **verified** gap, not an assumed one. §5 measures it |
| Choe, Kim & Jung cited as prior art, pages 16663–16681 | Page range and DOI correct. It is **not** a year-confusion paper: its “confusion” is near-duplicate boilerplate, and it ranks 5 documents, not vintages | It is prior art for hierarchical retrieval and evidence curation over SEC filings; it is not prior art for wrong-year retrieval. It cannot be used to say our failure class is already covered |

One further verified connection, stated without overreach: their LOFin benchmark contains the **150 FinanceBench
items** (Islam et al., 2023) that our instrument also draws on. That is the same public benchmark at question
level. I did not check item-level identity, and their task (page-level retrieval and answer accuracy over a
145,897-document corpus) is not ours.

### 1.2.4 Contribution boundary, restated on verified ground

**Not claimed, because the priors cover it:**

* the definition of year confusion and the existence of the failure class — Shon & Chang define it, and
  ATL-ORDER-001 measured it on our data;
* fiscal-period metadata as a ranking signal, and a period-aware rerank with an HR@1 gain — that is their
  Temporal method, and R1/R2 in ATL-ORDER-001 and M4 here are simpler versions of it;
* the observation that a period rerank fixes some questions and breaks others — they report 177 fixed and 79
  broken, so the phenomenon is theirs to claim;
* the observation that the asked year is usually **stated in the question** — they *select* their 809 cases on
  a question-level target year, and encode question year expressions as features. My split measures the same
  property; it does not discover it.

**What remains this record's, and why it is outside their reported scope:**

1. **The evidence cost of period reranking, on the same lists.** Their headline number is document selection,
   and they exclude in-filing evidence error from it in as many words and list evidence measurement as future
   work. §5 measures `evidence_proxy@1` and `@5` for the oracle, three unsupervised rules and a recency control,
   and finds every one of them loses evidence. That is the one thing here that their paper leaves open.
2. **A supervised-free rule.** Their rerank is a fitted logistic model over 10 engineered features on their
   train split. M1 has no fitted weights at all: one frozen vote over the labels a candidate list already has.
   The comparison is not “better than theirs”; it is “how far does an unfitted rule get”.
3. **The provenance split, including its residual classes.** Not “the year is stated”, but which of the 27
   failures need the text, which need the text plus the candidate list, and which need outside knowledge
   (20 / 6 / 1). The 6 two-digit and 1 outside-knowledge cases are outside their selection criterion by
   construction, because a two-digit year or a year that names no candidate document would not have entered
   their 982.
4. **The instrument.** Ours is 112 FinanceBench 10-K questions over 64 filings with one target per list; theirs
   is DocFinQA with relation-built distractor pools up to K=9. Neither result transfers to the other without a
   run, and §7 is that run for our instrument.

### 1.2.5 The prior-art record — received, and how I read it

| Field | Value |
| --- | --- |
| Path | `research/atl-order-001/prior-art-temporal.md` |
| Repository / branch | `Satwik-P28/Atlas`, `research/atl-order-001` |
| Commit | `6f845b87c0326b250e553db73cdd7084f84c4976` (parent `3469525`) |
| Blob | `d30710bf228b3edf721120c8a87f302b081e320b`, 18,658 bytes, 268 lines |
| SHA-256 of the bytes | `20b0c647675fb8c885f08d1a6679d758549484cdaf05e9772c690de6ffef87d2` |
| How I read it | `raw.githubusercontent.com/.../6f845b87…/research/atl-order-001/prior-art-temporal.md`, full text |
