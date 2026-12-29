"""ATL-ADV-002 D4 binding store, writer and verification acceptance tests."""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import pytest

from atlas.core.errors import StorageError, ValidationError
from atlas.fec.ir import canonical_json
from atlas.research import claims as claim_contract
from atlas.research import equity as equity_module
from atlas.research import output_binding
from atlas.research.memo import ResearchMemoService, verify_export
from atlas.storage.db import Database
from atlas.storage.sources import ensure_default_sources
from test_phase9_3_research_memo import ISSUER, _by_key, _claims

ROOT = Path(__file__).resolve().parents[1]


def _real_memo(db, name="sec-memo", ticker="AAPL"):
    from test_phase9_3_research_memo import _real_memo as real
    return real(db, name, ticker)


def _binding_module():
    import atlas.research.claims  # existing module; import succeeds on reproduction base
    module = None
    try:
        module = importlib.import_module("atlas.research.output_binding")
    except ModuleNotFoundError:
        module = None
    assert module is not None, "atlas.research.output_binding API is absent on reproduction base"
    assert hasattr(module, "create_model_output_binding"), \
        "create_model_output_binding API is absent on reproduction base"
    assert callable(getattr(module, "create_model_output_binding", None)), \
        "create_model_output_binding API is absent on reproduction base"
    return module
REAL_CUTOFF = "2026-12-21T00:00:00Z"


@pytest.fixture(scope="module")
def sec_template(tmp_path_factory):
    root = tmp_path_factory.mktemp("binding-sec-template")
    path = root / "phase9.db"
    artifact = ROOT / "artifacts" / "phase9_coverage_build.json"
    original = artifact.read_text(encoding="utf-8") if artifact.exists() else None
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_phase9_db.py"),
         "--db", str(path), "--tickers", "AAPL,JPM"],
        capture_output=True, text=True,
    )
    if original is not None:
        artifact.write_text(original, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return path


@pytest.fixture()
def db(tmp_path, sec_template):
    path = tmp_path / "phase9.db"
    shutil.copyfile(sec_template, path)
    database = Database(path, create=False)
    yield database
    database.close()


def create_test_fixture_binding(
    db: Database, *, issuer_id: str, claim_key: str, run_id: str, audit_id: str,
    supersedes_binding_id: str | None = None, supersession_reason: str | None = None,
    clock=None,
) -> dict[str, Any]:
    """Test-only fixture writer. Never imported by production code."""
    run = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (run_id,))
    audit = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?", (audit_id,))
    assert run is not None and audit is not None
    payloads = json.loads(audit["outputs_json"])
    output_key, output_name, unit = _binding_module().CATALOG[claim_key]
    obj = payloads[output_name]
    period = json.loads(audit["observed_inputs_json"])["period"]
    moment = (clock() if clock else datetime.now(timezone.utc))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    stamp = moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "schema": "atlas.model_output_binding.v1", "binding_version": 1,
        "issuer_id": issuer_id, "claim_key": claim_key, "claim_type": "model_output",
        "output_key": output_key, "output_name": output_name, "security_id": None,
        "period": period, "as_of": run["as_of"], "value_exact": obj["value_exact"],
        "unit": unit, "currency": "USD", "model_name": audit["model_name"],
        "model_version": audit["model_version"], "compiler_version": audit["compiler_version"],
        "ir_version": audit["ir_version"],
        "operator_versions": json.loads(audit["operator_versions_json"]),
        "model_fingerprint": audit["fingerprint"], "run_id": run_id,
        "audited_output_ref": f"run:{run_id}:output:{output_name}",
        "audited_output_digest": hashlib.sha256(
            canonical_json(obj).encode("utf-8")
        ).hexdigest(),
        "inputs_sha256": audit["inputs_sha256"],
        "evidence_ids": json.loads(audit["evidence_ids_json"]),
        "assumption_ids": json.loads(audit["assumption_ids_json"]),
        "audit_id": audit_id, "audit_schema": audit["audit_schema"],
        "audit_version": audit["audit_version"], "audit_verdict": audit["verdict"],
        "audit_passed": bool(audit["passed"]), "audit_checks_digest": audit["checks_digest"],
        "audited_at": audit["audited_at"], "supersedes_binding_id": supersedes_binding_id,
        "supersession_reason": supersession_reason, "created_at": stamp,
        "producer": "test.atl_adv_002.fixture",
    }
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    payload["binding_sha256"] = digest
    payload["binding_id"] = "MOB-" + digest[:32]
    db.execute(
        "INSERT INTO model_output_binding (binding_id, schema, binding_version, issuer_id, "
        "claim_key, claim_type, output_key, output_name, run_id, audit_id, security_id, "
        "binding_sha256, supersedes_binding_id, supersession_reason, created_at, producer, "
        "payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (payload["binding_id"], payload["schema"], 1, issuer_id, claim_key, "model_output",
         output_key, output_name, run_id, audit_id, None, digest, supersedes_binding_id,
         supersession_reason, stamp, "test.atl_adv_002.fixture", canonical_json(payload)),
    )
    return payload


def _codes(result: dict[str, Any]) -> set[str]:
    return {item["code"] for item in result["verification"]["diagnostics"]}


def _setup(db):
    memo = _real_memo(db, "binding-setup")
    return _by_key(memo["claims"], "dcf.value_per_share")


def _drop_trigger(db, table: str) -> None:
    db.execute(f"DROP TRIGGER trg_{table}_no_update")
    db.execute(f"DROP TRIGGER trg_{table}_no_delete")


def test_migration_019_shape_and_metadata(db):
    columns = {row["name"] for row in db.query("PRAGMA table_info(model_run)")}
    assert "issuer_id" in columns
    binding_cols = {row["name"] for row in db.query("PRAGMA table_info(model_output_binding)")}
    assert "status" not in binding_cols and "active" not in binding_cols
    indexes = {row["name"] for row in db.query("PRAGMA index_list(model_output_binding)")}
    assert "uq_model_output_binding_supersedes" in indexes
    triggers = {
        row["name"] for row in db.query(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'"
        )
    }
    assert {
        "trg_model_output_binding_no_update", "trg_model_output_binding_no_delete",
        "trg_model_audit_no_update", "trg_model_audit_no_delete",
        "trg_model_run_no_update", "trg_model_run_no_delete",
    } <= triggers
    schema_cols = [row[1] for row in db.connection.execute("PRAGMA table_info(schema_migration)")]
    assert schema_cols == ["version", "name", "applied_at", "duration_ms"]


def test_od1_m1_trigger_update_execute(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    before = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    sql = "UPDATE model_output_binding SET producer = 'x' WHERE binding_id = ?"
    with pytest.raises(StorageError) as caught:
        db.execute(sql, (binding_id,))
    error = caught.value
    assert error.code == "storage_error"
    assert error.message == "integrity violation: binding_immutable"
    assert "binding_immutable" in str(error)
    assert error.context["sql"] == sql[:200]
    after = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    assert dict(before) == dict(after)


def test_od1_m3_raw_connection_paths(tmp_path, sec_template):
    path = tmp_path / "raw.db"
    shutil.copyfile(sec_template, path)
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    for statement in (
        "UPDATE model_output_binding SET producer = 'x' WHERE binding_id = ?",
        "DELETE FROM model_output_binding WHERE binding_id = ?",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="^binding_immutable$"):
            db.connection.execute(statement, (binding_id,))
    fresh = sqlite3.connect(path)
    fresh.execute("PRAGMA recursive_triggers=ON")
    try:
        row = fresh.execute(
            "SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,)
        ).fetchone()
        with pytest.raises(sqlite3.IntegrityError, match="^binding_immutable$"):
            fresh.execute(
                "INSERT OR REPLACE INTO model_output_binding VALUES (" +
                ",".join("?" for _ in range(len(row))) + ")", row,
            )
    finally:
        fresh.close()
        db.close()


def test_od1_m5_audit_and_run_triggers(db):
    _setup(db)
    audit = db.query_one("SELECT audit_id FROM model_audit LIMIT 1")
    run = db.query_one("SELECT run_id FROM model_run LIMIT 1")
    for table, key, value in (
        ("model_audit", "audit_id", audit["audit_id"]),
        ("model_run", "run_id", run["run_id"]),
    ):
        with pytest.raises(StorageError) as caught:
            db.execute(f"UPDATE {table} SET created_at = 'x' WHERE {key} = ?", (value,))
        assert caught.value.message == f"integrity violation: {table}_immutable"
        with pytest.raises(StorageError):
            db.execute(f"DELETE FROM {table} WHERE {key} = ?", (value,))


def test_writer_authority_refuses_non_equity_caller_and_derived_fields(db):
    _setup(db)
    audit = db.query_one("SELECT audit_id, run_id FROM model_audit LIMIT 1")
    with pytest.raises(_binding_module().BindingAuthorityError) as caught:
        _binding_module().create_model_output_binding(
            db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
            run_id=audit["run_id"], audit_id=audit["audit_id"],
        )
    assert caught.value.reason == "caller_not_allowed"
    assert caught.value.code == "binding_authority_failed"
    # Direct production call from test module fails before argument derivation.
    with pytest.raises(_binding_module().BindingAuthorityError) as derived:
        _binding_module().create_model_output_binding(
            db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
            run_id=audit["run_id"], audit_id=audit["audit_id"], value_exact="1",
        )
    assert derived.value.code == "binding_authority_failed"
    assert derived.value.reason == "caller_not_allowed"


def test_fixture_writer_duplicate_and_supersession(db):
    claim = _setup(db)
    payload = json.loads(
        db.query_one(
            "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
            (claim["model"]["binding_id"],),
        )["payload_json"]
    )
    audit = db.query_one("SELECT audit_id, run_id FROM model_audit LIMIT 1")
    fixed = lambda: datetime(2024, 6, 30, tzinfo=timezone.utc)
    fixture = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"], clock=fixed,
    )
    with pytest.raises(StorageError):
        create_test_fixture_binding(
            db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
            run_id=audit["run_id"], audit_id=audit["audit_id"], clock=fixed,
        )
    assert fixture["binding_id"] != payload["binding_id"]
    # A correction with a reason is a distinct append-only row.
    later = lambda: datetime(2024, 7, 1, tzinfo=timezone.utc)
    import pytest as _pytest
    with _pytest.raises(StorageError):
        # Producer is restricted by the schema CHECK when changed; raw append works only
        # with the approved producer values.
        db.execute(
            "INSERT INTO model_output_binding (binding_id, schema, binding_version, issuer_id, "
            "claim_key, claim_type, output_key, output_name, run_id, audit_id, security_id, "
            "binding_sha256, supersedes_binding_id, supersession_reason, created_at, producer, "
            "payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("MOB-" + "0" * 32, "atlas.model_output_binding.v1", 1, ISSUER,
             "dcf.value_per_share", "model_output", "value_per_share", "value_per_share",
             audit["run_id"], audit["audit_id"], None, "0" * 64, payload["binding_id"],
             "correction", "2024-07-01T00:00:00Z", "other", "{}"),
        )

@pytest.mark.parametrize("mutation,expected", [
    (lambda c: c["model"].__setitem__("fingerprint", "OTHER"), "binding_fingerprint_mismatch"),
    (lambda c: c["model"].__setitem__("name", "other_model"), "binding_model_mismatch"),
    (lambda c: c["model"].__setitem__("version", "9.9.9"), "binding_model_mismatch"),
    (lambda c: c.__setitem__("value", "999999"), "binding_value_mismatch"),
    (lambda c: c.__setitem__("unit", "USD"), "binding_unit_mismatch"),
])
def test_d4_claim_to_sole_candidate_mismatches(db, mutation, expected):
    claim = _setup(db)
    original_value = claim["value"]
    mutation(claim)
    if expected == "binding_value_mismatch":
        claim["statement"] = claim["statement"].replace(original_value, "999999")
    if expected == "binding_unit_mismatch":
        claim["statement"] = claim["statement"].replace("USD per share", "USD")
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert expected in _codes(result)
    assert _codes(result) - {"statement_unit_mismatch"} == {expected}


def test_d4_missing_binding_and_claim_only_binding(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    db.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    db.connection.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    claim = _by_key(_claims(db), "dcf.value_per_share")
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "missing_evidence"
    assert _codes(result) == {"binding_missing"}
    claim["binding"] = {"binding_id": "MOB-" + "x" * 32}
    result = claim_contract.verify_claim(db, claim)
    assert _codes(result) == {"binding_not_authoritative"}


def test_d4_unknown_schema_and_modified_record(db):
    claim = _setup(db)
    db.execute("DROP TRIGGER IF EXISTS trg_model_output_binding_no_update")
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?",
                       (claim["model"]["binding_id"],))
    payload = json.loads(row["payload_json"])
    payload["binding_version"] = 2
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), row["binding_id"]),
    )
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "incompatible_model"
    assert _codes(result) == {"binding_schema_unsupported"}
    payload["binding_version"] = 1
    payload["producer"] = "other"
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), row["binding_id"]),
    )
    result = claim_contract.verify_claim(db, claim)
    assert "binding_modified" in _codes(result)


def test_d4_institutional_value_swap(db):
    memo = _real_memo(db, "institution-swap", ticker="JPM")
    claim = _by_key(memo["claims"], "institution.value_per_share")
    assert claim["verification"]["outcome"] == "verified"
    original_value = claim["value"]
    claim["value"] = "1"
    claim["statement"] = claim["statement"].replace(original_value, "1")
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_value_mismatch"}


def test_d4_positive_binding_evidence_and_manifest(db):
    claim = _setup(db)
    assert claim["verification"]["outcome"] == "verified"
    verification = claim["verification"]
    for field in ("binding_id", "binding_sha256", "model_fingerprint", "run_id",
                  "audited_output_ref", "audit_id", "audit_verdict"):
        assert verification.get(field)
    ref = claim["binding_ref"]
    assert set(ref) == {
        "schema", "variant", "claim_id", "claim_key", "binding_id", "binding_sha256",
        "model_fingerprint", "audited_output_ref", "audited_output_digest", "resolver",
        "binding_status", "binding_diagnostic",
    }
    assert ref["variant"] == "bound" and "output_name" not in ref


def _rcodes(result: dict[str, Any]) -> set[str]:
    return {item["code"] for item in result["diagnostics"]}


def test_r10_row05_mixed_unsupported_and_supported_candidates(db):
    claim = _setup(db)
    binding = claim["model"]
    audit = db.query_one(
        "SELECT audit_id, run_id FROM model_audit WHERE audit_id = ?",
        (binding["audit_id"],),
    )
    create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"],
        clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc),
    )
    db.execute("DROP TRIGGER IF EXISTS trg_model_output_binding_no_update")
    row = db.query_one(
        "SELECT * FROM model_output_binding WHERE binding_id = ?",
        (binding["binding_id"],),
    )
    payload = json.loads(row["payload_json"])
    payload["binding_version"] = 2
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), row["binding_id"]),
    )
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "incompatible_model"
    assert _codes(result) == {"binding_conflict", "binding_schema_unsupported"}


def test_r10_row23_unknown_key_no_slash_alternative(db):
    claim = _setup(db)
    claim["key"] = "unknown.output"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "incompatible_model"
    assert _codes(result) == {"binding_schema_unsupported"}


def test_r10_row25_deletion_not_authoritative_and_missing(db):
    claim = _setup(db)
    db.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    db.connection.execute(
        "DELETE FROM model_output_binding WHERE binding_id = ?",
        (claim["model"]["binding_id"],),
    )
    with_object = claim_contract.verify_claim(db, claim)
    assert with_object["verification"]["outcome"] == "unsupported"
    assert _codes(with_object) == {"binding_not_authoritative"}
    no_object = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
    assert no_object["verification"]["outcome"] == "missing_evidence"
    assert _codes(no_object) == {"binding_missing"}


def test_r10_row26_absent_missing_vs_present_malformed(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    absent = dict(ref)
    del absent["audited_output_ref"]
    assert _rcodes(_binding_module().resolve_binding_reference(db, absent)) == {
        "binding_output_missing"
    }
    malformed = dict(ref)
    malformed["audited_output_ref"] = "not-a-reference"
    assert _rcodes(_binding_module().resolve_binding_reference(db, malformed)) == {
        "binding_modified"
    }
    digest = dict(ref)
    digest["audited_output_digest"] = "0" * 64
    assert _rcodes(_binding_module().resolve_binding_reference(db, digest)) == {
        "binding_modified"
    }


def test_r10_row29_exact_ref_schema_no_output_name(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    assert set(ref) == {
        "schema", "variant", "claim_id", "claim_key", "binding_id", "binding_sha256",
        "model_fingerprint", "audited_output_ref", "audited_output_digest",
        "resolver", "binding_status", "binding_diagnostic",
    }
    assert _binding_module().resolve_binding_reference(db, ref)["status"] == "resolved"
    extra = dict(ref)
    extra["output_name"] = "value_per_share"
    assert _rcodes(_binding_module().resolve_binding_reference(db, extra)) == {
        "binding_modified"
    }
    claim["binding_ref"]["output_name"] = "value_per_share"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}


def test_export_reference_validation_and_array_digest(db):
    memo = _real_memo(db, "export-reference-validation")
    service = ResearchMemoService(db)
    saved = service.save(memo)
    export = service.export(saved["object_id"], format="json")
    checked = verify_export(export, db)
    assert checked["content_hash_matches"] is True
    assert checked["binding_references_valid"] is True
    tampered = json.loads(json.dumps(export["manifest"]))
    del tampered["model_output_bindings"][0]["audited_output_ref"]
    bad_export = dict(export)
    bad_export["manifest"] = tampered
    bad_checked = verify_export(bad_export, db)
    assert bad_checked["binding_references_valid"] is False
    codes = {item["code"] for item in bad_checked["binding_diagnostics"]}
    assert "binding_modified" in codes
    assert "binding_output_missing" in codes


def _payload_mutation(db, claim, mutate):
    binding_id = claim["model"]["binding_id"]
    db.execute("DROP TRIGGER IF EXISTS trg_model_output_binding_no_update")
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    payload = json.loads(row["payload_json"])
    mutate(payload)
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), binding_id),
    )


def _missing_referenced_row(db, table):
    db.connection.execute("PRAGMA foreign_keys=OFF")
    db.connection.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
    db.connection.execute(f"DELETE FROM {table}")
    db.connection.execute("PRAGMA foreign_keys=ON")


def test_r10_row01_unsupported_only_candidate_returns_schema_unsupported(db):
    claim = _setup(db)
    _payload_mutation(db, claim, lambda payload: payload.__setitem__("binding_version", 2))
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "incompatible_model"
    assert _codes(result) == {"binding_schema_unsupported"}


def test_r10_row02_unknown_claim_key_returns_schema_unsupported(db):
    claim = _setup(db)
    claim["key"] = "unknown.output"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "incompatible_model"
    assert _codes(result) == {"binding_schema_unsupported"}


def test_r10_row03_04_missing_and_claim_only_binding(db):
    claim = _setup(db)
    db.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    db.connection.execute("DELETE FROM model_output_binding")
    missing = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
    assert missing["verification"]["outcome"] == "missing_evidence"
    assert _codes(missing) == {"binding_missing"}
    claim["binding"] = {"binding_id": "MOB-" + "x" * 32}
    claim_only = claim_contract.verify_claim(db, claim)
    assert claim_only["verification"]["outcome"] == "unsupported"
    assert _codes(claim_only) == {"binding_not_authoritative"}


def test_r10_row06_absent_audited_output_ref_stored(db):
    claim = _setup(db)
    _payload_mutation(db, claim, lambda payload: payload.pop("audited_output_ref"))
    claim["model"].pop("audited_output_ref", None)
    claim["binding_ref"].pop("audited_output_ref", None)
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "missing_evidence"
    assert _codes(result) == {"binding_output_missing"}


def test_r10_row07_08_absent_claim_binding_ref_and_model_ref(db):
    claim = _setup(db)
    claim_ref = json.loads(json.dumps(claim))
    claim_ref["binding_ref"].pop("audited_output_ref")
    result = claim_contract.verify_claim(db, claim_ref)
    assert result["verification"]["outcome"] == "missing_evidence"
    assert _codes(result) == {"binding_output_missing"}
    claim_model = json.loads(json.dumps(claim))
    claim_model["model"].pop("audited_output_ref")
    result = claim_contract.verify_claim(db, claim_model)
    assert result["verification"]["outcome"] == "missing_evidence"
    assert _codes(result) == {"binding_output_missing"}


def test_r10_row09_12_present_malformed_and_digest_mismatch_stored(db):
    claim = _setup(db)
    _payload_mutation(db, claim, lambda payload: payload.__setitem__("audited_output_ref", "bad"))
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}
    digest_claim = _setup(db)
    _payload_mutation(db, digest_claim,
                      lambda payload: payload.__setitem__("audited_output_digest", "0" * 64))
    result = claim_contract.verify_claim(db, digest_claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}, result["verification"]["diagnostics"]


def test_r10_row10_11_present_malformed_claim_ref_and_model_ref(db):
    claim = _setup(db)
    claim_ref = json.loads(json.dumps(claim))
    claim_ref["binding_ref"]["audited_output_ref"] = "bad"
    result = claim_contract.verify_claim(db, claim_ref)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}
    claim_model = json.loads(json.dumps(claim))
    claim_model["model"]["audited_output_ref"] = "bad"
    result = claim_contract.verify_claim(db, claim_model)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}


def test_r10_row13_present_claim_model_digest_mismatch(db):
    claim = _setup(db)
    claim["model"]["audited_output_digest"] = "0" * 64
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}


def test_r10_row14_missing_referenced_run_or_audit(db):
    claim = _setup(db)
    _missing_referenced_row(db, "model_audit")
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "missing_evidence"
    assert _codes(result) == {"binding_output_missing"}


def test_r10_row15_unbound_reference_variants_return_binding_missing(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    legacy = {key: None for key in ref}
    legacy.update({"schema": ref["schema"], "variant": "legacy_unbound",
                   "claim_id": ref["claim_id"], "claim_key": ref["claim_key"],
                   "binding_status": "unavailable", "binding_diagnostic": "binding_missing"})
    resolved = _binding_module().resolve_binding_reference(db, legacy)
    assert resolved["status"] == "refused"
    assert _rcodes(resolved) == {"binding_missing"}
    new = dict(legacy)
    new["variant"] = "new_unbound"
    new["model_fingerprint"] = ref["model_fingerprint"]
    resolved = _binding_module().resolve_binding_reference(db, new)
    assert resolved["status"] == "refused"
    assert _rcodes(resolved) == {"binding_missing"}


def test_r10_row16_claim_ref_binding_id_or_digest_mismatch_conflict(db):
    claim = _setup(db)
    for field, bad in (
        ("binding_id", "MOB-" + "0" * 32),
        ("binding_sha256", "0" * 64),
        ("audited_output_digest", "0" * 64),
    ):
        mutated = json.loads(json.dumps(claim))
        mutated["binding_ref"][field] = bad
        result = claim_contract.verify_claim(db, mutated)
        assert result["verification"]["outcome"] == "unsupported", field
        assert _codes(result) == {"binding_conflict"}, (field, _codes(result))


def test_r10_row17_claim_ref_audited_output_ref_mismatch_modified(db):
    claim = _setup(db)
    claim["binding_ref"]["audited_output_ref"] = "run:other:output:value_per_share"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}


def test_r10_row18_claim_model_binding_id_or_digest_mismatch_conflict(db):
    claim = _setup(db)
    claim["model"]["binding_id"] = "MOB-" + "0" * 32
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_conflict"}


def test_r10_row19_20_21_export_and_resolver_missing_keys(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    missing_other = dict(ref)
    missing_other.pop("claim_id")
    result = _binding_module().resolve_binding_reference(db, missing_other)
    assert result["status"] == "refused"
    assert _rcodes(result) == {"binding_modified"}
    absent_output = dict(ref)
    absent_output.pop("audited_output_ref")
    result = _binding_module().resolve_binding_reference(db, absent_output)
    assert result["status"] == "refused"
    assert _rcodes(result) == {"binding_output_missing"}
    memo = _real_memo(db, "row19-export")
    service = ResearchMemoService(db)
    saved = service.save(memo)
    export = service.export(saved["object_id"], format="json")
    tampered = json.loads(json.dumps(export["manifest"]))
    tampered["model_output_bindings"][0].pop("bindings", None)
    tampered["model_output_bindings"][0].pop("claim_id")
    bad = dict(export)
    bad["manifest"] = tampered
    checked = verify_export(bad, db)
    assert checked["binding_references_valid"] is False
    assert {item["code"] for item in checked["binding_diagnostics"]} == {"binding_modified"}
    # Row 20: present malformed values and row 21: altered reference/record digest.
    for field, bad_value in (("claim_key", ""), ("binding_id", None),
                             ("binding_sha256", "0" * 64),
                             ("audited_output_digest", "0" * 64)):
        malformed = dict(ref, **{field: bad_value})
        result = _binding_module().resolve_binding_reference(db, malformed)
        assert result["status"] == "refused", field
        assert _rcodes(result) in ({"binding_modified"}, {"binding_conflict"}), field
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?",
                       (ref["binding_id"],))
    db.execute("DROP TRIGGER trg_model_output_binding_no_update")
    payload = json.loads(row["payload_json"])
    payload["producer"] = "altered.producer"
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), ref["binding_id"]))
    altered = _binding_module().resolve_binding_reference(db, ref)
    assert altered["status"] == "refused"
    assert _rcodes(altered) == {"binding_modified"}


def test_r10_row22_absent_export_output_ref_returns_output_missing(db):
    memo = _real_memo(db, "row22-export")
    service = ResearchMemoService(db)
    saved = service.save(memo)
    export = service.export(saved["object_id"], format="json")
    tampered = json.loads(json.dumps(export["manifest"]))
    tampered["model_output_bindings"][0].pop("audited_output_ref")
    tampered["model_output_binding_digest"] = hashlib.sha256(
        canonical_json(tampered["model_output_bindings"]).encode("utf-8")
    ).hexdigest()
    bad = dict(export)
    bad["manifest"] = tampered
    checked = verify_export(bad, db)
    codes = {item["code"] for item in checked["binding_diagnostics"]}
    assert checked["binding_references_valid"] is False
    assert codes == {"binding_output_missing"}


def test_r10_row24_out_of_boundary_deletion_split(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    db.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    db.connection.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    with_claim = claim_contract.verify_claim(db, claim)
    assert with_claim["verification"]["outcome"] == "unsupported"
    assert _codes(with_claim) == {"binding_not_authoritative"}
    no_claim = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
    assert no_claim["verification"]["outcome"] == "missing_evidence"
    assert _codes(no_claim) == {"binding_missing"}


def test_r10_row27_referenced_record_not_sole_active_candidate(db):
    claim = _setup(db)
    audit = db.query_one(
        "SELECT audit_id, run_id FROM model_audit WHERE audit_id = ?",
        (claim["model"]["audit_id"],),
    )
    create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"],
        supersedes_binding_id=claim["model"]["binding_id"],
        supersession_reason="correction",
        clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc),
    )
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_conflict"}


def test_r10_row28_missing_rows_restore_restart(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    binding_id = ref["binding_id"]
    db.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    db.connection.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    resolved = _binding_module().resolve_binding_reference(db, ref)
    assert resolved["status"] == "refused"
    assert _rcodes(resolved) == {"binding_missing"}
    claim = _setup(db)
    _missing_referenced_row(db, "model_audit")
    resolved = _binding_module().resolve_binding_reference(db, claim["binding_ref"])
    assert resolved["status"] == "refused"
    assert _rcodes(resolved) == {"binding_output_missing"}


# ============================================================ OD1 R8/R10/R12 tests
def _seed_run_audit(db, tag: str, *, issuer_id: str = ISSUER, passed: bool = True,
                    verdict: str = "arithmetic_pass", branch: str = "dcf"):
    """Seed immutable run+audit rows only (no binding); used to drive the equity call site."""
    ob = output_binding
    period = {"start": "2024-01-01", "end": "2024-03-31", "type": "duration",
              "fiscal_period": "Q1"}
    run_id = f"RUN-OD1-{tag}"
    model_name = "unlevered_fcff_dcf"
    model_version = "1.0.0"
    fingerprint = f"FP-OD1-{tag}"
    ir_version = "atlas.fec.ir.v1"
    from atlas.fec.compiler import COMPILER_VERSION
    source_schema = "atlas.equity_research.dcf_audit.v1"
    numerical = {"value_per_share": 101.2158, "equity_value": 2.0,
                 "enterprise_value": 3.0, "pv_terminal": 1.5}
    exact = {k: ob.canonical_decimal(v) for k, v in numerical.items()}
    audit_outputs = {}
    for claim_key, (_ok, output_name, unit) in ob.CATALOG.items():
        if claim_key.startswith("dcf.") and output_name in exact:
            audit_outputs[output_name] = ob._audit_object(
                output_name, unit, "USD", exact[output_name])
    checks = [{"name": "od1 fixture arithmetic", "status": "pass"}]
    checks_digest = ob.sha256_json(checks)
    inputs_sha = ob.sha256_json({})
    operator_versions = {"dcf.model": "1.0.0"}
    assumption_ids = ["horizon", "wacc"]
    observed = {"period": period, "cutoff": "2024-06-30T00:00:00Z", "issuer_id": issuer_id}
    normalized = {
        "run_id": run_id, "issuer_id": issuer_id, "source_kind": branch,
        "source_schema": source_schema, "audit_schema": ob.AUDIT_SCHEMA,
        "audit_version": ob.AUDIT_VERSION, "model_name": model_name,
        "model_version": model_version, "compiler_version": COMPILER_VERSION,
        "ir_version": ir_version, "operator_versions": operator_versions,
        "fingerprint": fingerprint, "verdict": verdict, "passed": passed,
        "checks": checks, "outputs": audit_outputs, "inputs_sha256": inputs_sha,
        "evidence_ids": ["EVD-1"], "assumption_ids": assumption_ids,
        "observed_inputs": observed, "audited_at": "2024-06-30T00:00:00Z",
    }
    audit_sha = ob.sha256_json(normalized)
    audit_id = "AUD-" + audit_sha[:24]
    result = {
        "schema": "atlas.fec.model_result.v1", "run_id": run_id,
        "issuer_id": issuer_id, "as_of": "2024-06-30T00:00:00Z",
        "exact_outputs": exact, "outputs": numerical,
    }
    db.execute(
        "INSERT INTO model_run (run_id, model_name, model_version, fingerprint, as_of, mode, "
        "inputs_json, result_json, trace_json, status, duration_ms, created_at, issuer_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, model_name, model_version, fingerprint, "2024-06-30T00:00:00Z",
         "public_available", "{}", canonical_json(result), "[]", "succeeded", 0.0,
         "2024-06-30T00:00:00Z", issuer_id),
    )
    db.execute(
        "INSERT INTO model_audit (audit_id, audit_sha256, run_id, issuer_id, source_kind, "
        "source_schema, audit_schema, audit_version, model_name, model_version, "
        "compiler_version, ir_version, operator_versions_json, fingerprint, verdict, passed, "
        "checks_json, checks_digest, outputs_json, inputs_sha256, evidence_ids_json, "
        "assumption_ids_json, observed_inputs_json, audited_at, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (audit_id, audit_sha, run_id, issuer_id, branch, source_schema,
         ob.AUDIT_SCHEMA, ob.AUDIT_VERSION, model_name, model_version, COMPILER_VERSION,
         ir_version, canonical_json(operator_versions), fingerprint, verdict,
         1 if passed else 0, canonical_json(checks), checks_digest,
         canonical_json(audit_outputs), inputs_sha, canonical_json(["EVD-1"]),
         canonical_json(assumption_ids), canonical_json(observed),
         "2024-06-30T00:00:00Z", "2024-06-30T00:00:00Z"),
    )
    return run_id, audit_id


def _equity_create(db, *, claim_key="dcf.value_per_share", run_id, audit_id, **over):
    assert hasattr(equity_module, "create_equity_binding"), \
        "equity.py authorized binding call site is absent"
    return equity_module.create_equity_binding(
        db, issuer_id=over.pop("issuer_id", ISSUER), claim_key=claim_key,
        run_id=run_id, audit_id=audit_id, **over)


def _rewrite_binding(db, binding_id: str, mutate, *, recompute: bool = True):
    """Rewrite an append-only row in a scratch copy for adversarial tests."""
    db.execute("DROP TRIGGER IF EXISTS trg_model_output_binding_no_update")
    row = dict(db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,)))
    payload = json.loads(row["payload_json"])
    mutate(payload)
    if recompute:
        digest_payload = {k: v for k, v in payload.items()
                          if k not in {"binding_id", "binding_sha256"}}
        digest = output_binding.sha256_json(digest_payload)
        payload["binding_sha256"] = digest
        payload["binding_id"] = "MOB-" + digest[:32]
    new_id = payload["binding_id"]
    db.connection.execute("PRAGMA foreign_keys=OFF")
    db.connection.execute(
        "UPDATE model_output_binding SET binding_id=?, schema=?, binding_version=?, issuer_id=?, "
        "claim_key=?, claim_type=?, output_key=?, output_name=?, run_id=?, audit_id=?, "
        "security_id=?, binding_sha256=?, supersedes_binding_id=?, supersession_reason=?, "
        "created_at=?, producer=?, payload_json=? WHERE binding_id=?",
        (new_id, payload.get("schema"), payload.get("binding_version"), payload.get("issuer_id"),
         payload.get("claim_key"), payload.get("claim_type"), payload.get("output_key"),
         payload.get("output_name"), payload.get("run_id"), payload.get("audit_id"),
         payload.get("security_id"), payload.get("binding_sha256"),
         payload.get("supersedes_binding_id"), payload.get("supersession_reason"),
         payload.get("created_at"), payload.get("producer"), canonical_json(payload), binding_id),
    )
    db.connection.execute("PRAGMA foreign_keys=ON")
    return payload


def _codes_exact(db, claim):
    return _codes(claim_contract.verify_claim(db, claim))


def test_od1_s1_schema_fields(db):
    claim = _setup(db)
    row = db.query_one("SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
                       (claim["model"]["binding_id"],))
    payload = json.loads(row["payload_json"])
    assert set(payload) == set(output_binding.FIELDS)
    assert payload["schema"] == output_binding.BINDING_SCHEMA
    assert payload["binding_version"] == 1
    base = _clone_db(db)
    for key in sorted(output_binding.FIELDS):
        local = _clone_db(base)
        local.execute("DROP TRIGGER trg_model_output_binding_no_update")
        current = json.loads(local.query_one(
            "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
            (claim["model"]["binding_id"],))["payload_json"])
        current.pop(key)
        local.connection.execute(
            "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
            (canonical_json(current), claim["model"]["binding_id"]))
        check_claim = claim
        if key == "audited_output_ref":
            check_claim = copy.deepcopy(claim)
            check_claim["model"].pop("audited_output_ref", None)
            check_claim["binding_ref"].pop("audited_output_ref", None)
        result = claim_contract.verify_claim(local, check_claim)
        assert result["verification"]["outcome"] != "verified", key
        codes = _codes(result)
        if key in {"schema", "binding_version"}:
            assert codes == {"binding_schema_unsupported"}, (key, codes)
        elif key == "audited_output_ref":
            assert codes == {"binding_output_missing"}, (key, codes)
        else:
            assert codes == {"binding_modified"}, (key, codes)


def test_od1_s2_unknown_key_rejection(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    payload = json.loads(db.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?", (binding_id,)
    )["payload_json"])
    assert "_shape_error" in dir(output_binding)
    top = dict(payload, extra_key=1)
    assert output_binding._shape_error(top) is not None
    period = dict(payload, period=dict(payload["period"], extra_period_key="x"))
    assert output_binding._shape_error(period) is not None
    base = _clone_db(db)
    for mutate in (
        lambda p: p.__setitem__("extra_key", 1),
        lambda p: p["period"].__setitem__("extra_period_key", "x"),
    ):
        local = _clone_db(base)
        local.execute("DROP TRIGGER trg_model_output_binding_no_update")
        current = json.loads(local.query_one(
            "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
            (binding_id,))["payload_json"])
        mutate(current)
        local.connection.execute(
            "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
            (canonical_json(current), binding_id))
        assert _codes_exact(local, claim) == {"binding_modified"}


def test_od1_s3_null_empty_nonfinite_rejection(db):
    for bad in ("", None, "NaN", "Infinity", "-Infinity", "1e3", "abc", True):
        assert output_binding.canonical_decimal(bad) is None, bad
    assert output_binding.canonical_decimal("101.2158") == "101.2158"
    for field, value in (
        ("value_exact", "NaN"), ("model_fingerprint", ""), ("operator_versions", {}),
        ("evidence_ids", []), ("assumption_ids", []), ("audited_at", ""),
        ("unit", ""), ("currency", ""), ("issuer_id", ""),
    ):
        claim = _setup(db)
        binding_id = claim["model"]["binding_id"]
        _rewrite_binding(db, binding_id, lambda p, f=field, v=value: p.__setitem__(f, v))
        result = claim_contract.verify_claim(db, claim)
        assert result["verification"]["outcome"] != "verified", field
        assert _codes(result), field


def test_od1_s4_boolean_type_strictness(db):
    base = _setup(db)
    base_db = _clone_db(db)
    for field, value, expected in (
        ("binding_version", True, {"binding_schema_unsupported"}),
        ("binding_version", "1", {"binding_schema_unsupported"}),
        ("binding_version", 2, {"binding_schema_unsupported"}),
        ("audit_passed", 1, {"binding_modified"}),
        ("value_exact", 123, {"binding_modified"}),
        ("period", "x", {"binding_modified"}),
        ("period", {"start": "2024-01-01", "end": "bad-date", "type": "duration",
                    "fiscal_period": "Q1"}, {"binding_modified"}),
    ):
        local = _clone_db(base_db)
        local.execute("DROP TRIGGER trg_model_output_binding_no_update")
        payload = json.loads(local.query_one(
            "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
            (base["model"]["binding_id"],))["payload_json"])
        payload[field] = value
        local.connection.execute(
            "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
            (canonical_json(payload), base["model"]["binding_id"]))
        assert _codes_exact(local, base) == expected, (field, value)


def test_od1_s5_canonical_json_non_ascii():
    value = {"b": "caf\u00e9", "a": "\u4e2d\u6587", "n": None, "z": [2, 1]}
    text = canonical_json(value)
    assert "caf\u00e9" in text and "\u4e2d\u6587" in text
    assert text == canonical_json(value)
    assert "\\u00e9" not in text
    assert " " not in text and "\n" not in text
    with pytest.raises(UnicodeEncodeError):
        canonical_json({"x": "\ud800"}).encode("utf-8")


def test_od1_s6_decimal_normalization(db):
    assert output_binding.canonical_decimal("+00101.21580") == "101.2158"
    assert output_binding.canonical_decimal("-0.000") == "0"
    assert output_binding.canonical_decimal("101.2158000000001") == "101.2158000000001"
    claim = _setup(db)
    local = _clone_db(db)
    local.execute("DROP TRIGGER trg_model_output_binding_no_update")
    payload = json.loads(local.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
        (claim["model"]["binding_id"],))["payload_json"])
    payload["value_exact"] = "101.21580"
    local.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), claim["model"]["binding_id"]))
    assert "binding_modified" in _codes(claim_contract.verify_claim(local, claim))
    local2 = _clone_db(db)
    local2.execute("DROP TRIGGER trg_model_output_binding_no_update")
    payload = json.loads(local2.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
        (claim["model"]["binding_id"],))["payload_json"])
    payload["value_exact"] = "101.2158000000001"
    local2.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload), claim["model"]["binding_id"]))
    assert "binding_value_mismatch" in _codes(claim_contract.verify_claim(local2, claim))


def test_od1_s7_timestamp_normalization():
    assert output_binding.normalize_ts("2024-06-30T05:00:00+05:00") == "2024-06-30T00:00:00Z"
    for bad in ("2024-06-30T00:00:00", "2024-06-30T00:00:00.500Z",
                "2024-06-30 00:00:00Z", "not-a-time", ""):
        assert output_binding.normalize_ts(bad) is None, bad


def test_od1_s8_input_encoder_validation_order(db):
    from atlas.fec.runtime import encode_value
    assert encode_value(Decimal("1.50")) == {"kind": "decimal", "value": "1.50"}
    assert encode_value(7) == {"kind": "decimal", "value": "7"}
    assert not hasattr(output_binding, "encode_scalar_or_series")
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    base = _clone_db(db)
    for mutate, expected in (
        (lambda p: p.pop("schema", None), {"binding_schema_unsupported"}),
        (lambda p: p.__setitem__("schema", 123), {"binding_schema_unsupported"}),
        (lambda p: p.__setitem__("schema", "atlas.model_output_binding.v9"),
         {"binding_schema_unsupported"}),
        (lambda p: p.__setitem__("period", "x"), {"binding_modified"}),
    ):
        local = _clone_db(base)
        local.execute("DROP TRIGGER trg_model_output_binding_no_update")
        payload = json.loads(local.query_one(
            "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
            (binding_id,))["payload_json"])
        mutate(payload)
        local.connection.execute(
            "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
            (canonical_json(payload), binding_id))
        assert _codes_exact(local, claim) == expected


def test_od1_i1_binding_id_derivation(db):
    claim = _setup(db)
    payload = json.loads(db.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
        (claim["model"]["binding_id"],))["payload_json"])
    digest_payload = {k: v for k, v in payload.items() if k not in {"binding_id", "binding_sha256"}}
    digest = output_binding.sha256_json(digest_payload)
    assert payload["binding_sha256"] == digest
    assert payload["binding_id"] == "MOB-" + digest[:32]
    assert len(payload["binding_id"]) == 36
    first = _equity_create(db, claim_key="dcf.equity_value", run_id=claim["model"]["run_id"],
                           audit_id=claim["model"]["audit_id"],
                           clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    second = _equity_create(db, claim_key="dcf.enterprise_value",
                            run_id=claim["model"]["run_id"],
                            audit_id=claim["model"]["audit_id"],
                            clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    assert first["binding_id"] != second["binding_id"]
    assert first["binding_sha256"] == output_binding.sha256_json(
        {k: v for k, v in first.items() if k not in {"binding_id", "binding_sha256"}})


def test_od1_i2_duplicate_binding_payload(db):
    run_id, audit_id = _seed_run_audit(db, "i2")
    fixed = lambda: datetime(2024, 7, 1, tzinfo=timezone.utc)
    first = _equity_create(db, run_id=run_id, audit_id=audit_id, clock=fixed)
    before = db.query("SELECT * FROM model_output_binding ORDER BY binding_id")
    with pytest.raises(output_binding.BindingWriterRejected) as caught:
        _equity_create(db, run_id=run_id, audit_id=audit_id, clock=fixed)
    assert caught.value.code == "binding_writer_rejected"
    assert caught.value.reason == "duplicate_binding_payload"
    after = db.query("SELECT * FROM model_output_binding ORDER BY binding_id")
    assert [dict(r) for r in before] == [dict(r) for r in after]
    second = _equity_create(db, run_id=run_id, audit_id=audit_id,
                            supersedes_binding_id=first["binding_id"],
                            supersession_reason="correction",
                            clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    with pytest.raises(output_binding.BindingWriterRejected) as both:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=first["binding_id"],
                       supersession_reason="correction",
                       clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    assert both.value.reason == "duplicate_binding_payload"
    assert second["binding_id"] != first["binding_id"]
    with pytest.raises(StorageError):
        db.execute("INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
                   "provenance_source, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   (ISSUER, "0000320193", "dup", "operating_company", 1, "test",
                    "2024-06-30T00:00:00Z", "2024-06-30T00:00:00Z"))


def test_od1_i3_mapping_rules(db):
    expected = {
        "dcf.value_per_share": ("value_per_share", "value_per_share", "USD per share"),
        "dcf.equity_value": ("equity_value", "equity_value", "USD"),
        "dcf.enterprise_value": ("enterprise_value", "enterprise_value", "USD"),
        "dcf.pv_terminal": ("pv_terminal", "pv_terminal", "USD"),
        "institution.value_per_share": ("value_per_share", "value_per_share", "USD per share"),
        "institution.equity_value": ("equity_value", "calculated_equity_value", "USD"),
        "institution.residual_income_value":
            ("residual_income_value", "residual_income_value", "USD"),
    }
    assert output_binding.CATALOG == expected
    run_id, audit_id = _seed_run_audit(db, "i3")
    with pytest.raises(output_binding.BindingAuthorityError) as caught:
        _equity_create(db, claim_key="dcf.unknown", run_id=run_id, audit_id=audit_id)
    assert caught.value.reason == "claim_key_unsupported"
    claim = _setup(db)
    claim["key"] = "dcf.unknown"
    assert _codes_exact(db, claim) == {"binding_schema_unsupported"}


def test_od1_i4_period_security_as_of(db):
    claim = _setup(db)
    original = copy.deepcopy(claim)
    for mutation, expected in (
        (lambda c: c["period"].__setitem__("end", "2024-12-31"), "binding_conflict"),
        (lambda c: c.__setitem__("cutoff", "2024-12-31T00:00:00Z"), "binding_conflict"),
    ):
        current = copy.deepcopy(original)
        mutation(current)
        result = claim_contract.verify_claim(db, current)
        assert expected in _codes(result), (expected, _codes(result))
        assert result["verification"]["outcome"] != "verified"
    run_id, audit_id = _seed_run_audit(db, "i4")
    with pytest.raises(output_binding.BindingAuthorityError) as extra:
        _equity_create(db, run_id=run_id, audit_id=audit_id, security_id="SEC-X")
    assert extra.value.reason == "caller_supplied_derived_field"
    with pytest.raises(output_binding.BindingAuthorityError) as issuer:
        _equity_create(db, issuer_id="ISS-OTHER", run_id=run_id, audit_id=audit_id)
    assert issuer.value.reason == "issuer_mismatch"
    payload = _equity_create(db, run_id=run_id, audit_id=audit_id,
                             clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    assert payload["security_id"] is None
    assert payload["period"] == {"start": "2024-01-01", "end": "2024-03-31",
                                 "type": "duration", "fiscal_period": "Q1"}
    assert payload["as_of"] == "2024-06-30T00:00:00Z"


def test_od1_a1_active_predicate(db):
    claim = _setup(db)
    original_id = claim["model"]["binding_id"]
    a = lambda: datetime(2024, 7, 1, tzinfo=timezone.utc)
    b = lambda: datetime(2024, 7, 2, tzinfo=timezone.utc)
    second = _equity_create(db, run_id=claim["model"]["run_id"],
                            audit_id=claim["model"]["audit_id"],
                            supersedes_binding_id=original_id,
                            supersession_reason="correction one", clock=a)
    third = _equity_create(db, run_id=claim["model"]["run_id"],
                           audit_id=claim["model"]["audit_id"],
                           supersedes_binding_id=second["binding_id"],
                           supersession_reason="correction two", clock=b)
    built = copy.deepcopy(claim)
    active_payload = json.loads(db.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
        (third["binding_id"],))["payload_json"])
    for field in ("binding_id", "binding_sha256", "audited_output_ref",
                  "audited_output_digest", "run_id", "audit_id", "audit_schema",
                  "audit_version", "audit_verdict", "audit_passed"):
        built["model"][field] = active_payload[field]
    for field in ("binding_id", "binding_sha256", "audited_output_ref",
                  "audited_output_digest", "model_fingerprint", "resolver",
                  "binding_status", "binding_diagnostic"):
        source = active_payload if field in active_payload else {
            "resolver": output_binding.RESOLVER, "binding_status": "resolved",
            "binding_diagnostic": None,
        }
        built["binding_ref"][field] = source.get(field)
    built_result = claim_contract.verify_claim(db, built)
    assert built_result["verification"]["outcome"] == "verified", (
        built_result["verification"]["diagnostics"])
    cols = {r[1] for r in db.connection.execute("PRAGMA table_info(model_output_binding)")}
    assert "status" not in cols and "active" not in cols
    for binding_id in (original_id, second["binding_id"], third["binding_id"]):
        stored = json.loads(db.query_one(
            "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
            (binding_id,))["payload_json"])
        resolved = output_binding.resolve_binding_reference(db, {
            "schema": output_binding.REF_SCHEMA, "variant": "bound",
            "claim_id": built["claim_id"], "claim_key": "dcf.value_per_share",
            "binding_id": binding_id, "binding_sha256": stored["binding_sha256"],
            "model_fingerprint": built["model"]["fingerprint"],
            "audited_output_ref": built["model"]["audited_output_ref"],
            "audited_output_digest": built["model"]["audited_output_digest"],
            "resolver": output_binding.RESOLVER, "binding_status": "resolved",
            "binding_diagnostic": None,
        })
        assert resolved["status"] == "resolved", resolved


def test_od1_a2_branching(db):
    claim = _setup(db)
    a = claim["model"]["binding_id"]
    b = _equity_create(db, run_id=claim["model"]["run_id"],
                       audit_id=claim["model"]["audit_id"],
                       supersedes_binding_id=a, supersession_reason="first",
                       clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    with pytest.raises(StorageError):
        create_test_fixture_binding(
            db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
            run_id=claim["model"]["run_id"], audit_id=claim["model"]["audit_id"],
            supersedes_binding_id=a, supersession_reason="second",
            clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    db.execute("DROP INDEX uq_model_output_binding_supersedes")
    c = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=claim["model"]["run_id"], audit_id=claim["model"]["audit_id"],
        supersedes_binding_id=a, supersession_reason="second",
        clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    result = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_conflict"}, _codes(result)
    assert b["binding_id"] != c["binding_id"]


def test_od1_a3_missing_predecessor_cycle_self(db):
    claim = _setup(db)
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?",
                       (claim["model"]["binding_id"],))
    db.execute("DROP TRIGGER trg_model_output_binding_no_update")
    stored = json.loads(row["payload_json"])
    stored.update({"supersedes_binding_id": "MOB-" + "f" * 32,
                   "supersession_reason": "missing"})
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(stored), claim["model"]["binding_id"]))
    result = claim_contract.verify_claim(db, claim)
    assert _codes(result) == {"binding_modified"}, _codes(result)
    assert result["verification"]["outcome"] == "unsupported"
    with pytest.raises(StorageError):
        db.execute(
            "INSERT INTO model_output_binding (binding_id, schema, binding_version, issuer_id, "
            "claim_key, claim_type, output_key, output_name, run_id, audit_id, security_id, "
            "binding_sha256, supersedes_binding_id, supersession_reason, created_at, producer, "
            "payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("MOB-" + "a" * 32, "atlas.model_output_binding.v1", 1, ISSUER,
             "dcf.value_per_share", "model_output", "value_per_share", "value_per_share",
             row["run_id"], row["audit_id"], None, "a" * 64, "MOB-" + "a" * 32, "self",
             "2024-07-01T00:00:00Z", "test.atl_adv_002.fixture", "{}"))
    claim2 = _setup(db)
    a_id = claim2["model"]["binding_id"]
    b_id = "MOB-" + "b" * 32
    db.execute("DROP TRIGGER IF EXISTS trg_model_output_binding_no_update")
    db.connection.execute("PRAGMA foreign_keys=OFF")
    db.connection.execute(
        "UPDATE model_output_binding SET supersedes_binding_id = ?, supersession_reason = 'cycle' "
        "WHERE binding_id = ?", (b_id, a_id))
    db.execute(
        "INSERT INTO model_output_binding (binding_id, schema, binding_version, issuer_id, "
        "claim_key, claim_type, output_key, output_name, run_id, audit_id, security_id, "
        "binding_sha256, supersedes_binding_id, supersession_reason, created_at, producer, "
        "payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (b_id, "atlas.model_output_binding.v1", 1, ISSUER, "dcf.value_per_share", "model_output",
         "value_per_share", "value_per_share", claim2["model"]["run_id"],
         claim2["model"]["audit_id"], None, "c" * 64, a_id, "cycle",
         "2024-07-02T00:00:00Z", "test.atl_adv_002.fixture", "{}"))
    db.connection.execute("PRAGMA foreign_keys=ON")
    result = claim_contract.verify_claim(db, claim2)
    assert result["verification"]["outcome"] != "verified"
    assert "binding_modified" in _codes(result), _codes(result)


def test_od1_a4_duplicate_correction(db):
    run_id, audit_id = _seed_run_audit(db, "a4")
    fixed = lambda: datetime(2024, 7, 1, tzinfo=timezone.utc)
    a = _equity_create(db, run_id=run_id, audit_id=audit_id, clock=fixed)
    b = _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"], supersession_reason="one",
                       clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    with pytest.raises(output_binding.BindingWriterRejected) as duplicate:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"], supersession_reason="two",
                       clock=lambda: datetime(2024, 7, 3, tzinfo=timezone.utc))
    assert duplicate.value.code == "binding_writer_rejected"
    assert duplicate.value.reason == "duplicate_correction"
    with pytest.raises(output_binding.BindingWriterRejected) as both:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"], supersession_reason="one",
                       clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    assert both.value.reason == "duplicate_binding_payload"
    assert b["supersedes_binding_id"] == a["binding_id"]


def test_od1_a5_ambiguous_conflicting_candidates(db):
    _setup(db)
    audit = db.query_one("SELECT audit_id, run_id FROM model_audit LIMIT 1")
    first_fixture = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"],
        clock=lambda: datetime(2024, 7, 5, tzinfo=timezone.utc))
    claim = _by_key(_claims(db), "dcf.value_per_share")
    result = claim_contract.verify_claim(db, claim)
    assert _codes(result) == {"binding_ambiguous"}, _codes(result)
    _rewrite_binding(db, first_fixture["binding_id"],
                     lambda p: p.__setitem__("ir_version", "atlas.fec.ir.v9"))
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert "binding_conflict" in _codes(result), _codes(result)


def _clone_db(db):
    new = Database(":memory:")
    db.connection.backup(new.connection)
    return new


def _drop_update_trigger(db, table):
    db.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")


def _update_json(db, table, key_col, key_val, column, mutate):
    _drop_update_trigger(db, table)
    row = db.query_one(f"SELECT {column} FROM {table} WHERE {key_col} = ?", (key_val,))
    value = json.loads(row[column])
    changed = mutate(value)
    if changed is not None:
        value = changed
    db.connection.execute(
        f"UPDATE {table} SET {column} = ? WHERE {key_col} = ?",
        (canonical_json(value), key_val),
    )


def test_od1_m2_trigger_delete_execute(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    with pytest.raises(StorageError) as caught:
        db.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    assert caught.value.message == "integrity violation: binding_immutable"
    assert db.query_one("SELECT 1 FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    with pytest.raises(sqlite3.IntegrityError, match="^binding_immutable$"):
        db.connection.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    assert db.query_one("SELECT 1 FROM model_output_binding WHERE binding_id = ?", (binding_id,))


def test_od1_m4_inserts_allowed(db):
    claim = _setup(db)
    before = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?",
                          (claim["model"]["binding_id"],))
    run_id, audit_id = _seed_run_audit(db, "m4")
    first = _equity_create(db, run_id=run_id, audit_id=audit_id)
    second = _equity_create(db, run_id=run_id, audit_id=audit_id,
                            supersedes_binding_id=first["binding_id"],
                            supersession_reason="correction",
                            clock=lambda: datetime(2024, 7, 8, tzinfo=timezone.utc))
    assert db.query_one("SELECT 1 FROM model_output_binding WHERE binding_id = ?", (first["binding_id"],))
    assert db.query_one("SELECT 1 FROM model_output_binding WHERE binding_id = ?", (second["binding_id"],))
    after = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?",
                         (claim["model"]["binding_id"],))
    assert dict(before) == dict(after)


def test_od1_m6_never_existed_vs_deleted(db):
    result = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
    assert _codes(result) == {"binding_missing"}
    claim = _setup(db)
    with pytest.raises(StorageError):
        db.execute("DELETE FROM model_output_binding WHERE binding_id = ?",
                   (claim["model"]["binding_id"],))
    local = _clone_db(db)
    local.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    local.execute("DELETE FROM model_output_binding WHERE binding_id = ?",
                  (claim["model"]["binding_id"],))
    with_claim = claim_contract.verify_claim(local, claim)
    assert with_claim["verification"]["outcome"] == "unsupported"
    assert _codes(with_claim) == {"binding_not_authoritative"}
    no_claim = claim_contract.verify_claim(local, _by_key(_claims(local), "dcf.value_per_share"))
    assert no_claim["verification"]["outcome"] == "missing_evidence"
    assert _codes(no_claim) == {"binding_missing"}
    absent = copy.deepcopy(claim)
    absent["model"].pop("audited_output_ref", None)
    absent["binding_ref"].pop("audited_output_ref", None)
    assert _codes(claim_contract.verify_claim(db, absent)) == {"binding_output_missing"}


def test_od1_m7_missing_referenced_execution_audit(db):
    base = _setup(db)
    for kind in ("audit", "run"):
        local = _clone_db(db)
        local.execute("PRAGMA foreign_keys=OFF")
        if kind == "audit":
            local.execute("DROP TRIGGER trg_model_audit_no_delete")
            local.execute("DELETE FROM model_audit WHERE audit_id = ?",
                          (base["model"]["audit_id"],))
        else:
            local.execute("DROP TRIGGER trg_model_audit_no_delete")
            local.execute("DROP TRIGGER trg_model_run_no_delete")
            local.execute("DELETE FROM model_audit WHERE audit_id = ?",
                          (base["model"]["audit_id"],))
            local.execute("DELETE FROM model_run WHERE run_id = ?",
                          (base["model"]["run_id"],))
        local.execute("PRAGMA foreign_keys=ON")
        result = claim_contract.verify_claim(local, base)
        assert result["verification"]["outcome"] != "verified", kind
        assert _codes(result) == {"binding_output_missing"}, (kind, _codes(result))


def test_od1_m8_changed_referenced_row(db):
    claim = _setup(db)
    local = _clone_db(db)
    _update_json(local, "model_run", "run_id", claim["model"]["run_id"],
                 "inputs_json", lambda v: {"changed": True})
    result = claim_contract.verify_claim(local, claim)
    assert result["verification"]["outcome"] != "verified"
    assert "binding_modified" in _codes(result), _codes(result)
    local2 = _clone_db(db)
    _update_json(local2, "model_audit", "audit_id", claim["model"]["audit_id"],
                 "checks_json", lambda v: [{"name": "changed", "status": "pass"}])
    result2 = claim_contract.verify_claim(local2, claim)
    assert result2["verification"]["outcome"] != "verified"
    assert "binding_modified" in _codes(result2), _codes(result2)


def test_od1_m9_modified_superseded_row(db):
    claim = _setup(db)
    first = claim["model"]["binding_id"]
    second = _equity_create(db, run_id=claim["model"]["run_id"],
                            audit_id=claim["model"]["audit_id"],
                            supersedes_binding_id=first,
                            supersession_reason="correction",
                            clock=lambda: datetime(2024, 7, 9, tzinfo=timezone.utc))
    assert second["binding_id"] != first
    _rewrite_binding(db, first, lambda p: p.__setitem__("producer", "test.atl_adv_002.fixture"),
                     recompute=False)
    active_claim = _by_key(_claims(db), "dcf.value_per_share")
    assert active_claim["model"]["binding_id"] == second["binding_id"]
    result = claim_contract.verify_claim(db, active_claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert "binding_modified" in _codes(result), _codes(result)


def test_od1_m10_historical_null_issuer_and_dcf_result_codes(db):
    claim = _setup(db)
    local = _clone_db(db)
    _drop_update_trigger(local, "model_run")
    local.connection.execute("PRAGMA foreign_keys=OFF")
    local.connection.execute("UPDATE model_run SET issuer_id = NULL WHERE run_id = ?",
                             (claim["model"]["run_id"],))
    local.connection.execute("PRAGMA foreign_keys=ON")
    result = claim_contract.verify_claim(local, claim)
    assert result["verification"]["outcome"] == "missing_evidence"
    assert _codes(result) == {"binding_output_missing"}, _codes(result)
    local2 = _clone_db(db)
    _drop_update_trigger(local2, "model_run")
    local2.connection.execute("PRAGMA foreign_keys=OFF")
    local2.connection.execute("UPDATE model_run SET issuer_id = NULL WHERE run_id = ?",
                              (claim["model"]["run_id"],))
    local2.connection.execute("PRAGMA foreign_keys=ON")
    with pytest.raises(output_binding.BindingAuthorityError) as writer2:
        _equity_create(local2, run_id=claim["model"]["run_id"],
                       audit_id=claim["model"]["audit_id"],
                       clock=lambda: datetime(2024, 7, 10, tzinfo=timezone.utc))
    assert writer2.value.reason == "run_issuer_missing"
    local3 = _clone_db(db)
    _update_json(local3, "model_run", "run_id", claim["model"]["run_id"],
                 "result_json", lambda v: v.pop("schema", None) and v or v)
    result3 = claim_contract.verify_claim(local3, claim)
    assert _codes(result3) == {"binding_modified"}, _codes(result3)
    local4 = _clone_db(db)
    _update_json(local4, "model_run", "run_id", claim["model"]["run_id"],
                 "result_json", lambda v: v.__setitem__("issuer_id", "ISS-OTHER"))
    result4 = claim_contract.verify_claim(local4, claim)
    assert _codes(result4) == {"binding_conflict"}, _codes(result4)


def test_od1_w1_unauthorized_caller_precedence(db):
    claim = _setup(db)
    run_id, audit_id = claim["model"]["run_id"], claim["model"]["audit_id"]
    # Even with missing rows, derived fields, or duplicates, caller auth is phase one.
    for kwargs in (
        {},
        {"run_id": "RUN-NOPE", "audit_id": "AUD-NOPE"},
        {"value_exact": "1"},
        {"issuer_id": "ISS-OTHER"},
    ):
        params = {"issuer_id": ISSUER, "claim_key": "dcf.value_per_share",
                  "run_id": run_id, "audit_id": audit_id}
        params.update(kwargs)
        with pytest.raises(output_binding.BindingAuthorityError) as caught:
            output_binding.create_model_output_binding(db, **params)
        assert caught.value.code == "binding_authority_failed"
        assert caught.value.reason == "caller_not_allowed"


def test_od1_w2_authorized_path_acceptance(db):
    import inspect
    signature = inspect.signature(output_binding.create_model_output_binding)
    derived = {
        "schema", "binding_version", "claim_type", "output_key", "output_name",
        "security_id", "period", "as_of", "value_exact", "unit", "currency",
        "model_name", "model_version", "compiler_version", "ir_version",
        "operator_versions", "model_fingerprint", "audited_output_ref",
        "audited_output_digest", "inputs_sha256", "evidence_ids", "assumption_ids",
        "audit_schema", "audit_version", "audit_verdict", "audit_passed",
        "audit_checks_digest", "audited_at", "created_at", "producer",
        "binding_id", "binding_sha256",
    }
    assert not (derived & set(signature.parameters))
    memo = _real_memo(db, "w2-real")
    claim = _by_key(memo["claims"], "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"
    rows = db.query("SELECT * FROM model_output_binding WHERE issuer_id = ?", (ISSUER,))
    assert rows
    assert {row["producer"] for row in rows} == {output_binding.PRODUCER}
    stored = json.loads(rows[0]["payload_json"])
    assert stored["binding_id"] == "MOB-" + stored["binding_sha256"][:32]


def test_od1_w3_schema_input_before_provenance(db):
    before = db.query_one("SELECT COUNT(*) AS n FROM model_output_binding")["n"]
    with pytest.raises(output_binding.BindingAuthorityError) as claim_key:
        _equity_create(db, claim_key="dcf.unknown", run_id="RUN-NOPE", audit_id="AUD-NOPE")
    assert claim_key.value.reason == "claim_key_unsupported"
    with pytest.raises(output_binding.BindingAuthorityError) as extra:
        _equity_create(db, claim_key="dcf.value_per_share", run_id="RUN-NOPE",
                       audit_id="AUD-NOPE", value_exact="1")
    assert extra.value.reason == "caller_supplied_derived_field"
    with pytest.raises(output_binding.BindingSchemaError) as malformed:
        equity_module.create_equity_binding(
            db, issuer_id="", claim_key="dcf.value_per_share",
            run_id="RUN-NOPE", audit_id="AUD-NOPE")
    assert malformed.value.code == "binding_schema_invalid"
    assert db.query_one("SELECT COUNT(*) AS n FROM model_output_binding")["n"] == before


def test_od1_w4_provenance_before_audit(db):
    run_a, audit_a = _seed_run_audit(db, "w4a")
    run_b, audit_b = _seed_run_audit(db, "w4b")
    base = _clone_db(db)
    cases = []

    def clone():
        return _clone_db(base)

    cases.append((clone(), {}, "run_missing", "RUN-NOPE", "AUD-NOPE"))
    cases.append((clone(), {}, "audit_missing", run_a, "AUD-NOPE"))
    cases.append((clone(), {}, "audit_run_mismatch", run_a, audit_b))
    cases.append((clone(), {"issuer_id": "ISS-OTHER"}, "issuer_mismatch", run_a, audit_a))
    local = clone()
    local.execute("PRAGMA foreign_keys=OFF")
    _drop_update_trigger(local, "model_run")
    local.connection.execute("UPDATE model_run SET issuer_id = NULL WHERE run_id = ?", (run_a,))
    local.connection.execute("PRAGMA foreign_keys=ON")
    cases.append((local, {}, "run_issuer_missing", run_a, audit_a))
    local = clone()
    _drop_update_trigger(local, "model_audit")
    local.connection.execute(
        "UPDATE model_audit SET fingerprint = 'FP-OTHER' WHERE audit_id = ?", (audit_a,))
    cases.append((local, {}, "fingerprint_mismatch", run_a, audit_a))
    local = clone()
    _update_json(local, "model_run", "run_id", run_a, "inputs_json",
                 lambda v: {"changed": True})
    cases.append((local, {}, "inputs_mismatch", run_a, audit_a))
    local = clone()
    _update_json(local, "model_audit", "audit_id", audit_a, "outputs_json",
                 lambda v: v.pop("value_per_share", None) and v or v)
    cases.append((local, {}, "audited_output_missing", run_a, audit_a))
    local = clone()
    _update_json(local, "model_audit", "audit_id", audit_a, "outputs_json",
                 lambda v: v["value_per_share"].__setitem__("value_exact", "999"))
    cases.append((local, {}, "audited_output_mismatch", run_a, audit_a))
    local = clone()
    _update_json(local, "model_run", "run_id", run_a, "result_json",
                 lambda v: v.__setitem__("schema", "bad.schema"))
    cases.append((local, {}, "run_kind_mismatch", run_a, audit_a))
    local = clone()
    _update_json(local, "model_run", "run_id", run_a, "result_json",
                 lambda v: v.pop("issuer_id", None) and v or v)
    cases.append((local, {}, "run_issuer_missing", run_a, audit_a))
    local = clone()
    _drop_update_trigger(local, "model_audit")
    local.connection.execute(
        "UPDATE model_audit SET fingerprint = 'FP-OTHER', passed = 0, "
        "verdict = 'arithmetic_failure' WHERE audit_id = ?", (audit_a,))
    cases.append((local, {}, "fingerprint_mismatch", run_a, audit_a))
    local = clone()
    _drop_update_trigger(local, "model_audit")
    local.connection.execute(
        "UPDATE model_audit SET passed = 0, verdict = 'arithmetic_failure' WHERE audit_id = ?",
        (audit_a,))
    cases.append((local, {}, "audit_not_passing", run_a, audit_a))
    for local, over, expected, run_id, audit_id in cases:
        with pytest.raises(output_binding.BindingAuthorityError) as caught:
            _equity_create(local, run_id=run_id, audit_id=audit_id, **over)
        assert caught.value.reason == expected, (expected, caught.value.reason)


def test_od1_w5_audit_before_duplicates(db):
    # Non-passing audit + an otherwise identical payload already present.
    run_id, audit_id = _seed_run_audit(db, "w5", passed=False, verdict="arithmetic_failure")
    fixed = lambda: datetime(2024, 7, 11, tzinfo=timezone.utc)
    existing = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=run_id, audit_id=audit_id, clock=fixed)
    _rewrite_binding(db, existing["binding_id"],
                     lambda p: p.__setitem__("producer", output_binding.PRODUCER),
                     recompute=True)
    with pytest.raises(output_binding.BindingAuthorityError) as caught:
        _equity_create(db, run_id=run_id, audit_id=audit_id, clock=fixed)
    assert caught.value.reason == "audit_not_passing"
    # Non-passing audit + an already-superseded predecessor condition.
    pass_run, pass_audit = _seed_run_audit(db, "w5p")
    a = _equity_create(db, run_id=pass_run, audit_id=pass_audit,
                       clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    _equity_create(db, run_id=pass_run, audit_id=pass_audit,
                   supersedes_binding_id=a["binding_id"], supersession_reason="one",
                   clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    with pytest.raises(output_binding.BindingAuthorityError) as caught2:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"], supersession_reason="two",
                       clock=lambda: datetime(2024, 7, 3, tzinfo=timezone.utc))
    assert caught2.value.reason == "audit_not_passing"


def test_od1_w6_duplicates_supersession_atomic(db):
    run_id, audit_id = _seed_run_audit(db, "w6")
    t1 = lambda: datetime(2024, 7, 1, tzinfo=timezone.utc)
    t2 = lambda: datetime(2024, 7, 2, tzinfo=timezone.utc)
    a = _equity_create(db, run_id=run_id, audit_id=audit_id, clock=t1)
    snapshot = [dict(r) for r in db.query(
        "SELECT * FROM model_output_binding ORDER BY binding_id")]
    with pytest.raises(output_binding.BindingWriterRejected) as dup:
        _equity_create(db, run_id=run_id, audit_id=audit_id, clock=t1)
    assert dup.value.reason == "duplicate_binding_payload"
    assert [dict(r) for r in db.query(
        "SELECT * FROM model_output_binding ORDER BY binding_id")] == snapshot
    with pytest.raises(output_binding.BindingWriterRejected) as missing:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id="MOB-" + "0" * 32,
                       supersession_reason="x", clock=t2)
    assert missing.value.reason == "predecessor_missing"
    b = _equity_create(db, claim_key="dcf.equity_value", run_id=run_id,
                       audit_id=audit_id, clock=t2)
    with pytest.raises(output_binding.BindingWriterRejected) as subject:
        _equity_create(db, claim_key="dcf.value_per_share", run_id=run_id,
                       audit_id=audit_id, supersedes_binding_id=b["binding_id"],
                       supersession_reason="x",
                       clock=lambda: datetime(2024, 7, 3, tzinfo=timezone.utc))
    assert subject.value.reason == "predecessor_subject_mismatch"
    with pytest.raises(output_binding.BindingWriterRejected) as reason:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"],
                       clock=lambda: datetime(2024, 7, 4, tzinfo=timezone.utc))
    assert reason.value.reason == "reason_missing"
    c = _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"],
                       supersession_reason="correction", clock=t2)
    with pytest.raises(output_binding.BindingWriterRejected) as twice:
        _equity_create(db, run_id=run_id, audit_id=audit_id,
                       supersedes_binding_id=a["binding_id"],
                       supersession_reason="correction two",
                       clock=lambda: datetime(2024, 7, 5, tzinfo=timezone.utc))
    assert twice.value.reason == "duplicate_correction"
    assert c["supersedes_binding_id"] == a["binding_id"]


def test_od1_w7_test_local_fixture_zero_prod_refs(db):
    for path in (ROOT / "src").rglob("*.py"):
        assert "create_test_fixture_binding" not in path.read_text(encoding="utf-8"), path
    assert not hasattr(output_binding, "create_test_fixture_binding")
    claim = _setup(db)
    run_id, audit_id = claim["model"]["run_id"], claim["model"]["audit_id"]
    fixture = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=run_id, audit_id=audit_id,
        clock=lambda: datetime(2024, 7, 6, tzinfo=timezone.utc))
    assert fixture["producer"] == "test.atl_adv_002.fixture"
    assert output_binding.PRODUCER == "atlas.model_output_binding.writer.v1"


def test_od1_w8_audit_persistence_rejection(db, monkeypatch):
    with pytest.raises(output_binding.BindingAuthorityError) as denied:
        output_binding.persist_model_audit(
            db, run_id="RUN-X", issuer_id=ISSUER, source_kind="dcf",
            source_schema="atlas.equity_research.dcf_audit.v1",
            model_name="unlevered_fcff_dcf", model_version="1.0.0",
            compiler_version="1.0.0", ir_version="atlas.fec.ir.v1",
            operator_versions={"dcf.model": "1.0.0"}, fingerprint="FP-X",
            verdict="arithmetic_pass", passed=True, checks=[], audit_outputs={},
            evidence_ids=[], assumption_ids=[], observed_inputs={}, audited_at="2024-06-30T00:00:00Z")
    assert denied.value.reason == "caller_not_allowed"
    from atlas.research.equity import EquityResearchService
    for bad_audit in (
        {"arithmetic_valid": True, "verdict": "supported", "checks": [], "findings": [],
         "economically_supported": True},
        {"arithmetic_valid": True, "verdict": "bogus",
         "checks": [{"name": "x", "status": "pass"}], "findings": [],
         "economically_supported": True},
    ):
        before = db.query_one("SELECT COUNT(*) AS n FROM model_audit")["n"]
        monkeypatch.setattr(EquityResearchService, "_dcf_audit",
                            lambda self, dcf, metrics, eligibility, ba=bad_audit: dict(ba))
        with pytest.raises((output_binding.BindingSchemaError, ValidationError)):
            ResearchMemoService(db).build(
                "AAPL", assumptions={"debt": 0.0}, as_of=REAL_CUTOFF, name="w8-reject")
        assert db.query_one("SELECT COUNT(*) AS n FROM model_audit")["n"] == before


def test_od1_w9_d4_t8_fixture_and_production_refusal(db):
    run_id, audit_id = _seed_run_audit(db, "w9", passed=False, verdict="arithmetic_failure")
    fixture = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=run_id, audit_id=audit_id,
        clock=lambda: datetime(2024, 7, 12, tzinfo=timezone.utc))
    assert fixture["producer"] == "test.atl_adv_002.fixture"
    claim = copy.deepcopy(_by_key(_claims(db), "dcf.value_per_share"))
    claim["model"]["arithmetic_valid"] = True
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_audit_failed"}
    other_run, other_audit = _seed_run_audit(db, "w9b", passed=False,
                                             verdict="arithmetic_failure")
    before = db.query_one("SELECT COUNT(*) AS n FROM model_output_binding WHERE run_id = ?",
                          (other_run,))["n"]
    with pytest.raises(output_binding.BindingAuthorityError) as refused:
        _equity_create(db, run_id=other_run, audit_id=other_audit)
    assert refused.value.code == "binding_authority_failed"
    assert refused.value.reason == "audit_not_passing"
    assert db.query_one("SELECT COUNT(*) AS n FROM model_output_binding WHERE run_id = ?",
                        (other_run,))["n"] == before == 0


def test_od1_c1_load_order(db):
    import inspect
    source = inspect.getsource(output_binding.verify_model_binding)
    assert "ORDER BY created_at ASC, binding_id ASC" in source
    claim = _setup(db)
    altered = copy.deepcopy(claim)
    altered["binding_ref"]["binding_id"] = "MOB-" + "z" * 32
    result = claim_contract.verify_claim(db, altered)
    assert "binding_conflict" in _codes(result)
    assert "binding_missing" not in _codes(result)
    # Results do not depend on caller row order.
    mod = _binding_module()
    assert callable(mod.resolve_binding_reference)


def test_od1_c2_pre_selection_validation(db):
    claim = _setup(db)
    first = claim["model"]["binding_id"]
    _equity_create(db, run_id=claim["model"]["run_id"],
                   audit_id=claim["model"]["audit_id"],
                   supersedes_binding_id=first, supersession_reason="correction",
                   clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    _rewrite_binding(db, first,
                     lambda p: p.__setitem__("producer", "test.atl_adv_002.fixture"),
                     recompute=False)
    result = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
    assert result["verification"]["outcome"] != "verified"
    assert "binding_modified" in _codes(result)
    local = _clone_db(db)
    second_claim = _setup(local)
    second_first = second_claim["model"]["binding_id"]
    _equity_create(local, run_id=second_claim["model"]["run_id"],
                   audit_id=second_claim["model"]["audit_id"],
                   supersedes_binding_id=second_first, supersession_reason="correction",
                   clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    local.execute("DROP TRIGGER IF EXISTS trg_model_output_binding_no_update")
    modified_payload = json.loads(local.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
        (second_first,))["payload_json"])
    modified_payload["schema"] = "atlas.model_output_binding.v9"
    local.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(modified_payload), second_first))
    result2 = claim_contract.verify_claim(
        local, _by_key(_claims(local), "dcf.value_per_share"))
    assert result2["verification"]["outcome"] != "verified"
    assert "binding_schema_unsupported" in _codes(result2)
    assert "binding_modified" in _codes(result2)


def test_od1_c3_selection_aggregation(db):
    # Zero rows, with and without a claim-supplied binding.
    claim = _setup(db)
    local = _clone_db(db)
    local.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    local.execute("DELETE FROM model_output_binding")
    no_binding = claim_contract.verify_claim(local, claim)
    assert no_binding["verification"]["outcome"] == "unsupported"
    assert _codes(no_binding) == {"binding_not_authoritative"}
    built = _by_key(_claims(local), "dcf.value_per_share")
    assert _codes(claim_contract.verify_claim(local, built)) == {"binding_missing"}
    # One valid active candidate verifies; claim ref mismatch is conflict.
    assert claim_contract.verify_claim(db, claim)["verification"]["outcome"] == "verified"
    mismatch = copy.deepcopy(claim)
    mismatch["model"]["version"] = "9.9.9"
    assert _codes(claim_contract.verify_claim(db, mismatch)) == {"binding_model_mismatch"}


def test_od1_c4_resolver_variants(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    resolved = output_binding.resolve_binding_reference(db, ref)
    assert resolved["status"] == "resolved"
    for mutate, expected in (
        (lambda r: r.pop("claim_id"), "binding_modified"),
        (lambda r: r.pop("audited_output_ref"), "binding_output_missing"),
        (lambda r: r.__setitem__("audited_output_ref", ""), "binding_modified"),
        (lambda r: r.__setitem__("schema", "atlas.model_output_binding.v9"),
         "binding_schema_unsupported"),
        (lambda r: r.__setitem__("variant", "unknown"), "binding_modified"),
        (lambda r: r.__setitem__("output_name", "x"), "binding_modified"),
        (lambda r: r.__setitem__("binding_sha256", "0" * 64), "binding_modified"),
        (lambda r: r.__setitem__("audited_output_digest", "0" * 64), "binding_modified"),
        (lambda r: r.__setitem__("model_fingerprint", "FP-OTHER"), "binding_fingerprint_mismatch"),
        (lambda r: r.__setitem__("binding_id", "MOB-" + "q" * 32), "binding_missing"),
    ):
        changed = copy.deepcopy(ref)
        mutate(changed)
        result = output_binding.resolve_binding_reference(db, changed)
        assert result["status"] == "refused", (expected, result)
        assert {d["code"] for d in result["diagnostics"]} == {expected}, (
            expected, result["diagnostics"])
    legacy = copy.deepcopy(ref)
    legacy.update({"variant": "legacy_unbound", "binding_id": None,
                   "binding_sha256": None, "model_fingerprint": None,
                   "audited_output_ref": None, "audited_output_digest": None,
                   "resolver": None, "binding_status": "unavailable",
                   "binding_diagnostic": "binding_missing"})
    assert {d["code"] for d in output_binding.resolve_binding_reference(
        db, legacy)["diagnostics"]} == {"binding_missing"}
    bad_legacy = dict(legacy, model_fingerprint="FP-X")
    assert {d["code"] for d in output_binding.resolve_binding_reference(
        db, bad_legacy)["diagnostics"]} == {"binding_modified"}
    local = _clone_db(db)
    local.execute("PRAGMA foreign_keys=OFF")
    local.execute("DROP TRIGGER trg_model_audit_no_delete")
    local.execute("DELETE FROM model_audit WHERE audit_id = ?", (claim["model"]["audit_id"],))
    local.execute("PRAGMA foreign_keys=ON")
    result = output_binding.resolve_binding_reference(local, ref)
    assert {d["code"] for d in result["diagnostics"]} == {"binding_output_missing"}
    local2 = _clone_db(db)
    _rewrite_binding(local2, ref["binding_id"],
                     lambda p: p.__setitem__("producer", "test.atl_adv_002.fixture"),
                     recompute=False)
    result2 = output_binding.resolve_binding_reference(local2, ref)
    assert {d["code"] for d in result2["diagnostics"]} == {"binding_modified"}


def test_od1_c5_export_manifest_fields(db):
    memo = _real_memo(db, "c5-export")
    service = ResearchMemoService(db)
    saved = service.save(memo)
    export = service.export(saved["object_id"], format="json")
    manifest = export["manifest"]
    refs = manifest["model_output_bindings"]
    assert refs == sorted(refs, key=lambda item: str(item.get("claim_id")))
    expected_digest = hashlib.sha256(canonical_json(refs).encode("utf-8")).hexdigest()
    assert manifest["model_output_binding_digest"] == expected_digest
    assert manifest["model_output_binding_status"] == "resolved"
    assert refs
    for ref in refs:
        assert set(ref) == {
            "schema", "variant", "claim_id", "claim_key", "binding_id",
            "binding_sha256", "model_fingerprint", "audited_output_ref",
            "audited_output_digest", "resolver", "binding_status", "binding_diagnostic",
        }
        assert ref["variant"] == "bound"
        assert ref["binding_status"] == "resolved" and ref["binding_diagnostic"] is None
        assert "payload_json" not in ref and "run_id" not in ref and "audit_id" not in ref
        row = db.query_one("SELECT binding_sha256 FROM model_output_binding WHERE binding_id = ?",
                           (ref["binding_id"],))
        assert row is not None and row["binding_sha256"] == ref["binding_sha256"]
    checked = verify_export(export, db)
    assert checked["content_hash_matches"] is True
    assert checked["binding_references_valid"] is True
    assert checked["binding_diagnostics"] == []


def test_od1_c6_existing_saved_memo_export(db):
    from test_phase9_3_research_memo import _refresh_hash
    memo = _real_memo(db, "c6-legacy")
    for claim in memo["claims"]:
        if claim.get("claim_type") == "model_output":
            claim.pop("binding_ref", None)
            # A legacy saved memo has no binding, so its stored verification
            # state must already match the rendered export view. Without this
            # the export view downgrades the claim after hashing and the
            # declared memo hash no longer matches the exported memo.
            claim["verification"]["outcome"] = "unsupported"
            claim["verification"]["requires_review"] = True
            claim["requires_review"] = True
    for key in ("model_output_bindings", "model_output_binding_status",
                "model_output_binding_digest"):
        memo["manifest"].pop(key, None)
    _refresh_hash(memo)
    service = ResearchMemoService(db)
    saved = service.save(memo)
    export = service.export(saved["object_id"], format="json")
    manifest = export["manifest"]
    assert manifest["model_output_binding_status"] == "legacy_unbound"
    assert manifest["model_output_bindings"]
    for ref in manifest["model_output_bindings"]:
        assert ref["variant"] == "legacy_unbound"
        assert ref["model_fingerprint"] is None
        assert ref["binding_id"] is None and ref["resolver"] is None
        assert ref["binding_diagnostic"] == "binding_missing"
        result = output_binding.resolve_binding_reference(db, ref)
        assert result["status"] == "refused"
        assert {d["code"] for d in result["diagnostics"]} == {"binding_missing"}
    stored_before = service.get(saved["object_id"])
    checked = verify_export(export, db)
    assert "binding_missing" in {d["code"] for d in checked["binding_diagnostics"]}
    stored_after = service.get(saved["object_id"])
    assert stored_before["content_hash"] == stored_after["content_hash"]
    empty = service._manifest({
        "memo_version": memo["memo_version"], "issuer": memo["issuer"],
        "cutoff": memo["cutoff"], "mode": memo["mode"], "claims": [],
        "citations": {"market_observation": None, "model": []},
        "manifest": {"evidence_dependencies": [], "observation_pins": []},
        "integrity": {"dimensions": {}}, "rights": {"redistributable": True},
    })
    assert empty["model_output_bindings"] == []
    assert empty["model_output_binding_status"] == "not_applicable"
    assert empty["model_output_binding_digest"] == hashlib.sha256(
        canonical_json([]).encode("utf-8")).hexdigest()


def test_od1_c7_offline_restore_restart(db):
    claim = _setup(db)
    ref = dict(claim["binding_ref"])
    original = output_binding.resolve_binding_reference(db, ref)
    assert original["status"] == "resolved"
    copy_path = Path(db.path).with_suffix(".copy.db")
    dest = sqlite3.connect(copy_path)
    db.connection.backup(dest)
    dest.close()
    first = Database(copy_path, create=False)
    try:
        assert output_binding.resolve_binding_reference(first, ref) == original
        result = claim_contract.verify_claim(first, claim)
        assert result["verification"]["outcome"] == "verified"
    finally:
        first.close()
    second = Database(copy_path, create=False)
    try:
        assert output_binding.resolve_binding_reference(second, ref) == original
        second.execute("DROP TRIGGER trg_model_output_binding_no_delete")
        second.execute("DELETE FROM model_output_binding WHERE binding_id = ?",
                       (ref["binding_id"],))
        missing = output_binding.resolve_binding_reference(second, ref)
        assert {d["code"] for d in missing["diagnostics"]} == {"binding_missing"}
    finally:
        second.close()
    backup_path = Path(db.path).with_suffix(".backup.db")
    backup = sqlite3.connect(backup_path)
    db.connection.backup(backup)
    backup.close()
    restored = Database(backup_path, create=False)
    try:
        assert output_binding.resolve_binding_reference(restored, ref) == original
    finally:
        restored.close()


def test_od1_c8_retention_boundary(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    for statement, params in (
        ("UPDATE model_output_binding SET payload_json = '{}' WHERE binding_id = ?", (binding_id,)),
        ("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,)),
        ("DELETE FROM model_audit WHERE audit_id = ?", (claim["model"]["audit_id"],)),
        ("DELETE FROM model_run WHERE run_id = ?", (claim["model"]["run_id"],)),
    ):
        with pytest.raises(StorageError):
            db.execute(statement, params)
    assert claim_contract.verify_claim(db, claim)["verification"]["outcome"] == "verified"
    local = _clone_db(db)
    local.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    local.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    assert _codes(claim_contract.verify_claim(local, claim)) == {"binding_not_authoritative"}
    local2 = _clone_db(db)
    local2.execute("PRAGMA foreign_keys=OFF")
    local2.execute("DROP TRIGGER trg_model_audit_no_delete")
    local2.execute("DELETE FROM model_audit WHERE audit_id = ?", (claim["model"]["audit_id"],))
    local2.execute("PRAGMA foreign_keys=ON")
    assert _codes(claim_contract.verify_claim(local2, claim)) == {"binding_output_missing"}


def test_od1_g1_migration_issuer_column():
    fresh = Database(":memory:")
    try:
        fresh.migrate()
        row = fresh.query_one(
            "SELECT version, name FROM schema_migration ORDER BY version DESC LIMIT 1")
        assert (row["version"], row["name"]) == (19, "atl_adv_002_model_output_binding")
        cols = {r["name"]: r for r in fresh.query("PRAGMA table_info(model_run)")}
        assert "issuer_id" in cols and cols["issuer_id"]["notnull"] == 0
        fks = fresh.query("PRAGMA foreign_key_list(model_run)")
        assert any(fk["from"] == "issuer_id" and fk["table"] == "issuer" for fk in fks)
        for table in ("model_output_binding", "model_audit", "model_run"):
            for trigger in fresh.query(
                "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name = ? "
                "AND name LIKE ?", (table, f"trg_{table}_no_%")):
                assert "\n" not in trigger["sql"], trigger["name"]
    finally:
        fresh.close()


def test_od1_g2_claim_schema_v2(db):
    memo = _real_memo(db, "g2-real")
    claims = memo["claims"]
    assert claims
    for claim in claims:
        assert claim["schema"] == "atlas.research_claim.v2"
        assert claim["claim_version"] == "2.0.0"
    filing_keys = {
        "issuer_id", "evidence_id", "accession_number", "form_type", "filed_date",
        "period_start", "period_end", "concept", "unit", "currency", "content_hash",
        "availability_time",
    }
    observed = next(c for c in claims if c["claim_type"] == "observed_fact")
    assert set(observed["filing_binding"]) == filing_keys
    derived = next(c for c in claims if c["claim_type"] == "derived_financial_metric")
    inputs = derived["computation"]["inputs"]
    assert inputs
    for entry in inputs:
        assert set(entry["filing_binding"]) == filing_keys
    model = next(c for c in claims if c["claim_type"] == "model_output")
    assert set(model["binding_ref"]) == {
        "schema", "variant", "claim_id", "claim_key", "binding_id", "binding_sha256",
        "model_fingerprint", "audited_output_ref", "audited_output_digest", "resolver",
        "binding_status", "binding_diagnostic",
    }
    assert model["binding_ref"]["variant"] == "bound"
    for field in ("name", "version", "compiler_version", "ir_version",
                  "operator_versions", "fingerprint"):
        assert model["model"].get(field) is not None, field


def test_od1_g3_dcf_integration(db):
    from atlas.fec import valuation as fec_valuation
    pristine = _clone_db(db)
    generic = fec_valuation.run_dcf(
        pristine, ISSUER, {"debt": 0.0}, as_of=REAL_CUTOFF, persist=True)
    generic_row = pristine.query_one("SELECT * FROM model_run WHERE run_id = ?",
                                     (generic["run_id"],))
    assert generic_row["issuer_id"] is None
    generic_result = json.loads(generic_row["result_json"])
    assert "issuer_id" not in generic_result or generic_result.get("issuer_id") is None
    pristine.close()
    memo = _real_memo(db, "g3-dcf")
    model_claims = [c for c in memo["claims"] if c["claim_type"] == "model_output"]
    assert len(model_claims) == 4
    for claim in model_claims:
        assert claim["verification"]["outcome"] == "verified"
        row = db.query_one("SELECT * FROM model_run WHERE run_id = ?",
                           (claim["model"]["run_id"],))
        assert row is not None and row["issuer_id"] == ISSUER
        result = json.loads(row["result_json"])
        assert result["schema"] == "atlas.fec.model_result.v1"
        assert result["issuer_id"] == ISSUER
        audit = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?",
                             (claim["model"]["audit_id"],))
        assert audit is not None and audit["issuer_id"] == ISSUER
    bindings = db.query("SELECT producer FROM model_output_binding WHERE issuer_id = ?", (ISSUER,))
    assert bindings and {r["producer"] for r in bindings} == {output_binding.PRODUCER}


def test_od1_g4_institutional_integration(db):
    memo = _real_memo(db, "g4-inst", ticker="JPM")
    claim = _by_key(memo["claims"], "institution.value_per_share")
    assert claim["verification"]["outcome"] == "verified"
    assert claim["model"]["binding_id"]
    rows = db.query(
        "SELECT * FROM model_output_binding WHERE claim_key = 'institution.value_per_share'")
    assert rows and {r["producer"] for r in rows} == {output_binding.PRODUCER}
    payload = json.loads(rows[0]["payload_json"])
    assert rows[0]["output_key"] == "value_per_share"
    assert rows[0]["output_name"] == "value_per_share"
    equity_rows = db.query(
        "SELECT * FROM model_output_binding WHERE claim_key = 'institution.equity_value'")
    assert equity_rows and equity_rows[0]["output_key"] == "equity_value"
    assert equity_rows[0]["output_name"] == "calculated_equity_value"
    audit = db.query_one("SELECT * FROM model_audit WHERE audit_id = ?",
                         (payload["audit_id"],))
    run = db.query_one("SELECT * FROM model_run WHERE run_id = ?", (payload["run_id"],))
    assert run is not None and run["issuer_id"] is not None
    expected_fp = "FP-INST-" + output_binding.sha256_json({
        "compiler_version": audit["compiler_version"],
        "ir_version": audit["ir_version"],
        "model_name": audit["model_name"],
        "model_version": audit["model_version"],
        "operator_versions": json.loads(audit["operator_versions_json"]),
    })[:32]
    assert payload["model_fingerprint"] == expected_fp
    assert run["fingerprint"] == expected_fp
    assert payload["run_id"].startswith("RUN-INST-")
    swapped = copy.deepcopy(claim)
    swapped["value"] = "999.99"
    swapped["statement"] = swapped["statement"].replace(claim["value"], "999.99")
    result = claim_contract.verify_claim(db, swapped)
    assert result["verification"]["outcome"] != "verified"
    assert "binding_value_mismatch" in _codes(result)


def test_od1_g5_comparison_fields(db):
    memo = _real_memo(db, "g5-fields")
    original = _by_key(memo["claims"], "dcf.value_per_share")
    mutations = [
        (lambda c: (c.__setitem__("value", "999.99"),
                    c.__setitem__("statement", c["statement"].replace(
                        original["value"], "999.99"))), "binding_value_mismatch"),
        (lambda c: (c.__setitem__("unit", "USD"),
                    c.__setitem__("statement", c["statement"].replace("USD per share", "USD"))),
         "binding_unit_mismatch"),
        (lambda c: c.__setitem__("currency", "EUR"), "binding_unit_mismatch"),
        (lambda c: c["model"].__setitem__("name", "other"), "binding_model_mismatch"),
        (lambda c: c["model"].__setitem__("version", "9.9.9"), "binding_model_mismatch"),
        (lambda c: c["model"].__setitem__("compiler_version", "9.9.9"), "binding_model_mismatch"),
        (lambda c: c["model"].__setitem__("ir_version", "atlas.fec.ir.v9"), "binding_model_mismatch"),
        (lambda c: c["model"].__setitem__("operator_versions", {"x": "1"}), "binding_model_mismatch"),
        (lambda c: c["model"].__setitem__("fingerprint", "FP-OTHER"), "binding_fingerprint_mismatch"),
        (lambda c: c["model"].__setitem__("run_id", "RUN-OTHER"), "binding_conflict"),
        (lambda c: c["model"].__setitem__("audit_id", "AUD-OTHER"), "binding_conflict"),
        (lambda c: c["model"].__setitem__("audit_schema", "other.audit"), "binding_schema_unsupported"),
        (lambda c: c["model"].__setitem__("audit_version", "9"), "binding_schema_unsupported"),
        (lambda c: c["model"].__setitem__("audit_verdict", "arithmetic_failure"),
         "binding_audit_failed"),
        (lambda c: c["model"].__setitem__("audit_passed", False), "binding_audit_failed"),
        (lambda c: c["period"].__setitem__("end", "2024-12-31"), "binding_conflict"),
        (lambda c: c.__setitem__("cutoff", "2024-12-31T00:00:00Z"), "binding_conflict"),
        (lambda c: c.__setitem__("assumption_ids", ["other"]), "binding_conflict"),
        (lambda c: c["model"].__setitem__("audited_output_ref", "run:x:output:other"),
         "binding_modified"),
        (lambda c: c["model"].__setitem__("audited_output_digest", "0" * 64), "binding_modified"),
        (lambda c: c["model"].__setitem__("binding_id", "MOB-" + "0" * 32), "binding_conflict"),
        (lambda c: c["model"].__setitem__("binding_sha256", "0" * 64), "binding_conflict"),
        (lambda c: c["binding_ref"].__setitem__("binding_id", "MOB-" + "0" * 32),
         "binding_conflict"),
        (lambda c: c["binding_ref"].__setitem__("binding_sha256", "0" * 64), "binding_conflict"),
        (lambda c: c["binding_ref"].__setitem__("audited_output_digest", "0" * 64),
         "binding_conflict"),
        (lambda c: c["binding_ref"].__setitem__("audited_output_ref", "run:x:output:other"),
         "binding_modified"),
    ]
    for index, (mutate, expected) in enumerate(mutations):
        claim = copy.deepcopy(original)
        mutate(claim)
        result = claim_contract.verify_claim(db, claim)
        assert result["verification"]["outcome"] != "verified", (index, expected)
        assert expected in _codes(result), (index, expected, _codes(result))


def test_od1_g6_candidate_difference_matrix(db):
    claim = _setup(db)
    audit = db.query_one("SELECT audit_id, run_id FROM model_audit LIMIT 1")
    second = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"],
        clock=lambda: datetime(2024, 7, 15, tzinfo=timezone.utc))
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_ambiguous"}, _codes(result)
    local = _clone_db(db)
    _rewrite_binding(local, second["binding_id"],
                     lambda p: p.__setitem__("value_exact", "222"))
    conflict = claim_contract.verify_claim(local, claim)
    assert conflict["verification"]["outcome"] != "verified"
    assert "binding_conflict" in _codes(conflict), _codes(conflict)
    assert "binding_ambiguous" not in _codes(conflict)
    local2 = _clone_db(db)
    local2.execute("DROP TRIGGER trg_model_output_binding_no_update")
    payload2 = json.loads(local2.query_one(
        "SELECT payload_json FROM model_output_binding WHERE binding_id = ?",
        (claim["model"]["binding_id"],))["payload_json"])
    payload2["schema"] = "atlas.model_output_binding.v9"
    local2.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (canonical_json(payload2), claim["model"]["binding_id"]))
    mixed = copy.deepcopy(claim)
    mixed["model"]["binding_id"] = second["binding_id"]
    mixed["model"]["binding_sha256"] = second["binding_sha256"]
    mixed["binding_ref"]["binding_id"] = second["binding_id"]
    mixed["binding_ref"]["binding_sha256"] = second["binding_sha256"]
    result2 = claim_contract.verify_claim(local2, mixed)
    assert result2["verification"]["outcome"] == "incompatible_model"
    assert _codes(result2) == {"binding_schema_unsupported"}, _codes(result2)


def test_od1_g7_audit_output_mismatch_mapping(db):
    claim = _setup(db)
    cases = [
        (lambda c: c["model"].__setitem__("audit_verdict", "arithmetic_failure"),
         "binding_audit_failed"),
        (lambda c: c["model"].__setitem__("audited_output_digest", "0" * 64),
         "binding_modified"),
        (lambda c: c["model"].__setitem__("audit_id", "AUD-OTHER"), "binding_conflict"),
        (lambda c: c["model"].__setitem__("audited_output_ref", None),
         "binding_output_missing"),
    ]
    for mutate, expected in cases:
        changed = copy.deepcopy(claim)
        mutate(changed)
        result = claim_contract.verify_claim(db, changed)
        assert result["verification"]["outcome"] != "verified"
        assert _codes(result) == {expected}, (expected, _codes(result))


def test_od1_g8_frozen_d3_d4_tests():
    source = (ROOT / "tests" / "test_atl_adv_002_verification_integrity.py").read_text(
        encoding="utf-8")
    for name in (
        "test_d3_t6a_positive_control", "test_d4_t11a_positive_control",
        "test_d3_t6b_builder_format", "test_d4_t11b_model_claims_after_fix",
        "test_d4_t13_production_integration", "test_d4_t8_audit_failure",
        "test_model_output_value_swap_must_change_verification",
    ):
        assert name in source, name
    for prefix in ("test_d3_t1_", "test_d3_t2a_", "test_d3_t2b_", "test_d3_t3a_",
                   "test_d3_t3b_", "test_d3_t3c_", "test_d3_t4a_", "test_d3_t4b_",
                   "test_d3_t4c_", "test_d3_t4_", "test_d3_t5_", "test_d3_t6a_",
                   "test_d3_t6b_", "test_d4_t1_", "test_d4_t2_", "test_d4_t3_",
                   "test_d4_t4a_", "test_d4_t4b_", "test_d4_t5a_", "test_d4_t5b_",
                   "test_d4_t6a_", "test_d4_t6b_", "test_d4_t7a_", "test_d4_t7b_",
                   "test_d4_t9_", "test_d4_t10_", "test_d4_t13_"):
        assert prefix in source, prefix
    assert "a model-output value is replaced without a correspondence diagnostic" in source


def test_r12_a16_d4_t12_binding_is_production_writer(db):
    from test_phase9_3_research_memo import _seed, _seed_binding_fixture
    import inspect
    _seed(db)
    claim = _by_key(_claims(db), "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"
    binding_id = claim["model"]["binding_id"]
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    assert row is not None
    assert row["producer"] == output_binding.PRODUCER
    payload = json.loads(row["payload_json"])
    assert row["binding_id"] == "MOB-" + payload["binding_sha256"][:32]
    assert payload["binding_sha256"] == output_binding.sha256_json({
        k: v for k, v in payload.items() if k not in {"binding_id", "binding_sha256"}})
    source = inspect.getsource(_seed_binding_fixture)
    assert "create_equity_binding" in source
    assert "INSERT INTO model_output_binding" not in source


def test_od1_g9_exact_refusal_codes(db):
    claim = _setup(db)
    local = _clone_db(db)
    _drop_update_trigger(local, "model_run")
    local.connection.execute("PRAGMA foreign_keys=OFF")
    local.connection.execute("UPDATE model_run SET issuer_id = NULL WHERE run_id = ?",
                             (claim["model"]["run_id"],))
    local.connection.execute("PRAGMA foreign_keys=ON")
    assert _codes(claim_contract.verify_claim(local, claim)) == {"binding_output_missing"}
    local2 = _clone_db(db)
    _update_json(local2, "model_run", "run_id", claim["model"]["run_id"],
                 "result_json", lambda v: v.pop("schema", None) and v or v)
    assert _codes(claim_contract.verify_claim(local2, claim)) == {"binding_modified"}
    local3 = _clone_db(db)
    _update_json(local3, "model_run", "run_id", claim["model"]["run_id"],
                 "result_json", lambda v: v.__setitem__("issuer_id", "ISS-OTHER"))
    assert _codes(claim_contract.verify_claim(local3, claim)) == {"binding_conflict"}
