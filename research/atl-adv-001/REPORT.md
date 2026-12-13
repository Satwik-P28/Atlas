# ATL-ADV-001 — certificate and refusal attacks

Adversary work. No production code, promise or document is changed in this branch.

Scope: `atlas.research_claim.v1` (`research/claims.py`), the memo hash, seal and render
(`research/memo.py`), and valuation admission (`research/eligibility.py`,
`research/equity.py`). The filing-answer certificate (`research/certificate_verify.py`) is a
different object; no result is claimed for it. Tests are offline and use committed fixtures.

Eight tests fail and ten pass. The failing reproductions are D1, D2 (provisional), D3, D4,
D5b, D5c, D6 and D7. D5a is a decision for the owner, not a defect.

## Results

Local, in the CI dependency set
(`pip install -e ".[dev,terminal,learning,columnar,optimization,open-data]"`):

* `tests/test_atl_adv_001_certificate_attacks.py`: 6 failed, 8 passed.
* `tests/test_atl_adv_001_refusal_attacks.py`: 2 failed, 2 passed.
* Full suite: **8 failed, 1565 passed, 17 skipped**, recorded in `full_suite_run.txt` with the
  head it ran on and the full list of failures. The log commit adds no test change.

These are local numbers. The reviewer reported hosted CI run 49076799697: source compilation,
clean-checkout reproducibility, research, market-evidence and rights-integrity checks passed;
the backend suite was still running at inspection. I have not observed hosted CI myself, so
this report makes no hosted claim.

## Settled reproductions

1. **D1 period relabelled on a derived claim** — `claims.py:519-563`, outcome `:683-715`.
   Mutation: `net_margin.period.end` → 2023-03-31, inputs untouched. Observed: `verified`,
   while two `input ... period` checks are `passed: false` and raise no diagnostic. The test
   requires a non-verified outcome plus period-related diagnostic evidence; it does not
   establish that the period is the only cause of a future refusal. Test:
   `test_derived_claim_with_a_relabelled_period_must_not_verify`.
2. **D3 unsupported number presented as fully verified** — `claims.py:612-681`,
   `memo.py:813-818`. Mutation: keep `value` and `evidence_ids`, change only `statement`.
   Observed line: `- Net income was 9,999,999,999.00 USD ... _[observed_fact, verified]_`.
   The test establishes two properties together: a valid control claim renders exactly once,
   carries the verified value and is labelled exactly `verified`; and no line labelled
   exactly `verified` may print a number other than the claim's verified value. The check
   compares numbers, not one formatting. Refusing to render the invalid claim, labelling it
   differently, or rebuilding its sentence from the verified value all satisfy it. Test:
   `test_an_unsupported_number_must_not_be_presented_as_fully_verified`.
3. **D4 model output value unbound** — model branch of `claims.py`. Mutation:
   `dcf.value_per_share` 101.2158 → 999.99 with the audit metadata kept. Observed: `verified`
   and no diagnostic at all. The test requires a non-verified outcome plus a diagnostic about
   the value, the recorded output or the fingerprint. A diagnostic in that category is
   evidence that the failure is reported in the right category; it is not proof that the
   value is bound to an audited output. Test:
   `test_model_output_value_swap_must_change_verification`.
4. **D6 an unclassifiable issuer is valued** — `eligibility.py:144-158`, `:247-261`,
   `equity.py:123-192`, status at `equity.py:1057-1107`. Mutation: `sic=NULL` on the AAPL
   fixture. Observed: eligibility `eligible` with method `unlevered_fcff_dcf`, valuation
   status `supported`, per-share value 241.59082981479995. The test asserts that the returned
   analysis has no supported status and no per-share value. It does not observe an internal
   decision to skip execution; it observes the result of the call. Test:
   `test_missing_sic_must_be_refused_not_valued`.
5. **D7 a REIT is admitted to an industrial DCF** — `eligibility.py:186-197`, `:247-261`,
   `equity.py:179-192`. SIC 6798 declares `method: None`; the equity path returns `eligible`
   with `unlevered_fcff_dcf`. The test requires the method to equal the contract's method and
   the issuer not to be eligible. Scope: helper level. No REIT valuation runs. Test:
   `test_reit_method_must_match_its_contract`.
6. **D5c canonical hash instability** — `memo.py:58-76`, `memo.py` build sequence. On a memo
   from the real `ResearchMemoService.build`, `memo_hash(memo)` does not equal
   `memo["content_hash"]`, because `build` writes `manifest.memo_id` after hashing and
   `_hashable` keeps it. Test:
   `test_the_published_memo_hash_is_recomputable_from_a_real_build`.

## Provisional reproduction

**D2 period label removed from a factual claim** — `claims.py:612-681`, guard `:626`.
Provisional because the product has no settled rule for an incomplete temporal identity:
`claims.py:199` writes "period unknown" into the sentence. If the owner decides that such a
claim may ship, the expected outcome changes. Until then the test records that the period
comparison runs only when a period end exists, so a claim whose sentence names a period
verifies without any record for that period being compared. Test:
`test_provisional_factual_claim_with_the_period_label_removed_must_not_verify`.

## Export seal: one decision, one gap, one inconsistency

`memo.py:733-788` (export manifest), `memo.py:956-969` (`verify_export`), `memo.py:58-76`
(`_hashable`, `memo_hash`).

* **D5b — declared memo identity is never validated: confirmed gap, remedy open.** Replacing
  `memo_content_hash` with 64 zeros produces no failed memo check. The test accepts a
  controlled `ValidationError`; any other exception fails the test, so an unrelated runtime
  error cannot pass it. Otherwise the verdict must change in a memo-related field whose value
  reads as a failure — false, absent or a failure word. Informational metadata does not
  satisfy it. Which field and which verdict shape are the owner's decision. Test:
  `test_the_declared_memo_hash_is_never_checked`.
* **D5a — integrity beyond byte consistency: owner decision.** Earlier in this work an export
  whose claim was edited and whose digests were recomputed verified like a clean one. That is
  an observation from earlier evidence, not a contract, and this branch does not re-establish
  whether such a reseal is detected. Two characterisation tests record only facts about the
  bytes: an untouched export is byte-consistent, and a resealed export is byte-consistent
  with its own digest. Neither test requires the absence of stronger checks, so a future
  verifier may add them.

Established: byte consistency works and is stable. Not established: canonical memo-hash
validity, research-object identity, authenticity, or the rejection of an invalid identity. A
memo-integrity verifier that rejected every memo would still pass the byte-stability control.

## Admission: where a correction must reach

Eligibility decides whether execution proceeds, and the top-level status is assigned
separately from the contract. A correction must therefore cover both admission and downstream
execution consistency. The levels stay separate: eligibility, execution, arithmetic validity,
economic support. No test here shows a memo published to a user with a wrong value.

## Controls that pass

A consistent derived claim still verifies and still renders with the verified value. A value
swap, a cited-record swap and a wrong unit are rejected. Reordering two real cited records
changes nothing. A clean export is byte-stable. These controls do not prove that a fix was
correct; they only fail if a fix breaks the behaviour they cover.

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

Every selected-function value in `profile_terminal_aapl.json` is an **aggregated cumulative
time** (`cumulative_s`) with an **aggregated call count** (`calls`). Each is the sum over all
profile entries whose function name contains the key, not a per-call or per-function time.
Aggregated cumulative seconds and aggregated calls: `workspace` 2.469 / 1, `peers` 1.024 / 1,
`as_of` 1.599 / 54, `validation.run` 1.597 / 2,630, `issuer_metrics` 1.357 / 39, `from_row`
0.612 / 50,696, `execute` 0.994 / 44,483, `fetchall` 0.347 / 20,743. The script measures no
separate internal time and the number of distinct profiler entries behind each key is not
recorded. The broad finding stands: one build is about 2.08 s and almost all of it is
`analyse`.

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
