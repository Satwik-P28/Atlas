# ATL-ADV-001 — certificate and refusal attacks

Adversary work. No production code, promise or document is changed in this branch.

Scope: `atlas.research_claim.v1` (`research/claims.py`), the memo hash, seal and render
(`research/memo.py`), and the valuation admission decision (`research/eligibility.py`,
`research/equity.py`). The filing-answer certificate (`research/certificate_verify.py`) is a
different object; no result is claimed for it. Tests are offline and use committed fixtures.

Eight tests fail and nine controls pass. The defects are D1, D2, D3, D4, D5b, D5c, D6, D7.
D5a is an owner decision, not a defect, and is recorded as a characterisation test.

## Results

Local, run in the CI dependency set
(`pip install -e ".[dev,terminal,learning,columnar,optimization,open-data]"`):

* `tests/test_atl_adv_001_certificate_attacks.py`: 6 failed, 7 passed.
* `tests/test_atl_adv_001_refusal_attacks.py`: 2 failed, 2 passed.
* Full suite: **8 failed, 1564 passed, 17 skipped** in 118.47 s on the pushed head. An
  earlier run of the same test bytes took 108.72 s; wall time varies, the counts did not.
  The eight failures are exactly the defect tests named below; no pre-existing test fails.

Hosted CI is a different matter. The reviewer reported that the backend job is red and that
some audits inside it were skipped. I have not observed hosted CI myself, so this report
states no hosted number.

## Claim-semantics defects

1. **D1 period relabelled on a derived claim** — `claims.py:519-563`, outcome `:683-715`.
   Mutation: `net_margin.period.end` → 2023-03-31, inputs untouched. Observed: `verified`,
   while two `input ... period` checks are `passed: false` and raise no diagnostic. The test
   requires a period-specific rejection reason, so a fix that rejects for another reason
   fails it. Test: `test_derived_claim_with_a_relabelled_period_must_not_verify`.
   Established: the outcome ignores a failed period check. Not established: that any real
   report was published with the wrong period.
2. **D2 period label removed from a factual claim** — `claims.py:612-681`, guard `:626`.
   Mutation: `period = {}`, statement unchanged. Observed: `verified` with no period
   comparison at all. Test:
   `test_factual_claim_with_the_period_label_removed_must_not_verify`.
   Open policy question: `claims.py:199` writes "period unknown" into the sentence, so the
   product has no settled rule for a claim that has no complete temporal identity. Until the
   owner decides whether such a claim may ship, this test can only show that no comparison
   happens today.
3. **D3 unsupported number presented as fully verified** — `claims.py:612-681`,
   `memo.py:813-818`. Mutation: keep `value` and `evidence_ids`, change only `statement`.
   Observed line: `- Revenue was 9,999,999,999.00 USD ... _[observed_fact, verified]_`. The
   test states the invariant, not a remedy: the fabricated number must not be printed under
   a fully verified label. It parses the label exactly, so `partially_verified` is not read
   as `verified`, and it accepts either corrective outcome — rejection, or a sentence
   rebuilt from the verified value. Test:
   `test_an_unsupported_number_must_not_be_presented_as_fully_verified`.
4. **D4 model output value unbound** — model branch of `claims.py`. Mutation:
   `dcf.value_per_share` 101.2158 → 999.99 with the audit metadata kept. Observed: `verified`
   and no diagnostic at all. The test requires a diagnostic about the value, the recorded
   output or the fingerprint. Test: `test_model_output_value_swap_must_change_verification`.
   Established: nothing binds the value to an audited output. Not established: that a
   published figure was wrong.

## Export seal: one decision, two defects

`memo.py:733-788` (export manifest), `memo.py:956-969` (`verify_export`), `memo.py:58-76`
(`_hashable`, `memo_hash`).

* **D5a — export integrity beyond byte consistency: owner decision, not a defect.** A
  resealed export verifies like a clean one. That is a limit of a design that has no trust
  anchor, not a contradiction of a stated promise, and it cannot be turned into a failing
  test without deciding the remedy first. It is recorded as a characterisation test,
  `test_export_verification_reports_byte_consistency_only`, which asserts what the verifier
  returns today: byte consistency, a presence flag, and nothing about authenticity.
* **D5b — declared memo identity is never validated: confirmed gap.** Replacing
  `memo_content_hash` with 64 zeros produces no memo-related difference in the verdict. The
  test requires a difference that concerns the memo hash, or outright rejection; it does not
  prescribe a field name. Test: `test_the_declared_memo_hash_is_never_checked`.
* **D5c — canonical hash instability: confirmed inconsistency.** On a memo from the real
  `ResearchMemoService.build`, `memo_hash(memo)` does not equal `memo["content_hash"]`,
  because `build` writes `manifest.memo_id` after hashing and `_hashable` keeps it. Test:
  `test_the_published_memo_hash_is_recomputable_from_a_real_build`.

Established: byte consistency works and is stable for a clean export. Not established:
canonical memo-hash validity, research-object identity, authenticity, or the rejection of an
invalid memo identity. A memo-integrity verifier that rejected every memo would still pass
the byte-stability control.

## Valuation admission defects

5. **D6 an unclassifiable issuer is valued** — `eligibility.py:144-158`, `:247-261`,
   `equity.py:123-192`, status at `equity.py:1057-1107`. Mutation: `sic=NULL` on the AAPL
   fixture. Observed: eligibility `eligible` with method `unlevered_fcff_dcf`, valuation
   status `supported`, per-share value 241.59082981479995. The test requires refusal to reach
   the valuation: no supported status and no per-share value. Test:
   `test_missing_sic_must_be_refused_not_valued`.
6. **D7 a REIT is admitted to an industrial DCF** — `eligibility.py:186-197`, `:247-261`,
   `equity.py:179-192`. SIC 6798 declares `method: None`; the equity path returns `eligible`
   with `unlevered_fcff_dcf`. The test requires the method to equal the contract's method and
   the issuer not to be eligible; changing only the status does not satisfy it. Test:
   `test_reit_method_must_match_its_contract`.

D7 is an eligibility finding only: no REIT valuation runs and no memo is inspected.
Eligibility decides whether execution proceeds, and the top-level status is assigned
separately from the contract, so a correction must cover both admission and downstream
execution consistency.

Levels that stay separate: eligibility, execution, arithmetic validity, economic support.
No test here shows a memo published to a user with a wrong value.

## Controls that pass

A consistent derived claim still verifies. A value swap, a cited-record swap and a wrong unit
are rejected. Reordering two real cited records changes nothing. A clean export is
byte-stable, and its verdict is byte consistency only — the control says nothing about memo
integrity or authenticity.

## Profile (no optimisation)

`ResearchMemoService.build("AAPL")`, 5 warm runs, 2 vCPU, Python 3.12.3. Phases are wrapped
inside one build call, so the remainder is attributable.

| Item | ms |
| --- | ---: |
| `build` total | 2,076.31 |
| `analyse` | 2,073.12 |
| claim construction | 0.32 |
| claim verification | 1.42 |
| integrity report | 0.04 |
| assembly remainder | 1.61 |
| `render_markdown` (not in build) | 0.18 |
| `save` (not in build) | 4.14 |

Per-run remainders: 1.61, 1.71, 1.72, 1.58, 1.56 ms; sum of phases 2,074.90 ms.

cProfile of one build: the values below are **cumulative** seconds, and each is summed over
every profile entry whose function name contains the key. That aggregation is broad: `as_of`
covers 54 entries and `issuer_metrics` 39, so these are not per-call times. Internal time
(`tottime`-based) is given separately: `workspace` 2.469 (1 call), `peers` 1.024 (1 call),
`validation.run` 1.597 over 2,630 entries, `from_row` 0.612 over 50,696, `execute` 0.994 over
44,483 calls, `fetchall` 0.347 over 20,743. Every number is in
`profile_terminal_aapl.json`; other hardware will differ.

## Not checked

No browser or UI path. No live SEC, vendor or paid data. Statistical, cohort and certification
code was out of scope. `knowledge_claims.py` span verification was not attacked.

## Contract questions for the owner

1. **Export integrity:** must an export prove authenticity, or is byte consistency the
   contract? If authenticity is required, which trusted commitment provides it?
2. **Incomplete temporal identity:** may a factual claim ship with no period label, and if
   so, for which claim types?
3. **Admission and execution:** is refusal enforced in `eligibility`, in the equity path, or
   both, and must the top-level status follow the contract?
4. **Model-output binding:** what independent record must a model output be compared with?
5. **Repair order:** evidence package first, then eligibility, then claim semantics, then
   model-output binding, then export integrity, then performance. No production fix is in
   this PR.
