"""ATL-ADV-002 D4 binding store, writer and verification acceptance tests."""

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

import pytest

from atlas.core.errors import StorageError, ValidationError
from atlas.fec.ir import canonical_json
from atlas.research import claims as claim_contract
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
    assert "binding_output_missing" in _codes(result)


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
    mutated = json.loads(json.dumps(claim))
    mutated["binding_ref"]["binding_id"] = "MOB-" + "0" * 32
    result = claim_contract.verify_claim(db, mutated)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_conflict"}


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
    assert "binding_modified" in {item["code"] for item in checked["binding_diagnostics"]}


def test_r10_row22_absent_export_output_ref_returns_output_missing(db):
    memo = _real_memo(db, "row22-export")
    service = ResearchMemoService(db)
    saved = service.save(memo)
    export = service.export(saved["object_id"], format="json")
    tampered = json.loads(json.dumps(export["manifest"]))
    tampered["model_output_bindings"][0].pop("audited_output_ref")
    bad = dict(export)
    bad["manifest"] = tampered
    checked = verify_export(bad, db)
    codes = {item["code"] for item in checked["binding_diagnostics"]}
    assert checked["binding_references_valid"] is False
    assert "binding_output_missing" in codes


def test_r10_row24_out_of_boundary_deletion_split(db):
    claim = _setup(db)
    binding_id = claim["model"]["binding_id"]
    db.execute("DROP TRIGGER trg_model_output_binding_no_delete")
    db.connection.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    with_claim = claim_contract.verify_claim(db, claim)
    assert _codes(with_claim) == {"binding_not_authoritative"}
    no_claim = claim_contract.verify_claim(db, _by_key(_claims(db), "dcf.value_per_share"))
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
