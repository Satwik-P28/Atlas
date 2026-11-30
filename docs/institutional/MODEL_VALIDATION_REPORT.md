# Model validation report (Phase 11.2)

**89 of 89 executed checks pass.** This report records what was compared against what, the tolerance
used for each comparison and why that tolerance is the right one, and — most importantly — which
models Atlas does *not* have and therefore does not claim to validate.

Evidence: `experiments/phase11_2/model_validation.py` → `artifacts/phase11_2/model_validation.json`.

Environment: Python 3.12.3, NumPy 2.5.5, SciPy 1.18.1, QuantLib **1.44**, CVXPY **1.9.4**.

## Inventory: what exists

| Model | Module | Reference used |
| --- | --- | --- |
| European option price and Greeks | `atlas.finance.options` | QuantLib `AnalyticEuropeanEngine`, put-call parity |
| Implied volatility | `atlas.finance.options` | round trip through the analytic price |
| Bond price/yield, duration, convexity, DV01 | `atlas.finance.curves` | closed form plus QuantLib `FixedRateBond` |
| Par-curve bootstrap and curve identities | `atlas.finance.curves` | par-bond reconstruction, discount-factor identities |
| Sample and Ledoit-Wolf covariance, conditioning | `atlas.decision.estimators` | NumPy covariance, linear algebra |
| Minimum-variance, mean-variance, mean-CVaR portfolios | `atlas.decision.baselines` | independently written CVXPY programs |
| Risk and performance statistics | `atlas.finance.statistics` | NumPy/SciPy order statistics and closed forms |
| DCF and terminal value | `atlas.fec.valuation` (corrected in Phase 11.3) | independent implementation, `experiments/phase11_3/dcf_validation.py`, 15 checks |

**Correction (Phase 11.3).** The inventory in this report searched `atlas.finance` and
`atlas.decision` and concluded that Atlas has no DCF. It does: `atlas.fec.valuation` compiles an
unlevered FCFF DCF to a graph and exposes it through `POST /api/valuation/dcf` and an MCP tool, and
`atlas.research.equity` computes the same model inline for research dossiers. The error is recorded
rather than quietly edited, because a model inventory that misses a module is a release risk.
Independent validation of the DCF (`experiments/phase11_3/dcf_validation.py`, 15 checks) found a
real defect in the mid-year convention, now fixed and pinned. See [MODEL_INVENTORY.md](MODEL_INVENTORY.md).

## Tolerances and their justification

| Comparison | Tolerance | Why this value |
| --- | --- | --- |
| Closed form vs closed form | 1e-9 absolute | Both sides evaluate the same algebra in double precision; observed differences are a few 1e-16 relative on values of order 100, leaving six orders of margin. |
| Atlas vs QuantLib (prices, Greeks) | 1e-8 relative | Same analytic formula, different date arithmetic; 1e-8 absorbs day-count and `norm_cdf` differences without hiding a model error. A convention error shows up at 1e-3 or larger. |
| Root find (implied vol) | 1e-8 absolute | 120–160 bisection iterations over a width-6 bracket put the bracket below 1e-45; 1e-8 is set by double-precision evaluation of the objective, not by iteration count. |
| Atlas QP vs CVXPY conic | 1e-6 on the objective | Both solvers converge to ~1e-8 optimality on these small instances; 1e-6 is loose enough to compare two correct solvers, tight enough that a different optimum fails. |
| Par-curve reconstruction | 1e-6 | The residual is a price on a par bond of 100, so 1e-6 is one hundredth of a cent. |
| Singular PSD acceptance | `-1e-10 × λ_max` | A float64 covariance carries relative error of order `n·eps`; 1e-10 admits round-off with four orders of margin and still rejects a matrix indefinite by 1e-8 relative. |

No tolerance was widened to make a check pass. Where a comparison failed, the **harness** was wrong
and was corrected; the list is in the next section, because a report that only shows the final
green run hides the part a reviewer needs.

## Harness errors found and corrected

Each of these was a mistake in the comparison, not in the library. They are recorded because an
independent reader has to be able to tell the difference.

1. **Pairing by observation order.** Option checks paired Atlas and QuantLib results by list index
   after one list had been sorted and the other had not. Pairing is now by strike/maturity value.
2. **Macaulay vs modified duration.** An early comparison mixed the two conventions. The check now
   compares modified duration — `duration / (1 + y/f)` — against a central finite difference of the
   same price function, and every fixed-income check names its unit.
3. **Semiannual bootstrap with annual reconstruction.** Reconstructing par prices with annual
   compounding against a semiannual curve cannot agree. Short maturities (≤ 1 year) use simple
   interest, longer ones semiannual, matching the bootstrap.
4. **Vega convention.** QuantLib's vega is dV/dσ, per 1.00 of volatility, not per 1%. The first
   harness applied the per-1% convention and reported a uniform factor of 100. Both sides are now
   compared as dV/dσ, and each option check records `unit="vega per 1.00 vol"`.
5. **Ledoit-Wolf return shape.** The estimator returns `(matrix, shrinkage_intensity)`; the harness
   treated the tuple as a matrix.
6. **VaR quantile convention.** Atlas uses nearest-rank; `numpy.quantile` interpolates. The harness
   now computes the nearest-rank statistic explicitly.
7. **CVaR tail fraction.** Rockafellar–Uryasev weights the fractional observation at the tail
   boundary; `numpy` slicing does not. The harness replicates the fractional weight.
8. **`max_drawdown` name collision.** `atlas.decision.metrics.max_drawdown` takes a returns series;
   `atlas.finance.statistics.max_drawdown` takes an equity curve. The harness had called each with the
   other's input.

## Pinned contract: singular matrices

`atlas.decision.problem` accepts a covariance matrix whose minimum eigenvalue is `≥ -1e-10 × λ_max`,
documented as an absolute floor below unit scale. A Phase 11 review note called the comment wrong;
the assertion was correct and the comment was fixed. `tests/test_singular_matrix_contract.py`
(7 tests) pins the accepted and rejected cases so that a later "fix" cannot quietly move the boundary.

## What this report does not establish

- Agreement on the exercised inputs, not on all inputs. QuantLib comparisons use conventions chosen
  for the comparison; a different day count or compounding moves the numbers legitimately.
- Optimizer comparisons run on three-asset problems with box constraints. Large-scale conditioning
  is not exercised.
- Risk statistics are checked on simulated returns, not on a rights-cleared market sample: Atlas has
  no redistributable price panel, and the validation does not pretend otherwise.
- Nothing here speaks to profitability, market realism or model-risk adequacy.

Reproduce:

```bash
python experiments/phase11_2/model_validation.py
python -m pytest tests/test_singular_matrix_contract.py -q
```
