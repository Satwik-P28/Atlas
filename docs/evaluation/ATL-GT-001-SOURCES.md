# ATL-GT-001 -- part 2: free candidate sources

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). Terms are read from primary artefacts.
Where a primary source is silent or contradictory the cell says **unsure**; no count is guessed.

| Source | Terms | What the labels are | How produced | Known defects | Mechanically checkable? |
| --- | --- | --- | --- | --- | --- |
| **FinQA** (arXiv 2109.00122) | MIT `LICENSE`; project site says CC BY 4.0. **Unsure which governs the data.** Both allow reuse with attribution | 8,281 Q; human question, human reasoning program, `exe_ans` = program execution, `gold_inds` = supporting rows | 11 finance experts on Upwork | 2022 `table_row_to_text` bug leaked labels; context is a sub-700-word excerpt; ACL 2024 Findings: 10.38% missing-evidence, 25% wrong-evidence model failures | **Yes for arithmetic** from the shipped table, but the filing must be re-fetched. `filename` is ticker/year/page, not an accession |
| **ConvFinQA** | MIT | 14,115 turns; `exe_ans`, per-turn `gold_ind` | Human turns; machine-simulated skeletons | Test labels withheld; same excerpt problem | Same as FinQA |
| **TAT-QA** | **Three-way conflict:** MIT file, CC BY README, "non-commercial" abstract. Excluded by owner ruling 2026-12-09 | 16,552 Q; human answer, `derivation`, `scale` | ~30 students, two verification rounds by five verifiers | Table-cell evidence is heuristic; no company, CIK or accession field | **No**: nothing to check against |
| **DocFinQA** (ACL 2024 short) | HF tag `mit` only, no LICENSE file, 24-byte card. **Unsure** | 7,437 Q; FinQA questions reused; generated Python programs | Programs auto-generated; only test set "manually verified", no protocol or agreement | No evidence field; no identifier field; renamed `updated_test.json` with no changelog | **No** |
| **FinanceBench** (arXiv 2311.11944) | HF tag `cc-by-nc-4.0`, no LICENSE file, full set private, 150 public rows. Non-commercial | Human question, answer, justification, evidence page | 20 annotators, 13 contributed, ~10% senior review; metrics subset templated | Third-party audit: 15 of 51 numeric golds differ between shipped files by exactly 100x; pages 0-indexed while the paper says 1-indexed; authors concede some golds are contestable | **Partly:** PDFs ship, but no accession field and contradictory page convention |
| **FinDER** (arXiv 2504.15800) | HF tag `cc-by-nc-4.0`, attribution prose, no LICENSE file | 5,703 triplets; `references` = 1-6 passages | Analyst query logs; human draft standardised by GPT-o1; two experts selected passages | Free-text answers; no accession or ticker; filings only as a 142 MB zip | Citation yes by passage text; answer no numeric field |
| **SEC EDGAR 10-K/10-Q** | SEC: public information "may be copied or further distributed ... without the SEC's permission" with citation. No licence instrument. User-Agent + 10 requests/s. Filings are issuer-authored, so no public-domain claim | **No labels**: the filing prints the table, XBRL tags the value | Issuer-prepared | Amendments; duplicate facts; dimensions; occasional sign or scale errors | **Yes, strongest route:** printed cell and same-accession XBRL fact are two authorities |
| **SEC Financial Statement Data Sets** | Free, no registration; government open data; SEC "cannot guarantee the accuracy"; reprocessed Dec 2024 | `sub.txt`, `num.txt`, `tag.txt`, `pre.txt` | SEC-derived from filed XBRL | Derived, not authoritative; custom tags; quarters not comparable across the reprocessing | **Yes for level and arithmetic**, but no printed cell |
| **SEC XBRL `companyfacts`** | No auth; same access rules; derived view | Every tagged fact with `accn`, `end`, `filed`, `form`, `frame` | Derived from filed XBRL | 54% repeats in recent 10-Ks (XBRL US); dimensions invisible without the member; silent restatements; unit and sign errors | **Yes**, with strict accession and dimension filters. Never authoritative over the filing |
| **SECQUE** (arXiv 2504.04596) | MIT | 565 expert Q with accession, page, item | Expert-written | Answers graded by an LLM judge; no verbatim evidence | Join key yes; gold value no |

## Three strongest free sources

1. **SEC EDGAR filings + same-accession XBRL.** Public access, no payment, mechanically
   checkable at scale, and the only option with no licence conflict. It is not free of
   licence doubt: corrected 2026-12-14, because part 6 records that whether the SEC
   sentence is a licence or an access policy stays unsure, and the SEC row above says no
   licence instrument exists.
2. **FinQA.** MIT file, 8,281 human questions with programs; arithmetic checkable; licence
   stated two ways.
3. **FinanceBench, 150 public rows.** Human answers and evidence pages with PDFs, but
   non-commercial, no licence file, and a measured 100x unit defect.

TAT-QA and DocFinQA are not used: TAT-QA by owner ruling, DocFinQA because its licence tag has
no licence text and its release has no evidence field.
