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
