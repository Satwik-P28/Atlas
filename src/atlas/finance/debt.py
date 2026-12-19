"""Typed debt resolution with filing/period support.

Debt is not a single XBRL element. ``LongTermDebt`` may include current maturities,
short-term tags overlap, and some filers present an aggregate total. This module
keeps those facts separate and resolves them only when the filing and period carry
explicit support for inclusion, disjointness, a reported total, or inapplicability.

The resolver is pure: callers load point-in-time candidate evidence and support
records from storage and pass them in. A missing value is always a typed result,
never a numeric zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

from ..core.temporal import iso, iso_date
from ..core.units import parse_unit

RULE_DERIVED_TOTAL = "atlas.derived.total_debt.v2"
RULE_LONG_TERM = "atlas.derived.long_term_debt.v1"
RULE_SHORT_TERM = "atlas.derived.short_term_debt.v1"

REASON_CODES = (
    "conflicting",
    "ambiguous",
    "unit_mismatch",
    "incomplete",
    "inapplicable",
    "unavailable",
)
_REASON_RANK = {code: index for index, code in enumerate(REASON_CODES)}

DEBT_CONCEPTS = ("long_term_debt", "short_term_debt", "reported_total_debt")
SUPPORT_DECISIONS = {"reported_total", "inclusive_of", "disjoint_from", "inapplicable"}

LABELS = {
    "long_term_debt": "Long-term debt",
    "short_term_debt": "Short-term debt",
    "reported_total_debt": "Reported total debt",
    "derived_total_debt": "Derived total debt",
    "total_debt": "Total debt",
}


@dataclass(frozen=True, slots=True)
class DebtCandidate:
    concept: str
    taxonomy: str
    element: str
    value: Decimal
    unit: str
    evidence_id: str
    accession_number: str | None
    period_start: str | None
    period_end: str | None
    filed_date: str | None
    form_type: str | None
    source_id: str | None = None

    @property
    def tag(self) -> str:
        return f"{self.taxonomy}:{self.element}"

    @property
    def category(self) -> str:
        return "long_term_debt" if self.concept == "long_term_debt" else "short_term_debt"


@dataclass(frozen=True, slots=True)
class DebtSupport:
    taxonomy: str
    element: str
    accession_number: str | None
    period_start: str | None
    period_end: str
    decision: str
    components: tuple[str, ...]
    accounting_support: str
    fixture_document: str | None = None

    @property
    def tag(self) -> str:
        return f"{self.taxonomy}:{self.element}"

    def reference(self) -> dict[str, Any]:
        return {
            "taxonomy": self.taxonomy,
            "element": self.element,
            "tag": self.tag,
            "accession_number": self.accession_number,
            "filing_document": self.fixture_document or self.accession_number,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "decision": self.decision,
            "components": list(self.components),
            "accounting_support": self.accounting_support,
        }


def normalize_support_payload(payload: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate the inert ``_atlas_debt_support`` fixture annotations.

    Companyfacts payloads do not carry this key. Base ingestion ignores it; the new
    ingestion stores valid entries as filing/period support records.
    """
    raw = payload.get("_atlas_debt_support")
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], [{"code": "invalid_debt_support", "severity": "warning",
                     "detail": "expected a list of support annotations"}]
    records: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            issues.append({"code": "invalid_debt_support", "severity": "warning",
                           "detail": f"support entry {index} is not an object"})
            continue
        taxonomy = str(item.get("taxonomy") or "").strip()
        element = str(item.get("element") or "").strip()
        period_end = str(item.get("period_end") or "").strip()
        decision = str(item.get("decision") or "").strip()
        accounting_support = str(item.get("accounting_support") or "").strip()
        accession = str(item.get("accession") or item.get("accession_number") or "").strip() or None
        fixture_document = str(item.get("fixture_document") or "").strip() or None
        components_raw = item.get("components") or []
        components = [str(component).strip() for component in components_raw
                      if str(component).strip()] if isinstance(components_raw, list) else []
        if not taxonomy or not element or not period_end or decision not in SUPPORT_DECISIONS:
            issues.append({"code": "invalid_debt_support", "severity": "warning",
                           "detail": f"support entry {index} is missing taxonomy, element, period_end or a supported decision"})
            continue
        if not accounting_support:
            issues.append({"code": "invalid_debt_support", "severity": "warning",
                           "detail": f"support entry {index} has no accounting_support"})
            continue
        if not accession and not fixture_document:
            issues.append({"code": "invalid_debt_support", "severity": "warning",
                           "detail": f"support entry {index} needs an accession or fixture_document"})
            continue
        records.append({
            "taxonomy": taxonomy,
            "element": element,
            "accession_number": accession,
            "period_start": str(item.get("period_start") or "").strip() or None,
            "period_end": period_end,
            "decision": decision,
            "components": components,
            "accounting_support": accounting_support,
            "fixture_document": fixture_document,
        })
    return records, issues


def store_support_records(
    db: Any,
    *,
    entity_id: str,
    source_id: str,
    records: Iterable[Mapping[str, Any]],
    created_at: str | None = None,
) -> int:
    """Persist filing/period support records idempotently."""
    import json

    now = created_at or iso(datetime.now(timezone.utc).replace(microsecond=0))
    written = 0
    for record in records:
        accession = record.get("accession_number")
        period_start = record.get("period_start")
        components_json = json.dumps(sorted(str(c) for c in record.get("components") or []))
        db.execute(
            "DELETE FROM debt_support WHERE entity_id = ? AND taxonomy = ? AND element = ? "
            "AND COALESCE(accession_number, '') = ? AND COALESCE(period_start, '') = ? "
            "AND period_end = ? AND decision = ? AND components_json = ?",
            (
                entity_id,
                record["taxonomy"],
                record["element"],
                accession or "",
                period_start or "",
                record["period_end"],
                record["decision"],
                components_json,
            ),
        )
        db.execute(
            "INSERT INTO debt_support (entity_id, taxonomy, element, accession_number, "
            "period_start, period_end, decision, components_json, accounting_support, "
            "fixture_document, source_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                entity_id,
                record["taxonomy"],
                record["element"],
                accession,
                period_start,
                record["period_end"],
                record["decision"],
                components_json,
                record["accounting_support"],
                record.get("fixture_document"),
                source_id,
                now,
            ),
        )
        written += 1
    return written


def load_debt_candidates(
    db: Any,
    entity_id: str,
    *,
    as_of: str,
    mode_column: str,
    period_end: str | None,
    concepts: Sequence[str] = DEBT_CONCEPTS,
) -> list[DebtCandidate]:
    """Load one point-in-time fact per debt source tag and period.

    Distinct source tags are preserved. Re-reporting of the same tag for the same
    period selects the latest version knowable at ``as_of``.
    """
    if not period_end:
        return []
    marks = ", ".join("?" for _ in concepts)
    sql = (
        "SELECT evidence_id, concept, taxonomy, source_concept, unit, value_numeric, "
        "accession_number, period_start, period_end, filed_date, form_type, source_id, "
        f"{mode_column} AS available_at, availability_precision, quality, ingest_seq "
        f"FROM evidence WHERE entity_id = ? AND concept IN ({marks}) AND period_end = ? "
        "AND period_type = 'instant'"
    )
    params: list[Any] = [entity_id, *concepts, period_end]
    if mode_column == "availability_time":
        sql += " AND availability_time IS NOT NULL AND availability_precision != 'unknown'"
    else:
        sql += " AND observed_at IS NOT NULL"
    sql += f" AND {mode_column} <= ?"
    params.append(as_of)
    sql += " ORDER BY available_at, ingest_seq, evidence_id"
    rows = db.query(sql, params)
    quality_rank = {"verified": 0, "unverified": 1, "suspect": 2, "quarantined": 3}
    best: dict[tuple[str, str, str, str], tuple[tuple[Any, ...], DebtCandidate]] = {}
    for row in rows:
        value_text = row["value_numeric"]
        if value_text is None or row["source_concept"] is None:
            continue
        try:
            value = Decimal(str(value_text))
        except Exception:
            continue
        taxonomy = str(row["taxonomy"] or "")
        element = str(row["source_concept"])
        candidate = DebtCandidate(
            concept=str(row["concept"]),
            taxonomy=taxonomy,
            element=element,
            value=value,
            unit=str(row["unit"]),
            evidence_id=str(row["evidence_id"]),
            accession_number=row["accession_number"],
            period_start=row["period_start"],
            period_end=row["period_end"],
            filed_date=row["filed_date"],
            form_type=row["form_type"],
            source_id=row["source_id"],
        )
        key = (candidate.concept, taxonomy, element, candidate.unit)
        order = (
            str(row["available_at"] or ""),
            -quality_rank.get(str(row["quality"] or ""), 9),
            int(row["ingest_seq"] or 0),
            candidate.evidence_id,
        )
        if key not in best or order > best[key][0]:
            best[key] = (order, candidate)
    return [item[1] for item in sorted(best.values(), key=lambda pair: (
        pair[1].concept, pair[1].taxonomy, pair[1].element, pair[1].unit
    ))]


def load_debt_support(db: Any, entity_id: str, *, period_end: str | None) -> list[DebtSupport]:
    if not period_end:
        return []
    rows = db.query(
        "SELECT taxonomy, element, accession_number, period_start, period_end, decision, "
        "components_json, accounting_support, fixture_document FROM debt_support "
        "WHERE entity_id = ? AND period_end = ? ORDER BY taxonomy, element, decision, "
        "COALESCE(accession_number, ''), COALESCE(period_start, '')",
        (entity_id, period_end),
    )
    import json

    support: list[DebtSupport] = []
    for row in rows:
        try:
            components = tuple(sorted(str(c) for c in json.loads(row["components_json"] or "[]")))
        except Exception:
            components = ()
        support.append(DebtSupport(
            taxonomy=str(row["taxonomy"]),
            element=str(row["element"]),
            accession_number=row["accession_number"],
            period_start=row["period_start"],
            period_end=str(row["period_end"]),
            decision=str(row["decision"]),
            components=components,
            accounting_support=str(row["accounting_support"]),
            fixture_document=row["fixture_document"],
        ))
    return support


# --------------------------------------------------------------------- helpers
def _float_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _support_refs(supports: Iterable[DebtSupport]) -> list[dict[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    refs: list[dict[str, Any]] = []
    for item in supports:
        key = (item.taxonomy, item.element, item.accession_number, item.period_start,
               item.period_end, item.decision, item.components)
        if key in seen:
            continue
        seen.add(key)
        refs.append(item.reference())
    return refs


def _result(
    key: str,
    *,
    status: str,
    value: Decimal | None,
    unit: str | None,
    reason_code: str | None = None,
    evidence_ids: Sequence[str] = (),
    missing_inputs: Sequence[Mapping[str, str]] = (),
    inputs: Sequence[Mapping[str, Any]] = (),
    support: Sequence[DebtSupport] = (),
    rule_version: str | None = None,
    formula: str | None = None,
    period_end: str | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "key": key,
        "label": LABELS.get(key, key.replace("_", " ").title()),
        "status": status,
        "value": float(value) if value is not None else None,
        "text": _float_text(value) if value is not None else None,
        "unit": unit if value is not None else None,
        "reason_code": reason_code if status == "missing" else None,
        "evidence_ids": list(dict.fromkeys(str(eid) for eid in evidence_ids)),
        "missing_inputs": [dict(item) for item in missing_inputs] if status == "missing" else [],
        "inputs": [dict(item) for item in inputs],
        "support": _support_refs(support),
        "period_end": period_end,
        "kind": "derived_sum" if status == "derived" else "source_observation" if status == "reported" else "missing",
    }
    if rule_version:
        payload["rule_version"] = rule_version
    if formula:
        payload["formula"] = formula
    if key == "total_debt":
        payload["basis"] = {"reported": "reported", "derived": "derived"}.get(status)
    if extra:
        payload.update(extra)
    return payload


def _missing_inputs_dedup(items: Iterable[Mapping[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, str]] = []
    for item in items:
        key = (str(item.get("key")), str(item.get("reason_code")))
        if key in seen:
            continue
        seen.add(key)
        result.append({"key": key[0], "reason_code": key[1]})
    return result


def _matched_support(candidate: DebtCandidate, supports: Sequence[DebtSupport]) -> list[DebtSupport]:
    matched: list[DebtSupport] = []
    for item in supports:
        if item.taxonomy != candidate.taxonomy or item.element != candidate.element:
            continue
        if item.period_end != candidate.period_end:
            continue
        if item.accession_number and candidate.accession_number and item.accession_number != candidate.accession_number:
            continue
        if item.period_start and candidate.period_start and item.period_start != candidate.period_start:
            continue
        matched.append(item)
    return matched


def _decision(candidate: DebtCandidate, supports: Sequence[DebtSupport]) -> tuple[str, list[DebtSupport]]:
    matched = _matched_support(candidate, supports)
    for decision in ("reported_total", "inapplicable", "inclusive_of", "disjoint_from"):
        if any(item.decision == decision for item in matched):
            return decision, matched
    return "unknown", matched


def _included_subset_tags(supports: Sequence[DebtSupport]) -> dict[str, str]:
    """Map included component tag -> including aggregate tag from support."""
    included: dict[str, str] = {}
    for item in supports:
        if item.decision != "inclusive_of":
            continue
        for component in item.components:
            included[component] = item.tag
    return included


def _disjoint_declared(
    left: DebtCandidate,
    right: DebtCandidate,
    supports: Sequence[DebtSupport],
) -> bool:
    if left.evidence_id == right.evidence_id:
        return True
    for item in supports:
        if item.taxonomy != left.taxonomy and item.taxonomy != right.taxonomy:
            continue
        if item.element == left.element and item.taxonomy == left.taxonomy:
            if right.tag in item.components and item.decision in {"disjoint_from", "inclusive_of"}:
                if item.decision == "disjoint_from":
                    return True
        if item.element == right.element and item.taxonomy == right.taxonomy:
            if left.tag in item.components and item.decision == "disjoint_from":
                return True
    return False


def _same_unit(left: str, right: str) -> bool:
    return parse_unit(left).is_compatible_with(parse_unit(right))


def _component_input(candidate: DebtCandidate, role: str = "addend") -> dict[str, Any]:
    return {
        "key": candidate.category,
        "concept": candidate.concept,
        "source_tag": candidate.tag,
        "value": float(candidate.value),
        "unit": candidate.unit,
        "evidence_id": candidate.evidence_id,
        "accession_number": candidate.accession_number,
        "period_end": candidate.period_end,
        "role": role,
    }


def _resolve_component(
    category: str,
    candidates: Sequence[DebtCandidate],
    supports: Sequence[DebtSupport],
    period_end: str | None,
    inapplicable_support: Sequence[DebtSupport],
) -> dict[str, Any]:
    rule = RULE_LONG_TERM if category == "long_term_debt" else RULE_SHORT_TERM
    formula = f"supported disjoint {category.replace('_', ' ')} components"
    facts: list[DebtCandidate] = []
    applied: list[DebtSupport] = []
    inapplicable_facts: list[DebtCandidate] = []
    for candidate in candidates:
        decision, matched = _decision(candidate, supports)
        if decision == "inapplicable":
            inapplicable_facts.append(candidate)
            applied.extend(matched)
        elif decision == "reported_total":
            continue
        else:
            facts.append(candidate)
    if not facts:
        if inapplicable_facts or inapplicable_support:
            return _result(
                category, status="missing", value=None, unit=None,
                reason_code="inapplicable",
                evidence_ids=[c.evidence_id for c in inapplicable_facts],
                missing_inputs=[{"key": category, "reason_code": "inapplicable"}],
                support=[*applied, *inapplicable_support], period_end=period_end,
                formula=formula,
            )
        return _result(
            category, status="missing", value=None, unit=None,
            reason_code="unavailable",
            missing_inputs=[{"key": category, "reason_code": "unavailable"}],
            period_end=period_end, formula=formula,
        )
    units = {candidate.unit for candidate in facts}
    compatible_units = True
    first_unit = facts[0].unit
    for unit in list(units)[1:]:
        if not _same_unit(first_unit, unit):
            compatible_units = False
            break
    if len(facts) == 1:
        candidate = facts[0]
        decision, matched = _decision(candidate, supports)
        return _result(
            category, status="reported", value=candidate.value, unit=candidate.unit,
            evidence_ids=[candidate.evidence_id],
            inputs=[], support=[*matched], period_end=period_end,
        )
    all_matched: list[DebtSupport] = []
    for candidate in facts:
        all_matched.extend(_matched_support(candidate, supports))
    if not compatible_units:
        return _result(
            category, status="missing", value=None, unit=None,
            reason_code="unit_mismatch",
            evidence_ids=[c.evidence_id for c in facts],
            missing_inputs=[{"key": category, "reason_code": "unit_mismatch"}],
            inputs=[_component_input(c) for c in facts],
            support=all_matched, period_end=period_end, rule_version=rule, formula=formula,
        )
    pairwise_disjoint = True
    for index, left in enumerate(facts):
        for right in facts[index + 1:]:
            if not _disjoint_declared(left, right, supports):
                pairwise_disjoint = False
                break
        if not pairwise_disjoint:
            break
    if not pairwise_disjoint:
        return _result(
            category, status="missing", value=None, unit=None,
            reason_code="ambiguous",
            evidence_ids=[c.evidence_id for c in facts],
            missing_inputs=[{"key": category, "reason_code": "ambiguous"}],
            inputs=[_component_input(c) for c in facts],
            support=all_matched, period_end=period_end, rule_version=rule, formula=formula,
        )
    total = sum((candidate.value for candidate in facts), Decimal(0))
    return _result(
        category, status="derived", value=total, unit=first_unit,
        evidence_ids=[c.evidence_id for c in facts],
        inputs=[_component_input(c) for c in facts],
        support=all_matched, period_end=period_end, rule_version=rule, formula=formula,
    )


def resolve_debt(
    candidates: Sequence[DebtCandidate],
    supports: Sequence[DebtSupport],
    *,
    period_end: str | None,
) -> dict[str, dict[str, Any]]:
    """Resolve typed debt metrics from point-in-time candidates and support."""
    supports = list(supports)
    reported_concept_candidates = [c for c in candidates if c.concept == "reported_total_debt"]
    component_candidates = [c for c in candidates if c.concept in {"long_term_debt", "short_term_debt"}]

    # ---------------------------------------------------------- reported total
    reported_totals: list[DebtCandidate] = []
    reported_support: list[DebtSupport] = []
    unsupported_total_facts: list[DebtCandidate] = []
    for candidate in [*reported_concept_candidates, *component_candidates]:
        decision, matched = _decision(candidate, supports)
        if decision == "reported_total":
            reported_totals.append(candidate)
            reported_support.extend(matched)
        elif candidate.concept == "reported_total_debt":
            unsupported_total_facts.append(candidate)
    if not reported_totals:
        if unsupported_total_facts:
            reported_result = _result(
                "reported_total_debt", status="missing", value=None, unit=None,
                reason_code="ambiguous",
                evidence_ids=[c.evidence_id for c in unsupported_total_facts],
                missing_inputs=[{"key": "reported_total_debt", "reason_code": "ambiguous"}],
                period_end=period_end,
                formula="filing-supported reported total debt",
            )
        else:
            reported_result = _result(
                "reported_total_debt", status="missing", value=None, unit=None,
                reason_code="unavailable",
                missing_inputs=[{"key": "reported_total_debt", "reason_code": "unavailable"}],
                period_end=period_end,
                formula="filing-supported reported total debt",
            )
    elif len(reported_totals) > 1:
        values = {(c.value, c.unit) for c in reported_totals}
        reason = "conflicting" if len(values) > 1 else "ambiguous"
        reported_result = _result(
            "reported_total_debt", status="missing", value=None, unit=None,
            reason_code=reason,
            evidence_ids=[c.evidence_id for c in reported_totals],
            missing_inputs=[{"key": "reported_total_debt", "reason_code": reason}],
            inputs=[_component_input(c) for c in reported_totals],
            support=reported_support, period_end=period_end,
            formula="filing-supported reported total debt",
        )
    else:
        candidate = reported_totals[0]
        reported_result = _result(
            "reported_total_debt", status="reported", value=candidate.value, unit=candidate.unit,
            evidence_ids=[candidate.evidence_id], inputs=[],
            support=reported_support, period_end=period_end,
            formula="filing-supported reported total debt",
        )

    # ------------------------------------------------------------- components
    long_candidates = [c for c in component_candidates if c.category == "long_term_debt"]
    short_candidates = [c for c in component_candidates if c.category == "short_term_debt"]
    inapplicable_long = [item for item in supports
                         if item.decision == "inapplicable" and item.element in {
                             "LongTermDebt", "LongTermDebtNoncurrent"}]
    inapplicable_short = [item for item in supports
                          if item.decision == "inapplicable" and item.element in {
                              "LongTermDebtCurrent", "OtherShortTermBorrowings",
                              "ShortTermBorrowings", "CommercialPaper"}]
    long_result = _resolve_component(
        "long_term_debt", long_candidates, supports, period_end, inapplicable_long
    )
    short_result = _resolve_component(
        "short_term_debt", short_candidates, supports, period_end, inapplicable_short
    )

    # ----------------------------------------------------------- derived total
    included_map = _included_subset_tags(supports)
    addend_facts: list[DebtCandidate] = []
    excluded_subset_facts: list[DebtCandidate] = []
    addend_support: list[DebtSupport] = []
    inapplicable_facts: list[DebtCandidate] = []
    classifications: list[tuple[DebtCandidate, str, list[DebtSupport]]] = []
    for candidate in component_candidates:
        decision, matched = _decision(candidate, supports)
        classifications.append((candidate, decision, matched))
        if decision == "reported_total":
            continue
        if decision == "inapplicable":
            inapplicable_facts.append(candidate)
            addend_support.extend(matched)
            continue
        if candidate.tag in included_map:
            excluded_subset_facts.append(candidate)
            addend_support.extend(matched)
            continue
        addend_facts.append(candidate)
        addend_support.extend(matched)

    derived_inputs = [
        *(_component_input(c, role="addend") for c in addend_facts),
        *(_component_input(c, role="excluded_included_subset") for c in excluded_subset_facts),
    ]
    all_evidence = [c.evidence_id for c in [*addend_facts, *excluded_subset_facts]]
    component_present = {
        "long_term_debt": bool(long_candidates),
        "short_term_debt": bool(short_candidates),
    }

    def derived_missing(reason: str, missing: Sequence[Mapping[str, str]],
                        support: Sequence[DebtSupport], evidence: Sequence[str] = (),
                        inputs: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
        return _result(
            "derived_total_debt", status="missing", value=None, unit=None,
            reason_code=reason,
            evidence_ids=evidence or all_evidence,
            missing_inputs=missing,
            inputs=inputs or derived_inputs,
            support=support, period_end=period_end,
            rule_version=RULE_DERIVED_TOTAL,
            formula="sum of complete supported disjoint debt addends; included subsets are excluded",
        )

    if not component_candidates:
        if inapplicable_long or inapplicable_short:
            derived_result = derived_missing(
                "incomplete",
                _missing_inputs_dedup(
                    [{"key": "long_term_debt", "reason_code": long_result["reason_code"] or "unavailable"},
                     {"key": "short_term_debt", "reason_code": short_result["reason_code"] or "unavailable"}]
                ),
                [*inapplicable_long, *inapplicable_short],
                evidence=[],
                inputs=[],
            )
        else:
            derived_result = derived_missing(
                "unavailable",
                [{"key": "long_term_debt", "reason_code": "unavailable"},
                 {"key": "short_term_debt", "reason_code": "unavailable"}],
                [], evidence=[], inputs=[],
            )
    elif not all(component_present.values()):
        missing = []
        if not component_present["long_term_debt"]:
            missing.append({"key": "long_term_debt",
                            "reason_code": long_result["reason_code"] or "unavailable"})
        if not component_present["short_term_debt"]:
            missing.append({"key": "short_term_debt",
                            "reason_code": short_result["reason_code"] or "unavailable"})
        derived_result = derived_missing(
            "incomplete", _missing_inputs_dedup(missing),
            [*addend_support, *inapplicable_long, *inapplicable_short],
        )
    elif any(result["status"] == "missing" and result["reason_code"] in {"ambiguous", "unit_mismatch"}
             for result in (long_result, short_result)) and not addend_facts:
        # All component candidates failed before any addend set could be assembled.
        reason = "ambiguous"
        if long_result["reason_code"] == "unit_mismatch" or short_result["reason_code"] == "unit_mismatch":
            reason = "unit_mismatch"
        missing = []
        for component_result in (long_result, short_result):
            if component_result["status"] == "missing":
                missing.append({"key": component_result["key"],
                                "reason_code": component_result["reason_code"]})
        derived_result = derived_missing(reason, _missing_inputs_dedup(missing), addend_support)
    else:
        # Units: every addend must share one compatible currency/unit.
        units = [c.unit for c in addend_facts]
        unit_ok = True
        if units:
            for unit in units[1:]:
                if not _same_unit(units[0], unit):
                    unit_ok = False
                    break
        if not unit_ok:
            missing = []
            for category in ("long_term_debt", "short_term_debt"):
                if any(c.category == category for c in addend_facts):
                    missing.append({"key": category, "reason_code": "unit_mismatch"})
            derived_result = derived_missing("unit_mismatch", _missing_inputs_dedup(missing), addend_support)
        else:
            # Every required inclusion/disjointness decision must be supported.
            ambiguous = False
            if len(addend_facts) > 1:
                for index, left in enumerate(addend_facts):
                    for right in addend_facts[index + 1:]:
                        if not _disjoint_declared(left, right, supports):
                            ambiguous = True
                            break
                    if ambiguous:
                        break
            addend_ids = {candidate.evidence_id for candidate in addend_facts}
            unknown_addends = [
                candidate for candidate, decision, _matched in classifications
                if decision == "unknown" and candidate.evidence_id in addend_ids
            ]
            if unknown_addends:
                # A remaining addend with no classification is only usable when the
                # complete supported set declares its disjointness; otherwise refuse.
                if len(addend_facts) > 1 or len(classifications) > 1:
                    ambiguous = True
            if ambiguous:
                missing = []
                for component_result in (long_result, short_result):
                    if component_result["status"] == "missing":
                        missing.append({"key": component_result["key"],
                                        "reason_code": component_result["reason_code"]})
                    elif component_result["status"] == "reported":
                        missing.append({"key": component_result["key"], "reason_code": "ambiguous"})
                if not missing:
                    missing = [{"key": "long_term_debt", "reason_code": "ambiguous"},
                               {"key": "short_term_debt", "reason_code": "ambiguous"}]
                derived_result = derived_missing("ambiguous", _missing_inputs_dedup(missing), addend_support)
            elif not addend_facts:
                # Every present fact was inapplicable or an included subset with no
                # supporting aggregate to add.
                derived_result = derived_missing(
                    "incomplete",
                    _missing_inputs_dedup(
                        [{"key": "long_term_debt",
                          "reason_code": long_result["reason_code"] or "unavailable"},
                         {"key": "short_term_debt",
                          "reason_code": short_result["reason_code"] or "unavailable"}]
                    ),
                    addend_support,
                )
            else:
                total = sum((candidate.value for candidate in addend_facts), Decimal(0))
                derived_result = _result(
                    "derived_total_debt", status="derived", value=total, unit=units[0],
                    evidence_ids=all_evidence,
                    inputs=derived_inputs,
                    support=addend_support, period_end=period_end,
                    rule_version=RULE_DERIVED_TOTAL,
                    formula="sum of complete supported disjoint debt addends; included subsets are excluded",
                )

    # ------------------------------------------------------------- total debt
    reported_valid = reported_result["status"] == "reported"
    derived_valid = derived_result["status"] == "derived"
    combined_support = [*reported_support, *addend_support, *inapplicable_long, *inapplicable_short]
    if reported_valid and derived_valid:
        same_value = (
            Decimal(str(reported_result["value"])) == Decimal(str(derived_result["value"]))
            and reported_result["unit"] == derived_result["unit"]
        )
        if same_value:
            total_result = _result(
                "total_debt", status="reported",
                value=Decimal(str(reported_result["value"])), unit=reported_result["unit"],
                evidence_ids=[*reported_result["evidence_ids"], *derived_result["evidence_ids"]],
                inputs=[*reported_result["inputs"], *derived_result["inputs"]],
                support=combined_support, period_end=period_end,
                extra={"derived_also_present": True,
                       "basis_note": "reported and derived bases agree; reported basis used"},
            )
        else:
            total_result = _result(
                "total_debt", status="missing", value=None, unit=None,
                reason_code="conflicting",
                evidence_ids=[*reported_result["evidence_ids"], *derived_result["evidence_ids"]],
                missing_inputs=[
                    {"key": "reported_total_debt", "reason_code": "conflicting"},
                    {"key": "derived_total_debt", "reason_code": "conflicting"},
                ],
                inputs=[*reported_result["inputs"], *derived_result["inputs"]],
                support=combined_support, period_end=period_end,
                extra={"basis": None},
            )
    elif reported_valid:
        total_result = _result(
            "total_debt", status="reported",
            value=Decimal(str(reported_result["value"])), unit=reported_result["unit"],
            evidence_ids=reported_result["evidence_ids"],
            inputs=reported_result["inputs"],
            support=combined_support, period_end=period_end,
            extra={"derived_also_present": False},
        )
    elif derived_valid:
        total_result = _result(
            "total_debt", status="derived",
            value=Decimal(str(derived_result["value"])), unit=derived_result["unit"],
            evidence_ids=derived_result["evidence_ids"],
            inputs=derived_result["inputs"],
            support=combined_support, period_end=period_end,
            rule_version=derived_result.get("rule_version"),
            formula="resolution of valid reported or supported derived total debt",
            extra={"derived_also_present": False},
        )
    else:
        candidates_reasons = [
            (result["reason_code"], result) for result in (reported_result, derived_result)
            if result.get("reason_code")
        ]
        reason = min(
            (code for code, _ in candidates_reasons),
            key=lambda code: _REASON_RANK.get(code, len(REASON_CODES)),
            default="unavailable",
        )
        # Prefer the derived blocker's detail when it supplies the chosen reason.
        ordered = sorted(candidates_reasons, key=lambda pair: _REASON_RANK.get(pair[0], 99))
        missing: list[dict[str, str]] = []
        for _, result in ordered:
            missing.extend(result.get("missing_inputs") or [])
        if not missing:
            missing = [{"key": "total_debt", "reason_code": reason}]
        evidence = list(dict.fromkeys([
            *reported_result.get("evidence_ids", []),
            *derived_result.get("evidence_ids", []),
        ]))
        total_result = _result(
            "total_debt", status="missing", value=None, unit=None,
            reason_code=reason,
            evidence_ids=evidence,
            missing_inputs=_missing_inputs_dedup(missing),
            inputs=[*(reported_result.get("inputs") or []), *(derived_result.get("inputs") or [])],
            support=combined_support, period_end=period_end,
            extra={"basis": None},
        )

    return {
        "long_term_debt": long_result,
        "short_term_debt": short_result,
        "reported_total_debt": reported_result,
        "derived_total_debt": derived_result,
        "total_debt": total_result,
    }
