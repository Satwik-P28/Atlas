"""Authoritative writer, resolver and verifier for model-output bindings (D4)."""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from ..core.errors import StorageError, ValidationError
from ..fec.compiler import COMPILER_VERSION
from ..fec.ir import canonical_json
from ..storage.db import Database

BINDING_SCHEMA = "atlas.model_output_binding.v1"
REF_SCHEMA = "atlas.model_output_binding.ref.v1"
RESOLVER = "atlas.model_output_binding.resolver.v1"
AUDIT_SCHEMA = "atlas.model_output_audit.v1"
AUDIT_VERSION = "1.0.0"
PRODUCER = "atlas.model_output_binding.writer.v1"
PASSING = frozenset({"supported", "supported_with_findings", "arithmetic_pass"})
VERDICTS = PASSING | {"not_economically_robust", "arithmetic_failure"}

CATALOG: dict[str, tuple[str, str, str]] = {
    "dcf.value_per_share": ("value_per_share", "value_per_share", "USD per share"),
    "dcf.equity_value": ("equity_value", "equity_value", "USD"),
    "dcf.enterprise_value": ("enterprise_value", "enterprise_value", "USD"),
    "dcf.pv_terminal": ("pv_terminal", "pv_terminal", "USD"),
    "institution.value_per_share": ("value_per_share", "value_per_share", "USD per share"),
    "institution.equity_value": ("equity_value", "calculated_equity_value", "USD"),
    "institution.residual_income_value": (
        "residual_income_value", "residual_income_value", "USD"
    ),
}

_DERIVED = frozenset({
    "schema", "binding_version", "binding_id", "binding_sha256", "created_at", "producer",
    "output_key", "output_name", "security_id", "period", "as_of", "value_exact", "unit",
    "currency", "model_name", "model_version", "compiler_version", "ir_version",
    "operator_versions", "model_fingerprint", "audited_output_ref", "audited_output_digest",
    "inputs_sha256", "evidence_ids", "assumption_ids", "audit_schema", "audit_version",
    "audit_verdict", "audit_passed", "audit_checks_digest", "audited_at",
})
FIELDS = frozenset({
    "schema", "binding_version", "binding_id", "binding_sha256", "created_at", "producer",
    "issuer_id", "claim_key", "claim_type", "output_key", "output_name", "security_id",
    "period", "as_of", "value_exact", "unit", "currency", "model_name", "model_version",
    "compiler_version", "ir_version", "operator_versions", "model_fingerprint", "run_id",
    "audited_output_ref", "audited_output_digest", "inputs_sha256", "evidence_ids",
    "assumption_ids", "audit_id", "audit_schema", "audit_version", "audit_verdict",
    "audit_passed", "audit_checks_digest", "audited_at", "supersedes_binding_id",
    "supersession_reason",
})
PERIOD_FIELDS = {"start", "end", "type", "fiscal_period"}
REF_KEYS = frozenset({
    "schema", "variant", "claim_id", "claim_key", "binding_id", "binding_sha256",
    "model_fingerprint", "audited_output_ref", "audited_output_digest", "resolver",
    "binding_status", "binding_diagnostic",
})
_DECIMAL_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_SCHEMA_RE = re.compile(r"atlas\.model_output_binding\.v[0-9]+\Z")


class BindingAuthorityError(ValidationError):
    code = "binding_authority_failed"

    def __init__(self, message: str, *, reason: str, **context: Any) -> None:
        super().__init__(message, reason=reason, **context)
        self.reason = reason


class BindingSchemaError(ValidationError):
    code = "binding_schema_invalid"


class BindingWriterRejected(ValidationError):
    code = "binding_writer_rejected"

    def __init__(self, message: str, *, reason: str, **context: Any) -> None:
        super().__init__(message, reason=reason, **context)
        self.reason = reason


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def normalize_ts(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_decimal(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        text = repr(value)
    elif isinstance(value, (int, Decimal)):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        return None
    if not text or text.strip() != text:
        return None
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    if text.lower() in {"nan", "inf", "infinity", "-inf", "-infinity", "+inf", "+infinity"}:
        return None
    if "e" in text.lower() or text.startswith("+"):
        return None
    result = format(number, "f")
    if "." in result:
        result = result.rstrip("0").rstrip(".")
    if result in {"-0", ""}:
        result = "0"
    if not _DECIMAL_RE.match(result):
        return None
    return result


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _audit_object(output_name: str, unit: str, currency: str, value: str) -> dict[str, str]:
    return {"currency": currency, "output_name": output_name, "unit": unit, "value_exact": value}


def _audit_digest(obj: dict[str, str]) -> str:
    return sha256_json({
        "currency": obj["currency"], "output_name": obj["output_name"],
        "unit": obj["unit"], "value_exact": obj["value_exact"],
    })


def persist_model_audit(
    db: Database,
    *,
    run_id: str,
    issuer_id: str,
    source_kind: str,
    source_schema: str,
    model_name: str,
    model_version: str,
    compiler_version: str,
    ir_version: str,
    operator_versions: dict[str, str],
    fingerprint: str,
    verdict: str,
    passed: bool,
    checks: list[dict[str, Any]],
    audit_outputs: dict[str, str],
    evidence_ids: list[str],
    assumption_ids: list[str],
    observed_inputs: dict[str, Any],
    audited_at: str | None = None,
) -> dict[str, Any]:
    run = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (run_id,))
    if run is None or run["issuer_id"] != issuer_id:
        raise BindingAuthorityError("model run is missing or has another issuer",
                                    reason="run_missing", run_id=run_id)
    if source_kind not in {"dcf", "institution"} or source_schema not in {
        "atlas.equity_research.dcf_audit.v1", "atlas.institution_valuation.audit.v1"
    }:
        raise BindingSchemaError("unsupported audit source", field="source_schema")
    if verdict not in VERDICTS or bool(passed) != (verdict in PASSING):
        raise BindingSchemaError("audit verdict and pass flag disagree", field="verdict")
    if not checks or not isinstance(checks, list):
        raise BindingSchemaError("audit checks must not be empty", field="checks")
    if passed and (not evidence_ids or not assumption_ids):
        raise BindingSchemaError("a passing audit needs evidence and assumptions",
                                 field="evidence_ids")
    if not operator_versions:
        raise BindingSchemaError("operator versions must not be empty", field="operator_versions")
    outputs: dict[str, dict[str, str]] = {}
    for name, raw in audit_outputs.items():
        match = None
        for key, (output_key, output_name, unit) in CATALOG.items():
            if key.startswith(source_kind + ".") and (
                output_name == name or output_key == name
            ):
                match = (output_name, unit)
                break
        if match is None:
            continue
        output_name, unit = match
        value = canonical_decimal(raw)
        if value is None:
            raise BindingSchemaError("non-finite audit output", field="audit_outputs")
        outputs[output_name] = _audit_object(output_name, unit, "USD", value)
    try:
        parsed_inputs = json.loads(run["inputs_json"])
    except (TypeError, ValueError) as exc:
        raise BindingSchemaError("model run inputs are not valid JSON", field="inputs_json") from exc
    inputs_sha = sha256_json(parsed_inputs)
    checks_parsed = json.loads(canonical_json(checks))
    checks_digest = sha256_json(checks_parsed)
    stamp = normalize_ts(audited_at) or normalize_ts(run["created_at"])
    if not stamp:
        raise BindingSchemaError("audit timestamp is invalid", field="audited_at")
    normalized = {
        "run_id": run_id, "issuer_id": issuer_id, "source_kind": source_kind,
        "source_schema": source_schema, "audit_schema": AUDIT_SCHEMA,
        "audit_version": AUDIT_VERSION, "model_name": model_name,
        "model_version": model_version, "compiler_version": compiler_version,
        "ir_version": ir_version, "operator_versions": operator_versions,
        "fingerprint": fingerprint, "verdict": verdict, "passed": bool(passed),
        "checks": checks_parsed, "outputs": outputs, "inputs_sha256": inputs_sha,
        "evidence_ids": sorted(set(evidence_ids)),
        "assumption_ids": sorted(set(assumption_ids)),
        "observed_inputs": observed_inputs, "audited_at": stamp,
    }
    audit_sha = sha256_json(normalized)
    audit_id = "AUD-" + audit_sha[:24]
    existing = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?", (audit_id,))
    if existing is None:
        db.execute(
            "INSERT INTO model_audit (audit_id, audit_sha256, run_id, issuer_id, source_kind, "
            "source_schema, audit_schema, audit_version, model_name, model_version, "
            "compiler_version, ir_version, operator_versions_json, fingerprint, verdict, passed, "
            "checks_json, checks_digest, outputs_json, inputs_sha256, evidence_ids_json, "
            "assumption_ids_json, observed_inputs_json, audited_at, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (audit_id, audit_sha, run_id, issuer_id, source_kind, source_schema, AUDIT_SCHEMA,
             AUDIT_VERSION, model_name, model_version, compiler_version, ir_version,
             canonical_json(operator_versions), fingerprint, verdict, 1 if passed else 0,
             canonical_json(checks_parsed), checks_digest, canonical_json(outputs), inputs_sha,
             canonical_json(sorted(set(evidence_ids))), canonical_json(sorted(set(assumption_ids))),
             canonical_json(observed_inputs), stamp, stamp),
        )
    return {"audit_id": audit_id, "audit_sha256": audit_sha, **normalized}


def _require_equity_caller() -> None:
    frame = inspect.currentframe()
    caller = frame.f_back.f_back if frame and frame.f_back else None
    module = (caller.f_globals.get("__name__", "") if caller else "")
    if module != "atlas.research.equity":
        raise BindingAuthorityError("caller is not allowed to create a binding",
                                    reason="caller_not_allowed")


def create_model_output_binding(
    db: Database,
    *,
    issuer_id: str,
    claim_key: str,
    run_id: str,
    audit_id: str,
    supersedes_binding_id: str | None = None,
    supersession_reason: str | None = None,
    clock: Callable[[], datetime] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    if extra:
        raise BindingAuthorityError("derived fields cannot be supplied by a caller",
                                    reason="caller_supplied_derived_field")
    _require_equity_caller()
    if claim_key not in CATALOG:
        raise BindingSchemaError("unsupported claim key", field="claim_key")
    run = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (run_id,))
    if run is None:
        raise BindingAuthorityError("model run is missing", reason="run_missing", run_id=run_id)
    if not run["issuer_id"]:
        raise BindingAuthorityError("model run has no issuer", reason="run_issuer_missing",
                                    run_id=run_id)
    if run["issuer_id"] != issuer_id:
        raise BindingAuthorityError("model run belongs to another issuer",
                                    reason="run_conflict", run_id=run_id)
    audit = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?", (audit_id,))
    if audit is None:
        raise BindingAuthorityError("audit is missing", reason="audit_missing", audit_id=audit_id)
    if audit["run_id"] != run_id or audit["issuer_id"] != issuer_id:
        raise BindingAuthorityError("audit does not match run or issuer", reason="run_conflict",
                                    audit_id=audit_id)
    try:
        result = json.loads(run["result_json"])
        outputs = json.loads(audit["outputs_json"])
    except (TypeError, ValueError) as exc:
        raise BindingSchemaError("run or audit JSON is corrupt", field="result_json") from exc
    output_key, output_name, unit = CATALOG[claim_key]
    if not audit["passed"] or audit["verdict"] not in PASSING:
        raise BindingAuthorityError("audit did not pass", reason="audit_not_passing",
                                    audit_id=audit_id)
    if not isinstance(outputs, dict) or output_name not in outputs:
        raise BindingAuthorityError("audited output is missing", reason="audited_output_missing",
                                    claim_key=claim_key)
    obj = outputs[output_name]
    if not isinstance(obj, dict) or set(obj) != {"currency", "output_name", "unit", "value_exact"}:
        raise BindingSchemaError("audited output object is malformed", field="audited_outputs")
    value = canonical_decimal(obj.get("value_exact"))
    if value is None or obj.get("output_name") != output_name or obj.get("unit") != unit:
        raise BindingAuthorityError("audited output disagrees", reason="audited_output_mismatch",
                                    claim_key=claim_key)
    exact_outputs = result.get("exact_outputs") or {}
    exact = exact_outputs.get(output_name)
    exact_value = exact.get("value") if isinstance(exact, dict) else exact
    if canonical_decimal(exact_value) != value:
        raise BindingAuthorityError("run output disagrees with audit",
                                    reason="audited_output_mismatch", claim_key=claim_key)
    if claim_key.startswith("dcf."):
        if result.get("schema") != "atlas.fec.model_result.v1":
            raise BindingAuthorityError("run is not a DCF result", reason="run_kind_mismatch")
    else:
        if result.get("schema") != "atlas.institution.model_result.v1":
            raise BindingAuthorityError("run is not an institutional result",
                                        reason="run_kind_mismatch")
    issuer = db.query_one("SELECT issuer_id FROM issuer WHERE issuer_id = ?", (issuer_id,))
    if issuer is None:
        raise BindingAuthorityError("issuer is missing", reason="issuer_missing")
    try:
        observed = json.loads(audit["observed_inputs_json"])
    except (TypeError, ValueError) as exc:
        raise BindingSchemaError("observed inputs are corrupt", field="observed_inputs") from exc
    period = observed.get("period") if isinstance(observed, dict) else None
    if not isinstance(period, dict) or not _nonempty(period.get("end")):
        raise BindingSchemaError("audit period is missing", field="period")
    period = {key: period.get(key) for key in ("start", "end", "type", "fiscal_period")}
    as_of = normalize_ts(run["as_of"])
    if not as_of:
        raise BindingSchemaError("run as_of is invalid", field="as_of")
    if supersedes_binding_id is not None:
        if not _nonempty(supersession_reason):
            raise BindingWriterRejected("a correction needs a reason", reason="reason_missing")
        pred = db.query_one(
            "SELECT * FROM model_output_binding WHERE binding_id = ?",
            (supersedes_binding_id,),
        )
        if pred is None:
            raise BindingWriterRejected("predecessor is missing", reason="predecessor_missing")
        if (pred["issuer_id"], pred["claim_key"], pred["claim_type"]) != (
            issuer_id, claim_key, "model_output"
        ):
            raise BindingWriterRejected("predecessor subject differs",
                                        reason="predecessor_subject_mismatch")
        successor = db.query_one(
            "SELECT binding_id FROM model_output_binding WHERE supersedes_binding_id = ?",
            (supersedes_binding_id,),
        )
        if successor is not None:
            raise BindingWriterRejected("predecessor already has a successor",
                                        reason="duplicate_correction")
    elif supersession_reason is not None:
        raise BindingWriterRejected("a reason needs a predecessor", reason="reason_missing")
    now = iso_clock(clock)
    payload: dict[str, Any] = {
        "schema": BINDING_SCHEMA, "binding_version": 1, "issuer_id": issuer_id,
        "claim_key": claim_key, "claim_type": "model_output", "output_key": output_key,
        "output_name": output_name, "security_id": None, "period": period, "as_of": as_of,
        "value_exact": value, "unit": unit, "currency": "USD",
        "model_name": audit["model_name"], "model_version": audit["model_version"],
        "compiler_version": audit["compiler_version"], "ir_version": audit["ir_version"],
        "operator_versions": json.loads(audit["operator_versions_json"]),
        "model_fingerprint": audit["fingerprint"], "run_id": run_id,
        "audited_output_ref": f"run:{run_id}:output:{output_name}",
        "audited_output_digest": _audit_digest(obj), "inputs_sha256": audit["inputs_sha256"],
        "evidence_ids": json.loads(audit["evidence_ids_json"]),
        "assumption_ids": json.loads(audit["assumption_ids_json"]), "audit_id": audit_id,
        "audit_schema": audit["audit_schema"], "audit_version": audit["audit_version"],
        "audit_verdict": audit["verdict"], "audit_passed": bool(audit["passed"]),
        "audit_checks_digest": audit["checks_digest"], "audited_at": audit["audited_at"],
        "supersedes_binding_id": supersedes_binding_id,
        "supersession_reason": supersession_reason, "producer": PRODUCER,
    }
    payload["created_at"] = now
    digest_payload = {k: v for k, v in payload.items() if k not in {"binding_id", "binding_sha256"}}
    digest = sha256_json(digest_payload)
    binding_id = "MOB-" + digest[:32]
    record = {"binding_id": binding_id, "binding_sha256": digest, **payload}
    duplicate = db.query_one(
        "SELECT binding_id FROM model_output_binding WHERE binding_id = ? OR binding_sha256 = ?",
        (binding_id, digest),
    )
    if duplicate is not None:
        raise BindingWriterRejected("identical binding payload already exists",
                                    reason="duplicate_binding_payload")
    try:
        db.execute(
            "INSERT INTO model_output_binding (binding_id, schema, binding_version, issuer_id, "
            "claim_key, claim_type, output_key, output_name, run_id, audit_id, security_id, "
            "binding_sha256, supersedes_binding_id, supersession_reason, created_at, producer, "
            "payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (record["binding_id"], record["schema"], record["binding_version"],
             record["issuer_id"], record["claim_key"], record["claim_type"],
             record["output_key"], record["output_name"], record["run_id"],
             record["audit_id"], record["security_id"], record["binding_sha256"],
             record["supersedes_binding_id"], record["supersession_reason"],
             record["created_at"], PRODUCER, canonical_json(record)),
        )
    except sqlite3.IntegrityError as exc:
        message = str(exc)
        if "supersedes_binding_id" in message or "uq_model_output_binding_supersedes" in message:
            raise BindingWriterRejected("predecessor already has a successor",
                                        reason="duplicate_correction") from exc
        if "binding_id" in message or "binding_sha256" in message:
            raise BindingWriterRejected("identical binding payload already exists",
                                        reason="duplicate_binding_payload") from exc
        raise
    return record


def iso_clock(clock: Callable[[], datetime] | None = None) -> str:
    moment = clock() if clock else datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def persist_institution_execution(
    db: Database,
    *,
    issuer_id: str,
    model: dict[str, Any],
    inputs: dict[str, Any],
    as_of: str | None,
    mode: str | None,
) -> dict[str, Any]:
    from ..fec import runtime

    model_name = str(model.get("method"))
    model_version = str(model.get("model_version"))
    fingerprint_text = sha256_json({
        "model": model_name, "version": model_version,
        "inputs": {k: v for k, v in sorted(inputs.items())},
        "assumptions": model.get("assumptions"),
        "outputs": model.get("outputs"),
    })
    inputs_json = canonical_json({k: runtime.encode_value(v) for k, v in model.get("inputs", {}).items()})
    outputs = model.get("outputs") or {}
    exact_outputs: dict[str, str] = {}
    for key in ("value_per_share", "calculated_equity_value", "residual_income_value"):
        value = outputs.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            canonical = canonical_decimal(value)
            if canonical is not None:
                exact_outputs[key] = canonical
    manifest = {
        "run_id": None, "fingerprint": fingerprint_text, "model": model_name,
        "model_version": model_version, "compiler_version": COMPILER_VERSION,
        "ir_version": "atlas.institution.ir.v1",
        "operator_versions": {"institution.model": model_version},
        "as_of": normalize_ts(as_of), "mode": mode or "public_available",
    }
    identity = canonical_json({
        "fingerprint": fingerprint_text, "inputs": inputs_json,
        "as_of": manifest["as_of"], "mode": manifest["mode"],
    })
    run_id = "RUN-" + sha256_text(identity)[:24]
    manifest["run_id"] = run_id
    result = {
        "schema": "atlas.institution.model_result.v1", "run_id": run_id,
        "issuer_id": issuer_id, "as_of": manifest["as_of"], "mode": manifest["mode"],
        "manifest": manifest, "exact_outputs": exact_outputs, "outputs": outputs,
        "assumptions": model.get("assumptions"), "provenance": model.get("provenance"),
        "findings": model.get("findings"),
    }
    created = iso_clock()
    existing = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (run_id,))
    if existing is not None:
        if existing["result_json"] != canonical_json(result):
            raise BindingAuthorityError("existing run differs", reason="run_conflict",
                                        run_id=run_id)
    else:
        db.execute(
            "INSERT INTO model_run (run_id, model_name, model_version, fingerprint, as_of, mode, "
            "inputs_json, result_json, trace_json, status, duration_ms, created_at, issuer_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, model_name, model_version, fingerprint_text, manifest["as_of"],
             manifest["mode"], inputs_json, canonical_json(result), canonical_json([]),
             "succeeded", 0.0, created, issuer_id),
        )
    evidence_ids: set[str] = set()
    for value in (model.get("provenance") or {}).values():
        if isinstance(value, dict):
            evidence_ids.update(value.get("evidence_ids") or [])
    for value in (model.get("inputs") or {}).values():
        if isinstance(value, dict):
            evidence_ids.update(value.get("evidence_ids") or [])
    if not evidence_ids:
        for claim_input in inputs.values():
            if isinstance(claim_input, dict):
                evidence_ids.update(claim_input.get("evidence_ids") or [])
    return {
        "run_id": run_id, "fingerprint": fingerprint_text, "manifest": manifest,
        "result": result, "evidence_ids": sorted(evidence_ids),
    }


from .output_binding_verify import verify_model_binding  # noqa: E402,F401


_REF_EXACT = frozenset({
    "schema", "variant", "claim_id", "claim_key", "binding_id", "binding_sha256",
    "model_fingerprint", "audited_output_ref", "audited_output_digest", "resolver",
    "binding_status", "binding_diagnostic",
})
_REF_SCHEMA_RE = re.compile(r"atlas\.model_output_binding\.ref\.v[0-9]+\Z")


def _resolver_diag(code: str, detail: str, field: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "detail": detail}
    if field is not None:
        item["field"] = field
    return item


def _resolver_refused(*diagnostics: dict[str, Any]) -> dict[str, Any]:
    return {"status": "refused", "diagnostics": list(diagnostics)}


def resolve_binding_reference(db: Database, reference: dict[str, Any]) -> dict[str, Any]:
    """Resolve an exact atlas.model_output_binding.ref.v1 reference (addendum §10.3)."""
    from .output_binding_verify import validate_binding_row

    if not isinstance(reference, dict):
        return _resolver_refused(
            _resolver_diag("binding_modified", "reference is not an object", "reference"))
    schema = reference.get("schema")
    if not isinstance(schema, str) or not schema:
        return _resolver_refused(
            _resolver_diag("binding_modified", "reference schema is absent or malformed", "schema"))
    if schema != REF_SCHEMA:
        if _REF_SCHEMA_RE.match(schema):
            return _resolver_refused(
                _resolver_diag("binding_schema_unsupported", f"unsupported schema {schema}",
                               "schema"))
        return _resolver_refused(
            _resolver_diag("binding_modified", "reference schema discriminator is invalid",
                           "schema"))
    keys = set(reference)
    missing = _REF_EXACT - keys
    extra = keys - _REF_EXACT
    if missing or extra:
        if missing == {"audited_output_ref"} and not extra:
            return _resolver_refused(
                _resolver_diag("binding_output_missing",
                               "reference audited_output_ref is absent", "audited_output_ref"))
        return _resolver_refused(
            _resolver_diag("binding_modified", "reference keys differ from the exact schema",
                           "reference"))
    variant = reference.get("variant")
    if variant not in {"bound", "legacy_unbound", "new_unbound"}:
        return _resolver_refused(
            _resolver_diag("binding_modified", "reference variant is invalid", "variant"))
    for field in ("claim_id", "claim_key"):
        if not isinstance(reference.get(field), str) or not reference[field]:
            return _resolver_refused(
                _resolver_diag("binding_modified", f"{field} must be a non-empty string", field))
    if variant in {"legacy_unbound", "new_unbound"}:
        for field in ("binding_id", "binding_sha256", "audited_output_ref",
                      "audited_output_digest", "resolver"):
            if reference.get(field) is not None:
                return _resolver_refused(
                    _resolver_diag("binding_modified", f"unbound reference {field} must be null",
                                   field))
        if reference.get("binding_status") != "unavailable" \
                or reference.get("binding_diagnostic") != "binding_missing":
            return _resolver_refused(
                _resolver_diag("binding_modified", "unbound reference status is invalid"))
        fingerprint = reference.get("model_fingerprint")
        if variant == "legacy_unbound":
            if fingerprint is not None:
                return _resolver_refused(
                    _resolver_diag("binding_modified",
                                   "legacy_unbound model_fingerprint must be null",
                                   "model_fingerprint"))
        elif fingerprint is not None and (
                not isinstance(fingerprint, str) or not fingerprint):
            return _resolver_refused(
                _resolver_diag("binding_modified", "new_unbound model_fingerprint is malformed",
                               "model_fingerprint"))
        return _resolver_refused(
            _resolver_diag("binding_missing", "binding reference is unbound", "binding_ref"))

    for field in ("binding_id", "binding_sha256", "model_fingerprint",
                  "audited_output_ref", "audited_output_digest"):
        if not isinstance(reference.get(field), str) or not reference[field]:
            return _resolver_refused(
                _resolver_diag("binding_modified", f"bound reference {field} must be non-empty",
                               field))
    if reference.get("resolver") != RESOLVER:
        return _resolver_refused(
            _resolver_diag("binding_modified", "resolver identifier is invalid", "resolver"))
    if reference.get("binding_status") != "resolved" \
            or reference.get("binding_diagnostic") is not None:
        return _resolver_refused(
            _resolver_diag("binding_modified", "bound reference status is invalid"))
    row = db.query_one(
        "SELECT * FROM model_output_binding WHERE binding_id = ?",
        (reference["binding_id"],),
    )
    if row is None:
        return _resolver_refused(
            _resolver_diag("binding_missing", "binding row is missing", "binding_id"))
    record, diagnostics, _ok = validate_binding_row(db, row)
    out = list(diagnostics)
    if reference["binding_id"] != row["binding_id"]:
        out.append(_resolver_diag("binding_modified", "reference binding_id differs",
                                  "binding_id"))
    if record is not None:
        if reference["binding_sha256"] != record.get("binding_sha256"):
            out.append(_resolver_diag("binding_modified",
                                      "reference binding_sha256 differs", "binding_sha256"))
        if reference["model_fingerprint"] != record.get("model_fingerprint"):
            out.append(_resolver_diag("binding_fingerprint_mismatch",
                                      "reference model_fingerprint differs", "model_fingerprint"))
        expected_ref = f"run:{record.get('run_id')}:output:{record.get('output_name')}"
        if reference["audited_output_ref"] != expected_ref:
            out.append(_resolver_diag("binding_modified",
                                      "reference audited_output_ref differs or is inconsistent",
                                      "audited_output_ref"))
        if reference["audited_output_digest"] != record.get("audited_output_digest"):
            out.append(_resolver_diag("binding_modified",
                                      "reference audited_output_digest differs",
                                      "audited_output_digest"))
    if out:
        return _resolver_refused(*out)
    if record is None:
        return _resolver_refused(
            _resolver_diag("binding_modified", "binding record could not be normalized"))
    reference_sha = sha256_json(reference)
    return {
        "status": "resolved",
        "variant": "bound",
        "binding": record,
        "audited_output": {
            "output_name": record.get("output_name"),
            "value_exact": record.get("value_exact"),
            "unit": record.get("unit"),
            "currency": record.get("currency"),
            "audited_output_digest": record.get("audited_output_digest"),
        },
        "reference_sha256": reference_sha,
    }
