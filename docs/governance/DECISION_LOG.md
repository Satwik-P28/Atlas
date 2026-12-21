# Atlas Decision Log

This file is the established record location for Atlas governance decisions. Entries are append-only. Corrections are added as new entries, not as edits to earlier entries.

## ATL-RELEASE-002-R1 (2026-12-20): PR #84 governance incident and disposition

- PR #84, "Pin the malformed-HTML table parser invariants", was submitted by external contributor `attilayener`.
- PR #84 was merged into `main` at 2026-12-20T22:12:02Z by `Satwik-P28` as merge commit `0ca616bd5b30dca26f2098991b0d88d6885a7e8d`. The previous main was `9401fb446a7ed23b4514b42f31cb51ee06d4cae3`. The PR head was `ace26866fac0d085f215497d994c8d2fabab042d`.
- On 2026-12-19 the owner required two changes and stated: "Merge authorization has not been granted." The head did not change, no independent review was submitted, and the API shows 0 reviews.
- The actual merge diff `9401fb44..0ca616bd` changes `tests/test_properties.py` only (+113/-0). The 4-file PR API diff was caused by the branch being stacked on already-merged PR #83 commit `047c621e4725`. No production code entered through PR #84.
- Exact-head CI on `0ca616bd`: run `50686903165` (CI) succeeded, run `50687491098` (adversarial certificate verification) succeeded, and all 15 check runs succeeded.
- Audit finding: the tests are safe but weak. The determinism test's second parse is an LRU cache hit. The width assertion is tautological. The tests pass vacuously with empty parser output. There is no raw-cell check. Malformed-markup cases are absent. No frozen data, rights inventory, secrets, fixtures or production behavior were affected.
- Disposition: retain merge commit `0ca616bd`. Revert is not authorized. Branch `revert-84-test/malformed-html-table-properties` at `78986a8930147bc1e67ae025cb32bcd89741627e` must not be executed. PR #84 is a governance breach, not a demonstrated production defect. It is technically non-blocking for release, but this record and restored merge controls are mandatory before release.
- Corrective action: an independently reviewed P2 follow-up PR will fix four test issues: clear `_parse_cached` between parses; remove or replace the tautological width assertion; assert at least one table and one cell per example; and add raw-cell and malformed-markup checks. Mutation checks will show that empty parser output fails the tests.
- Preventive action: every subsequent PR, including external contributions, requires exact-head independent acceptance, successful CI, resolution of mandatory review findings, and explicit merge authorization. Assess branch protection enforcement at zero cost.

## ATL-GT-001-R4 (2026-12-19): PR #89 closure

- PR #89 was closed as superseded, not merged, at head `13c0ca06822d5031eb2a98a98ffd9430326c391e`.
- Point 4 was resolved by commits `38feae544385ded94db97a3c4b042d6a8a447eba` and `767db4ebacf995c6cd3869437307cbfd93972435` in merged PR #86, with regression coverage in `docs/evaluation/cohort/test_plan_section_2_scope.py`.
- The historical review document remains in the closed PR. No main-tree copy is required.

## Correction to ATL-RELEASE-002-R1 (2026-12-20): corrective-action controls

This append-only entry adds two controls to the corrective action in ATL-RELEASE-002-R1. The prior entries are unchanged.

- The independently reviewed P2 follow-up PR requires a separate owner and reviewer.
- The P2 follow-up PR has no auto merge.

## ATL-RELEASE-002-R1 corrective-action closure (2026-12-20): PR #106 merged

This append-only entry closes the corrective test action from ATL-RELEASE-002-R1. Prior entries are unchanged.

- PR #106 was merged into `main` at 2026-12-20T23:16:52Z as merge commit `9ba249f1c024078db9cd27826ffab723768c9afa`. The previous main was `3d115e44935b0fe3432a3766ca74f0dd24ebed28`. The PR head was `99d7e371d37462853306c5751bcab7dc2a60d36b`.
- The PR #84 corrective test action is closed.
- Independent exact-head ACCEPT at `99d7e37` was verified and remained valid through merge.
- All four corrective requirements were satisfied: clear `_parse_cached` between parses; replace the tautological `width` assertion; assert at least one table and one cell per example; and add raw-cell and malformed-markup checks.
- Mutation evidence confirmed non-vacuity: the old tests stayed green under empty `parse_tables()` and empty `extract_cells()` output, while the new tests failed under both mutations (3 failed and 2 failed, respectively).
- Exact-head evidence included 7 property tests passed, full suite 1676 passed/17 skipped, `compileall` and `git diff --check` clean, CI run `50691741806` success, clean merge-tree, and no private content.
- PR #106 is a P2 test-only correction and changes `tests/test_properties.py` only (+98/-37). It changes no production code and grants no release authorization.
- The separate requirement to verify restored merge controls before release remains open.

## ATL-WO-4-R3 (2026-12-20): unit-scale amendment decisions Q1–Q6

- Consultant ruling ATL-WO-4-R3 resolved Q1–Q6 for the joint ATL-WO-1 / ATL-WO-4 unit-scale amendment (`governance/workorders/ATL-WO-1-WO-4-unit-scale-amendment.md` in private `Satwik-P28/Atlas-development`).
- **Q1:** derived monetary units always emit the singular canonical word (`thousand`, `million`, `billion`, `trillion`); never aliases (`000`, `mm`, `bn`) or plurals.
- **Q2:** accept plural scale words (`thousands`, `millions`, `billions`, `trillions`) and normalize them to the singular canonical equivalent.
- **Q3:** keep `MODEL_VERSION="atlas.materialized_metrics.v4"` and add an independent unit-scale semantics revision to snapshot identity and validation; reject or regenerate snapshots without the current revision.
- **Q4:** both `mismatch_kind` and `mismatch_inputs` are required on WO-1 `reported_total_debt`, `derived_total_debt`, `total_debt`, `ev`, and `ev_revenue`, including empty or `null` values.
- **Q5:** `mismatch_inputs` uses canonical order `total_debt`, `cash_and_equivalents`, `market_cap`, `ev`, `revenue`, filtered to applicable inputs; tests assert exact ordered lists.
- **Q6:** preserve WO-1 `missing_inputs` exactly; direct `ev` adds only `total_debt` and `cash_and_equivalents`, and direct `ev_revenue` adds only `revenue`; extra diagnostics belong in `mismatch_inputs`.

## ATL-WO-4-R4 (2026-12-20): research-path scope

- Consultant ruling ATL-WO-4-R4 selected Option A for bounded research-path scope.
- `src/atlas/research/table_cells.py` and `src/atlas/research/financial_answers.py` are allowed for shared-parser consolidation only. The joint amendment requires one authoritative shared scale parser across terminal and research financial-answer paths, with no duplicate parser and no general refactoring.

## ATL-WO-4-R5 (2026-12-20): parser scope, footnote `000s`, and metadata

- Consultant ruling ATL-WO-4-R5 selected Option A for the remaining parser-scope blockers and the footnote `000s` boundary.
- `src/atlas/research/certificate_verify.py` and `src/atlas/research/table_geometry.py` are added to the bounded scale-only consolidation.
- Footnote `000s` normalizes to `000` only at the footnote-text boundary, including certificate reconstruction; general parsing still rejects `USD 000s` as `unknown_unit`.
- Research refusal metadata is additive: `mismatch_kind` is added to the existing `_refuse` shape without changing `outcome` or `reason`, preserving backward compatibility.

## ATL-WO-4-R6 (2026-12-20): freeze merge authorization and base-drift note

- Consultant ruling ATL-WO-4-R6 authorized the freeze merge of private `Satwik-P28/Atlas-development` PR #47 at exact head `0cac85ba2051bd74a24586e13c19d8e979b4362b` into private `main` `58702b9106f4e30a656199e74973ef387a69a34a`.
- PR #47 was marked ready for review and merged by standard merge commit only. Merge commit: `4e8740d6c749ffd1d6f36b6d388d0ab1d34af94a`. Parents: `58702b9106f4e30a656199e74973ef387a69a34a` and `0cac85ba2051bd74a24586e13c19d8e979b4362b`.
- All 6 CI check runs on the exact head succeeded: Backend tests and audits; Frontend test, typecheck and build; Database migration integrity; Research, market-evidence and rights integrity; Clean-checkout reproducibility (committed fixtures only); Browser acceptance (Playwright, Ubuntu runner).
- Post-merge diff `58702b91..4e8740d6` adds only `governance/workorders/ATL-WO-1-WO-4-unit-scale-amendment.md` (+294/-0). The merged blob `1d56b510b6c175b3d830ea4dc2b0c2198bd4b843` is byte-identical to the accepted PR head text, and the document keeps **Priority: P0**.
- Base-drift note: the amendment records original private base `0470dddb9e7abb05bd1cd8cdd2c4997dc28de02b`. The base at merge was `58702b9106f4e30a656199e74973ef387a69a34a`. The drift is the governance-only ATL-ADV-002 OD-1 binding specification addendum and its SDK path correction, unrelated to ATL-WO-1 / ATL-WO-4.
- Zero spend. This record covers the freeze merge only. It does not authorize WO-4 implementation or the merge of PR #102.
