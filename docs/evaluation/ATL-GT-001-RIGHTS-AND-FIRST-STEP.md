# ATL-GT-001 -- part 6: data rights and storage

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md).

| Source | Redistribute? | Compute and publish? | Stays local | Cite |
| --- | --- | --- | --- | --- |
| **SEC EDGAR filings** | SEC says public information may be copied or further distributed with citation. No licence file. Issuer-authored, so no public-domain claim | Yes: values, accessions, URLs, digests, acceptance times, short printed figures | Filing bodies, snapshots, `var/` | SEC; issuer, form, accession, period |
| **SEC `companyfacts`** | Same access policy; derived view | Yes: values and the fact's `accn`/`tag`/`end`/`unit` | Bulk downloads and caches | `data.sec.gov`, accession |
| **SEC Financial Statement Data Sets** | Free download, government open data, no accuracy guarantee, reprocessed Dec 2024 | Yes, with quarter and reprocessing caveat | ZIPs and `num.txt` extracts | SEC DERA, quarter |
| **FinQA** | MIT file and CC BY 4.0 site both allow redistribution with attribution; **unsure which governs the data** | Yes, with both licence statements quoted | -- | Chen et al., arXiv 2109.00122 |
| **ConvFinQA** | MIT | Yes | -- | Chen et al., arXiv 2210.03849 |
| **TAT-QA** | **No.** Three-way conflict; most restrictive reading is non-commercial; excluded by owner ruling | Do not use | -- | Cite the conflict, not the data |
| **DocFinQA** | **Unsure.** `mit` tag only, no licence text, SEC contexts | Aggregate counts only, if at all | Any extracted context | Reddy et al., ACL 2024 short |
| **FinanceBench** | **No.** CC-BY-NC-4.0 tag, no LICENSE file, full set private, 150 public rows | Aggregate metrics only, non-commercial | Question and answer text | Islam et al., arXiv 2311.11944 |
| **FinDER** | **No.** CC-BY-NC-4.0 tag | Aggregate metrics, non-commercial | `10-k.zip` and passages | LinqAlpha, arXiv 2504.15800 |

**Unsure, flagged rather than guessed:** whether the SEC sentence is a licence or an access
policy; whether FinanceBench's and FinDER's tags bind with no licence file; whether DocFinQA's
bare `mit` tag covers the SEC text inside its contexts; whether derived SEC data-set tables
may be mirrored; whether FinQA's MIT file or its site statement governs the data.

**Repository rule.** Commit accessions, URLs, digests, dates, short printed figures and
derived numbers. Never commit filing bodies or a third-party corpus. This matches
`docs/ANSWER_SEMANTICS_EVALUATION.md` section 10 and does not weaken it.

Part 7 (the smallest first step), the falsifiers and the frozen wording are in
[`ATL-GT-001-FIRST-STEP.md`](ATL-GT-001-FIRST-STEP.md).
