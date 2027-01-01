# ATL-TRIAGE-001: bounded issue and PR triage, Satwik-P28/Atlas

**UNREVIEWED DRAFT — record only. Do not merge.**

| item | value |
| --- | --- |
| Task | ATL-TRIAGE-001, bounded triage of open issues and pull requests |
| Authority | Consultant ruling ATL-AUDIT-001-R1 (2026-12-19), read-only, zero spend |
| Repository | `Satwik-P28/Atlas` (public) |
| Live snapshot | 2026-12-19, `main` at `435d6acfbd9c092fcaff394dcb964b43e378c3b6` |
| Method | GitHub REST API read-only list of open/closed issues and PRs; file and line checks on a clean clone of public `main`; public PR branch files read with `raw.githubusercontent.com` |
| Changes made | None to any issue, PR, branch, label, file or code in the repository |
| Status | Recommendations only. Independent review is required before any disposition is acted on. |

This report cites only public repository records (issues, pull requests, branches and public `main`). It does not include private repository material, private research records, secrets or restricted data.

Publication note: this revised report is committed on the public branch `atlas-triage-001-report` in `Satwik-P28/Atlas`. Only the public branch head is public.

## 1. Live counts and full lists

Checked on 2026-12-19 against the public GitHub API (`/issues?state=open`, `/pulls?state=open`, `/pulls?state=closed`).

- Open non-PR issues: **57**. This matches the ruling ATL-AUDIT-001-R1 count of 57. The earlier product audit in PR #85 counted **56 issues before #92 existed**.
- Open pull requests: **12 before this PR (#97) opened; 13 open now including #97**. The pre-existing 12 **differs** from the ruling ATL-AUDIT-001-R1 count of 8. PR #85 stated 56 open issues and did not state an open PR count.
- The difference from 8 is 4 new draft record-only report PRs created on 2026-12-19: **#93, #94, #95, #96**. PR #97 is the fifth new draft PR.
- PR #91 is **closed and unmerged** (closed 2026-12-16T20:01:06Z). It is not in the open PR count.
- Repository `open_issues_count` is **70** = 57 issues + 13 PRs (with #97 open).
- All 57 open issues were author `Satwik-P28`. 54 have labels; #73, #79, #92 have none; none is assigned.
- There is **no PR #36**. GitHub returns 404 for `/pulls/36`. Issue #36 exists and is listed below. The task's "PR #36" is treated as issue #36.

### 1.1 Open issues (non-PR), 57

All dates are UTC, `created` / `updated`. All authors are `Satwik-P28`. Labels are shown only where present.

| # | Title | State | Created | Updated | Labels |
| --- | --- | --- | --- | --- | --- |
| 2 | Test the offline quickstart on a clean machine | open | 2026-12-01 | 2026-12-01 | documentation, help wanted, good first issue |
| 3 | Add a minimal Python example for evidence-backed financial answers | open | 2026-12-01 | 2026-12-01 | documentation, help wanted, good first issue |
| 4 | Improve the answer certificate screen for keyboard users | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 5 | Test Atlas MCP with a real client and document setup | open | 2026-12-01 | 2026-12-01 | documentation, help wanted |
| 6 | Independently verify one real SEC filing answer | open | 2026-12-01 | 2026-12-01 | help wanted |
| 7 | Publish a short tutorial on original versus restated financial facts | open | 2026-12-01 | 2026-12-01 | documentation, good first issue |
| 8 | Add package README metadata for the next release | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 10 | [Math] Audit DCF discounting against exact arithmetic | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 11 | [Math] Verify bond pricing and duration with finite differences | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 12 | [Math] Check portfolio optimization certificates on tiny problems | open | 2026-12-01 | 2026-12-07 | enhancement, help wanted |
| 13 | [Math] Test financial units and dimensional consistency | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 14 | [Math] Study numerical stability of financial ratios near zero | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 15 | [Math] Derive independent checks for scenario sensitivity | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 16 | [Research] Design a prospective independent financial QA evaluation | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 17 | [Research] Investigate untitled managed-basis reconciliation tables | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 18 | [Research] Investigate note-only financial evidence resolution | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 19 | [Research] Investigate Total assets footnote citation mismatch | open | 2026-12-01 | 2026-12-08 | bug, help wanted |
| 20 | [Research] Create a certificate tampering threat matrix | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 21 | [Research] Measure refusal precision and coverage separately | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 22 | [Data] Add synthetic fiscal-year boundary fixtures | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 23 | [Data] Test duplicate and conflicting XBRL facts | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 24 | [Data] Evaluate optional XBRL DQC rule integration | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 25 | [Data] Benchmark columnar retrieval at 10 million rows | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 26 | [Data] Design a redistributable open-data release and restore test | open | 2026-12-01 | 2026-12-16 | enhancement, help wanted |
| 27 | [Data] Add a Parquet market-data onboarding design | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 28 | [Data] Test amendments that do not change reported values | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 29 | [Data] Create a synthetic CSV import edge-case fixture | open | 2026-12-01 | 2026-12-15 | enhancement, help wanted, good first issue |
| 30 | [Data] Check evidence identifiers across SQLite and columnar projections | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 31 | [Data] Document SEC publication-time uncertainty | open | 2026-12-01 | 2026-12-01 | documentation, enhancement, help wanted, good first issue |
| 32 | [Engineering] Profile memory use of cold large-filing parsing | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 33 | [Engineering] Add property tests for malformed HTML tables | open | 2026-12-01 | 2026-12-09 | enhancement, help wanted |
| 34 | [Design] Redesign empty states for first-time users | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 35 | [Design] Improve financial certificate readability on mobile | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 36 | [Design] Design a clear visual language for verification status | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 37 | [Design] Create a concise Atlas product demo storyboard | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 38 | [Design] Improve GitHub Pages landing page information hierarchy | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 39 | [Design] Audit color contrast and chart labels | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 40 | [Finance] Validate a cash-flow statement reconciliation independently | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 41 | [Finance] Document DCF assumptions and terminal-value pitfalls | open | 2026-12-01 | 2026-12-01 | documentation, enhancement, help wanted, good first issue |
| 42 | [Finance] Test comparable-company normalization edge cases | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 43 | [Finance] Design multi-period financial comparison support | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 44 | [Finance] Review bank-specific financial ratio definitions | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 45 | [Finance] Write an evidence-first equity research memo example | open | 2026-12-01 | 2026-12-01 | documentation, enhancement, help wanted, good first issue |
| 46 | [Engineering] Prototype a safe local read-only sandbox for Atlas | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 47 | [Engineering] Measure startup and demo installation performance | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 48 | [Engineering] Test database backup and restore with certificates | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 49 | [Engineering] Design a safe local scheduling contract | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 50 | [Integration] Create a reproducible Jupyter notebook walkthrough | open | 2026-12-01 | 2026-12-01 | documentation, enhancement, help wanted, good first issue |
| 51 | [Integration] Test MCP tool input validation and error messages | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 52 | [Integration] Design a JSON evidence export example for other tools | open | 2026-12-01 | 2026-12-01 | documentation, enhancement, help wanted, good first issue |
| 53 | [Testing] Add an independent macOS or Windows usability report | open | 2026-12-01 | 2026-12-01 | testing, help wanted, good first issue |
| 54 | [Testing] Audit PDF memo export for pagination and disclosures | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted, good first issue |
| 55 | [Testing] Test comparison behavior with missing financial periods | open | 2026-12-01 | 2026-12-01 | enhancement, help wanted |
| 57 | [Documentation] Create a guide for reproducing negative research results | open | 2026-12-01 | 2026-12-01 | documentation, enhancement, help wanted |
| 73 | [RQ-ATLAS-001] Publication Evidence Researcher: regret-locality evidence dossier | open | 2026-12-03 | 2026-12-03 | none |
| 79 | Research priority: blinded filing QA and exact revision-impact coverage | open | 2026-12-03 | 2026-12-03 | none |
| 92 | Atlas remains experimental: unresolved financial correctness and verification defects prevent release approval | open | 2026-12-16 | 2026-12-16 | none |

### 1.2 Open pull requests, 12 before #97 opened (13 with #97)

| # | Title | State | Created | Updated | Author | Head SHA | Base SHA |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 81 | AtlasBench: synthetic development corpus and SEC candidate ingestion | open/draft | 2026-12-05 | 2026-12-06 | Satwik-P28 | `9117f85e40a16fabdbf3c6676722574e71857956` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 82 | Research: reversible MCP response folding and native codec controls | open/draft | 2026-12-06 | 2026-12-06 | Satwik-P28 | `ee9364a3d7257b50435f18eb89ea0de131d9972a` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 83 | Score a footnoted row label against the reviewed one | open (not draft) | 2026-12-08 | 2026-12-08 | attilayener | `047c621e47252abda3674f08983196535d068fbb` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 84 | Pin the malformed-HTML table parser invariants | open (not draft) | 2026-12-09 | 2026-12-09 | attilayener | `ace26866fac0d085f215497d994c8d2fabab042d` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 85 | docs(audit): ATL-PROD-001 product audit - install, docs, issues, evidence semantics, certificates, roadmap | open/draft | 2026-12-12 | 2026-12-12 | Satwik-P28 | `429e509490431e627c1a5bdecaef1ddfb84cc281` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 86 | Plan independent financial ground truth without spend | open/draft | 2026-12-12 | 2026-12-15 | Satwik-P28 | `38feae544385ded94db97a3c4b042d6a8a447eba` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 88 | ATL-ADV-001: failing tests for seven certificate and refusal defects | open/draft | 2026-12-13 | 2026-12-13 | Satwik-P28 | `a6fd47e020bd94d83773d5351dc5031e89e94a8d` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 89 | docs(review): record independent final review of ATL-GT-001 | open/draft | 2026-12-15 | 2026-12-15 | Satwik-P28 | `13c0ca06822d5031eb2a98a98ffd9430326c391e` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| 93 | ATLAS-RESOURCES-001: frontier-model access research report (record only) | open/draft, new record-only | 2026-12-19 | 2026-12-19 | Satwik-P28 | `1cc07ff0d805582d35e3175efe9dbe1b2e997d2a` | `435d6acfbd9c092fcaff394dcb964b43e378c3b6` |
| 94 | ATL-PROV-001: bounded record provenance report (record only) | open/draft, new record-only | 2026-12-19 | 2026-12-19 | Satwik-P28 | `4bd9d1efd9c194d4f4437fc244e0029d4d65ee19` | `435d6acfbd9c092fcaff394dcb964b43e378c3b6` |
| 95 | ATLAS-MARKET-001: competitor and customer research report (record only) | open/draft, new record-only | 2026-12-19 | 2026-12-19 | Satwik-P28 | `9eb12a3c8e8feb1acf3e3c004df6c94bca58e06f` | `435d6acfbd9c092fcaff394dcb964b43e378c3b6` |
| 96 | ATL-RECON-001: repository reconciliation report (record only) | open/draft, new record-only | 2026-12-19 | 2026-12-19 | Satwik-P28 | `bc8800611307f07ff5640f390566e7e52d4f9f67` | `435d6acfbd9c092fcaff394dcb964b43e378c3b6` |

Closed PR relevant to this triage: **#91** (ATL-FIX-003, total debt). State closed, draft, **not merged**, closed 2026-12-16T20:01:06Z, base `435d6acfbd9c092fcaff394dcb964b43e378c3b6`, head `9f8541041208d9fa1768753bbbc2a8ac33189e84`.

## 2. Issue triage

Evidence line numbers refer to public `main` at `435d6ac`. "Audit" means PR #85 (ATL-PROD-001) where it gives a reproduction; those claims were not all re-run here. The audit's findings were spot-checked on current `main` for the three blockers.

Priority key: P0 financial correctness, security or data integrity (immediate escalation); P1 core product reliability and reproducibility; P2 usability, installation, documentation; P3 research opportunities; P4 speculative, obsolete or duplicate.

| # | Component | Problem summary | Evidence | Dependencies / duplicate | Priority | Recommended disposition |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | CLI / onboarding | Clean-machine quickstart test | Audit: clean install passes; `serve --db-path` was ignored, fixed by merged PR #87 / ATL-FIX-001 (commit `a69c177`) | Same measurement family as #47, #53 | P2 | Keep open. Re-run on `435d6ac`; the documented blocker is now fixed. |
| 3 | Docs / examples | No minimal Python example | `examples/stock_research_integration/` only (audit) | — | P2 | Keep open, good first issue. |
| 4 | Web UI | Certificate workflow not keyboard-usable | Not reproducible without a browser (audit) | #35, #39 UI verification | P2 | Keep open. |
| 5 | MCP | Real-client MCP test missing | `tests/test_mcp_sdk_interop.py` exists (audit) | #51 | P4 | Recommend close as stale after one check by the owner. |
| 6 | Verification / docs | No independent SEC filing answer check | No third-party record (audit) | #79 (blinded QA) | P2 | Keep open. |
| 7 | Docs / examples | Original vs restated tutorial missing | `docs/examples/POINT_IN_TIME.md` exists (audit) | — | P4 | Recommend close as stale. |
| 8 | Packaging | PyPI package lacks README metadata | Audit: `readme` key missing in `pyproject.toml` | — | P2 | Keep open, one-line change. |
| 10 | Finance / FEC | DCF discounting not audited against exact arithmetic | Audit: conventions only | — | P3 | Research review. |
| 11 | Finance | Bond pricing and duration not checked by finite differences | No test (audit) | — | P3 | Research review. |
| 12 | Decision / optimizer | Portfolio optimization certificates not checked | Comment by CustomBooch (2026-12-07) offering to take the case | — | P3 | Research review; ask contributor for PR. |
| 13 | Core units / terminal metrics | Generic beginner test matrix for units and dimensional consistency. It is **not** the tracker for the live `read_models.py` defect | **Live defect, untracked:** `read_models.py:740-758` hard-codes `"unit": "USD"`; PR #85 reports a unit/currency defect in derived terminal metrics. `core/units.py` guards exist and are not called there. #13 is a generic `good first issue` test task | PR #85; needs a new or restated P0 issue for the derived-metrics unit/currency defect | P2 (related test task) | Keep #13 as a P2/P3 test task. Open a new (or restated) P0 issue for the derived-metrics unit/currency defect. Do not mark #13 itself P0 without owner restatement. |
| 14 | Finance | Ratios near zero not tested | No test (audit) | — | P3 | Research review. |
| 15 | Finance | Scenario sensitivity not independently checked | No test (audit) | — | P3 | Research review. |
| 16 | Evaluation | Prospective independent QA protocol | `docs/ANSWER_SEMANTICS_COHORT_V2_PROTOCOL.md` is design only (audit); PR #86 now holds the active protocol/plan | Overlaps PR #86 and #79 | P4 | Prefer to reframe it to point at PR #86 while that PR is draft. Do not close it before unmerged PR #86 lands. |
| 17 | Evidence / statement scope | Untitled managed-basis reconciliation tables now produce an unjustified refusal or abstention, not a wrong statement | On main, `FINANCIAL_ANSWER_HARDENING.md` §6 and PR #85 both say untitled reconciliation tables now produce a refusal instead of a wrong answer (`statement_scope.py` refuses `note`/`unknown`; refusal reasons `statement_scope_unresolved`, `not_found`). The table layout still cannot be identified, so the refusal is unjustified. PR #85 and `FINANCIAL_ANSWER_HARDENING.md:137-139` | Statement-scope blocker named in the ruling; overlaps #18 | **P0** | P0 follows the ruling's named release blocker and issue #92, not a live wrong-answer demonstration. Keep open. |
| 18 | Evidence | Note-only evidence unresolvable | Audit: mechanism fixed, `test_financial_answer_hardening.py:136` accepts unanimous notes | #17 | P4 | Recommend close as fixed. |
| 19 | Evaluation scoring | `Total assets(a)` citation scored as failure | **Live on main:** `src/atlas/research/answer_semantics.py:591-606` still compares `row_label.strip().lower()` literally, while `financial_concepts.py:147` has `canonical_label`. ATL-FIX-002 (merged PR #90) fixed footnote values, not this scorer comparison | Fixed by open PR #83; PR #84 is stacked on #83 | P1 | Keep open. Review and merge PR #83 (then #84). |
| 20 | Verification | No certificate tampering threat matrix | `CERTIFICATE_WALKTHROUGH.md` has 3 cases (audit) | PR #88 reproductions overlap | P3 | Research review. |
| 21 | Evaluation | Refusal precision and coverage not separated | `ANSWER_SEMANTICS_HOLDOUT_REPORT.md` reports both (audit) | — | P4 | Recommend close as stale. |
| 22 | Data / temporal | No fiscal-year boundary fixtures | Audit at base `3469525`: `table_cells.py:156` takes the printed 4-digit year (that is the audit line; on main, line 156 is the period-header parser and `_YEAR_RE` is at line 255); `period_of_report` unused; no February 52/53-week fixture | Overlaps #43 | P1 | Keep open, higher priority. |
| 23 | Evidence / XBRL | Duplicate and conflicting facts; cross-filing disagreement not reported | **Live:** `kernel.py:389-403` returns `later_filing_same_period` for non-amendment later filing; `selection_sql.py:88-99` marks `conflicting` only within one availability instant; PR #85 reports cross-filing disagreement with no contradiction recorded | Cross-filing contradiction blocker | **P0** | Escalate under cross-filing blocker. Keep open, restated to the defect. |
| 24 | Institutional / XBRL | Optional DQC rule integration | `dqc_rules: not_run` by design (audit) | — | P3 | Research review. |
| 25 | Data / columnar | 10M-row benchmark not run | Not checked; hardware blocked (audit) | — | P3 | Research review. |
| 26 | Data rights / open data | Open-data release and restore test | Partly covered (audit); issue updated 2026-12-16 | #30 | P1 | Keep open. |
| 27 | Data / market | Parquet onboarding design | `pyarrow` extra only (audit) | — | P3 | Research review. |
| 28 | Evidence / amendments | Amendments with unchanged values untested | No such pair in fixtures (PR #85) | PR #85 | P1 | Keep open. |
| 29 | Data / CSV | Synthetic CSV import edge-case fixture | Contributor suirindo commented 2026-12-15 with a six-row probe | — | P2 | Keep open; coordinate with contributor. |
| 30 | Evidence / storage | Evidence identifiers across SQLite and columnar projections | Partly verified (audit) | #26 | P1 | Keep open. |
| 31 | Data docs | SEC publication-time uncertainty undocumented | `docs/HISTORICAL_AVAILABILITY.md` exists (audit) | — | P4 | Recommend close as stale. |
| 32 | Engineering / ingestion | Cold large-filing memory use unprofiled | No artifact (audit) | — | P2 | Keep open. |
| 33 | Testing | Property tests for malformed HTML tables | Open PR #84 adds 3 Hypothesis properties; base `3469525`, stacked on PR #83 | PR #84 | P1 | Keep open; merge path is #83 then rebase #84. |
| 34 | Web UI | Empty states not redesigned | UI task (audit) | — | P2 | Keep open. |
| 35 | Web UI | Certificate readability on mobile | No browser run (audit) | #4, #39 | P2 | Keep open. |
| 36 | Web UI | Visual language for verification status | Design task (audit); **this is issue #36, not a PR** | #4, #35, #39 | P2 | Keep open. |
| 37 | Design | Product demo storyboard | Design task (audit) | — | P2 | Keep open. |
| 38 | Docs site | Landing page information hierarchy | Needs Pages site (audit) | — | P2 | Keep open. |
| 39 | Web UI | Colour contrast and chart labels | No artifact (audit) | #4, #35 | P2 | Keep open. |
| 40 | Finance | Cash-flow statement reconciliation not independently validated | No tie-out test (audit) | — | P1 | Keep open. |
| 41 | Docs / finance | DCF assumptions and terminal-value pitfalls | Partly documented (audit) | — | P2 | Keep open. |
| 42 | Finance | Comparable-company normalization edge cases | Partly covered (audit) | — | P3 | Research review. |
| 43 | Finance | Multi-period comparison support | Single-period only (audit) | #22 | P3 | Research review. |
| 44 | Finance / institutional | Bank ratio definitions | Partly covered (audit) | — | P3 | Research review. |
| 45 | Docs / finance | Evidence-first memo example | `memo.py` exists, no example (audit) | — | P2 | Keep open. |
| 46 | Engineering / security | Safe local read-only sandbox | No code (audit) | — | P3 | Research review. |
| 47 | Engineering / onboarding | Startup and demo timing | PR #85 reports measured startup and demo timing; ATL-FIX-001/002 changed startup paths | Same measurement family as #2, #53 | P4 | Recommend close after the PR #85 measurement is accepted; or merge into #2. |
| 48 | Engineering / storage | Backup and restore with certificates | No certificate case (audit) | Data integrity in scope | P1 | Keep open; consider P0 review. |
| 49 | Engineering | Safe local scheduling contract | No code (audit) | — | P3 | Research review. |
| 50 | Docs / integration | Reproducible Jupyter notebook walkthrough | No notebook (audit) | — | P2 | Keep open. |
| 51 | MCP | Tool input validation and error messages | `test_mcp_protocol.py:253-283` exists (audit) | #5 | P4 | Recommend close as stale. |
| 52 | Integration / docs | JSON evidence export example | Partly `/api/answers/certificate` (audit) | — | P2 | Keep open. |
| 53 | Testing / onboarding | Independent macOS or Windows usability report | Linux only (audit) | #2, #47 | P2 | Keep open. |
| 54 | Testing / PDF | PDF memo export pagination and disclosures | `research/pdf.py` exists, not audited (audit) | — | P2 | Keep open. |
| 55 | Testing / comparison | Missing-period comparison imputes values | Audit: the imputation claim is false. `tests/test_company_comparison.py:136-146` cover the unknown-company and coverage findings (line 163 is the currency/scope/coverage classifier test, not a missing-period test). PR #85 also notes a wrong refusal reason when a requested period is missing | — | P4 | Recommend close the imputation claim as not reproduced. If wanted, open a focused issue for the `period_not_found` refusal reason. |
| 57 | Docs | Guide for reproducing negative results | Documented per phase (audit) | — | P2 | Keep open. |
| 73 | Research process | RQ-ATLAS-001 regret-locality dossier | Claim card merged via PR #76 (`docs/research/regret-locality-claim-card.md`); the issue comment calls the card provisional | #79 | P4 | Recommend close or archive as the merged provisional card (PR #76). |
| 79 | Research | Blinded filing QA and revision-impact priority note | Priority statement; now covered by PR #86 protocol and #6 | #6, PR #86 | P3 | Research review. |
| 92 | Release notice | Release blocked by unresolved financial correctness and verification defects | Matches live blockers on `435d6ac` (§4) | Blocks release | **P0** | Keep open until all three blockers close with independent review. This notice is not a substitute for fixes. |

## 3. Open PR triage

Known audit blockers checked against `main` `435d6ac`:
- **Total-debt missing-as-zero (and double count): still present.** `read_models.py:740-758` sums with `or 0` for a missing component, hard-codes `"unit": "USD"`, and its own note says a missing component is treated as zero. `core/concepts.py:486-499` says both components must be present and a partial sum is not total debt. PR #85 reports a total-debt overstatement from this cause; it is not fixed on main. PR #91 addressed it but is closed unmerged.
- **Cross-filing contradictions: still present.** `evidence/kernel.py:389-403` and `evidence/selection_sql.py:88-99` only report contradictions at equal availability instants; later disagreeing filings become `later_filing_same_period`.
- **Statement scope: partly mitigated, still open.** `research/statement_scope.py` classifies notes, consolidating groups and titles and refuses `note`/`unknown` with reasons such as `statement_scope_unresolved` and `not_found`. Untitled reconciliation tables now produce an unjustified refusal, not a wrong statement. The layout still cannot be identified; this is a named blocker under the ruling, not a live wrong-answer demonstration (issue #17; PR #85; `FINANCIAL_ANSWER_HARDENING.md` §6).

| PR | What it changes | Base → head | Relation to blockers | Stale / superseded | Recommended disposition |
| --- | --- | --- | --- | --- | --- |
| 81 | Draft research: AtlasBench synthetic corpus and SEC candidate ingestion, 48 files (`benchmarks/atlasbench/`, workflows) | `3469525` → `9117f85` | None of the three; research/evaluation data | Base 14 days behind `main`, no conflict signal checked; draft by design | Keep draft. Route to research review (P3). Do not merge now. |
| 82 | Draft research: reversible MCP response folding codec benchmark, 8 files under `experiments/mcp_folding/` | `3469525` → `ee9364a` | None | Base behind `main`; draft | Keep draft. Research review (P3). |
| 83 | Contributor fix for #19: canonicalises row label in `answer_semantics.py` (`_labels_match`, `EVALUATION_VERSION` bump), updates `docs/ANSWER_SEMANTICS_EVALUATION.md`, adds 3 tests; 3 files | `3469525` → `047c621` (1 commit) | Not one of the three blockers, but fixes a live scoring defect on `main` (`answer_semantics.py:591-606`). GitHub reports `mergeable: true`, state clean | Base predates ATL-FIX-001/002 (`3469525..435d6ac` touched `financial_concepts.py` and `financial_answers.py`, not `answer_semantics.py`); `canonical_label` exists at `financial_concepts.py:147`. Not superseded | **Recommend review for merge.** Rebase or CI check on `435d6ac` first. Also closes #19. |
| 84 | Contributor tests for #33: 3 Hypothesis properties in `tests/test_properties.py`; **contains PR #83's 3 files too** (4 files, 2 commits) | `3469525` → `ace2686` | None | Stacked on #83; GitHub mergeable state unknown at check time | Merge after #83, or rebase to drop #83's commits; do not merge out of order. |
| 85 | Record-only draft audit `docs/audits/ATL-PROD-001-product-audit.md`; 1 file | `3469525` → `429e509` | Documents the three named blockers and related evidence findings in the public PR branch. Its roadmap items 3–5 match the blockers | Base `3469525`; its counts (56 issues, PRs #83/#84) are now older than live state (57 issues, 13 PRs with #97). ATL-AUDIT-001-R1 supersedes it as the ruling, not as evidence | Keep as draft record. Do not merge as current state. Its findings are still valid evidence for #13, #17, #19, #23, #29, #47. |
| 86 | Draft research plan: ATL-GT-001 independent financial ground truth without spend; 28 files under `docs/evaluation/`, 107 commits | `3469525` → `38feae5` | None of the three directly; concerns evaluation ground truth | Head `38feae5` includes revision 0.3.1 that scopes plan §2 to the development corpus (checked at `ATL-GT-001-EVALUATION-DATA-PLAN.md` §2). PR #89 reviewed earlier head `88343a7` and failed point 4 on the unscoped text | Keep draft. Needs fresh independent review at `38feae5`; research review (P3). Do not merge. |
| 88 | Draft research: ATL-ADV-001 failing tests for eight certificate and refusal reproductions (six settled, two provisional); 6 files (`tests/test_atl_adv_001_*`, `research/atl-adv-001/*`) | `3469525` → `a6fd47e` | Related to certificate/refusal correctness, not the three named blockers. The reproductions and their status are in the public PR branch | Base `3469525`; draft; not superseded | Keep draft. Escalate for research review because several reproductions touch financial-correctness claims. No merge. |
| 89 | Record-only draft: independent final review of PR #86 at `88343a7`; adds `docs/evaluation/ATL-GT-001-FINAL-REVIEW.md` | `3469525` → `13c0ca0` | None | **Stale relative to PR #86 head `38feae5`**: it reviews `88343a7` and records point 4 fail, which revision 0.3.1 addresses | Keep draft as record. Do not merge. A new review of `38feae5` is needed; do not treat this record as approval. |
| 93 | New record-only draft: `research/ATLAS-RESOURCES-001.md` (frontier-model access research); 1 file | `435d6ac` → `1cc07ff` | None | Current base, new 2026-12-19 | Record only. Do not merge. Route to research review separately. |
| 94 | New record-only draft: `research/ATL-PROV-001.md` (bounded provenance report); 1 file | `435d6ac` → `4bd9d1e` | None | Current base, new 2026-12-19 | Record only. Do not merge. |
| 95 | New record-only draft: `research/ATLAS-MARKET-001.md` (competitor and customer research); 1 file | `435d6ac` → `9eb12a3` | None | Current base, new 2026-12-19 | Record only. Do not merge. |
| 96 | New record-only draft: `research/ATL-RECON-001.md` (repository reconciliation); 1 file | `435d6ac` → `bc88006` | None | Current base, new 2026-12-19 | Record only. Do not merge. |

### 3.1 PR #91 and issue #92

- **PR #91** (ATL-FIX-003, total debt aggregation and evidence coverage) was a draft on base `435d6ac`, head `9f85410`, 8 commits, 37 files (+7173/-174). It is now **closed unmerged**. Public PR records show that independent exact-head review returned NEEDS_WORK and that the consultant ordered a design-level stop. A frozen reconciliation specification, accepted by an independent reviewer, is required before further implementation. Recommended disposition: **do not reopen or merge**. Keep the branch as evidence. A new, bounded change for the total-debt missing-as-zero blocking issue needs its own frozen spec and review.
- **Issue #92** is the public release-blocker notice: "Atlas remains experimental: unresolved financial correctness and verification defects prevent release approval." It is consistent with live `main` at `435d6ac`: the total-debt zero-fill, cross-filing contradiction and statement-scope gaps remain. Recommended disposition: **P0, keep open** until each blocker is fixed, independently reviewed and verified on `main`. Close only after that, not now.
- **PR #36** does not exist. Issue #36 is a UI design issue (see §2).

## 4. Flags

### 4.1 P0 findings not among the three known blockers

1. **Unit and currency guard missing in derived terminal metrics (currently untracked).** `src/atlas/terminal/read_models.py:740-758` hard-codes `"unit": "USD"` for additive metrics and `or 0` for missing components; `core/units.py` compatibility guards are not called there. PR #85 reports a unit/currency defect in these metrics. This is a live financial-correctness defect on `main` `435d6ac`, not covered by the three named blockers. Issue #13 is a generic beginner test-matrix task (`good first issue`), not a tracker for this defect. Recommend a new (or restated) P0 issue for the derived-metrics unit/currency defect, and list #13 as the related test task (P2/P3) until then. Scope any fix with the total-debt work but do not merge it into the stopped #91 branch without a frozen spec.
2. **`_fact_for` ignores `period_start` (latent).** `read_models.py:546` matches on concept and `period_end` only. PR #85 calls it latent; it can select a duration fact of a different period with the same end date. Recommend folding into the same P0 review.
3. **Issue #48 backup/restore with certificates** is a data-integrity topic, currently P1 in §2; it does not show a known live defect and is not escalated to P0 here.
4. **PR #88 reproductions** are research tests, not verified production defects, so they are not added to P0. The PR lists eight failing reproductions (six settled, two provisional) of certificate and refusal defects in its public branch. Several touch financial-correctness claims and should get early review.

### 4.2 Duplicate or overlapping clusters

- **#17 / #18 / #19 / #23:** one evidence-subsystem area. #18 is fixed; #19 is fixed by open PR #83; #17 and #23 are live P0 blockers.
- **#2 / #47 / #53:** one clean-machine measurement; #47 is already measured in the audit; #2's documented CLI blocker is fixed by ATL-FIX-001.
- **#5 / #51:** MCP testing; both have existing tests per the audit and can close as stale together.
- **#22 / #43:** fiscal-year boundaries and multi-period comparison share period mapping.
- **#4 / #35 / #36 / #39:** UI accessibility/readability/visual-language cluster; none was verified in a browser.
- **#16 / #79 / PR #86:** evaluation protocol work; #16 and #79 can point at PR #86 instead of staying separate.
- **Stale/done candidates for closure (#5, #7, #16, #18, #21, #31, #47, #51, #55, #73):** ten issues. Each closure needs owner confirmation; this report changes nothing. (#16 is a reframe candidate while PR #86 is draft, not a closure before it lands.)
- **PR #83 / PR #84:** #84 is stacked on #83 and contains its commits. Merge order matters.

### 4.3 Contradictions or differences from the audit findings

- **PR count:** the ruling ATL-AUDIT-001-R1 says 8 open PRs; the live count before this PR opened was 12 because #93–#96 were opened on 2026-12-19, and it is 13 now including #97 (`open_issues_count` 70). Issue count 57 matches the ruling. PR #85 (ATL-PROD-001) counted 56 open issues before #92 and did not state an open PR count.
- **Issue #92** was opened 2026-12-16, after the ATL-PROD-001 audit (which counted 56 issues) and before ATL-AUDIT-001-R1; the ruling's 57 includes it.
- **#2 / quickstart `--db-path`:** the blocker "`serve --db-path` ignored" reported in PR #85 is fixed on main by merged PR #87 (ATL-FIX-001, commit `a69c177`). #2 should be read as a clean-machine re-test, not as the unfixed CLI defect.
- **#19 / footnote:** ATL-FIX-002 (merged PR #90) fixed footnote value preservation, but the citation-scoring mismatch in `answer_semantics.py` is still live on `435d6ac`. PR #83 is still needed.
- **#47 timing:** PR #85 reports that timing was measured; the issue text still presents timing as unmeasured. It is a stale issue, not an open measurement gap for Linux.
- **PR #85 audit roadmap item 1 and 2** are now implemented on main (PR #87 and PR #90), while items 3–5 (total debt, cross-filing, statement scope) remain. The report is a historical record and must not be merged as a description of current `main`.
- **PR #89 review** failed point 4 at PR #86 head `88343a7`; PR #86 head `38feae5` has since scoped plan §2 to the development corpus. The review record is stale, not a current rejection or approval.

## 5. Recommended next steps (modest, evidence-based)

1. Escalate the two live P0 blockers with open tracking (#17 statement scope, #23 cross-filing contradictions) and the unowned total-debt zero-fill defect (no open issue currently tracks it on the tracker; #91 is closed).
2. Open a new (or restated) P0 issue for the derived-metrics unit/currency defect. Keep #13 as the related P2/P3 test task. Do not bundle a fix into the stopped #91 work without a frozen spec.
3. Keep #92 open until all blockers pass independent review on `main`.
4. Review PR #83 (and then rebase/merge PR #84) to close #19 and #33; verify on `435d6ac`.
5. Ask the owner to confirm closure of the stale/done issues (#5, #7, #18, #21, #31, #47, #51, #55, #73), and reframe #16 to point at PR #86 while it is draft.
6. Keep all draft research PRs (#81, #82, #85, #86, #88, #89, #93–#96) as draft records. Route them to separate research review. Do not merge.
7. Request a fresh independent review of PR #86 at `38feae5`; mark PR #89 as reviewing an older head, not as approval.

*End of UNREVIEWED DRAFT report.*
