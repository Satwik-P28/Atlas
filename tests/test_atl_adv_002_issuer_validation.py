"""ATL-ADV-002: execution rejects invalid issuer_id values."""

from __future__ import annotations

import pytest

from atlas.core.errors import ValidationError
from atlas.fec import ExecutionEngine, compile_model
from atlas.storage.db import Database


def _db(tmp_path):
    db = Database(tmp_path / "atlas.db")
    db.migrate()
    db.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        ("ISS-VALID", "0000320193", "Valid Issuer", "operating_company", 1, "test",
         "2024-06-30T00:00:00Z", "2024-06-30T00:00:00Z"),
    )
    return db


def _model():
    return compile_model({
        "schema_version": "atlas.model.v1", "name": "Issuer validation",
        "interface": "equation",
        "inputs": [
            {"name": "price", "type": "Price[USD]"},
            {"name": "shares", "type": "Shares"},
        ],
        "equations": [{"name": "market_cap", "expr": "price * shares"}],
        "outputs": ["market_cap"],
    })


def test_execute_rejects_empty_non_string_and_unknown_issuer_id(tmp_path):
    db = _db(tmp_path)
    engine = ExecutionEngine(db)
    model = _model()
    inputs = {"price": 25, "shares": 4}
    for value in ("", "   ", 123, "ISS-UNKNOWN"):
        with pytest.raises(ValidationError) as caught:
            engine.execute(model, inputs, persist=False, issuer_id=value)
        assert caught.value.context["code"] == "issuer_invalid"
        assert caught.value.context["issuer_id"] == value
    result = engine.execute(model, inputs, persist=False, issuer_id="ISS-VALID")
    assert result["outputs"]["market_cap"] == 100.0
    db.close()
