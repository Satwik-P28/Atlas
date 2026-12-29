"""Authoritative writer, resolver and verifier for model-output bindings (D4)."""

from __future__ import annotations

import hashlib
import inspect
import json
import json
import re
import sqlite3
from datetime import date, datetime, timezone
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
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            date.fromisoformat(text)
        except ValueError:
            return None
        return text + "T00:00:00Z"
    if "T" not in text or "." in text:
        return None
    if not (text.endswith("Z") or re.search(r"[+-]\d{2}:\d{2}\Z", text)):
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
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
    if "e" in text.lower():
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
    _require_caller({"atlas.research.equity", "atlas.fec.valuation"})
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


def _require_caller(allowed: set[str], *, action: str = "create a binding") -> None:
    frame = inspect.currentframe()
    caller = frame.f_back if frame else None
    while caller is not None and caller.f_globals.get("__name__", "") == __name__:
        caller = caller.f_back
    module = (caller.f_globals.get("__name__", "") if caller else "")
    if module not in allowed:
        raise BindingAuthorityError(f"caller is not allowed to {action}",
                                    reason="caller_not_allowed")


def _require_equity_caller() -> None:
    _require_caller({"atlas.research.equity"})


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
    _require_equity_caller()
    if extra:
        raise BindingAuthorityError("derived fields cannot be supplied by a caller",
                                    reason="caller_supplied_derived_field")
    if claim_key not in CATALOG:
        raise BindingAuthorityError("unsupported claim key", reason="claim_key_unsupported",
                                    claim_key=claim_key)
    if not all(_nonempty(value) for value in (issuer_id, run_id, audit_id)):
        raise BindingSchemaError("issuer_id, run_id and audit_id must be non-empty",
                                 field="run_id")
    if supersedes_binding_id is not None and not _nonempty(supersedes_binding_id):
        raise BindingSchemaError("supersedes_binding_id must be non-empty",
                                 field="supersedes_binding_id")
    if supersession_reason is not None and (
        not isinstance(supersession_reason, str) or len(supersession_reason) > 1000
    ):
        raise BindingSchemaError("supersession_reason is malformed",
                                 field="supersession_reason")
    run = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (run_id,))
    if run is None:
        raise BindingAuthorityError("model run is missing", reason="run_missing", run_id=run_id)
    audit = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?", (audit_id,))
    if audit is None:
        raise BindingAuthorityError("audit is missing", reason="audit_missing", audit_id=audit_id)
    if audit["run_id"] != run_id:
        raise BindingAuthorityError("audit belongs to another run", reason="audit_run_mismatch",
                                    audit_id=audit_id, run_id=run_id)
    if run["issuer_id"] is None:
        raise BindingAuthorityError("model run has no issuer", reason="run_issuer_missing",
                                    run_id=run_id)
    if run["issuer_id"] != issuer_id or audit["issuer_id"] != issuer_id:
        raise BindingAuthorityError("model run or audit belongs to another issuer",
                                    reason="issuer_mismatch", run_id=run_id, audit_id=audit_id)
    if not _nonempty(run["fingerprint"]) or not _nonempty(audit["fingerprint"]):
        raise BindingAuthorityError("fingerprint is missing", reason="fingerprint_mismatch")
    if run["fingerprint"] != audit["fingerprint"]:
        raise BindingAuthorityError("run and audit fingerprints differ",
                                    reason="fingerprint_mismatch")
    try:
        parsed_inputs = json.loads(run["inputs_json"])
        result = json.loads(run["result_json"])
        outputs = json.loads(audit["outputs_json"])
    except (TypeError, ValueError) as exc:
        raise BindingSchemaError("run or audit JSON is corrupt", field="result_json") from exc
    if not isinstance(parsed_inputs, dict) or sha256_json(parsed_inputs) != audit["inputs_sha256"]:
        raise BindingAuthorityError("run inputs digest differs from audit",
                                    reason="inputs_mismatch")
    output_key, output_name, unit = CATALOG[claim_key]
    if not isinstance(outputs, dict) or output_name not in outputs:
        raise BindingAuthorityError("audited output is missing", reason="audited_output_missing",
                                    claim_key=claim_key)
    obj = outputs[output_name]
    if not isinstance(obj, dict) or set(obj) != {"currency", "output_name", "unit", "value_exact"}:
        raise BindingAuthorityError("audited output is malformed", reason="audited_output_mismatch",
                                    claim_key=claim_key)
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
    is_dcf = claim_key.startswith("dcf.")
    expected_schema = "atlas.fec.model_result.v1" if is_dcf else "atlas.institution.model_result.v1"
    expected_source = "dcf" if is_dcf else "institution"
    if result.get("schema") != expected_schema or audit["source_kind"] != expected_source:
        raise BindingAuthorityError("run is not of the expected kind", reason="run_kind_mismatch")
    if result.get("issuer_id") is None:
        raise BindingAuthorityError("run result has no issuer", reason="run_issuer_missing")
    if result.get("issuer_id") != issuer_id:
        raise BindingAuthorityError("run result issuer differs", reason="run_kind_mismatch")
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
    if not audit["passed"] or audit["verdict"] not in PASSING:
        raise BindingAuthorityError("audit did not pass", reason="audit_not_passing",
                                    audit_id=audit_id)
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
    if supersedes_binding_id is not None:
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
        if not _nonempty(supersession_reason):
            raise BindingWriterRejected("a correction needs a reason", reason="reason_missing")
    elif supersession_reason is not None:
        raise BindingWriterRejected("a reason needs a predecessor", reason="reason_missing")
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
        if ("model_output_binding.binding_id" in message
                or "model_output_binding.binding_sha256" in message):
            raise BindingWriterRejected("identical binding payload already exists",
                                        reason="duplicate_binding_payload") from exc
        if ("uq_model_output_binding_supersedes" in message
                or "model_output_binding.supersedes_binding_id" in message):
            raise BindingWriterRejected("predecessor already has a successor",
                                        reason="duplicate_correction") from exc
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
    as_of: str,
    mode: str = "research",
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    _require_caller({"atlas.research.equity"}, action="persist institutional execution")
    from ..fec import runtime

    method = model.get("method")
    model_version = model.get("model_version")
    if not _nonempty(method) or not _nonempty(model_version):
        raise BindingSchemaError("institution model needs method and model_version",
                                 field="method")
    if not _nonempty(issuer_id):
        raise BindingSchemaError("issuer_id must be non-empty", field="issuer_id")
    model_name = str(method)
    model_version = str(model_version)
    ir_version = "atlas.institution.ir.v1"
    operator_versions = {f"institution.{model_name}.assessment": model_version}
    try:
        encoded_inputs = {
            k: runtime.encode_value(v) for k, v in (model.get("inputs") or {}).items()
        }
    except Exception as exc:
        raise BindingSchemaError("institution inputs are invalid", field="inputs") from exc
    inputs_json = canonical_json(encoded_inputs)
    fingerprint_text = "FP-INST-" + sha256_json({
        "compiler_version": COMPILER_VERSION, "ir_version": ir_version,
        "model_name": model_name, "model_version": model_version,
        "operator_versions": operator_versions,
    })[:32]
    outputs = model.get("outputs") or {}
    if not isinstance(outputs, dict):
        raise BindingSchemaError("institution outputs must be an object", field="outputs")
    exact_outputs: dict[str, str] = {}
    for key in ("value_per_share", "calculated_equity_value", "residual_income_value"):
        value = outputs.get(key)
        if value is None:
            continue
        if not isinstance(value, (int, float, Decimal)) or isinstance(value, bool):
            raise BindingSchemaError("institution output must be finite scalar", field=key)
        canonical = canonical_decimal(value)
        if canonical is None:
            raise BindingSchemaError("institution output must be finite scalar", field=key)
        exact_outputs[key] = canonical
    normalized_as_of = normalize_ts(as_of)
    if normalized_as_of is None:
        raise BindingSchemaError("as_of must be a UTC timestamp", field="as_of")
    mode_value = mode or "public_available"
    identity = canonical_json({
        "as_of": normalized_as_of, "fingerprint": fingerprint_text,
        "inputs": encoded_inputs, "mode": mode_value,
    })
    run_id = "RUN-INST-" + sha256_text(identity)[:24]
    manifest = {
        "run_id": run_id, "fingerprint": fingerprint_text, "model": model_name,
        "model_version": model_version, "compiler_version": COMPILER_VERSION,
        "ir_version": ir_version, "operator_versions": operator_versions,
        "as_of": normalized_as_of, "mode": mode_value,
    }
    result = {
        "schema": "atlas.institution.model_result.v1", "run_id": run_id,
        "issuer_id": issuer_id, "as_of": normalized_as_of, "mode": mode_value,
        "manifest": manifest, "exact_outputs": exact_outputs, "outputs": outputs,
        "assumptions": model.get("assumptions"), "provenance": model.get("provenance"),
        "findings": model.get("findings"),
    }
    created = iso_clock(clock)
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
            (run_id, model_name, model_version, fingerprint_text, normalized_as_of,
             mode_value, inputs_json, canonical_json(result), canonical_json([]),
             "succeeded", 0.0, created, issuer_id),
        )
    evidence_ids: set[str] = set()
    for value in (model.get("provenance") or {}).values():
        if isinstance(value, dict):
            evidence_ids.update(value.get("evidence_ids") or [])
    for value in (model.get("inputs") or {}).values():
        if isinstance(value, dict):
            evidence_ids.update(value.get("evidence_ids") or [])
    return {
        "run_id": run_id, "fingerprint": fingerprint_text, "manifest": manifest,
        "result": result, "evidence_ids": sorted(evidence_ids),
        "model_name": model_name, "model_version": model_version,
        "compiler_version": COMPILER_VERSION, "ir_version": ir_version,
        "operator_versions": operator_versions,
    }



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
    if not isinstance(reference, dict):
        return _resolver_refused(
            _resolver_diag("binding_modified", "reference is not an object", "reference"))
    schema = reference.get("schema")
    if not isinstance(schema, str) or schema != REF_SCHEMA:
        return _resolver_refused(
            _resolver_diag("binding_schema_unsupported",
                           f"reference schema is absent, malformed or unsupported: {schema!r}",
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


def _diag(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"code": code, "detail": detail, **{k: v for k, v in extra.items() if v is not None}}


def _shape_error(record: Any) -> str | None:
    if not isinstance(record, dict):
        return "record is not an object"
    if set(record) != FIELDS:
        return "record keys differ from the exact schema"
    if record.get("schema") != BINDING_SCHEMA:
        return "schema differs"
    if not _is_int(record.get("binding_version")) or record["binding_version"] != 1:
        return "binding_version differs"
    if not _nonempty(record.get("binding_id")) or len(record["binding_id"]) != 36:
        return "binding_id is malformed"
    if not (_nonempty(record.get("binding_sha256")) and len(record["binding_sha256"]) == 64):
        return "binding_sha256 is malformed"
    if normalize_ts(record.get("created_at")) != record.get("created_at"):
        return "created_at is not normalized UTC"
    if record.get("producer") not in {PRODUCER, "test.atl_adv_002.fixture"}:
        return "producer is invalid"
    for field in ("issuer_id", "claim_key", "claim_type", "output_key", "output_name",
                  "run_id", "audit_id", "value_exact", "unit", "currency", "model_name",
                  "model_version", "compiler_version", "ir_version", "model_fingerprint",
                  "audited_output_ref", "audited_output_digest", "inputs_sha256",
                  "audit_schema", "audit_version", "audit_verdict", "audit_checks_digest",
                  "audited_at"):
        if not _nonempty(record.get(field)):
            return f"{field} is empty or not a string"
    if record.get("claim_type") != "model_output" or record.get("claim_key") not in CATALOG:
        return "claim key or claim type is unsupported"
    output_key, output_name, unit = CATALOG[record["claim_key"]]
    if record.get("output_key") != output_key or record.get("output_name") != output_name:
        return "output mapping differs"
    if record.get("unit") != unit or record.get("currency") != "USD":
        return "unit or currency differs"
    if canonical_decimal(record.get("value_exact")) != record["value_exact"]:
        return "value_exact is not canonical"
    if record.get("security_id") is not None and not _nonempty(record.get("security_id")):
        return "security_id is invalid"
    period = record.get("period")
    if not isinstance(period, dict) or set(period) != PERIOD_FIELDS:
        return "period keys differ"
    if not isinstance(period.get("end"), str) or not _DATE_RE.match(period["end"]):
        return "period end is invalid"
    if period.get("start") is not None and not isinstance(period.get("start"), str):
        return "period start is invalid"
    if period.get("type") not in {None, "duration", "instant"}:
        return "period type is invalid"
    if normalize_ts(record.get("as_of")) != record.get("as_of"):
        return "as_of is not normalized UTC"
    if normalize_ts(record.get("audited_at")) != record.get("audited_at"):
        return "audited_at is not normalized UTC"
    operators = record.get("operator_versions")
    if not isinstance(operators, dict) or not operators or not all(
        _nonempty(k) and _nonempty(v) for k, v in operators.items()
    ):
        return "operator_versions is invalid"
    if record.get("audit_schema") != AUDIT_SCHEMA or record.get("audit_version") != AUDIT_VERSION:
        return "audit schema or version differs"
    if record.get("audit_verdict") not in VERDICTS or not isinstance(record.get("audit_passed"), bool):
        return "audit verdict or pass flag is invalid"
    if record["audit_passed"] != (record["audit_verdict"] in PASSING):
        return "audit verdict and pass flag disagree"
    for array_field in ("evidence_ids", "assumption_ids"):
        value = record.get(array_field)
        if not isinstance(value, list) or not value or not all(_nonempty(item) for item in value):
            return f"{array_field} is invalid"
        if value != sorted(value) or len(set(value)) != len(value):
            return f"{array_field} is not sorted unique"
    supersedes = record.get("supersedes_binding_id")
    reason = record.get("supersession_reason")
    if supersedes is not None and not _nonempty(supersedes):
        return "supersedes_binding_id is invalid"
    if reason is not None and (not _nonempty(reason) or len(reason) > 1000):
        return "supersession_reason is invalid"
    if (supersedes is None) != (reason is None):
        return "supersession fields are not paired"
    return None


def _audit_record_from_row(row: Any) -> dict[str, Any] | None:
    try:
        return {
            "audit_id": row["audit_id"], "audit_sha256": row["audit_sha256"],
            "run_id": row["run_id"], "issuer_id": row["issuer_id"],
            "source_kind": row["source_kind"], "source_schema": row["source_schema"],
            "audit_schema": row["audit_schema"], "audit_version": row["audit_version"],
            "model_name": row["model_name"], "model_version": row["model_version"],
            "compiler_version": row["compiler_version"], "ir_version": row["ir_version"],
            "operator_versions": json.loads(row["operator_versions_json"]),
            "fingerprint": row["fingerprint"], "verdict": row["verdict"],
            "passed": bool(row["passed"]), "checks": json.loads(row["checks_json"]),
            "outputs": json.loads(row["outputs_json"]),
            "inputs_sha256": row["inputs_sha256"],
            "evidence_ids": json.loads(row["evidence_ids_json"]),
            "assumption_ids": json.loads(row["assumption_ids_json"]),
            "observed_inputs": json.loads(row["observed_inputs_json"]),
            "audited_at": row["audited_at"],
        }
    except (TypeError, ValueError, KeyError):
        return None


def validate_binding_row(db: Database, row: Any) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
    out: list[dict[str, Any]] = []
    binding_id = row["binding_id"]
    try:
        payload = json.loads(row["payload_json"])
    except (TypeError, ValueError):
        out.append(_diag("binding_modified", "payload_json is not valid JSON",
                         binding_id=binding_id, field="payload_json"))
        return None, out, False
    if not isinstance(payload, dict):
        out.append(_diag("binding_modified", "payload_json is not an object",
                         binding_id=binding_id, field="payload_json"))
        return None, out, False
    schema = payload.get("schema")
    if not isinstance(schema, str) or schema != BINDING_SCHEMA:
        out.append(_diag("binding_schema_unsupported",
                         f"schema is absent, wrong-type, unknown or unsupported: {schema!r}",
                         binding_id=binding_id, field="schema"))
        return None, out, False
    version = payload.get("binding_version")
    if not _is_int(version) or version != 1:
        out.append(_diag("binding_schema_unsupported", "binding_version is not integer 1",
                         binding_id=binding_id, field="binding_version"))
        return None, out, False
    missing_output_ref = "audited_output_ref" not in payload
    if missing_output_ref:
        payload = dict(payload)
        payload["audited_output_ref"] = "__missing_audited_output_ref__"
    reason = _shape_error(payload)
    if reason is not None:
        out.append(_diag("binding_modified", reason, binding_id=binding_id))
        return None, out, False
    if missing_output_ref:
        out.append(_diag("binding_output_missing", "audited_output_ref is absent",
                         binding_id=binding_id, field="audited_output_ref"))
    columns = (
        "binding_id", "schema", "binding_version", "issuer_id", "claim_key", "claim_type",
        "output_key", "output_name", "run_id", "audit_id", "binding_sha256",
        "supersedes_binding_id", "supersession_reason", "created_at", "producer",
    )
    for column in columns:
        if row[column] != payload.get(column):
            out.append(_diag("binding_modified", f"column {column} differs from payload",
                             binding_id=binding_id, field=column))
    digest_payload = {k: v for k, v in payload.items() if k not in {"binding_id", "binding_sha256"}}
    digest = sha256_json(digest_payload)
    if not missing_output_ref and (
        payload["binding_sha256"] != digest or payload["binding_id"] != "MOB-" + digest[:32]
    ):
        out.append(_diag("binding_modified", "binding digest or identifier does not reproduce",
                         binding_id=binding_id, field="binding_sha256"))
    run = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (payload["run_id"],))
    audit_row = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?", (payload["audit_id"],))
    if run is None:
        out.append(_diag("binding_output_missing", f"model_run {payload['run_id']} is missing",
                         binding_id=binding_id, field="run_id"))
    if audit_row is None:
        out.append(_diag("binding_output_missing", f"model_audit {payload['audit_id']} is missing",
                         binding_id=binding_id, field="audit_id"))
    audit = _audit_record_from_row(audit_row) if audit_row is not None else None
    if audit_row is not None and audit is None:
        out.append(_diag("binding_modified", "model_audit JSON is corrupt",
                         binding_id=binding_id, field="audit_id"))
    if run is not None:
        if run["issuer_id"] is None:
            out.append(_diag("binding_output_missing", "model_run issuer is null",
                             binding_id=binding_id, field="run_id"))
        elif run["issuer_id"] != payload["issuer_id"]:
            out.append(_diag("binding_conflict", "model_run issuer differs from binding",
                             binding_id=binding_id, field="issuer_id"))
        try:
            result = json.loads(run["result_json"])
            parsed_inputs = json.loads(run["inputs_json"])
        except (TypeError, ValueError):
            result = None
            parsed_inputs = None
        if result is None or not isinstance(result, dict):
            out.append(_diag("binding_modified", "model_run JSON is corrupt",
                             binding_id=binding_id, field="result_json"))
        else:
            expected_schema = (
                "atlas.fec.model_result.v1" if payload["claim_key"].startswith("dcf.")
                else "atlas.institution.model_result.v1"
            )
            if result.get("schema") != expected_schema:
                out.append(_diag("binding_modified", "model_run result schema differs",
                                 binding_id=binding_id, field="result_json.schema"))
            if result.get("issuer_id") != payload["issuer_id"]:
                out.append(_diag("binding_conflict", "model_run result issuer differs",
                                 binding_id=binding_id, field="result_json.issuer_id"))
            exact = (result.get("exact_outputs") or {}).get(payload["output_name"])
            exact_value = exact.get("value") if isinstance(exact, dict) else exact
            if canonical_decimal(exact_value) != payload["value_exact"]:
                out.append(_diag("binding_modified", "run output differs from binding value",
                                 binding_id=binding_id, field="exact_outputs"))
            if normalize_ts(run["as_of"]) != payload["as_of"]:
                out.append(_diag("binding_conflict", "model_run as_of differs",
                                 binding_id=binding_id, field="as_of"))
            if run["fingerprint"] != payload["model_fingerprint"]:
                out.append(_diag("binding_fingerprint_mismatch", "model_run fingerprint differs",
                                 binding_id=binding_id, field="model_fingerprint"))
        if parsed_inputs is not None and sha256_json(parsed_inputs) != payload["inputs_sha256"]:
            out.append(_diag("binding_modified", "model_run inputs digest differs",
                             binding_id=binding_id, field="inputs_sha256"))
    if audit is not None:
        try:
            audit_sha = sha256_json({
                k: audit[k] for k in (
                    "run_id", "issuer_id", "source_kind", "source_schema", "audit_schema",
                    "audit_version", "model_name", "model_version", "compiler_version",
                    "ir_version", "operator_versions", "fingerprint", "verdict", "passed",
                    "checks", "outputs", "inputs_sha256", "evidence_ids", "assumption_ids",
                    "observed_inputs", "audited_at",
                )
            })
            if audit_sha != audit["audit_sha256"] or audit["audit_id"] != "AUD-" + audit_sha[:24]:
                out.append(_diag("binding_modified", "model_audit digest does not reproduce",
                                 binding_id=binding_id, field="audit_id"))
            if not audit["checks"] or sha256_json(audit["checks"]) != payload["audit_checks_digest"]:
                out.append(_diag("binding_modified", "audit checks digest differs",
                                 binding_id=binding_id, field="audit_checks_digest"))
            if audit["inputs_sha256"] != payload["inputs_sha256"]:
                out.append(_diag("binding_modified", "audit inputs digest differs",
                                 binding_id=binding_id, field="inputs_sha256"))
            if audit["run_id"] != payload["run_id"] or audit["issuer_id"] != payload["issuer_id"]:
                out.append(_diag("binding_conflict", "audit subject differs",
                                 binding_id=binding_id, field="audit_id"))
            for field in ("model_name", "model_version", "compiler_version", "ir_version",
                          "operator_versions"):
                if audit.get(field) != payload.get(field):
                    out.append(_diag("binding_model_mismatch", f"audit {field} differs",
                                     binding_id=binding_id, field=field))
            if audit["fingerprint"] != payload["model_fingerprint"]:
                out.append(_diag("binding_fingerprint_mismatch", "audit fingerprint differs",
                                 binding_id=binding_id, field="model_fingerprint"))
            if (
                audit["verdict"] != payload["audit_verdict"]
                or audit["passed"] != payload["audit_passed"]
                or audit["verdict"] not in PASSING or audit["passed"] is not True
                or payload["audit_verdict"] not in PASSING or payload["audit_passed"] is not True
            ):
                out.append(_diag("binding_audit_failed", "audit verdict is not passing or disagrees",
                                 binding_id=binding_id, field="audit_verdict"))
            outputs = audit.get("outputs") or {}
            obj = outputs.get(payload["output_name"]) if isinstance(outputs, dict) else None
            if not isinstance(obj, dict) or set(obj) != {
                "currency", "output_name", "unit", "value_exact"
            }:
                out.append(_diag("binding_output_missing", "audited output object is missing",
                                 binding_id=binding_id, field="audited_output_ref"))
            else:
                if _audit_digest(obj) != payload["audited_output_digest"]:
                    out.append(_diag("binding_modified", "audited output digest differs",
                                     binding_id=binding_id, field="audited_output_digest"))
                expected_ref = f"run:{payload['run_id']}:output:{payload['output_name']}"
                if not missing_output_ref and payload["audited_output_ref"] != expected_ref:
                    out.append(_diag("binding_modified", "audited_output_ref is inconsistent",
                                     binding_id=binding_id, field="audited_output_ref"))
                if obj.get("value_exact") != payload["value_exact"]:
                    out.append(_diag("binding_value_mismatch", "binding value differs from audit",
                                     binding_id=binding_id, field="value_exact"))
                if obj.get("unit") != payload["unit"] or obj.get("currency") != payload["currency"]:
                    out.append(_diag("binding_unit_mismatch", "binding unit differs from audit",
                                     binding_id=binding_id, field="unit"))
        except (TypeError, ValueError, KeyError):
            out.append(_diag("binding_modified", "model_audit JSON is corrupt",
                             binding_id=binding_id, field="audit_id"))
    return payload, out, True


def _comparison(record: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "value_exact", "unit", "currency", "model_name", "model_version", "compiler_version",
        "ir_version", "operator_versions", "model_fingerprint", "run_id", "audited_output_ref",
        "audited_output_digest", "inputs_sha256", "audit_id", "audit_schema", "audit_version",
        "audit_verdict", "audit_passed", "audit_checks_digest", "audited_at", "evidence_ids",
        "assumption_ids", "issuer_id", "claim_key", "claim_type", "output_key", "output_name",
        "security_id", "period", "as_of",
    )
    return {key: record.get(key) for key in keys}


def verify_model_binding(db: Database, claim: dict[str, Any]) -> dict[str, Any]:
    diagnostics: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    issuer_id = claim.get("issuer_id")
    claim_key = claim.get("key")
    model = claim.get("model") or {}
    ref = claim.get("binding_ref")
    if claim_key not in CATALOG:
        diagnostics.append(_diag("binding_schema_unsupported", f"unknown claim key {claim_key}",
                                 claim_id=claim.get("claim_id"), field="key"))
        checks.append({"name": "authoritative model-output binding resolves", "passed": False,
                       "detail": "unsupported claim key"})
        return {"diagnostics": diagnostics, "checks": checks, "evidence": {}}
    rows = [dict(row) for row in db.query(
        "SELECT * FROM model_output_binding WHERE issuer_id = ? AND claim_key = ? "
        "AND claim_type = 'model_output' ORDER BY created_at ASC, binding_id ASC",
        (issuer_id, claim_key),
    )]
    ref_bound = isinstance(ref, dict) and ref.get("variant") == "bound"
    has_claim_binding = bool(
        ref_bound or claim.get("binding") is not None
        or (isinstance(ref, dict) and ref.get("binding_id")) or model.get("binding_id")
    )
    if ref is not None:
        if not isinstance(ref, dict):
            diagnostics.append(_diag("binding_modified", "binding_ref is not an object",
                                     claim_id=claim.get("claim_id"), field="binding_ref"))
            ref_bound = False
        elif not isinstance(ref.get("schema"), str) or ref.get("schema") != REF_SCHEMA:
            diagnostics.append(_diag("binding_schema_unsupported",
                                     "binding_ref schema is absent, wrong-type, unknown or unsupported",
                                     claim_id=claim.get("claim_id"), field="schema"))
            ref_bound = False
        elif set(ref) != REF_KEYS:
            if "audited_output_ref" not in ref and set(ref) == REF_KEYS - {"audited_output_ref"}:
                diagnostics.append(_diag("binding_output_missing",
                                         "binding_ref audited_output_ref is absent",
                                         claim_id=claim.get("claim_id"),
                                         field="audited_output_ref"))
            else:
                diagnostics.append(_diag("binding_modified", "binding_ref keys differ from schema",
                                         claim_id=claim.get("claim_id"), field="binding_ref"))
        if isinstance(ref, dict) and ref.get("variant") not in {
            "bound", "legacy_unbound", "new_unbound"
        }:
            diagnostics.append(_diag("binding_modified", "binding_ref variant is invalid",
                                     claim_id=claim.get("claim_id"), field="variant"))
    loaded: list[tuple[dict[str, Any], dict[str, Any]]] = []
    supported_ids: list[str] = []
    for row in rows:
        payload, issues, supported = validate_binding_row(db, row)
        if issues:
            diagnostics.extend(issues)
        if payload is not None:
            loaded.append((row, payload))
        if supported:
            supported_ids.append(row["binding_id"])
    invalid_chain: set[str] = set()
    if loaded:
        by_id: dict[str, dict[str, Any]] = {}
        for _row, payload in loaded:
            identifier = payload["binding_id"]
            if identifier in by_id:
                diagnostics.append(_diag("binding_modified", "duplicate binding identifier in rows",
                                         binding_id=identifier))
                invalid_chain.add(identifier)
            else:
                by_id[identifier] = payload
        pred_of: dict[str, str | None] = {}
        for identifier, payload in by_id.items():
            predecessor = payload.get("supersedes_binding_id")
            pred_of[identifier] = predecessor
            if predecessor is not None and predecessor == identifier:
                diagnostics.append(_diag("binding_modified", "binding supersedes itself",
                                         binding_id=identifier,
                                         field="supersedes_binding_id"))
                invalid_chain.add(identifier)
            elif predecessor is not None:
                if predecessor not in by_id:
                    diagnostics.append(_diag("binding_modified",
                                             "supersession predecessor is missing",
                                             binding_id=identifier,
                                             field="supersedes_binding_id"))
                    invalid_chain.add(identifier)
                elif (by_id[predecessor]["issuer_id"], by_id[predecessor]["claim_key"],
                      by_id[predecessor]["claim_type"]) != (
                    payload["issuer_id"], payload["claim_key"], payload["claim_type"]
                ):
                    diagnostics.append(_diag("binding_conflict", "supersession subject differs",
                                             binding_id=identifier,
                                             field="supersedes_binding_id"))
                    invalid_chain.add(identifier)
        # Cycle detection: no candidate from a cyclic chain may be selected.
        for identifier in by_id:
            seen: list[str] = []
            cursor: str | None = identifier
            while cursor in by_id and cursor not in seen:
                seen.append(cursor)
                cursor = pred_of.get(cursor)
            if cursor in seen:
                for node in seen[seen.index(cursor):]:
                    diagnostics.append(_diag("binding_modified", "supersession cycle detected",
                                             binding_id=node, field="supersedes_binding_id"))
                    invalid_chain.add(node)
        successors: dict[str, list[str]] = {}
        for identifier, predecessor in pred_of.items():
            if predecessor is not None and predecessor in by_id and predecessor != identifier:
                successors.setdefault(predecessor, []).append(identifier)
        for predecessor, children in successors.items():
            if len(children) > 1:
                diagnostics.append(_diag("binding_conflict", "supersession chain branches",
                                         binding_id=predecessor,
                                         field="supersedes_binding_id"))
                invalid_chain.add(predecessor)
                invalid_chain.update(children)
        changed = True
        while changed:
            changed = False
            for identifier, predecessor in pred_of.items():
                if identifier not in invalid_chain and predecessor in invalid_chain:
                    invalid_chain.add(identifier)
                    changed = True
    superseded = {
        payload.get("supersedes_binding_id") for _row, payload in loaded
        if payload.get("supersedes_binding_id")
        and payload["binding_id"] not in invalid_chain
    }
    active = [
        payload for _row, payload in loaded
        if payload["binding_id"] not in superseded
        and payload["binding_id"] not in invalid_chain
    ]
    if not rows:
        if has_claim_binding:
            diagnostics.append(_diag("binding_not_authoritative",
                                     "binding exists only in the claim or client input",
                                     claim_id=claim.get("claim_id"), claim_key=claim_key))
        else:
            diagnostics.append(_diag("binding_missing", "no authoritative binding record exists",
                                     claim_id=claim.get("claim_id"), claim_key=claim_key))
    elif not supported_ids:
        pass
    elif not active and not any(
        item.get("code") in {"binding_modified", "binding_conflict", "binding_output_missing"}
        for item in diagnostics
    ):
        diagnostics.append(_diag("binding_not_authoritative",
                                 "no active authoritative binding exists",
                                 claim_id=claim.get("claim_id"), claim_key=claim_key))
    if len(active) > 1:
        comparisons = [_comparison(item) for item in active]
        if all(item == comparisons[0] for item in comparisons[1:]):
            diagnostics.append(_diag("binding_ambiguous",
                                     "multiple identical active bindings have distinct ids",
                                     claim_id=claim.get("claim_id"), claim_key=claim_key))
        else:
            diagnostics.append(_diag("binding_conflict", "active bindings disagree",
                                     claim_id=claim.get("claim_id"), claim_key=claim_key))
    sole = active[0] if len(active) == 1 else None
    if sole is not None:
        expected_period = claim.get("period") or {}
        bound_period = sole["period"]
        if any((expected_period.get(k) or None) != bound_period.get(k) for k in PERIOD_FIELDS):
            diagnostics.append(_diag("binding_conflict", "claim period differs from binding",
                                     claim_id=claim.get("claim_id"), field="period"))
        if normalize_ts(claim.get("cutoff")) != sole["as_of"]:
            diagnostics.append(_diag("binding_conflict", "claim cutoff differs from binding as_of",
                                     claim_id=claim.get("claim_id"), field="as_of"))
        value = canonical_decimal(claim.get("value"))
        if value is None or value != sole["value_exact"]:
            diagnostics.append(_diag("binding_value_mismatch",
                                     f"claim value {claim.get('value')} differs from {sole['value_exact']}",
                                     claim_id=claim.get("claim_id"), field="value"))
        if claim.get("unit") != sole["unit"] or claim.get("currency") != sole["currency"]:
            diagnostics.append(_diag("binding_unit_mismatch", "claim unit or currency differs",
                                     claim_id=claim.get("claim_id"), field="unit"))
        for claim_field, bound_field in (
            ("name", "model_name"), ("version", "model_version"),
            ("compiler_version", "compiler_version"), ("ir_version", "ir_version"),
            ("operator_versions", "operator_versions"),
        ):
            if model.get(claim_field) != sole.get(bound_field):
                diagnostics.append(_diag("binding_model_mismatch",
                                         f"claim model {claim_field} differs from binding",
                                         claim_id=claim.get("claim_id"), field=claim_field))
        if model.get("fingerprint") != sole["model_fingerprint"]:
            diagnostics.append(_diag("binding_fingerprint_mismatch",
                                     "claim fingerprint differs from binding",
                                     claim_id=claim.get("claim_id"), field="fingerprint"))
        if model.get("run_id") != sole["run_id"]:
            diagnostics.append(_diag("binding_conflict", "claim run_id differs from binding",
                                     claim_id=claim.get("claim_id"), field="run_id"))
        if model.get("audit_id") != sole["audit_id"]:
            diagnostics.append(_diag("binding_conflict", "claim audit_id differs from binding",
                                     claim_id=claim.get("claim_id"), field="audit_id"))
        if model.get("audit_schema") != sole["audit_schema"] or (
            model.get("audit_version") != sole["audit_version"]
        ):
            diagnostics.append(_diag("binding_schema_unsupported", "claim audit schema differs",
                                     claim_id=claim.get("claim_id"), field="audit_schema"))
        if model.get("audit_verdict") != sole["audit_verdict"] or (
            model.get("audit_passed") != sole["audit_passed"]
        ) or model.get("audit_passed") is not True:
            diagnostics.append(_diag("binding_audit_failed", "claim audit verdict differs",
                                     claim_id=claim.get("claim_id"), field="audit_verdict"))
        if model.get("audited_output_ref") in (None, ""):
            diagnostics.append(_diag("binding_output_missing",
                                     "claim audited_output_ref is absent",
                                     claim_id=claim.get("claim_id"),
                                     field="audited_output_ref"))
        elif model.get("audited_output_ref") != sole["audited_output_ref"]:
            diagnostics.append(_diag("binding_modified", "claim output ref is inconsistent",
                                     claim_id=claim.get("claim_id"),
                                     field="audited_output_ref"))
        if model.get("audited_output_digest") != sole["audited_output_digest"]:
            diagnostics.append(_diag("binding_modified", "claim output digest differs",
                                     claim_id=claim.get("claim_id"),
                                     field="audited_output_digest"))
        if model.get("binding_id") != sole["binding_id"] or (
            model.get("binding_sha256") != sole["binding_sha256"]
        ):
            diagnostics.append(_diag("binding_conflict", "claim model binding id or digest differs",
                                     claim_id=claim.get("claim_id"), field="binding_id"))
        if sorted(claim.get("assumption_ids") or []) != sole["assumption_ids"]:
            diagnostics.append(_diag("binding_conflict", "claim assumptions differ from binding",
                                     claim_id=claim.get("claim_id"), field="assumption_ids"))
        if isinstance(ref, dict) and set(ref) == REF_KEYS:
            if ref.get("variant") == "bound":
                if ref.get("claim_id") != claim.get("claim_id") or (
                    ref.get("claim_key") != claim_key
                ):
                    diagnostics.append(_diag("binding_conflict", "binding_ref claim identity differs",
                                             claim_id=claim.get("claim_id"), field="binding_ref"))
                if "audited_output_ref" not in ref:
                    diagnostics.append(_diag("binding_output_missing",
                                             "binding_ref audited_output_ref is absent",
                                             claim_id=claim.get("claim_id"),
                                             field="audited_output_ref"))
                elif ref.get("audited_output_ref") != sole["audited_output_ref"]:
                    diagnostics.append(_diag("binding_modified",
                                             "binding_ref audited_output_ref differs",
                                             claim_id=claim.get("claim_id"),
                                             field="audited_output_ref"))
                for ref_field, bound_field, code in (
                    ("binding_id", "binding_id", "binding_conflict"),
                    ("binding_sha256", "binding_sha256", "binding_conflict"),
                    ("model_fingerprint", "model_fingerprint", "binding_conflict"),
                    ("audited_output_digest", "audited_output_digest", "binding_conflict"),
                ):
                    if ref.get(ref_field) != sole[bound_field]:
                        if (ref_field == "audited_output_digest"
                                and any(item.get("code") == "binding_modified"
                                        for item in diagnostics)):
                            continue
                        diagnostics.append(_diag(code,
                                                 f"binding_ref {ref_field} differs",
                                                 claim_id=claim.get("claim_id"),
                                                 field=ref_field))
                if ref.get("resolver") != RESOLVER or ref.get("binding_status") != "resolved" \
                        or ref.get("binding_diagnostic") is not None:
                    diagnostics.append(_diag("binding_modified", "binding_ref fields are invalid",
                                             claim_id=claim.get("claim_id"), field="binding_ref"))
            elif ref.get("variant") in {"new_unbound", "legacy_unbound"}:
                diagnostics.append(_diag("binding_conflict",
                                         "unbound binding_ref contradicts authoritative record",
                                         claim_id=claim.get("claim_id"), field="binding_ref"))
    elif ref_bound and rows and supported_ids and not any(
        item.get("code") in {
            "binding_conflict", "binding_modified", "binding_ambiguous",
            "binding_output_missing", "binding_schema_unsupported",
        }
        for item in diagnostics
    ):
        diagnostics.append(_diag("binding_conflict", "bound reference has no sole active candidate",
                                 claim_id=claim.get("claim_id"), field="binding_ref"))
    passed = not diagnostics
    checks.append({
        "name": "authoritative model-output binding resolves",
        "passed": passed,
        "detail": "authoritative binding matches the claim" if passed else "binding refused",
    })
    evidence: dict[str, Any] = {}
    if sole is not None:
        evidence = {
            "binding_id": sole["binding_id"], "binding_sha256": sole["binding_sha256"],
            "model_fingerprint": sole["model_fingerprint"], "run_id": sole["run_id"],
            "audited_output_ref": sole["audited_output_ref"],
            "audited_output_digest": sole["audited_output_digest"],
            "audit_id": sole["audit_id"], "audit_verdict": sole["audit_verdict"],
            "binding_status": "resolved",
        }
    elif isinstance(ref, dict) and ref.get("variant") in {"new_unbound", "legacy_unbound"}:
        evidence = {"binding_status": "unavailable", "binding_diagnostic": "binding_missing"}
    return {"diagnostics": diagnostics, "checks": checks, "evidence": evidence}
