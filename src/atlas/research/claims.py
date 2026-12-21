"""Typed, independently verifiable research claims.

A claim is a statement in a memo together with the exact objects that support it. Nothing in
this module creates a fact: a claim either resolves to stored evidence and a reproducible
transformation, or it is reported as unsupported. The verifier never deletes a failing claim
and never promotes an analyst opinion to an observation.

Contract: ``atlas.research_claim.v1``. The vocabulary for verification outcomes is fixed so
a caller cannot invent a softer word for a failed check.
"""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from ..core.errors import ValidationError
from ..fec.compiler import COMPILER_VERSION
from ..storage.db import Database
from . import output_binding
from . import output_binding_verify

CLAIM_SCHEMA = "atlas.research_claim.v2"
CLAIM_VERSION = "2.0.0"
ARITHMETIC_VERSION = "atlas.claim.arithmetic.v1"

FILING_IDENTITY_FIELDS = (
    "issuer_id",
    "evidence_id",
    "accession_number",
    "form_type",
    "filed_date",
    "period_start",
    "period_end",
    "concept",
    "unit",
    "currency",
    "content_hash",
    "availability_time",
)

_ISO_DATE_RE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
_FIN_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?![A-Za-z0-9_]|-[A-Za-z])"
)
_CURRENCY_CODES = frozenset({
    "USD", "EUR", "GBP", "JPY", "CNY", "CAD", "AUD", "CHF", "HKD", "INR",
    "BRL", "MXN", "KRW", "SEK", "NOK", "DKK", "NZD", "SGD", "ZAR", "RUB",
    "PLN", "TRY", "TWD", "THB", "IDR", "MYR", "PHP", "VND", "SAR", "AED",
    "ILS", "CLP", "COP", "PEN", "ARS",
})
_UNIT_WORDS = (
    "per share", "basis points", "shares", "share", "ratio", "percent",
    "percentage", "fraction", "bps", "units", "unit", "thousand", "million",
    "billion", "trillion",
)
_COMPATIBILITY_CODES = frozenset({
    "model_incompatible",
    "binding_schema_unsupported",
    "binding_model_mismatch",
    "binding_fingerprint_mismatch",
})
_MISSING_CODES = frozenset({
    "evidence_missing",
    "filing_identity_missing",
    "binding_missing",
    "binding_output_missing",
})

CLAIM_TYPES = (
    "observed_fact",
    "derived_financial_metric",
    "model_output",
    "analyst_assumption",
    "analyst_hypothesis",
    "methodology_disclosure",
    "unsupported_claim",
)
FACTUAL_TYPES = frozenset({"observed_fact", "derived_financial_metric", "model_output"})
VERIFICATION_OUTCOMES = (
    "verified",
    "partially_verified",
    "unsupported",
    "missing_evidence",
    "incompatible_model",
    "restricted_source",
    "unverifiable_historical_availability",
)
# Hypotheses and disclosures are not factual assertions, so they carry an explicit
# not-applicable marker instead of borrowing a factual outcome.
NON_FACTUAL_OUTCOME = "not_applicable"

RELATIVE_TOLERANCE = Decimal("1e-9")
REDISTRIBUTABLE = frozenset({"public_domain", "project_authored", "permitted"})

FACT_KEYS = (
    "revenue",
    "gross_profit",
    "operating_income",
    "net_income",
    "operating_cash_flow",
    "capex",
    "assets",
    "liabilities",
    "equity",
    "cash_and_equivalents",
    "eps_diluted",
    "shares_outstanding",
)

FORMULAS: dict[str, dict[str, Any]] = {
    "free_cash_flow": {
        "formula": "operating_cash_flow - abs(capex)",
        "inputs": ("operating_cash_flow", "capex"),
        "display": "Free cash flow",
    },
    "gross_margin": {
        "formula": "gross_profit / revenue",
        "inputs": ("gross_profit", "revenue"),
        "display": "Gross margin",
    },
    "operating_margin": {
        "formula": "operating_income / revenue",
        "inputs": ("operating_income", "revenue"),
        "display": "Operating margin",
    },
    "net_margin": {
        "formula": "net_income / revenue",
        "inputs": ("net_income", "revenue"),
        "display": "Net margin",
    },
    "roe": {
        "formula": "net_income / equity",
        "inputs": ("net_income", "equity"),
        "display": "Return on equity",
    },
}


def _dec(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _money(value: Decimal | None) -> str:
    return "—" if value is None else f"{value:,.2f}"


def _finite_dec(value: Any) -> Decimal | None:
    parsed = _dec(value)
    if parsed is None or not parsed.is_finite():
        return None
    return parsed


def _canonical_decimal(value: Any) -> str | None:
    parsed = _finite_dec(value)
    if parsed is None:
        return None
    return format(parsed, "f")


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_identity(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256_identity(value: Any) -> str:
    return _sha256_text(_canonical_identity(value))


def _filing_identity_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "issuer_id": row.get("entity_id"),
        "evidence_id": row.get("evidence_id"),
        "accession_number": row.get("accession_number"),
        "form_type": row.get("form_type"),
        "filed_date": row.get("filed_date"),
        "period_start": row.get("period_start"),
        "period_end": row.get("period_end"),
        "concept": row.get("concept"),
        "unit": row.get("unit"),
        "currency": row.get("currency"),
        "content_hash": row.get("content_hash"),
        "availability_time": row.get("availability_time"),
    }


def _phrase_present(text: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(
        r"(?<![A-Za-z0-9_])" + re.escape(phrase) + r"(?![A-Za-z0-9_])",
        text,
    ) is not None


def _statement_unit_mismatch(statement: str, unit: Any, claim_type: str) -> bool:
    unit_text = unit.strip() if isinstance(unit, str) else ""
    unit_present = bool(unit_text) and _phrase_present(statement, unit_text)
    if claim_type in {"observed_fact", "model_output"} and not unit_present:
        return True
    scan = statement
    if unit_present:
        scan = re.sub(re.escape(unit_text), " ", scan)
    unit_lower = unit_text.lower()
    for code in re.findall(r"(?<![A-Za-z])[A-Za-z]{3}(?![A-Za-z])", scan):
        if code.upper() in _CURRENCY_CODES and code.upper() not in unit_text.upper():
            return True
    for token in _UNIT_WORDS:
        if token in unit_lower:
            continue
        if _phrase_present(scan, token):
            return True
    return False


def _statement_diagnostics(claim: dict[str, Any], claim_type: str) -> list[dict[str, Any]]:
    statement = claim.get("statement")
    if not isinstance(statement, str) or not statement.strip():
        return [{
            "code": "statement_missing",
            "detail": "factual claim statement is absent, empty, or not a string",
            "field": "statement",
        }]
    diagnostics: list[dict[str, Any]] = []
    dates = _ISO_DATE_RE.findall(statement)
    period_end = (claim.get("period") or {}).get("end")
    if period_end:
        conflicting = [value for value in dates if value != str(period_end)]
        if conflicting:
            diagnostics.append({
                "code": "statement_period_mismatch",
                "detail": f"statement date {conflicting[0]} differs from bound period end "
                          f"{period_end}",
                "field": "statement",
            })
    tokens = _FIN_NUMBER_RE.findall(_ISO_DATE_RE.sub(" ", statement))
    parsed: list[Decimal] = []
    unparseable = False
    for token in tokens:
        try:
            value = Decimal(token.replace(",", ""))
        except (InvalidOperation, ValueError):
            unparseable = True
            break
        if not value.is_finite():
            unparseable = True
            break
        parsed.append(value)
    claim_value = _finite_dec(claim.get("value"))
    if unparseable or not parsed:
        diagnostics.append({
            "code": "statement_unparseable",
            "detail": "statement does not contain a parseable required financial number",
            "field": "statement",
        })
    else:
        distinct = set(parsed)
        if len(distinct) > 1:
            diagnostics.append({
                "code": "statement_multiple_values",
                "detail": f"statement contains {len(distinct)} distinct financial numbers",
                "field": "statement",
            })
        elif claim_value is None:
            diagnostics.append({
                "code": "statement_unparseable",
                "detail": f"claim value {claim.get('value')!r} is not a parseable decimal",
                "field": "value",
            })
        else:
            only = next(iter(distinct))
            if only != claim_value:
                diagnostics.append({
                    "code": "statement_value_mismatch",
                    "detail": f"statement value {only} differs from claim value {claim_value}",
                    "field": "statement",
                })
    if _statement_unit_mismatch(statement, claim.get("unit"), claim_type):
        diagnostics.append({
            "code": "statement_unit_mismatch",
            "detail": f"statement unit does not match the claim value unit "
                      f"{claim.get('unit')!r}",
            "field": "unit",
        })
    return diagnostics


def _select_outcome(diagnostics: list[dict[str, Any]], checks: list[dict[str, Any]]) -> str:
    codes = {item.get("code") for item in diagnostics}
    if codes & _COMPATIBILITY_CODES:
        return "incompatible_model"
    if codes & _MISSING_CODES:
        return "missing_evidence"
    if diagnostics:
        return "unsupported"
    if not all(check.get("passed") for check in checks):
        return "unsupported"
    return "verified"


def verified_state_matches(claim: dict[str, Any]) -> bool:
    """Return True only when a claim's current identity matches its verified block."""
    verification = claim.get("verification") or {}
    if verification.get("outcome") != "verified":
        return False
    statement = claim.get("statement")
    if not isinstance(statement, str):
        return False
    if verification.get("statement_sha256") != _sha256_text(statement):
        return False
    value = _finite_dec(claim.get("value"))
    verified_value = _finite_dec(verification.get("verified_value"))
    if value is None or verified_value is None or value != verified_value:
        return False
    if verification.get("verified_unit") != claim.get("unit"):
        return False
    claim_type = claim.get("claim_type")
    filing_hash = verification.get("filing_identity_sha256")
    expected = verification.get("filing_identity")
    if claim_type in {"observed_fact", "derived_financial_metric"}:
        # Absence of the filing digest or identity fails closed; it never skips the check.
        if not isinstance(filing_hash, str) or not filing_hash:
            return False
        if expected is None:
            return False
    if claim_type == "model_output":
        binding_ref = claim.get("binding_ref")
        if not isinstance(binding_ref, dict) or binding_ref.get("variant") != "bound":
            return False
        if verification.get("binding_status") != "resolved":
            return False
        for field in ("binding_id", "binding_sha256"):
            if not verification.get(field) or binding_ref.get(field) != verification.get(field):
                return False
        fingerprint = verification.get("model_fingerprint")
        model = claim.get("model") or {}
        if not fingerprint or model.get("fingerprint") != fingerprint:
            return False
        if binding_ref.get("model_fingerprint") != fingerprint:
            return False
    if filing_hash is not None:
        if claim_type == "observed_fact":
            binding = claim.get("filing_binding")
            if not isinstance(binding, dict) or not isinstance(expected, dict):
                return False
            if _canonical_identity(binding) != _canonical_identity(expected):
                return False
        elif claim_type == "derived_financial_metric":
            if not isinstance(expected, list):
                return False
            current: list[dict[str, Any]] = []
            for entry in (claim.get("computation") or {}).get("inputs") or []:
                binding = entry.get("filing_binding")
                if not isinstance(binding, dict):
                    return False
                current.append({"input_key": entry.get("key"), **binding})
            if _canonical_identity(current) != _canonical_identity(expected):
                return False
        if filing_hash != _sha256_identity(expected):
            return False
    return True


def claim_id(issuer_id: str, claim_type: str, key: str) -> str:
    digest = hashlib.sha256(f"{issuer_id}|{claim_type}|{key}".encode("utf-8")).hexdigest()
    return f"CLM-{digest[:16]}"


def _claim(
    *,
    issuer_id: str,
    claim_type: str,
    key: str,
    statement: str,
    value: Any = None,
    unit: str | None = None,
    currency: str | None = None,
    period: dict[str, Any] | None = None,
    cutoff: str | None = None,
    evidence_ids: Iterable[str] = (),
    observation_ids: Iterable[str] = (),
    model: dict[str, Any] | None = None,
    assumptions: Iterable[str] = (),
    transformation: str | None = None,
    computation: dict[str, Any] | None = None,
    limitations: Iterable[str] = (),
    concept: str | None = None,
    requires_review: bool = False,
    filing_binding: dict[str, Any] | None = None,
    binding_ref: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if claim_type not in CLAIM_TYPES:
        raise ValidationError("unknown claim type", claim_type=claim_type)
    return {
        "schema": CLAIM_SCHEMA,
        "claim_version": CLAIM_VERSION,
        "claim_id": claim_id(issuer_id, claim_type, key),
        "key": key,
        "research_object_id": None,
        "issuer_id": issuer_id,
        "claim_type": claim_type,
        "concept": concept,
        "statement": statement,
        "value": None if value is None else str(value),
        "unit": unit,
        "currency": currency,
        "period": period or {},
        "cutoff": cutoff,
        "evidence_ids": sorted(set(evidence_ids)),
        "observation_ids": sorted(set(observation_ids)),
        "model": model,
        "assumption_ids": sorted(set(assumptions)),
        "transformation": transformation,
        "computation": computation,
        "filing_binding": filing_binding,
        "binding_ref": binding_ref,
        "verification": {
            "outcome": NON_FACTUAL_OUTCOME
            if claim_type not in FACTUAL_TYPES
            else "unsupported",
            "checks": [],
            "diagnostics": [],
        },
        "requires_review": requires_review,
        "limitations": list(limitations),
    }


def _period(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "end": metrics.get("period_end"),
        "start": metrics.get("period_start"),
        "type": metrics.get("period_type"),
        "fiscal_period": metrics.get("fiscal_period"),
    }


# --------------------------------------------------------------------------- builders
def _fact_filing_binding(
    db: Database | None, evidence_ids: list[str],
) -> dict[str, Any] | None:
    if db is None or len(evidence_ids) != 1:
        return None
    row = _evidence_rows(db, evidence_ids).get(evidence_ids[0])
    return None if row is None else _filing_identity_from_row(row)


def _fact_claims(
    analysis: dict[str, Any], *, cutoff: str, db: Database | None = None,
) -> list[dict[str, Any]]:
    workspace = analysis["workspace"]
    metrics = workspace["metrics"]
    issuer_id = workspace["company"]["issuer_id"]
    period = _period(metrics)
    claims: list[dict[str, Any]] = []
    for key in FACT_KEYS:
        item = (metrics.get("metrics") or {}).get(key)
        if not isinstance(item, dict) or item.get("value") is None:
            continue
        unit = item.get("unit")
        value_text = _canonical_decimal(item["value"]) or str(item["value"])
        evidence_ids = sorted(set(item.get("evidence_ids") or []))
        claims.append(_claim(
            issuer_id=issuer_id,
            claim_type="observed_fact",
            key=key,
            concept=item.get("concept") or key,
            statement=(
                f"{key.replace('_', ' ').capitalize()} was {value_text} "
                f"{unit or 'USD'} for period {period.get('end') or 'unknown'}."
            ),
            value=item["value"],
            unit=unit,
            currency=item.get("currency") or "USD",
            period=period,
            cutoff=cutoff,
            evidence_ids=evidence_ids,
            filing_binding=_fact_filing_binding(db, evidence_ids),
            limitations=[
                "Reported value as stored; Atlas does not adjust or smooth the figure."
            ],
        ))
    return claims


def _derived_claims(
    analysis: dict[str, Any], *, cutoff: str, db: Database | None = None,
) -> list[dict[str, Any]]:
    workspace = analysis["workspace"]
    metrics = workspace["metrics"]
    issuer_id = workspace["company"]["issuer_id"]
    period = _period(metrics)
    claims: list[dict[str, Any]] = []
    for key, spec in FORMULAS.items():
        item = (metrics.get("metrics") or {}).get(key)
        if not isinstance(item, dict) or item.get("value") is None:
            continue
        inputs = []
        usable = True
        for name in spec["inputs"]:
            source = (metrics.get("metrics") or {}).get(name)
            if not isinstance(source, dict) or source.get("value") is None:
                usable = False
                break
            evidence_ids = sorted(set(source.get("evidence_ids") or []))
            inputs.append({
                "key": name,
                "value": str(source["value"]),
                "evidence_ids": evidence_ids,
                "filing_binding": _fact_filing_binding(db, evidence_ids),
            })
        if not usable:
            continue
        value_text = _canonical_decimal(item["value"]) or str(item["value"])
        claims.append(_claim(
            issuer_id=issuer_id,
            claim_type="derived_financial_metric",
            key=key,
            concept=key,
            statement=f"{spec['display']} is {value_text} "
                      f"computed as `{spec['formula']}` for period {period.get('end') or 'unknown'}.",
            value=item["value"],
            unit=item.get("unit"),
            currency=item.get("currency") or "USD",
            period=period,
            cutoff=cutoff,
            evidence_ids=[
                evidence_id for entry in inputs for evidence_id in entry["evidence_ids"]
            ],
            transformation=spec["formula"],
            computation={
                "formula_key": key,
                "formula": spec["formula"],
                "operator_version": ARITHMETIC_VERSION,
                "inputs": inputs,
                "tolerance": str(RELATIVE_TOLERANCE),
            },
            limitations=[
                "Recomputed from reported inputs with plain arithmetic, independently of the "
                "read model that produced it."
            ],
        ))
    return claims


def _binding_ref(claim_id_value: str, claim_key: str, payload: dict[str, Any] | None,
                 model: dict[str, Any]) -> dict[str, Any]:
    if payload is not None:
        return {
            "schema": output_binding.REF_SCHEMA, "variant": "bound",
            "claim_id": claim_id_value, "claim_key": claim_key,
            "binding_id": payload["binding_id"], "binding_sha256": payload["binding_sha256"],
            "model_fingerprint": payload["model_fingerprint"],
            "audited_output_ref": payload["audited_output_ref"],
            "audited_output_digest": payload["audited_output_digest"],
            "resolver": output_binding.RESOLVER, "binding_status": "resolved",
            "binding_diagnostic": None,
        }
    return {
        "schema": output_binding.REF_SCHEMA, "variant": "new_unbound",
        "claim_id": claim_id_value, "claim_key": claim_key,
        "binding_id": None, "binding_sha256": None,
        "model_fingerprint": model.get("fingerprint") or None,
        "audited_output_ref": None, "audited_output_digest": None, "resolver": None,
        "binding_status": "unavailable", "binding_diagnostic": "binding_missing",
    }


def _model_claims(analysis: dict[str, Any], *, cutoff: str,
                  db: Database | None) -> list[dict[str, Any]]:
    valuation = analysis["valuation"]
    workspace = analysis["workspace"]
    issuer_id = workspace["company"]["issuer_id"]
    period = _period(workspace["metrics"])
    claims: list[dict[str, Any]] = []
    institutional = valuation.get("institution")
    if institutional:
        outputs = institutional.get("outputs") or {}
        audit_block = institutional.get("audit") or {}
        branch = "institution"
        keys = (
            ("institution.value_per_share", "value_per_share"),
            ("institution.equity_value", "calculated_equity_value"),
            ("institution.residual_income_value", "residual_income_value"),
        )
        metadata = {
            "name": institutional.get("method"),
            "version": institutional.get("model_version"),
            "compiler_version": COMPILER_VERSION,
            "fingerprint": institutional.get("fingerprint"),
            "arithmetic_valid": bool(audit_block.get("passed", False)),
            "executes": bool(institutional.get("executes")),
        }
    elif valuation.get("dcf"):
        dcf = valuation["dcf"]
        outputs = dcf.get("outputs") or {}
        audit_block = valuation.get("audit") or {}
        manifest = dcf.get("manifest") or {}
        branch = "dcf"
        keys = (
            ("dcf.value_per_share", "value_per_share"),
            ("dcf.equity_value", "equity_value"),
            ("dcf.enterprise_value", "enterprise_value"),
            ("dcf.pv_terminal", "pv_terminal"),
        )
        metadata = {
            "name": "unlevered_fcff_dcf",
            "version": manifest.get("model_version") or manifest.get("version") or "1.0.0",
            "compiler_version": manifest.get("compiler_version") or COMPILER_VERSION,
            "fingerprint": dcf.get("fingerprint"),
            "arithmetic_valid": bool(audit_block.get("arithmetic_valid")),
            "executes": True,
        }
    else:
        return claims
    rows = []
    if db is not None:
        offered = [key for key, _output in keys if key in output_binding.CATALOG]
        if offered:
            rows = [dict(row) for row in db.query(
                "SELECT * FROM model_output_binding WHERE issuer_id = ? AND claim_type = "
                "'model_output' AND claim_key IN (" + ",".join("?" for _ in offered) + ") "
                "ORDER BY created_at ASC, binding_id ASC",
                (issuer_id, *offered),
            )]
    for claim_key, output_name in keys:
        raw = outputs.get(output_name)
        if not isinstance(raw, (int, float)) or isinstance(raw, bool):
            continue
        canonical = _canonical_decimal(raw)
        if canonical is None:
            continue
        _, _mapped, unit = output_binding.CATALOG[claim_key]
        subject_rows = [row for row in rows if row["claim_key"] == claim_key]
        superseded = {
            row["supersedes_binding_id"] for row in subject_rows
            if row["supersedes_binding_id"]
        }
        active_rows = [row for row in subject_rows if row["binding_id"] not in superseded]
        payload = None
        if len(active_rows) == 1:
            try:
                payload = json.loads(active_rows[0]["payload_json"])
            except (TypeError, ValueError):
                payload = None
        model = dict(metadata)
        if payload is not None:
            model.update({
                "name": payload["model_name"], "version": payload["model_version"],
                "compiler_version": payload["compiler_version"],
                "ir_version": payload["ir_version"],
                "operator_versions": payload["operator_versions"],
                "fingerprint": payload["model_fingerprint"], "run_id": payload["run_id"],
                "audit_id": payload["audit_id"], "audit_schema": payload["audit_schema"],
                "audit_version": payload["audit_version"],
                "audit_verdict": payload["audit_verdict"],
                "audit_passed": payload["audit_passed"],
                "arithmetic_valid": payload["audit_passed"],
                "audited_output_ref": payload["audited_output_ref"],
                "audited_output_digest": payload["audited_output_digest"],
                "binding_id": payload["binding_id"],
                "binding_sha256": payload["binding_sha256"],
            })
            value_text = payload["value_exact"]
            unit = payload["unit"]
        else:
            model.update({
                "ir_version": None, "operator_versions": None, "run_id": None,
                "audit_id": None, "audit_schema": None, "audit_version": None,
                "audit_verdict": audit_block.get("verdict") or (
                    "arithmetic_pass" if model.get("arithmetic_valid") else "arithmetic_failure"
                ),
                "audit_passed": bool(model.get("arithmetic_valid")),
                "audited_output_ref": None, "audited_output_digest": None,
                "binding_id": None, "binding_sha256": None,
            })
            value_text = canonical
        cid = claim_id(issuer_id, "model_output", claim_key)
        if branch == "institution":
            statement = (
                f"`{institutional.get('method')}` v{institutional.get('model_version')} "
                f"returns {claim_key.split('.', 1)[1]} = {value_text} {unit}."
            )
        else:
            statement = (
                f"Compiled FCFF DCF returns {claim_key.split('.', 1)[1].replace('_', ' ')} = "
                f"{value_text} {unit}."
            )
        model_claim = _claim(
            issuer_id=issuer_id, claim_type="model_output", key=claim_key,
            statement=statement, value=value_text, unit=unit, currency="USD",
            period=period, cutoff=cutoff, model=model,
            assumptions=sorted(((
                institutional.get("assumptions") if branch == "institution"
                else valuation.get("dcf", {}).get("assumptions")
            ) or {}).keys()),
            transformation=(
                str(institutional.get("method")) if branch == "institution"
                else "PV(FCFF) + PV(terminal value) + cash - debt, divided by shares"
            ),
            limitations=list((institutional.get("limitations") if branch == "institution"
                              else []) or []),
            binding_ref=_binding_ref(cid, claim_key, payload, model),
        )
        claims.append(model_claim)
    return claims

def _assumption_claims(analysis: dict[str, Any], *, cutoff: str) -> list[dict[str, Any]]:
    valuation = analysis["valuation"]
    workspace = analysis["workspace"]
    issuer_id = workspace["company"]["issuer_id"]
    source = (valuation.get("dcf") or {}).get("assumptions") if valuation.get("dcf") else (
        (valuation.get("institution") or {}).get("assumptions") or {}
    )
    if not isinstance(source, dict):
        return []
    claims: list[dict[str, Any]] = []
    for key in sorted(source):
        value = source[key]
        if isinstance(value, (list, dict)):
            rendered = json.dumps(value, sort_keys=True, default=str)
        else:
            rendered = str(value)
        claims.append(_claim(
            issuer_id=issuer_id,
            claim_type="analyst_assumption",
            key=f"assumption.{key}",
            statement=f"Analyst assumption `{key}` is set to {rendered}.",
            value=rendered,
            cutoff=cutoff,
            limitations=[
                "This is an authored assumption. It is not a reported fact and is not "
                "promoted by verification."
            ],
        ))
    return claims


def _disclosure_claims(analysis: dict[str, Any], *, cutoff: str) -> list[dict[str, Any]]:
    valuation = analysis["valuation"]
    workspace = analysis["workspace"]
    coverage = workspace["coverage"]
    issuer_id = workspace["company"]["issuer_id"]
    eligibility = valuation.get("eligibility") or {}
    disclosures: list[dict[str, Any]] = []

    def add(key: str, statement: str, limitations: Iterable[str] = ()) -> None:
        disclosures.append(_claim(
            issuer_id=issuer_id,
            claim_type="methodology_disclosure",
            key=f"disclosure.{key}",
            statement=statement,
            cutoff=cutoff,
            limitations=list(limitations),
        ))

    add(
        "business_model",
        f"Issuer is a {eligibility.get('business_model') or 'unclassified'} business "
        f"(SIC {eligibility.get('sic')}); the admissible valuation method is "
        f"`{eligibility.get('method') or 'none'}`.",
        [str(eligibility.get("method_basis") or "")],
    )
    if eligibility.get("rejected_method"):
        add(
            "rejected_method",
            f"`{eligibility['rejected_method']}` is rejected for this issuer type; Atlas does "
            "not run an inappropriate model to produce a number.",
        )
    add(
        "information_cutoff",
        f"All claims are restricted to evidence available at or before {cutoff}.",
    )
    add(
        "coverage",
        f"The fixture holds {coverage['evidence_records']:,} evidence records across "
        f"{coverage['concepts']} concepts and {coverage['annual_periods']} annual periods "
        f"({coverage['first_period'] or '—'} to {coverage['last_period'] or '—'}).",
        [
            "The compact fixture is not a complete SEC archive, so absence of a concept is not "
            "evidence that the issuer never reported it."
        ],
    )
    if coverage["missing_core_concepts"]:
        add(
            "missing_core_concepts",
            "Missing core concepts: " + ", ".join(coverage["missing_core_concepts"]) + ".",
            ["Missing inputs are reported, never zero-filled."],
        )
    market = workspace.get("market_price") or {}
    if market.get("status") != "available":
        add(
            "no_market_price",
            "No authorised market observation is stored for this issuer, so market multiples "
            "and market-implied reverse DCF are unavailable.",
            ["A synthetic or vendor price is never substituted into real-company research."],
        )
    else:
        source_selection = market.get("source_selection") or {}
        add(
            "market_price",
            f"Market comparison uses the selected observation dated {market.get('as_of')} from "
            f"`{source_selection.get('source_id') or 'unknown source'}` under policy "
            f"`{source_selection.get('policy')}`.",
            [
                "A price is an observation by one provider, not a consensus or a fair value."
            ],
        )
    distribution = (workspace.get("provenance") or {}).get("sources") or []
    for source in distribution:
        add(
            f"rights.{source['source_id']}",
            f"Source `{source['source_id']}` is licensed `{source.get('licence')}` with "
            f"redistribution class `{source.get('redistribution')}`.",
            ["Export is refused when a cited source does not permit redistribution."],
        )
    return disclosures


def _hypothesis_claims(analysis: dict[str, Any], *, cutoff: str) -> list[dict[str, Any]]:
    workspace = analysis["workspace"]
    issuer_id = workspace["company"]["issuer_id"]
    name = workspace["company"]["legal_name"]
    return [_claim(
        issuer_id=issuer_id,
        claim_type="analyst_hypothesis",
        key="research_question",
        statement=(
            f"Testable proposition: the reported statements of {name} support the stated "
            "valuation under the declared assumptions."
        ),
        cutoff=cutoff,
        limitations=[
            "This is the analyst's proposition. It is not an observed fact, and answering it "
            "requires the evidence and model results cited elsewhere in this memo."
        ],
    )]


def build_claims(
    analysis: dict[str, Any], *, cutoff: str, db: Database,
) -> list[dict[str, Any]]:
    """Build every claim the memo may state, from the existing analysis only."""
    if db is None:
        raise ValidationError("build_claims requires the authoritative database", field="db")
    claims: list[dict[str, Any]] = []
    claims.extend(_fact_claims(analysis, cutoff=cutoff, db=db))
    claims.extend(_derived_claims(analysis, cutoff=cutoff, db=db))
    claims.extend(_model_claims(analysis, cutoff=cutoff, db=db))
    claims.extend(_assumption_claims(analysis, cutoff=cutoff))
    claims.extend(_disclosure_claims(analysis, cutoff=cutoff))
    claims.extend(_hypothesis_claims(analysis, cutoff=cutoff))
    return claims


# ------------------------------------------------------------------------- verification
def _evidence_rows(db: Database, evidence_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    ids = sorted(set(evidence_ids))
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = db.query(
        "SELECT evidence_id, entity_id, entity_kind, concept, period_start, period_end, "
        "value_numeric, value_text, unit, currency, source_id, availability_time, filed_date, "
        "accession_number, form_type, acceptance_datetime, revision_kind, supersedes, "
        "raw_doc_id, content_hash FROM evidence WHERE evidence_id IN (" + marks + ")",
        ids,
    )
    return {row["evidence_id"]: dict(row) for row in rows}


def _verify_inputs(db: Database, inputs: list[dict[str, Any]], issuer_id: str,
                   period_end: str | None
                   ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    checks: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    identities: list[dict[str, Any]] = []
    all_ids = [
        eid for entry in inputs for eid in (entry.get("evidence_ids") or [])
    ]
    rows = _evidence_rows(db, all_ids)
    for entry in inputs:
        key = entry.get("key")
        entry_ids = sorted(set(entry.get("evidence_ids") or []))
        expected = _finite_dec(entry.get("value"))
        matched = False
        if not entry_ids:
            diagnostics.append({
                "code": "evidence_missing",
                "detail": f"input `{key}` cites no evidence",
            })
        for evidence_id in entry_ids:
            row = rows.get(evidence_id)
            if row is None:
                diagnostics.append({
                    "code": "evidence_missing",
                    "detail": f"input `{key}` cites unknown evidence {evidence_id}",
                    "evidence_id": evidence_id,
                })
                continue
            if row["entity_id"] != issuer_id:
                diagnostics.append({
                    "code": "issuer_mismatch",
                    "detail": f"evidence {evidence_id} belongs to {row['entity_id']}, not {issuer_id}",
                    "evidence_id": evidence_id,
                })
                continue
            stored = _finite_dec(row["value_numeric"])
            if stored is not None and expected is not None and stored == expected:
                matched = True
                if period_end and row.get("period_end") and row["period_end"] != period_end:
                    checks.append({
                        "name": f"input {key} period",
                        "passed": False,
                        "detail": f"stored period {row['period_end']} differs from {period_end}",
                    })
                    diagnostics.append({
                        "code": "period_mismatch",
                        "detail": f"input `{key}` stored period {row['period_end']} differs from "
                                  f"claim period {period_end}",
                        "evidence_id": evidence_id,
                    })
        checks.append({
            "name": f"input {key} resolves to stored evidence",
            "passed": matched,
            "detail": f"{len(entry_ids)} cited record(s)",
        })
        if not matched:
            diagnostics.append({
                "code": "value_mismatch",
                "detail": f"no cited record for `{key}` holds {entry.get('value')}",
            })
        existing_rows = [(eid, rows[eid]) for eid in entry_ids if eid in rows]
        if not existing_rows:
            if entry_ids:
                diagnostics.append({
                    "code": "filing_identity_missing",
                    "detail": f"input `{key}` has no stored evidence row for its filing identity",
                })
            continue
        if len(existing_rows) > 1:
            checks.append({
                "name": f"input {key} filing identity matches stored evidence",
                "passed": False,
                "detail": f"{len(existing_rows)} cited rows disagree",
            })
            diagnostics.append({
                "code": "filing_identity_ambiguous",
                "detail": f"input `{key}` cites multiple evidence rows with different filing "
                          "identities",
                "evidence_ids": [eid for eid, _ in existing_rows],
            })
            continue
        evidence_id, row = existing_rows[0]
        identity = _filing_identity_from_row(row)
        binding = entry.get("filing_binding")
        if not isinstance(binding, dict) or any(
            field not in binding for field in FILING_IDENTITY_FIELDS
        ):
            checks.append({
                "name": f"input {key} filing identity matches stored evidence",
                "passed": False,
                "detail": f"input `{key}` lacks a complete filing binding",
            })
            diagnostics.append({
                "code": "filing_identity_missing",
                "detail": f"input `{key}` lacks a complete filing_binding for {evidence_id}",
                "evidence_id": evidence_id,
            })
            continue
        mismatches = [
            field for field in FILING_IDENTITY_FIELDS
            if binding.get(field) != identity.get(field)
        ]
        if mismatches:
            field = mismatches[0]
            checks.append({
                "name": f"input {key} filing identity matches stored evidence",
                "passed": False,
                "detail": f"input `{key}` filing field {field} differs from stored row",
            })
            diagnostics.append({
                "code": "filing_identity_mismatch",
                "detail": f"input `{key}` filing binding field {field} is "
                          f"{binding.get(field)!r}, stored row holds {identity.get(field)!r}",
                "evidence_id": evidence_id,
                "field": field,
            })
            continue
        checks.append({
            "name": f"input {key} filing identity matches stored evidence",
            "passed": True,
            "detail": f"{evidence_id} {identity.get('accession_number')}",
        })
        identities.append({"input_key": key, **identity})
    return checks, diagnostics, identities


def _compute(key: str, values: dict[str, Decimal]) -> Decimal | None:
    try:
        if key == "free_cash_flow":
            return values["operating_cash_flow"] - abs(values["capex"])
        if key == "gross_margin":
            return values["gross_profit"] / values["revenue"]
        if key == "operating_margin":
            return values["operating_income"] / values["revenue"]
        if key == "net_margin":
            return values["net_income"] / values["revenue"]
        if key == "roe":
            return values["net_income"] / values["equity"]
    except (KeyError, ArithmeticError):
        return None
    return None


def verify_claim(db: Database, claim: dict[str, Any]) -> dict[str, Any]:
    """Verify one claim and return the claim with its verification block filled in."""
    claim = json.loads(json.dumps(claim))
    checks: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    claim_type = claim["claim_type"]
    if claim_type not in FACTUAL_TYPES:
        claim["verification"] = {
            "outcome": NON_FACTUAL_OUTCOME,
            "checks": [{
                "name": "factual verification not applicable",
                "passed": True,
                "detail": f"`{claim_type}` claims are never presented as observed facts",
            }],
            "diagnostics": [],
        }
        return claim

    statement_passed = False
    binding_evidence: dict[str, Any] = {}
    matched_filing_identity: Any = None
    matched_filing_sha: str | None = None
    evidence_ids = claim.get("evidence_ids") or []
    rows = _evidence_rows(db, evidence_ids)
    if evidence_ids:
        missing = [eid for eid in evidence_ids if eid not in rows]
        if missing:
            diagnostics.append({
                "code": "evidence_missing",
                "detail": "cited evidence does not exist in this database",
                "evidence_ids": missing,
            })

    if claim_type == "observed_fact":
        value = _finite_dec(claim.get("value"))
        period = claim.get("period") or {}
        matched_value = False
        for evidence_id in evidence_ids:
            row = rows.get(evidence_id)
            if row is None:
                continue
            if row["entity_id"] != claim.get("issuer_id"):
                diagnostics.append({
                    "code": "issuer_mismatch",
                    "detail": f"{evidence_id} belongs to {row['entity_id']}",
                    "evidence_id": evidence_id,
                })
                continue
            if period.get("end") and row.get("period_end") != period["end"]:
                diagnostics.append({
                    "code": "period_mismatch",
                    "detail": f"{evidence_id} period {row.get('period_end')} differs from "
                              f"{period['end']}",
                    "evidence_id": evidence_id,
                })
                continue
            if claim.get("unit") and row.get("unit") and row["unit"] != claim["unit"]:
                diagnostics.append({
                    "code": "unit_mismatch",
                    "detail": f"{evidence_id} unit {row['unit']} differs from {claim['unit']}",
                    "evidence_id": evidence_id,
                })
                continue
            if claim.get("currency") and row.get("currency") and row["currency"] != claim["currency"]:
                diagnostics.append({
                    "code": "currency_mismatch",
                    "detail": f"{evidence_id} currency {row['currency']} differs from "
                              f"{claim['currency']}",
                    "evidence_id": evidence_id,
                })
                continue
            stored = _finite_dec(row["value_numeric"])
            if stored is None or value is None or stored != value:
                diagnostics.append({
                    "code": "value_mismatch",
                    "detail": f"{evidence_id} stores {row['value_numeric']} but the claim states "
                              f"{claim.get('value')}",
                    "evidence_id": evidence_id,
                })
                continue
            if claim.get("cutoff") and row.get("availability_time") \
                    and str(row["availability_time"]) > str(claim["cutoff"]):
                diagnostics.append({
                    "code": "availability_after_cutoff",
                    "detail": f"{evidence_id} became available at {row['availability_time']}, "
                              f"after the cutoff {claim['cutoff']}",
                    "evidence_id": evidence_id,
                })
                continue
            matched_value = True
        checks.append({
            "name": "claim matches a stored observation exactly",
            "passed": matched_value,
            "detail": f"{len(evidence_ids)} cited record(s)",
        })
        if not evidence_ids:
            diagnostics.append({
                "code": "evidence_missing",
                "detail": "a factual claim must cite at least one evidence id",
            })

        statement_diags = _statement_diagnostics(claim, claim_type)
        checks.append({
            "name": "claim statement matches verified value, unit and period",
            "passed": not statement_diags,
            "detail": (
                "statement identity matches the claim value, unit and period"
                if not statement_diags else statement_diags[0]["detail"]
            ),
        })
        diagnostics.extend(statement_diags)
        statement_passed = not statement_diags

        cited_ids = sorted(set(evidence_ids))
        existing_ids = [eid for eid in cited_ids if eid in rows]
        if cited_ids:
            if len(existing_ids) > 1:
                checks.append({
                    "name": "filing identity matches cited evidence",
                    "passed": False,
                    "detail": f"{len(existing_ids)} cited rows disagree",
                })
                diagnostics.append({
                    "code": "filing_identity_ambiguous",
                    "detail": "cited evidence rows have different filing identities; no single "
                              "explicit binding exists",
                    "evidence_ids": existing_ids,
                })
            elif len(existing_ids) == 1:
                evidence_id = existing_ids[0]
                identity = _filing_identity_from_row(rows[evidence_id])
                binding = claim.get("filing_binding")
                if not isinstance(binding, dict) or any(
                    field not in binding for field in FILING_IDENTITY_FIELDS
                ):
                    checks.append({
                        "name": "filing identity matches cited evidence",
                        "passed": False,
                        "detail": f"claim lacks a complete filing_binding for {evidence_id}",
                    })
                    diagnostics.append({
                        "code": "filing_identity_missing",
                        "detail": f"claim lacks a complete filing_binding for cited evidence "
                                  f"{evidence_id}",
                        "evidence_id": evidence_id,
                    })
                else:
                    mismatches = [
                        field for field in FILING_IDENTITY_FIELDS
                        if binding.get(field) != identity.get(field)
                    ]
                    if mismatches:
                        field = mismatches[0]
                        checks.append({
                            "name": "filing identity matches cited evidence",
                            "passed": False,
                            "detail": f"filing binding field {field} differs from stored row",
                        })
                        diagnostics.append({
                            "code": "filing_identity_mismatch",
                            "detail": f"filing binding field {field} is "
                                      f"{binding.get(field)!r}, stored row holds "
                                      f"{identity.get(field)!r}",
                            "evidence_id": evidence_id,
                            "field": field,
                        })
                    else:
                        checks.append({
                            "name": "filing identity matches cited evidence",
                            "passed": True,
                            "detail": f"{evidence_id} {identity.get('accession_number')}",
                        })
                        matched_filing_identity = identity
                        matched_filing_sha = _sha256_identity(identity)

    elif claim_type == "derived_financial_metric":
        computation = claim.get("computation") or {}
        inputs = computation.get("inputs") or []
        input_checks, input_diagnostics, input_identities = _verify_inputs(
            db, inputs, claim.get("issuer_id"), (claim.get("period") or {}).get("end")
        )
        checks.extend(input_checks)
        diagnostics.extend(input_diagnostics)
        values = {entry["key"]: _finite_dec(entry.get("value")) for entry in inputs}
        expected = _compute(computation.get("formula_key") or "", {
            key: value for key, value in values.items() if value is not None
        })
        stated = _finite_dec(claim.get("value"))
        tolerance = RELATIVE_TOLERANCE * max(Decimal(1), abs(expected)) if expected is not None else None
        reproducible = (
            expected is not None and stated is not None and tolerance is not None
            and abs(expected - stated) <= tolerance
        )
        checks.append({
            "name": "independent recomputation reproduces the stated value",
            "passed": reproducible,
            "detail": f"recomputed {expected} against stated {stated} "
                      f"with tolerance {RELATIVE_TOLERANCE}",
        })
        if not reproducible:
            diagnostics.append({
                "code": "value_mismatch",
                "detail": "the derived value does not reproduce from its recorded inputs",
            })

        statement_diags = _statement_diagnostics(claim, claim_type)
        checks.append({
            "name": "claim statement matches verified value, unit and period",
            "passed": not statement_diags,
            "detail": (
                "statement identity matches the claim value, unit and period"
                if not statement_diags else statement_diags[0]["detail"]
            ),
        })
        diagnostics.extend(statement_diags)
        statement_passed = not statement_diags
        filing_codes = {
            "filing_identity_missing", "filing_identity_mismatch",
            "filing_identity_ambiguous",
        }
        if (
            inputs and len(input_identities) == len(inputs)
            and not any(item.get("code") in filing_codes for item in diagnostics)
        ):
            matched_filing_identity = input_identities
            matched_filing_sha = _sha256_identity(input_identities)

    elif claim_type == "model_output":
        resolved = output_binding_verify.verify_model_binding(db, claim)
        checks.extend(resolved["checks"])
        diagnostics.extend(resolved["diagnostics"])
        binding_evidence = resolved.get("evidence") or {}
        model_block = claim.get("model") or {}
        if not (model_block.get("name") and model_block.get("version")):
            diagnostics.append({
                "code": "model_incompatible",
                "detail": "model execution manifest is incomplete",
            })
        compiler = model_block.get("compiler_version")
        if compiler not in (None, COMPILER_VERSION):
            diagnostics.append({
                "code": "model_incompatible",
                "detail": "the recorded model was compiled by a different compiler version",
            })
        if not bool(model_block.get("arithmetic_valid")):
            diagnostics.append({
                "code": "model_audit_failed",
                "detail": f"audit verdict {model_block.get('audit_verdict')}",
            })
        if not (claim.get("assumption_ids") or []):
            diagnostics.append({
                "code": "model_incompatible",
                "detail": "model assumptions are not declared",
            })
        checks.append({
            "name": "compiler version is compatible",
            "passed": compiler in (None, COMPILER_VERSION),
            "detail": f"recorded {compiler}, current {COMPILER_VERSION}",
        })
        checks.append({
            "name": "assumptions are declared",
            "passed": bool(claim.get("assumption_ids") or []),
            "detail": f"{len(claim.get('assumption_ids') or [])} assumption(s)",
        })
        statement_diags = _statement_diagnostics(claim, claim_type)
        checks.append({
            "name": "claim statement matches verified value, unit and period",
            "passed": not statement_diags,
            "detail": (
                "statement identity matches the claim value, unit and period"
                if not statement_diags else statement_diags[0]["detail"]
            ),
        })
        diagnostics.extend(statement_diags)
        statement_passed = not statement_diags

    outcome = _select_outcome(diagnostics, checks)
    verification: dict[str, Any] = {
        "outcome": outcome,
        "checks": checks,
        "diagnostics": diagnostics,
        "requires_review": outcome not in {"verified"} and outcome != NON_FACTUAL_OUTCOME,
    }
    if binding_evidence:
        verification.update(binding_evidence)
        if outcome != "verified":
            verification["binding_status"] = "unavailable"
            verification.setdefault("binding_diagnostic", diagnostics[0]["code"] if diagnostics else None)
    if statement_passed:
        verification["statement_sha256"] = _sha256_text(claim["statement"])
        canonical_value = _canonical_decimal(claim.get("value"))
        if canonical_value is not None:
            verification["verified_value"] = canonical_value
        verification["verified_unit"] = claim.get("unit")
    if matched_filing_identity is not None:
        verification["filing_identity"] = matched_filing_identity
        verification["filing_identity_sha256"] = matched_filing_sha
    claim["verification"] = verification
    claim["requires_review"] = (
        bool(claim.get("requires_review")) or outcome not in {"verified"}
    )
    return claim


def verify_claims(db: Database, claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [verify_claim(db, claim) for claim in claims]


# --------------------------------------------------------------------------- citations
def evidence_citation(db: Database, evidence_id: str) -> dict[str, Any]:
    """Resolve one evidence record into an inspectable citation, or say it is gone."""
    row = db.query_one(
        "SELECT e.evidence_id, e.concept, e.period_start, e.period_end, e.fiscal_period, "
        "e.value_numeric, e.unit, e.currency, e.accession_number, e.form_type, e.filed_date, "
        "e.acceptance_datetime, e.availability_time, e.revision_kind, e.supersedes, "
        "e.raw_doc_id, e.content_hash, e.source_id, i.cik, i.legal_name "
        "FROM evidence e LEFT JOIN issuer i ON i.issuer_id = e.entity_id "
        "WHERE e.evidence_id = ?",
        (evidence_id,),
    )
    if row is None:
        return {
            "kind": "evidence",
            "evidence_id": evidence_id,
            "status": "unavailable",
            "reason": "the cited evidence record is not present in this database",
        }
    citation = dict(row)
    citation.update({
        "kind": "evidence",
        "status": "resolved",
        "inspector": f"/api/evidence/{evidence_id}",
        "passage": None,
        "passage_note": (
            "Atlas stores the structured XBRL fact and its source document id, not a page "
            "number; no page reference or quotation is invented."
        ),
    })
    return citation


def observation_citation(pin: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "market_observation",
        "status": "resolved" if pin.get("observation_id") else "unavailable",
        "security_id": pin.get("security_id"),
        "mic": pin.get("mic"),
        "provider": pin.get("source_id"),
        "session": pin.get("session"),
        "revision": pin.get("revision_seq"),
        "observation_id": pin.get("observation_id"),
        "content_hash": pin.get("content_hash"),
        "rights": pin.get("redistribution"),
        "adjustment": pin.get("adjustment"),
    }


def model_citation(model: dict[str, Any] | None) -> dict[str, Any]:
    model = model or {}
    citation = {
        "kind": "model_output",
        "status": "resolved" if model.get("name") else "unavailable",
        "model": model.get("name"),
        "version": model.get("version"),
        "compiler_version": model.get("compiler_version"),
        "fingerprint": model.get("fingerprint"),
        "audit_verdict": model.get("audit_verdict"),
    }
    for field in (
        "ir_version", "operator_versions", "run_id", "audit_id", "audit_schema",
        "audit_version", "audit_passed", "audited_output_ref", "audited_output_digest",
        "binding_id", "binding_sha256",
    ):
        citation[field] = model.get(field)
    citation["model_fingerprint"] = model.get("fingerprint")
    citation["binding_status"] = "resolved" if model.get("binding_id") else "unavailable"
    citation["binding_diagnostic"] = None if model.get("binding_id") else "binding_missing"
    return citation


def rights_decision(sources: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """A source that forbids redistribution forbids export; unknown classes fail closed."""
    blocked = [
        source for source in sources
        if str(source.get("redistribution") or "").lower() not in REDISTRIBUTABLE
    ]
    return {
        "redistributable": not blocked,
        "blocked_sources": [
            {
                "source_id": source.get("source_id"),
                "redistribution": source.get("redistribution"),
                "licence": source.get("licence"),
            }
            for source in blocked
        ],
        "note": (
            "Redistribution classes outside public_domain, project_authored and permitted are "
            "treated as restricted; an unknown class permits nothing."
        ),
    }
