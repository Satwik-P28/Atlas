"""Typed, independently verifiable research claims.

The claim implementation is in ``atlas.research._claims_impl``. This module re-exports it
and adds the temporal-scope requirement for factual numeric claims: every reported, derived
and model claim must carry an explicit period or as-of/valuation date, otherwise it receives
the ``missing_period_label`` diagnostic and cannot be ``verified``.
"""

from __future__ import annotations

import re
from datetime import date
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

_TEMPORAL_SCOPE_KEYS = ("end", "as_of", "valuation_date")
_TEMPORAL_DATE_KEYS = ("start", "end", "as_of", "valuation_date")
_PLACEHOLDER_DATES = frozenset({"0000-00-00", "1900-01-01", "9999-12-31"})
_PLACEHOLDER_WORDS = (
    r"(?:unknown|unspecified|unstated|undisclosed|undefined|undetermined|unavailable|"
    r"unclear|uncertain|missing|absent|pending|tbd|tba|n/?a|none|null|nil|"
    r"not\s+(?:known|stated|specified|provided|given|available|supplied|included|"
    r"disclosed|reported|set|determinable))"
)
_PERIOD_REFERENCE = (
    r"(?:(?:fiscal|forecast|reporting|valuation|as[- ]of)\s+)?"
    r"(?:period|date|year|quarter|horizon|timeframe)(?:\s+label)?"
)
_PERIOD_SEPARATOR = (
    r"[\s:=\-–—,]*(?:(?:is|was|are|were|that|which|of)\b[\s:=\-–—,]*)*"
)
_AS_OF_SEPARATOR = r"[\s:=\-–—,;./()\[\]?!]*"
_UNKNOWN_PERIOD_RE = re.compile(
    rf"\b{_PERIOD_REFERENCE}{_PERIOD_SEPARATOR}{_PLACEHOLDER_WORDS}\b"
    rf"|\b{_PLACEHOLDER_WORDS}\s+{_PERIOD_REFERENCE}\b"
    rf"|\b(?:for|as[- ]of|at){_AS_OF_SEPARATOR}{_PLACEHOLDER_WORDS}\b"
    rf"|\b(?:no|without)\s+(?:(?:an?|any)\s+)?(?:explicit\s+|stated\s+|specified\s+)?"
    rf"(?:(?:fiscal|forecast|valuation)\s+)?(?:period|date|year|quarter|as[- ]of\s+date)"
    rf"(?:\s+label)?\b"
    rf"|\b(?:undated|dateless|not\s+dated|tbd|tba)\b",
    re.IGNORECASE,
)


def _explicit_date(value: Any) -> bool:
    """Return True only for a real ISO calendar date that is not a placeholder sentinel."""
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) or text in _PLACEHOLDER_DATES:
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _period_scope_diagnostics(period: Any, claim_type: str) -> list[dict[str, Any]]:
    """Reject an absent, non-object, non-date or placeholder structured period."""
    if not isinstance(period, dict):
        return [{
            "code": "missing_period_label",
            "detail": f"{claim_type} claim has no structured period object",
            "field": "period",
        }]
    invalid_keys = [
        key for key in _TEMPORAL_DATE_KEYS
        if key in period and period.get(key) is not None and not _explicit_date(period.get(key))
    ]
    if invalid_keys:
        key = invalid_keys[0]
        return [{
            "code": "missing_period_label",
            "detail": f"{claim_type} claim period.{key} is not an explicit ISO date",
            "field": "period",
        }]
    scope_dates = sorted({
        period.get(key).strip()
        for key in _TEMPORAL_SCOPE_KEYS
        if _explicit_date(period.get(key))
    })
    if not scope_dates:
        return [{
            "code": "missing_period_label",
            "detail": (
                f"{claim_type} claim has no explicit fiscal period, as-of date or valuation date"
            ),
            "field": "period",
        }]
    if len(scope_dates) > 1:
        return [{
            "code": "missing_period_label",
            "detail": (
                f"{claim_type} claim period keys disagree: {', '.join(scope_dates)}"
            ),
            "field": "period",
        }]
    return []


def _effective_scope_date(period: dict[str, Any]) -> str | None:
    """Return the single accepted scope date, or None when the period is invalid."""
    for key in _TEMPORAL_SCOPE_KEYS:
        value = period.get(key)
        if _explicit_date(value):
            return value.strip()
    return None


def _temporal_diagnostics(
    claim: dict[str, Any], claim_type: str,
) -> list[dict[str, Any]]:
    """Require an explicit, unambiguous temporal scope on every factual numeric claim."""
    if claim_type not in _impl.FACTUAL_TYPES:
        return []
    period_diags = _period_scope_diagnostics(claim.get("period"), claim_type)
    if period_diags:
        return period_diags
    statement = claim.get("statement")
    if isinstance(statement, str) and statement.strip():
        if _UNKNOWN_PERIOD_RE.search(statement):
            return [{
                "code": "missing_period_label",
                "detail": f"{claim_type} statement names an unknown or unspecified period",
                "field": "statement",
            }]
        if claim_type in {"observed_fact", "derived_financial_metric"} and not any(
            _explicit_date(value) for value in _impl._ISO_DATE_RE.findall(statement)
        ):
            return [{
                "code": "missing_period_label",
                "detail": f"{claim_type} statement has no explicit period date",
                "field": "statement",
            }]
    return []


def verify_claim(db: Database, claim: dict[str, Any]) -> dict[str, Any]:
    """Verify one claim and enforce explicit temporal scope on factual numeric claims."""
    claim_for_impl = claim
    if claim.get("claim_type") in _impl.FACTUAL_TYPES:
        period = claim.get("period")
        period_diags = _period_scope_diagnostics(period, claim["claim_type"])
        if not isinstance(period, dict) or period_diags:
            # Never pass an invalid period into the underlying verifier; it expects a mapping.
            claim_for_impl = dict(claim)
            claim_for_impl["period"] = {}
        else:
            effective = _effective_scope_date(period)
            if effective is not None:
                # Bind every accepted scope key to the core evidence and statement checks
                # through the one date field the underlying verifier reads.
                claim_for_impl = dict(claim)
                claim_for_impl["period"] = {**period, "end": effective}
    result = _impl.verify_claim(db, claim_for_impl)
    claim_type = result.get("claim_type")
    if claim_type not in _impl.FACTUAL_TYPES:
        return result
    temporal_diags = _temporal_diagnostics(claim, claim_type)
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
