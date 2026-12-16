"""Total-debt read model shared by the HTTP API, CLI, MCP and certificates."""

from __future__ import annotations

from typing import Any

from ..core.debt import DEBT_CONCEPT_KEYS, resolve_total_debt
from ..core.temporal import iso
from ..evidence.kernel import SELECTION_POLICY, EvidenceKernel
from ..storage.db import Database
from . import read_models


def debt_summary(
    db: Database,
    issuer_identifier: str,
    *,
    period_end: str | None = None,
    as_of: str | None = None,
    mode: str | None = None,
    include_certificate: bool = False,
) -> dict[str, Any]:
    """Return the resolved total debt or a typed refusal for one issuer instant."""
    issuer = read_models.resolve_company(db, issuer_identifier)
    instant = read_models._as_of(as_of)
    resolved_mode = read_models._coerce_mode(mode)
    kernel = EvidenceKernel(db)
    result = kernel.as_of(
        entity_id=issuer["issuer_id"],
        as_of=instant,
        mode=resolved_mode,
        concepts=list(DEBT_CONCEPT_KEYS),
    )
    target = period_end
    if target is None:
        candidates = [
            str(fact.period_end)
            for fact in result.facts
            if fact.period_end
            and fact.concept in DEBT_CONCEPT_KEYS
            and str(fact.form_type or "").upper().startswith("10-K")
            and fact.period_start is None
        ]
        target = max(candidates) if candidates else None
    debt_facts = kernel.candidate_facts(
        issuer["issuer_id"],
        as_of=instant,
        mode=resolved_mode,
        concepts=list(DEBT_CONCEPT_KEYS),
    )
    resolution = resolve_total_debt(
        debt_facts, period_end=target, contradictions=result.contradictions
    )
    resolver_contradictions = [dict(item) for item in (resolution.get("contradictions") or [])]
    kernel_contradictions = [
        dict(item)
        for item in (result.contradictions or [])
        if item not in resolver_contradictions
    ]
    payload = dict(resolution)
    payload.update(
        {
            "schema": "atlas.debt.v1",
            "resolution_schema": resolution.get("schema"),
            "issuer": {
                "issuer_id": issuer["issuer_id"],
                "legal_name": issuer["legal_name"],
                "cik": issuer.get("cik"),
            },
            "as_of": instant,
            "mode": resolved_mode,
            "policy": SELECTION_POLICY,
            "completeness": result.completeness,
            "excluded_not_yet_available": result.excluded_not_yet_available,
            "excluded_unknown_availability": result.excluded_unknown_availability,
            "contradictions": resolver_contradictions + kernel_contradictions,
        }
    )
    if include_certificate:
        from ..research.debt_certificate import build_debt_certificate

        if payload["status"] == "resolved":
            certificate = build_debt_certificate(
                db,
                issuer_identifier,
                period_end=payload.get("period_end"),
                as_of=instant,
                mode=resolved_mode,
                resolution=payload,
                issuer=issuer,
            )
            payload["certificate"] = certificate
        else:
            payload["certificate"] = None
    return payload


__all__ = ["debt_summary"]
