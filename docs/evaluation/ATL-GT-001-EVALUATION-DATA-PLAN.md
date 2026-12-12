# ATL-GT-001 -- Evaluation data plan, part 1: inventory

| item | value |
| --- | --- |
| Status | Draft plan. No label produced. No external data downloaded. |
| Base | `Satwik-P28/Atlas` `main` = `3469525` |
| Branch | `research/atl-gt-001` |
| Spend | zero: no paid data, API, compute or annotation |
| Changes | `docs/evaluation/` only. No fixture, gold, ledger, artifact, holdout or production file. PRs #81-#84 untouched. |
| Evidence level | Design and audit. It claims no measurement. |

Parts: [sources](ATL-GT-001-SOURCES.md), [mechanical gold](ATL-GT-001-MECHANICAL-GOLD.md),
[protocol and splits](ATL-GT-001-PROTOCOL.md), [human review](ATL-GT-001-HUMAN-REVIEW.md),
[rights and first step](ATL-GT-001-RIGHTS-AND-FIRST-STEP.md).

## 0. The problem

Atlas cannot currently say how often an answer is correct against independent financial
ground truth. Existing material is synthetic fixtures, labels authored by the same person who
built the resolver, and one small prospective cohort that was re-run five times while the
resolver was hardened. Buying annotation is out of scope, so this plan uses computation
first, a frozen prospective protocol second, and a very small human review third.

## 1. Inventory

Counts are read from the committed files, not from prose.

| Asset | Items | Label origin | Use | Claim supported | Claim not supported |
| --- | --- | --- | --- | --- | --- |
| Answer-semantics **development set** (`fixtures/answer_semantics/{corpus,questions,ledger,xbrl_facts}.json`, `artifacts/answer_semantics/evaluation.json`) | 24 questions / 12 filings / 11 issuers; 27 attempted, 2 dropped, 1 replaced; 2,730 XBRL facts; 22 answerable, 1 conflicting, 1 structurally absent | One author read each printed cell with a table dumper; same-accession XBRL corroborated the amount; 5 of 28 fact selectors used the reviewed value to pick among dimensions | **Development** | Descriptive behaviour on these 12 documents | Independent or population accuracy; conflict; refusal |
| **Prospective cohort v1** (`holdout_*` fixtures, `holdout_evaluation.json`) | 54 scored: 47 answerable + 7 structural abstentions; 63 attempted, 9 recorded not scored; 12 issuers; 59 printed/XBRL pairs; 1,331 facts; 2 post-run adjudications | Single author, printed cell + XBRL; protocol and selection frozen before gold; one scored run at `7d3e509` | **Development now** | One-time prospective direction at that commit: 33/47 vs 23/47, +18.5 points, sign test p = 0.0129 | Confirmation for current code: `holdout_development_iter1`-`iter5` re-ran it while the resolver was hardened (`post_holdout_development`), so it is exposed |
| **Cohort v2 protocol** (`docs/ANSWER_SEMANTICS_COHORT_V2_PROTOCOL.md`) | 0. Target 16 issuers / 20 accessions | None; requires two annotators, which zero spend does not provide | Nothing | Nothing | Any result |
| **Phase 9.6.x** (`artifacts/phase9_6*`, `docs/PHASE9_6*`) | FinanceBench open 150 rows; 112 eligible; 6 attempted; corpus 64 filings, 32 issuers, 112,484 units | Third-party human annotation (FinanceBench); Atlas wrote the scoring only | Diagnostic | Coverage and failure taxonomy at n = 6 | Accuracy; refusal; commercial use (CC-BY-NC) |
| **Synthetic fixtures** (`fixtures/sec_restatement/`, `fixtures/market/synthetic_*`, `fixtures/phase8/`) | 1 synthetic issuer, 2 filings (10-Q, 10-Q/A, revenue 100M -> 90M), 2 odd observations; 10 synthetic bars; 1 research pack | Hand-authored or generated, labelled synthetic | Development | That a code path accepts or rejects a constructed input | Any real-issuer fact |
| **Real SEC snapshots, unlabelled** (`fixtures/sec*`, `fixtures/phase9/sec`) | 4 issuers with 2,272 / 4,539 / 4,440 / 2,726 filings and 505 / 578 / 494 / 564 elements; 20 more issuers with submissions + companyfacts | No labels | Raw material | Nothing by itself | Any accuracy claim |
| **Benchmark artifacts** (`artifacts/*benchmark*.json`) | Phase 4-9.5 suites | No answer labels | Engineering | Latency and storage on one runner | Answer quality |
| PR #81, **unmerged draft** | 300 synthetic records; 500 tasks; 100 fictional issuers | Generator, no human labels | Not an asset of `main` | Nothing until merged | Any human-verified claim |

## 1.1 The three classifications

- **Synthetic:** the synthetic fixtures and PR #81. Never counted as evidence.
- **Model-assisted:** no asset is labelled by a model as gold. The five
  `post_holdout_development` iterations are model outputs used to harden code; they did not
  create labels, but they destroyed the cohort's independence. FinanceBench labels are human.
- **Human-adjudicated:** **none, independently.** There are two adjudication records (A-001
  Disney net income, A-002 JPMorgan total assets), both "single-author review, post-run",
  both leaving frozen gold unchanged and quantifying the alternative. Two records by one
  author is not adjudication between annotators.

**Consequence.** No asset may be described as independently human-verified. Cohort v1 is the
strongest thing that exists, and it is exhausted.
