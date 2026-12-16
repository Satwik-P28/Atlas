"""Evidence-covered total-debt resolution (ATL-FIX-003).

Total debt is not one XBRL element and it is not the unconditional sum of every
debt-like tag. The resolver below establishes the meaning of each candidate before any
number is added:

* ``LongTermDebt`` includes current maturities; ``LongTermDebtCurrent`` is already part
  of it and is never added a second time.
* ``LongTermDebtNoncurrent`` and ``LongTermDebtCurrent`` are a non-overlapping split and
  may be added only when both are explicitly reported.
* ``CommercialPaper`` and other short-term borrowings are included once. A reported
  ``ShortTermBorrowings`` may already include commercial paper, so a non-zero overlap
  that cannot be resolved refuses.
* Lease liabilities are excluded from the documented borrowings-only scope. Lease
  amounts are preserved as excluded evidence. A reported aggregate that includes leases,
  or an ambiguous lease-only footprint, refuses rather than being silently re-used.
* A missing component is never treated as zero. An explicitly reported zero is included
  as a zero-valued component with its evidence.
* A directly reported total-debt aggregate is accepted only when its declared scope is
  the requested scope and it does not conflict with an independently derivable total.
* Components must share period, unit/currency, and source accession (when present).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Sequence

from .errors import MissingDataError

DEBT_RULE_ID = "atlas.derived.total_debt.v1"
DEBT_SCOPE = "gross_borrowings_excluding_lease_liabilities"
DEBT_SCOPE_DESCRIPTION = (
    "Consolidated gross borrowings: long-term borrowings (including current maturities) "
    "plus short-term borrowings; excludes operating and finance/capital lease liabilities."
)

#: Concepts that describe a debt role. One XBRL element maps to one concept so the
#: evidence kernel cannot collapse overlapping elements into one value.
ROLE_BY_CONCEPT: dict[str, str] = {
    "reported_total_debt": "reported_total_debt",
    "long_term_debt_total": "long_term_debt_including_current",
    "long_term_debt": "long_term_debt_noncurrent",
    "long_term_debt_current": "current_maturities",
    "short_term_borrowings": "short_term_borrowings_aggregate",
    "other_short_term_borrowings": "other_short_term_borrowings",
    "commercial_paper": "commercial_paper",
    "debt_including_capital_leases": "aggregate_including_leases",
    "finance_lease_liability": "finance_lease_liability",
    "capital_lease_obligation": "capital_lease_obligation",
    "operating_lease_liability": "operating_lease_liability",
}
DEBT_CONCEPT_KEYS: tuple[str, ...] = tuple(ROLE_BY_CONCEPT)

#: Existing refusal vocabulary from ``atlas.research.financial_answers``. Debt reuses
#: these codes and meanings instead of inventing a parallel taxonomy.
DEBT_REFUSAL_CODES = frozenset(
    {
        "missing_input",
        "period_mismatch",
        "unit_mismatch",
        "definitional_ambiguity",
        "scope_mismatch",
        "vintage_conflict",
        "incompatible_operands",
    }
)

DEBT_POLICIES: dict[str, str] = {
    "short_term_borrowings": (
        "Included once. Commercial paper and other short-term borrowings are separate "
        "components when reported separately; a reported ShortTermBorrowings aggregate is "
        "used instead, and a non-zero commercial-paper/other-borrowing balance alongside it "
        "refuses because the overlap cannot be established."
    ),
    "current_maturities": (
        "Included only when a reported aggregate that already contains current maturities "
        "is not used. LongTermDebt already includes current maturities, so "
        "LongTermDebtCurrent is excluded whenever the aggregate is used; it is added only "
        "with LongTermDebtNoncurrent when the noncurrent aggregate is absent."
    ),
    "long_term_borrowings": (
        "Included once using either the reported LongTermDebt aggregate (which includes "
        "current maturities) or the explicit non-overlapping LongTermDebtNoncurrent plus "
        "LongTermDebtCurrent split. A missing member of the split is missing evidence, "
        "not zero."
    ),
    "lease_liabilities": (
        "Operating, finance and legacy capital lease liabilities are excluded from the "
        "documented gross-borrowings scope and preserved as excluded evidence. A directly "
        "reported aggregate that includes capital/finance leases does not match the "
        "requested scope; if a separate lease balance leaves overlap unresolved, the "
        "resolver refuses with definitional_ambiguity."
    ),
    "directly_reported_aggregate": (
        "A reported combined total-debt aggregate is accepted only when its declared scope "
        "matches gross borrowings excluding lease liabilities, with no conflicting "
        "component-derived total. No component breakdown is required when the scope matches."
    ),
    "missing_or_zero": (
        "A missing component refuses with missing_input. An explicitly reported zero is a "
        "verified zero component and is included with its evidence id."
    ),
}

_ROLE_RATIONALE: dict[str, str] = {
    "reported_total_debt": (
        "Directly reported combined long-term and short-term debt; declared scope matches "
        "gross borrowings excluding lease liabilities, so no component breakdown is needed."
    ),
    "long_term_debt_including_current": (
        "Reported LongTermDebt includes current maturities; added once as long-term "
        "borrowings. Separate current-maturity or noncurrent facts are not added again."
    ),
    "long_term_debt_noncurrent": (
        "Reported LongTermDebtNoncurrent excludes current maturities; combined with the "
        "explicitly reported current maturities of long-term debt."
    ),
    "current_maturities": (
        "Reported current maturities of long-term debt; added only to the noncurrent "
        "component split, never to LongTermDebt that already includes it."
    ),
    "short_term_borrowings_aggregate": (
        "Reported ShortTermBorrowings aggregate for short-term borrowings; added once."
    ),
    "other_short_term_borrowings": (
        "Reported other short-term borrowings; non-overlapping short-term borrowing "
        "component added once."
    ),
    "commercial_paper": (
        "Reported commercial paper; short-term borrowing component added once (a reported "
        "zero is a verified zero component)."
    ),
}


def _field(fact: Any, name: str, default: Any = None) -> Any:
    if isinstance(fact, Mapping):
        return fact.get(name, default)
    return getattr(fact, name, default)


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not parsed.is_finite():
        return None
    return parsed


def _exact(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _fact_payload(
    fact: Any,
    *,
    role: str,
    included: bool,
    unit: str,
    rationale: str,
    reason_code: str | None = None,
) -> dict[str, Any]:
    value = _decimal(_field(fact, "value"))
    assert value is not None
    payload: dict[str, Any] = {
        "concept": str(_field(fact, "concept")),
        "source_concept": str(_field(fact, "source_concept") or _field(fact, "concept")),
        "value": _exact(value),
        "value_exact": _exact(value),
        "unit": unit,
        "currency": str(_field(fact, "currency") or unit),
        "scale": 0,
        "period_end": _field(fact, "period_end"),
        "fiscal_year": _field(fact, "fiscal_year"),
        "evidence_id": str(_field(fact, "evidence_id") or ""),
        "accession_number": _field(fact, "accession_number"),
        "form_type": _field(fact, "form_type"),
        "availability_time": _field(fact, "availability_time"),
        "availability_precision": _field(fact, "availability_precision"),
        "quality": _field(fact, "quality"),
        "aggregation_role": role,
        "included": included,
        "policy": DEBT_POLICIES.get(role, DEBT_POLICIES.get("missing_or_zero")),
        "rationale": rationale,
    }
    for field_name in ("raw_doc_id", "document_id", "source_document_id"):
        identity = _field(fact, field_name)
        if identity not in (None, ""):
            payload[field_name] = str(identity)
    if reason_code:
        payload["reason_code"] = reason_code
    return payload


def _refusal(
    code: str,
    reason: str,
    *,
    period_end: str | None,
    unit: str = "USD",
    context: Mapping[str, Any] | None = None,
    excluded: Sequence[Mapping[str, Any]] = (),
    contradictions: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    assert code in DEBT_REFUSAL_CODES, code
    return {
        "schema": "atlas.debt_resolution.v1",
        "metric": "total_debt",
        "status": "refused",
        "value": None,
        "value_exact": None,
        "unit": unit,
        "period_end": period_end,
        "scope": DEBT_SCOPE,
        "scope_description": DEBT_SCOPE_DESCRIPTION,
        "rule_id": DEBT_RULE_ID,
        "components": [],
        "excluded": list(excluded),
        "aggregation": None,
        "contradictions": [dict(item) for item in contradictions],
        "refusal": {
            "code": code,
            "reason": reason,
            "context": dict(context or {}),
        },
        "evidence_ids": [],
        "limitations": [
            "Atlas does not guess missing, overlapping or unit-incompatible debt components."
        ],
    }


def _resolved(
    *,
    period_end: str,
    unit: str,
    components: list[dict[str, Any]],
    excluded: list[dict[str, Any]],
    rationale: str,
    total: Decimal,
) -> dict[str, Any]:
    evidence_ids = [component["evidence_id"] for component in components if component["evidence_id"]]
    return {
        "schema": "atlas.debt_resolution.v1",
        "metric": "total_debt",
        "status": "resolved",
        "value": float(total),
        "value_exact": _exact(total),
        "unit": unit,
        "period_end": period_end,
        "scope": DEBT_SCOPE,
        "scope_description": DEBT_SCOPE_DESCRIPTION,
        "rule_id": DEBT_RULE_ID,
        "components": components,
        "excluded": excluded,
        "contradictions": [],
        "aggregation": {
            "rule_id": DEBT_RULE_ID,
            "formula": "sum(included debt components; current maturities counted once; lease liabilities excluded)",
            "rationale": rationale,
            "scope": DEBT_SCOPE,
            "scope_description": DEBT_SCOPE_DESCRIPTION,
            "policies": dict(DEBT_POLICIES),
            "included_components": components,
            "excluded_components": excluded,
        },
        "refusal": None,
        "evidence_ids": evidence_ids,
        "limitations": [
            "Total debt is a defined gross-borrowings scope, not a legal or tax measure of indebtedness.",
            "Lease liabilities are excluded from this scope and preserved as excluded evidence.",
        ],
    }


def refusal_error(resolution: Mapping[str, Any], **context: Any) -> MissingDataError:
    """Return a MissingDataError carrying the debt refusal code as its machine code."""
    refusal = resolution.get("refusal") or {}
    code = str(refusal.get("code") or "missing_input")
    error = MissingDataError(
        f"total debt coverage is unresolved ({code}): {refusal.get('reason') or 'no reason recorded'}",
        refusal_code=code,
        debt=dict(resolution),
        **context,
    )
    error.code = code
    return error


@dataclass(slots=True)
class _Candidate:
    fact: Any
    role: str
    concept: str
    value: Decimal
    unit: str
    period_end: str
    evidence_id: str
    accession: str | None
    availability: str | None

    def ordering_key(self) -> tuple[str, str, str]:
        return (str(self.period_end or ""), str(self.availability or ""), self.evidence_id)


def _normalise_facts(facts: Iterable[Any]) -> list[Any]:
    return [fact for fact in facts if _field(fact, "concept") in ROLE_BY_CONCEPT]


def _unit_for(fact: Any) -> str:
    unit = _field(fact, "unit")
    if unit is None:
        currency = _field(fact, "currency")
        unit = currency
    return str(unit or "").strip()


def resolve_total_debt(
    facts: Iterable[Any],
    *,
    period_end: str | None = None,
    contradictions: Iterable[Mapping[str, Any]] | None = None,
    accession: str | None = None,
) -> dict[str, Any]:
    """Resolve total debt for one instant from selected evidence facts.

    ``facts`` may be ``SelectedFact`` objects or mappings with the same field names.
    The resolver never substitutes a missing component with zero. An explicit
    ``accession`` restricts resolution to that filing vintage; without it, the latest
    applicable complete vintage decides and a contradiction in that vintage refuses
    instead of falling back to an older consistent filing.
    """
    relevant = _normalise_facts(facts)
    if accession is not None:
        relevant = [
            fact
            for fact in relevant
            if str(_field(fact, "accession_number") or "") == str(accession)
        ]
        if not relevant:
            return _refusal(
                "missing_input",
                "no debt evidence is available for the requested filing accession",
                period_end=period_end,
                context={
                    "metric": "total_debt",
                    "scope": DEBT_SCOPE,
                    "requested_accession": str(accession),
                },
            )
    if not relevant:
        return _refusal(
            "missing_input",
            "no debt evidence is available for the requested scope",
            period_end=period_end,
            context={"metric": "total_debt", "scope": DEBT_SCOPE},
        )

    # Choose the requested instant, or the latest annual instant present in the evidence.
    available_ends = sorted({str(_field(f, "period_end")) for f in relevant if _field(f, "period_end")}, reverse=True)
    target = period_end
    if target is None:
        fy_ends = [
            str(_field(f, "period_end"))
            for f in relevant
            if _field(f, "period_end")
            and (
                str(_field(f, "fiscal_period") or "").upper() == "FY"
                or str(_field(f, "form_type") or "").upper().startswith("10-K")
            )
        ]
        target = max(fy_ends) if fy_ends else (available_ends[0] if available_ends else None)
    if target is None:
        return _refusal(
            "period_mismatch",
            "debt evidence has no explicit reporting period",
            period_end=None,
            context={"metric": "total_debt"},
        )
    target = str(target)
    at_target = [f for f in relevant if str(_field(f, "period_end") or "") == target]

    # A debt component that exists only for another period is a period mismatch, not a
    # missing component to be filled with zero.
    if not at_target:
        if available_ends and target not in available_ends:
            return _refusal(
                "period_mismatch",
                "no debt evidence exists at the requested period",
                period_end=target,
                context={"expected_period": target, "available_periods": available_ends},
            )
        return _refusal(
            "missing_input",
            "no debt evidence is available at the requested period",
            period_end=target,
            context={"expected_period": target},
        )

    # Contradictions reported by the kernel for this debt period are never arbitrated.
    for contradiction in contradictions or ():
        concept = str(contradiction.get("concept") or "")
        c_period = contradiction.get("period_end")
        if concept in ROLE_BY_CONCEPT and (not c_period or str(c_period) == target):
            return _refusal(
                "vintage_conflict",
                "conflicting debt values were reported for the same period and availability",
                period_end=target,
                context={
                    "concept": concept,
                    "period_end": target,
                    "values": list(contradiction.get("values") or []),
                    "evidence_ids": list(contradiction.get("evidence_ids") or []),
                },
            )

    # Validate instant shape, quality and units across the period's candidates.
    facts_at_period: list[Any] = []
    for fact in at_target:
        concept = str(_field(fact, "concept"))
        if _field(fact, "period_start") not in (None, ""):
            return _refusal(
                "period_mismatch",
                "debt component is a duration fact, not an instant fact",
                period_end=target,
                context={"concept": concept, "period_start": _field(fact, "period_start"),
                         "period_end": target},
            )
        if _decimal(_field(fact, "value")) is None:
            return _refusal(
                "missing_input",
                "debt component has no numeric value",
                period_end=target,
                context={"concept": concept, "evidence_id": _field(fact, "evidence_id")},
            )
        quality = str(_field(fact, "quality") or "").lower()
        flags = [str(flag) for flag in (_field(fact, "quality_flags", []) or [])]
        if quality in {"suspect", "quarantined"} or "contradictory_evidence" in flags:
            return _refusal(
                "vintage_conflict",
                "debt component is flagged as conflicting or low-quality evidence",
                period_end=target,
                context={
                    "concept": concept,
                    "evidence_id": _field(fact, "evidence_id"),
                    "quality": quality,
                    "flags": flags,
                },
            )
        # Unit, currency and scale are independent facts. A present unit must never
        # mask a conflicting currency or an unsupported scale.
        fact_unit = _unit_for(fact)
        fact_currency = _field(fact, "currency")
        if fact_currency not in (None, ""):
            currency_text = str(fact_currency).strip()
            if currency_text.upper() != fact_unit.upper():
                return _refusal(
                    "unit_mismatch",
                    "debt component unit and currency disagree",
                    period_end=target,
                    context={
                        "concept": concept,
                        "evidence_id": _field(fact, "evidence_id"),
                        "reason": "unit_currency_mismatch",
                        "unit": fact_unit,
                        "currency": currency_text,
                    },
                )
        fact_scale = _field(fact, "scale", None)
        if fact_scale is not None:
            scale_value = _decimal(fact_scale)
            if scale_value is None or scale_value != 0:
                return _refusal(
                    "unit_mismatch",
                    "debt component scale is not the supported whole-unit scale",
                    period_end=target,
                    context={
                        "concept": concept,
                        "evidence_id": _field(fact, "evidence_id"),
                        "reason": "unsupported_scale",
                        "scale": fact_scale,
                        "supported_scales": [0],
                    },
                )
        facts_at_period.append(fact)

    # Period mismatch when a concept present in another period is missing here is
    # diagnosed below for required roles; detect mixed units at this period first.
    units = sorted({_unit_for(f) for f in facts_at_period})
    if len(units) != 1 or units[0] in {"", "None"}:
        return _refusal(
            "unit_mismatch",
            "debt components must share one monetary unit",
            period_end=target,
            context={"units": units, "scope": DEBT_SCOPE},
        )
    unit = units[0]
    if unit != "USD":
        return _refusal(
            "unit_mismatch",
            "total debt in this Atlas scope must be reported in USD",
            period_end=target,
            unit=unit,
            context={"unit": unit, "supported_units": ["USD"]},
        )

    # A filing vintage is one accession. When several vintages report the same period
    # (for example a later comparative filing repeating prior-year figures), resolve each
    # vintage separately and use the latest available vintage that supports a complete,
    # comparable, non-overlapping set. A vintage that cannot justify its components is
    # never mixed with another vintage.
    accessions = sorted(
        {
            str(_field(f, "accession_number"))
            for f in facts_at_period
            if _field(f, "accession_number")
        }
    )
    if len(accessions) > 1 and all(_field(f, "accession_number") for f in facts_at_period):
        other_periods = [
            f for f in relevant if str(_field(f, "period_end") or "") != target
        ]
        vintage_records: list[dict[str, Any]] = []
        for vintage_accession in accessions:
            group = [
                f
                for f in facts_at_period
                if str(_field(f, "accession_number")) == vintage_accession
            ]
            resolution = resolve_total_debt(
                group + other_periods,
                period_end=target,
                contradictions=contradictions,
            )
            refusal = resolution.get("refusal") or {}
            refusal_code = refusal.get("code") if resolution["status"] == "refused" else None
            refusal_context = refusal.get("context") or {}
            # A vintage with a missing required component is incomplete and cannot
            # displace a complete vintage. A complete vintage that refuses (for example
            # because an aggregate contradicts its complete split) is applicable evidence
            # and must not be silently superseded by an older consistent filing.
            incomplete = resolution["status"] == "refused" and (
                refusal_code == "missing_input"
                or (
                    refusal_code == "period_mismatch"
                    and bool(refusal_context.get("missing_role"))
                )
            )
            vintage_records.append(
                {
                    "accession_number": vintage_accession,
                    "latest_availability": max(
                        str(_field(f, "availability_time") or "") for f in group
                    ),
                    "refusal_code": refusal_code,
                    "missing_role": refusal_context.get("missing_role"),
                    "reason": refusal.get("reason"),
                    "complete": not incomplete,
                    "resolution": resolution,
                }
            )

        def vintage_summary() -> list[dict[str, Any]]:
            return [
                {
                    "accession_number": item["accession_number"],
                    "latest_availability": item["latest_availability"],
                    "refusal_code": item["refusal_code"],
                    "reason": item["reason"],
                    "complete": item["complete"],
                }
                for item in sorted(
                    vintage_records,
                    key=lambda entry: (entry["latest_availability"], entry["accession_number"]),
                )
            ]

        complete_vintages = [item for item in vintage_records if item["complete"]]
        if complete_vintages:
            complete_vintages.sort(
                key=lambda item: (item["latest_availability"], item["accession_number"])
            )
            latest_complete = complete_vintages[-1]
            resolution = latest_complete["resolution"]
            if resolution["status"] == "resolved":
                return resolution
            payload = dict(resolution)
            refusal = dict(payload.get("refusal") or {})
            context = dict(refusal.get("context") or {})
            context["accessions"] = accessions
            context["selected_vintage"] = {
                "accession_number": latest_complete["accession_number"],
                "latest_availability": latest_complete["latest_availability"],
                "refusal_code": latest_complete["refusal_code"],
            }
            context["vintages"] = vintage_summary()
            refusal["context"] = context
            payload["refusal"] = refusal
            return payload

        vintage_refusals = [
            item for item in vintage_records if item["resolution"]["status"] == "refused"
        ]
        if vintage_refusals:
            codes = {item["refusal_code"] for item in vintage_refusals}
            missing_roles = {item["missing_role"] for item in vintage_refusals}
            if len(codes) == 1 and len(missing_roles) == 1:
                latest = max(
                    vintage_refusals,
                    key=lambda item: (item["latest_availability"], item["accession_number"]),
                )
                payload = dict(latest["resolution"])
                refusal = dict(payload.get("refusal") or {})
                context = dict(refusal.get("context") or {})
                context["accessions"] = accessions
                context["vintages"] = vintage_summary()
                refusal["context"] = context
                payload["refusal"] = refusal
                return payload
        return _refusal(
            "incompatible_operands",
            "no single filing vintage supports a complete, comparable, non-overlapping "
            "total-debt set",
            period_end=target,
            context={
                "accessions": accessions,
                "vintages": vintage_summary(),
            },
        )

    # Deduplicate same-concept facts and refuse distinct values for one role.
    grouped: dict[str, list[Any]] = {}
    for fact in facts_at_period:
        grouped.setdefault(str(_field(fact, "concept")), []).append(fact)
    by_role: dict[str, list[_Candidate]] = {}
    for concept, group in grouped.items():
        values = {_decimal(_field(f, "value")) for f in group}
        if len(values) > 1:
            return _refusal(
                "vintage_conflict",
                "conflicting values were reported for one debt component at the same period",
                period_end=target,
                context={
                    "concept": concept,
                    "values": sorted(_exact(v) for v in values if v is not None),
                    "evidence_ids": sorted(str(_field(f, "evidence_id") or "") for f in group),
                },
            )
        value = next(iter(values))
        assert value is not None
        chosen = sorted(
            group,
            key=lambda f: (
                str(_field(f, "availability_time") or ""),
                str(_field(f, "evidence_id") or ""),
            ),
        )[0]
        role = ROLE_BY_CONCEPT[concept]
        candidate = _Candidate(
            fact=chosen,
            role=role,
            concept=concept,
            value=value,
            unit=_unit_for(chosen),
            period_end=target,
            evidence_id=str(_field(chosen, "evidence_id") or ""),
            accession=(str(_field(chosen, "accession_number")) if _field(chosen, "accession_number") else None),
            availability=(str(_field(chosen, "availability_time")) if _field(chosen, "availability_time") else None),
        )
        by_role.setdefault(role, []).append(candidate)

    def role_facts(role: str) -> list[_Candidate]:
        return by_role.get(role, [])

    def first(role: str) -> _Candidate | None:
        values = role_facts(role)
        return values[0] if values else None

    def payload(candidate: _Candidate, *, included: bool, reason_code: str | None = None,
                rationale: str | None = None) -> dict[str, Any]:
        return _fact_payload(
            candidate.fact,
            role=candidate.role,
            included=included,
            unit=unit,
            rationale=rationale or _ROLE_RATIONALE.get(candidate.role, DEBT_POLICIES["missing_or_zero"]),
            reason_code=reason_code,
        )

    direct_total = first("reported_total_debt")
    lease_included = role_facts("aggregate_including_leases")
    lt_total = first("long_term_debt_including_current")
    lt_noncurrent = first("long_term_debt_noncurrent")
    current = first("current_maturities")
    st_total = first("short_term_borrowings_aggregate")
    st_other = role_facts("other_short_term_borrowings")
    cp = role_facts("commercial_paper")
    finance_lease = role_facts("finance_lease_liability")
    capital_lease = role_facts("capital_lease_obligation")
    operating_lease = role_facts("operating_lease_liability")

    borrowings_present = bool(
        direct_total or lt_total or lt_noncurrent or current or st_total or st_other or cp
    )

    excluded: list[dict[str, Any]] = []
    for fact in finance_lease + capital_lease + operating_lease:
        excluded.append(
            payload(
                fact,
                included=False,
                reason_code="lease_liabilities_excluded_from_total_debt_scope",
                rationale=(
                    "Lease liability is excluded from the documented gross-borrowings scope "
                    "and preserved as excluded evidence."
                ),
            )
        )

    if not borrowings_present:
        if lease_included and (finance_lease or capital_lease or operating_lease):
            return _refusal(
                "definitional_ambiguity",
                "lease-liability coverage is ambiguous: a reported debt aggregate includes "
                "lease obligations and separate lease amounts are also reported, but no "
                "borrowing-only components establish non-overlap",
                period_end=target,
                context={
                    "scope": DEBT_SCOPE,
                    "aggregate_concepts": [item.concept for item in lease_included],
                    "lease_concepts": [
                        item.concept for item in (finance_lease + capital_lease + operating_lease)
                    ],
                },
                excluded=excluded,
            )
        if lease_included:
            return _refusal(
                "scope_mismatch",
                "the only reported aggregate includes capital/finance lease obligations; "
                "the requested total-debt scope excludes lease liabilities",
                period_end=target,
                context={"scope": DEBT_SCOPE,
                         "aggregate_concepts": [item.concept for item in lease_included]},
                excluded=excluded,
            )
        if finance_lease or capital_lease or operating_lease:
            return _refusal(
                "definitional_ambiguity",
                "lease-liability coverage is ambiguous: only lease liabilities are evidenced "
                "and no borrowing aggregate or component establishes total debt",
                period_end=target,
                context={"scope": DEBT_SCOPE,
                         "lease_concepts": [
                             item.concept for item in (finance_lease + capital_lease + operating_lease)
                         ]},
                excluded=excluded,
            )
        return _refusal(
            "missing_input",
            "no borrowings evidence is available at the requested period",
            period_end=target,
            context={"scope": DEBT_SCOPE},
            excluded=excluded,
        )

    # Lease-included aggregates are never silently mixed into the borrowings-only scope.
    for fact in lease_included:
        excluded.append(
            payload(
                fact,
                included=False,
                reason_code="scope_mismatch_lease_included_aggregate",
                rationale=(
                    "Reported aggregate includes capital/finance lease obligations and does "
                    "not match the borrowings-only total-debt scope."
                ),
            )
        )

    # Period mismatch diagnosis for a required role that exists only in another period.
    def other_periods_for(role: str, concept_filter: set[str] | None = None) -> list[str]:
        concepts = concept_filter or {
            concept for concept, mapped in ROLE_BY_CONCEPT.items() if mapped == role
        }
        return sorted(
            {
                str(_field(f, "period_end"))
                for f in relevant
                if str(_field(f, "concept")) in concepts
                and _field(f, "period_end")
                and str(_field(f, "period_end")) != target
            }
        )

    def missing_component(
        reason: str,
        *,
        role: str,
        context: dict[str, Any] | None = None,
        concept_filter: set[str] | None = None,
    ) -> dict[str, Any]:
        other_periods = other_periods_for(role, concept_filter)
        # If the required role exists in another period, report the period mismatch rather
        # than a silent zero/missing allowance.
        if other_periods:
            return _refusal(
                "period_mismatch",
                reason,
                period_end=target,
                context={
                    "missing_role": role,
                    "expected_period": target,
                    "available_periods": other_periods,
                    **(context or {}),
                },
                excluded=excluded,
            )
        return _refusal(
            "missing_input",
            reason,
            period_end=target,
            context={"missing_role": role, **(context or {})},
            excluded=excluded,
        )

    def short_term_parts(*, for_conflict: bool = False) -> tuple[list[_Candidate], list[dict[str, Any]]] | dict[str, Any]:
        included: list[_Candidate] = []
        skipped: list[dict[str, Any]] = []
        if st_total is not None:
            for fact in st_other + cp:
                if fact.value != 0:
                    return _refusal(
                        "definitional_ambiguity",
                        "short-term borrowings cover overlapping reported aggregates; "
                        "non-overlap cannot be established",
                        period_end=target,
                        context={
                            "short_term_borrowings": _exact(st_total.value),
                            "other_components": [
                                {
                                    "concept": item.concept,
                                    "source_concept": _field(item.fact, "source_concept"),
                                    "value": _exact(item.value),
                                }
                                for item in st_other + cp
                            ],
                        },
                        excluded=excluded,
                    )
                skipped.append(
                    payload(
                        fact,
                        included=False,
                        reason_code="included_in_short_term_borrowings_aggregate",
                        rationale=(
                            "Reported ShortTermBorrowings aggregate is used; this zero component "
                            "is not added again."
                        ),
                    )
                )
            included.append(st_total)
        else:
            included.extend(st_other)
            included.extend(cp)
            if not included:
                return missing_component(
                    "short-term borrowings are not reported at the requested period; a missing "
                    "component is not assumed to be zero",
                    role="short_term_borrowings",
                    concept_filter={
                        "short_term_borrowings",
                        "other_short_term_borrowings",
                        "commercial_paper",
                    },
                )
        return included, skipped

    def long_term_parts() -> tuple[list[_Candidate], list[dict[str, Any]]] | dict[str, Any]:
        included: list[_Candidate] = []
        skipped: list[dict[str, Any]] = []
        if lt_total is not None:
            included.append(lt_total)
            for fact in [lt_noncurrent, current]:
                if fact is None:
                    continue
                skipped.append(
                    payload(
                        fact,
                        included=False,
                        reason_code="already_included_in_reported_long_term_debt",
                        rationale=(
                            "Reported LongTermDebt includes current maturities; this component "
                            "overlaps the aggregate and is excluded to prevent double counting."
                        ),
                    )
                )
            return included, skipped
        if lt_noncurrent is not None and current is not None:
            included.extend([lt_noncurrent, current])
            return included, skipped
        if lt_noncurrent is not None and current is None:
            return missing_component(
                "current maturities of long-term debt are not reported at the requested "
                "period; a missing component is not assumed to be zero",
                role="current_maturities",
                concept_filter={"long_term_debt_current"},
            )
        if current is not None and lt_noncurrent is None:
            return missing_component(
                "long-term debt excluding current maturities is not reported and no "
                "LongTermDebt aggregate is available",
                role="long_term_borrowings",
                concept_filter={"long_term_debt", "long_term_debt_total"},
            )
        return missing_component(
            "long-term borrowings are not reported at the requested period",
            role="long_term_borrowings",
            concept_filter={"long_term_debt", "long_term_debt_total"},
        )

    def component_total(parts: list[_Candidate]) -> Decimal:
        return sum((item.value for item in parts), Decimal("0"))

    def source_identity(candidate: _Candidate) -> tuple[str, str] | None:
        if candidate.accession:
            return ("accession", candidate.accession)
        # Without an accession, only an explicit document identity can establish
        # comparability. A source id or evidence id alone is not filing identity.
        for field_name in ("raw_doc_id", "document_id", "source_document_id"):
            value = _field(candidate.fact, field_name)
            if value:
                return ("document", str(value))
        return None

    def aggregate_split_consistency(
        label: str,
        aggregate: _Candidate,
        parts: list[_Candidate],
    ) -> dict[str, Any] | None:
        identities = [source_identity(aggregate), *(source_identity(item) for item in parts)]
        base_context = {
            "comparison": "aggregate_vs_complete_component_split",
            "metric": label,
            "period_end": target,
            "unit": unit,
            "aggregate": {
                "concept": aggregate.concept,
                "source_concept": _field(aggregate.fact, "source_concept"),
                "value_exact": _exact(aggregate.value),
                "evidence_id": aggregate.evidence_id,
                "accession_number": aggregate.accession,
            },
            "components": [
                {
                    "concept": item.concept,
                    "source_concept": _field(item.fact, "source_concept"),
                    "value_exact": _exact(item.value),
                    "evidence_id": item.evidence_id,
                    "accession_number": item.accession,
                }
                for item in parts
            ],
        }
        if any(identity is None for identity in identities) or len(set(identities)) != 1:
            return _refusal(
                "incompatible_operands",
                f"cannot compare the {label} aggregate with its component split: period, "
                "unit, scope or source comparability is not established",
                period_end=target,
                context={
                    **base_context,
                    "classification": "scope_or_source_not_comparable",
                    "reason": "source identity is missing or differs between aggregate and split",
                    "source_identities": [
                        list(identity) if identity is not None else None
                        for identity in identities
                    ],
                },
                excluded=excluded,
            )
        parts_total = component_total(parts)
        # Decimal equality is exact after numeric normalization. No percentage or
        # undocumented slack is applied; evidence carries no declared rounding unit
        # that would justify a wider tolerance.
        if aggregate.value == parts_total:
            return None
        contradiction = {
            "kind": "aggregate_component_mismatch",
            "metric": label,
            "period_end": target,
            "unit": unit,
            "aggregate": base_context["aggregate"],
            "components": base_context["components"],
            "component_total": _exact(parts_total),
            "difference": _exact(aggregate.value - parts_total),
            "tolerance": {
                "basis": "exact_normalized_decimal",
                "applied": False,
                "note": "No rounding tolerance is applied without documented source precision.",
            },
            "note": (
                f"Reported {label} aggregate {_exact(aggregate.value)} {unit} conflicts "
                f"with the complete component split total {_exact(parts_total)} {unit}."
            ),
        }
        return _refusal(
            "incompatible_operands",
            contradiction["note"],
            period_end=target,
            context={**base_context, "contradiction": contradiction},
            excluded=excluded,
            contradictions=[contradiction],
        )

    # Check reported aggregates against complete, comparable component splits before
    # selecting either representation. A contradiction is disclosed and refused.
    if lt_total is not None and lt_noncurrent is not None and current is not None:
        conflict = aggregate_split_consistency(
            "long_term_borrowings", lt_total, [lt_noncurrent, current]
        )
        if conflict is not None:
            return conflict
    if st_total is not None and st_other and cp:
        conflict = aggregate_split_consistency(
            "short_term_borrowings", st_total, [*st_other, *cp]
        )
        if conflict is not None:
            return conflict

    # Directly reported complete aggregate: accepted only if its source identity is
    # established, its scope matches, and no independently derivable component total
    # disagrees.
    if direct_total is not None:
        direct_identity = source_identity(direct_total)
        if direct_identity is None:
            return _refusal(
                "incompatible_operands",
                "directly reported total-debt aggregate has no established source identity; "
                "a filing accession or explicit document identity is required",
                period_end=target,
                context={
                    "classification": "source_identity_not_established",
                    "metric": "total_debt",
                    "scope": DEBT_SCOPE,
                    "concept": direct_total.concept,
                    "source_concept": _field(direct_total.fact, "source_concept"),
                    "evidence_id": direct_total.evidence_id,
                    "source_identity": None,
                },
                excluded=excluded,
            )
        # Try deriving components quietly to detect a conflicting reported aggregate.
        derived_value: Decimal | None = None
        lt_result = long_term_parts()
        if isinstance(lt_result, dict) and lt_result.get("status") == "refused":
            # Missing/ambiguous breakdown is allowed for a matching direct aggregate.
            if lt_result["refusal"]["code"] not in {"missing_input"}:
                # Unit/period conflicts were already refused; lease/overlap ambiguity should
                # still prevent accepting a different aggregate only if it is not direct.
                pass
        else:
            st_result = short_term_parts()
            if isinstance(st_result, tuple) and isinstance(lt_result, tuple):
                lt_included, _ = lt_result
                st_included, _ = st_result
                derived_value = component_total(lt_included + st_included)

        if derived_value is not None and derived_value != direct_total.value:
            contradiction = {
                "kind": "aggregate_component_mismatch",
                "metric": "total_debt_aggregate",
                "period_end": target,
                "unit": unit,
                "aggregate": {
                    "concept": direct_total.concept,
                    "source_concept": _field(direct_total.fact, "source_concept"),
                    "value_exact": _exact(direct_total.value),
                    "evidence_id": direct_total.evidence_id,
                    "accession_number": direct_total.accession,
                },
                "component_total": _exact(derived_value),
                "difference": _exact(direct_total.value - derived_value),
                "tolerance": {
                    "basis": "exact_normalized_decimal",
                    "applied": False,
                    "note": "No rounding tolerance is applied without documented source precision.",
                },
                "note": (
                    f"Reported total-debt aggregate {_exact(direct_total.value)} {unit} "
                    f"conflicts with the separately reported component total "
                    f"{_exact(derived_value)} {unit}."
                ),
            }
            return _refusal(
                "vintage_conflict",
                "a directly reported total-debt aggregate conflicts with the separately "
                "reported component total",
                period_end=target,
                context={
                    "reported_total": _exact(direct_total.value),
                    "derived_component_total": _exact(derived_value),
                    "reported_source_concept": _field(direct_total.fact, "source_concept"),
                    "contradiction": contradiction,
                },
                excluded=excluded,
                contradictions=[contradiction],
            )

        components = [payload(direct_total, included=True)]
        for candidate in [
            lt_total,
            lt_noncurrent,
            current,
            st_total,
            *st_other,
            *cp,
        ]:
            if candidate is None:
                continue
            excluded.append(
                payload(
                    candidate,
                    included=False,
                    reason_code="already_included_in_reported_total_debt",
                    rationale=(
                        "Directly reported total-debt aggregate matches the requested scope; "
                        "this component is not added a second time."
                    ),
                )
            )
        rationale = (
            f"Directly reported combined debt aggregate {components[0]['source_concept']} = "
            f"{_exact(direct_total.value)} {unit} matches the requested scope "
            f"({DEBT_SCOPE_DESCRIPTION}) and no conflicting component total exists. "
            "Direct acceptance does not require a component breakdown. Lease liabilities are "
            "excluded by policy."
        )
        return _resolved(
            period_end=target,
            unit=unit,
            components=components,
            excluded=excluded,
            rationale=rationale,
            total=direct_total.value,
        )

    lt_result = long_term_parts()
    if isinstance(lt_result, dict) and lt_result.get("status") == "refused":
        if excluded and not lt_result.get("excluded"):
            lt_result["excluded"] = list(excluded)
        return lt_result
    st_result = short_term_parts()
    if isinstance(st_result, dict) and st_result.get("status") == "refused":
        if excluded and not st_result.get("excluded"):
            st_result["excluded"] = list(excluded)
        return st_result
    assert isinstance(lt_result, tuple) and isinstance(st_result, tuple)
    lt_included, lt_skipped = lt_result
    st_included, st_skipped = st_result
    included_candidates = lt_included + st_included
    excluded.extend(lt_skipped)
    excluded.extend(st_skipped)

    # Comparability across included components: one filing accession, or one explicit
    # alternative document identity for every component. A missing accession beside an
    # accession-tagged component refuses rather than assuming they share a source.
    included_identities = [source_identity(item) for item in included_candidates]
    if any(identity is None for identity in included_identities) or len(set(included_identities)) > 1:
        return _refusal(
            "incompatible_operands",
            "included debt components do not share one established source identity; the same "
            "filing accession or explicit document identity is required for comparability",
            period_end=target,
            context={
                "classification": "source_identity_not_established",
                "accessions": sorted(
                    {item.accession for item in included_candidates if item.accession}
                ),
                "source_identities": [
                    list(identity) if identity is not None else None
                    for identity in included_identities
                ],
                "components": [
                    {
                        "concept": item.concept,
                        "accession_number": item.accession,
                        "evidence_id": item.evidence_id,
                    }
                    for item in included_candidates
                ],
            },
            excluded=excluded,
        )

    total = component_total(included_candidates)
    components = [payload(item, included=True) for item in included_candidates]
    described = []
    for item in included_candidates:
        role_text = _ROLE_RATIONALE.get(item.role, item.role)
        described.append(
            f"{_field(item.fact, 'source_concept') or item.concept} = {_exact(item.value)} {unit} ({role_text})"
        )
    rationale = (
        f"Total debt for {target} = {_exact(total)} {unit}. Included components: "
        + "; ".join(described)
        + ". Current maturities are counted once, missing components are never treated as "
        "zero, and lease liabilities are excluded from the documented scope."
    )
    if excluded:
        rationale += (
            f" Excluded {len(excluded)} overlapping, lease or redundant component(s): "
            + ", ".join(
                f"{entry.get('source_concept')}={entry.get('value_exact') or entry.get('value')} "
                f"[{entry.get('reason_code')}]"
                for entry in excluded
            )
            + "."
        )
    return _resolved(
        period_end=target,
        unit=unit,
        components=components,
        excluded=excluded,
        rationale=rationale,
        total=total,
    )


__all__ = [
    "DEBT_CONCEPT_KEYS",
    "DEBT_POLICIES",
    "DEBT_REFUSAL_CODES",
    "DEBT_RULE_ID",
    "DEBT_SCOPE",
    "DEBT_SCOPE_DESCRIPTION",
    "ROLE_BY_CONCEPT",
    "refusal_error",
    "resolve_total_debt",
]
