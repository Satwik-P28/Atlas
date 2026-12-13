# ATL-ADV-001 — certificate and refusal attacks

Adversary work. No production code, promise or document is changed in this branch.

Scope: `atlas.research_claim.v1` (`research/claims.py`), the memo hash, seal and render
(`research/memo.py`), and the eligibility decision (`research/eligibility.py`,
`research/equity.py`). The filing-answer certificate (`research/certificate_verify.py`) is a
different object; no result is claimed for it. Tests are offline and use committed fixtures.

Nine tests fail and eight controls pass. Seven defects are named; D5 has three tests.

```bash
.venv/bin/python -m pytest tests/test_atl_adv_001_certificate_attacks.py -q  # 7 failed, 6 passed
.venv/bin/python -m pytest tests/test_atl_adv_001_refusal_attacks.py -q     # 2 failed, 2 passed
```

Full suite: **9 failed, 1563 passed, 17 skipped** in 108.82 s. The nine failures are exactly
the tests below. No pre-existing test fails, and the backend job is red only because these
defect tests are red by design.

## Defects

1. **D1 period relabelled on a derived claim** — `claims.py:519-563`, outcome at `:683-715`.
   Mutation: `net_margin.period.end` → 2023-03-31, inputs untouched. Observed: `verified`
   with two `input ... period` checks `passed: false` and no diagnostic; the outcome reads
   only diagnostics and arithmetic. Test:
   `test_derived_claim_with_a_relabelled_period_must_not_verify`.
2. **D2 period label removed from a factual claim** — `claims.py:612-681`, guard `:626`.
   Mutation: `period = {}`, statement unchanged. Observed: `verified` without any period
   comparison. `claims.py:199` anticipates an unknown period, so a fix must keep
   period-independent claim types working. Test:
   `test_factual_claim_with_the_period_label_removed_must_not_verify`.
3. **D3 rendered sentence never verified** — `claims.py:612-681`, `memo.py:813-818`.
   Mutation: keep `value` and `evidence_ids`, change only `statement`. Observed: the memo
   section prints `Revenue was 9,999,999,999.00 USD ... _[observed_fact, verified]_`.
   Test: `test_the_rendered_statement_number_must_match_the_verified_value`.
4. **D4 model output value unbound** — `claims.py` model branch. Mutation:
   `dcf.value_per_share` 101.2158 → 999.99 with the audit metadata kept. Observed:
   `verified`; nothing compares the value with a recorded output. Scope: the claim that the
   value is unbound, not that a published figure was wrong. Test:
   `test_model_output_value_swap_must_change_verification`.
5. **D5 export seal** — `memo.py:733-788`, `memo.py:956-969`, `memo.py:58-76`.
   * 5a: after editing a claim and recomputing `content_hash`, the export verifies with the
     same verdict as the clean one; verification is byte consistency only.
   * 5b: replacing `memo_content_hash` with 64 zeros returns an identical verdict; the field
     is tested for presence, never compared with the memo.
   * 5c: `build` writes `manifest.memo_id` after hashing and `_hashable` keeps it, so the
     published memo hash cannot be recomputed from the published memo.
   Tests: `test_a_resealed_export_is_indistinguishable_from_a_clean_one`,
   `test_the_manifest_memo_hash_is_never_compared_with_the_memo`,
   `test_the_memo_hash_survives_the_manifest_seal_order`.
   Byte consistency, canonical memo integrity, research-object identity and authenticity are
   four different things. Only the first is implemented, and authenticity needs a commitment
   the attacker cannot recompute. That is an owner decision, not a test.
6. **D6 missing SIC is DCF-eligible** — `eligibility.py:144-158`, `:247-261`,
   `equity.py:123-192`. `classify_business_model(None)` declares no method and
   `build_contract` says `unsupported`, but `_valuation_eligibility` takes the
   operating-company branch. Test:
   `test_missing_sic_makes_an_unclassifiable_issuer_eligible_for_a_dcf`.
7. **D7 REIT is DCF-eligible** — `eligibility.py:186-197`, `:247-261`, `equity.py:179-192`.
   SIC 6798 declares `method: None`; the equity path returns `eligible` +
   `unlevered_fcff_dcf`. Test:
   `test_reit_is_eligible_for_a_method_its_contract_reports_unsupported`.

D6 and D7 are **eligibility findings only**. They do not show a REIT valuation running, a
published memo, a wrong per-share number, or a user receiving a wrong report. Those four
levels — eligibility, execution, arithmetic validity, economic support — are separate and
only the first is tested here.

## Controls that pass

A consistent derived claim still verifies; a value swap, a cited-record swap and a wrong
unit are rejected; reordering two real cited records changes nothing; a clean export is
byte-stable. The last two are non-vacuous: the ordering test cites two records.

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
| assembly remainder (all work not in the four phases) | 1.61 |
| `render_markdown` (not in build) | 0.18 |
| `save` (not in build) | 4.14 |

Per-run remainders: 1.61, 1.71, 1.72, 1.58, 1.56 ms — all positive, sum of phases 2,074.90 ms.
cProfile of one build, cumulative seconds summed over entries whose name matches:
`workspace` 2.469 (1 call), `as_of` 1.599, `validation.run` 1.597, `issuer_metrics` 1.357,
`peers` 1.024 (1 call), internal time `execute` 0.994 over 44,483 calls, `from_row` 0.612 over
50,696, `fetchall` 0.347 over 20,743. Every number above is in
`profile_terminal_aapl.json`; a run on other hardware will differ.

## Not checked

No browser or UI path. No live SEC, vendor or paid data. Statistical, cohort and certification
code was out of scope. `knowledge_claims.py` span verification was not attacked. Hosted CI for
this PR was not observed from here; the counts above are local.

## Needs the owner

1. A decision on D5: what the export seal is meant to guarantee, and whether a trusted
   commitment exists.
2. Confirmation that a factual claim may never be published without a period label, or the
   list of claim types that may.
3. Whether the fix for D6/D7 belongs in eligibility or in the equity path — the two disagree
   today.
