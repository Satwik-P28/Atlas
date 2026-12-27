"""ATL-ADV-002: identical institutional run conflicts must re-raise."""

from __future__ import annotations

import inspect
import json
import subprocess
import sys
from pathlib import Path

import pytest

from atlas.fec.ir import canonical_json
from atlas.research import output_binding, regulatory
from atlas.research.equity import EquityResearchService
from atlas.research.output_binding import BindingAuthorityError
from atlas.storage.db import Database

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    path = tmp_path_factory.mktemp("adv002-run-conflict") / "phase9.db"
    artifact = ROOT / "artifacts" / "phase9_coverage_build.json"
    original = artifact.read_bytes() if artifact.exists() else None
    try:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_phase9_db.py"),
             "--db", str(path), "--tickers", "JPM,GS,UNH"],
            check=True, capture_output=True,
        )
    finally:
        if original is not None:
            artifact.write_bytes(original)
    db = Database(path, create=False)
    db.migrate()
    regulatory.seed_entities(db)
    for fixture in sorted((ROOT / "fixtures" / "regulatory").glob("fdic_*.json")):
        regulatory.ingest_fdic_payload(db, json.loads(fixture.read_text()))
    yield db
    db.close()


def test_identical_run_conflict_re_raises_and_does_not_create_new_run(live):
    db = live
    svc = EquityResearchService(db)
    before = db.scalar("SELECT COUNT(*) FROM model_run")
    svc.valuation("JPM", as_of="2025-07-01")
    runs = db.query(
        "SELECT run_id, result_json FROM model_run WHERE as_of = ?",
        ("2025-07-01T00:00:00Z",),
    )
    assert len(runs) == 1
    after_create = db.scalar("SELECT COUNT(*) FROM model_run")
    assert after_create == before + 1
    run_id = runs[0]["run_id"]
    db.execute("DROP TRIGGER trg_model_run_no_update")
    changed = json.loads(runs[0]["result_json"])
    changed["outputs"]["value_per_share"] = float(changed["outputs"]["value_per_share"]) + 1.0
    db.connection.execute(
        "UPDATE model_run SET result_json = ? WHERE run_id = ?",
        (canonical_json(changed), run_id),
    )
    with pytest.raises(BindingAuthorityError) as caught:
        svc.valuation("JPM", as_of="2025-07-01")
    assert caught.value.reason == "run_conflict"
    assert db.scalar("SELECT COUNT(*) FROM model_run") == after_create


def test_direct_persist_call_outside_equity_is_rejected(live):
    # atlas.research.equity is imported above. A direct call from this test module
    # must still fail the output_binding caller-authorization check.
    with pytest.raises(BindingAuthorityError) as caught:
        output_binding.persist_institution_execution(
            live, issuer_id="ISS-DIRECT", model={}, as_of="2025-07-01T00:00:00Z",
        )
    assert caught.value.reason == "caller_not_allowed"


def test_equity_module_exposes_no_model_run_delegate(live):
    # The equity module is imported above. This external module must not be able
    # to insert a model_run row through any equity attribute or delegate. Enumerate
    # persist-like attributes dynamically so a new delegate fails this test.
    from atlas.research import equity as equity_module

    issuer_id = live.query_one(
        "SELECT issuer_id FROM issuer ORDER BY issuer_id LIMIT 1"
    )["issuer_id"]
    model = {
        "method": "residual_income",
        "model_version": "1.0.0",
        "inputs": {},
        "outputs": {"value_per_share": 1.0},
        "assumptions": {},
    }
    as_of = "2025-07-01T00:00:00Z"
    forbidden_names = (
        "_persist_institution_execution",
        "_persist_policy",
        "_original_persist_institution_execution",
        "persist_institution_execution",
    )
    assert [name for name in forbidden_names if hasattr(equity_module, name)] == []

    required = {"db", "issuer_id", "model", "as_of"}
    attempted = []
    for name, value in sorted(vars(equity_module).items()):
        if not callable(value):
            continue
        try:
            parameters = inspect.signature(value).parameters
        except (TypeError, ValueError):
            continue
        if not required.issubset(parameters):
            continue
        attempted.append(name)
        before = live.scalar("SELECT COUNT(*) FROM model_run")
        with pytest.raises(BindingAuthorityError) as caught:
            value(live, issuer_id=issuer_id, model=model, as_of=as_of)
        assert caught.value.reason == "caller_not_allowed"
        assert live.scalar("SELECT COUNT(*) FROM model_run") == before
    assert attempted == []
