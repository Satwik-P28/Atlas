# ATL-ORDER-001 — Prior art: fiscal-year ordering and temporal reranking

| Field | Value |
| --- | --- |
| Record | ATL-ORDER-001, prior-art annex |
| Branch | `research/atl-order-001` |
| Date | 2026-12-14 |
| Status | Documents only. No code. No experiment. No scoring. No confirmation data. |
| Scope | Two verified works, compared against the committed ATL-ORDER-001 evidence, then the confirmation design as a record with no results. |
| Supersedes | Nothing. The manuscript line is parked and is not referenced here. |

This is a prior-art record. It is not paper framing and it is not a related-work section.
Its one job is to fix what two other works already establish, so that this record cannot
claim those things as new.

## 0. The two works, and how each was verified

| # | Work | Identity check | What I actually read |
| --- | --- | --- | --- |
| P1 | Shon, J. and Chang, H. Year Confusion in Financial RAG: Understanding and Mitigating Wrong-Year Retrieval for Numerical Queries. *Journal of Software Forensics* 22(3), 229–239, 2026. doi:10.29056/jsf.2026.09.20 | DOI resolves to the publisher page (`journal.kci.go.kr`, article `ART003383276`). Volume, issue, page range, received 2026-09-02, accepted 2026-09-20, published 2026-09-30 all match. | The Korean and English abstracts and the bibliographic record. **Not the full text**, which is Korean and gated. |
| P2 | Choe, J., Kim, J. and Jung, W. Hierarchical Retrieval with Evidence Curation for Open-Domain Financial Question Answering on Standardized Documents. Findings of ACL 2025, pages 16663–16681. arXiv:2505.20368. doi:10.18653/v1/2025.findings-acl.855 | Anthology entry `2025.findings-acl.855` gives the same authors, venue and page range 16663–16681. arXiv v3 (2025-11-06) matches. | The full text of arXiv v3, including Tables 1–11 and the appendices. |

Both identities are verified. P1's *numbers* rest on its abstract only; that limit is carried
into every P1 line below and is not repaired by this record.

## 1. P1 — Shon & Chang 2026

### 1.1 What it establishes

* It **names and defines the failure**: financial filings repeat the same line items and
  comparative figures across years, so a filing from the wrong year can outrank the filing the
  question asked for. It calls this **year confusion**.
* It **measures the shape of that failure** by candidate count, company relationship, year
  distance and content overlap. Its reported finding: with candidate counts held equal, BM25
  selects the target filing *less* often under same-company-adjacent-year conditions than under
  different-company-same-year conditions. Year proximity inside one issuer is therefore the
  hard condition, which is the same mechanism this record measures from the other side.
* It **proposes and evaluates a fix**: a **Temporal reranking** framework that adds the
  reporting-period relation between question and filing to the existing retrieval result.
* It establishes that reporting-period metadata **complements content relevance** for target
  selection. That is the central causal claim, and P1 makes it.

### 1.2 Exact number and setting

| Quantity | Value | Setting |
| --- | --- | --- |
| HR@1 | **0.7157** | Temporal reranking, main evaluation set, 809 cases |
| MRR@10 | 0.8463 | same run |
| Gain over BM25 | **+12.11 pp (HR@1)** | same run, BM25 as the baseline |

The unit is the **target filing**, selected from a candidate list. The metric is hit rate at
rank 1 and MRR at 10. The comparison is against BM25 with candidate counts equalised.

### 1.3 What it does not cover

* No **evidence- or passage-level metric**. Nothing in the abstract reports whether the reorder
  moves the passage that carries the answer, so the cost side of temporal reranking is not
  measured there.
* No **decomposition of the loss** into "the target was never retrieved" against "the target was
  retrieved and mis-ordered". A hit-rate at 1 alone cannot separate those two.
* No **oracle ceiling**. The paper does not report what perfect period matching would score, so
  the headroom left after its own reranker is unknown from the abstract.
* No **single-instrument audit**. It does not audit one deployed search path against its own
  published metrics and report a suspected cause inside that path.
* Nothing about a corpus where the asked year is always the newest year, which is the property
  that limits this record (see §3).

### 1.4 Consequence for us — binding

**This work must not be presented as a discovery by us.** Specifically, the following claims are
closed and must never be written as new:

1. "We identify that financial RAG retrieves the wrong fiscal year." — closed by P1, which
   defines the phenomenon and names it.
2. "We propose adding the reporting period to the ranking." — closed by P1, which evaluates
   exactly that as Temporal reranking and reports +12.11 pp HR@1.
3. "Period metadata complements content relevance for target selection." — closed by P1 as its
   stated conclusion.

Our record may only cite P1 as prior art and then argue from what P1 leaves open in §1.3.

## 2. P2 — Choe, Kim & Jung, Findings of ACL 2025

### 2.1 What it establishes

* It establishes that **standardised filings are hard to retrieve over** for a reason that is
  adjacent to ours: boilerplate narrative and near-identical table structure across companies
  and periods cause near-duplicate text to be misidentified, which produces duplicate retrieval.
  P2's own example is the 2023 10-K of Amazon, Meta and Walmart sharing nearly identical table
  structure with similar titles and indicators.
* It establishes **hierarchical retrieval as a remedy**: retrieve documents first, using an
  LLM-written cover-page summary as the document vector and a cross-encoder to rerank, then
  select passages inside those documents. This is the same two-level shape this record's
  instrument already has.
* It establishes **evidence curation**: a passage filter, an answerability checker, and a
  complementary-question generator that fires when evidence is judged missing.
* It contributes **LOFin**, a benchmark: 145,897 SEC reports (10-K, 10-Q, 8-K) from 516 S&P 500
  companies, October 2001 to April 2025, page-level text, with 1,595 QA pairs (LOFin-1.6k) and
  1,389 (LOFin-1.4k).

### 2.2 Exact numbers and setting

Main table on **LOFin-1.4k**, GPT-4o generation for the marked methods:

| Method | Page recall (avg) | Answer acc (avg) | avg k |
| --- | --- | --- | --- |
| Dense (second best) | 34.78 | 29.22 | 10.0 |
| **HiREC** | **45.35** | **42.36** | 3.7 |
| Gold evidence (ceiling) | 100 | 65.90 | 1.3 |

Also reported: ablation on the same set — HiREC 21.79 precision / 45.35 recall / 42.36 accuracy;
without hierarchical retrieval 14.75 / 34.16 / 32.76; without evidence curation 4.70 / 41.41 /
36.70. By data source, HiREC reaches 40.00 page recall and 50.00 answer accuracy on the
FinanceBench subset. The paper's own summary is "at least 10% higher page recall and 13% higher
answer accuracy than the second-best model".

### 2.3 What it does not cover

* **No fiscal-year metric.** The reported unit is the page. There is no document-level rank
  metric, no hit rate at 1, no MRR, and no measure of whether the correct *vintage* was chosen.
  Page recall can be high while the vintage is wrong, because the wrong year's page can be the
  retrieved page.
* **No ordering-failure taxonomy.** Near-duplicate confusion is named as the cause of duplicate
  retrieval, not of rank inversion against a known correct document. No count of questions whose
  target was retrieved but not ranked first is reported.
* **No oracle or ceiling on the target document.** The only ceiling in the paper is gold
  *evidence* at 65.90 answer accuracy, which is an upper bound on answering, not on ranking.
* **No measurement of harm to evidence metrics** from a reorder, because no reorder is scored.
* Temporal scope appears only in a **qualitative failure case**: the paper's retrieval-failure
  discussion says multi-document temporal questions are hard, and one case study shows a
  three-year dividend question retrieving the wrong pages of the right year. Neither is measured
  or counted.

### 2.4 Consequence for us

P2 does not occupy the space in §3. But it does close two smaller claims:

1. "Standardised filings are near-duplicate across periods and this breaks retrieval." — closed.
   Cite P2; do not present it as a finding here.
2. "Retrieve documents first, then passages." — closed as an architectural contribution. Our
   instrument already does this, so the architecture is a given, not a result.

## 3. What the committed ATL-ORDER-001 evidence adds

Each line is either backed by a committed result file or it is not. Nothing in between.

| # | Item | Value | Source | Status |
| --- | --- | --- | --- | --- |
| A1 | **Loss decomposition.** Every document-level failure is an ordering failure, and recall contributes none. K1 `label_older` = 27 of 27 failures; target absent from the list = 0 of 112; target not at slot 1 = 27 of 112. | 27 / 27 / 0 | `research/atl-order-001/results/failure_kinds.json` → `kind_questions.K1_label_older` = 27, `failures` = 27; `results/repro_oracle.json` → `target_not_in_slot_1` = 27, `target_absent_from_list` = 0, `population` = 112 | **supported by committed artifacts** |
| A2 | **The oracle ceiling.** A period-match oracle reorder, on the same lists: document@1 **+24.1071 pp**, MRR **+15.7642 pp**, evidence@1 **−7.1429 pp**. Exact, not rounded: 85/112 + 27/112 = 112/112. | +24.1071 / +15.7642 / −7.1429 | `results/repro_oracle.json` → `oracle_reorder_delta_pp` | **supported by committed artifacts** |
| A3 | **Measured harm to evidence metrics.** The same period match costs evidence-proxy at every k it can move: −7.1429 at 1, −3.5714 at 5 for the reorder form; −18.75 at 5 and −23.2143 at 10 for the filter form, which removes documents and is therefore free to fall at 10. | −7.1429 / −3.5714 / −18.75 / −23.2143 | `results/repro_oracle.json` → `oracle_reorder_delta_pp`, `oracle_filter_delta_pp` | **supported by committed artifacts** |

A1–A3 are the three things P1 and P2 leave open, and only these three. State them as narrow:
one instrument, one corpus, 112 questions, in-sample.

Read A2 and A3 with the record's own caveats attached, or they overclaim:

* A3's k=5 and k=10 losses are partly structural. `evidence_proxy@10` cannot move under a
  permutation of a list of at most 10 slots (`slot_count_range` = [3, 10]), so the −23.2143 comes
  from the filter form, not from a reorder. Any statement about k=10 from this design measures
  the filter, not the ordering.
* With n = 112 and 27 failures, differences under about 6 points are not differences
  (`research/atl-order-001.md` §4). That covers most of A3 and none of A2.

### 3.1 What is **not** yet supported

| # | Item | Why it is not supported | Status |
| --- | --- | --- | --- |
| N1 | That the failure is "ignores the asked year" rather than "prefers the newest year". | The target is the newest `period` label in 112 of 112 lists, has the newest `availability_time` in 112 of 112, and `cutoff` equals its availability time in 112 of 112 (`results/repro_oracle.json`). The set cannot separate the two readings, so a recency rule and an asked-year rule are the same rule here. | **not yet supported** — ATL-ORDER-002 is the test |
| N2 | That a recency reorder helps out of sample. | Every rule result is in-sample on the 27 questions that defined the defect. No held-out set exists. | **not yet supported** |
| N3 | That the effect is not an artifact of one corpus or one host. | One corpus, one instrument, one host. | **not yet supported** |
| N4 | That the loss is 98.6% ordering, as an earlier briefing stated. | That figure appears in no committed file. The committed decomposition is 27 of 27 document-level failures, K1 = 27, so ordering is 100% of that loss and recall is 0 of 112. | **not supported by any committed artifact — do not use** |

### 3.2 The one-sentence boundary

P1 owns the phenomenon and the remedy; P2 owns near-duplicate retrieval over standardised
filings and the document-then-passage architecture; this record owns only a measured
decomposition, a measured ceiling and a measured cost, on one instrument, and nothing about
whether the cause is the asked year.

## 4. Confirmation design record — ATL-ORDER-002

Design only. **No results exist. No run has happened.** Every value below is
`[pending confirmation]`; the planned figure is given so the design can be reviewed, and the
figure is not a measurement.

### 4.1 Corpus scope

| Id | Element | Value | Status |
| --- | --- | --- | --- |
| C1 | Issuers | `[pending confirmation]` — planned 30 unseen companies, none from the 112-question exposed set | `[pending confirmation]` |
| C2 | Industry spread | `[pending confirmation]` — planned at least 6 industries, no single industry over half the issuers | `[pending confirmation]` |
| C3 | Fiscal years per issuer | `[pending confirmation]` — planned 3, contiguous | `[pending confirmation]` |
| C4 | Documents | `[pending confirmation]` — planned 90 SEC EDGAR 10-K filings (30 issuers × 3 years) | `[pending confirmation]` |
| C5 | Scope limit | `[pending confirmation]` — planned 90-document corpus only; no 10-Q, no 8-K, no earnings call, no other form | `[pending confirmation]` |

C4 is arithmetic from C1 × C3 (30 × 3), not a retrieved count. The 90-document scope in C5 is
the whole candidate pool: every question draws its candidates from the same 90 documents, so
candidates cross issuers. That is harder than the exposed set, whose lists hold 3–10 slots from
1–4 distinct documents (`results/repro_oracle.json`, `slot_count_range` and
`distinct_documents_per_list`).

### 4.2 Question set

| Id | Element | Value | Status |
| --- | --- | --- | --- |
| Q1 | Questions | `[pending confirmation]` — planned 180 | `[pending confirmation]` |
| Q2 | `asked-older` subset | `[pending confirmation]` — planned 120, each asking about a fiscal year strictly older than the newest ingested 10-K of that issuer at the question's cutoff | `[pending confirmation]` |
| Q3 | `newest` subset | `[pending confirmation]` — planned 60, the remainder | `[pending confirmation]` |
| Q4 | Asked year form | `[pending confirmation]` — structured field, not parsed from question text | `[pending confirmation]` |
| Q5 | Per question | `[pending confirmation]` — planned 10 candidate documents, one gold document | `[pending confirmation]` |
| Q6 | Overlap with exposed set | `[pending confirmation]` — planned none: no question and no accession from `artifacts/phase9_6_1_evaluation.json`, `artifacts/phase9_6_corpus_manifest.json`, or the 112-question population | `[pending confirmation]` |

Q2 is the design's only purpose. It is the property the 112-question set lacks
(`research/atl-order-001.md` §2.3). With 120 asked-older questions the two readings — "prefers
the newest year" and "prefers the asked year" — give different predictions for the first time.

### 4.3 Execution

| Id | Element | Value | Status |
| --- | --- | --- | --- |
| E1 | Rule under test | `[pending confirmation]` — planned one preregistered rule only, R1 label recency, byte-identical to `research/atl-order-001/rules_eval.py::rule_label` | `[pending confirmation]` |
| E2 | Sealed first pass | `[pending confirmation]` — planned: the first pass runs once and its output is committed sealed before any number is read | `[pending confirmation]` |
| E3 | Second rule / re-parse / changed threshold | `[pending confirmation]` — planned none, and no subgroup chosen after the numbers | `[pending confirmation]` |
| E4 | Primary endpoint | `[pending confirmation]` — planned Δ document@1, whole population, slot-identity convention | `[pending confirmation]` |
| E5 | Secondary endpoints | `[pending confirmation]` — planned MRR, evidence@1/@5/@10, per-question fixed and broken ids, and the same on both subsets | `[pending confirmation]` |
| E6 | Decision rule | `[pending confirmation]` — planned: all four thresholds from `research/atl-order-001.md` §5.3, unchanged | `[pending confirmation]` |
| E7 | Observed result | `[pending confirmation]` | `[pending confirmation]` |

### 4.4 Consistency with the frozen protocol

The frozen D1–D6 in `research/atl-order-001.md` §5.1 are not amended by this design. This
design is a concrete instance that must satisfy them, and the arithmetic is consistent:

| Frozen clause | Requirement | This design |
| --- | --- | --- |
| D1 | ≥ 40 answerable 10-K questions | 180 planned, above the floor |
| D2 | structured asked fiscal year | Q4 |
| D3 | ≥ 15 `asked-older`, ≥ 15 `newest` | 120 and 60 planned, above both floors |
| D4 | ≥ 12 issuers, ≥ 3 fiscal years each | 30 and 3 planned |
| D5 | no overlap with the exposed set | C1, Q6 |
| D6 | per-slot accessions, `evidence_proxy_rank`, `answer_rank`, `cutoff`, `period`, `availability_time` | E4, E5 |

The §5.4 blockers stand and are not resolved by this document: the confirmation corpus is not
built, no question set with gold documents and structured asked years exists, and no owner
authorisation for the build or the question source is on record. Until those are settled, E7
stays `[pending confirmation]` and this record stops here.

## 5. Boundaries of this document

* No experiment. No scoring. No run. No number above is a new measurement.
* No confirmation data was read, opened or listed.
* The manuscript branch and the manuscript line are parked and were not touched.
* No code was changed. `results/*.json` and the three scripts are as committed.
* No novelty claim is made beyond §3, and §3 is limited to what §1.3 and §2.3 leave open.

## 6. Open items for the owner

1. **P1 full text.** The Korean full text is gated. Its 809-case setting, its candidate counts
   and whether it reports any passage-level metric are read here from the abstract only. Reading
   the PDF would firm up §1.2 and §1.3.
2. **The 98.6% figure.** No committed file holds it. N4 records this. Either supply the source or
   keep it out of every document.
3. **ATL-ORDER-002 authorisation.** The three decisions in `research/atl-order-001.md` §5.4 —
   corpus build, question set with gold documents and asked years, free source only — are still
   open, so every value in §4 stays `[pending confirmation]`.
4. **The 30-company / 6-industry / 90-filing figures.** These are recorded here as planned
   design. No committed file states them. Confirm them as the design of record, or correct them.
