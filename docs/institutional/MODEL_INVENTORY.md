# Model inventory (Phase 11.3)

The Phase 11.2 report stated that Atlas has no DCF. **That statement was wrong**, and this document
exists because of it: the model inventory had looked only at `atlas.finance` and `atlas.decision` and
never at `atlas.fec`, where the DCF actually lives, or at `atlas.research.equity`, where a second
valuation path lives. Both are real, both are reachable by users (the terminal API and an MCP tool),
and one of them was wrong.

This is the corrected inventory, the method used to build it, and what is still absent.

## Method

1. `grep` for valuation vocabulary (`dcf`, `terminal value`, `wacc`, `multiple`) over `src/`, and read
   every hit rather than trusting the module name.
2. Enumerate the exposure surface: MCP `ToolSpec` entries, terminal API routes, CLI commands.
3. Run each entry point, not just import it — a model that cannot execute is not a model.
4. Validate independently (`experiments/phase11_3/dcf_validation.py`) and record what the validation
   does **not** cover.

## Inventory

| Model | Module | Exposed through | Validated against | Status |
| --- | --- | --- | --- | --- |
| European option price and Greeks | `atlas.finance.options` | library | QuantLib 1.44 `AnalyticEuropeanEngine`, put-call parity | 89-check suite, Phase 11.2 |
| Implied volatility | `atlas.finance.options` | library | round trip through the analytic price | Phase 11.2 |
| Bond price/yield, duration, convexity, DV01 | `atlas.finance.curves` | library | closed form + central finite differences | Phase 11.2 |
| Par-curve bootstrap | `atlas.finance.curves` | library | par-bond reconstruction, discount-factor identities | Phase 11.2 |
| Covariance (sample, Ledoit-Wolf) | `atlas.decision.estimators` | library | NumPy, linear algebra | Phase 11.2 |
| Min-variance, mean-variance, mean-CVaR | `atlas.decision.baselines` | library | independent CVXPY programs | Phase 11.2 |
| Risk and performance statistics | `atlas.finance.statistics` | library | order statistics, closed forms | Phase 11.2 |
| **Unlevered DCF (FCFF)** | **`atlas.fec.valuation`** | **`POST /api/valuation/dcf`, MCP `run_scenario` / `run_supported_model`** | **independent implementation, 15 checks, Phase 11.3** | **present; mid-year convention fixed in 11.3** |
| **Reverse DCF (solve for g, margin, growth, WACC)** | **`atlas.fec.valuation`** | **`POST /api/valuation/reverse`** | **inversion round trip, Phase 11.3** | **present** |
| **Sensitivity and scenario grids** | **`atlas.fec.valuation`** | **`POST /api/valuation/scenarios`** | monotonicity checks, Phase 11.3 | present |
| Research valuation (DCF + component audit) | `atlas.research.equity` | research dossier / `GET /api/research/validation/{id}` | none independent | present, duplicated logic |
| Bank and insurer adjustments | `atlas.research.institutions`, `atlas.open_data.integration` | research path | none | present, sector-limited |
| Comparable multiples | — | — | — | **absent** |
| LBO | — | — | — | **absent** |
| Monte Carlo / simulation-based valuation | — | — | — | **absent** |

## The defect that validation found

The FEC `npv` and `discount` operators discounted **mid-year** cash flows at `t + 0.5` instead of
`t − 0.5`, pushing every projected flow one full period too far back and understating value by a factor of
`1 + r` relative to the convention's own definition (equivalently `√(1+r)` below the end-year
convention). `atlas.research.equity` discounted the same
flows at `t − 0.5`, so the two paths disagreed on the same assumptions.

| Check | Before | After |
| --- | --- | --- |
| `pv_explicit`, mid-year vs end-year | 588.73 vs 614.65 (mid **below** end) | 641.72 vs 614.65 (`√1.09` vs end-year) |
| `pv_explicit`, mid-year corrected vs defective | — | 641.72 vs 588.73 (ratio `1.09` = `1 + r`) |
| `pv_terminal` | discounted at `n + 0.5` | discounted at `n − 0.5` |
| Experiment result | 14/15 | **15/15** |

Fixed in `src/atlas/fec/operators.py`; pinned by `tests/test_dcf_convention.py`, which states the
arithmetic from outside the operator. `tests/test_phase3_validation.py` carried a reference
implementation that mirrored the defect (`index + 1 + offset`); it now states the convention
(`index + 1 − offset`) instead of copying the bug.

This is a **behaviour change** to a published operator: any stored result computed under the
mid-year convention before this commit is now inconsistent with the code. End-year results, the
default, are unchanged.

## Two DCFs is one too many

`atlas.fec.valuation` (graph-compiled, audited, exposed) and `atlas.research.equity` (inline, with a
component audit and an `economically_supported` gate) compute the same model twice. Both now follow
`t − 0.5` under the mid-year convention, but **numerical agreement between the two on identical
inputs has not been measured**, and nothing in the test suite enforces it: the two entry points take
different inputs and neither test suite compares them. Removing one is a refactor with real
regression risk and was not attempted here. The duplication is recorded in the backlog with a
cross-check test as the acceptance criterion.

## What is still absent

- No comparable-company multiples engine, no LBO, no simulation.
- No sector-specific DCF for banks, insurers or REITs: `atlas.open_data.integration` refuses to apply
  an industrial FCFF model to a bank rather than producing a meaningless number, which is the right
  behaviour and not a substitute for a bank model.
- No market-derived WACC: the discount rate is an explicit assumption.

## Validation boundary

`experiments/phase11_3/dcf_validation.py` compares two implementations of the *same stated
conventions* on one synthetic input set plus convention and sensitivity variants. It does not show
that the assumptions are right, that the company is worth the computed amount, or that an unlevered
FCFF model suits a given issuer. A passing DCF is arithmetic agreement, nothing more.
