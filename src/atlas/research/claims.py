"""Typed, independently verifiable research claims.

The claim implementation is in ``atlas.research._claims_impl``. This module re-exports it
and adds the temporal-scope requirement for factual numeric claims: every reported, derived
and model claim must carry an explicit period or as-of date, otherwise it receives the
``missing_period_label`` diagnostic and cannot be ``verified``.
"""

from __future__ import annotations

import re
from typing import Any

from ..storage.db import Database
from . import _claims_impl as _impl

for _name, _value in vars(_impl).items():
    if not _name.startswith("__"):
        globals()[_name] = _value
del _name, _value

VERIFICATION_DIAGNOSTIC_CODES = (
    "evidence_missing",
    "issuer_mismatch",
    "period_mismatch",
    "missing_period_label",
    "value_mismatch",
    "unit_mismatch",
    "currency_mismatch",
    "availability_after_cutoff",
    "statement_missing",
    "statement_period_mismatch",
    "statement_unparseable",
    "statement_multiple_values",
    "statement_value_mismatch",
    "statement_unit_mismatch",
    "filing_identity_missing",
    "filing_identity_mismatch",
    "filing_identity_ambiguous",
    "model_incompatible",
    "model_audit_failed",
    "binding_schema_unsupported",
    "binding_model_mismatch",
    "binding_fingerprint_mismatch",
    "binding_missing",
    "binding_output_missing",
)


def _temporal_diagnostics(
    claim: dict[str, Any], claim_type: str,
) -> list[dict[str, Any]]:
    """Require an explicit, unambiguous temporal scope on every factual numeric claim."""
    if claim_type not in _impl.FACTUAL_TYPES:
        return []
    period = claim.get("period") or {}
    end = period.get("end") or period.get("as_of") or period.get("valuation_date")
    if not isinstance(end, str) or not end.strip():
        return [{
            "code": "missing_period_label",
            "detail": f"{claim_type} claim has no explicit fiscal period or as-of date",
            "field": "period",
        }]
    statement = claim.get("statement")
    if isinstance(statement, str) and statement.strip():
        if re.search(r"\b(?:period\s+unknown|unknown\s+period)\b", statement, re.IGNORECASE):
            return [{
                "code": "missing_period_label",
                "detail": f"{claim_type} statement states an unknown period",
                "field": "statement",
            }]
        if claim_type in {"observed_fact", "derived_financial_metric"} \
                and not _impl._ISO_DATE_RE.search(statement):
            return [{
                "code": "missing_period_label",
                "detail": f"{claim_type} statement has no explicit period date",
                "field": "statement",
            }]
    return []


def verify_claim(db: Database, claim: dict[str, Any]) -> dict[str, Any]:
    """Verify one claim and enforce explicit temporal scope on factual numeric claims."""
    result = _impl.verify_claim(db, claim)
    claim_type = result.get("claim_type")
    if claim_type not in _impl.FACTUAL_TYPES:
        return result
    temporal_diags = _temporal_diagnostics(result, claim_type)
    if not temporal_diags:
        return result
    verification = result.setdefault("verification", {})
    checks = verification.setdefault("checks", [])
    diagnostics = verification.setdefault("diagnostics", [])
    diagnostics.extend(temporal_diags)
    checks.append({
        "name": "claim has explicit temporal scope",
        "passed": False,
        "detail": temporal_diags[0]["detail"],
    })
    outcome = _impl._select_outcome(diagnostics, checks)
    verification["outcome"] = outcome
    verification["requires_review"] = (
        outcome not in {"verified"} and outcome != _impl.NON_FACTUAL_OUTCOME
    )
    result["requires_review"] = bool(result.get("requires_review")) or outcome != "verified"
    return result


def verify_claims(db: Database, claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [verify_claim(db, claim) for claim in claims]
