"""ATL-ADV-002: identical institutional run conflicts must re-raise."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from atlas.fec.ir import canonical_json
from atlas.research import regulatory
from atlas.research.equity import EquityResearchService
from atlas.research.output_binding import BindingAuthorityError
from atlas.storage.db import Database

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    path = tmp_path_factory.mktemp("adv002-run-conflict") / "phase9.db"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_phase9_db.py"),
         "--db", str(path), "--tickers", "JPM,GS,UNH"],
        check=True, capture_output=True,
    )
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
