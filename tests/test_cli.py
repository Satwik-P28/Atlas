"""CLI behaviour: every documented command must execute and print useful output."""

from __future__ import annotations

import io
import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from atlas.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
RESTATEMENT = str(FIXTURES / "sec_restatement")
MARKET_CSV = str(FIXTURES / "market" / "aapl_split_bars.csv")
RESTATEMENT_CIK = "1999999"
APPLE_CIK = "320193"


@pytest.fixture()
def cli_db(tmp_path, capsys):
    path = str(tmp_path / "cli.db")
    assert main(["--db", path, "init"]) == 0
    capsys.readouterr()
    return path


def test_init_reports_schema(cli_db, capsys):
    assert main(["--db", cli_db, "--json", "stats"]) == 0
    payload = json.loads(capsys.readouterr().out)
    from atlas.storage.migrations import LATEST_VERSION

    assert payload["schema_version"] == LATEST_VERSION
    assert "evidence" in payload["tables"]


def test_concepts_lists_registry(cli_db, capsys):
    assert main(["--db", cli_db, "--json", "concepts"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert "revenue" in payload["concepts"]
    assert "gross_profit" in payload["derivations"]


def test_sec_sync_offline_then_query(cli_db, capsys):
    assert main(["--db", cli_db, "sec", "sync", "--cik", RESTATEMENT_CIK, "--offline", RESTATEMENT]) == 0
    sync_output = capsys.readouterr().out
    assert "issuer" in sync_output

    assert main(["--db", cli_db, "--json", "facts", "--cik", RESTATEMENT_CIK, "--concept", "revenue"]) == 0
    facts = json.loads(capsys.readouterr().out)
    assert facts["facts"]
    assert facts["mode"] == "public_available"
    assert facts["completeness"] == "complete_for_query"
    evidence_id = facts["facts"][0]["evidence_id"]

    assert main(["--db", cli_db, "--json", "explain", "--evidence-id", evidence_id]) == 0
    explained = json.loads(capsys.readouterr().out)
    assert explained["record"]["evidence_id"] == evidence_id
    assert explained["narrative"]
    assert explained["source"]["redistribution"] == "public_domain"


def test_asof_query_does_not_leak_the_restatement(cli_db, capsys):
    assert main(["--db", cli_db, "sec", "sync", "--cik", RESTATEMENT_CIK, "--offline", RESTATEMENT]) == 0
    capsys.readouterr()
    assert main(["--db", cli_db, "asof", "--cik", RESTATEMENT_CIK, "--date", "2024-06-01",
                 "--concept", "revenue"]) == 0
    text = capsys.readouterr().out
    assert "100000000" in text
    assert "90000000" not in text
    assert "not available at the requested instant" in text


def test_entity_show_and_securities(cli_db, capsys):
    assert main(["--db", cli_db, "sec", "sync", "--cik", RESTATEMENT_CIK, "--offline", RESTATEMENT]) == 0
    capsys.readouterr()
    assert main(["--db", cli_db, "--json", "entity", "show", "--cik", RESTATEMENT_CIK]) == 0
    payload = json.loads(capsys.readouterr().out)
    securities = payload["profile"]["securities"]
    assert securities and securities[0]["security"]["security_id"].startswith("SEC-")
    assert securities[0]["tickers"][0]["ticker"] == "ATLR"


def test_bars_import_show_and_validate(cli_db, capsys):
    assert main(["--db", cli_db, "sec", "sync", "--cik", RESTATEMENT_CIK, "--offline", RESTATEMENT]) == 0
    capsys.readouterr()
    assert main(["--db", cli_db, "--json", "entity", "show", "--cik", RESTATEMENT_CIK]) == 0
    profile = json.loads(capsys.readouterr().out)
    security_id = profile["profile"]["securities"][0]["security"]["security_id"]

    assert main(["--db", cli_db, "bars", "import", "--file", MARKET_CSV, "--security-id", security_id,
                 "--mic", "XNAS"]) == 0
    imported = capsys.readouterr().out
    assert "inserted=8" in imported

    assert main(["--db", cli_db, "bars", "show", "--security-id", security_id, "--mic", "XNAS",
                 "--start", "2020-08-01", "--end", "2020-09-30"]) == 0
    raw = capsys.readouterr().out
    assert "499.23" in raw

    assert main(["--db", cli_db, "actions", "add", "--security-id", security_id, "--type", "split",
                 "--ex-date", "2020-08-31", "--ratio", "4:1", "--available-at", "2020-08-28T20:30:00Z"]) == 0
    capsys.readouterr()
    assert main(["--db", cli_db, "actions", "list", "--security-id", security_id]) == 0
    actions = capsys.readouterr().out
    assert "split" in actions

    assert main(["--db", cli_db, "bars", "show", "--security-id", security_id, "--mic", "XNAS",
                 "--start", "2020-08-01", "--end", "2020-09-30", "--adjustment", "split"]) == 0
    adjusted = capsys.readouterr().out
    assert "124.8075" in adjusted

    assert main(["--db", cli_db, "bars", "validate", "--security-id", security_id, "--mic", "XNAS"]) == 0


def test_stats_and_validate_return_success_on_clean_data(cli_db, capsys):
    assert main(["--db", cli_db, "sec", "sync", "--cik", RESTATEMENT_CIK, "--offline", RESTATEMENT]) == 0
    capsys.readouterr()
    assert main(["--db", cli_db, "validate"]) == 0
    capsys.readouterr()
    assert main(["--db", cli_db, "--json", "stats"]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["evidence"]["evidence_records"] > 0


def test_cli_missing_selector_is_a_domain_error(cli_db, capsys):
    code = main(["--db", cli_db, "entity", "show"])
    captured = capsys.readouterr()
    assert code == 2
    assert "requires --cik" in captured.err


def test_cli_reports_domain_errors_without_traceback(cli_db, capsys):
    code = main(["--db", cli_db, "explain", "--evidence-id", "EV-nope"])
    captured = capsys.readouterr()
    assert code == 2
    assert "error:" in captured.err


def test_demo_writes_the_database_the_operator_named(tmp_path, monkeypatch, capsys):
    """`atlas --db X demo` must populate X, not the default demonstration file.

    The packaged-install harness certified MCP against X and got an empty database because
    the demonstration ignored the flag; the failure looked like an MCP transport problem.
    """
    monkeypatch.chdir(tmp_path)
    requested = tmp_path / "named.db"
    assert main(["--db", str(requested), "demo", "--keep"]) == 0
    capsys.readouterr()
    assert requested.is_file()
    assert not (tmp_path / "var" / "demo" / "atlas-demo.db").exists()

    # The demonstration is only useful if it left evidence behind to research.
    assert main(["--db", str(requested), "--json", "stats"]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["evidence"]["evidence_records"] > 0


def test_demo_defaults_to_its_own_database(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["demo", "--keep"]) == 0
    capsys.readouterr()
    assert (tmp_path / "var" / "demo" / "atlas-demo.db").is_file()


# --------------------------------------------------------------------------- #
# --db-path must select the database for serve and mcp
# --------------------------------------------------------------------------- #
@pytest.fixture()
def apple_db(tmp_path, capsys):
    """A database that contains the demonstration issuer (Apple, CIK 320193)."""
    path = str(tmp_path / "apple.db")
    assert main(["--db", path, "init"]) == 0
    assert main(["--db", path, "sec", "sync", "--cik", APPLE_CIK,
                 "--offline", str(FIXTURES / "sec")]) == 0
    capsys.readouterr()
    return path


def _serve_health(apple_db, monkeypatch, argv):
    """Run `serve` with uvicorn replaced, so the mounted app can answer /api/health."""
    import uvicorn
    from fastapi.testclient import TestClient

    health: dict = {}

    def fake_run(app, **kwargs):  # noqa: ARG001 - only the app is needed
        health.update(TestClient(app).get("/api/health").json())

    monkeypatch.setattr(uvicorn, "run", fake_run)
    assert main(argv) == 0
    return health


def test_serve_honours_db_path(apple_db, tmp_path, monkeypatch, capsys):
    unused = str(tmp_path / "unused.db")
    health = _serve_health(apple_db, monkeypatch, ["--db", unused, "serve", "--db-path", apple_db])
    assert apple_db in capsys.readouterr().err
    assert health["database"] == apple_db
    assert health["issuers"] > 0
    assert health["evidence"] > 0


def test_serve_keeps_global_db_without_db_path(apple_db, monkeypatch):
    health = _serve_health(apple_db, monkeypatch, ["--db", apple_db, "serve"])
    assert health["database"] == apple_db
    assert health["issuers"] > 0


def _mcp_payload(messages: list[dict]) -> str:
    return "\n".join(json.dumps(message) for message in messages) + "\n"


def test_mcp_honours_db_path(apple_db, tmp_path, monkeypatch):
    from atlas.mcp.protocol import PROTOCOL_VERSION

    unused = str(tmp_path / "unused.db")
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "search_companies", "arguments": {"q": "Apple"}}},
    ]
    stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdin", io.StringIO(_mcp_payload(messages)))
    monkeypatch.setattr(sys, "stdout", stdout)
    assert main(["--db", unused, "mcp", "--db-path", apple_db]) == 0

    # A tools/call runs on the server's worker pool, so its reply can land just
    # after serve() returns. Wait for it instead of depending on process exit.
    payload = None
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and payload is None:
        for line in stdout.getvalue().splitlines():
            try:
                response = json.loads(line)
            except json.JSONDecodeError:
                continue
            if response.get("id") == 2 and "result" in response:
                payload = response["result"]["structuredContent"]
        if payload is None:
            time.sleep(0.02)
    assert payload is not None, stdout.getvalue()
    assert payload["count"] >= 1
    assert any("Apple" in (item.get("legal_name") or "") for item in payload["items"])


def test_db_path_must_exist_and_be_an_atlas_database(tmp_path, capsys):
    unused = str(tmp_path / "unused.db")
    missing = str(tmp_path / "absent.db")
    assert main(["--db", unused, "serve", "--db-path", missing]) == 2
    assert "database does not exist" in capsys.readouterr().err
    assert main(["--db", unused, "mcp", "--db-path", missing]) == 2
    assert "database does not exist" in capsys.readouterr().err

    text_file = tmp_path / "notes.txt"
    text_file.write_text("not a database")
    assert main(["serve", "--db-path", str(text_file)]) == 2
    assert "not a SQLite database" in capsys.readouterr().err

    foreign = tmp_path / "foreign.db"
    connection = sqlite3.connect(foreign)
    connection.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
    connection.commit()
    connection.close()
    assert main(["mcp", "--db-path", str(foreign)]) == 2
    assert "not an Atlas database" in capsys.readouterr().err
