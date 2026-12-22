"""Institutional valuation laboratory built on the FEC.

The DCF is not a separate engine: it is a canonical ``atlas.model.v1`` graph compiled and
executed by the same compiler used by equations, the SDK and Model Forge. The pure
functions in tests independently reproduce the arithmetic; this module never pretends an
assumption is an observed fact.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any, Mapping

from ..core.errors import MissingDataError, ValidationError
from ..storage.db import Database
from ..terminal import read_models
from ..terminal.metric_store import get_issuer_metrics
from .compiler import compile_model
from .runtime import ExecutionEngine

VALUATION_SCHEMA = "atlas.valuation.v1"
DCF_DEFAULTS = {
    "horizon": 5,
    "revenue_growth": [0.05, 0.05, 0.05, 0.04, 0.04],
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
    "cash": 0.0,
    "debt": 0.0,
    # Deliberately zero: a missing share count must fail validation instead of
    # producing a per-share value from an invented single share.
    "shares": 0.0,
}
ASSUMPTION_KEYS = set(DCF_DEFAULTS)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValidationError(f"{name} must be a number", field=name)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{name} must be a number", field=name) from exc
    if not math.isfinite(number):
        raise ValidationError(f"{name} must be finite", field=name)
    return number


def _normalise(assumptions: dict[str, Any] | None) -> dict[str, Any]:
    supplied = dict(assumptions or {})
    unknown = sorted(set(supplied) - ASSUMPTION_KEYS - {"revenue", "provenance"})
    if unknown:
        raise ValidationError("unknown valuation assumptions", assumptions=unknown,
                              supported=sorted(ASSUMPTION_KEYS))
    merged = dict(DCF_DEFAULTS)
    merged.update({key: value for key, value in supplied.items()
                   if key in ASSUMPTION_KEYS})
    horizon = int(_number(merged["horizon"], "horizon"))
    if not 1 <= horizon <= 15:
        raise ValidationError("horizon must be between 1 and 15", horizon=horizon)
    growth = merged["revenue_growth"]
    if isinstance(growth, (int, float)):
        growth = [float(growth)] * horizon
    if not isinstance(growth, list) or not growth:
        raise ValidationError("revenue_growth must be a number or non-empty list")
    values = [_number(item, "revenue_growth") for item in growth]
    if len(values) != horizon:
        raise ValidationError("revenue_growth must contain one rate per forecast year",
                              horizon=horizon, received=len(values))
    if any(item <= -1 for item in values):
        raise ValidationError("revenue growth must be greater than -100%")
    merged["horizon"] = horizon
    merged["revenue_growth"] = values
    for key in ("operating_margin", "tax_rate", "da_pct_revenue", "capex_pct_revenue",
                "nwc_pct_revenue", "wacc", "terminal_growth", "exit_multiple", "cash",
                "debt", "shares"):
        merged[key] = _number(merged[key], key)
    if not 0 <= merged["tax_rate"] <= 1:
        raise ValidationError("tax_rate must be between 0 and 1")
    if not 0.001 <= merged["wacc"] <= 1:
        raise ValidationError("wacc must be between 0.1% and 100%")
    if merged["terminal_growth"] >= merged["wacc"]:
        raise ValidationError("terminal growth must be below WACC", wacc=merged["wacc"],
                              terminal_growth=merged["terminal_growth"])
    if merged["shares"] <= 0:
        raise ValidationError("share count must be positive")
    if merged["terminal_method"] not in {"gordon_growth", "exit_multiple"}:
        raise ValidationError("terminal_method must be gordon_growth or exit_multiple")
    if merged["convention"] not in {"end_year", "mid_year"}:
        raise ValidationError("convention must be end_year or mid_year")
    if merged["exit_multiple"] <= 0:
        raise ValidationError("exit_multiple must be positive")
    if "revenue" in supplied:
        merged["revenue"] = supplied["revenue"]
    if "provenance" in supplied:
        merged["provenance"] = supplied["provenance"]
    return merged


def build_dcf_spec(assumptions: dict[str, Any], *, name: str = "Unlevered DCF",
                   as_of: str | None = None, mode: str = "public_available",
                   evidence_ids: list[str] | None = None) -> dict[str, Any]:
    a = _normalise(assumptions)
    nodes: list[dict[str, Any]] = []

    def node(node_id: str, op: str, inputs: list[str] | None = None, **params: Any) -> None:
        nodes.append({"id": node_id, "op": op, "inputs": inputs or [], "params": params})

    node("revenue_forecast", "forecast_series", ["revenue", "revenue_growth"],
         periods=a["horizon"])
    node("ebit", "mul", ["revenue_forecast", "operating_margin"])
    node("tax", "mul", ["ebit", "tax_rate"])
    node("nopat", "sub", ["ebit", "tax"])
    node("da", "mul", ["revenue_forecast", "da_pct"])
    node("capex", "mul", ["revenue_forecast", "capex_pct"])
    node("nwc", "mul", ["revenue_forecast", "nwc_pct"])
    node("nwc_base", "mul", ["revenue", "nwc_pct"])
    node("nwc_change", "delta", ["nwc_base", "nwc"])
    node("fcff_a", "add", ["nopat", "da"])
    node("fcff_b", "sub", ["fcff_a", "capex"])
    node("fcff", "sub", ["fcff_b", "nwc_change"])
    node("pv_explicit", "npv", ["fcff", "wacc"], convention=a["convention"])
    node("terminal_value", "terminal_value", ["fcff", "wacc", "terminal_growth"],
         method=a["terminal_method"], multiple=a["exit_multiple"])
    node("pv_terminal", "discount", ["terminal_value", "wacc"],
         periods=a["horizon"], convention=a["convention"])
    node("enterprise_value", "add", ["pv_explicit", "pv_terminal"])
    node("equity_bridge_cash", "add", ["enterprise_value", "cash"])
    node("equity_value", "sub", ["equity_bridge_cash", "debt"])
    node("value_per_share", "div", ["equity_value", "shares"])

    return {
        "schema_version": "atlas.model.v1",
        "name": name,
        "version": "1.0.0",
        "interface": "graph",
        "as_of": as_of,
        "mode": mode,
        "inputs": [
            {"name": "revenue", "type": "Money[USD]", "required": True},
            {"name": "revenue_growth", "type": "Series[Rate]", "required": True},
            {"name": "operating_margin", "type": "Ratio", "required": True},
            {"name": "tax_rate", "type": "Ratio", "required": True},
            {"name": "da_pct", "type": "Ratio", "required": True},
            {"name": "capex_pct", "type": "Ratio", "required": True},
            {"name": "nwc_pct", "type": "Ratio", "required": True},
            {"name": "wacc", "type": "Rate[annual]", "required": True},
            {"name": "terminal_growth", "type": "Rate[annual]", "required": True},
            {"name": "cash", "type": "Money[USD]", "required": True},
            {"name": "debt", "type": "Money[USD]", "required": True},
            {"name": "shares", "type": "Shares", "required": True},
        ],
        "nodes": nodes,
        "outputs": {
            "value_per_share": "value_per_share",
            "equity_value": "equity_value",
            "enterprise_value": "enterprise_value",
            "pv_explicit": "pv_explicit",
            "pv_terminal": "pv_terminal",
            "terminal_value": "terminal_value",
            "fcff": "fcff",
            "revenue_forecast": "revenue_forecast",
        },
        "evidence_ids": list(evidence_ids or []),
        "assumptions": [
            {"key": key, "value": a[key], "kind": "assumption"}
            for key in ("wacc", "terminal_growth", "operating_margin", "tax_rate",
                        "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue",
                        "terminal_method", "convention")
        ],
    }


def _inputs(assumptions: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:
    revenue = assumptions.get("revenue", metrics.get("revenue"))
    if revenue is None:
        raise MissingDataError(
            "reported revenue is unavailable; Atlas will not invent a base revenue",
            issuer=metrics.get("issuer", {}).get("issuer_id"),
        )
    return {
        "revenue": revenue,
        "revenue_growth": assumptions["revenue_growth"],
        "operating_margin": assumptions["operating_margin"],
        "tax_rate": assumptions["tax_rate"],
        "da_pct": assumptions["da_pct_revenue"],
        "capex_pct": assumptions["capex_pct_revenue"],
        "nwc_pct": assumptions["nwc_pct_revenue"],
        "wacc": assumptions["wacc"],
        "terminal_growth": assumptions["terminal_growth"],
        "cash": assumptions.get("cash", 0),
        "debt": assumptions.get("debt", 0),
        "shares": assumptions["shares"],
    }


#: Inputs that must come from the company's filings or from the caller, with the metric that
#: supplies each. Atlas has no value of its own for them: a missing figure is not an average one
#: and is not zero. Total debt is checked the same way, with its own detailed reasons.
EVIDENCE_INPUTS: dict[str, tuple[str, str]] = {
    "operating_margin": ("operating_margin", "operating margin"),
    "revenue_growth": ("revenue_growth", "revenue growth"),
    "capex_pct_revenue": ("capex", "capital expenditure"),
    "cash": ("cash_and_equivalents", "cash"),
}
#: Reported growth outside this range is limited before use, because the rate is repeated for
#: every forecast year. A limited rate is reported in ``adjusted_inputs``.
GROWTH_RANGE = (-0.2, 0.3)

#: How each input of a run was obtained.
ORIGIN_EVIDENCE = "evidence"  # reported in, or derived from, stored filings
ORIGIN_ADJUSTED = "evidence_adjusted"  # reported, then limited by a published rule
ORIGIN_CALLER = "caller"  # supplied with the request
ORIGIN_DEFAULT = "atlas_default"  # a standing Atlas value; nothing about the company supports it


#: Keys that describe the defaults. They are not model inputs.
DEFAULT_NOTES = ("debt_missing", "provenance", "missing_inputs", "adjusted_inputs")


def _supported(metrics: Mapping[str, Any], key: str) -> float | None:
    metric, _name = EVIDENCE_INPUTS[key]
    raw = ((metrics.get("metrics") or {}).get(metric) or {}).get("value")
    try:
        number = float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None
    return number if number is not None and math.isfinite(number) else None


def input_origins(defaults: Mapping[str, Any], used: Mapping[str, Any]) -> dict[str, str]:
    """Where every input of a run came from.

    A caller may send Atlas's own values back, as the Studio page does. An unchanged value keeps
    its original origin; only a changed one is the caller's.
    """
    adjusted = {item["input"] for item in defaults.get("adjusted_inputs") or []}
    origins = {}
    for key in ("revenue", *sorted(ASSUMPTION_KEYS)):
        if key not in used:
            continue
        ours = defaults.get(key)
        if ours is None or used[key] != ours:
            origins[key] = ORIGIN_CALLER
        elif key in adjusted:
            origins[key] = ORIGIN_ADJUSTED
        elif key in EVIDENCE_INPUTS or key in {"revenue", "debt", "shares"}:
            origins[key] = ORIGIN_EVIDENCE
        else:
            origins[key] = ORIGIN_DEFAULT
    return origins


def defaults_from_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    """Derive editable defaults from evidenced history, labelling every assumption."""
    values = metrics.get("metrics", {})
    revenue = values.get("revenue", {}).get("value")
    if revenue is None:
        raise MissingDataError("reported revenue is required to seed the valuation")
    reported = {key: _supported(metrics, key) for key in EVIDENCE_INPUTS}
    growth = reported["revenue_growth"]
    total_debt_metric = values.get("total_debt")
    debt = total_debt_metric.get("value") if isinstance(total_debt_metric, dict) else None
    debt_missing: dict[str, Any] | None = None
    if debt is None:
        if isinstance(total_debt_metric, dict) and total_debt_metric.get("status") == "missing":
            debt_missing = {
                "status": "missing",
                "reason_code": total_debt_metric.get("reason_code") or "unavailable",
                "missing_inputs": total_debt_metric.get("missing_inputs") or [],
                "evidence_ids": total_debt_metric.get("evidence_ids") or [],
            }
        else:
            debt_missing = {
                "status": "missing",
                "reason_code": "unavailable",
                "missing_inputs": [{"key": "total_debt", "reason_code": "unavailable"}],
                "evidence_ids": [],
            }
    shares = values.get("shares_outstanding", {}).get("value")
    shares_provenance: dict[str, Any] | None = None
    if shares:
        item = values["shares_outstanding"]
        shares_provenance = {
            "value": float(shares),
            "kind": item.get("kind"),
            "basis": "period_end_share_count",
            "formula": None,
            "evidence_ids": item.get("evidence_ids", []),
            "period_end": item.get("period_end"),
            "note": (
                "point-in-time count at the balance-sheet date; option dilution and later "
                "issuance are not reflected"
            ),
        }
    if not shares:
        weighted = values.get("weighted_average_shares_diluted", {}).get("value")
        if weighted:
            # A period-weighted diluted count is the correct denominator for diluted EPS
            # and per-share DCF output. It is not a point-in-time cover-page count, so it
            # is returned with different provenance rather than relabelled.
            shares = float(weighted)
            shares_provenance = {
                "value": shares,
                "kind": values["weighted_average_shares_diluted"].get("kind"),
                "basis": "weighted_average_diluted",
                "formula": None,
                "evidence_ids": values["weighted_average_shares_diluted"].get("evidence_ids", []),
                "period_end": values["weighted_average_shares_diluted"].get("period_end"),
                "note": "period-weighted diluted shares; used for diluted per-share output, not a cover-page count",
            }
    if not shares:
        net_income = (values.get("net_income") or values.get("net_income_common") or {}).get("value")
        net_income_key = "net_income" if values.get("net_income", {}).get("value") else "net_income_common"
        eps = values.get("eps_diluted", {}).get("value")
        if net_income and eps and eps > 0:
            shares = float(net_income) / float(eps)
            shares_provenance = {
                "value": shares,
                "kind": "derived_estimate",
                "basis": "derived_net_income_over_eps",
                "formula": f"{net_income_key} / eps_diluted (implied weighted diluted shares)",
                "evidence_ids": sorted(set(
                    values.get(net_income_key, {}).get("evidence_ids", [])
                    + values.get("eps_diluted", {}).get("evidence_ids", [])
                )),
                "period_end": values.get(net_income_key, {}).get("period_end"),
                "note": "reported share count is unavailable; this is an evidenced derivation, not a reported count",
            }
        else:
            raise MissingDataError(
                "reported or derivable share count is required; Atlas will not assume one share",
            )
    low, high = GROWTH_RANGE
    growth_rate = None if growth is None else max(low, min(growth, high))
    if reported["capex_pct_revenue"] is not None:
        reported["capex_pct_revenue"] = (
            abs(reported["capex_pct_revenue"] / float(revenue)) if revenue else None)
    # Checked with stand-ins first, so that a malformed reported value is still an error. Every
    # stand-in is removed again below and never reaches a caller.
    base = _normalise({
        "revenue_growth": [growth_rate or 0.0] * 5,
        "operating_margin": reported["operating_margin"] or 0.0,
        "capex_pct_revenue": reported["capex_pct_revenue"] or 0.0,
        "cash": reported["cash"] or 0.0,
        "debt": float(debt) if debt is not None else 0.0,
        "shares": float(shares),
    })
    base["missing_inputs"] = []
    for key, (metric, name) in EVIDENCE_INPUTS.items():
        if reported[key] is None:
            base[key] = None
            base["missing_inputs"].append({
                "input": key, "name": name, "metric": metric,
                "reason_code": "input_not_reported"})
    base["adjusted_inputs"] = [] if growth is None or growth == growth_rate else [{
        "input": "revenue_growth", "name": "revenue growth", "reported": growth,
        "used": growth_rate, "rule": f"limited to {low:.0%} to {high:.0%}"}]
    if debt is None:
        # A missing total debt is never presented as numeric zero. The caller must
        # supply an explicit debt assumption before the DCF can use a debt bridge.
        base["debt"] = None
        base["debt_missing"] = debt_missing
    base["revenue"] = float(revenue)
    base["provenance"] = {
        key: {
            "value": values[key].get("value"),
            "kind": values[key].get("kind"),
            "evidence_ids": values[key].get("evidence_ids", []),
            "formula": values[key].get("formula"),
            "period_end": values[key].get("period_end"),
        }
        for key in ("revenue", "operating_margin", "revenue_growth", "capex",
                    "cash_and_equivalents", "total_debt", "shares_outstanding")
        if key in values
    }
    if shares_provenance is not None:
        base["provenance"]["shares_outstanding"] = shares_provenance
    if debt_missing is not None:
        base["provenance"]["total_debt"] = {
            "value": None,
            "kind": "missing",
            "status": "missing",
            "reason_code": debt_missing["reason_code"],
            "missing_inputs": debt_missing["missing_inputs"],
            "evidence_ids": debt_missing["evidence_ids"],
            "formula": None,
            "period_end": (total_debt_metric or {}).get("period_end") if isinstance(total_debt_metric, dict) else None,
        }
    return base


def _audit(metrics: dict[str, Any], assumptions: dict[str, Any], result: dict[str, Any],
           evidence_ids: list[str]) -> dict[str, Any]:
    provenance = assumptions.get("provenance", {})
    return {
        "evidence_ids": evidence_ids,
        "observed_inputs": provenance,
        "assumptions": [
            {"key": key, "value": assumptions[key], "source": "user assumption",
             "note": "not an observed market fact"}
            for key in ("wacc", "terminal_growth", "operating_margin", "tax_rate",
                        "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue",
                        "terminal_method", "convention")
        ],
        "formula": "FCFF = NOPAT + D&A − capex − ΔNWC; EV = PV(FCFF) + PV(terminal); equity = EV + cash − debt",
        "calculation_version": result["manifest"]["compiler_version"],
        "operator_versions": result["manifest"]["operator_versions"],
        "as_of": result["manifest"]["as_of"],
        "trace": result["trace"],
        "xray": f"/api/evidence/{evidence_ids[0]}" if evidence_ids else None,
        "limitations": [
            "D&A, tax, working-capital and WACC inputs default to explicit assumptions when not reported.",
            "The terminal value uses the final forecast FCFF, not an EBITDA multiple, for the Gordon method.",
            "This is an unlevered FCFF valuation; it is not a free-cash-flow-to-equity model.",
        ],
    }


def run_dcf(
    db: Database,
    issuer_identifier: str,
    assumptions: dict[str, Any] | None = None,
    *,
    as_of: str | None = None,
    mode: str | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    issuer = read_models.resolve_company(db, issuer_identifier)
    metrics = get_issuer_metrics(db, issuer["issuer_id"], as_of=as_of, mode=mode)
    defaults = defaults_from_metrics(metrics)
    merged = dict(defaults)
    merged.update(assumptions or {})
    for key in DEFAULT_NOTES:
        merged.pop(key, None)
    unsupported = [item for item in defaults["missing_inputs"] if merged.get(item["input"]) is None]
    if merged.get("debt") is None:
        missing = defaults.get("debt_missing") or {}
        reason = missing.get("reason_code") or "unavailable"
        raise MissingDataError(
            "total debt is missing; supply an explicit debt assumption before running the DCF",
            reason_code=reason,
            missing_inputs=missing.get("missing_inputs") or [],
            issuer=issuer["issuer_id"],
            also_missing=unsupported,
        )
    if unsupported:
        names = ", ".join(item["name"] for item in unsupported)
        raise MissingDataError(
            f"the stored filings do not report {names}; supply "
            + ", ".join(item["input"] for item in unsupported)
            + " explicitly before running the DCF",
            reason_code="input_not_reported",
            missing_inputs=unsupported,
            issuer=issuer["issuer_id"],
        )
    normalised = _normalise(merged)
    normalised["revenue"] = float(merged["revenue"])
    normalised["provenance"] = defaults.get("provenance", {})
    evidence_ids = sorted({
        item for value in normalised["provenance"].values()
        for item in value.get("evidence_ids", [])
    })
    spec = build_dcf_spec(
        normalised, name=f"DCF · {issuer['legal_name']}", as_of=as_of,
        mode=mode or "public_available", evidence_ids=evidence_ids,
    )
    model = compile_model(spec)
    engine = ExecutionEngine(db, use_cache=True)
    result = engine.execute(model, _inputs(normalised, metrics), persist=persist)
    result.update({
        "issuer": {"issuer_id": issuer["issuer_id"], "legal_name": issuer["legal_name"]},
        "valuation_schema": VALUATION_SCHEMA,
        "model_spec": spec,
        "model": model.to_dict(),
        "assumptions": normalised,
        "audit": _audit(metrics, normalised, result, evidence_ids),
        "data_status": {
            "period_end": metrics.get("period_end"),
            "price_as_of": metrics.get("price_as_of"),
            "price": metrics.get("price"),
            "price_source": metrics.get("price_source"),
        },
        "input_origins": input_origins(defaults, normalised),
        "adjusted_inputs": [
            item for item in defaults["adjusted_inputs"]
            if normalised[item["input"]] == defaults[item["input"]]
        ],
    })
    return result


def _solve_price(db: Database, issuer: str, assumptions: dict[str, Any], variable: str,
                 value: float) -> float:
    changed = dict(assumptions)
    if variable == "terminal_growth":
        changed["terminal_growth"] = value
    elif variable == "operating_margin":
        changed["operating_margin"] = value
    elif variable == "revenue_growth":
        changed["revenue_growth"] = [value] * int(changed["horizon"])
    elif variable == "wacc":
        changed["wacc"] = value
    else:
        raise ValidationError("unsupported reverse-DCF variable", variable=variable)
    result = run_dcf(db, issuer, changed, persist=False)
    return float(result["outputs"]["value_per_share"])


def reverse_dcf(
    db: Database,
    issuer_identifier: str,
    target_price: float,
    *,
    variable: str = "terminal_growth",
    bounds: tuple[float, float] | None = None,
    assumptions: dict[str, Any] | None = None,
    as_of: str | None = None,
    mode: str | None = None,
    tolerance: float = 1e-4,
) -> dict[str, Any]:
    target = _number(target_price, "target_price")
    if target <= 0:
        raise ValidationError("target price must be positive")
    result = run_dcf(db, issuer_identifier, assumptions, as_of=as_of, mode=mode, persist=False)
    base = result["assumptions"]
    if bounds is None:
        bounds = {
            "terminal_growth": (-0.05, min(base["wacc"] - 0.001, 0.08)),
            "operating_margin": (-0.2, 0.8),
            "revenue_growth": (-0.3, 0.5),
            "wacc": (0.03, 0.4),
        }.get(variable)
    if bounds is None:
        raise ValidationError("bounds are required for this variable")
    low, high = float(bounds[0]), float(bounds[1])
    if low >= high:
        raise ValidationError("reverse-DCF bounds must be increasing")

    def f(value: float) -> float:
        return _solve_price(db, issuer_identifier, base, variable, value) - target

    samples = [low + (high - low) * index / 20 for index in range(21)]
    values = [f(value) for value in samples]
    sign_changes = [
        (samples[i], samples[i + 1])
        for i in range(20)
        if values[i] == 0 or values[i + 1] == 0 or values[i] * values[i + 1] < 0
    ]
    if not sign_changes:
        return {
            "solved": False,
            "reason": "no solution in the supplied bounds",
            "variable": variable,
            "target_price": target,
            "bounds": [low, high],
            "base_value_per_share": result["outputs"]["value_per_share"],
            "note": "The model is not forced to a market-implied answer when none exists.",
        }
    if len(sign_changes) > 1:
        return {
            "solved": False,
            "reason": "multiple sign changes detected; the inverse problem is not uniquely identified",
            "variable": variable,
            "target_price": target,
            "bounds": [low, high],
            "candidates": [list(item) for item in sign_changes],
        }
    left, right = sign_changes[0]
    f_left = f(left)
    iterations = 0
    while iterations < 100:
        mid = (left + right) / 2
        f_mid = f(mid)
        if abs(f_mid) < tolerance or (right - left) < 1e-9:
            break
        if f_left * f_mid <= 0:
            right = mid
        else:
            left, f_left = mid, f_mid
        iterations += 1
    solved_value = (left + right) / 2
    solved_price = _solve_price(db, issuer_identifier, base, variable, solved_value)
    return {
        "solved": True,
        "variable": variable,
        "implied_value": solved_value,
        "target_price": target,
        "solved_price": solved_price,
        "residual": solved_price - target,
        "iterations": iterations,
        "bounds": [float(bounds[0]), float(bounds[1])],
        "base_value_per_share": result["outputs"]["value_per_share"],
        "method": "bounded bisection with a 21-point sign-change scan",
        "note": "A market-implied value is one point on an underdetermined inverse problem, not management guidance.",
        "audit": result["audit"],
    }


def scenarios(
    db: Database,
    issuer_identifier: str,
    assumptions: dict[str, Any] | None = None,
    *,
    as_of: str | None = None,
    mode: str | None = None,
    custom: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    base = run_dcf(db, issuer_identifier, assumptions, as_of=as_of, mode=mode, persist=False)
    base_assumptions = base["assumptions"]
    overrides = {
        "base": {},
        "bull": {"revenue_growth": [min(0.5, rate + 0.03) for rate in base_assumptions["revenue_growth"]],
                 "operating_margin": min(0.8, base_assumptions["operating_margin"] + 0.02),
                 "wacc": max(0.03, base_assumptions["wacc"] - 0.01)},
        "bear": {"revenue_growth": [max(-0.5, rate - 0.03) for rate in base_assumptions["revenue_growth"]],
                 "operating_margin": max(-0.2, base_assumptions["operating_margin"] - 0.02),
                 "wacc": min(0.4, base_assumptions["wacc"] + 0.01)},
    }
    if custom:
        overrides.update(custom)
    results = {}
    for name, override in overrides.items():
        changed = dict(base_assumptions)
        changed.update(override)
        try:
            run = run_dcf(db, issuer_identifier, changed, as_of=as_of, mode=mode, persist=False)
            results[name] = {
                "value_per_share": run["outputs"]["value_per_share"],
                "equity_value": run["outputs"]["equity_value"],
                "enterprise_value": run["outputs"]["enterprise_value"],
                "assumptions": {key: changed[key] for key in (
                    "revenue_growth", "operating_margin", "wacc", "terminal_growth")},
                "delta_vs_base": run["outputs"]["value_per_share"] - base["outputs"]["value_per_share"],
            }
        except ValidationError as exc:
            results[name] = {"error": exc.message, "context": exc.context}
    return {
        "issuer": base["issuer"], "scenarios": results, "base": "base",
        "schema": VALUATION_SCHEMA,
        "note": "Scenario overrides branch from one shared model definition.",
    }


def sensitivity(
    db: Database,
    issuer_identifier: str,
    *,
    wacc_values: list[float] | None = None,
    growth_values: list[float] | None = None,
    assumptions: dict[str, Any] | None = None,
    as_of: str | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    base = run_dcf(db, issuer_identifier, assumptions, as_of=as_of, mode=mode, persist=False)
    a = base["assumptions"]
    waccs = wacc_values or [round(a["wacc"] + delta, 4) for delta in (-0.02, -0.01, 0, 0.01, 0.02)]
    growths = growth_values or [round(a["terminal_growth"] + delta, 4) for delta in (-0.01, -0.005, 0, 0.005, 0.01)]
    if len(waccs) > 7 or len(growths) > 7:
        raise ValidationError("sensitivity grids are limited to 7×7")
    if any(w <= g for w in waccs for g in growths):
        raise ValidationError("every WACC must exceed terminal growth")
    matrix = []
    for wacc in waccs:
        row = []
        for growth in growths:
            changed = dict(a)
            changed["wacc"] = wacc
            changed["terminal_growth"] = growth
            run = run_dcf(db, issuer_identifier, changed, as_of=as_of, mode=mode, persist=False)
            row.append(run["outputs"]["value_per_share"])
        matrix.append(row)
    return {
        "issuer": base["issuer"],
        "wacc_values": waccs,
        "growth_values": growths,
        "matrix": matrix,
        "row_labels": [f"{value:.2%}" for value in waccs],
        "column_labels": [f"{value:.2%}" for value in growths],
        "units": "USD per share",
        "schema": VALUATION_SCHEMA,
        "note": "Each cell is a complete compiler execution of the same canonical model.",
    }
