#!/usr/bin/env python
"""Independently reproduce the Atlas DCF through a second implementation.

Phase 11.2's model inventory reported that Atlas has no DCF. That was wrong: the DCF lives in
``atlas.fec.valuation``, is compiled to an ``atlas.model.v1`` graph, and is exposed through the
terminal API and the MCP tool set. This experiment re-derives the same numbers from the algebra
written down here — in ``Decimal``, with no import from ``atlas.fec`` beyond the compiler and
runtime — so the agreement (or disagreement) is between two implementations, not between a
function and itself.

Conventions under test, stated so they can be disputed:

* Unlevered FCFF: ``NOPAT + D&A − capex − ΔNWC``, where ``NOPAT = EBIT·(1−tax)`` and every driver
  is a percentage of revenue.
* ``end_year`` discounts year ``t`` by ``(1+r)^t``; ``mid_year`` by ``(1+r)^(t−0.5)``.
* Gordon terminal value on the final forecast FCFF: ``FCFF_n·(1+g)/(r−g)``.
* Equity bridge: ``EV + cash − debt``, then divided by the share count.

    python experiments/phase11_3/dcf_validation.py --out artifacts/phase11_3/dcf_validation.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path
from typing import Any, Sequence

from atlas.core.errors import ValidationError
from atlas.fec.compiler import compile_model
from atlas.fec.runtime import ExecutionEngine
from atlas.fec.valuation import _inputs, _normalise, build_dcf_spec
from atlas.storage.db import Database

getcontext().prec = 34

SCHEMA = "atlas.experiment.dcf_validation.v1"

BASE: dict[str, Any] = {
    "revenue": 1000.0,
    "horizon": 5,
    "revenue_growth": [0.08, 0.07, 0.06, 0.05, 0.04],
    "operating_margin": 0.18,
    "tax_rate": 0.21,
    "da_pct_revenue": 0.04,
    "capex_pct_revenue": 0.05,
    "nwc_pct_revenue": 0.02,
    "wacc": 0.09,
    "terminal_growth": 0.025,
    "terminal_method": "gordon_growth",
    "exit_multiple": 12.0,
    "convention": "end_year",
    "cash": 120.0,
    "debt": 250.0,
    "shares": 100.0,
}


def reference(assumptions: dict[str, Any]) -> dict[str, Any]:
    """The DCF written out from first principles, with nothing shared with atlas.fec."""
    a = {**assumptions}
    revenue = Decimal(str(a["revenue"]))
    growth = [Decimal(str(rate)) for rate in a["revenue_growth"]]
    margin = Decimal(str(a["operating_margin"]))
    tax_rate = Decimal(str(a["tax_rate"]))
    da_pct = Decimal(str(a["da_pct_revenue"]))
    capex_pct = Decimal(str(a["capex_pct_revenue"]))
    nwc_pct = Decimal(str(a["nwc_pct_revenue"]))
    wacc = Decimal(str(a["wacc"]))
    growth_terminal = Decimal(str(a["terminal_growth"]))
    one = Decimal(1)

    revenues, fcff, deltas = [], [], []
    previous = revenue
    current_revenue = revenue
    for rate in growth:
        current_revenue = current_revenue * (one + rate)
        revenues.append(current_revenue)
    previous_working_capital = revenue * nwc_pct
    for year, revenue_t in enumerate(revenues, start=1):
        ebit = revenue_t * margin
        nopat = ebit - ebit * tax_rate
        da = revenue_t * da_pct
        capex = revenue_t * capex_pct
        working_capital = revenue_t * nwc_pct
        delta = working_capital - previous_working_capital
        previous_working_capital = working_capital
        deltas.append(delta)
        fcff.append(nopat + da - capex - delta)

    mid_year = a["convention"] == "mid_year"
    pv_explicit = sum(
        cash_flow / (one + wacc) ** (Decimal(year) - (Decimal("0.5") if mid_year else 0))
        for year, cash_flow in enumerate(fcff, start=1)
    )
    if a["terminal_method"] == "exit_multiple":
        terminal = fcff[-1] * Decimal(str(a["exit_multiple"]))
    else:
        terminal = fcff[-1] * (one + growth_terminal) / (wacc - growth_terminal)
    periods = Decimal(len(fcff)) - (Decimal("0.5") if mid_year else 0)
    pv_terminal = terminal / (one + wacc) ** periods
    enterprise = pv_explicit + pv_terminal
    equity = enterprise + Decimal(str(a["cash"])) - Decimal(str(a["debt"]))
    return {
        "revenue_forecast": revenues,
        "fcff": fcff,
        "nwc_change": deltas,
        "pv_explicit": pv_explicit,
        "terminal_value": terminal,
        "pv_terminal": pv_terminal,
        "enterprise_value": enterprise,
        "equity_value": equity,
        "value_per_share": equity / Decimal(str(a["shares"])),
    }


def run_graph(database: Database, assumptions: dict[str, Any]) -> dict[str, Any]:
    normalised = _normalise(assumptions)
    normalised["revenue"] = float(assumptions["revenue"])
    spec = build_dcf_spec(normalised, name="validation DCF")
    model = compile_model(spec)
    engine = ExecutionEngine(database, use_cache=False)
    result = engine.execute(model, _inputs(normalised, {}), persist=False)
    return {"spec": spec, "result": result, "outputs": result["outputs"]}


def check(name: str, passed: bool, detail: str, **evidence: Any) -> dict[str, Any]:
    return {"check": name, "passed": bool(passed), "detail": detail, **evidence}


def close(actual: Any, expected: Decimal, tolerance: Decimal) -> bool:
    return abs(Decimal(str(actual)) - expected) <= tolerance


def series_close(actual: Any, expected: Sequence[Decimal], tolerance: Decimal) -> bool:
    values = [Decimal(str(item)) for item in actual]
    return len(values) == len(expected) and all(
        abs(a - b) <= tolerance for a, b in zip(values, expected))


def validate(database: Database) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    expected = reference(BASE)
    graph = run_graph(database, BASE)
    outputs = graph["outputs"]
    # The chain is 34-digit Decimal arithmetic on both sides; 1e-9 absolute on values of order
    # 1000 is twelve orders below the smallest figure that matters to a per-share output.
    tolerance = Decimal("1e-9")

    checks.append(check("revenue_forecast", series_close(
        outputs["revenue_forecast"], expected["revenue_forecast"], tolerance),
        "compounded revenue matches the independent series",
        expected=[str(value) for value in expected["revenue_forecast"]],
        actual=[str(value) for value in outputs["revenue_forecast"]]))

    checks.append(check("fcff_series", series_close(
        outputs["fcff"], expected["fcff"], tolerance),
        "NOPAT + D&A - capex - ΔNWC matches for every forecast year",
        expected=[str(value) for value in expected["fcff"]],
        actual=[str(value) for value in outputs["fcff"]]))

    checks.append(check("pv_explicit", close(
        outputs["pv_explicit"], expected["pv_explicit"], tolerance),
        "end-year discounting of the explicit period matches",
        expected=str(expected["pv_explicit"]), actual=str(outputs["pv_explicit"])))

    checks.append(check("gordon_terminal_value", close(
        outputs["terminal_value"], expected["terminal_value"], tolerance),
        "FCFF_n·(1+g)/(r−g) matches",
        expected=str(expected["terminal_value"]), actual=str(outputs["terminal_value"])))

    checks.append(check("pv_terminal", close(
        outputs["pv_terminal"], expected["pv_terminal"], tolerance),
        "terminal value discounted at the horizon matches",
        expected=str(expected["pv_terminal"]), actual=str(outputs["pv_terminal"])))

    checks.append(check("enterprise_value", close(
        outputs["enterprise_value"], expected["enterprise_value"], tolerance),
        "EV = PV(explicit) + PV(terminal)",
        expected=str(expected["enterprise_value"]), actual=str(outputs["enterprise_value"])))

    checks.append(check("equity_bridge", close(
        outputs["equity_value"], expected["equity_value"], tolerance),
        "equity = EV + cash − debt, so the bridge is additive in both directions",
        expected=str(expected["equity_value"]), actual=str(outputs["equity_value"])))

    checks.append(check("value_per_share", close(
        outputs["value_per_share"], expected["value_per_share"], tolerance),
        "equity divided by shares matches",
        expected=str(expected["value_per_share"]), actual=str(outputs["value_per_share"])))

    # Exit multiple replaces only the terminal value.
    exit_case = {**BASE, "terminal_method": "exit_multiple", "exit_multiple": 11.5}
    exit_expected = reference(exit_case)
    exit_outputs = run_graph(database, exit_case)["outputs"]
    checks.append(check("exit_multiple_terminal_value", close(
        exit_outputs["terminal_value"], exit_expected["terminal_value"], tolerance),
        "exit-multiple terminal value is FCFF_n × multiple",
        expected=str(exit_expected["terminal_value"]), actual=str(exit_outputs["terminal_value"])))

    # Mid-year convention discounts both legs by an extra half period.
    mid_case = {**BASE, "convention": "mid_year"}
    mid_expected = reference(mid_case)
    mid_outputs = run_graph(database, mid_case)["outputs"]
    factor = (Decimal(1) + Decimal(str(BASE["wacc"]))) ** Decimal("0.5")
    checks.append(check("mid_year_convention",
                        close(mid_outputs["pv_explicit"], mid_expected["pv_explicit"], tolerance)
                        and close(mid_outputs["pv_terminal"], mid_expected["pv_terminal"], tolerance)
                        and mid_outputs["pv_explicit"] > graph["outputs"]["pv_explicit"]
                        and close(Decimal(str(mid_outputs["pv_explicit"])) / factor,
                                  Decimal(str(graph["outputs"]["pv_explicit"])),
                                  Decimal("1e-6")),
                        "mid-year discounts by (1+r)^(t−0.5), √(1+r) above end-year; the old t+0.5 form was (1+r) below that",
                        end_year=str(graph["outputs"]["pv_explicit"]),
                        mid_year=str(mid_outputs["pv_explicit"])))

    # Directions that must hold for any correct DCF.
    monotone_wacc = all(
        Decimal(str(run_graph(database, {**BASE, "wacc": rate})["outputs"]["value_per_share"]))
        > Decimal(str(run_graph(database, {**BASE, "wacc": rate + 0.01})["outputs"]["value_per_share"]))
        for rate in (0.07, 0.09, 0.11)
    )
    checks.append(check("wacc_monotone", monotone_wacc,
                        "raising WACC lowers the value at every tested rate",
                        tested=[0.07, 0.09, 0.11]))

    monotone_growth = all(
        Decimal(str(run_graph(database, {**BASE, "terminal_growth": rate})["outputs"]["value_per_share"]))
        < Decimal(str(run_graph(database, {**BASE, "terminal_growth": rate + 0.005})["outputs"]["value_per_share"]))
        for rate in (0.0, 0.01, 0.02)
    )
    checks.append(check("growth_monotone", monotone_growth,
                        "raising terminal growth raises the value while g < WACC",
                        tested=[0.0, 0.01, 0.02]))

    # Invertibility: bisect on terminal growth against a target price, then re-price.
    target = Decimal(str(graph["outputs"]["value_per_share"])) * Decimal("1.1")
    low, high = Decimal("-0.05"), Decimal("0.089")
    for _ in range(80):
        middle = (low + high) / 2
        priced = Decimal(str(run_graph(database, {**BASE, "terminal_growth": float(middle)})
                             ["outputs"]["value_per_share"]))
        if priced < target:
            low = middle
        else:
            high = middle
    solved = (low + high) / 2
    repriced = Decimal(str(run_graph(database, {**BASE, "terminal_growth": float(solved)})
                           ["outputs"]["value_per_share"]))
    checks.append(check("reverse_dcf_invertible", abs(repriced - target) < Decimal("1e-6"),
                        "a 10% higher price is reproduced by a solvable terminal growth",
                        solved_growth=str(solved), target=str(target), repriced=str(repriced)))

    # Guard rails: each of these must raise, not silently substitute a default.
    rejections: dict[str, bool] = {}
    for label, assumptions in {
        "growth_at_or_above_wacc": {**BASE, "terminal_growth": 0.09},
        "zero_shares": {**BASE, "shares": 0.0},
        "unknown_assumption": {**BASE, "discount_rate": 0.1},
        "negative_horizon": {**BASE, "horizon": 0},
        "non_finite_wacc": {**BASE, "wacc": float("inf")},
    }.items():
        try:
            _normalise(assumptions)
            rejections[label] = False
        except (ValidationError, ValueError):
            rejections[label] = True
    checks.append(check("input_guard_rails", all(rejections.values()),
                        "invalid assumptions raise rather than defaulting", rejections=rejections))

    # An assumption must never be presented as an observation.
    spec = graph["spec"]
    labelled = all(item.get("kind") == "assumption" for item in spec["assumptions"])
    checks.append(check("assumptions_labelled", labelled,
                        "every valuation assumption is tagged kind=assumption in the spec",
                        count=len(spec["assumptions"])))
    return checks


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_3/dcf_validation.json"))
    args = parser.parse_args(argv)

    database = Database(":memory:")
    database.migrate()
    try:
        checks = validate(database)
    finally:
        database.close()
    passed = sum(1 for item in checks if item["passed"])
    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "subject": {
            "module": "atlas.fec.valuation",
            "entry_points": ["run_dcf", "reverse_dcf", "sensitivity", "scenarios",
                             "POST /api/valuation/dcf", "MCP tool valuation"],
            "compiled_to": "atlas.model.v1",
            "implementation": "second implementation written from the algebra in this file",
        },
        "inputs": BASE,
        "checks": checks,
        "summary": {"checks": len(checks), "passed": passed, "failed": len(checks) - passed},
        "claim": ("arithmetic agreement between two implementations on the exercised inputs. It is "
                  "not evidence that the assumptions are right, that the company is worth this "
                  "amount, or that the model is appropriate for a given sector."),
        "limits": [
            "One synthetic input set plus sensitivity and convention variants; no market data.",
            "The reference uses the same convention definitions (end-year, Gordon, unlevered FCFF); a "
            "different convention would move both sides.",
            "Reverse DCF is validated by inversion, not against a third-party solver.",
            "Sector-specific models (banks, insurers, REITs) are not addressed by this model.",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    for item in checks:
        print(f"{'PASS' if item['passed'] else 'FAIL'}  {item['check']}: {item['detail']}")
    print(f"{passed}/{len(checks)} checks passed")
    print(f"wrote {args.out}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
