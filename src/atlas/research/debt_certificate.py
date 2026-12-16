"""Debt coverage certificate built from an Atlas total-debt resolution."""

from __future__ import annotations

from typing import Any, Mapping

from ..core.debt import (
    DEBT_POLICIES,
    DEBT_RULE_ID,
    DEBT_SCOPE,
    DEBT_SCOPE_DESCRIPTION,
    refusal_error,
)
from ..core.errors import MissingDataError
from ..research.certificate import ISSUER_IDENTITY, ResearchCertificate, fingerprint
from ..storage.db import Database
from ..terminal import read_models


def _numeric(value: str) -> int | float:
    decimal_value = float(value)
    return int(decimal_value) if decimal_value.is_integer() else decimal_value


def _binding(
    component: Mapping[str, Any],
    *,
    issuer_id: str,
    fiscal_year: Any,
    cutoff: str,
) -> dict[str, Any]:
    value_exact = str(component.get("value_exact") or component.get("value"))
    period = str(component.get("fiscal_year") or component.get("period_end") or "")[:4]
    availability = component.get("availability_time")
    if not availability:
        raise ValueError("debt certificate requires availability time for every included component")
    precision = component.get("availability_precision") or "unknown"
    is_estimated = precision not in {"exact", "date"}
    evidence_id = str(component.get("evidence_id") or "")
    accession = str(component.get("accession_number") or "")
    raw_doc_id = component.get("raw_doc_id")
    source_document_id = component.get("source_document_id")
    explicit_document_id = component.get("document_id")
    document_identity = next(
        (
            str(value)
            for value in (explicit_document_id, raw_doc_id, source_document_id)
            if value not in (None, "")
        ),
        "",
    )
    return {
        "issuer_id": issuer_id,
        "concept": str(component["concept"]),
        "source_concept": str(component.get("source_concept") or component["concept"]),
        "document_id": document_identity or accession,
        "accession": accession,
        "document_sha256": None,
        "table_id": evidence_id,
        "unit_id": str(component.get("unit") or "USD"),
        "cell_id": evidence_id,
        "source_table_sha256": None,
        "row_label": str(component.get("source_concept") or component["concept"]),
        "column_label": period,
        "period": period,
        "period_end": component.get("period_end"),
        "currency": str(component.get("unit") or "USD"),
        "unit": str(component.get("unit") or "USD"),
        "scale": 0,
        "value": _numeric(value_exact),
        "value_exact": value_exact,
        "raw": value_exact,
        "statement_title": "SEC XBRL company facts",
        "statement_family": "balance_sheet",
        "entity_scope": "consolidated",
        "availability_time": availability,
        "availability_precision": precision,
        "availability_is_estimated": is_estimated,
        "rights": "public_filing",
        "resolver_version": DEBT_RULE_ID,
        "rationale": str(component.get("rationale") or ""),
        "aggregation_role": str(component.get("aggregation_role") or ""),
        "evidence_id": evidence_id,
        "raw_doc_id": str(raw_doc_id) if raw_doc_id not in (None, "") else None,
        "source_document_id": (
            str(source_document_id) if source_document_id not in (None, "") else None
        ),
        "fiscal_year": component.get("fiscal_year"),
    }


def build_debt_certificate(
    db: Database,
    issuer_identifier: str,
    *,
    period_end: str | None = None,
    as_of: str | None = None,
    mode: str | None = None,
    resolution: Mapping[str, Any] | None = None,
    issuer: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an ``atlas.research_certificate.v1`` payload for resolved total debt."""
    issuer = dict(issuer or read_models.resolve_company(db, issuer_identifier))
    if resolution is None:
        from ..terminal.debt import debt_summary

        summary = debt_summary(
            db, issuer_identifier, period_end=period_end, as_of=as_of, mode=mode
        )
        if summary["status"] != "resolved":
            raise refusal_error(summary, issuer=issuer.get("issuer_id"))
        resolution = summary
        as_of = summary.get("as_of")
    if resolution.get("status") != "resolved":
        raise refusal_error(resolution, issuer=issuer.get("issuer_id"))

    cutoff = str(as_of or "")
    components = list(resolution.get("components") or [])
    if not components:
        raise MissingDataError(
            "debt certificate requires at least one included evidence component",
            refusal_code="missing_input",
        )
    if not cutoff:
        raise MissingDataError(
            "debt certificate requires an explicit information cutoff",
            refusal_code="missing_input",
        )
    try:
        bindings = [
            _binding(
                component,
                issuer_id=str(issuer["issuer_id"]),
                fiscal_year=component.get("fiscal_year"),
                cutoff=cutoff,
            )
            for component in components
        ]
    except ValueError as exc:
        raise MissingDataError(str(exc), refusal_code="missing_input") from None

    total_exact = str(resolution["value_exact"])
    period_end_value = str(resolution.get("period_end") or components[0].get("period_end") or "")
    period = str(
        components[0].get("fiscal_year")
        or next((c.get("fiscal_year") for c in components if c.get("fiscal_year")), None)
        or period_end_value[:4]
    )
    unit = str(resolution.get("unit") or "USD")
    aggregation = {
        "metric": "total_debt",
        "rule_id": str(resolution.get("rule_id") or DEBT_RULE_ID),
        "scope": str(resolution.get("scope") or DEBT_SCOPE),
        "scope_description": str(resolution.get("scope_description") or DEBT_SCOPE_DESCRIPTION),
        "period_end": period_end_value,
        "unit": unit,
        "rationale": str((resolution.get("aggregation") or {}).get("rationale") or ""),
        "formula": str(
            (resolution.get("aggregation") or {}).get("formula")
            or "sum(included debt components; current maturities counted once; lease liabilities excluded)"
        ),
        "policies": dict((resolution.get("aggregation") or {}).get("policies") or DEBT_POLICIES),
        "included_components": [dict(component) for component in components],
        "excluded_components": [
            dict(component) for component in (resolution.get("excluded") or [])
        ],
        "evidence_ids": list(resolution.get("evidence_ids") or []),
    }
    included_concepts = [str(component["concept"]) for component in components]
    aggregation_fingerprint = fingerprint(
        {
            "metric": "total_debt",
            "rule_id": aggregation["rule_id"],
            "scope": aggregation["scope"],
            "components": [
                {
                    "concept": component["concept"],
                    "source_concept": component.get("source_concept"),
                    "value_exact": component.get("value_exact"),
                    "period_end": component.get("period_end"),
                    "unit": component.get("unit"),
                    "evidence_id": component.get("evidence_id"),
                    "accession_number": component.get("accession_number"),
                    "document_id": component.get("document_id"),
                    "raw_doc_id": component.get("raw_doc_id"),
                    "source_document_id": component.get("source_document_id"),
                }
                for component in components
            ],
            "total": total_exact,
        }
    )

    certificate = ResearchCertificate(
        research_question=(
            f"What is {issuer.get('legal_name') or issuer_identifier} total debt at "
            f"{period_end_value} within the documented gross-borrowings scope?"
        ),
        normalized_requirement={
            "operator": "total",
            "concept": "total_debt",
            "metric": "total_debt",
            "period": period,
            "period_end": period_end_value,
            "answer_type": "sum",
            "scope": aggregation["scope"],
        },
        issuer_identity={
            "schema": ISSUER_IDENTITY,
            "issuer_id": str(issuer["issuer_id"]),
            "cik": issuer.get("cik"),
            "issuer_name": issuer.get("legal_name"),
            "reporting_entity_scope": "consolidated",
        },
        reporting_entity_scope="consolidated",
        information_cutoff=cutoff,
        vintage_selection_policy=(
            "point-in-time public_available evidence; no future evidence; "
            "contradictions and ambiguous coverage refused"
        ),
        selected_sources=[
            {
                "document_id": binding["document_id"],
                "accession": binding["accession"],
                "document_sha256": None,
                "primary_document_url": None,
                "form_type": component.get("form_type"),
                "table_id": binding["table_id"],
                "unit_id": binding["unit_id"],
                "cell_id": binding["cell_id"],
                "source_table_sha256": None,
                "source_concept": binding["source_concept"],
                "evidence_id": binding["evidence_id"],
                "raw_doc_id": binding.get("raw_doc_id"),
                "source_document_id": binding.get("source_document_id"),
                "availability_time": binding["availability_time"],
                "availability_precision": binding["availability_precision"],
                "availability_is_estimated": binding["availability_is_estimated"],
                "rights": binding["rights"],
            }
            for binding, component in zip(bindings, components)
        ],
        financial_concepts=included_concepts,
        typed_computation={
            "formula": aggregation["formula"],
            "answer_type": "sum",
            "operator": "total",
            "operator_version": "atlas.debt_certificate.v1",
            "engine_version": DEBT_RULE_ID,
            "fec": None,
            "execution_fingerprint": aggregation_fingerprint,
            "aggregation": aggregation,
        },
        input_bindings=bindings,
        result={
            "value": _numeric(total_exact),
            "value_exact": total_exact,
            "display_places": 2,
            "economic_amount": _numeric(total_exact),
            "period": period,
            "period_end": period_end_value,
            "currency": unit,
            "unit": {"kind": unit, "scale": 0},
            "scope": aggregation["scope"],
        },
        independent_verification={
            "status": "not_independently_verified",
            "note": "Certificate packages the debt resolution for independent verification.",
        },
        assumptions=[
            "Components are selected from committed SEC company-facts evidence at the stated cutoff.",
            "Scale is 0 because filed XBRL facts are recorded in whole USD units.",
            "Included components are added once; overlapping, missing and lease components are handled by the recorded policies.",
        ],
        limitations=[
            "Total debt is a defined gross-borrowings scope, not a legal or tax measure of indebtedness.",
            "Lease liabilities are excluded from this scope and preserved as excluded evidence.",
            *list(resolution.get("limitations") or []),
        ],
    )
    return certificate.to_dict()


__all__ = ["build_debt_certificate"]
