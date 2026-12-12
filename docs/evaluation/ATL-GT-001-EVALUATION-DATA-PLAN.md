# ATL-GT-001 -- Evaluation data plan, part 1: inventory, revision 0.2

| item | value |
| --- | --- |
| Status | Draft plan, revision 0.2. No label produced. No external data downloaded. |
| Base | `Satwik-P28/Atlas` `main` = `3469525` |
| Branch | `research/atl-gt-001` |
| Spend | zero: no paid data, API, compute or annotation |
| Changes | `docs/evaluation/` only. No fixture, gold, ledger, artifact, holdout or production file. PRs #81-#84 untouched. |
| Evidence level | Design and audit. The pilot is provisional and certifies nothing. |

Parts: [sources](ATL-GT-001-SOURCES.md), [mechanical gold](ATL-GT-001-MECHANICAL-GOLD.md), [protocol and splits](ATL-GT-001-PROTOCOL.md), [validation cohort](ATL-GT-001-VALIDATION-COHORT.md), [human review](ATL-GT-001-HUMAN-REVIEW.md), [rights and first step](ATL-GT-001-RIGHTS-AND-FIRST-STEP.md).

Revision 0.2 repairs the GT-B review. The main changes: the snapshot count, the label-origin language, what the 47-item check proves, fact identity, same-accession operands, the independent oracle, one statistical model and one cohort rule.

## 0. The problem

Atlas cannot currently say how often an answer is correct against independent financial ground truth. Existing material is synthetic fixtures, labels authored by the same person who built the resolver, and one small prospective cohort that was re-run five times while the resolver was hardened. Buying annotation is out of scope, so this plan puts computation first, a frozen prospective protocol second, and a very small human review third.

## 1. Inventory

Counts are read from the committed files, not from prose.

| Asset | Items | Label origin | Use | Claim supported | Claim not supported |
| --- | --- | --- | --- | --- | --- |
| Answer-semantics **development set** | 24 questions / 12 filings / 11 issuers; 27 attempted, 2 dropped, 1 replaced; 2,730 facts; 22 answerable, 1 conflicting, 1 absent | One author read each printed cell with a table dumper; same-accession XBRL corroborated the amount; 5 of 28 fact selectors used the reviewed value to pick among dimensions | **Development** | Descriptive behaviour on these 12 documents | Independent or population accuracy; conflict; refusal |
| **Prospective cohort v1** | 54 scored: 47 answerable + 7 abstentions; 63 attempted, 9 not scored; 12 issuers; 59 printed/XBRL pairs; 1,331 facts; 2 post-run adjudications | Single author, printed cell + XBRL; protocol and selection frozen before gold; one scored run at `7d3e509` | **Development now** | One-time prospective direction at that commit: 33/47 vs 23/47, +18.5 points, sign test p = 0.0129 | Confirmation for current code: five later iterations re-ran it as `post_holdout_development` |
| **Cohort v2 protocol** | 0. Target 16 issuers / 20 accessions | None; requires two annotators | Nothing | Nothing | Any result |
| **Phase 9.6.x** | FinanceBench open 150 rows; 112 eligible; 6 attempted; corpus 64 filings, 32 issuers | **Externally authored human annotation** (FinanceBench); Atlas wrote the scoring only | Diagnostic | Coverage and failure taxonomy at n = 6 | Accuracy; refusal; commercial use (CC-BY-NC) |
| **Synthetic fixtures** | 1 synthetic issuer, 2 filings, 10 synthetic bars, 1 research pack | Hand-authored or generated, labelled synthetic | Development | That a code path accepts or rejects a constructed input | Any real-issuer fact |
| **Real SEC snapshots, unlabelled** | 5 full copies (AAPL, GOOGL, IBM, MSFT, WMT) and 20 filtered `phase9/sec` copies; 5 CIKs appear in both, so **20 unique issuers** | No labels | Raw material | Nothing by itself | Any accuracy claim |
| **Benchmark artifacts** | Phase 4-9.5 suites | No answer labels | Engineering | Latency and storage on one runner | Answer quality |
| PR #81, **unmerged draft** | 300 synthetic records; 500 tasks; 100 fictional issuers | Generator, no human labels | Not an asset of `main` | Nothing until merged | Any human-verified claim |

## 1.1 The three classifications

- **Synthetic:** the synthetic fixtures and PR #81. Never counted as evidence.
- **Model-assisted:** no Atlas asset is labelled by a model as gold. The five `post_holdout_development` iterations are model outputs used to harden code; they did not create labels, but they destroyed the cohort's independence.
- **Externally labelled:** FinanceBench contains human-authored labels by other people. Those labels are independent of Atlas, and they are third-party, so they cannot certify Atlas's own procedure.
- **Human-adjudicated by Atlas:** **none, independently.** There are two adjudication records (A-001 Disney net income, A-002 JPMorgan total assets), both single-author, post-run, both leaving frozen gold unchanged. Two records by one author is not adjudication between annotators.

**Consequence.** No Atlas asset may be described as independently human-verified. Cohort v1 is the strongest Atlas-authored asset that exists, and it is exhausted. FinanceBench is independent annotation, not Atlas gold.
