"""Certificates on tiny portfolios checked against optima derived by hand (issue #12).

Each case below was solved on paper before the test was written. The weights, the budget
multiplier ``nu`` and every bound or inequality multiplier are exact fractions, so the solver's
primal point, its objective, its recovered multipliers and its KKT residuals are all compared
with values that owe nothing to the solver. The derivations are in the docstrings.

Method. The program is ``min 0.5 w'Qw + c'w`` with ``Q = risk_aversion * Sigma`` and
``c = -mu``, subject to ``sum(w) = 1``, ``lower <= w <= upper`` and ``A w <= d``. For a guessed
active set the KKT conditions are linear, so they can be solved by hand; the guess is right when
the resulting weights are feasible and every inequality multiplier is non-negative. With
``Q`` positive definite and linear constraints, KKT is sufficient for global optimality, so a
hand solution that passes those checks is the optimum of the *specified* program.

Tolerances. The solver runs at its defaults (primal tolerance 1e-12, relative KKT tolerance
1e-7 scaled by ``gradient_scale``). Weights and multipliers are compared to 1e-7 absolute and
objectives to 1e-10 absolute; the observed differences are near machine precision.

Limitations. These are three small problems. Agreement here does not show that the solver is
right on large or ill-conditioned problems, and the grid check only bounds the objective at the
stated grid resolution: it is a second, independent witness, not a proof of optimality.
"""

from __future__ import annotations

from fractions import Fraction as F

import numpy as np
import pytest

pytest.importorskip("scipy", reason="the decision research layer requires the optimization extra")

from atlas.decision.problem import LinearInequality, mean_variance_problem  # noqa: E402
from atlas.decision.qp import DualPoint, solve, verify_kkt  # noqa: E402

WEIGHT_TOL = 1e-7
OBJECTIVE_TOL = 1e-10

# Two assets: vol 20% and 30%, correlation 0.5, risk aversion 4.
TWO_SIGMA = [[0.04, 0.03], [0.03, 0.09]]
TWO_MU = [0.06, 0.10]

# Three assets with a cap on the first two, risk aversion 2.
THREE_SIGMA = [[0.04, 0.01, 0.0], [0.01, 0.09, 0.02], [0.0, 0.02, 0.16]]
THREE_MU = [0.08, 0.10, 0.05]
CAP = LinearInequality((1.0, 1.0, 0.0), 0.5, "first two assets at most half")


def two_asset_problem(upper: float = 1.0):
    return mean_variance_problem(
        problem_id="hand-two", assets=("a", "b"), expected_returns=TWO_MU,
        covariance=TWO_SIGMA, risk_aversion=4.0, upper=upper,
    )


def three_asset_problem():
    return mean_variance_problem(
        problem_id="hand-three", assets=("a", "b", "c"), expected_returns=THREE_MU,
        covariance=THREE_SIGMA, risk_aversion=2.0, inequalities=(CAP,),
    )


def floats(values):
    return np.array([float(v) for v in values])


def assert_matches_hand_solution(problem, weights, objective, nu, alpha, beta, gamma=()):
    solution = solve(problem)

    np.testing.assert_allclose(solution.weights, floats(weights), atol=WEIGHT_TOL, rtol=0)
    assert abs(solution.objective - float(objective)) <= OBJECTIVE_TOL
    assert solution.certified_optimal
    assert solution.duality_gap is not None and solution.duality_gap <= OBJECTIVE_TOL

    report = solution.kkt
    assert report.satisfied
    assert report.stationarity <= report.tolerance
    assert report.complementarity <= report.tolerance
    assert report.primal_feasibility <= report.tolerance

    recovered = report.multipliers
    assert recovered is not None
    assert abs(recovered.nu - float(nu)) <= WEIGHT_TOL
    np.testing.assert_allclose(recovered.alpha, floats(alpha), atol=WEIGHT_TOL, rtol=0)
    np.testing.assert_allclose(recovered.beta, floats(beta), atol=WEIGHT_TOL, rtol=0)
    np.testing.assert_allclose(recovered.gamma, floats(gamma), atol=WEIGHT_TOL, rtol=0)

    # The certificate must also accept the hand multipliers, not only its own.
    hand = DualPoint(nu=float(nu), alpha=tuple(floats(alpha)), beta=tuple(floats(beta)),
                     gamma=tuple(floats(gamma)))
    assert verify_kkt(problem, floats(weights), hand).satisfied


def test_two_correlated_assets_with_no_binding_bound_match_the_hand_optimum():
    # With w2 = 1 - w1 the objective is a parabola in w1; setting its derivative to zero gives
    # w1 = (lam*(s22 - s12) + mu1 - mu2) / (lam*(s11 + s22 - 2*s12)) = 0.20 / 0.28 = 5/7.
    # Row 1 of stationarity, lam*(s11*w1 + s12*w2) - mu1 + nu = 0, gives nu = -31/350.
    # Objective: w'Sigma w = 0.04, so 0.5*4*0.04 - (0.06*5/7 + 0.10*2/7) = 3/350.
    assert_matches_hand_solution(
        two_asset_problem(),
        weights=(F(5, 7), F(2, 7)), objective=F(3, 350), nu=F(-31, 350),
        alpha=(0, 0), beta=(0, 0),
    )


def test_two_correlated_assets_with_a_binding_cap_match_the_hand_optimum():
    # The unconstrained w1 = 5/7 exceeds the 0.6 cap, and the objective is convex in w1, so
    # w = (0.6, 0.4). Row 2 (asset b is interior): 4*(0.03*0.6 + 0.09*0.4) - 0.10 + nu = 0,
    # so nu = -0.116. Row 1: 4*(0.04*0.6 + 0.03*0.4) - 0.06 + nu + beta1 = 0, so beta1 = 0.032,
    # positive as optimality requires. Objective: 0.5*4*0.0432 - 0.076 = 13/1250.
    assert_matches_hand_solution(
        two_asset_problem(upper=0.6),
        weights=(F(3, 5), F(2, 5)), objective=F(13, 1250), nu=F(-29, 250),
        alpha=(0, 0), beta=(F(4, 125), 0),
    )


def test_three_assets_with_a_binding_sector_cap_match_the_hand_optimum():
    # Without the cap the optimum puts 0.96 in the first two assets, so guess the cap binds:
    # w1 + w2 = 0.5 and w3 = 0.5. Subtracting stationarity rows 1 and 2 cancels nu + gamma:
    # 0.06*w1 - 0.16*w2 = 0, so w1 = 8/3 * w2, giving w = (4/11, 3/22, 1/2).
    # Row 3 (not in the cap): 2*(0.02*w2 + 0.16*w3) - 0.05 + nu = 0, so nu = -127/1100.
    # Row 1: 2*(0.04*w1 + 0.01*w2) - 0.08 + nu + gamma = 0, so gamma = 9/55 >= 0.
    # All weights are strictly inside [0, 1], so no bound multiplier is active.
    # Objective: w'Sigma w - mu'w = -3/176.
    assert_matches_hand_solution(
        three_asset_problem(),
        weights=(F(4, 11), F(3, 22), F(1, 2)), objective=F(-3, 176), nu=F(-127, 1100),
        alpha=(0, 0, 0), beta=(0, 0, 0), gamma=(F(9, 55),),
    )


def test_wrong_sign_cap_multiplier_is_not_accepted_as_a_certificate():
    # Same weights, gamma negated: stationarity breaks and dual feasibility fails, so the
    # certificate cannot be satisfied by an arbitrary multiplier vector.
    problem = three_asset_problem()
    wrong = DualPoint(nu=-127 / 1100, alpha=(0.0, 0.0, 0.0), beta=(0.0, 0.0, 0.0),
                      gamma=(-9 / 55,))
    report = verify_kkt(problem, floats((F(4, 11), F(3, 22), F(1, 2))), wrong)
    assert not report.satisfied
    assert report.dual_feasibility > report.tolerance


def test_no_feasible_grid_point_beats_the_three_asset_solution():
    # Exhaustive reference on the grid w1, w2 in multiples of h, w3 = 1 - w1 - w2.
    # The solver must be no worse than every feasible grid point, and the best grid point
    # can be worse than the optimum by at most the bound below.
    problem = three_asset_problem()
    solution = solve(problem)
    h = 1 / 400
    steps = np.arange(0, 401) * h
    w1, w2 = (grid.ravel() for grid in np.meshgrid(steps, steps, indexing="ij"))
    w3 = 1.0 - w1 - w2
    keep = (w3 >= -1e-12) & (w1 + w2 <= 0.5 + 1e-12)
    points = np.column_stack([w1[keep], w2[keep], w3[keep]])
    q = problem.matrix()
    c = problem.cost_vector()
    values = 0.5 * np.einsum("ij,jk,ik->i", points, q, points) + points @ c
    grid_best = float(values.min())

    assert solution.objective <= grid_best + OBJECTIVE_TOL

    # Rounding w1* and w2* down to the grid and putting the rest in w3 gives a feasible grid
    # point d away from w* with ||d||_1 < 4h. Since f is quadratic,
    # f(w* + d) - f(w*) <= ||grad f(w*)||_inf * ||d||_1 + 0.5 * lambda_max(Q) * ||d||_2^2.
    optimum = floats((F(4, 11), F(3, 22), F(1, 2)))
    gradient = q @ optimum + c
    bound = float(np.max(np.abs(gradient))) * 4 * h + 0.5 * float(np.linalg.eigvalsh(q)[-1]) * (4 * h) ** 2
    assert grid_best - solution.objective <= bound
