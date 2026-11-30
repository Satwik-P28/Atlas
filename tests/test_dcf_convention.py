"""The mid-year convention is pinned here, not in a reference that mirrors the implementation.

Phase 11.2's model inventory reported that Atlas had no DCF; it does, in ``atlas.fec.valuation``.
Validating it exposed a real defect: the ``npv`` and ``discount`` operators discounted mid-year
flows at ``t + 0.5`` instead of ``t - 0.5``, pushing every flow a full year too far back, while
``atlas.research.equity`` discounted them correctly. These tests state the arithmetic from the
outside so that a future change to the operator has to disagree with this file to pass.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from atlas.fec.compiler import compile_model
from atlas.fec.runtime import ExecutionEngine
from atlas.fec.valuation import _inputs, _normalise, build_dcf_spec
from atlas.storage.db import Database

ASSUMPTIONS = {
    "revenue": 1000.0,
    "horizon": 3,
    "revenue_growth": [0.05, 0.04, 0.03],
    "operating_margin": 0.2,
    "tax_rate": 0.21,
    "da_pct_revenue": 0.03,
    "capex_pct_revenue": 0.04,
    "nwc_pct_revenue": 0.01,
    "wacc": 0.1,
    "terminal_growth": 0.02,
    "terminal_method": "gordon_growth",
    "convention": "end_year",
    "cash": 0.0,
    "debt": 0.0,
    "shares": 10.0,
}


def _identifiers(convention: str) -> list[Decimal]:
    """Years and the discount exponent for each, written independently of the operator."""
    years = [Decimal(1), Decimal(2), Decimal(3)]
    if convention == "mid_year":
        return [year - Decimal("0.5") for year in years]
    return years


def _outputs(convention: str) -> dict:
    assumptions = {**ASSUMPTIONS, "convention": convention}
    normalised = _normalise(assumptions)
    normalised["revenue"] = ASSUMPTIONS["revenue"]
    model = compile_model(build_dcf_spec(normalised))
    database = Database(":memory:")
    database.migrate()
    try:
        return ExecutionEngine(database).execute(model, _inputs(normalised, {}))
    finally:
        database.close()


@pytest.fixture(scope="module")
def end_year() -> dict:
    return _outputs("end_year")["outputs"]


@pytest.fixture(scope="module")
def mid_year() -> dict:
    return _outputs("mid_year")["outputs"]


def test_mid_year_discounts_half_a_period_earlier_than_end_year(
        end_year: dict, mid_year: dict) -> None:
    rate = Decimal(str(ASSUMPTIONS["wacc"]))
    ratio = Decimal(str(mid_year["pv_explicit"])) / Decimal(str(end_year["pv_explicit"]))
    assert float(ratio) == pytest.approx(float((Decimal(1) + rate) ** Decimal("0.5")), rel=1e-12)


def test_each_mid_year_flow_uses_its_own_exponent(end_year: dict, mid_year: dict) -> None:
    rate = Decimal(str(ASSUMPTIONS["wacc"]))
    flows = [Decimal(str(value)) for value in end_year["fcff"]]
    expected = sum(flow / (Decimal(1) + rate) ** exponent
                   for flow, exponent in zip(flows, _identifiers("mid_year")))
    assert float(mid_year["pv_explicit"]) == pytest.approx(float(expected), rel=1e-12)


def test_terminal_value_is_discounted_at_the_horizon_not_beyond_it(
        end_year: dict, mid_year: dict) -> None:
    rate = Decimal(str(ASSUMPTIONS["wacc"]))
    horizon = Decimal(ASSUMPTIONS["horizon"])
    terminal = Decimal(str(end_year["terminal_value"]))
    assert float(end_year["pv_terminal"]) == pytest.approx(
        float(terminal / (Decimal(1) + rate) ** horizon), rel=1e-12)
    # Under mid-year the terminal value arrives half a period earlier, never half a period
    # later: discounting it at horizon + 0.5 is the defect this test exists to prevent.
    assert float(mid_year["pv_terminal"]) == pytest.approx(
        float(terminal / (Decimal(1) + rate) ** (horizon - Decimal("0.5"))), rel=1e-12)
