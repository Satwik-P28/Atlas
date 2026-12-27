"""Terminal read models.

This module is the only place the HTTP layer gets financial data. Every value comes
from a Phase 1 query (``EvidenceKernel.as_of``, ``BarStore``, ``ActionStore``,
``SecurityMaster``); nothing here re-implements point-in-time selection, adjustment or
identity resolution, and nothing writes evidence.

The unchanged statements, research, market, filing and health helpers are re-exported
from ``_read_models_base``. The metrics section below owns the ATL-WO-4 strict derived
unit guard and overrides the base metrics implementation.

WO-1 integration note: WO-1 was merged into main while this branch was in review. Its
read_models.py changes (imports, the ``total_debt`` formula and ``issuer_metrics``) are
folded into this wrapper instead of being hidden behind ``_read_models_base``. The
wrapper keeps WO-1 debt resolution (basis/support) and its EV/ev_revenue block, skips
overwriting WO-1-owned debt/EV keys, and only adds shared ``mismatch_kind`` metadata to
typed unit_mismatch results.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Sequence

from ..core.concepts import concept_metadata
from ..core.errors import ValidationError
from ..core.temporal import AsOfMode, iso, iso_date, parse_date, utcnow
from ..core.units import UnitKind, same_unit_and_scale
from ..finance.debt import load_debt_candidates, load_debt_support, resolve_debt
from ..entities.master import SecurityMaster
from ..evidence.kernel import EvidenceKernel, SELECTION_POLICY
from ..finance.derived_units import (
    classify_operation,
    parse_strict_unit,
    pick_mismatch_kind,
    pick_reason,
)
from ..market import evidence as market_evidence
from ..storage.db import Database
from . import _read_models_base as _base
from ._read_models_base import *  # noqa: F401,F403
from ._read_models_base import (
    DERIVED_FORMULAS,
    TERMINAL_SCHEMA,
    _as_of,
    _coerce_mode,
    _dec,
    _default_mic,
    _duration_days,
    _source_status,
    _text,
    _security_summary,
    resolve_company,
)


# WO-1 owns the resolved total debt formula after merge.
DERIVED_FORMULAS["total_debt"] = "resolved reported or supported disjoint debt total (atlas.derived.total_debt.v2)"

def _period_facts(facts: Sequence[Any], concept: str, period_end: str | None) -> list[Any]:
    """Facts for one concept and period end at the earliest period start.

    The view selects annual facts by the earliest start for a period end. When
    more than one fact survives in that group (for example USD and EUR), the
    caller must refuse as ambiguous instead of picking by sort order.
    """
    candidates = [f for f in facts if f.concept == concept and f.period_end == period_end]
    if not candidates:
        return []
    start = min((f.period_start or "") for f in candidates)
    return [f for f in candidates if (f.period_start or "") == start]


def issuer_metrics(
    db: Database,
    issuer_identifier: str,
    *,
    as_of: str | None = None,
    mode: str | None = None,
    market_basis: str | None = None,
) -> dict[str, Any]:
    issuer = resolve_company(db, issuer_identifier)
    instant = _as_of(as_of)
    resolved_mode = _coerce_mode(mode)
    kernel = EvidenceKernel(db)
    result = kernel.as_of(entity_id=issuer["issuer_id"], as_of=instant, mode=resolved_mode)
    facts = result.facts
    # A fiscal year is a 330-400 day duration. A companyfacts payload can tag a
    # transition period or a quarterly window as "FY"; those are not annual periods
    # and must not become the reference period for a trailing metric.
    duration_facts = [
        f for f in facts
        if f.period_type == "duration"
        and (f.fiscal_period or "") == "FY"
        and 330 <= (_duration_days(f.to_dict()) or 0) <= 400
    ]
    reference_end = max((f.period_end for f in duration_facts if f.period_end), default=None)
    previous_end = None
    if reference_end:
        earlier = sorted(
            {
                f.period_end
                for f in duration_facts
                if f.period_end and f.period_end < reference_end and 330 <= (_duration_days(f.to_dict()) or 0) <= 400
            },
            reverse=True,
        )
        previous_end = earlier[0] if earlier else None

    contradictions = result.contradictions
    supersessions = result.supersessions
    concept_axes = concept_metadata()
    propagated_missing: list[str] = []
    conflict_rank = {
        "same_filing": 4,
        "unresolved_revision": 3,
        "cross_filing": 2,
        "same_instant": 1,
    }
    reason_rank = {
        "conflicting": 0,
        "ambiguous": 1,
        "unit_mismatch": 2,
        "incomplete": 3,
        "inapplicable": 4,
        "unavailable": 5,
    }

    def conflict_for(concept: str, period_end: str | None) -> dict[str, Any] | None:
        matches = [
            item
            for item in contradictions
            if item["concept"] == concept
            and (period_end is None or (item.get("period_end") or "") == period_end)
        ]
        if concept_axes.get(concept, {}).get("period_type") == "instant":
            matches = [item for item in matches if not item.get("period_start")]
        else:
            filtered = []
            for item in matches:
                start, end = item.get("period_start"), item.get("period_end")
                if not start or not end:
                    continue
                try:
                    days = (parse_date(end) - parse_date(start)).days
                except (ValueError, TypeError):
                    continue
                if 330 <= days <= 400:
                    filtered.append(item)
            matches = filtered
        return matches[0] if matches else None

    master = SecurityMaster(db)
    security = (master.securities_for_issuer(issuer["issuer_id"]) or [None])[0]
    mic = _default_mic(master, security["security_id"]) if security else None
    # Two different questions, kept distinguishable:
    #
    # * no ``as_of`` — a *current* comparison: the most recent price against the most
    #   recently available accounting evidence, with both dates reported;
    # * with ``as_of`` — a *point-in-time* comparison: the price must satisfy the same
    #   cutoff as the accounting evidence, so a July price can never enter a June run.
    # ``market_basis`` lets a caller that always has an instant (the materialized-metrics
    # cache) still ask the *current* question. Without it, every cached read would be
    # labelled point-in-time with a cutoff of today, which is true but misleading.
    requested_basis = (market_basis or "").strip().lower() or None
    if requested_basis not in {None, "current", "current_market", "point_in_time"}:
        raise ValidationError(
            "unknown market basis",
            market_basis=market_basis,
            supported=["current_market", "point_in_time"],
        )
    point_in_time = requested_basis == "point_in_time" or (
        requested_basis is None and as_of is not None
    )
    market_basis = "point_in_time" if point_in_time else "current_market"
    market_cutoff = iso_date(instant) if point_in_time else None
    price_selection = (
        market_evidence.select_price(
            db,
            security["security_id"],
            market_cutoff or market_evidence.NO_CUTOFF,
            mic=mic,
        )
        if security and mic
        else None
    )
    # The same immutable observation the Markets page shows, not a second query.
    latest_bar = price_selection.observation if price_selection else None

    metrics: dict[str, dict[str, Any]] = {}
    input_meta: dict[str, dict[str, Any]] = {}
    wo1_owned_keys = {
        "long_term_debt", "short_term_debt", "reported_total_debt",
        "derived_total_debt", "total_debt", "ev", "ev_revenue",
    }

    def _is_wo1_metric(entry: dict[str, Any] | None) -> bool:
        """True when WO1 owns this result (typed debt/EV contract fields)."""
        return isinstance(entry, dict) and ("basis" in entry or "support" in entry)

    def source_metric(concept: str, label: str) -> dict[str, Any] | None:
        conflict = conflict_for(concept, reference_end)
        if conflict is not None:
            return {
                "key": concept,
                "label": label,
                "status": "missing",
                "value": None,
                "text": None,
                "unit": None,
                "kind": "source_observation",
                "reason_code": "conflicting",
                "conflict_kind": conflict["conflict_kind"],
                "evidence_ids": conflict["evidence_ids"],
                "candidates": conflict["candidates"],
                "missing_inputs": [{"key": concept, "reason_code": "conflicting"}],
                "period_end": reference_end or conflict.get("period_end"),
                "source": "SEC XBRL company facts",
            }
        candidates = _period_facts(facts, concept, reference_end)
        if not candidates:
            return None
        if len(candidates) > 1:
            ordered = sorted(candidates, key=lambda f: (f.unit or "", f.evidence_id))
            candidate_rows = []
            candidate_evidence = []
            for fact in ordered:
                value = _dec(fact.value) if fact.value is not None else None
                candidate_rows.append(
                    {
                        "key": concept,
                        "value": float(value) if value is not None else None,
                        "unit": fact.unit,
                        "currency": fact.currency,
                        "evidence_id": fact.evidence_id,
                    }
                )
                candidate_evidence.append(fact.evidence_id)
            input_meta[concept] = {
                "raw_unit": None,
                "currency": None,
                "evidence_ids": candidate_evidence,
            }
            return {
                "key": concept,
                "label": label,
                "value": None,
                "text": None,
                "unit": None,
                "status": "missing",
                "reason_code": "ambiguous",
                "mismatch_kind": None,
                "missing_inputs": [{"key": concept, "reason_code": "ambiguous"}],
                "mismatch_inputs": None,
                "kind": "source_observation",
                "formula": None,
                "period_end": reference_end,
                "evidence_ids": candidate_evidence,
                "candidates": candidate_rows,
                "source": "SEC XBRL company facts",
            }
        fact = candidates[0]
        if fact.value is None:
            return None
        value = _dec(fact.value)
        if value is None:
            return None
        input_meta[concept] = {
            "raw_unit": fact.unit,
            "currency": fact.currency,
            "evidence_ids": [fact.evidence_id],
        }
        return {
            "key": concept,
            "label": label,
            "value": float(value),
            "text": str(fact.value),
            "unit": fact.unit,
            "kind": "source_observation",
            "formula": None,
            "period_end": fact.period_end,
            "evidence_ids": [fact.evidence_id],
            "source": "SEC XBRL company facts",
            "status": "selected",
            "reason_code": None,
            "superseded_versions": fact.superseded_versions,
            "superseded_assertions": fact.superseded_assertions,
            "supersessions": fact.supersessions,
        }

    sources = [
        ("revenue", "Revenue"),
        ("gross_profit", "Gross profit"),
        ("operating_income", "Operating income"),
        ("net_income", "Net income"),
        ("net_income_common", "Net income available to common"),
        ("operating_cash_flow", "Operating cash flow"),
        ("capex", "Capital expenditure"),
        ("assets", "Total assets"),
        ("liabilities", "Total liabilities"),
        ("equity", "Shareholders' equity"),
        ("preferred_stock", "Preferred stock"),
        ("cash_and_equivalents", "Cash and equivalents"),
        ("shares_outstanding", "Shares outstanding"),
        ("weighted_average_shares_diluted", "Weighted average diluted shares"),
        ("eps_diluted", "Diluted EPS"),
        ("research_and_development", "Research and development"),
    ]
    for concept, label in sources:
        metric = source_metric(concept, label)
        if metric:
            metrics[concept] = metric

    # Debt is resolved from distinct source-tag candidates and filing/period support.
    # Missing components, unsupported inclusion and conflicting bases are typed missing
    # results; they are never converted to numeric zero.
    debt_candidates = load_debt_candidates(
        db,
        issuer["issuer_id"],
        as_of=instant,
        mode_column=AsOfMode(resolved_mode).column,
        period_end=reference_end,
    )
    debt_support = load_debt_support(db, issuer["issuer_id"], period_end=reference_end)
    debt_results = resolve_debt(debt_candidates, debt_support, period_end=reference_end)
    for key in ("long_term_debt", "short_term_debt", "reported_total_debt",
                "derived_total_debt", "total_debt"):
        entry = debt_results[key]
        # Derived monetary results emit the singular canonical unit word; reported
        # source facts keep their raw unit text exactly.
        if entry.get("status") == "derived" and entry.get("unit"):
            parsed_debt_unit = parse_strict_unit(entry["unit"])
            if parsed_debt_unit.valid and parsed_debt_unit.canonical:
                entry = dict(entry)
                entry["unit"] = parsed_debt_unit.canonical
        metrics[key] = entry

    # Average-equity ROE needs the prior fiscal-year instant, not the prior duration
    # fact. Keep it as a separate, evidenced concept so an ending-equity proxy is never
    # silently presented as a company-reported or average-equity return.
    if previous_end:
        for concept, label, key in (
            ("equity", "Shareholders' equity at prior fiscal year-end", "beginning_equity"),
            ("preferred_stock", "Preferred stock at prior fiscal year-end", "beginning_preferred_stock"),
        ):
            candidates = _period_facts(facts, concept, previous_end)
            if len(candidates) != 1 or candidates[0].value is None:
                continue
            fact = candidates[0]
            value = _dec(fact.value)
            if value is None:
                continue
            metrics[key] = {
                "key": key,
                "label": label,
                "value": float(value),
                "text": str(fact.value),
                "unit": fact.unit,
                "kind": "source_observation",
                "formula": None,
                "period_end": fact.period_end,
                "evidence_ids": [fact.evidence_id],
                "source": "SEC XBRL company facts",
                "note": "Prior fiscal year-end instant used only for average-equity ROE.",
            }

    def _absent_state(
        key: str,
        reason: str = "unavailable",
        *,
        mismatch_kind: str | None = None,
        evidence_ids: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "present": False,
            "value": None,
            "reason": reason,
            "mismatch_kind": mismatch_kind,
            "parsed": None,
            "raw_unit": None,
            "currency": None,
            "evidence_ids": list(evidence_ids or ()),
        }

    def _state_from_metric(key: str) -> dict[str, Any]:
        entry = metrics.get(key)
        meta = input_meta.get(key, {})
        if entry is None:
            return _absent_state(key)
        if entry.get("value") is None or entry.get("status") == "missing":
            return _absent_state(
                key,
                entry.get("reason_code") or "unavailable",
                mismatch_kind=entry.get("mismatch_kind"),
                evidence_ids=entry.get("evidence_ids") or [],
            )
        entry_unit = entry.get("unit")
        raw_unit = meta.get("raw_unit", entry_unit) if meta and "raw_unit" in meta else entry_unit
        parsed = parse_strict_unit(raw_unit)
        currency = meta.get("currency") if meta and meta.get("raw_unit") == raw_unit else None
        if currency is None:
            currency = parsed.currency
        value = _dec(entry.get("value"))
        if value is None:
            return _absent_state(key, evidence_ids=entry.get("evidence_ids") or [])
        return {
            "key": key,
            "present": True,
            "value": value,
            "reason": None,
            "mismatch_kind": None,
            "parsed": parsed,
            "raw_unit": raw_unit,
            "currency": currency,
            "evidence_ids": list(entry.get("evidence_ids") or []),
        }

    def _price_state() -> dict[str, Any]:
        if latest_bar is None:
            return _absent_state("price")
        raw = latest_bar.currency
        parsed = parse_strict_unit(raw)
        currency = parsed.currency
        if currency is None and raw is not None and str(raw).strip():
            currency = str(raw).strip().upper()
        return {
            "key": "price",
            "present": True,
            "value": Decimal(str(latest_bar.close)),
            "reason": None,
            "mismatch_kind": None,
            "parsed": parsed,
            "raw_unit": raw,
            "currency": currency,
            "evidence_ids": [],
        }

    def _fact_state(key: str, fact: Any | None) -> dict[str, Any]:
        if fact is None:
            return _absent_state(key)
        evidence = [fact.evidence_id]
        if fact.value is None:
            return _absent_state(key, evidence_ids=evidence)
        value = _dec(fact.value)
        if value is None:
            return _absent_state(key, evidence_ids=evidence)
        return {
            "key": key,
            "present": True,
            "value": value,
            "reason": None,
            "mismatch_kind": None,
            "parsed": parse_strict_unit(fact.unit),
            "raw_unit": fact.unit,
            "currency": fact.currency,
            "evidence_ids": evidence,
        }

    def _add_derived(
        key: str,
        label: str,
        states: Sequence[dict[str, Any]],
        *,
        inputs: Sequence[str],
        kind: str,
        unit_fn: Any,
        compute: Any = None,
        expected_kind: UnitKind | None = UnitKind.MONETARY,
        expected_map: dict[str, UnitKind] | None = None,
        compare_kinds: bool = True,
        compare_currencies: bool = True,
        compare_scales: bool = True,
        zero_denominator_keys: Sequence[str] = (),
        positive_denominator_keys: Sequence[str] = (),
        note: str | None = None,
        extra: dict[str, Any] | None = None,
        text_decimals: int | None = None,
    ) -> dict[str, Any]:
        # WO1 owns debt and EV resolution after merge; never overwrite its result.
        if key in wo1_owned_keys and _is_wo1_metric(metrics.get(key)):
            return metrics[key]
        state_map = {state["key"]: state for state in states}
        present = [state for state in states if state["present"]]
        blockers: dict[str, str] = {}
        mismatch_kinds: list[str | None] = []
        direct_kind: str | None = None
        direct_entries: list[dict[str, Any]] | None = None

        def block(state_key: str, reason: str) -> None:
            current = blockers.get(state_key)
            if current is None or pick_reason([reason, current]) == reason:
                blockers[state_key] = reason

        for state in states:
            if not state["present"]:
                reason = state["reason"] or "unavailable"
                block(state["key"], reason)
                if reason == "unit_mismatch":
                    mismatch_kinds.append(state.get("mismatch_kind"))

        if present:
            expected = expected_map if expected_map is not None else expected_kind
            direct_kind = classify_operation(
                [(state["key"], state["parsed"]) for state in present],
                expected,
                compare_kinds=compare_kinds,
                compare_currencies=compare_currencies,
                compare_scales=compare_scales,
            )
            if direct_kind is not None:
                direct_entries = [
                    {
                        "key": state["key"],
                        "unit": state["raw_unit"] if state["raw_unit"] is not None else None,
                        "currency": state.get("currency"),
                    }
                    for state in present
                ]
                for state in present:
                    block(state["key"], "unit_mismatch")
                mismatch_kinds.append(direct_kind)

        for denominator_key in zero_denominator_keys:
            state = state_map.get(denominator_key)
            if state is not None and state["present"] and state["value"] == 0:
                block(denominator_key, "inapplicable")
        for denominator_key in positive_denominator_keys:
            state = state_map.get(denominator_key)
            if state is not None and state["present"] and state["value"] <= 0:
                block(denominator_key, "inapplicable")

        evidence: list[str] = []
        seen_evidence: set[str] = set()
        for state in states:
            for evidence_id in state["evidence_ids"]:
                if evidence_id not in seen_evidence:
                    seen_evidence.add(evidence_id)
                    evidence.append(evidence_id)

        fields: dict[str, Any] = {
            "key": key,
            "label": label,
            "kind": kind,
            "formula": DERIVED_FORMULAS[key],
            "period_end": reference_end,
            "evidence_ids": evidence,
            "inputs": list(inputs),
            "note": note,
        }
        if extra:
            fields.update(extra)

        if blockers:
            ordered_blockers = [
                {"key": state["key"], "reason_code": blockers[state["key"]]}
                for state in states
                if state["key"] in blockers
            ]
            if any(item["reason_code"] == "conflicting" for item in ordered_blockers):
                seen_pairs = {(item["key"], item["reason_code"]) for item in ordered_blockers}
                expanded = list(ordered_blockers)

                def expand_conflict(blocker_key: str) -> None:
                    metric = metrics.get(blocker_key)
                    if not isinstance(metric, dict):
                        return
                    for nested in metric.get("missing_inputs") or []:
                        if not isinstance(nested, dict):
                            continue
                        nested_key = str(nested.get("key") or "")
                        nested_reason = str(nested.get("reason_code") or "unavailable")
                        if not nested_key or nested_reason != "conflicting":
                            continue
                        pair = (nested_key, nested_reason)
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            expanded.append({"key": nested_key, "reason_code": nested_reason})
                        if nested_key != blocker_key:
                            expand_conflict(nested_key)

                for item in ordered_blockers:
                    if item["reason_code"] == "conflicting":
                        expand_conflict(item["key"])
                ordered_blockers = expanded
            conflict_kinds = []
            for item in ordered_blockers:
                entry = metrics.get(item["key"])
                if isinstance(entry, dict) and entry.get("conflict_kind"):
                    conflict_kinds.append(str(entry["conflict_kind"]))
            conflict_kind = (
                max(conflict_kinds, key=lambda code: conflict_rank.get(code, 0))
                if conflict_kinds else None
            )
            reason = pick_reason([item["reason_code"] for item in ordered_blockers])
            mismatch_kind = None
            mismatch_inputs = None
            if reason == "unit_mismatch":
                mismatch_kind = pick_mismatch_kind(mismatch_kinds)
                mismatch_inputs = direct_entries if direct_entries is not None else None
            payload = {
                **fields,
                "value": None,
                "text": None,
                "unit": None,
                "status": "missing",
                "reason_code": reason,
                "mismatch_kind": mismatch_kind,
                "missing_inputs": ordered_blockers,
                "mismatch_inputs": mismatch_inputs,
            }
            if conflict_kind is not None:
                payload["conflict_kind"] = conflict_kind
            metrics[key] = payload
            if conflict_kind is not None and key not in propagated_missing:
                propagated_missing.append(key)
            return metrics[key]

        values = {state["key"]: state["value"] for state in states}
        value = compute(values) if compute is not None else None
        unit = unit_fn(state_map)
        text = (
            f"{value:.{text_decimals}f}"
            if text_decimals is not None
            else _text(value, unit)
        )
        metrics[key] = {
            **fields,
            "value": float(value),
            "text": text,
            "unit": unit,
            "status": "derived",
            "reason_code": None,
            "mismatch_kind": None,
            "missing_inputs": [],
            "mismatch_inputs": None,
        }
        return metrics[key]

    _add_derived(
        "gross_margin", "Gross margin",
        [_state_from_metric("gross_profit"), _state_from_metric("revenue")],
        inputs=["gross_profit", "revenue"], kind="derived_ratio",
        unit_fn=lambda _states: "fraction",
        compute=lambda values: values["gross_profit"] / values["revenue"],
        zero_denominator_keys=("revenue",),
    )
    _add_derived(
        "operating_margin", "Operating margin",
        [_state_from_metric("operating_income"), _state_from_metric("revenue")],
        inputs=["operating_income", "revenue"], kind="derived_ratio",
        unit_fn=lambda _states: "fraction",
        compute=lambda values: values["operating_income"] / values["revenue"],
        zero_denominator_keys=("revenue",),
    )
    _add_derived(
        "net_margin", "Net margin",
        [_state_from_metric("net_income"), _state_from_metric("revenue")],
        inputs=["net_income", "revenue"], kind="derived_ratio",
        unit_fn=lambda _states: "fraction",
        compute=lambda values: values["net_income"] / values["revenue"],
        zero_denominator_keys=("revenue",),
    )
    _add_derived(
        "liabilities_to_assets", "Liabilities / assets",
        [_state_from_metric("liabilities"), _state_from_metric("assets")],
        inputs=["liabilities", "assets"], kind="derived_ratio",
        unit_fn=lambda _states: "fraction",
        compute=lambda values: values["liabilities"] / values["assets"],
        zero_denominator_keys=("assets",),
    )
    _add_derived(
        "roe", "Return on equity",
        [_state_from_metric("net_income"), _state_from_metric("equity")],
        inputs=["net_income", "equity"], kind="derived_ratio",
        unit_fn=lambda _states: "fraction",
        compute=lambda values: values["net_income"] / values["equity"],
        zero_denominator_keys=("equity",),
    )

    # Total debt and free cash flow are additive combinations, not ratios.
    # WO1 owns total_debt missing-as-zero/inclusion/basis; WO4 adds only the
    # shared unit guard on the components that are present.
    debt_states = [
        _state_from_metric(name)
        for name in ("long_term_debt", "short_term_debt")
        if name in metrics
    ]
    if debt_states:
        _add_derived(
            "total_debt", "Total debt", debt_states,
            inputs=["long_term_debt", "short_term_debt"], kind="derived_sum",
            unit_fn=lambda state_map: next(
                state["parsed"].canonical
                for state in state_map.values()
                if state["present"]
            ),
            compute=lambda values: sum(values.values(), Decimal("0")),
            note="components reported; a missing component is treated as zero only when the other is present",
        )
    _add_derived(
        "free_cash_flow", "Free cash flow",
        [_state_from_metric("operating_cash_flow"), _state_from_metric("capex")],
        inputs=["operating_cash_flow", "capex"], kind="derived_difference",
        unit_fn=lambda state_map: next(
            state["parsed"].canonical
            for state in state_map.values()
            if state["present"]
        ),
        compute=lambda values: values["operating_cash_flow"] - abs(values["capex"]),
        note="capex is normalised to a magnitude before subtraction",
    )

    current_revenue_state = _state_from_metric("revenue")
    prior_facts = _period_facts(facts, "revenue", previous_end) if previous_end else []
    if not prior_facts:
        prior_revenue_state = _absent_state("prior_revenue", "unavailable")
    elif len(prior_facts) > 1:
        prior_revenue_state = _absent_state(
            "prior_revenue", "ambiguous",
            evidence_ids=[fact.evidence_id for fact in prior_facts],
        )
    else:
        prior_revenue_state = _fact_state("prior_revenue", prior_facts[0])
    _add_derived(
        "revenue_growth", "Revenue growth (YoY)",
        [current_revenue_state, prior_revenue_state],
        inputs=["revenue"], kind="derived_growth",
        unit_fn=lambda _states: "fraction",
        compute=lambda values: values["revenue"] / values["prior_revenue"] - Decimal("1"),
        zero_denominator_keys=("prior_revenue",),
        extra={"comparison_period_end": previous_end},
    )

    market_extra = {
        "price_as_of": latest_bar.session_date if latest_bar else None,
        "price_observation_id": latest_bar.observation_id if latest_bar else None,
    }
    market_note = (
        f"current price ({latest_bar.session_date}) applied to the share count reported for "
        f"{reference_end}; mixing dates is explicit, and the price source is "
        f"{_source_status(db, latest_bar.source_id)}"
        if latest_bar is not None else None
    )
    _add_derived(
        "market_cap", "Market capitalisation",
        [_state_from_metric("shares_outstanding"), _price_state()],
        inputs=["shares_outstanding", "price"], kind="derived_market",
        unit_fn=lambda state_map: state_map["price"]["parsed"].canonical,
        compute=lambda values: values["price"] * values["shares_outstanding"],
        expected_map={"price": UnitKind.MONETARY, "shares_outstanding": UnitKind.SHARES},
        compare_kinds=False, compare_currencies=False, compare_scales=False,
        note=market_note, extra=market_extra,
    )
    for key, label, concept in (("pe", "P/E", "net_income"), ("ps", "P/S", "revenue")):
        _add_derived(
            key, label,
            [_state_from_metric("market_cap"), _state_from_metric(concept)],
            inputs=["market_cap", concept], kind="derived_market",
            unit_fn=lambda _states: "ratio",
            compute=(lambda values, c=concept: values["market_cap"] / values[c]),
            positive_denominator_keys=(concept,),
            note=f"trailing {concept.replace('_', ' ')} for FY ending {reference_end}",
            extra=market_extra, text_decimals=3,
        )
    # Yield valuations are the reciprocals of the corresponding multiples. They are
    # computed independently from the same evidence so the relationship can be
    # checked (earnings_yield * pe == 1), not assumed.
    for key, label, concept in (
        ("earnings_yield", "Earnings yield", "net_income"),
        ("fcf_yield", "FCF yield", "free_cash_flow"),
        ("book_to_market", "Book / market", "equity"),
    ):
        yield_note = (
            f"trailing {concept.replace('_', ' ')} for FY ending {reference_end} divided by"
            f" market cap at {latest_bar.session_date}; price source is "
            f"{_source_status(db, latest_bar.source_id)}"
            if latest_bar is not None
            else f"trailing {concept.replace('_', ' ')} for FY ending {reference_end} divided by market cap"
        )
        _add_derived(
            key, label,
            [_state_from_metric(concept), _state_from_metric("market_cap")],
            inputs=[concept, "market_cap"], kind="derived_market",
            unit_fn=lambda _states: "fraction",
            compute=(lambda values, c=concept: values[c] / values["market_cap"]),
            zero_denominator_keys=("market_cap",),
            note=yield_note, extra=market_extra,
        )
    # Enterprise value consumes only the typed resolved total debt. Any missing or
    # invalid input produces a typed missing result that preserves the upstream reason.
    ev_evidence: list[str] = []
    if "market_cap" in metrics:
        ev_evidence.extend(metrics["market_cap"].get("evidence_ids", []))
    if "cash_and_equivalents" in metrics:
        ev_evidence.extend(metrics["cash_and_equivalents"].get("evidence_ids", []))
    total_debt_metric = metrics["total_debt"]
    if total_debt_metric.get("status") == "missing" or total_debt_metric.get("value") is None:
        ev_evidence.extend(total_debt_metric.get("evidence_ids", []))
    cash_metric = metrics.get("cash_and_equivalents")
    market_cap_metric = metrics.get("market_cap")

    def _typed_missing(key: str, label: str, reason: str, missing_inputs: Sequence[dict[str, str]],
                       *, evidence: Sequence[str] = (), support: Sequence[dict[str, Any]] = (),
                       formula: str | None = None, conflict_kind: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "key": key,
            "label": label,
            "status": "missing",
            "value": None,
            "text": None,
            "unit": None,
            "reason_code": reason,
            "evidence_ids": list(dict.fromkeys(str(eid) for eid in evidence)),
            "missing_inputs": missing_inputs,
            "inputs": [],
            "support": list(support),
            "period_end": reference_end,
            "price_as_of": latest_bar.session_date if latest_bar else None,
            "price_observation_id": latest_bar.observation_id if latest_bar else None,
            "kind": "derived_market",
            "formula": formula,
        }
        if conflict_kind is not None:
            payload["conflict_kind"] = conflict_kind
        return payload

    ev_missing_inputs: list[dict[str, str]] = []
    ev_blocker_reasons: list[str] = []
    ev_conflict_kinds: list[str] = []

    def _note_ev_blocker(name: str, metric: dict[str, Any] | None, *, nested: bool = False) -> None:
        if metric is None:
            reason = "unavailable"
            ev_blocker_reasons.append(reason)
            ev_missing_inputs.append({"key": name, "reason_code": reason})
            return
        reason = str(metric.get("reason_code") or "unavailable")
        ev_blocker_reasons.append(reason)
        ev_missing_inputs.append({"key": name, "reason_code": reason})
        if metric.get("conflict_kind"):
            ev_conflict_kinds.append(str(metric["conflict_kind"]))
        if nested and reason == "conflicting":
            for item in metric.get("missing_inputs") or []:
                if not isinstance(item, dict) or not item.get("key"):
                    continue
                if str(item.get("reason_code")) != "conflicting":
                    continue
                nested_key = str(item["key"])
                ev_missing_inputs.append({"key": nested_key, "reason_code": "conflicting"})
                nested_metric = metrics.get(nested_key)
                if isinstance(nested_metric, dict) and nested_metric.get("conflict_kind"):
                    ev_conflict_kinds.append(str(nested_metric["conflict_kind"]))

    if total_debt_metric.get("status") == "missing" or total_debt_metric.get("value") is None:
        td_reason = str(total_debt_metric.get("reason_code") or "unavailable")
        ev_blocker_reasons.append(td_reason)
        ev_missing_inputs.append({"key": "total_debt", "reason_code": td_reason})
        ev_missing_inputs.extend(total_debt_metric.get("missing_inputs") or [])
        if total_debt_metric.get("conflict_kind"):
            ev_conflict_kinds.append(str(total_debt_metric["conflict_kind"]))
    if market_cap_metric is None or market_cap_metric.get("status") == "missing" or market_cap_metric.get("value") is None:
        _note_ev_blocker("market_cap", market_cap_metric, nested=True)
    if cash_metric is None or cash_metric.get("status") == "missing" or cash_metric.get("value") is None:
        _note_ev_blocker("cash_and_equivalents", cash_metric)
    if not ev_blocker_reasons:
        units = [
            str(market_cap_metric.get("unit") or ""),
            str(total_debt_metric.get("unit") or ""),
            str(cash_metric.get("unit") or ""),
        ]
        compatible = all(same_unit_and_scale(units[0], unit) for unit in units[1:])
        if not compatible:
            ev_blocker_reasons.append("unit_mismatch")
            ev_missing_inputs.extend([
                {"key": "total_debt", "reason_code": "unit_mismatch"},
                {"key": "cash_and_equivalents", "reason_code": "unit_mismatch"},
            ])

    if ev_blocker_reasons:
        ev_reason = min(ev_blocker_reasons, key=lambda code: reason_rank.get(code, 9))
        ev_conflict_kind = (
            max(ev_conflict_kinds, key=lambda code: conflict_rank.get(code, 0))
            if ev_conflict_kinds else None
        )
        unique_ev_missing: list[dict[str, str]] = []
        seen_missing: set[tuple[str, str]] = set()
        for item in ev_missing_inputs:
            pair = (str(item.get("key")), str(item.get("reason_code")))
            if pair in seen_missing:
                continue
            seen_missing.add(pair)
            unique_ev_missing.append({"key": pair[0], "reason_code": pair[1]})
        metrics["ev"] = _typed_missing(
            "ev", "Enterprise value", ev_reason, unique_ev_missing or
            [{"key": "total_debt", "reason_code": ev_reason}],
            evidence=ev_evidence,
            support=total_debt_metric.get("support") or [],
            formula=DERIVED_FORMULAS["ev"],
            conflict_kind=ev_conflict_kind,
        )
    else:
        cap_dec = Decimal(str(market_cap_metric["value"]))
        debt_dec = Decimal(str(total_debt_metric["value"]))
        cash_dec = Decimal(str(cash_metric["value"]))
        ev_value = cap_dec + debt_dec - cash_dec
        ev_evidence_ids = list(dict.fromkeys([
            *market_cap_metric.get("evidence_ids", []),
            *total_debt_metric.get("evidence_ids", []),
            *cash_metric.get("evidence_ids", []),
        ]))
        metrics["ev"] = {
            "key": "ev",
            "label": "Enterprise value",
            "status": "derived",
            "value": float(ev_value),
            "text": f"{ev_value:.2f}",
            "unit": market_cap_metric.get("unit"),
            "reason_code": None,
            "kind": "derived_market",
            "formula": DERIVED_FORMULAS["ev"],
            "rule_version": "atlas.derived.enterprise_value.v2",
            "period_end": reference_end,
            "price_as_of": latest_bar.session_date if latest_bar else None,
            "price_observation_id": latest_bar.observation_id if latest_bar else None,
            "evidence_ids": ev_evidence_ids,
            "missing_inputs": [],
            "inputs": [
                {"key": "market_cap", "value": float(cap_dec), "unit": market_cap_metric.get("unit")},
                {"key": "total_debt", "value": float(debt_dec), "unit": total_debt_metric.get("unit"),
                 "basis": total_debt_metric.get("basis")},
                {"key": "cash_and_equivalents", "value": float(cash_dec), "unit": cash_metric.get("unit")},
            ],
            "support": total_debt_metric.get("support") or [],
        }

    ev_metric = metrics["ev"]
    revenue_metric = metrics.get("revenue")
    revenue_value = revenue_metric.get("value") if revenue_metric else None
    current_revenue_conflict = conflict_for("revenue", reference_end) if reference_end else None
    if current_revenue_conflict is not None:
        missing = [{"key": "revenue", "reason_code": "conflicting"}]
        evidence_ids = list(current_revenue_conflict.get("evidence_ids", []))
        conflict_kind = current_revenue_conflict.get("conflict_kind")
        if ev_metric.get("status") == "missing":
            missing.extend(ev_metric.get("missing_inputs") or [])
            evidence_ids.extend(ev_metric.get("evidence_ids", []))
            ev_conflict_kind = ev_metric.get("conflict_kind")
            if ev_conflict_kind and (
                not conflict_kind
                or conflict_rank.get(ev_conflict_kind, 0) > conflict_rank.get(conflict_kind, 0)
            ):
                conflict_kind = ev_conflict_kind
        unique: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in missing:
            pair = (str(item.get("key")), str(item.get("reason_code")))
            if pair in seen:
                continue
            seen.add(pair)
            unique.append({"key": pair[0], "reason_code": pair[1]})
        metrics["ev_revenue"] = _typed_missing(
            "ev_revenue", "EV / revenue", "conflicting", unique,
            evidence=evidence_ids,
            support=ev_metric.get("support") or [],
            formula=DERIVED_FORMULAS["ev_revenue"],
            conflict_kind=conflict_kind,
        )
        if "ev_revenue" not in propagated_missing:
            propagated_missing.append("ev_revenue")
    elif ev_metric.get("status") == "missing":
        reason = str(ev_metric.get("reason_code") or "unavailable")
        missing = [{"key": "ev", "reason_code": reason}, *(ev_metric.get("missing_inputs") or [])]
        unique: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in missing:
            pair = (str(item.get("key")), str(item.get("reason_code")))
            if pair in seen:
                continue
            seen.add(pair)
            unique.append({"key": pair[0], "reason_code": pair[1]})
        metrics["ev_revenue"] = _typed_missing(
            "ev_revenue", "EV / revenue", reason, unique,
            evidence=ev_metric.get("evidence_ids", []),
            support=ev_metric.get("support") or [],
            formula=DERIVED_FORMULAS["ev_revenue"],
            conflict_kind=ev_metric.get("conflict_kind"),
        )
    elif revenue_metric is None or revenue_value is None:
        metrics["ev_revenue"] = _typed_missing(
            "ev_revenue", "EV / revenue", "unavailable",
            [{"key": "revenue", "reason_code": "unavailable"}],
            evidence=ev_metric.get("evidence_ids", []),
            support=ev_metric.get("support") or [],
            formula=DERIVED_FORMULAS["ev_revenue"],
        )
    elif Decimal(str(revenue_value)) == 0:
        metrics["ev_revenue"] = _typed_missing(
            "ev_revenue", "EV / revenue", "inapplicable",
            [{"key": "revenue", "reason_code": "inapplicable"}],
            evidence=[*ev_metric.get("evidence_ids", []), *revenue_metric.get("evidence_ids", [])],
            support=ev_metric.get("support") or [],
            formula=DERIVED_FORMULAS["ev_revenue"],
        )
    else:
        units_ok = same_unit_and_scale(
            str(ev_metric.get("unit") or ""), str(revenue_metric.get("unit") or "")
        )
        if not units_ok:
            metrics["ev_revenue"] = _typed_missing(
                "ev_revenue", "EV / revenue", "unit_mismatch",
                [{"key": "revenue", "reason_code": "unit_mismatch"}],
                evidence=[*ev_metric.get("evidence_ids", []), *revenue_metric.get("evidence_ids", [])],
                support=ev_metric.get("support") or [],
                formula=DERIVED_FORMULAS["ev_revenue"],
            )
        else:
            multiple = Decimal(str(ev_metric["value"])) / Decimal(str(revenue_value))
            metrics["ev_revenue"] = {
                "key": "ev_revenue",
                "label": "EV / revenue",
                "status": "derived",
                "value": float(multiple),
                "text": f"{multiple:.3f}",
                "unit": "ratio",
                "reason_code": None,
                "kind": "derived_market",
                "formula": DERIVED_FORMULAS["ev_revenue"],
                "rule_version": "atlas.derived.ev_revenue.v2",
                "period_end": reference_end,
                "price_as_of": latest_bar.session_date if latest_bar else None,
                "price_observation_id": latest_bar.observation_id if latest_bar else None,
                "evidence_ids": ev_metric.get("evidence_ids", []) + revenue_metric.get("evidence_ids", []),
                "missing_inputs": [],
                "inputs": [
                    {"key": "ev", "value": ev_metric.get("value"), "unit": ev_metric.get("unit")},
                    {"key": "revenue", "value": float(revenue_value), "unit": revenue_metric.get("unit")},
                ],
                "support": ev_metric.get("support") or [],
            }

    # WO1 owns debt/EV results; both mismatch metadata keys are required on every
    # result. Direct entries are rebuilt independently of WO1's empty ``inputs``.
    canonical_mismatch_order = (
        "total_debt", "cash_and_equivalents", "market_cap", "ev", "revenue",
    )

    def _present_metric(key: str) -> bool:
        entry = metrics.get(key)
        return (
            isinstance(entry, dict)
            and entry.get("value") is not None
            and entry.get("status") != "missing"
        )

    def _metadata_entry(key: str, unit: Any) -> dict[str, Any]:
        parsed = parse_strict_unit(unit) if unit is not None else None
        currency = parsed.currency if parsed is not None and parsed.currency else None
        return {"key": key, "unit": unit, "currency": currency}

    def _entry_from_metric(key: str) -> dict[str, Any]:
        entry = metrics.get(key) or {}
        return _metadata_entry(key, entry.get("unit"))

    def _entry_unit_pairs(entry: dict[str, Any]) -> list[tuple[str, Any]]:
        pairs: list[tuple[str, Any]] = []
        for item in entry.get("inputs") or []:
            if not isinstance(item, dict) or item.get("value") is None:
                continue
            key = str(item.get("key") or "input")
            pairs.append((key, parse_strict_unit(item.get("unit"))))
        return pairs

    def _entry_own_kind(entry: dict[str, Any]) -> str | None:
        pairs = _entry_unit_pairs(entry)
        if len(pairs) >= 2:
            return classify_operation(pairs, UnitKind.MONETARY)
        return None

    def _direct_candidates(key: str) -> list[dict[str, Any]]:
        if key == "ev":
            return [
                _entry_from_metric(k)
                for k in ("total_debt", "cash_and_equivalents", "market_cap")
                if _present_metric(k)
            ]
        if key == "ev_revenue":
            return [
                _entry_from_metric(k)
                for k in ("ev", "revenue")
                if _present_metric(k)
            ]
        if key in {"reported_total_debt", "derived_total_debt", "total_debt"}:
            entry = metrics.get(key) or {}
            entries: list[dict[str, Any]] = []
            seen: set[str] = set()
            for item in entry.get("inputs") or []:
                if not isinstance(item, dict) or item.get("value") is None:
                    continue
                input_key = item.get("key")
                if not input_key or str(input_key) in seen:
                    continue
                seen.add(str(input_key))
                entries.append(_metadata_entry(str(input_key), item.get("unit")))
            if entries:
                return entries
            if key == "reported_total_debt":
                return []
            return [
                _entry_from_metric(k)
                for k in ("long_term_debt", "short_term_debt")
                if _present_metric(k)
            ]
        return []

    def _ordered_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        indexed = list(enumerate(entries))
        indexed.sort(
            key=lambda pair: (
                canonical_mismatch_order.index(pair[1]["key"])
                if pair[1]["key"] in canonical_mismatch_order
                else len(canonical_mismatch_order),
                pair[0],
            )
        )
        return [entry for _, entry in indexed]

    def _inherited_kinds(key: str) -> list[str | None]:
        kinds: list[str | None] = []
        visited: set[str] = set()

        def visit(upstream_key: str) -> None:
            if upstream_key in visited:
                return
            visited.add(upstream_key)
            upstream = metrics.get(upstream_key)
            if not isinstance(upstream, dict):
                return
            if upstream.get("reason_code") == "unit_mismatch":
                kind = upstream.get("mismatch_kind") or _entry_own_kind(upstream)
                if kind:
                    kinds.append(kind)
            for item in upstream.get("missing_inputs") or []:
                if isinstance(item, dict) and item.get("key"):
                    nested = str(item["key"])
                    if nested != upstream_key:
                        visit(nested)

        entry = metrics.get(key) or {}
        for item in entry.get("missing_inputs") or []:
            if isinstance(item, dict) and item.get("key"):
                visit(str(item["key"]))
        return kinds

    for key in (
        "reported_total_debt", "derived_total_debt", "total_debt", "ev", "ev_revenue",
    ):
        entry = metrics.get(key)
        if not isinstance(entry, dict):
            continue
        if entry.get("reason_code") != "unit_mismatch":
            entry["mismatch_kind"] = None
            entry["mismatch_inputs"] = None
            continue
        direct_entries = _direct_candidates(key)
        direct_kind = None
        if len(direct_entries) >= 2:
            direct_kind = classify_operation(
                [(item["key"], parse_strict_unit(item["unit"])) for item in direct_entries],
                UnitKind.MONETARY,
            )
        inherited = _inherited_kinds(key)
        kind = pick_mismatch_kind([direct_kind, *inherited])
        if kind is None:
            kind = _entry_own_kind(entry)
        entry["mismatch_kind"] = kind
        entry["mismatch_inputs"] = (
            _ordered_entries(direct_entries) if direct_kind is not None else None
        )

    missing_keys = [
        key
        for key in ("revenue", "net_income", "gross_profit", "operating_income", "assets", "liabilities", "equity")
        if key not in metrics or metrics[key].get("status") == "missing"
    ]
    for key in (
        "gross_margin", "operating_margin", "net_margin", "liabilities_to_assets", "roe",
        "free_cash_flow", "revenue_growth", "market_cap", "pe", "ps", "earnings_yield",
        "fcf_yield", "book_to_market", "ev_revenue", "total_debt", "ev",
    ):
        entry = metrics.get(key)
        if entry is not None and (entry.get("status") == "missing" or entry.get("value") is None):
            if (
                key == "revenue_growth"
                and entry.get("reason_code") == "unavailable"
                and entry.get("conflict_kind") is None
            ):
                continue
            if key not in missing_keys:
                missing_keys.append(key)
    for key, entry in metrics.items():
        if (
            entry.get("kind") == "source_observation"
            and entry.get("status") == "missing"
            and entry.get("reason_code") == "ambiguous"
            and key not in missing_keys
        ):
            missing_keys.append(key)
    for key in propagated_missing:
        if key not in missing_keys:
            missing_keys.append(key)
    for item in contradictions:
        concept = item.get("concept")
        if concept and concept not in missing_keys and conflict_for(concept, reference_end) is not None:
            missing_keys.append(concept)
    for key, entry in metrics.items():
        if entry.get("status") != "missing":
            continue
        if entry.get("reason_code") == "conflicting" or entry.get("conflict_kind") is not None:
            if key not in missing_keys:
                missing_keys.append(key)

    return {
        "issuer": {"issuer_id": issuer["issuer_id"], "legal_name": issuer["legal_name"]},
        "as_of": instant,
        "mode": resolved_mode,
        "policy": SELECTION_POLICY,
        "period_end": reference_end,
        "comparison_period_end": previous_end,
        "price_as_of": latest_bar.session_date if latest_bar else None,
        "price": float(latest_bar.close) if latest_bar else None,
        "price_source": _source_status(db, latest_bar.source_id) if latest_bar else None,
        "price_observation_id": latest_bar.observation_id if latest_bar else None,
        "price_source_selection": (price_selection.to_legacy() if price_selection else None),
        "market_basis": market_basis,
        "market_cutoff": market_cutoff,
        "completeness": result.completeness,
        "metrics": metrics,
        "contradictions": contradictions,
        "supersessions": supersessions,
        "missing": missing_keys,
        "notes": [
            "ratios are computed at read time and are not stored as evidence",
            "a derived metric whose inputs are missing or mismatched is returned as typed missing rather than estimated",
            *(
                [
                    f"point-in-time run: the price must be dated on or before {market_cutoff}. "
                    "Atlas cannot prove the vendor revision available on that date matched the one "
                    "stored now; revision history is preserved, vendor vintage is not."
                ]
                if market_basis == "point_in_time"
                else []
            ),
        ],
        "schema": TERMINAL_SCHEMA,
    }


# Functions kept on the base module (for example peers) resolve issuer_metrics through
# their defining module globals; point those at the guarded implementation.
_base._period_facts = _period_facts
_base.issuer_metrics = issuer_metrics
