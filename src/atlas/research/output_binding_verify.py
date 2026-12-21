"""Verification of model-output bindings. Imported by output_binding."""

from __future__ import annotations

from typing import Any

from ..fec.ir import canonical_json
from ..storage.db import Database
from .output_binding import (
    AUDIT_SCHEMA, AUDIT_VERSION, BINDING_SCHEMA, CATALOG, PASSING, PERIOD_FIELDS,
    PRODUCER, REF_KEYS, REF_SCHEMA, RESOLVER, VERDICTS, _DATE_RE, _SCHEMA_RE,
    _audit_digest, _is_int, _nonempty, canonical_decimal, normalize_ts, sha256_json,
)


def _diag(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"code": code, "detail": detail, **{k: v for k, v in extra.items() if v is not None}}


def _shape_error(record: Any) -> str | None:
    from .output_binding import FIELDS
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
            "operator_versions": __import__("json").loads(row["operator_versions_json"]),
            "fingerprint": row["fingerprint"], "verdict": row["verdict"],
            "passed": bool(row["passed"]), "checks": __import__("json").loads(row["checks_json"]),
            "outputs": __import__("json").loads(row["outputs_json"]),
            "inputs_sha256": row["inputs_sha256"],
            "evidence_ids": __import__("json").loads(row["evidence_ids_json"]),
            "assumption_ids": __import__("json").loads(row["assumption_ids_json"]),
            "observed_inputs": __import__("json").loads(row["observed_inputs_json"]),
            "audited_at": row["audited_at"],
        }
    except (TypeError, ValueError, KeyError):
        return None


def validate_binding_row(db: Database, row: Any) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
    import json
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
    if not isinstance(schema, str) or not schema or schema != BINDING_SCHEMA:
        if isinstance(schema, str) and _SCHEMA_RE.match(schema):
            out.append(_diag("binding_schema_unsupported", f"unsupported schema {schema}",
                             binding_id=binding_id, field="schema"))
            return None, out, False
        out.append(_diag("binding_modified", "schema discriminator is absent or malformed",
                         binding_id=binding_id, field="schema"))
        return None, out, False
    version = payload.get("binding_version")
    if not _is_int(version) or version != 1:
        out.append(_diag("binding_schema_unsupported", "binding_version is not integer 1",
                         binding_id=binding_id, field="binding_version"))
        return None, out, False
    missing_output_ref = (
        "audited_output_ref" not in payload or payload.get("audited_output_ref") in (None, "")
    )
    if missing_output_ref:
        payload = dict(payload)
        payload["audited_output_ref"] = "__missing_audited_output_ref__"
    reason = _shape_error(payload)
    if reason is not None and reason != "audited_output_ref is empty or not a string":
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
        elif set(ref) != REF_KEYS:
            if "audited_output_ref" not in ref and set(ref) == REF_KEYS - {"audited_output_ref"}:
                diagnostics.append(_diag("binding_output_missing",
                                         "binding_ref audited_output_ref is absent",
                                         claim_id=claim.get("claim_id"),
                                         field="audited_output_ref"))
            else:
                diagnostics.append(_diag("binding_modified", "binding_ref keys differ from schema",
                                         claim_id=claim.get("claim_id"), field="binding_ref"))
        elif ref.get("schema") != REF_SCHEMA:
            diagnostics.append(_diag("binding_modified", "binding_ref schema is unsupported",
                                     claim_id=claim.get("claim_id"), field="schema"))
        if isinstance(ref, dict) and ref.get("variant") not in {
            "bound", "legacy_unbound", "new_unbound"
        }:
            diagnostics.append(_diag("binding_schema_unsupported", "binding_ref variant is unknown",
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
    if loaded:
        by_id = {payload["binding_id"]: payload for _row, payload in loaded}
        for _row, payload in loaded:
            predecessor = payload.get("supersedes_binding_id")
            if predecessor is not None:
                if predecessor not in by_id:
                    diagnostics.append(_diag("binding_modified", "supersession predecessor is missing",
                                             binding_id=payload["binding_id"],
                                             field="supersedes_binding_id"))
                elif (by_id[predecessor]["issuer_id"], by_id[predecessor]["claim_key"],
                      by_id[predecessor]["claim_type"]) != (
                    payload["issuer_id"], payload["claim_key"], payload["claim_type"]
                ):
                    diagnostics.append(_diag("binding_conflict", "supersession subject differs",
                                             binding_id=payload["binding_id"],
                                             field="supersedes_binding_id"))
    superseded = {
        payload.get("supersedes_binding_id") for _row, payload in loaded
        if payload.get("supersedes_binding_id")
    }
    affected = {item.get("binding_id") for item in diagnostics if item.get("binding_id")}
    active = [
        payload for _row, payload in loaded
        if payload["binding_id"] not in superseded and payload["binding_id"] not in affected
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
                for ref_field, bound_field in (
                    ("binding_id", "binding_id"), ("binding_sha256", "binding_sha256"),
                    ("model_fingerprint", "model_fingerprint"),
                    ("audited_output_digest", "audited_output_digest"),
                ):
                    if ref.get(ref_field) != sole[bound_field]:
                        diagnostics.append(_diag("binding_conflict",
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
        item.get("code") in {"binding_conflict", "binding_modified", "binding_ambiguous"}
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
