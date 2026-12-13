# ATL-ADV-001 — certificate and refusal attacks

Adversary work. No production code, promise or document was changed in this branch.

Scope: `atlas.research_claim.v1` (`research/claims.py`), the export seal
(`research/memo.py`), and the refusal path (`research/eligibility.py`, `research/equity.py`).
The filing-answer certificate (`research/certificate_verify.py`) is a different object; no
result is claimed for it. Tests are offline and use committed fixtures.

```bash
.venv/bin/python -m pytest tests/test_atl_adv_001_certificate_attacks.py -q  # 5 failed, 4 passed
.venv/bin/python -m pytest tests/test_atl_adv_001_refusal_attacks.py -q     # 2 failed, 2 passed
```

Full suite: **7 failed, 1561 passed, 17 skipped** in 108.90 s; the seven failures are exactly
the tests below.

## Defects

1. **D1 derived claim, relabelled period.** Mutation: `net_margin.period.end` → 2023-03-31,
   inputs unchanged. Observed: `verified`, although two `input ... period` checks say
   `passed: false`; they raise no diagnostic and the outcome only reads diagnostics.
   Expected: not `verified`. Test:
   `test_derived_claim_with_a_relabelled_period_must_not_verify`.
2. **D2 factual claim with no period.** Mutation: `period = {}`. Observed: `verified`; the
   period check is skipped when `period.end` is absent. Expected: not `verified`. Test:
   `test_observed_fact_with_no_period_label_must_not_verify`.
3. **D3 rendered sentence never verified.** Mutation: keep `value` and `evidence_ids`, change
   only `statement` to "Revenue was 9,999,999,999.00 USD". Observed: `verified`, and the
   Markdown prints the fabricated number. Expected: the printed number is the evidenced
   number, or the claim is rejected. Test:
   `test_observed_fact_statement_number_must_match_the_verified_value`.
4. **D4 model output value swap.** Mutation: `dcf.value_per_share` 101.2158 → 999.99, audit
   metadata kept. Observed: `verified`; the value is bound to no recorded output. Expected:
   reproduced from a recorded output, or not verified. Test:
   `test_model_output_value_swap_must_change_verification`.
5. **D5 export seal.** Mutation: edit a claim and recompute `content_hash` → still matches;
   set `memo_content_hash` to `"0" * 64` → still accepted. `verify_export` compares the
   content digest with a hash from the same attacker-supplied manifest and never recomputes
   the memo hash. Test: `test_export_verification_recomputes_the_memo_hash`.
6. **D6 no SIC code, still a DCF.** Mutation: `UPDATE issuer SET sic=NULL`. Observed:
   `eligible`, `business_model: "unknown"`, `method: "unlevered_fcff_dcf"`. Expected:
   refused, because `classify_business_model(None)` declares no method. Test:
   `test_issuer_without_a_sic_code_is_not_valued_with_a_dcf`.
7. **D7 REIT valued with an industrial DCF.** SIC 6798 declares `method: None`; observed:
   `eligible` with `unlevered_fcff_dcf`, while `build_contract` returns `unsupported` for the
   same issuer. Test:
   `test_reit_without_an_implemented_method_is_not_valued_with_an_industrial_dcf`.

## Controls that pass

Swapping `value`, swapping the cited record, changing the unit to `shares`, and reordering
`evidence_ids` (a sorted, de-duplicated no-op) are handled correctly.

## Measured profile (no optimisation)

`ResearchMemoService.build("AAPL")`: **2,097 ms** median of 5 warm runs, 2 vCPU, Python 3.12.3.

| Phase | ms |
| --- | ---: |
| `analyse` | 2,137 |
| claim construction | 0.34 |
| claim verification | 1.48 |
| integrity report | 0.04 |
| assembly remainder | 0.00 (below noise) |
| `render_markdown` / `save` (outside build) | 0.14 / 1.71 |

Phases and total are separate timed calls, so their medians differ by about 2% and the
remainder clamps at zero. The claim register costs about 1.8 ms; it is not the cost.
cProfile of one build (2.759 s): `workspace` 2.469 s, `as_of` 1.588 s / 10 calls,
`issuer_metrics` 1.253 s / 6, `peers` 1.027 s, `validation.run` 0.935 s;
`evidence.model.from_row` 0.518 s / 46,775, `sqlite3.Connection.execute` 0.410 s / 22,226.

## Not checked

No browser or UI path. No live SEC, vendor or paid data. Statistical, cohort and certification
code was out of scope. `knowledge_claims.py` span verification was not attacked. Hosted CI was
not observed; all results are local.
