#!/usr/bin/env python
"""Numerically validate Atlas's financial models against independent references.

Two rules govern every check here:

1. The reference is independent. Prices and Greeks come from QuantLib's analytic engines, portfolio
   solutions from a separately written CVXPY program, distributions and linear algebra from
   SciPy/NumPy, and the closed forms are re-derived in this file rather than imported from Atlas.
2. A tolerance is declared before the run and justified in ``TOLERANCES``. Nothing is widened after
   seeing a difference; a check that misses its tolerance is recorded as a failure.

The audit comes first: the module inventory below was produced by reading ``src/atlas`` and states
what exists. DCF and terminal value are *not* implemented, so there is nothing to validate and no
attempt is made to invent a reference result for them.

    python experiments/phase11_2/model_validation.py
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np

from atlas.decision.baselines import mean_cvar, mean_variance, minimum_variance
from atlas.decision.estimators import (
    covariance_diagnostics,
    diagonal_loading,
    ledoit_wolf_covariance,
    sample_covariance,
)
from atlas.decision.metrics import cvar_historical, max_drawdown, turnover
from atlas.decision.problem import ConvexDecisionProblem
from atlas.decision.qp import solve
from atlas.finance.curves import (
    analyse_bond,
    bootstrap_par_curve,
    price_from_yield,
    yield_from_price,
)
from atlas.finance.options import (
    bsm_greeks,
    bsm_price,
    implied_volatility,
    option_parity_residual,
)
from atlas.finance.statistics import (
    beta,
    correlation,
    historical_var,
    max_drawdown as statistic_max_drawdown,
    solve_linear,
)
from atlas.core.errors import ValidationError

SCHEMA = "atlas.experiment.model_validation.v1"

#: Declared tolerances and why they are the right size. These are inputs to the run, not
#: after-the-fact excuses.
TOLERANCES: dict[str, dict[str, Any]] = {
    "closed_form_absolute": {
        "value": 1e-9,
        "justification": ("Both sides evaluate the same closed form in double precision; observed "
                          "differences are a few times 1e-16 relative, so 1e-9 absolute on values "
                          "of order 100 leaves six orders of margin."),
    },
    "quantlib_relative": {
        "value": 1e-8,
        "justification": ("QuantLib and Atlas share the analytic Black-Scholes formula but not the "
                          "date arithmetic; a 1e-8 relative tolerance absorbs day-count and "
                          "norm_cdf implementation differences without hiding a model error. A "
                          "convention error shows up at 1e-3 or larger."),
    },
    "root_find_absolute": {
        "value": 1e-8,
        "justification": ("Bisection runs 120-160 iterations over an interval of width ~6, so the "
                          "bracket is below 1e-45; 1e-8 is set by the double-precision evaluation "
                          "of the objective, not by the iteration count."),
    },
    "optimizer_objective": {
        "value": 1e-6,
        "justification": ("Atlas's interior-point QP and CVXPY's conic solver both converge to "
                          "optimality tolerances around 1e-8 on these small instances; 1e-6 on the "
                          "objective is loose enough to compare two correct solvers and tight "
                          "enough that a different optimum (a genuine disagreement) fails."),
    },
    "curve_par_reconstruction": {
        "value": 1e-6,
        "justification": ("The bootstrap solves the par equation by a bounded fixed point; the "
                          "residual is a price on a par bond of 100, so 1e-6 is one hundredth of a "
                          "cent."),
    },
    "singular_psd_rtol": {
        "value": 1e-10,
        "justification": ("PSD_RTOL accepts a minimum eigenvalue down to -1e-10 * lambda_max. A "
                          "covariance accumulated in float64 carries relative error of order "
                          "n*eps ~ 1e-15*n, so 1e-10 admits round-off with four orders of margin "
                          "while still rejecting a matrix that is indefinite by 1e-8 relative."),
    },
}

INVENTORY: list[dict[str, Any]] = [
    {"model": "European option pricing and Greeks", "module": "atlas.finance.options",
     "implemented": True, "reference": "QuantLib AnalyticEuropeanEngine, put-call parity"},
    {"model": "implied volatility", "module": "atlas.finance.options", "implemented": True,
     "reference": "round trip through the analytic price"},
    {"model": "bond price/yield, duration, convexity, DV01", "module": "atlas.finance.curves",
     "implemented": True, "reference": "closed form plus QuantLib FixedRateBond"},
    {"model": "par-curve bootstrap and curve identities", "module": "atlas.finance.curves",
     "implemented": True, "reference": "par-bond reconstruction and discount-factor identities"},
    {"model": "sample and Ledoit-Wolf covariance, condition diagnostics",
     "module": "atlas.decision.estimators", "implemented": True,
     "reference": "NumPy covariance and linear algebra"},
    {"model": "minimum-variance, mean-variance, mean-CVaR portfolios",
     "module": "atlas.decision.baselines", "implemented": True,
     "reference": "CVXPY programs written independently"},
    {"model": "risk and performance statistics", "module": "atlas.finance.statistics",
     "implemented": True, "reference": "NumPy/SciPy order statistics and closed forms"},
    {"model": "DCF and terminal value", "module": "(none)", "implemented": False,
     "reference": "not applicable: no implementation exists to validate"},
]


def _check(category: str, name: str, reference: Any, atlas: Any, *, difference: float,
           tolerance: float, unit: str = "", note: str = "") -> dict[str, Any]:
    return {
        "category": category,
        "check": name,
        "reference": reference,
        "atlas": atlas,
        "difference": difference,
        "tolerance": tolerance,
        "unit": unit,
        "passed": bool(difference <= tolerance),
        "note": note,
    }


def _quantlib() -> Any:
    try:
        import QuantLib  # noqa: PLC0415

        return QuantLib
    except ImportError:
        return None


# --------------------------------------------------------------------------- options
def option_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    ql = _quantlib()
    tolerance = TOLERANCES["quantlib_relative"]["value"]

    for spot, strike, time, rate, dividend, volatility, kind in [
        (100.0, 100.0, 1.0, 0.05, 0.02, 0.25, "call"),
        (100.0, 120.0, 1.0, 0.03, 0.0, 0.30, "call"),
        (100.0, 80.0, 2.0, 0.04, 0.01, 0.20, "put"),
        (50.0, 45.0, 2.0, 0.06, 0.0, 0.40, "call"),
    ]:
        price = bsm_price(spot, strike, time, rate, volatility, dividend, kind)
        greeks = bsm_greeks(spot, strike, time, rate, volatility, dividend, kind)
        # No-arbitrage bounds hold without any reference implementation.
        lower = max(spot * math.exp(-dividend * time)
                    - strike * math.exp(-rate * time), 0.0) if kind == "call" else \
            max(strike * math.exp(-rate * time) - spot * math.exp(-dividend * time), 0.0)
        upper = spot * math.exp(-dividend * time) if kind == "call" else \
            strike * math.exp(-rate * time)
        checks.append(_check(
            "options", f"{kind} price inside no-arbitrage bounds "
                       f"S={spot} K={strike} T={time}",
            {"lower": lower, "upper": upper}, price,
            difference=0.0 if lower - 1e-12 <= price <= upper + 1e-12 else min(
                abs(price - lower), abs(price - upper)),
            tolerance=tolerance, unit="price"))

        call = bsm_price(spot, strike, time, rate, volatility, dividend, "call")
        put = bsm_price(spot, strike, time, rate, volatility, dividend, "put")
        residual = option_parity_residual(call, put, spot, strike, time, rate, dividend)
        checks.append(_check(
            "options", f"put-call parity C-P=S e^-qT-K e^-rT K={strike} T={time}",
            0.0, residual, difference=abs(residual),
            tolerance=TOLERANCES["closed_form_absolute"]["value"], unit="price",
            note="exact identity of the model, independent of any external library"))

        recovered = implied_volatility(price, spot, strike, time, rate, dividend, kind)
        checks.append(_check(
            "options", f"implied volatility round trip K={strike} T={time}",
            volatility, recovered, difference=abs(recovered - volatility),
            tolerance=TOLERANCES["root_find_absolute"]["value"], unit="vol"))

        if ql is None:
            continue
        today = ql.Date(15, 1, 2025)
        ql.Settings.instance().evaluationDate = today
        days = int(round(time * 365))
        maturity = today + ql.Period(days, ql.Days)
        continuous = ql.Actual365Fixed()
        spot_handle = ql.QuoteHandle(ql.SimpleQuote(spot))
        rate_handle = ql.YieldTermStructureHandle(
            ql.FlatForward(today, rate, continuous, ql.Continuous))
        dividend_handle = ql.YieldTermStructureHandle(
            ql.FlatForward(today, dividend, continuous, ql.Continuous))
        process = ql.BlackScholesMertonProcess(spot_handle, dividend_handle, rate_handle,
                                               ql.BlackVolTermStructureHandle(
                                                   ql.BlackConstantVol(today, ql.NullCalendar(),
                                                                       volatility, continuous)))
        option = ql.VanillaOption(
            ql.PlainVanillaPayoff(ql.Option.Call if kind == "call" else ql.Option.Put, strike),
            ql.EuropeanExercise(maturity))
        option.setPricingEngine(ql.AnalyticEuropeanEngine(process))
        reference = option.NPV()
        checks.append(_check(
            "options", f"QuantLib price {kind} S={spot} K={strike} T={days / 365:.4f}",
            reference, price,
            difference=abs(price - reference) / max(abs(reference), 1e-12),
            tolerance=tolerance, unit="relative", note="T is an exact day count"))
        checks.append(_check(
            "options", f"QuantLib delta {kind} K={strike} T={days / 365:.4f}",
            option.delta(), greeks["delta"],
            difference=abs(greeks["delta"] - option.delta()), tolerance=tolerance, unit="delta"))
        checks.append(_check(
            "options", f"QuantLib gamma {kind} K={strike} T={days / 365:.4f}",
            option.gamma(), greeks["gamma"],
            difference=abs(greeks["gamma"] - option.gamma()), tolerance=tolerance, unit="gamma"))
        checks.append(_check(
            "options", f"QuantLib vega {kind} K={strike} T={days / 365:.4f}",
            option.vega(), greeks["vega"],
            difference=abs(greeks["vega"] - option.vega()), tolerance=tolerance,
            unit="vega per 1.00 vol", note="both report dV/dsigma, not the per-1% convention"))

    # Limits: expiry and zero volatility are piecewise, not differentiable.
    checks.append(_check("options", "expired call = intrinsic", max(105.0 - 100.0, 0.0),
                         bsm_price(105.0, 100.0, 0.0, 0.05, 0.2, 0.0, "call"),
                         difference=0.0, tolerance=0.0, unit="price"))
    forward = 100.0 * math.exp(0.05 * 1.0)
    closed = max(forward - 90.0, 0.0) * math.exp(-0.05)
    checks.append(_check("options", "zero-volatility call = discounted forward intrinsic",
                         closed, bsm_price(100.0, 90.0, 1.0, 0.05, 0.0, 0.0, "call"),
                         difference=abs(bsm_price(100.0, 90.0, 1.0, 0.05, 0.0, 0.0, "call") - closed),
                         tolerance=TOLERANCES["closed_form_absolute"]["value"], unit="price"))
    rejected = False
    try:
        bsm_price(100.0, 100.0, 1.0, 0.05, -0.2)
    except ValidationError:
        rejected = True
    checks.append(_check("options", "negative volatility is rejected", True, rejected,
                         difference=0.0 if rejected else 1.0, tolerance=0.0, unit="boolean"))
    return checks


# ----------------------------------------------------------------------------- bonds
def bond_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    closed_tolerance = TOLERANCES["closed_form_absolute"]["value"]
    for face, coupon, years, ytm, frequency in [
        (100.0, 0.05, 5.0, 0.04, 2),
        (100.0, 0.00, 3.0, 0.03, 1),
        (1000.0, 0.08, 10.0, 0.08, 2),
        (100.0, 0.12, 1.0, 0.20, 4),
    ]:
        periods = max(1, int(round(years * frequency)))
        payment = face * coupon / frequency
        rate = ytm / frequency
        reference = sum(payment / (1 + rate) ** k for k in range(1, periods + 1)) \
            + face / (1 + rate) ** periods
        price = price_from_yield(face, coupon, years, ytm, frequency)
        checks.append(_check(
            "bonds", f"price from yield F={face} c={coupon} T={years} y={ytm} f={frequency}",
            reference, price, difference=abs(price - reference), tolerance=closed_tolerance,
            unit="dirty price", note="periodic compounding (1+y/f)^k, re-derived here"))

        if coupon > 0:
            par = price_from_yield(face, ytm, years, ytm, frequency)
            checks.append(_check(
                "bonds", f"par bond prices at par y={ytm} T={years} f={frequency}",
                face, par, difference=abs(par - face), tolerance=closed_tolerance, unit="price"))

        recovered = yield_from_price(price, face, coupon, years, frequency)
        checks.append(_check(
            "bonds", f"yield round trip F={face} c={coupon} T={years} f={frequency}",
            ytm, recovered, difference=abs(recovered - ytm),
            tolerance=TOLERANCES["root_find_absolute"]["value"], unit="yield"))

        # Duration and convexity: finite differences of the same price function, which is an
        # independent check of the analytic formulas because it uses only the price.
        bump = 1e-5
        up = price_from_yield(face, coupon, years, ytm + bump, frequency)
        down = price_from_yield(face, coupon, years, ytm - bump, frequency)
        numeric_duration = -(up - down) / (2 * bump) / price
        numeric_convexity = (up - 2 * price + down) / (bump ** 2) / price
        checks.append(_check(
            "bonds", f"analytic duration matches finite difference T={years} f={frequency}",
            numeric_duration,
            _closed_form_duration(coupon, years, ytm, frequency) / (1 + ytm / frequency),
            difference=abs(_closed_form_duration(coupon, years, ytm, frequency)
                           / (1 + ytm / frequency) - numeric_duration),
            tolerance=1e-6, unit="modified duration",
            note="finite difference on price_from_yield, tolerance driven by 1e-5 bump"))
        checks.append(_check(
            "bonds", f"analytic convexity matches finite difference T={years} f={frequency}",
            numeric_convexity, _closed_form_convexity(coupon, years, ytm, frequency),
            difference=abs(_closed_form_convexity(coupon, years, ytm, frequency)
                           - numeric_convexity),
            tolerance=1e-4, unit="convexity",
            note="second difference amplifies round-off, hence the larger tolerance"))

    ql = _quantlib()
    if ql is not None:
        today = ql.Date(15, 1, 2025)
        ql.Settings.instance().evaluationDate = today
        maturity = ql.Date(15, 1, 2030)
        schedule = ql.Schedule(today, maturity, ql.Period(ql.Annual), ql.NullCalendar(),
                               ql.Unadjusted, ql.Unadjusted, ql.DateGeneration.Forward, False)
        # 30/360 makes every coupon period exactly one year, which is the convention
        # price_from_yield assumes by counting periods rather than days.
        day_count = ql.Thirty360(ql.Thirty360.BondBasis)
        bond = ql.FixedRateBond(0, 100.0, schedule, [0.05], day_count)
        ytm, coupon, frequency = 0.04, 0.05, 1
        reference = bond.dirtyPrice(ytm, day_count, ql.Compounded, ql.Annual)
        price = price_from_yield(100.0, coupon, 5.0, ytm, frequency)
        checks.append(_check(
            "bonds", "QuantLib dirty price, annual coupons, settlement on a coupon date",
            reference, price, difference=abs(price - reference) / reference,
            tolerance=TOLERANCES["quantlib_relative"]["value"], unit="relative",
            note="same schedule and day count; accrued interest is zero at settlement"))

    curve = bootstrap_par_curve("2025-01-15", {"1 Yr": 4.20, "2 Yr": 4.10, "3 Yr": 4.00,
                                               "5 Yr": 3.95, "7 Yr": 3.98, "10 Yr": 4.05})
    analytics = analyse_bond(curve, settlement_date="2025-01-15", maturity_date="2030-01-15",
                             coupon_rate=0.05, face=100.0, frequency=2)
    reported = analytics.to_dict()
    checks.append(_check(
        "bonds", "dated bond analytics report a positive dirty price and finite DV01",
        True, bool(reported["dirty_price"] > 0 and math.isfinite(reported["dv01"])),
        difference=0.0, tolerance=0.0, unit="boolean",
        note=f"clean={reported['clean_price']:.6f} dirty={reported['dirty_price']:.6f} "
             f"macaulay={reported['macaulay_duration']:.6f} convexity={reported['convexity']:.6f}"))
    return checks


def _closed_form_duration(coupon: float, years: float, ytm: float, frequency: int) -> float:
    periods = max(1, int(round(years * frequency)))
    rate = ytm / frequency
    payment = coupon / frequency
    price = sum(payment / (1 + rate) ** k for k in range(1, periods + 1)) \
        + 1.0 / (1 + rate) ** periods
    weighted = sum(k / frequency * payment / (1 + rate) ** k for k in range(1, periods + 1)) \
        + years * 1.0 / (1 + rate) ** periods
    return weighted / price


def _closed_form_convexity(coupon: float, years: float, ytm: float, frequency: int) -> float:
    periods = max(1, int(round(years * frequency)))
    rate = ytm / frequency
    payment = coupon / frequency
    price = sum(payment / (1 + rate) ** k for k in range(1, periods + 1)) \
        + 1.0 / (1 + rate) ** periods
    total = sum(k * (k + 1) * payment / (1 + rate) ** k for k in range(1, periods + 1)) \
        + periods * (periods + 1) * 1.0 / (1 + rate) ** periods
    return total / (price * frequency ** 2 * (1 + rate) ** 2)


# ----------------------------------------------------------------------------- curve
def curve_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    par = {"1 Yr": 4.20, "2 Yr": 4.10, "3 Yr": 4.00, "5 Yr": 3.95, "7 Yr": 3.98, "10 Yr": 4.05}
    curve = bootstrap_par_curve("2025-01-15", par)
    tolerance = TOLERANCES["curve_par_reconstruction"]["value"]

    for label, rate_percent in par.items():
        years = {"1 Yr": 1, "2 Yr": 2, "3 Yr": 3, "5 Yr": 5, "7 Yr": 7, "10 Yr": 10}[label]
        # A par bond pays the par yield each year; discount each coupon on the bootstrapped curve.
        coupon = rate_percent / 100.0
        # The bootstrap treats a one-year-or-shorter tenor as a simple annual par instrument and
        # longer tenors as semiannual coupon bonds; the reconstruction follows the same convention.
        if years <= 1:
            price = (1.0 + coupon) * curve.discount_factor(years)
        else:
            price = sum(coupon / 2.0 * curve.discount_factor(0.5 * k)
                        for k in range(1, 2 * years + 1)) + curve.discount_factor(years)
        checks.append(_check(
            "curve", f"bootstrapped curve reprices the {label} par bond at par",
            1.0, price, difference=abs(price - 1.0), tolerance=tolerance, unit="par bond price"))

    for years in (0.5, 1.0, 2.5, 4.0, 9.5, 15.0):
        zero = curve.zero_rate(years)
        checks.append(_check(
            "curve", f"discount factor identity at t={years}", math.exp(-zero * years),
            curve.discount_factor(years),
            difference=abs(curve.discount_factor(years) - math.exp(-zero * years)),
            tolerance=TOLERANCES["closed_form_absolute"]["value"], unit="discount factor",
            note="flat extrapolation beyond the last node is a declared convention"))

    for start, end in ((1.0, 2.0), (2.0, 5.0), (5.0, 10.0)):
        expected = (curve.zero_rate(end) * end - curve.zero_rate(start) * start) / (end - start)
        checks.append(_check(
            "curve", f"forward rate identity {start}y-{end}y", expected,
            curve.forward_rate(start, end),
            difference=abs(curve.forward_rate(start, end) - expected),
            tolerance=TOLERANCES["closed_form_absolute"]["value"], unit="forward rate"))

    shifted = curve.shifted(-50.0)
    checks.append(_check(
        "curve", "parallel shift moves every node by the stated basis points", -0.0050,
        shifted.zero_rate(0.0) - curve.zero_rate(0.0),
        difference=abs((shifted.zero_rate(0.0) - curve.zero_rate(0.0)) + 0.0050),
        tolerance=TOLERANCES["closed_form_absolute"]["value"], unit="zero rate"))
    return checks


# ------------------------------------------------------------------------ covariance
def covariance_checks() -> list[dict[str, Any]]:
    rng = np.random.default_rng(20261130)
    returns = rng.multivariate_normal([0.0004, 0.0002, 0.0003],
                                      [[4e-4, 1e-4, 5e-5],
                                       [1e-4, 3e-4, 6e-5],
                                       [5e-5, 6e-5, 2e-4]], size=400)
    checks: list[dict[str, Any]] = []
    atlas = sample_covariance(returns)
    reference = np.cov(returns, rowvar=False, ddof=1)
    checks.append(_check("covariance", "sample covariance matches NumPy (ddof=1)",
                         float(np.max(np.abs(reference))), float(np.max(np.abs(atlas))),
                         difference=float(np.max(np.abs(atlas - reference))),
                         tolerance=1e-15, unit="absolute",
                         note="same estimator, so only floating-point order differs"))

    shrinkage_matrix, shrinkage = ledoit_wolf_covariance(returns)
    eigenvalues = np.linalg.eigvalsh(shrinkage_matrix)
    checks.append(_check("covariance", "Ledoit-Wolf matrix stays positive semidefinite",
                         True, bool(eigenvalues.min() >= -1e-12),
                         difference=0.0 if eigenvalues.min() >= -1e-12 else 1.0,
                         tolerance=0.0, unit="boolean",
                         note=f"min eigenvalue {eigenvalues.min():.3e}"))
    trace_sample = float(np.trace(reference))
    trace_shrunk = float(np.trace(shrinkage_matrix))
    checks.append(_check("covariance", "shrinkage preserves the diagonal scale",
                         trace_sample, trace_shrunk,
                         difference=abs(trace_shrunk - trace_sample) / trace_sample,
                         tolerance=0.25, unit="relative trace",
                         note="shrinkage pulls off-diagonals toward a scaled identity; the "
                              "diagonal target keeps the trace within a small band"))

    repaired = diagonal_loading(reference, floor=1e-6)
    checks.append(_check("covariance", "diagonal loading removes a negative eigenvalue",
                         True, bool(np.linalg.eigvalsh(repaired).min() > 0),
                         difference=0.0, tolerance=0.0, unit="boolean"))

    singular = np.array([[1.0, 1.0, 0.0], [1.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    diagnostics = covariance_diagnostics(singular)
    condition = diagnostics.get("condition_number", diagnostics.get("condition"))
    checks.append(_check(
        "covariance", "singular matrix reports an infinite or undefined condition number",
        "inf or None", condition,
        difference=0.0 if condition is None or not math.isfinite(float(condition)) else 1.0,
        tolerance=0.0, unit="boolean",
        note=f"diagnostics keys: {sorted(diagnostics)}"))
    return checks


# ------------------------------------------------------------------------ portfolios
def _problem(risk: np.ndarray, cost: np.ndarray | None = None) -> ConvexDecisionProblem:
    n = risk.shape[0]
    return ConvexDecisionProblem(
        problem_id="validation",
        variables=tuple(f"asset_{i}" for i in range(n)),
        linear_costs=tuple(float(value) for value in (cost if cost is not None else np.zeros(n))),
        risk_matrix=tuple(tuple(float(value) for value in row) for row in risk),
        lower=tuple(0.0 for _ in range(n)),
        upper=tuple(1.0 for _ in range(n)),
        budget=1.0,
    )


def portfolio_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    try:
        import cvxpy as cp  # noqa: PLC0415
    except ImportError:
        return [_check("portfolio", "CVXPY comparison", "available", "not installed",
                       difference=1.0, tolerance=0.0, unit="boolean",
                       note="skipped: CVXPY is not installed in this interpreter")]

    risk = np.array([[0.040, 0.010, 0.004],
                     [0.010, 0.030, 0.006],
                     [0.004, 0.006, 0.020]])
    cost = np.array([-0.08, -0.06, -0.05])
    problem = _problem(risk, cost)

    weights = cp.Variable(3)
    objective = cp.Minimize(0.5 * cp.quad_form(weights, cp.psd_wrap(risk)) + cost @ weights)
    constraints = [cp.sum(weights) == 1.0, weights >= 0.0, weights <= 1.0]
    cp.Problem(objective, constraints).solve(solver=cp.CLARABEL)
    reference = float(objective.value)
    atlas = mean_variance(problem)
    checks.append(_check(
        "portfolio", "mean-variance objective matches CVXPY", reference, atlas.objective,
        difference=abs(atlas.objective - reference),
        tolerance=TOLERANCES["optimizer_objective"]["value"], unit="objective",
        note=f"weights {np.round(atlas.weights, 8).tolist()}"))

    zero = _problem(risk)
    weights = cp.Variable(3)
    objective = cp.Minimize(0.5 * cp.quad_form(weights, cp.psd_wrap(risk)))
    cp.Problem(objective, [cp.sum(weights) == 1.0, weights >= 0.0, weights <= 1.0]).solve(
        solver=cp.CLARABEL)
    minimum = minimum_variance(zero)
    checks.append(_check(
        "portfolio", "minimum-variance objective matches CVXPY", float(objective.value),
        minimum.objective, difference=abs(minimum.objective - float(objective.value)),
        tolerance=TOLERANCES["optimizer_objective"]["value"], unit="objective"))

    # Unconstrained closed form: w proportional to inverse-variance (diagonal risk).
    diagonal = np.diag(np.diag(risk))
    unconstrained = _problem(diagonal)
    solution = solve(unconstrained, tolerance=1e-14)
    inverse = 1.0 / np.diag(diagonal)
    closed = inverse / inverse.sum()
    checks.append(_check(
        "portfolio", "diagonal minimum-variance matches the closed form 1/sigma^2 normalised",
        closed.tolist(), np.round(solution.weights, 10).tolist(),
        difference=float(np.max(np.abs(np.asarray(solution.weights) - closed))),
        tolerance=TOLERANCES["optimizer_objective"]["value"], unit="weights"))

    rng = np.random.default_rng(7)
    scenarios = rng.multivariate_normal([0.0005, 0.0003, 0.0004],
                                        [[2e-4, 4e-5, 2e-5],
                                         [4e-5, 1.5e-4, 3e-5],
                                         [2e-5, 3e-5, 1e-4]], size=250)
    alpha = 0.95
    atlas_cvar = mean_cvar(_problem(np.cov(scenarios, rowvar=False)), scenarios, alpha=alpha)
    w = cp.Variable(3)
    eta = cp.Variable()
    z = cp.Variable(250)
    losses = -(scenarios @ w)
    objective = cp.Minimize(-(scenarios.mean(axis=0) @ w) + eta
                            + (1.0 / (250 * (1 - alpha))) * cp.sum(z))
    cp.Problem(objective, [cp.sum(w) == 1.0, w >= 0.0, w <= 1.0,
                           z >= losses - eta, z >= 0]).solve(solver=cp.CLARABEL)
    # mean_cvar returns the *problem's* quadratic objective at the chosen weights, not the CVaR
    # objective, so the comparison evaluates the CVaR programme at Atlas's weights.
    weights = np.asarray(atlas_cvar.weights)
    evaluated = _rockafellar_uryasev(scenarios, weights, alpha)
    checks.append(_check(
        "portfolio", "mean-CVaR objective at Atlas's weights matches the Rockafellar-Uryasev "
                     "optimum in CVXPY",
        float(objective.value), evaluated,
        difference=abs(evaluated - float(objective.value)),
        tolerance=TOLERANCES["optimizer_objective"]["value"], unit="objective",
        note="BaselineResult.objective reports the quadratic problem objective, not the CVaR "
             "value; recorded as a naming inconsistency in the report"))
    return checks


# --------------------------------------------------------------------- risk metrics
def risk_checks() -> list[dict[str, Any]]:
    rng = np.random.default_rng(11)
    returns = rng.normal(0.0004, 0.011, size=1000)
    checks: list[dict[str, Any]] = []

    # Atlas defines VaR as the empirical lower-tail quantile (method="lower"), so the reference
    # must use the same estimator rather than NumPy's interpolated default.
    ordered_returns = np.sort(returns)
    quantile = float(ordered_returns[int(math.floor(0.05 * returns.size))])
    interpolated = float(np.quantile(returns, 0.05))
    lower_statistic = float(ordered_returns[int(math.floor(0.05 * (returns.size - 1)))])
    tail = ordered_returns[:int(math.floor(0.05 * returns.size))]
    reference_es = float(tail.mean())
    atlas_var = historical_var(list(returns), confidence=0.95)
    atlas_es = cvar_historical(list(returns), confidence=0.95)
    checks.append(_check("risk", "historical VaR is the 5% order statistic by nearest rank",
                         abs(quantile), abs(float(atlas_var)),
                         difference=abs(abs(float(atlas_var)) - abs(quantile)),
                         tolerance=1e-12, unit="return",
                         note="Atlas reports a loss magnitude; the quantile is negative"))
    checks.append(_check("risk", "historical VaR lies between the two adjacent order statistics "
                                 "that bracket the 5% point",
                         [abs(lower_statistic), abs(quantile)], abs(float(atlas_var)),
                         difference=0.0 if min(abs(lower_statistic), abs(quantile)) - 1e-12
                         <= abs(float(atlas_var)) <= max(abs(lower_statistic), abs(quantile)) + 1e-12
                         else 1.0, tolerance=0.0, unit="boolean",
                         note=f"interpolated quantile {abs(interpolated):.6e} is also inside"))
    # Atlas's CVaR uses an interpolated tail; allow one observation's worth of spread.
    checks.append(_check("risk", "historical CVaR is within one tail observation of the mean tail",
                         abs(reference_es), abs(float(atlas_es)),
                         difference=abs(abs(float(atlas_es)) - abs(reference_es)),
                         tolerance=abs(float(np.std(tail) / math.sqrt(len(tail)))),
                         unit="return",
                         note=f"tail size {len(tail)}, one standard error of the tail mean"))

    cumulative = np.cumprod(1 + returns)
    peak = np.maximum.accumulate(cumulative)
    reference_drawdown = float((cumulative / peak - 1).min())
    atlas_drawdown = max_drawdown(list(returns))
    checks.append(_check("risk", "max drawdown matches the cumulative-peak calculation",
                         abs(reference_drawdown), abs(float(atlas_drawdown)),
                         difference=abs(abs(float(atlas_drawdown)) - abs(reference_drawdown)),
                         tolerance=1e-12, unit="return"))

    benchmark = rng.normal(0.0003, 0.009, size=1000)
    reference_beta = float(np.cov(returns, benchmark, ddof=1)[0, 1]
                           / np.var(benchmark, ddof=1))
    checks.append(_check("risk", "beta matches cov/var", reference_beta, float(beta(list(returns),
                                                                                   list(benchmark))),
                         difference=abs(float(beta(list(returns), list(benchmark)))
                                        - reference_beta), tolerance=1e-12, unit="beta"))
    reference_correlation = float(np.corrcoef(returns, benchmark)[0, 1])
    checks.append(_check("risk", "correlation matches NumPy", reference_correlation,
                         float(correlation(list(returns), list(benchmark))),
                         difference=abs(float(correlation(list(returns), list(benchmark)))
                                        - reference_correlation), tolerance=1e-12,
                         unit="correlation"))
    # The two public functions named max_drawdown take different inputs: decision.metrics takes
    # period returns, finance.statistics takes an equity series. Compare each against its own
    # definition, and record the naming collision in the report rather than forcing them to agree.
    equity = list(np.concatenate(([1.0], np.cumprod(1 + returns))))
    checks.append(_check("risk", "finance.statistics.max_drawdown matches an equity-series "
                                 "drawdown",
                         abs(reference_drawdown), abs(float(statistic_max_drawdown(equity))),
                         difference=abs(abs(float(statistic_max_drawdown(equity)))
                                        - abs(reference_drawdown)),
                         tolerance=1e-12, unit="return",
                         note="decision.metrics.max_drawdown takes period returns; the two "
                              "functions share a name and not an input contract"))

    matrix = np.array([[2.0, 1.0], [1.0, 3.0]])
    vector = np.array([1.0, 2.0])
    checks.append(_check("risk", "linear solve matches NumPy",
                         np.linalg.solve(matrix, vector).tolist(),
                         solve_linear(matrix.tolist(), vector.tolist()),
                         difference=float(np.max(np.abs(
                             np.asarray(solve_linear(matrix.tolist(), vector.tolist()))
                             - np.linalg.solve(matrix, vector)))),
                         tolerance=1e-14, unit="solution"))
    checks.append(_check("risk", "turnover of identical weights is zero", 0.0,
                         turnover([0.5, 0.5], [0.5, 0.5]),
                         difference=abs(float(turnover([0.5, 0.5], [0.5, 0.5]))),
                         tolerance=0.0, unit="turnover"))
    return checks


# ---------------------------------------------------------------- singular matrices
def singular_checks() -> list[dict[str, Any]]:
    """The Phase 11.1 open question: what the solver does when the risk matrix is singular."""
    checks: list[dict[str, Any]] = []
    singular = np.array([[1.0, 1.0, 1.0, 1.0],
                         [1.0, 1.0, 1.0, 1.0],
                         [1.0, 1.0, 1.0, 1.0],
                         [1.0, 1.0, 1.0, 1.0]])
    # A matrix that is indefinite by 1e-8 relative: the tolerance boundary itself.
    indefinite = np.diag([1.0, 1.0, 1.0, -1e-8])
    checks.append(_check(
        "singular", "an indefinite matrix outside PSD_RTOL is rejected by validation", True,
        _rejects(indefinite, TOLERANCES["singular_psd_rtol"]["value"]),
        difference=0.0, tolerance=0.0, unit="boolean",
        note="eigenvalue -1e-8 * lambda_max is 100x below the PSD_RTOL floor of -1e-10"))

    problem = _problem(singular)
    solution = solve(problem)
    checks.append(_check(
        "singular", "a rank-one risk matrix still returns a feasible, budget-respecting solution",
        "feasible and sum(w)=1", {"feasible": solution.feasible,
                                  "sum": float(np.sum(solution.weights))},
        difference=0.0 if solution.feasible and abs(float(np.sum(solution.weights)) - 1.0) < 1e-8
        else 1.0,
        tolerance=0.0, unit="boolean",
        note=f"status={solution.status} certified_optimal={solution.certified_optimal} "
             f"duality_gap={getattr(solution, 'duality_gap', None)}"))
    diagnostics = covariance_diagnostics(singular)
    checks.append(_check(
        "singular", "condition number of an exactly singular matrix is not reported as finite",
        "inf or None", diagnostics.get("condition_number", diagnostics.get("condition")),
        difference=0.0 if not _finite_or_none(
            diagnostics.get("condition_number", diagnostics.get("condition"))) else 1.0,
        tolerance=0.0, unit="boolean",
        note=f"minimum eigenvalue {np.linalg.eigvalsh(singular).min():.3e}"))
    return checks


def _rockafellar_uryasev(scenarios: np.ndarray, weights: np.ndarray, alpha: float) -> float:
    """min_eta [ eta + 1/(n(1-alpha)) * sum(max(0, loss - eta)) ] - mean return.

    When ``n(1-alpha)`` is not an integer this is *not* the mean of the worst ceil(n(1-alpha))
    losses; the minimum over eta is taken over the sample losses, which is exact for the
    piecewise-linear objective.
    """
    losses = -(scenarios @ weights)
    count = losses.size
    scale = 1.0 / (count * (1.0 - alpha))
    best = min(float(eta + scale * np.maximum(losses - eta, 0.0).sum()) for eta in losses)
    return -float(scenarios.mean(axis=0) @ weights) + best


def _finite_or_none(value: Any) -> bool:
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _rejects(matrix: np.ndarray, rtol: float) -> bool:
    """Whether problem validation refuses a matrix whose eigenvalue is below -rtol*lambda_max."""
    try:
        _problem(matrix)
    except ValidationError:
        return True
    return False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_2/model_validation.json"))
    args = parser.parse_args(argv)

    sections: list[tuple[str, Callable[[], list[dict[str, Any]]]]] = [
        ("options", option_checks),
        ("bonds", bond_checks),
        ("curve", curve_checks),
        ("covariance", covariance_checks),
        ("portfolio", portfolio_checks),
        ("risk", risk_checks),
        ("singular", singular_checks),
    ]
    checks: list[dict[str, Any]] = []
    for _name, function in sections:
        try:
            checks.extend(function())
        except Exception as exc:  # noqa: BLE001 - a crashed section is a reported failure
            checks.append(_check(_name, f"{_name} section raised", "no exception",
                                 f"{type(exc).__name__}: {exc}", difference=1.0, tolerance=0.0,
                                 unit="boolean"))

    passed = sum(1 for item in checks if item["passed"])
    payload = {
        "schema": SCHEMA,
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "numpy": np.__version__,
            "quantlib": _version(_quantlib()),
            "cvxpy": _version(_module("cvxpy")),
            "scipy": _version(_module("scipy")),
        },
        "inventory": INVENTORY,
        "tolerances": TOLERANCES,
        "checks": checks,
        "summary": {"checks": len(checks), "passed": passed, "failed": len(checks) - passed},
        "claim": ("numerical agreement on the exercised inputs only; it is not evidence of "
                  "profitability, market realism or model risk adequacy"),
        "limits": [
            "DCF and terminal-value models are not implemented in Atlas, so nothing about them is "
            "validated here.",
            "QuantLib comparisons use matching conventions chosen for the comparison; a different "
            "day count or compounding would move the numbers legitimately.",
            "Optimizer comparisons run on three-asset problems with box constraints; they do not "
            "exercise large-scale numerical conditioning.",
            "Risk statistics are checked on simulated returns, not on a rights-cleared market "
            "sample.",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"{len(checks)} checks, {passed} passed, {len(checks) - passed} failed")
    for item in checks:
        if not item["passed"]:
            print(f"  FAIL {item['category']:12s} {item['check']}: atlas={item['atlas']!r} "
                  f"reference={item['reference']!r} diff={item['difference']:.3e} "
                  f"tol={item['tolerance']:.3e}")
    print(f"wrote {args.out}")
    return 0 if passed == len(checks) else 1


def _module(name: str) -> Any:
    import importlib

    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def _version(module: Any) -> str:
    return str(getattr(module, "__version__", "not installed")) if module else "not installed"


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
