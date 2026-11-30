"""The singular and ill-conditioned matrix contract, pinned to its mathematics.

Phase 11.1 left one branch unasserted: ``condition_number`` returns ``inf`` when the smallest
eigenvalue is not positive, and nothing tested it. The branch is correct — the 2-norm condition
number of a singular matrix is infinite, not a large finite number — so these tests assert it
rather than changing it.

The tolerances under test are:

``PSD_RTOL = 1e-10``
    A matrix is refused when ``lambda_min < -1e-10 * max(|lambda_max|, 1)``. The ``max(..., 1)``
    makes the floor *absolute* below unit scale: a covariance of order 1e-4 is accepted with an
    indefiniteness of up to 1e-10, which is 1e-6 relative. That is deliberate — a pure-noise
    covariance has eigenvalues far below 1 and a purely relative floor would refuse matrices that
    are indefinite only by float64 round-off — but it is a weaker statement than "relative", and
    the tests below pin which one the code actually makes.
``degeneracy_report(tolerance=1e-8)``
    Weights are called non-unique when ``lambda_min <= 1e-8 * max(lambda_max, 1)``. Under a
    singular risk matrix the optimal *value* is still unique while the *weights* are not, which is
    exactly what that report exists to say.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from atlas.core.errors import ValidationError
from atlas.decision.certificate import degeneracy_report
from atlas.decision.estimators import covariance_diagnostics
from atlas.decision.problem import ConvexDecisionProblem
from atlas.decision.qp import solve


def problem(matrix: np.ndarray) -> ConvexDecisionProblem:
    n = matrix.shape[0]
    return ConvexDecisionProblem(
        problem_id="singular-contract",
        variables=tuple(f"v{i}" for i in range(n)),
        linear_costs=tuple(0.0 for _ in range(n)),
        risk_matrix=tuple(tuple(float(value) for value in row) for row in matrix),
        lower=tuple(0.0 for _ in range(n)),
        upper=tuple(1.0 for _ in range(n)),
        budget=1.0,
    )


def rank_one(n: int = 4) -> np.ndarray:
    vector = np.arange(1.0, n + 1.0).reshape(-1, 1)
    return vector @ vector.T


def test_a_singular_matrix_has_an_infinite_condition_number_not_a_large_one() -> None:
    diagnostics = covariance_diagnostics(rank_one())
    assert math.isinf(diagnostics["condition_number"])
    assert diagnostics["positive_definite"] is False
    assert diagnostics["smallest_eigenvalue"] == pytest.approx(0.0, abs=1e-12)


def test_degeneracy_report_names_the_weights_as_non_unique() -> None:
    report = degeneracy_report(problem(rank_one()))
    assert report["rank_deficient"] is True
    assert report["rank"] == 1
    assert math.isinf(report["condition_number"])
    assert report["weight_identifiability"] == "non_unique"


def test_an_ill_conditioned_but_full_rank_matrix_stays_identifiable() -> None:
    matrix = np.diag([1.0, 1e-6, 0.5, 0.25])
    report = degeneracy_report(problem(matrix))
    assert report["rank"] == 4
    assert report["weight_identifiability"] == "unique"
    assert report["condition_number"] == pytest.approx(1e6, rel=1e-9)


def test_a_singular_problem_still_solves_to_a_budget_respecting_portfolio() -> None:
    solution = solve(problem(rank_one()))
    assert solution.feasible
    assert float(np.sum(solution.weights)) == pytest.approx(1.0, abs=1e-8)
    assert np.all(np.asarray(solution.weights) >= -1e-12)


def test_psd_tolerance_boundary_is_the_declared_floor() -> None:
    # -0.9 * the floor is admitted, -1.1 * the floor is refused: the acceptance criterion is the
    # tolerance itself, and a matrix indefinite beyond it must not be accepted.
    inside = np.diag([1.0, 1.0, -0.9e-10])
    outside = np.diag([1.0, 1.0, -1.1e-10])
    problem(inside)  # constructs without raising
    with pytest.raises(ValidationError):
        problem(outside)


def test_the_floor_is_absolute_below_unit_scale() -> None:
    # A covariance whose largest eigenvalue is 1e-4 (daily variance of a real price series) is
    # accepted with an indefiniteness of 5e-11: 5e-7 relative, because the floor does not scale
    # below 1. Documented here so a future change to that rule is a deliberate one.
    tiny = np.diag([1e-4, 5e-5, -5e-11])
    problem(tiny)
    diagnostics = covariance_diagnostics(tiny)
    assert diagnostics["positive_definite"] is False
    assert diagnostics["condition_number"] == float("inf")


def test_a_non_symmetric_matrix_is_refused_before_the_eigenvalue_test() -> None:
    asymmetric = np.array([[1.0, 0.5, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    with pytest.raises(ValidationError, match="symmetric"):
        problem(asymmetric)
