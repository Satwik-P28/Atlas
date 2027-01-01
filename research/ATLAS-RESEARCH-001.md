> **UNREVIEWED DRAFT — record only. Not peer-reviewed or independently reviewed.**

# ATLAS-RESEARCH-001 — Prior-Art, Benchmark and Hypothesis Review for Atlas

**Date:** 2026-12-19  
**Status:** Untracked research review. No experiments, no dataset downloads, no paid services, no edits to frozen records, no commit/push/PR.  
**Purpose:** Support the Atlas research programme authorised for prior-art investigation by ATL-DIRECTIVE-2026-12-19. This is a literature, prior-art and design review, not a result.

**Evidence labels used below**

- **[Peer-reviewed]** — archival conference or journal paper.
- **[Workshop]** — workshop paper (archival or non-archival noted where known).
- **[Preprint]** — arXiv, SSRN or similar; not yet verified as peer-reviewed.
- **[Project/official docs]** — code repository, regulator documentation or vendor documentation, not a peer-reviewed result.
- **[Atlas record]** — an existing record in the workspace or the public `Satwik-P28/Atlas` repository.

**Review limits**

- I read the workspace records and public Atlas branches that were available. `ATL-THEORY-001`, `ATL-OPP-001` and `ATL-EVIDENCE-001` were not present in the workspace branch and were not found in the public repository or GitHub search. They are treated as inaccessible records, not as empty records. The only statement used about `ATL-THEORY-001` is the directive's own statement: `NO_SURVIVOR`, with only a narrow coNP-completeness corollary surviving.
- I did not read every full text. Some 2026 papers were checked by title, abstract or metadata only; publisher pages sometimes returned HTTP 403. Links and DOIs for the main citations were resolved on 2026-12-19. Where a claim comes only from an abstract or a secondary record, it is described as such. Author lists are omitted where not verified.
- No benchmark was downloaded. Licence fields below come from the dataset/repository pages listed; confirm them again at the time of use, because licences and access terms can change.

---

## Executive summary

1. **No new claim can rest on the general ideas alone.** Typed evidence graphs, deterministic verification, temporal retrieval, adaptive retrieval and calibrated abstention are established research directions. Adding them together is not a contribution. H1–H6 must each be narrowed to a specific, falsifiable gap with matched baselines and a frozen confirmation protocol.
2. **The strongest defensible direction is H6, narrowly framed:** restatement, amendment, non-reliance and “as originally filed versus latest restated” availability integrity for financial filing QA. Generic point-in-time retrieval is already covered by TempFinRAG (peer-reviewed, 2026), and overlapping amendment handling is already addressed by TimelyRAG (Findings of EMNLP 2026). Recent work also covers original-versus-restated filing QA and as-of source filtering: Moneda FilingsBench, “Version-Bounded Filing Question Answering” and AuditFraudBench. A narrower, less-crowded gap is a peer-reviewed, source-disjoint benchmark with acceptance intervals and both answer views for *financial restatement state*, not point-in-time retrieval in general.
3. **The next strongest directions are H5 and H4, both narrow:** tolerance-aware, risk-controlled abstention for numerical filing QA (H5), and independent claim-level verification certificates that check entity, period, unit/scale, scope, formula and arithmetic at matched coverage (H4). H4 has the closest product fit; its prior-art crowd is the main risk.
4. **H1 should not be pursued as a standalone claim.** Year confusion and temporal reranking are already published (Shon & Chang 2026), and Atlas's own exposed and ended records already cover the question. `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. H1 survives only as an outcome measure inside H6.
5. **H3 should not be pursued now.** Adaptive routing is crowded, fixed strong retrieval is a hard baseline, and the available finance evidence does not show a dependable win for learned routing. A fair zero-cost end-to-end test is also expensive relative to the likely novelty.
6. **Closed records must stay closed.** `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. `ATL-COVERAGE-001` is spent. Exposed FinanceBench-150, FinQA and LOFin test items, and the spent 47-question hardening cohort, are not fresh holdouts.
7. **Missing records:** `ATL-EVIDENCE-001`, `ATL-OPP-001` and `ATL-THEORY-001` could not be read. Their existence and contents need to be supplied by Satwik if they contain binding exclusions or prior designs.

---

## 1. State of Atlas research records

### 1.1 Records read

**`ATL-ORDER-001`** — **[Atlas record; public branch `research/atl-order-001`]**  
The prior-art annex records Shon & Chang, “Year Confusion in Financial RAG”, *Journal of Software Forensics* 22(3):229–239 (2026), DOI [10.29056/jsf.2026.09.20](https://doi.org/10.29056/jsf.2026.09.20). The recorded result is HR@1 0.7157, MRR@10 0.8463, and +12.11 percentage points HR@1 over BM25; the full text is gated and the record relied on the abstract. The annex also records HiREC/LOFin (Findings of ACL 2025). In the exposed Atlas analysis, 27 of 112 ordering failures had the target not in slot 1; an oracle period reorder changed document@1 by +24.1071 pp and MRR@10 by +15.7642 pp, but evidence@1 by −7.1429 pp. The record says the design cannot separate “asked year” from “newest year”, and that the “98.6% ordering” figure (N4) is unsupported. This is an exposed analysis, not a clean confirmatory result.

**`ATL-ORDER-002`** — **[Atlas record; design only]**  
No separate executed record was found. The design appears as an annex in `ATL-ORDER-001` and is referenced in the `ATL-CONFIRM-002` README. No results exist in the accessible records. It must not be treated as an unused holdout; the confirmation design that was actually built is `ATL-CONFIRM-002`.

**`ATL-TEMP-001`** — **[Atlas record; public branch `research/atl-temp-001`]**  
One run of M1 on 180 generated questions over 90 unseen filings, compared with hash-random 10-document ordering. Document@1 moved from 20/180 to 63/180. The record explicitly warns that this is **not** an improvement over Atlas or BM25 and **not** independent confirmation; all questions state the year. The record remains in review/correction status. It is exposed material.

**`ATL-CONFIRM-002` / `ATL-CONFIRM-002-reseal` / `ATL-CONFIRM-002-v3`** — **[Atlas record; executed and spent]**  
`ATL-CONFIRM-002` and `ATL-CONFIRM-002-reseal` are earlier Atlas confirmation records. `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization.

**`ATL-COVERAGE-001`** — **[Atlas record; SPENT]**  
`ATL-COVERAGE-001` was used for one execution. It is spent and cannot be reused as a fresh holdout. Detailed results and methodological assessments remain private.

**`ATL-R005` and `ATL-R006`** — **[Atlas record; closed negative]**  
`ATL-R005` is closed as a permanent negative for Atlas ranking on FinQA. `ATL-R006` is closed negative, and `ATL-R007` is blocked. Further analysis and retrieval for this arm are prohibited. The record notes that no suitable free human-labelled passage-authority dataset was found, so conflict-reconciliation and justified-refusal evaluations remain blocked on data. Earlier blocked arms remain blocked.

**`ATL-PROD-001`** — **[Atlas record; public branch `audit/atl-prod-001`]**  
Product audit of 2026-12-12 against release 0.3.0b1. It reports 13 evidence-defect classes and confirms, among others: `--db-path` ignored by serve/MCP; footnote markers such as `21,690 (a)` abort the answer path; `total_debt` double-counts the current portion for one issuer; conflicting XBRL facts are silently superseded; untitled/note tables inherit a heading; missing unit guards; and per-cell attribution problems. It confirms that the certificate semantics correctly say arithmetic/source verification is not economic truth, while some UI/CLI wording overstates this. Research implication: any verification or abstention claim must be tied to claim-level checks and to the audit defect classes, not to the existence of a certificate alone.

**Not found:** absence of `ATL-THEORY-001`, `ATL-OPP-001` and `ATL-EVIDENCE-001` in the accessible workspace and public branches/issue search. The directive states that `ATL-THEORY-001` ended `NO_SURVIVOR`, with only a narrow coNP-completeness corollary surviving. No content is asserted here for the other two.

### 1.2 What is closed, frozen or exposed

| Item | Status | Consequence for the new programme |
|---|---|---|
| Temporal ordering as a generic Atlas novelty claim | Exposed and already in prior art (Shon & Chang 2026; HiREC 2025) | Do not claim “temporal constraints improve financial RAG” as new. H1 is not a standalone contribution. |
| `ATL-ORDER-002` | Design only; no result | Do not describe it as an executed experiment or unused holdout. |
| `ATL-TEMP-001` | Exposed; review/correction pending; not confirmation | Do not use its companies or conclusions as confirmation. It supports only a narrow “order matters versus random” diagnostic. |
| `ATL-CONFIRM-002-v3` | ATL-CONFIRM-002-v3 has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. | Not eligible for further confirmatory execution under the existing protocol; merge authorization not granted; detailed records private pending disclosure authorization. |
| `ATL-COVERAGE-001` | **SPENT** after one execution | Not usable as a fresh holdout; no reuse or tuning. Detailed results remain private. |
| `ATL-R005` | Permanent negative | Do not rerun page-scoped Atlas-versus-BM25 ranking on FinQA as if unresolved. |
| `ATL-R006` / `ATL-R007` | Closed negative; blocked | Do not restart conflict-reconciliation or justified-refusal evaluation until a suitable free human-labelled authority dataset exists. |
| FinanceBench-150 public split, FinQA test/train, LOFin test | Exposed and/or previously used | Never present them as fresh confirmation. FinQA was used by ATL-R003/R005/R006; Home-page benchmark items are public. |
| 47-question hardening cohort (`docs/FINANCIAL_ANSWER_HARDENING.md`) | Spent; first run preserved; no longer independent | Use for development or error analysis only; not as a confirmatory holdout. |
| `ATL-THEORY-001` rejected claims | Not accessible; directive says `NO_SURVIVOR` | Do not repackage rejected claims as novel. The narrow coNP-completeness corollary is not an empirical product hypothesis. |

**Hypothesis-level closure map.** H1 is the most exposed: its generic form is settled in prior art, its Atlas ordering analysis is exposed, its coverage test is spent, and `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. H6 is the least touched by existing Atlas results but has the newest external prior art. H4 and H5 are not closed by the records, but the product audit exposes concrete verification defects and `ATL-R006` blocks the conflict-reconciliation/justified-refusal sub-arm for lack of a suitable dataset. H2 and H3 have no fresh Atlas confirmation set; both are crowded in the literature and must not be started from their broad claims.

**Closed-set rule:** `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. Source-disjoint fresh confirmation for any new direction must be built and frozen before its first run; it cannot be borrowed from the spent sets above.

---

## 2. The six candidate hypotheses

### H1 — Temporal constraints improve financial retrieval and downstream answer accuracy

**What is established.**  
Year confusion is a published problem, not a new one. Shon & Chang (2026, *Journal of Software Forensics*, DOI [10.29056/jsf.2026.09.20](https://doi.org/10.29056/jsf.2026.09.20)) reports year-confusion failures in financial RAG and HR@1 improvement over BM25 from temporal handling; the accessible record relied on the abstract. HiREC/LOFin (Findings of ACL 2025, [2025.findings-acl.855](https://aclanthology.org/2025.findings-acl.855/)) reports strong gains over dense retrieval, HybridSearch, Self-RAG and IRCoT on FinanceBench. Temporal-validity filtering is already built into TempFinRAG (Section H6) and amendment-aware ranking into TimelyRAG (Findings of EMNLP 2026). FinRank (arXiv:2608.07400, **[Preprint]**) and Fin-RATE (KDD 2026, DOI [10.1145/3770855.3817528](https://doi.org/10.1145/3770855.3817528), **[Peer-reviewed]**) are recent filing-grounded evaluation efforts. HoH (ACL 2025, [2025.acl-long.301](https://aclanthology.org/2025.acl-long.301/)) shows that outdated information harms RAG. ExAnte (EACL 2026, [2026.eacl-long.72](https://aclanthology.org/2026.eacl-long.72)) shows that temporal leakage persists even with explicit cutoffs.

Atlas's own records are also negative or exposing. `ATL-ORDER-001` shows a large oracle document@1 gain (+24.1 pp) but an *evidence@1 loss* (−7.1 pp) and cannot separate asked-year from newest-year. `ATL-COVERAGE-001` is spent; detailed results remain private. `ATL-TEMP-001` improved over random ordering only.

**What remains open.**  
End-to-end answer accuracy under adjacent-year distractors, relative temporal expressions, multi-year tables and amended filings; separating asked-year from latest-year preference; knowing when temporal filtering helps versus removes needed comparative evidence; a standard benchmark that scores retrieval and answer accuracy together. Also open: a fair, strong *structured* baseline (filter by metadata, then lookup XBRL) rather than weak BM25-only retrieval.

**Where prior work already solves it.**  
Generic “add a year filter or temporal reranker” is solved in the literature (Shon & Chang; HiREC; TempFinRAG; TimelyRAG) and in Atlas's own prototype analyses. The unclaimed part is not temporal retrieval by itself, but a specific failure mode and its downstream answer-level effect on fresh data.

**Is a defensible new claim possible?**  
Only a narrow one, and preferably inside H6: for example, “a restatement- and availability-aware temporal policy improves *answer correctness without reducing evidence coverage* on fresh filing QA, whereas date filtering alone does not.” H1 alone has low novelty and weak zero-cost feasibility because `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. `ATL-COVERAGE-001` is spent.

**Verdict:** **Do not pursue H1 as a standalone claim now.** Use answer correctness as an outcome metric in H6.

---

### H2 — Typed evidence graphs reduce numerical and cross-period reasoning errors

**What is established.**  
Financial numerical QA over tables and narrative has a mature peer-reviewed benchmark line: FinQA (EMNLP 2021, DOI [10.18653/v1/2021.emnlp-main.300](https://doi.org/10.18653/v1/2021.emnlp-main.300)), TAT-QA (ACL 2021, DOI [10.18653/v1/2021.acl-long.254](https://doi.org/10.18653/v1/2021.acl-long.254)), ConvFinQA (EMNLP 2022, DOI [10.18653/v1/2022.emnlp-main.421](https://doi.org/10.18653/v1/2022.emnlp-main.421)), MultiHiertt (ACL 2022, DOI [10.18653/v1/2022.acl-long.454](https://doi.org/10.18653/v1/2022.acl-long.454)) and DocFinQA (ACL 2024 Short, [2024.acl-short.42](https://aclanthology.org/2024.acl-short.42/)). Evidence-graph and structured-finance work includes SoarGraph (WWW 2023 Companion, DOI [10.1145/3543873.3587598](https://doi.org/10.1145/3543873.3587598)), TAT-LLM (ICAIF 2024, DOI [10.1145/3677052.3698685](https://doi.org/10.1145/3677052.3698685)), XBRL Agent (ICAIF 2024, DOI [10.1145/3677052.3698614](https://doi.org/10.1145/3677052.3698614)), FinAuditing (SIGIR 2026, DOI [10.1145/3805712.3808578](https://doi.org/10.1145/3805712.3808578)), GBFR (ACL 2026, [2026.acl-long.1273](https://aclanthology.org/2026.acl-long.1273/)) and FinCN-QA (ICAIF 2026, DOI [10.1145/3858063.3858829](https://doi.org/10.1145/3858063.3858829)).

Very close 2026 work exists. HC-RAG (arXiv:2608.12335, **[Preprint]**) is explicitly an evidence-centric graph retrieval method over heterogeneous financial filings. FinMultiHopQA (arXiv:2510.02906, **[Preprint]**) is a KG-grounded multi-hop financial QA benchmark. VeriFin (arXiv:2608.10213, **[Preprint]**) is a neurosymbolic verification framework for financial claims. None of these is yet a peer-reviewed archival result in this review, but they remove any claim that typed financial evidence graphs are new.

**What remains open.**  
A clean, matched-budget test of *typedness*: same evidence, same context budget, same retriever, same generator, flat text versus untyped graph versus typed graph with period, unit/scale, statement, scope/definition and concept edges. Also open: a cross-period benchmark with restatement, comparative-year, unit-scale and non-reliance traps; graph construction and refresh cost; failure analysis when schema population is wrong; whether graph structure helps retrieval or only answer checking.

**Where prior work already solves it.**  
General evidence graphs, XBRL/structured retrieval and graph-based financial QA are established. Combining a graph with a financial QA pipeline is not novel by itself. SOAR, FinAuditing, HC-RAG and FinMultiHopQA already occupy most of the broad space.

**Is a defensible new claim possible?**  
A narrow causal claim is possible: “At matched evidence and context budget, typed period/unit/scope edges reduce cross-period and scale errors relative to an untyped graph, and the gain is concentrated on questions requiring multi-period or unit reconciliation.” This needs a controlled ablation and a fresh error-focused set. Without that, novelty is weak.

**Verdict:** **Conditional, low priority.** Only pursue as a controlled ablation after H6/H5/H4 establish a fresh evaluation harness. Do not claim typed evidence graphs are new.

---

### H3 — Adaptive retrieval improves accuracy and efficiency over fixed retrieval pipelines

**What is established.**  
Adaptive retrieval is a crowded area with peer-reviewed foundations: Self-RAG (ICLR 2024, arXiv:2310.11511), Adaptive-RAG (NAACL 2024, DOI [10.18653/v1/2024.naacl-long.389](https://doi.org/10.18653/v1/2024.naacl-long.389)), FLARE (EMNLP 2023, arXiv:2305.06983), IRCoT (ACL 2023, arXiv:2212.10509) and DRAGIN (ACL 2024, arXiv:2403.10081). In finance, HiREC/LOFin reports that simpler fixed or hierarchical pipelines outperform several adaptive baselines: on FinanceBench, its comparison gives Self-RAG 13.33%, IRCoT 20%, HybridSearch 29.33%, Dense 33.33% and HiREC 50% (Findings of ACL 2025, [2025.findings-acl.855](https://aclanthology.org/2025.findings-acl.855/)). RetrievalRouter (EMNLP 2026, [2026.emnlp-main.1580](https://aclanthology.org/2026.emnlp-main.1580/)) studies joint modality/architecture selection, and RCT-MARS (*Journal of Intelligent Information Systems*, 2026, DOI [10.1007/s10844-026-01080-5](https://doi.org/10.1007/s10844-026-01080-5)) reports that no learned hard router beat the strongest fixed paradigm in its study.

**What remains open.**  
Cost-normalised comparisons against strong fixed hierarchical retrieval (including metadata-filtered and structured XBRL lookup); soft/selective rather than hard routing; audit traces for routing decisions; failure modes under tables, footnotes and filings; efficiency measured in retrieval calls, tokens and wall clock, not only accuracy.

**Where prior work already solves it.**  
“Use a learned router or self-reflection to choose retrieval” is established. The burden is on a new method to beat a strong fixed pipeline at equal or lower cost. Current finance evidence points the other way. A zero-cost end-to-end test is expensive because it requires a generation model and a fair fixed baseline; zero-spend rules limit paid APIs and paid compute.

**Is a defensible new claim possible?**  
Only a narrow cost-normalised method claim or a well-powered negative/characterisation study. A negative result (“learned routing does not beat fixed hierarchical retrieval on filing QA at matched cost”) can be useful, but is a hard sell for novelty and needs a fresh benchmark and multiple backends.

**Verdict:** **Do not pursue H3 now.** Fix the baseline strength and the cost accounting first; only revisit if a genuinely new selective-control question appears.

---

### H4 — Deterministic verification improves reliability without requiring stronger generation models

**What is established.**  
Deterministic or symbolic verification and program-based reasoning are well established: PAL (ICML 2023, [arXiv:2211.10435](https://arxiv.org/abs/2211.10435), PMLR 202), Program of Thoughts (TMLR 2023, [arXiv:2211.12588](https://arxiv.org/abs/2211.12588)), Logic-LM (Findings of EMNLP 2023, arXiv:2305.12295), LINC (EMNLP 2023, arXiv:2310.15164), self-consistency (ICLR 2023, arXiv:2203.11171) and Chain-of-Verification (Findings of ACL 2024, arXiv:2309.11495). Financial verification has dedicated recent work: FinDVer (EMNLP 2024, DOI [10.18653/v1/2024.emnlp-main.818](https://doi.org/10.18653/v1/2024.emnlp-main.818)), FinanceReasoning (ACL 2025, [2025.acl-long.766](https://aclanthology.org/2025.acl-long.766)), NumFaithRAG (ICIC 2026, DOI [10.1007/978-981-92-3426-4_48](https://doi.org/10.1007/978-981-92-3426-4_48)), XBRL Agent (ICAIF 2024) and FinAuditing (SIGIR 2026). Preprints close to the claim include VeriFin (arXiv:2608.10213), FinVerify (arXiv:2611.20423), FinVeriQA (arXiv:2611.25071) and Proof-Carrying Claims (arXiv:2612.18116) — all **[Preprint]**.

Four 2026 items narrow the gap further. NumTrace (arXiv:2610.34887, **[Preprint]**) audits the number provenance of financial analyst agents with separate value, binding and support verdicts. “When FEVER Meets Finance” (FinNLP 2026, [2026.finnlp-1.42](https://aclanthology.org/2026.finnlp-1.42/), **[Workshop]**) builds a controlled claim-level financial verification benchmark; CLAIR-Fin (FinNLP 2026, [2026.finnlp-1.41](https://aclanthology.org/2026.finnlp-1.41/), **[Workshop]**) presents a nine-agent claim-level verification and debate framework evaluated on a 500-question financial QA set (BB-FinQA-X). “When Self-Verification Hurts” (arXiv:2611.05166, **[Preprint]**) shows that open-ended self-verification can damage correct content and proposes calibrated, bounded repair.

Two workshop diagnostics are important for falsification. The FinNLP 2026 XBRL cascade work ([2026.finnlp-1.1](https://aclanthology.org/2026.finnlp-1.1/)) separates definitional from computational numeric fidelity; and a FinNLP 2026 diagnostic ([2026.finnlp-1.16](https://aclanthology.org/2026.finnlp-1.16/)) reports that deterministic scale rules can *hurt* FinQA (37.34% to 16.04%) while helping TAT-QA (26.32% to 30.64%). Verification is therefore not uniformly beneficial; rule heterogeneity across datasets is a real failure mode. Proof-Carrying Claims reports that numeric validity alone accepted 79% of false-but-valid-number sentences (per its preprint abstract).

Atlas already has certificate concepts, and `ATL-PROD-001` identifies why “has a certificate” is not enough: footnote parsing, conflicting XBRL facts, double counting, unit guards, heading inheritance and per-cell attribution. The audit confirms the correct semantics: arithmetic/source verification is not economic truth.

**What remains open.**  
Independent verification: the checker should use filing/XBRL evidence independent of the generator's cited passage, not only re-check numbers in the generator's own context. Claim-level checks for entity, period, unit/scale, sign, statement, scope/definition and arithmetic; treatment of conflicting facts and restatements; formula authority; certificate soundness and precision at matched coverage; a head-to-head against numeric-only checkers and LLM judges at equal generator strength. Reporting when verification *hurts* and why rule sets fail across datasets is also open.

**Where prior work already solves it.**  
“Use a program or symbolic verifier instead of trusting a bigger model” is established. The prior-art warning is now stronger: NumTrace, “When FEVER Meets Finance”, CLAIR-Fin, “When Self-Verification Hurts”, FinDVer, NumFaithRAG, FinAuditing, VeriFin, FinVerify, FinVeriQA and Proof-Carrying Claims already occupy claim-level financial verification, provenance auditing, adversarial debate and self-verification repair. A broad claim such as “deterministic verification improves financial reliability” is not novel.

**Is a defensible new claim possible?**  
Yes, if narrowed: “At matched coverage and fixed generator, a claim-level certificate that checks independent evidence plus entity/period/unit/scope/formula/arithmetic reduces false accepted answers compared with numeric-only and shared-evidence verification, and the gain is concentrated on specific defect classes.” The contribution must include ablations of each check type and a report of false accepts that the certifier misses. Atlas is unusually well placed to test this because `ATL-PROD-001` supplies concrete defect classes to falsify against.

**Verdict:** **Pursue narrowly, rank 3.** High product fit, high zero-cost feasibility for a checker-only study, high prior-art risk. Do not claim deterministic verification itself is new.

---

### H5 — Calibrated abstention reduces unsupported answers at acceptable coverage

**What is established.**  
Selective prediction and uncertainty calibration have a long foundation: El-Yaniv & Wiener (JMLR 2010, [jmlr.org/papers/v11/el-yaniv10a.html](https://jmlr.org/papers/v11/el-yaniv10a.html)), Geifman & El-Yaniv (NeurIPS 2017, arXiv:1705.08500), selective QA under domain shift (Kamath et al., ACL 2020), calibration of QA models (Jiang et al., TACL 2021, arXiv:2012.00955), LLM uncertainty expression (Xiong et al., ICLR 2024, arXiv:2306.13063), semantic entropy for hallucination detection (Farquhar et al., *Nature* 2024, DOI [10.1038/s41586-024-07421-0](https://doi.org/10.1038/s41586-024-07421-0)), conformal language modeling (ICLR 2024, arXiv:2306.10193), and sufficient-context methods (ICLR 2025, arXiv:2411.06037).

In finance, relevant work includes Abstain-QA (COLING 2025), DocFinQA (ACL 2024 Short; reports more than 40% of documents without sufficient evidence at 128k in the paper's setting), FinanceReasoning (ACL 2025), GBFR (ACL 2026; metric-graph and safe abstention), GRAB-RAG (AACL 2026, [2026.aacl-long.153](https://aclanthology.org/2026.aacl-long.153/); reported 41.6% answered misleading context even with prompting), FinRAG-12B (ACL 2026 Industry, [2026.acl-industry.92](https://aclanthology.org/2026.acl-industry.92/)), and FinVeriQA (arXiv:2611.25071, **[Preprint]**). FinQA has no official unanswerable split; the 47-question Atlas hardening cohort is spent.

Recent 2026 work makes this direction more crowded. FinAbstain (arXiv:2607.24875, **[Preprint]**) combines uncertainty-calibrated multimodal RAG with selective financial forecasting (reported as simulated results). RealFin (Findings of ACL 2026, [2026.findings-acl.1255](https://aclanthology.org/2026.findings-acl.1255/), **[Peer-reviewed]**) tests whether finance problems with missing premises should be answered. “Confidence Estimation for Financial Vision-Language Models in Chart and Document Understanding” (ICAIF 2026, arXiv:2608.06532, **[Peer-reviewed]**) evaluates confidence estimators for financial visual QA. “Uncertainty Quantification for Financial Foundation Models: A Survey” (ICAIF 2026, arXiv:2610.33109, DOI [10.1145/3858063.3858824](https://doi.org/10.1145/3858063.3858824), **[Peer-reviewed]**) maps the field. RAG-CF (“Auditing RAG Necessity: A Conformal Test for Source-Independent Answers”, EMNLP 2026, [2026.emnlp-main.1820](https://aclanthology.org/2026.emnlp-main.1820/), **[Peer-reviewed]**) gives a conformal test for source-independent answers. SAFER (ICLR 2026, arXiv:2510.10193, **[Peer-reviewed]**) gives risk-constrained sample-then-filter control for LLM QA.

**What remains open.**  
Risk-coverage curves specifically for financial numerical QA; tolerance-aware selective risk (a small rounding difference is not a false answer, but a unit or period error is); calibrated abstention built from deterministic evidence checks and independent source coverage; per-filing or per-period recalibration; evidence sufficiency for tables, units and restatements; explicit over-refusal measurement; and an abstain→escalation protocol. Prompt-based abstention failing under misleading context (GRAB-RAG) means confidence prompting alone is a weak baseline.

**Where prior work already solves it.**  
Generic selective prediction, calibration, conformal risk control and financial abstention/confidence studies are established, including FinAbstain, RealFin, the financial VLM confidence study, RAG-CF and SAFER. A paper that only says “we add abstention to Atlas” would be derivative. The narrower remaining gap is numerical filing QA tolerance-aware selective risk: *what counts as a numerical error*, *how coverage is measured against tolerance*, and *how deterministic source checks supply a certificate*.

**Is a defensible new claim possible?**  
Yes, but only when narrowed to numerical filing QA tolerance-aware selective risk: “For numerical filing QA, a selective answerer that combines independent evidence coverage, tolerance-aware claim checks and conformal/calibrated thresholds can meet a pre-declared false-answer risk at higher coverage than numeric-confidence, self-consistency, LLM-judge or prompt-abstention baselines, without a stronger generator.” This requires a pre-registered minimum useful coverage and a fresh confirmation set; otherwise a trivial “abstain more” solution passes.

**Verdict:** **Pursue, rank 2.** Narrower novelty window after the 2026 finance abstention work, and good product fit. Zero-cost feasibility is medium-high, because it needs a genuine abstention/stress set and a fresh confirmation split.

---

### H6 — Explicit modelling of restatements and information availability prevents historical leakage

**What is established.**  
Point-in-time (PIT) retrieval and temporal leakage are already a recognised research area. TempFinRAG ( *Symmetry* 18(9):1498, 2026, DOI [10.3390/sym18091498](https://doi.org/10.3390/sym18091498), **[Peer-reviewed]**) explicitly enforces SEC filing availability boundaries and a causal cutoff. On its TempFinQA protocol it reports answer accuracy 66.7% → 78.9% over hybrid RAG, temporal evidence leakage 10.8% → 1.7% and hallucination 17.3% → 7.9% (per abstract). Its reference implementation is public ([xixiaouab/TempFinRAG](https://github.com/xixiaouab/TempFinRAG)), though the repository says the manuscript numbers are not reproduced by its small demo. TimelyRAG (Findings of EMNLP 2026, [2026.findings-emnlp.398](https://aclanthology.org/2026.findings-emnlp.398/)) already studies *overlapping-evolving documents*, where amendments override earlier clauses while preserving most content, and introduces TimelyQABench for regulation-heavy domains. That is very close prior art for amendment handling.

Related evidence: ExAnte (EACL 2026, [2026.eacl-long.72](https://aclanthology.org/2026.eacl-long.72)) shows post-cutoff parametric leakage persists even with explicit temporal cutoffs; the ACL 2026 short paper “Temporal Leakage in Search-Engine Date-Filtered Web Retrieval” ([2026.acl-short.65](https://aclanthology.org/2026.acl-short.65/)) shows that date-filtered search leaks post-cutoff pages in 71% (Google) and 81% (DuckDuckGo) of questions; HoH (ACL 2025) evaluates outdated information. He et al., “Chronologically consistent large language models” (*Journal of Financial Economics* 2026, DOI [10.1016/j.jfineco.2026.104374](https://doi.org/10.1016/j.jfineco.2026.104374), **[Peer-reviewed]**) addresses chronology in financial LLMs. FinRank (arXiv:2608.07400, **[Preprint]**) is a recent SEC-filing benchmark; a December 2026 survey preprint surveys look-ahead bias and PIT modeling in LLM financial forecasting (arXiv:2612.13003, **[Preprint]**). SEC's own API documentation ([SEC EDGAR APIs](https://www.sec.gov/edgar/sec-api-documentation)) exposes `acceptanceDateTime`, while its `frames` endpoint returns the last-filed value, not an as-of value; the Atlas product audit also confirms silent supersession of conflicting XBRL facts.

Three close items also exist. Moneda FilingsBench ([HF public sample `moneda-com/moneda-filingsbench`](https://huggingface.co/datasets/moneda-com/moneda-filingsbench), CC BY 4.0; **[Project/official docs]**) asks about US filings with no document attached and includes restated figures as originally reported; answer keys come from first-filed XBRL and the private test is paid. “Version-Bounded Filing Question Answering: A Controlled Study of Source Labels, as-of Filtering, and Model Heterogeneity” (Ojha, *American Journal of Financial Technology and Innovation* 4(1), published 2026-10-24, DOI [10.54536/ajfti.v4i1.8764](https://doi.org/10.54536/ajfti.v4i1.8764), **[Peer-reviewed]**) studies source labels, as-of filtering and original–amendment conflicts in a controlled synthetic study. AuditFraudBench (arXiv:2606.08345, **[Preprint]**) uses original and restated 10-K and 10-Q filings with enforcement records for audit-fraud judgment.

**What remains open.**  
The financial restatement chain: 10-K/A amendments, 8-K Item 4.02 non-reliance disclosures, restatement of prior-period comparatives, retrospective adoption, stock splits and recodes, and the distinction between *as originally filed* and *as later restated*. The narrower remaining claim is a peer-reviewed, source-disjoint benchmark that encodes submission acceptance intervals, amendment/non-reliance events, supersession edges and both answer views, plus an evaluated restatement-state method. Moneda FilingsBench covers restated figures as originally reported and first-filed XBRL keys, “Version-Bounded Filing Question Answering” covers source labels and original–amendment conflicts in a controlled synthetic study, and AuditFraudBench includes original and restated filings. None of these, from the reviewed material, is a peer-reviewed, source-disjoint benchmark that combines acceptance intervals and both answer views with an evaluated restatement-state method. That narrower combination is the targeted gap.

**Where prior work already solves it.**  
Generic date-cutoff retrieval: TempFinRAG, ExAnte and date-filter audits. Overlapping document amendments: TimelyRAG. Original-versus-restated filing QA and as-of source labels: Moneda FilingsBench, “Version-Bounded Filing Question Answering” and AuditFraudBench. Chronology-aware finance: He et al. (2026). SEC availability timestamps: SEC APIs and EDGAR. Therefore Atlas must not claim “first point-in-time financial RAG”, “first temporal retrieval”, “first amendment-aware retrieval”, or “first as-originally-filed filing QA”.

**Is a defensible new claim possible?**  
Yes, narrowly: “Explicit restatement and availability-state modelling (acceptance time + amendment/non-reliance chain + restatement view) reduces wrong-vintage and leakage errors on restatement-sensitive filing QA compared with latest-value XBRL, date-filtered retrieval, TempFinRAG/TimelyRAG-style temporal retrieval and existing original-versus-restated benchmarks, without lowering coverage on non-restated questions.” This is a financial-integrity claim, not a generic PIT claim. The empirical test must isolate the restatement-state contribution from ordinary date filtering.

**Verdict:** **Pursue first, rank 1.** Best fit with Atlas's temporal evidence kernel and product reality. Novelty risk is high for generic PIT and medium for the narrower restatement-specific benchmark claim.

---

## 3. Baselines and benchmark landscape

No dataset was downloaded for this review. The licence and access fields below are from repository/dataset pages and publication records; confirm them again before use. “Zero-cost” means no payment and no paid API; local compute, storage and human annotation time still have a cost.

### 3.1 Benchmarks

| Benchmark | Source and venue | Size and task | Licence / access terms | Lawful zero-cost use | Contamination / leakage notes | Applicability to Atlas |
|---|---|---|---|---|---|---|
| **FinanceBench** | arXiv:2311.11944 **[Preprint]** (no archival peer-reviewed venue found); [HF PatronusAI/financebench](https://huggingface.co/datasets/PatronusAI/financebench) | 10,231 open-book filing QA; only 150 public sample cases; rest licensed | Public 150: **CC BY-NC-4.0**; full dataset is licensed/gated; no separate repo LICENSE found | Non-commercial research on the 150 public cases: yes. Commercial use or full-set use: only under licence. Confirmation: no | Public since Nov 2023; no quantified LLM contamination audit found; answers exposed in the 150 | Good for development/error analysis; not a clean holdout; NC may restrict commercial confirmation |
| **FinQA** | EMNLP 2021, DOI [10.18653/v1/2021.emnlp-main.300](https://doi.org/10.18653/v1/2021.emnlp-main.300); [GitHub](https://github.com/czyssrs/FinQA) | 8,281 QA (6,251 train / 883 dev / 1,147 test), table+text numeric reasoning | Repo **MIT**; project site lists **CC-BY-4.0** (conflict to confirm); either permits reuse with attribution | Free for research and commercial use subject to attribution; confirmation legally allowed but not fresh | Public test gold; retriever label-leak bug fixed in 2022; used by ATL-R003/R005; no LLM contamination audit | Strong dev benchmark for tables/arithmetic; not a fresh confirmation set |
| **TAT-QA** | ACL 2021, DOI [10.18653/v1/2021.acl-long.254](https://doi.org/10.18653/v1/2021.acl-long.254); [GitHub](https://github.com/NExTplusplus/TAT-QA) | 16,552 questions / 2,757 contexts / 182 reports; hybrid table-text arithmetic | Data **CC-BY-4.0**; code **MIT** | Free with attribution, including commercial use | Test gold public since Jan 2024; random 80/10/10 context split; no contamination audit found | Good dev benchmark for multi-table/scale errors; exposed and not fresh for confirmation |
| **ConvFinQA** | EMNLP 2022, DOI [10.18653/v1/2022.emnlp-main.421](https://doi.org/10.18653/v1/2022.emnlp-main.421); [GitHub](https://github.com/czyssrs/ConvFinQA) | 3,892 conversations / 14,115 questions; multi-turn numerical QA | **MIT** | Free with attribution | Inherits FinQA questions; test references withheld/CodaLab; FinQA exposure transfers | Multi-turn applicability; not independent of FinQA contamination |
| **DocFinQA** | ACL 2024 Short, [2024.acl-short.42](https://aclanthology.org/2024.acl-short.42/), arXiv:2401.06915; [HF kensho/DocFinQA](https://huggingface.co/datasets/kensho/DocFinQA) | 7,437 FinQA questions with full documents; long-context QA | **MIT** (HF) | Free with attribution | Reuses FinQA questions and evidence; same exposure as FinQA | Tests long-context and distractors; not fresh confirmation |
| **LOFin / HiREC** | Findings of ACL 2025, [2025.findings-acl.855](https://aclanthology.org/2025.findings-acl.855/); [HF HYdsl/Open-domain_Financial_QA](https://huggingface.co/datasets/HYdsl/Open-domain_Financial_QA); [GitHub](https://github.com/JaeyoungChoe/LOFin-bench-HiREC) | Large open-domain corpus (reported 145,897 documents; 1,595 test questions) | Dataset **CC BY-NC-ND-4.0**; code repo licence not clear | Non-commercial research only; ND term restricts derivatives; confirm before building derived sets. Commercial use: no | Test was previously encrypted and became fully open on 2026-05-21; not a clean holdout | Useful for method comparison and ID/efficiency context; not confirmation |
| **FinDER** | ICAIF 2025, DOI [10.1145/3768292.3770361](https://doi.org/10.1145/3768292.3770361), arXiv:2504.15800; [HF Linq-AI-Research/FinDER](https://huggingface.co/datasets/Linq-AI-Research/FinDER) | 5,703 retrieval triplets from 10-K/10-Q text and tables | **CC BY-NC-4.0** | Non-commercial research only; commercial use needs permission | One public split; no contamination audit found; not safe as clean confirmation | Useful retrieval dev data, but NC and exposed |
| **MultiHiertt** | ACL 2022, DOI [10.18653/v1/2022.acl-long.454](https://doi.org/10.18653/v1/2022.acl-long.454); [GitHub](https://github.com/psunlpgroup/MultiHiertt) | 10,440 questions / 4,791 documents; hierarchical tables+text | Repo **MIT**; built on FinQA and FinTabNet (FinTabNet licence **UNVERIFIED** in this review: secondary sources report CDLA-Permissive-1.0; confirm from the official source) | Free with attribution, subject to upstream terms | Inherits FinQA exposure; public test; no contamination audit | Multi-table reasoning dev; not fresh confirmation |
| **SEC-QA** | FinNLP 2025 workshop, [2025.finnlp-2.15](https://aclanthology.org/2025.finnlp-2.15/), arXiv:2406.14394 | SEC-filings QA; paper describes a refreshable evaluation design | arXiv version: **CC BY-NC-SA 4.0**; ACL Anthology version: **CC BY 4.0**; public data not verified in this review; dataset licence unknown | Do not plan zero-cost or commercial use until data access and licence are confirmed | Designed to be refreshable to control leakage; not verified | Conceptually relevant for H6/H4, but not usable in this review |
| **FinDABench** | COLING 2025, [2025.coling-main.48](https://aclanthology.org/2025.coling-main.48/); canonical repository [cubenlp/BIBench](https://github.com/cubenlp/BIBench) (paper-listed `cubenlp/FinDABench` returns 404) | 15,200 train / 8,900 test financial data-analysis tasks | Repository **Apache-2.0**; the repository notes that tasks are a mix of datasets and that upstream dataset licences must be followed | Free under Apache-2.0 with attribution, subject to per-task upstream terms; check each task before use | Public test; contamination not audited | Not recommended before per-task licence/access check |

**Other relevant work not tabulated because licence/access was not verified:** Fin-RATE (KDD 2026), FinMRAGBench (Findings of ACL 2026, [2026.findings-acl.187](https://aclanthology.org/2026.findings-acl.187/)), TimelyQABench (Findings of EMNLP 2026, TimelyRAG), TempFinQA (TempFinRAG; its repository notes the complete annotations are not included), and SEC-derived benchmarks. Do not plan around any of them before checking licence, split, and whether answers are public.

**Contamination and leakage summary.** Finance QA benchmarks are small, public and old enough to be in LLM training data. FinQA, TAT-QA, ConvFinQA, MultiHiertt and DocFinQA share questions or contexts. FinanceBench-150 has been public since November 2023. LOFin's test became fully open in 2026. No quantified LLM-contamination audit was found for FinanceBench, FinQA or TAT-QA in this review. Public test gold and paper tables make “clean holdout” claims unsafe. A new, source-disjoint EDGAR-based confirmation set, frozen before its first run, is the only credible confirmation route for a publishable claim.

**SEC EDGAR fair-access note.** SEC EDGAR access rules require a declared User-Agent header with contact details, a request rate of no more than 10 requests per second, and reasonable total volume. Do not bulk-crawl EDGAR; use official bulk data files for large downloads, and check the current SEC fair-access policy before automated collection.

### 3.2 Baselines

| Baseline | What it is | Source | Zero-cost and fairness notes |
|---|---|---|---|
| **BM25** | Lexical ranking with tuned k1/b | Robertson & Zaragoza, *Foundations and Trends in IR* 2009, DOI [10.1561/1500000019](https://doi.org/10.1561/1500000019) | Deterministic, no model cost, licence-free implementation. Must be tuned per corpus. It is a strong baseline; see the closed `ATL-R005` record. |
| **Dense retrieval** | Bi-encoder nearest-neighbour retrieval | DPR (EMNLP 2020, DOI [10.18653/v1/2020.emnlp-main.550](https://doi.org/10.18653/v1/2020.emnlp-main.550)); Contriever arXiv:2112.09118; E5 arXiv:2212.03335; BGE-M3 arXiv:2402.03216 | Open weights exist, but local compute/storage is needed. Check model licences. Dense retrieval is not automatically better than BM25 on filing identifiers, years and table cells. |
| **Hybrid retrieval** | BM25 + dense fusion, score or rank normalisation | Standard IR practice; evaluate RRF and tuned convex fusion | No paid API required for BM25; dense component needs local encoder. Tune fusion on dev; report BM25-only and dense-only ablations. Do not assume hybrid wins. |
| **Reranking** | Cross-encoder/LLM reranker over top-k candidates | Nogueira & Cho, arXiv:1901.04085 | Strong but compute-heavy; cannot rescue missed candidates. Tune k and report latency/cost, not only accuracy. |
| **Structured XBRL lookup** | Query SEC XBRL facts/companyfacts and apply period/unit/scale logic | SEC EDGAR APIs, [sec.gov/edgar/sec-api-documentation](https://www.sec.gov/edgar/sec-api-documentation); SEC Financial Statement Data Sets | Free, authoritative, deterministic. Limits: `frames` returns last-filed values, not as-of; conflicting facts, extension taxonomies, sign conventions, units and double-count risk. Atlas `ATL-PROD-001` shows a real double-count failure. Respect SEC fair-access rules (declared User-Agent, 10 requests/second limit, official bulk data for large downloads). This is often the strongest baseline for numeric questions. |
| **Ordinary RAG** | Retrieve passages, concatenate context, generate answer/citation | Lewis et al., NeurIPS 2020, arXiv:2005.11401 | Standard baseline; must fix chunking, table handling, context budget and generator. Citations are not verification. |

**Baseline rule for Atlas:** every new claim must be compared with (i) a tuned BM25 pipeline, (ii) a strong structured XBRL and metadata-filtered baseline, and (iii) the same generator with ordinary RAG. A gain over a date-filtered BM25 alone is not enough. Do not treat `ATL-COVERAGE-001` as a fresh holdout; it is spent.

---

## 4. Prior art for product capabilities

### 4.1 Point-in-time data and availability timestamps

**Known prior art.** SEC EDGAR's submissions API exposes filing acceptance timestamps; the `frames` API returns the most recently filed value, so it is not an as-of query. TempFinRAG (peer-reviewed 2026) formalises a causal SEC availability boundary, aligns text/tables/page images/XBRL, and reports lower temporal leakage. TimelyRAG (Findings of EMNLP 2026) handles amendment-overlapping documents. Moneda FilingsBench includes restated figures as originally reported; “Version-Bounded Filing Question Answering” (AJFTI 2026) studies source labels, as-of filtering and original–amendment conflicts; AuditFraudBench (arXiv:2606.08345) uses original and restated 10-K/10-Q filings. ExAnte (EACL 2026) and the ACL 2026 short date-filter audit show that retrieval-level cutoffs and prompt cutoffs do not eliminate post-cutoff evidence. He et al. (*JFE* 2026) treats chronological consistency in financial LLMs. Vendor products (for example Calcbench, Daloopa, AlphaSense and Intelligize, per their documentation) market point-in-time and filing-change features; no independent accuracy benchmark for those features was verified.

**Atlas guardrail.** Do not claim “first point-in-time financial data” or “first availability-aware RAG”. Claim only a specific state model and its evaluated error reduction, especially for restatements and non-reliance.

### 4.2 Filing diffs and year-over-year narrative comparison

**Known prior art.** Long-standing accounting and finance research compares 10-K text and risk factors year over year: Loughran & McDonald ( *Journal of Finance* 2011, DOI [10.1111/j.1540-6261.2010.01625.x](https://doi.org/10.1111/j.1540-6261.2010.01625.x)), Brown & Tucker ( *Journal of Accounting Research* 2011, DOI [10.1111/j.1475-679X.2010.00396.x](https://doi.org/10.1111/j.1475-679X.2010.00396.x)), Campbell et al. ( *Review of Accounting Studies* 2014, DOI [10.1007/s11142-013-9258-3](https://doi.org/10.1007/s11142-013-9258-3)), and Cohen, Malloy & Nguyen, “Lazy Prices” ( *Journal of Finance* 2020, DOI [10.1111/jofi.12885](https://doi.org/10.1111/jofi.12885)). A 2018 ACM DSMM paper on risk-factor year-over-year comparison (DOI [10.1145/3220547.3220555](https://doi.org/10.1145/3220547.3220555)) and a 2026 ACM Web paper on edit-level narrative tracking (DOI [10.1145/3774904.3792949](https://doi.org/10.1145/3774904.3792949)) address document comparison directly. Commercial research platforms offer manual/automated redlines and changes.

**Atlas guardrail.** Do not claim “first 10-K year-over-year diff” or “first risk-factor comparison”. The defensible product differentiator, if any, is provenance-linked, as-filed diffing inside a verifiable QA pipeline, not diffing itself.

### 4.3 Verifiable and attributed numerical reasoning over filings

**Known prior art.** FinQA, TAT-QA and FinanceReasoning are peer-reviewed; XBRL Agent and FinAuditing combine structured filings with LLM reasoning; NumFaithRAG (ICIC 2026), FinDVer (EMNLP 2024), and the FinNLP 2026 XBRL cascade diagnostic address factual/numeric fidelity; VeriFin, FinVerify, FinVeriQA, Proof-Carrying Claims, NumTrace (arXiv:2610.34887) and “When Self-Verification Hurts” (arXiv:2611.05166) are 2026 preprints on claim-level verification, provenance and repair; “When FEVER Meets Finance” and CLAIR-Fin are FinNLP 2026 claim-level verification papers. Proof-Carrying Claims reports a useful negative result: numeric validity alone accepted many false claims (79% per the preprint abstract). The FinNLP 2026 scale-rule diagnostic shows deterministic rules can harm one dataset while helping another.

**Atlas guardrail.** Do not claim “first verifiable numbers” or “first attributed financial answers”. `ATL-PROD-001` confirms the correct limit: source and arithmetic verification is not economic truth. Atlas must distinguish exact source match, recomputation, authority conflict and semantic interpretation, and must report false-accept rates on claims designed to fool each check.

### 4.4 Abstention and calibration

**Known prior art.** Selective classification (El-Yaniv & Wiener 2010), selective QA under shift (Kamath et al. 2020), calibration (Jiang et al. 2021; Xiong et al. 2024), semantic entropy (Farquhar et al. 2024), conformal prediction for LLMs (2024), sufficient-context work (ICLR 2025), SAFER (ICLR 2026) and RAG-CF (EMNLP 2026), plus finance-focused Abstain-QA, FinanceReasoning, GBFR (ACL 2026), GRAB-RAG (AACL 2026), FinRAG-12B (ACL 2026 Industry), FinAbstain (arXiv:2607.24875), RealFin (Findings of ACL 2026, 2026.findings-acl.1255), the financial VLM confidence study (arXiv:2608.06532) and the financial UQ survey (arXiv:2610.33109, ICAIF 2026). The evidence is clear that prompting “say I don’t know” is insufficient under misleading context (GRAB-RAG reports 41.6% still answer). Atlas has no published risk-coverage curve.

**Atlas guardrail.** Do not claim a system is “calibrated” without an empirical calibration/risk-coverage report, target risk, coverage and fresh-set evaluation. Do not confuse refusal on unanswerable questions with conflict reconciliation, which is blocked by `ATL-R006` data limits.

### 4.5 Evidence graphs and provenance

**Known prior art.** SoarGraph (WWW 2023 Companion) for financial knowledge graphs; FinAuditing (SIGIR 2026); GBFR (ACL 2026) metric-graph constrained reasoning; HC-RAG (arXiv:2608.12335, **[Preprint]**) evidence-centric graph retrieval over financial filings; FinMultiHopQA (arXiv:2510.02906, **[Preprint]**) KG-grounded multi-hop financial QA; TempFinRAG (peer-reviewed 2026) aligns layout/text/table/XBRL into auditable evidence; general GraphRAG (arXiv:2404.16130, **[Preprint]**). 

**Atlas guardrail.** Do not claim “first financial evidence graph” or treat graph construction as the contribution. A publishable H2 result would need a matched-budget typed-edge ablation on cross-period/scale error subsets, plus update-cost and failure analysis.

---

## 5. Ranked hypotheses and research directions

### 5.1 Ranking

| Rank | Direction | Hypotheses | Novelty potential | Zero-cost feasibility | Fit with product programme | Prior-art risk | Call |
|---|---|---|---|---|---|---|---|
| 1 | Restatement- and availability-state integrity for filing QA | H6 (H1 as metric) | Medium | High only if owner approves human gold creation and annotator time: SEC EDGAR/XBRL are free; main cost is fresh-set construction and human gold | Very high: temporal kernel, as-filed provenance, product correctness | Medium–High overall; High for generic PIT, Medium for the narrow restatement-specific benchmark claim | **Pursue first** |
| 2 | Tolerance-aware calibrated abstention for numeric filing QA | H5 | Medium | Medium–High: needs genuine abstention/stress set and fresh split | High: confidence, refusal and source coverage are product-facing | Medium–High after FinAbstain, RealFin, financial VLM confidence, RAG-CF and SAFER | **Pursue second** |
| 3 | Independent claim-level verification certificates at matched coverage | H4 | Medium | High: checker-only evaluation and deterministic XBRL/table checks | Highest: Atlas already issues certificates; `ATL-PROD-001` defines defects | High: FinDVer, NumFaithRAG, NumTrace, CLAIR-Fin, When FEVER Meets Finance, When Self-Verification Hurts, VeriFin, FinVerify, FinVeriQA, PCC, FinAuditing | **Pursue narrowly** |
| 4 | Typed evidence isolation and cross-period traps | H2 | Medium | Medium: graph construction and controlled set are non-trivial | Medium–High: ties evidence to claims and period/unit checks | High: SOAR, FinAuditing, GBFR, HC-RAG, FinMultiHopQA | **Conditional, later** |
| 5 | Temporal constraints for end-to-end answer accuracy | H1 | Low | Low–Medium: `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. `ATL-COVERAGE-001` is spent; no fresh confirmation. | High | Very high: Shon & Chang 2026, HiREC, TempFinRAG, TimelyRAG | **Do not pursue standalone** |
| 6 | Learned adaptive retrieval | H3 | Low | Low–Medium: fair end-to-end test needs generation compute and strong fixed baselines | Low–Medium: not the main trust bottleneck | Very high: Self-RAG, Adaptive-RAG, HiREC, RetrievalRouter, RCT-MARS | **Do not pursue now** |

### 5.2 Rank 1 — Restatement- and availability-state integrity (H6)

**Falsifiable question.** On a pre-registered set of filing cases containing restatement, amendment, non-reliance or recast events, does an explicit restatement/availability state model (acceptance time + amendment/non-reliance chain + as-originally-filed versus latest-restated view) reduce wrong-vintage answers and information leakage compared with (a) latest-value XBRL lookup, (b) acceptance-date-filtered retrieval, and (c) a strong temporal-retrieval baseline, at equal or better coverage on non-restated questions?

**Gap targeted.** Financial restatement chains and their two answer views. Generic PIT is covered by TempFinRAG (2026); overlapping amendments by TimelyRAG (Findings of EMNLP 2026). Moneda FilingsBench, “Version-Bounded Filing Question Answering” and AuditFraudBench cover parts of this space, but none is, from the reviewed material, a peer-reviewed, source-disjoint benchmark with acceptance intervals and both answer views. The targeted gap is that narrower benchmark plus an evaluated state model for 10-K/A amendments, Item 4.02 non-reliance, restated comparatives, retrospective changes and “what was knowable on date t, and what was originally filed”.

**Strongest baselines.**
1. Latest-value structured XBRL lookup / SEC frames (must be a real baseline, not a straw man).
2. Acceptance-date filter followed by BM25 and by dense retrieval (with a strong open encoder).
3. TempFinRAG-style pre-retrieval temporal filter plus claim verifier, reproduced from its public design where feasible.
4. TimelyRAG-style semantic-temporal ranking over document versions, or an equivalent temporal-distance reranker.
5. Ordinary RAG restricted to the correct filing year.
6. Ablations: acceptance cutoff only; plus amendment chain; plus restatement view; plus non-reliance handling.

**Minimal zero-cost experiment sketch (only after authorisation; not run now).**
- Build the set from free SEC EDGAR submissions, 10-K/10-K/A filings and XBRL facts. Collect EDGAR data under SEC fair-access limits (Section 3.1). Select companies with an explicit restatement, amendment or non-reliance event; construct matched control cases without restatements.
- Ask questions in two views where both exist: “as originally filed” and “as latest restated/as of date t”. Include questions that are unanswerable before the relevant filing and questions whose earlier and later answers differ.
- Pre-register the event coding rules, the answer views, the retrieval budget, the model version (local/open only) and the statistical test before any run. Human gold creation needs owner approval and annotator time; the High zero-cost feasibility rating depends on that approval. Freeze gold answers with evidence item IDs. No paid API and no paid compute. Do not reuse any existing Atlas record as a fresh holdout.
- Primary metrics: wrong-vintage rate, post-cutoff leakage rate, answer accuracy by view, false-answer rate and coverage. Secondary: document@1/MRR@10, evidence precision, abstention/over-refusal on controls.
- Run once after freezing; report all ablations and confidence intervals.

**What would falsify it.** (i) The state model gives no significant reduction in wrong-vintage or leakage errors versus the structured XBRL + acceptance-date baseline; (ii) the improvement appears only on ordinary date cases and vanishes on restatement-sensitive cases; (iii) it reaches lower error only by dropping coverage on non-restated questions below the pre-declared floor; (iv) the effect is explained by the answer-view label or by a stronger generator rather than the state model; (v) TimelyRAG/TempFinRAG already achieves the same result on the same financial restatement cases, leaving no gap.

**Novelty risk.** **Medium–High overall.** High risk that generic PIT or amendment handling is already covered; the as-originally-filed and restatement gap is narrowed by Moneda FilingsBench, “Version-Bounded Filing Question Answering” and AuditFraudBench. The paper must position against TempFinRAG, TimelyRAG, Moneda FilingsBench, Version-Bounded Filing Question Answering and AuditFraudBench in related work, and must not claim first PIT, first amendment-aware retrieval, or first as-originally-filed filing QA.

**Why rank first.** It fits Atlas's product and research record; the required data sources are free at the point of access; and the failure mode is concrete and auditable, while the specific restatement-state benchmark gap is less crowded. Human gold creation needs owner approval and annotator time; the High zero-cost feasibility rating depends on that approval.

### 5.3 Rank 2 — Tolerance-aware calibrated abstention for numerical filing QA (H5)

**Falsifiable question.** For numerical filing QA, can a selective answerer using independent evidence coverage, tolerance-aware deterministic claim checks and a calibrated/conformal threshold achieve a pre-declared false-answer risk (for example ≤5% or ≤10%) at higher coverage than numeric-confidence, self-consistency, LLM-judge, prompt-abstention and uncertainty baselines, without a stronger generator, and with acceptable over-refusal on answerable controls?

**Gap targeted.** Risk-coverage curves for *numerical* financial QA with tolerance-aware correctness; separating benign rounding from unit/period/entity errors; calibrated abstention based on evidence sufficiency rather than only model confidence; per-filing/per-period recalibration; over-refusal. General selective prediction, calibration, conformal risk control and several 2026 financial abstention/confidence studies are established. The narrower gap is numerical filing QA tolerance-aware selective risk: what counts as a numerical error and how coverage is measured against tolerance.

**Strongest baselines.**
1. Always-answer RAG (with its natural error rate).
2. Model confidence / verbalized confidence / self-consistency.
3. LLM-as-judge or reward-model confidence baseline (local only for zero spend).
4. Prompt-based abstention, including a “say I don’t know” instruction; GRAB-RAG shows this fails under misleading context.
5. Numeric-only verifier or simple evidence-overlap sufficiency classifier.
6. The proposed method with ablations: no tolerance, no deterministic checks, no conformal recalibration.

**Minimal zero-cost experiment sketch (only after authorisation; not run now).**
- Development: use FinQA dev (lawfully reusable under its repo/site terms) and the public FinanceBench-150. FinanceBench-150 is CC BY-NC-4.0, lawful for non-commercial development only, and not for commercial validation, tuning or training without legal clearance. Build a dev-only stress subset with genuine unanswerable and misleading-context cases: answer removed, contradictory values, wrong period, wrong scale, insufficient table evidence. Label carefully and freeze before final runs.
- Confirmation: fresh, source-disjoint SEC filing questions (new companies, new filings), with an answerable/unanswerable split, frozen before first run. Collect EDGAR data under SEC fair-access limits (Section 3.1). Do not reuse any existing Atlas record as a fresh holdout.
- Pre-register target risk, minimum useful coverage, tolerance rules (for example absolute/relative rounding tolerance and categorical unit/period exactness), and model version. Features must be post-hoc outputs of a fixed generator plus deterministic checks, so no stronger generator is needed.
- Metrics: empirical false-answer rate at the selected threshold, coverage, over-refusal rate, risk-coverage curve and area under it, calibration error, and performance by answer type (table numeric, narrative numeric, unanswerable, conflicting evidence).

**What would falsify it.** (i) At the target false-answer risk, coverage is not materially above a trivial abstainer or the strongest confidence/LLM-judge baseline; (ii) it works on synthetic removals but fails on natural unanswerable/misleading filing cases; (iii) risk is not maintained on the fresh confirmation set; (iv) over-refusal on answerable controls exceeds the pre-registered limit; (v) the gain comes only from a stronger generator or prompt, not from the selective mechanism.

**Novelty risk.** **Medium–High.** Generic abstention, calibration, conformal prediction and several 2026 financial abstention/confidence studies are established; only a numerical filing QA tolerance-aware selective-risk claim with deterministic source checks is defensible. An unsupported “we are calibrated” claim without risk-coverage evidence would have high rejection risk.

**Why rank second.** Strong product fit and a wider gap than H4. Feasibility is slightly lower because a genuine abstention set and fresh confirmation set must be built.

### 5.4 Rank 3 — Independent claim-level verification certificates (H4)

**Falsifiable question.** With the generator fixed, does an independent claim-level certificate checker that verifies entity, period, unit/scale, sign, statement, scope/definition, formula authority and arithmetic reduce false accepted answers at matched coverage compared with (a) arithmetic/numeric-only checking, (b) verification using the generator's own cited context, (c) an LLM judge, and (d) a strong structured XBRL lookup, on numerical filing claims? Does it reduce false accepts concentrated in the `ATL-PROD-001` defect classes? Where does verification hurt?

**Gap targeted.** Independence of verification evidence; claim-level check decomposition and ablation; authority conflicts and restatement status; soundness/precision at matched coverage; failing-rule diagnostics across datasets. FinDVer, NumFaithRAG, FinAuditing, NumTrace, “When FEVER Meets Finance”, CLAIR-Fin, VeriFin, FinVerify, FinVeriQA, Proof-Carrying Claims and “When Self-Verification Hurts” already occupy claim-level verification, provenance auditing, adversarial debate and self-verification repair. The narrower gap is a matched-coverage, fixed-generator isolation of independent evidence plus typed checks, and an honest failure analysis.

**Strongest baselines.**
1. Program-of-Thought/PAL arithmetic-only checker.
2. Numeric-only consistency checker (number matches cited context) and shared-evidence claim checker.
3. FinanceReasoning/FinDVer-style verifier or explainable claim-verification baseline.
4. LLM judge/self-consistency at the same generator.
5. Strong deterministic XBRL lookup that answers without the generator.
6. Ablations: remove each certificate test (entity, period, unit/scale, sign, statement, scope, formula, arithmetic) one at a time, and use a non-independent evidence source.

**Minimal zero-cost experiment sketch (only after authorisation; not run now).**
- Use FinQA dev and the public FinanceBench-150 to build a claim-level error corpus from public dev cases. FinanceBench-150 is CC BY-NC-4.0, lawful for non-commercial development only, and not for commercial validation, tuning or training without legal clearance. Future authorised step (not now): after owner authorisation, run a fixed generator once on these public dev cases and store outputs to build the error corpus. No execution now.
- Separately construct a small controlled claim set with correct claims and claims altered on one dimension at a time (entity, period, scale, sign, statement, scope, formula). These controlled cases diagnose check sensitivity; do not count them as natural confirmation.
- Checker inputs: the claim, attached evidence IDs and independent filing/XBRL values. The checker must be able to say “cannot verify”, “conflict”, “source supports value X but claim says Y”, and must issue a certificate kind, not just true/false. Use no paid API; deterministic extraction and arithmetic, with an optional local judge for baseline only.
- Metrics: false-accept rate on incorrect claims, accuracy/coverage on correct claims, per-check recall on defect classes, coverage at matched false-accept level, and false-reject rate. Report each ablation and a case-by-case failure log.
- Fresh confirmation: new source-disjoint EDGAR claims frozen before scoring, collected under SEC fair-access limits (Section 3.1). Do not reuse FinQA/FinanceBench as confirmation.

**What would falsify it.** (i) Adding typed checks gives no reduction in false-accept rate over numeric-only/shared-evidence checking at matched coverage; (ii) any improvement disappears against a strong LLM judge or a direct XBRL lookup; (iii) false accepts remain on the defect classes the checks claim to cover; (iv) coverage collapses so the check is unusable; (v) the checker agrees with wrong generator evidence because it is not actually independent; (vi) results on natural claims contradict the controlled diagnostic (the FinNLP scale-rule result shows this risk is real).

**Novelty risk.** **High.** This is the most crowded direction in the review, and the 2026 claim-level and self-verification papers add to the burden. A defensible contribution exists only with a crisp matched-coverage isolation, an independent-evidence design, and negative/failure analysis. Product fit is the highest of all directions.

**Why rank third.** High feasibility and highest product leverage, but the prior-art burden is heavier than H6 or H5.

### 5.5 Rank 4 — Typed evidence isolation and cross-period traps (H2)

**Falsifiable question.** With the same evidence set, context budget, retriever and generator, does a typed evidence graph (edges for statement, period, unit/scale, scope/definition and concept relation) reduce errors on cross-period, comparative-year and scale-change questions compared with a flat evidence list and an untyped graph of the same size?

**Gap targeted.** A causal, matched-budget test of typedness; error-focused evaluation on restatement/comparative/unit traps; graph update and population errors. The broad graph-RAG and financial KG space is already covered (Section 2, H2).

**Strongest baselines.** Flat RAG with the same evidence; BM25 page-scoped retrieval; table-aware RAG; untyped graph with matching node/edge budget; GraphRAG-style community/global indexing (arXiv:2404.16130, **[Preprint]**); structured XBRL lookup; typed graph with one edge family removed at a time.

**Minimal zero-cost experiment sketch (only after authorisation; not run now).**
- Use FinQA dev and TAT-QA dev to build paired evidence settings from existing questions, focusing on a cross-period/scale subset. Set the graph builder to use only deterministic parsing/XBRL facts; freeze the schema before running.
- Compare flat, untyped graph and typed graph at the same token/context budget. Use a deterministic/extractive numeric solver or a small local model only if local compute permits and the same model can serve all arms.
- Metrics: exact accuracy, tolerance-aware accuracy, error type (wrong period, wrong scale, wrong entity, wrong formula, missing evidence), context tokens and build time. Ablate each edge family and report graph population failures.
- Confirmation: fresh source-disjoint EDGAR cases; not FinQA/FinanceBench test, and not any spent or closed Atlas record.

**What would falsify it.** Typed graph does not improve cross-period/scale errors over untyped graph at matched budget; gains vanish with oracle-evidence selection or with a strong structured XBRL baseline; graph population errors exceed the benefit; or the gain is entirely due to extra context/compute rather than typing.

**Novelty risk.** **High.** HC-RAG, GBFR, FinAuditing, FinMultiHopQA and SOAR already occupy the broad space. Only a controlled typedness isolation on a fresh error-focused set would be defensible.

### 5.6 What should NOT be pursued now

- **H1 as a standalone hypothesis or paper.** Shon & Chang (2026) already names and measures year confusion; HiREC, TempFinRAG and TimelyRAG cover temporal retrieval/ranking. `ATL-ORDER-001` is exposed; `ATL-COVERAGE-001` is spent. `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. Do not chase H1 with spent data.
- **H3 as a standalone hypothesis or paper.** Adaptive and self-reflective retrieval is established. Current finance evidence does not show learned routers beating strong fixed/hierarchical retrieval; a fair test needs generation compute and multiple fixed baselines. Rerunning A/B routing comparisons against weak baselines would not be credible.
- **Broad H2, H4, H5 or H6 claims.** “We combine typed evidence graphs, deterministic verification, temporal retrieval and calibrated abstention” is not a novelty claim. Do not present the combination itself as the contribution.
- **Generic H4 claim (“deterministic verification improves reliability”).** Prior work and 2026 preprints already cover it, and rule-based verification can hurt (FinNLP 2026 diagnostic).
- **Generic H5 claim (“we add calibrated abstention”).** Without a risk-coverage curve, target risk, coverage, over-refusal measure and fresh confirmation, it is not calibrated and not publishable.
- **Generic H6 claim (“first point-in-time financial RAG” or “first amendment-aware retrieval”).** TempFinRAG and TimelyRAG already occupy this ground.
- **Page-scoped retrieval reranking on FinQA as an open question.** `ATL-R005` closed it as a permanent disadvantage for Atlas.
- **Conflict reconciliation and justified-refusal evaluations.** `ATL-R006` is closed; `ATL-R007` is blocked; no suitable free human-labelled passage-authority dataset was found.
- **Repackaging rejected `ATL-THEORY-001` claims.** The directive says only the narrow coNP-completeness corollary survives; it is not an empirical research direction for this programme.
- **Using exposed or spent data as confirmation.** FinanceBench-150, FinQA, LOFin test, `ATL-COVERAGE-001`, `ATL-ORDER-001`, `ATL-TEMP-001`, the 47-question hardening cohort and any other spent or closed Atlas record are not fresh confirmation.

---

## 6. Venues and the evidence reviewers will demand

| Venue | Fit | What reviewers will demand |
|---|---|---|
| **ACL / EMNLP / NAACL main or Findings** (ACL Rolling Review; [ACL Anthology](https://aclanthology.org/)) | Best fit for benchmark, verification, abstention and temporal-integrity papers with NLP framing | A claim beyond combination; strong baselines; ablations; significance and confidence intervals; a fresh, contamination-controlled evaluation; reproducibility and artefact release; data statement, limitations and responsible-NLP checklist. Findings still demands soundness and reproducibility, not only a plausible story. |
| **FinNLP workshop** (at ACL/EMNLP; archival or non-archival) | Good early venue for finance-specific diagnostics and negative results; lower review load | Finance relevance; clear data and licence; strong baseline; honest error analysis. A non-archival version is useful for feedback before a main-conference submission; confirm archival status before submitting. |
| **ICAIF** (ACM International Conference on AI in Finance) | Strong fit for H6 and H4 if framed around financial correctness; archival ACM proceedings | Financial validity; leakage/look-ahead controls; source and time-stamp correctness; uncertainty; reproducibility. Economic claims need more than QA accuracy. |
| **SIGIR / ICTIR / CIKM** (ACM) | Fit for retrieval-focused H2/H6/H3 work | Tuned strong IR baselines; statistical testing; efficiency and cost; reproducibility; code/artefacts. CIKM Applied track expects evidence of deployment use, which Atlas does not yet have. |
| **NeurIPS Datasets & Benchmarks** | Fit only if the main contribution is a new benchmark or resource, for example a frozen restatement/availability benchmark | Hosted data and code; licence clarity; Croissant/metadata; contamination and leakage analysis; construction and annotation validation; documentation and intended-use statement. |
| **TACL** (journal) | Fit for a substantial, well-analyzed claim with a strong evaluation | Journal-level rigour, broad relevance, response to reviewers, reproducibility; less tolerant of a narrow workshop-scale result. |
| **Finance journals (e.g. JFE, RFS)** | Not recommended for this programme | They require an economics/finance contribution and a replication package. A product QA or NLP systems result does not fit; use the finance literature as prior art, not as the target venue. |

**Practical venue order for Atlas.** Use FinNLP or a non-archival workshop for early feedback on a diagnostic. Aim a frozen, source-disjoint benchmark-plus-method result at ACL/EMNLP (main or Findings) or ICAIF. Reserve NeurIPS Datasets & Benchmarks for a benchmark-centric paper. A product-integrated verification paper without a fresh benchmark will struggle at all of these venues because “we added checks to our system” is not a research contribution.

---

## Appendix A — Required controls before any experiment is authorised

For every H1–H6 direction, record these before execution:

1. **Falsifiable question** written as a measurable comparison.
2. **Documented prior-art gap** with the closest papers and projects cited, including 2026 work.
3. **Matched baselines** including tuned BM25, dense or hybrid where applicable, a structured XBRL/metadata baseline, and the same-generator ordinary RAG.
4. **Frozen protocol** with data selection, answer semantics, licence, metrics, sample size, statistical test, target risk or minimum coverage, and stop rules, frozen before any confirmation run.
5. **Contribution-isolating ablations** (for example remove typing, independence, restatement state, check family or calibration).
6. **Explicit failure conditions** that would make the result negative.
7. **Data separation** among development, confirmation and spent sets. `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. No reuse of spent sets as confirmation.
8. **Zero-spend compliance:** only free data, open weights and local compute; no paid datasets, APIs or compute; no automatic merges.

## Appendix B — What Satwik needs to supply or decide

- The missing records `ATL-EVIDENCE-001`, `ATL-OPP-001` and `ATL-THEORY-001` (or confirmation that they should not be part of this review), plus any separate `ATL-ORDER-002` record if it exists beyond the design annex.
- `ATL-CONFIRM-002-v3` has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. Any disclosure decision is separate from this report.
- A decision on whether new human-created gold sets from SEC EDGAR are allowed under the zero-spend rule (no cash spend, but Satwik's time, annotator time and local compute), and who may author them. The H6 ranking depends on owner approval and annotator time; automated collection must follow SEC EDGAR fair-access rules (Section 3.1).
- Confirmation that `ATL-COVERAGE-001` and `ATL-R005`/`ATL-R006` remain permanently closed and that no new retrieval or conflict-reconciliation run should be attempted.
- A decision on priority between H6 (restatement-state integrity) and H5/H4 (abstention and verification), because all three are defensible but should not be started in parallel without separate frozen protocols.

---

*End of ATLAS-RESEARCH-001. This report is a review only. It does not modify any frozen protocol, closed record or negative result.*
