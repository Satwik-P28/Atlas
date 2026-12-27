"""CLI behaviour: every documented command must execute and print useful output."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from atlas.cli import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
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


def test_demo_missing_fixtures_names_the_fixtures_option(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    missing = tmp_path / "missing-fixtures"
    code = main(["demo", "--db-path", str(tmp_path / "demo.db"), "--fixtures", str(missing)])
    captured = capsys.readouterr()
    assert code == 2
    assert "fixture directory does not exist" in captured.err
    assert "--fixtures" in captured.err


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


def test_serve_honours_db_path(apple_db, monkeypatch, capsys):
    health = _serve_health(apple_db, monkeypatch, ["serve", "--db-path", apple_db])
    assert apple_db in capsys.readouterr().err
    assert health["database"] == apple_db
    assert health["issuers"] > 0
    assert health["evidence"] > 0


def test_serve_keeps_global_db_without_db_path(apple_db, monkeypatch):
    health = _serve_health(apple_db, monkeypatch, ["--db", apple_db, "serve"])
    assert health["database"] == apple_db
    assert health["issuers"] > 0


def test_serve_accepts_an_initialised_empty_database(cli_db, monkeypatch):
    """An Atlas database with no financial evidence is valid: it has the Atlas identity."""
    health = _serve_health(cli_db, monkeypatch, ["serve", "--db-path", cli_db])
    assert health["database"] == cli_db
    assert health["evidence"] == 0


def test_genuine_old_schema_database_is_accepted_and_migrated(tmp_path, monkeypatch):
    """A real database at migration 001 passes the probe and is migrated on open."""
    from atlas.storage.db import Database
    from atlas.storage.migrations import LATEST_VERSION

    path = str(tmp_path / "old-schema.db")
    database = Database(path)
    assert database.migrate(target=1) == [1]
    assert database.schema_version() == 1
    database.close()

    health = _serve_health(path, monkeypatch, ["serve", "--db-path", path])
    assert health["database"] == path

    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == LATEST_VERSION
    finally:
        connection.close()


def _spawn_mcp(*argv: str):
    """Start `atlas ... mcp` as a real subprocess, the way an MCP client does."""
    process = subprocess.Popen(
        [sys.executable, "-m", "atlas", *argv],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, bufsize=1,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    inbox: "queue.Queue[str | None]" = queue.Queue()

    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            inbox.put(line)
        inbox.put(None)

    threading.Thread(target=pump, daemon=True).start()
    return process, inbox


def _send(process: "subprocess.Popen[str]", message: dict) -> None:
    assert process.stdin is not None
    process.stdin.write(json.dumps(message) + "\n")
    process.stdin.flush()


def _await_response(inbox: "queue.Queue[str | None]", request_id: int, *, timeout: float = 60.0) -> dict:
    """Return the response carrying ``request_id``; fail loudly if it never arrives."""
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(f"no JSON-RPC response for id {request_id} within {timeout:g}s")
        try:
            line = inbox.get(timeout=remaining)
        except queue.Empty:
            raise AssertionError(
                f"no JSON-RPC response for id {request_id} within {timeout:g}s"
            ) from None
        if line is None:
            raise AssertionError(f"server closed stdout before response id {request_id}")
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("id") == request_id:
            return message


def test_mcp_honours_db_path(apple_db, tmp_path):
    """`atlas mcp --db-path X` must answer from X.

    The client keeps stdin open until the tools/call reply arrives, which is what a real
    client does. Closing stdin straight after the request races the server's own shutdown
    and can cancel the reply, so this test does not depend on that ordering.
    """
    from atlas.mcp.protocol import PROTOCOL_VERSION

    process, inbox = _spawn_mcp("mcp", "--db-path", apple_db)
    try:
        _send(process, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                   "clientInfo": {"name": "pytest", "version": "1"}}})
        assert "result" in _await_response(inbox, 1)
        _send(process, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        _send(process, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "search_companies", "arguments": {"q": "Apple"}}})
        response = _await_response(inbox, 2)
    finally:
        if process.stdin is not None:
            process.stdin.close()
    assert "result" in response, response
    payload = response["result"]["structuredContent"]
    assert payload["count"] >= 1
    assert any("Apple" in (item.get("legal_name") or "") for item in payload["items"])

    # Closing stdin ends the session promptly: no long tail wait for a lost reply.
    closed_at = time.monotonic()
    assert process.wait(timeout=15) == 0
    assert time.monotonic() - closed_at < 10


def test_db_path_must_exist_and_be_an_atlas_database(tmp_path, monkeypatch, capsys):
    import uvicorn

    started: list = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(args))

    missing = str(tmp_path / "absent.db")
    assert main(["serve", "--db-path", missing]) == 2
    assert "database does not exist" in capsys.readouterr().err
    assert main(["mcp", "--db-path", missing]) == 2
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
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "not an Atlas database" in captured.err
    assert "Traceback" not in captured.err

    # Every rejection above must happen before a server starts or a file is created.
    assert started == []
    assert not Path(missing).exists()


def test_conflicting_db_and_db_path_are_refused(cli_db, tmp_path, monkeypatch, capsys):
    """Passing --db and --db-path with different values is an error, not an override."""
    import uvicorn

    started: list = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(args))
    other = str(tmp_path / "other.db")
    assert main(["--db", other, "init"]) == 0
    capsys.readouterr()

    assert main(["--db", cli_db, "serve", "--db-path", other]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "conflict" in captured.err.lower()
    assert cli_db in captured.err and other in captured.err
    assert "Traceback" not in captured.err
    assert started == []

    assert main(["--db", cli_db, "mcp", "--db-path", other]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "conflict" in captured.err.lower()
    assert cli_db in captured.err and other in captured.err
    assert "Traceback" not in captured.err


def test_repeated_database_flags_with_different_values_are_refused(
        cli_db, tmp_path, monkeypatch, capsys):
    import uvicorn

    started: list = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(args))
    other = str(tmp_path / "other.db")
    assert main(["--db", other, "init"]) == 0
    capsys.readouterr()

    assert main(["serve", "--db-path", cli_db, "--db-path", other]) == 2
    captured = capsys.readouterr()
    assert "conflict" in captured.err.lower()
    assert cli_db in captured.err and other in captured.err
    assert "Traceback" not in captured.err
    assert started == []

    assert main(["--db", cli_db, "--db", other, "stats"]) == 2
    captured = capsys.readouterr()
    assert "conflict" in captured.err.lower()
    assert cli_db in captured.err and other in captured.err
    assert "Traceback" not in captured.err


def test_repeated_identical_database_flag_values_are_accepted(
        cli_db, monkeypatch, capsys):
    """Repeating a flag with the same value names one target and is harmless."""
    assert main(["--db", cli_db, "--db", cli_db, "--json", "stats"]) == 0
    capsys.readouterr()
    health = _serve_health(
        cli_db, monkeypatch,
        ["--db", cli_db, "serve", "--db-path", cli_db, "--db-path", cli_db],
    )
    assert health["database"] == cli_db


@pytest.mark.parametrize("command", ["serve", "mcp"])
@pytest.mark.parametrize("empty", ["", "   "])
def test_explicit_empty_db_path_is_refused_without_creating_a_database(
        tmp_path, monkeypatch, capsys, command, empty):
    """An explicitly empty --db-path is invalid, not the same as an omitted flag."""
    import uvicorn

    started: list = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(args))
    monkeypatch.chdir(tmp_path)

    assert main([command, "--db-path", empty]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "--db-path" in captured.err
    assert "empty" in captured.err
    assert "Traceback" not in captured.err
    assert started == []
    assert not (tmp_path / "var").exists()


def test_explicit_empty_global_db_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["--db", "  ", "stats"]) == 2
    captured = capsys.readouterr()
    assert "--db" in captured.err
    assert "empty" in captured.err
    assert "Traceback" not in captured.err
    assert not (tmp_path / "var").exists()

# --------------------------------------------------------------------------- #
# Refusing the wrong database must not touch it, and must not crash
# --------------------------------------------------------------------------- #
_SQLITE_HEADER = b"SQLite format 3\x00"


def _fingerprint(path: Path) -> tuple[str, int, int]:
    status = path.stat()
    return hashlib.sha256(path.read_bytes()).hexdigest(), status.st_size, status.st_mtime_ns


def _journal_mode(path: Path) -> str:
    connection = sqlite3.connect(path)
    try:
        return str(connection.execute("PRAGMA journal_mode").fetchone()[0])
    finally:
        connection.close()


def test_a_rejected_database_is_left_byte_for_byte_unchanged(tmp_path, capsys):
    """The validation probe must be read-only: no WAL switch, no pragma writes, no schema."""
    foreign = tmp_path / "foreign.db"
    connection = sqlite3.connect(foreign)
    connection.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY, note TEXT)")
    connection.execute("INSERT INTO unrelated (note) VALUES ('keep me')")
    connection.commit()
    connection.close()
    assert _journal_mode(foreign) == "delete"
    before = _fingerprint(foreign)

    assert main(["serve", "--db-path", str(foreign)]) == 2
    assert "not an Atlas database" in capsys.readouterr().err

    assert _journal_mode(foreign) == "delete"
    assert _fingerprint(foreign) == before
    assert not (tmp_path / "foreign.db-wal").exists()
    assert not (tmp_path / "foreign.db-shm").exists()


def test_a_rejected_wal_database_keeps_its_content(tmp_path, capsys):
    """A rejected WAL-mode database keeps its rows, tables, journal mode and main bytes.

    The contract is about the database, not the directory: SQLite may create ``-wal`` and
    ``-shm`` coordination files beside a WAL-mode database, and Atlas leaves them alone.
    """
    foreign = tmp_path / "foreign-wal.db"
    writer = sqlite3.connect(foreign)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY, note TEXT)")
        writer.execute("INSERT INTO unrelated (note) VALUES ('keep me')")
        writer.commit()
        assert writer.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        before = foreign.read_bytes()

        assert main(["serve", "--db-path", str(foreign)]) == 2
        captured = capsys.readouterr()
        assert "Atlas database" in captured.err
        assert "Traceback" not in captured.err

        assert foreign.read_bytes() == before
        assert writer.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert writer.execute("SELECT note FROM unrelated").fetchall() == [("keep me",)]
        assert writer.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0] == 1
    finally:
        writer.close()


def test_positive_schema_version_alone_is_not_an_atlas_identity(tmp_path, capsys):
    """A foreign database with its own schema_migration ledger must still be refused."""
    impostor = tmp_path / "impostor.db"
    connection = sqlite3.connect(impostor)
    connection.execute(
        "CREATE TABLE schema_migration (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
        "applied_at TEXT NOT NULL, duration_ms INTEGER)"
    )
    connection.execute("INSERT INTO schema_migration VALUES (3, 'initial', '2026-01-01', 0)")
    connection.commit()
    connection.close()
    before = _fingerprint(impostor)

    assert main(["serve", "--db-path", str(impostor)]) == 2
    captured = capsys.readouterr()
    assert "not an Atlas database" in captured.err
    assert "Traceback" not in captured.err
    assert _fingerprint(impostor) == before


def test_lookalike_with_correct_migration_names_is_rejected_before_opening(tmp_path, capsys):
    """Right table names and right migration name are not enough: the columns must match."""
    from atlas.storage.migrations import MIGRATIONS

    impostor = tmp_path / "impostor-structured.db"
    connection = sqlite3.connect(impostor)
    connection.execute(
        "CREATE TABLE schema_migration (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
        "applied_at TEXT NOT NULL)"
    )
    connection.execute("INSERT INTO schema_migration VALUES (1, ?, '2026-01-01')", (MIGRATIONS[0].name,))
    connection.execute("CREATE TABLE issuer (id INTEGER)")
    connection.execute("CREATE TABLE evidence (id INTEGER)")
    connection.commit()
    connection.close()
    before = _fingerprint(impostor)

    assert main(["serve", "--db-path", str(impostor)]) == 2
    captured = capsys.readouterr()
    assert "not an Atlas database" in captured.err
    assert "Traceback" not in captured.err

    # Rejected before any ordinary open, so nothing was migrated and nothing was added.
    assert _fingerprint(impostor) == before
    connection = sqlite3.connect(impostor)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0] == 3
    finally:
        connection.close()


@pytest.mark.parametrize("value", ["'invalid'", "NULL", "1.5"])
def test_malformed_migration_versions_exit_with_status_two(tmp_path, capsys, value):
    """Textual, null and fractional migration versions are rejected, never coerced."""
    impostor = tmp_path / "malformed-ledger.db"
    connection = sqlite3.connect(impostor)
    connection.execute(
        "CREATE TABLE schema_migration (version INTEGER, name TEXT NOT NULL, "
        "applied_at TEXT NOT NULL)"
    )
    connection.execute(
        "INSERT INTO schema_migration (version, name, applied_at) "
        f"VALUES ({value}, 'phase1_foundation', '2026-01-01')"
    )
    connection.execute("CREATE TABLE issuer (issuer_id TEXT PRIMARY KEY)")
    connection.execute("CREATE TABLE evidence (evidence_id TEXT PRIMARY KEY)")
    connection.commit()
    connection.close()

    assert main(["serve", "--db-path", str(impostor)]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "migration ledger is malformed" in captured.err
    assert "Traceback" not in captured.err


def test_unreadable_database_exits_with_status_two(tmp_path, monkeypatch, capsys):
    target = tmp_path / "unreadable.db"
    target.write_bytes(_SQLITE_HEADER + b"\x00" * 4096)
    original_open = Path.open

    def deny(self: Path, *args, **kwargs):
        if self == target:
            raise PermissionError(13, "Permission denied", str(self))
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny)
    assert main(["serve", "--db-path", str(target)]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "cannot read database file" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                    reason="root ignores file permissions")
def test_unreadable_file_permissions_exit_with_status_two(tmp_path, capsys):
    target = tmp_path / "locked.db"
    target.write_bytes(_SQLITE_HEADER + b"\x00" * 4096)
    target.chmod(0o000)
    try:
        assert main(["serve", "--db-path", str(target)]) == 2
        captured = capsys.readouterr()
        assert "cannot read database file" in captured.err
        assert "Traceback" not in captured.err
    finally:
        target.chmod(0o600)


def test_corrupt_database_with_a_valid_header_exits_with_status_two(tmp_path, capsys):
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(_SQLITE_HEADER + b"\xff" * 8192)
    assert main(["serve", "--db-path", str(corrupt)]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "not a readable Atlas database" in captured.err
    assert "Traceback" not in captured.err


def test_open_failures_use_the_structured_error_with_json(tmp_path, capsys):
    """A filesystem failure while opening --db is reported as JSON when --json is set."""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    db_arg = str(blocker / "atlas.db")

    assert main(["--json", "--db", db_arg, "stats"]) == 2
    payload = json.loads(capsys.readouterr().err)
    assert payload["code"] == "storage_error"
    assert payload["message"] == "cannot open database"
    assert payload["context"]["path"] == db_arg
