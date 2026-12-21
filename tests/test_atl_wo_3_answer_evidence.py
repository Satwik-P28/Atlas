"""ATL-WO-3: untitled and note-only table acceptance on the production answer path.

These tests use only public APIs available on the base revision (276a7946) so the same file
can be run unchanged on the base and on the fixed revision. Negative fixtures guard against
the wrong number observed at the base revision; on the fixed revision the 200 branch is
skipped and the refusal contract is asserted.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from pathlib import Path

import pytest

pytest.importorskip("fastapi", reason="the terminal API requires the terminal extra")

from fastapi.testclient import TestClient  # noqa: E402

from atlas.core.temporal import iso, utcnow  # noqa: E402
from atlas.mcp.server import AtlasMCPServer, MCPServerConfig  # noqa: E402
from atlas.research.financial_answers import FinancialAnswerEngine  # noqa: E402
from atlas.research.financial_concepts import ConceptResolver, bind  # noqa: E402
from atlas.research.knowledge import KnowledgeEngine  # noqa: E402
from atlas.research.table_cells import Cell  # noqa: E402
from atlas.storage.db import Database  # noqa: E402
from atlas.terminal.api import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "answer_evidence"
ISSUER = "ISS-WO3"
ACCESSION = "0000000099-21-000001"
CUTOFF = "2021-07-01T00:00:00Z"
LOCAL = {"host": "127.0.0.1:8000"}


def _database(path: str | Path = ":memory:") -> Database:
    database = Database(path)
    database.migrate()
    now = iso(utcnow())
    database.execute(
        "INSERT INTO source (source_id, name, kind, redistribution, created_at) "
        "VALUES ('sec-edgar','SEC EDGAR','sec_edgar','public_domain',?)", (now,)
    )
    return database


def _issuer(database: Database, issuer_id: str = ISSUER, cik: str = "0000000099",
            name: str = "WO3 Fixture Corp") -> None:
    now = iso(utcnow())
    database.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,'company',1,'test',?,?)",
        (issuer_id, cik, name, now, now)
    )


def _ingest_html(database: Database, html: str, *, issuer: str = ISSUER,
                 accession: str = ACCESSION) -> None:
    KnowledgeEngine(database).ingest_document(
        issuer_id=issuer, accession=accession, form_type="10-K", html=html,
        filed_date="2021-02-10", acceptance_time="2021-02-10T12:00:00Z",
        period_of_report="2020-12-31", rights="public_domain",
        primary_document_url=f"https://www.sec.gov/Archives/{accession}.htm")


def _ingest_fixture(database: Database, fixture_id: str, *, issuer: str = ISSUER,
                    accession: str = ACCESSION) -> None:
    html = (FIXTURES / f"{fixture_id}.html").read_text(encoding="utf-8")
    _ingest_html(database, html, issuer=issuer, accession=accession)


def _client(tmp_path: Path, fixture_id: str, *, accessions: list[str] | None = None):
    path = tmp_path / "wo3.db"
    database = _database(path)
    _issuer(database)
    _ingest_fixture(database, fixture_id,
                    accession=(accessions[0] if accessions else ACCESSION))
    database.close()
    return TestClient(create_app(path), raise_server_exceptions=False)


def _resolve(client: TestClient, concept: str, *, issuer: str = ISSUER,
             period: str = "2020"):
    return client.post("/api/answers/resolve", headers=LOCAL, json={
        "issuer_id": issuer, "concept": concept, "period": period, "as_of": CUTOFF,
    })


def _certificate(client: TestClient, concept: str, *, issuer: str = ISSUER,
                 period: str = "2020"):
    return client.post("/api/answers/certificate", headers=LOCAL, json={
        "issuer_id": issuer, "concept": concept, "period": period, "as_of": CUTOFF,
    })


def _assert_refused(response, reason: str = "statement_scope_unresolved") -> dict:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "answer_refused"
    assert error["context"]["reason"] == reason
    assert error["context"]["resolution"]["cell"] is None
    assert error["context"]["candidates"]
    return error


def _engine(fixture_id: str, tmp_path: Path | None = None) -> FinancialAnswerEngine:
    database = _database(tmp_path / "engine.db" if tmp_path else ":memory:")
    _issuer(database)
    _ingest_fixture(database, fixture_id)
    return FinancialAnswerEngine(KnowledgeEngine(database))


# ---------------------------------------------------------------- HTTP resolve and certificate
_INVALID_FIXTURES = [
    ("T-UNTITLED-01", "revenue", "1234.00"),
    ("T-UNTITLED-02", "revenue", "1234.00"),
    ("T-NOTE-01", "total_assets", "2932.00"),
    ("T-NOTE-02", "total_assets", "2932.00"),
    ("T-STALE-01", "net_income", "100.00"),
    ("T-CONFLICT-01", "total_assets", "2932.00"),
    ("T-CONFLICT-02", "total_assets", None),
    ("T-WRONG-FAMILY-01", "total_assets", "2932.00"),
    ("T-NOTE-CAPTION-01", "total_assets", None),
]


@pytest.mark.parametrize("fixture_id,concept,base_number", _INVALID_FIXTURES)
def test_http_resolve_refuses_invalid_evidence(tmp_path, fixture_id, concept, base_number):
    client = _client(tmp_path, fixture_id)
    response = _resolve(client, concept)
    if base_number is not None and response.status_code == 200:
        value = Decimal(response.json()["answer"]["value"])
        assert value != Decimal(base_number), (
            f"base wrongly accepted {fixture_id}: answered {value}"
        )
    error = _assert_refused(response)
    assert error["context"]["resolution"]["status"] == "statement_scope_unresolved"
    rejected = error["context"]["resolution"]["candidates"]
    assert any(item.get("identity_cause") for item in rejected)
    assert all(item.get("validated") is False for item in rejected)


@pytest.mark.parametrize("fixture_id,concept,base_number", [
    ("T-UNTITLED-01", "revenue", "1234.00"),
    ("T-NOTE-01", "total_assets", "2932.00"),
    ("T-NOTE-02", "total_assets", "2932.00"),
])
def test_http_certificate_refuses_invalid_evidence(tmp_path, fixture_id, concept, base_number):
    client = _client(tmp_path, fixture_id)
    response = _certificate(client, concept)
    if response.status_code == 200:
        body = response.json()
        assert "certificate" not in body, f"base built a certificate for {fixture_id}"
        value = Decimal(body["answer"]["value"])
        assert value != Decimal(base_number), (
            f"base wrongly certifies {fixture_id}: answered {value}"
        )
    _assert_refused(response)
    assert "certificate" not in response.json()


@pytest.mark.parametrize("fixture_id,concept,value,title,source", [
    ("T-CAPTION-POS-01", "revenue", "1234.00",
     "CONSOLIDATED STATEMENTS OF INCOME (in millions)", "caption"),
    ("T-HEADING-POS-01", "revenue", "1234.00",
     "CONSOLIDATED STATEMENTS OF INCOME", "heading"),
    ("T-NOTE-PLUS-STATEMENT-01", "total_assets", "182103.00",
     "CONSOLIDATED BALANCE SHEETS", "caption"),
    ("T-IN-TABLE-01", "revenue", "1234.00",
     "CONSOLIDATED STATEMENTS OF INCOME", "in_table_title"),
    ("T-CONSOLIDATED-HEADING-SCOPE-01", "revenue", "1234.00",
     "Statements of Income", "preceding_block"),
])
def test_http_positive_titled_controls(tmp_path, fixture_id, concept, value, title, source):
    client = _client(tmp_path, fixture_id)
    response = _resolve(client, concept)
    assert response.status_code == 200, response.text
    body = response.json()
    assert Decimal(body["answer"]["value"]) == Decimal(value)
    evidence = body["evidence"]
    expected_family = "income" if concept == "revenue" else "balance_sheet"
    assert evidence["statement_title"] == title
    assert not evidence["statement_title"].lower().startswith("table:")
    assert evidence["statement_family"] == expected_family
    assert evidence["entity_scope"] == "consolidated"
    assert evidence["title_source"] == source
    assert evidence["validated"] is True
    statements = body["answer"]["evidence"]["statement"]
    assert len(statements) == 1
    assert statements[0]["title"] == title
    assert statements[0]["family"] == expected_family
    assert statements[0]["scope"] == "consolidated"
    assert statements[0]["title_source"] == source
    assert statements[0]["validated"] is True


def test_http_existing_ambiguity_and_scope_codes_unchanged(tmp_path):
    path = tmp_path / "ambiguity.db"
    database = _database(path)
    _issuer(database)
    _ingest_html(database, """<html><body>
<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>(in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Revenue</td><td>1,234</td></tr>
<tr><td>Total revenue</td><td>1,250</td></tr></table></body></html>""")
    database.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    response = _resolve(client, "revenue")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "answer_refused"
    assert error["context"]["reason"] == "conflicting_row_values"

    parent_client = _client(tmp_path / "parent", "T-PARENT-01")
    _assert_refused(_resolve(parent_client, "total_assets"), "scope_mismatch")
    note_parent_client = _client(tmp_path / "note-parent", "T-NOTE-PARENT-01")
    _assert_refused(_resolve(note_parent_client, "total_assets"), "scope_mismatch")

    # A valid titled operand pair with a unit mismatch keeps unit_mismatch.
    engine = FinancialAnswerEngine.__new__(FinancialAnswerEngine)
    problem = engine._require(
        [_synthetic_cell(scale=6)], [_synthetic_cell(scale=9, period="2019")],
        "2020", "2019")
    assert problem is not None and problem["reason"] == "unit_mismatch"


# ---------------------------------------------------------------- MCP and comparison
def _mcp_server(tmp_path: Path, fixture_id: str) -> AtlasMCPServer:
    path = tmp_path / "mcp.db"
    database = _database(path)
    _issuer(database)
    _ingest_fixture(database, fixture_id)
    database.close()
    return AtlasMCPServer(config=MCPServerConfig(db_path=str(path), call_timeout=10.0))


def _mcp_call(server: AtlasMCPServer, concept: str) -> dict:
    return server.handle_message({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "resolve_financial_question", "arguments": {
            "issuer_id": ISSUER, "concept": concept, "period": "2020", "as_of": CUTOFF,
        }},
    })


@pytest.mark.parametrize("fixture_id,concept", [
    ("T-UNTITLED-01", "revenue"),
    ("T-NOTE-01", "total_assets"),
])
def test_mcp_refuses_invalid_evidence(tmp_path, fixture_id, concept):
    server = _mcp_server(tmp_path, fixture_id)
    response = _mcp_call(server, concept)
    result = response["result"]
    assert result["isError"] is False
    payload = result["structuredContent"]
    assert payload["answered"] is False
    assert payload["refused"] is True
    assert payload["refusal"]["reason"] == "statement_scope_unresolved"
    assert "answer" not in payload


def test_comparison_refuses_invalid_evidence(tmp_path):
    path = tmp_path / "comparison.db"
    database = _database(path)
    _issuer(database, ISSUER, "0000000099", "WO3 Fixture Corp")
    _issuer(database, "ISS-WO3-B", "0000000098", "WO3 Fixture Corp B")
    _ingest_fixture(database, "T-UNTITLED-01", issuer=ISSUER, accession=ACCESSION)
    _ingest_fixture(database, "T-UNTITLED-01", issuer="ISS-WO3-B",
                    accession="0000000099-21-000002")
    database.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    response = client.post("/api/research/comparison", headers=LOCAL, json={
        "issuers": [ISSUER, "ISS-WO3-B"], "concepts": ["revenue"], "period": "2020",
        "as_of": CUTOFF,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["comparable"] is False
    block = body["concepts"][0]
    assert block["comparable"] is False
    for row in block["rows"]:
        assert row["status"] == "refused"
        assert row["reason"] == "statement_scope_unresolved"
        assert row["value"] is None


# ---------------------------------------------------------------- arithmetic and direct paths
def _synthetic_cell(**overrides) -> Cell:
    base = dict(
        document_id="DOC-1", accession="A-1", table_id="T-1", unit_id="U-1",
        section_path="", table_caption=None, row=1, column=2, row_label="Revenue",
        column_label="2020", period="2020", currency="USD", unit="USD", scale=6,
        sign_convention="plain", raw="100", value="100", statement_family="income",
        entity_scope="consolidated", source_sha256="s",
        statement_title="CONSOLIDATED STATEMENTS OF INCOME",
    )
    base.update(overrides)
    return Cell(**base)


@pytest.mark.parametrize("fixture_id,method,value", [
    ("T-NOTE-01", "ratio", "0.1705"),
    ("T-NOTE-01", "total", "2932.00"),
    ("T-UNTITLED-01", "margin", "18.96"),
])
def test_arithmetic_refuses_invalid_operands(fixture_id, method, value):
    engine = _engine(fixture_id)
    if method == "ratio":
        packet = engine.ratio(ISSUER, CUTOFF, numerator="total liabilities",
                              denominator="total assets", period="2020")
    elif method == "total":
        packet = engine.total(ISSUER, CUTOFF, components=["total liabilities", "total equity"],
                              period="2020")
    else:
        packet = engine.margin(ISSUER, CUTOFF, numerator="cost of revenue",
                               revenue="revenue", period="2020")
    if packet.get("outcome") == "answered":
        assert Decimal(packet["value"]) != Decimal(value), (
            f"base wrongly computed {method} on {fixture_id}: {packet['value']}"
        )
    assert packet.get("outcome") == "abstained"
    assert packet.get("reason") == "statement_scope_unresolved"
    assert "inputs" not in packet and "value" not in packet
    assert packet["context"].get("rejected") or packet["context"].get("candidates")


@pytest.mark.parametrize("method", ["ratio", "margin", "percentage_change"])
def test_arithmetic_wrong_family_refuses(tmp_path, method):
    """Every arithmetic producer checks each concept's expected statement family."""
    if method in {"ratio", "margin"}:
        engine = _engine("T-WRONG-FAMILY-01", tmp_path)
        if method == "ratio":
            packet = engine.ratio(ISSUER, CUTOFF, numerator="total liabilities",
                                  denominator="total assets", period="2020")
        else:
            packet = engine.margin(ISSUER, CUTOFF, numerator="total liabilities",
                                   revenue="total assets", period="2020")
    else:
        database = _database(tmp_path / "wrong-family-pct.db")
        _issuer(database)
        _ingest_html(database, """<html><body>
<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>($ in millions)</p>
<table><tr><td></td><td>2020</td><td>2019</td></tr>
<tr><td>Total assets</td><td>2,932</td><td>2,500</td></tr>
<tr><td>Total liabilities</td><td>500</td><td>400</td></tr>
<tr><td>Total equity</td><td>2,432</td><td>2,100</td></tr>
</table></body></html>""")
        engine = FinancialAnswerEngine(KnowledgeEngine(database))
        packet = engine.percentage_change(ISSUER, CUTOFF, metric="total assets",
                                          current_period="2020", prior_period="2019")
    if packet.get("outcome") == "answered":
        pytest.fail(f"{method} accepted wrong-family table: {packet.get('value')}")
    assert packet.get("outcome") == "abstained"
    assert packet.get("reason") == "statement_scope_unresolved"
    assert "inputs" not in packet and "value" not in packet
    assert packet["context"].get("rejected") or packet["context"].get("candidates")

def test_wrong_family_table_evidence_refuses_with_cause(tmp_path):
    """WO-3 regression: wrong-family table evidence is refused with cause wrong_family."""
    database = _database(tmp_path / "wrong-family-cause.db")
    _issuer(database)
    _ingest_html(database, """<html><body>
<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>($ in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Total assets</td><td>2,932</td></tr>
<tr><td>Total liabilities</td><td>500</td></tr>
<tr><td>Total equity</td><td>2,432</td></tr>
</table></body></html>""")
    packet = FinancialAnswerEngine(KnowledgeEngine(database)).lookup(
        ISSUER, CUTOFF, metric="total assets", period="2020")
    assert packet["outcome"] == "abstained"
    assert packet["reason"] == "statement_scope_unresolved"
    assert packet["context"]["cause"] == "wrong_family"
    assert "value" not in packet and "inputs" not in packet
    rejected = packet["context"]["rejected"] or packet["context"]["candidates"]
    assert rejected and rejected[0]["identity_cause"] == "wrong_family"
    assert rejected[0]["validated"] is False


def test_mixed_note_plus_statement_operand_and_direct_require_cases():
    engine = FinancialAnswerEngine.__new__(FinancialAnswerEngine)
    valid = _synthetic_cell()
    note = _synthetic_cell(
        statement_title="Note 4 — Amounts Offset in the Consolidated Balance Sheets",
        statement_family="note", entity_scope="consolidated")
    segment = _synthetic_cell(
        statement_title="Note 4. Segment information", statement_family="segment",
        entity_scope="segment")
    untitled = _synthetic_cell(statement_title=None, statement_family="unknown",
                               entity_scope="unknown")

    mixed = engine._require([valid], [note], "2020", "2020", allow_same_period=True)
    assert mixed is not None and mixed["reason"] == "statement_scope_unresolved"
    assert mixed["context"]["rejected"]

    unknown_pair = engine._require([untitled], [untitled], "2020", "2020",
                                   allow_same_period=True)
    assert unknown_pair is not None and unknown_pair["reason"] == "statement_scope_unresolved"

    note_pair = engine._require([note], [note], "2020", "2020", allow_same_period=True)
    assert note_pair is not None and note_pair["reason"] == "statement_scope_unresolved"

    segment_pair = engine._require([segment], [segment], "2020", "2020",
                                   allow_same_period=True)
    assert segment_pair is not None and segment_pair["reason"] == "scope_mismatch"


def test_combined_problem_precedence():
    engine = FinancialAnswerEngine.__new__(FinancialAnswerEngine)
    valid = _synthetic_cell()
    invalid = _synthetic_cell(statement_title=None, statement_family="unknown",
                              entity_scope="unknown", scale=9, period="2019")
    segment = _synthetic_cell(statement_title="Note 4. Segment information",
                              statement_family="segment", entity_scope="segment", scale=9,
                              period="2019")
    valid_unit = engine._require([valid], [_synthetic_cell(scale=9, period="2019")],
                                 "2020", "2019")
    assert valid_unit is not None and valid_unit["reason"] == "unit_mismatch"
    invalid_unit = engine._require([_synthetic_cell(statement_title=None, scale=6)],
                                   [invalid], "2020", "2019")
    assert invalid_unit is not None and invalid_unit["reason"] == "statement_scope_unresolved"
    segment_any = engine._require([segment], [invalid], "2020", "2019")
    assert segment_any is not None and segment_any["reason"] == "scope_mismatch"


def test_valid_titled_footnote_reason_and_invalid_identity_outrank_footnote(tmp_path):
    valid_path = tmp_path / "footnote-valid.db"
    database = _database(valid_path)
    _issuer(database)
    _ingest_html(database, """<html><body>
<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>(in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Revenue</td><td>1,234 (a)</td></tr>
<tr><td>Net income</td><td>100</td></tr></table></body></html>""")
    database.close()
    client = TestClient(create_app(valid_path), raise_server_exceptions=False)
    response = _resolve(client, "revenue")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "answer_refused"
    assert error["context"]["reason"] == "footnote_unresolved"

    invalid_path = tmp_path / "footnote-invalid.db"
    database = _database(invalid_path)
    _issuer(database)
    _ingest_html(database, """<html><body>
<h1>Item 8. Financial Statements</h1><p>(in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Revenue</td><td>1,234 (a)</td></tr>
<tr><td>Net income</td><td>100</td></tr></table></body></html>""")
    database.close()
    invalid_client = TestClient(create_app(invalid_path), raise_server_exceptions=False)
    _assert_refused(_resolve(invalid_client, "revenue"), "statement_scope_unresolved")


def test_direct_lookup_and_total_selection(tmp_path):
    engine = _engine("T-UNTITLED-01")
    packet = engine.lookup(ISSUER, CUTOFF, metric="revenue", period="2020")
    if packet.get("outcome") == "answered":
        assert Decimal(packet["value"]) != Decimal("1234.00"), (
            f"base direct lookup accepted untitled evidence: {packet['value']}"
        )
    assert packet.get("outcome") == "abstained"
    assert packet["reason"] == "statement_scope_unresolved"

    note_engine = _engine("T-NOTE-01")
    note_packet = note_engine.lookup(ISSUER, CUTOFF, metric="total assets", period="2020")
    if note_packet.get("outcome") == "answered":
        assert Decimal(note_packet["value"]) != Decimal("2932.00"), (
            f"base direct lookup accepted note evidence: {note_packet['value']}"
        )
    assert note_packet.get("outcome") == "abstained"
    assert note_packet["reason"] == "statement_scope_unresolved"

    control = _engine("T-CAPTION-POS-01")
    assert control.lookup(ISSUER, CUTOFF, metric="ebitda", period="2020")["reason"] == \
        "metric_not_found"
    assert control.total(ISSUER, CUTOFF, components=["revenue", "ebitda"],
                         period="2020")["reason"] == "missing_input"

    mixed = _engine("T-NOTE-PLUS-STATEMENT-01")
    mixed_packet = mixed.lookup(ISSUER, CUTOFF, metric="total assets", period="2020")
    assert mixed_packet["outcome"] == "answered"
    assert Decimal(mixed_packet["value"]) == Decimal("182103.00")
    statement = mixed_packet["evidence"]["statement"][0]
    assert statement["family"] == "balance_sheet"
    assert statement["validated"] is True

    ambiguous = FinancialAnswerEngine(KnowledgeEngine(_database_for_ambiguous(tmp_path)))
    ambiguous_packet = ambiguous.lookup(ISSUER, CUTOFF, metric="revenue", period="2020")
    assert ambiguous_packet["outcome"] == "abstained"
    assert ambiguous_packet["reason"] == "metric_ambiguous"


def _database_for_ambiguous(tmp_path: Path) -> Database:
    database = _database(tmp_path / "ambiguous.db")
    _issuer(database)
    _ingest_html(database, """<html><body>
<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>(in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Revenue</td><td>1,234</td></tr>
<tr><td>Net income</td><td>100</td></tr></table>
<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>(in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Revenue</td><td>1,250</td></tr>
<tr><td>Net income</td><td>100</td></tr></table></body></html>""")
    return database


def test_binding_identity_revalidation_refuses_title_loss(tmp_path):
    engine = _engine("T-CAPTION-POS-01", tmp_path)
    resolution = ConceptResolver(engine.engine).resolve(ISSUER, "revenue", "2020", CUTOFF)
    binding = bind(resolution, ISSUER, "revenue")
    assert binding is not None
    tampered = dataclasses.replace(binding, statement_title="Note 4 — Fair value (in millions)")
    answer = engine.lookup_bound(tampered, CUTOFF)
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "statement_scope_unresolved"


# ---------------------------------------------------------------- identity rule edge cases
def test_scope_rule_requires_exact_adjacent_registrant_header(tmp_path):
    cases = [
        ("<p>Statements of Income</p>", "statement_scope_unresolved"),
        ("<p>Acme Fixture Corporation</p><p>Statements of Income</p>",
         "statement_scope_unresolved"),
        ("<p>Acme Fixture Corporation and Subsidiaries</p><p>Other data</p>"
         "<p>Statements of Income</p>", "statement_scope_unresolved"),
    ]
    for index, (prefix, expected) in enumerate(cases):
        path = tmp_path / f"scope-{index}.db"
        database = _database(path)
        _issuer(database)
        _ingest_html(database, f"""<html><body>{prefix}<p>(in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Revenue</td><td>1,234</td></tr>
<tr><td>Net income</td><td>100</td></tr></table></body></html>""")
        database.close()
        client = TestClient(create_app(path), raise_server_exceptions=False)
        _assert_refused(_resolve(client, "revenue"), expected)


def test_explicit_subsidiary_scope_returns_scope_mismatch(tmp_path):
    path = tmp_path / "subsidiary.db"
    database = _database(path)
    _issuer(database)
    _ingest_html(database, """<html><body>
<p>Note 4 \u2014 Subsidiaries of the Registrant Balance Sheet</p>
<p>($ in millions)</p>
<table><tr><td></td><td>2020</td></tr>
<tr><td>Total assets</td><td>2,932</td></tr>
<tr><td>Total liabilities</td><td>500</td></tr>
<tr><td>Total equity</td><td>2,432</td></tr></table></body></html>""")
    database.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    error = _assert_refused(_resolve(client, "total_assets"), "scope_mismatch")
    resolution = error["context"]["resolution"]
    assert resolution["status"] == "scope_mismatch"
    candidates = resolution["candidates"]
    assert candidates
    assert all(item["entity_scope"] == "subsidiary" for item in candidates)
    assert all(item["non_consolidated"] is True for item in candidates)
    assert all(item["validated"] is False for item in candidates)


def test_schedule_note_and_note_marker_candidates_are_refused(tmp_path):
    client = _client(tmp_path / "schedule", "T-SCHEDULE-01")
    _assert_refused(_resolve(client, "total_assets"), "statement_scope_unresolved")
    note_engine = _engine("T-NOTE-01")
    resolution = ConceptResolver(KnowledgeEngine(note_engine.db)).resolve(
        ISSUER, "total_assets", "2020", CUTOFF)
    assert resolution.status == "statement_scope_unresolved"
    assert resolution.cell is None
    assert resolution.candidates and all(
        item.get("identity_cause") for item in resolution.candidates)


def test_production_does_not_use_geometry_resolver_for_selection():
    paths = [
        ROOT / "src/atlas/terminal/answers_api.py",
        ROOT / "src/atlas/research/financial_concepts.py",
        ROOT / "src/atlas/research/financial_answers.py",
        ROOT / "src/atlas/research/comparison.py",
        ROOT / "src/atlas/mcp/tools.py",
    ]
    for path in paths:
        source = path.read_text(encoding="utf-8")
        assert "GeometryResolver" not in source, path
        assert "geometry_resolution" not in source, path


def test_compatibility_guard_for_optional_work_order_surfaces(tmp_path):
    """Run WO-1/WO-4 checks only if their routes/fields exist on this checkout."""
    # The guard is intentionally conditional: on the base and on WO-3 alone the optional
    # surfaces are absent, while after WO-1/WO-4 land the answer gate must still refuse.
    untitled = _client(tmp_path / "untitled", "T-UNTITLED-01")
    _assert_refused(_resolve(untitled, "revenue"), "statement_scope_unresolved")
    _assert_refused(_certificate(untitled, "revenue"), "statement_scope_unresolved")
    note = _client(tmp_path / "note", "T-NOTE-01")
    _assert_refused(_resolve(note, "total_assets"), "statement_scope_unresolved")
    _assert_refused(_certificate(note, "total_assets"), "statement_scope_unresolved")
    titled = _client(tmp_path / "titled", "T-CAPTION-POS-01")
    assert _resolve(titled, "revenue").status_code == 200
    from atlas.terminal import read_models

    read_models_source = Path(read_models.__file__).resolve().read_text(encoding="utf-8")
    wo1_fields_exist = ("missing_inputs" in read_models_source
                        and "load_debt_candidates" in read_models_source)
    routes = {getattr(route, "path", None) for route in titled.app.routes}
    if "/api/companies/{identifier}/metrics" in routes and wo1_fields_exist:
        response = titled.get(f"/api/companies/{ISSUER}/metrics", headers=LOCAL)
        assert response.status_code == 200, response.text
        data = response.json()
        metrics = data["metrics"]
        long_term = metrics["long_term_debt"]
        assert long_term["status"] == "missing"
        assert long_term["reason_code"] == "unavailable"
        assert long_term["value"] is None
        assert long_term["unit"] is None
        assert long_term["missing_inputs"]
        total = metrics["total_debt"]
        assert total["status"] == "missing"
        assert total["reason_code"] == "unavailable"
        assert total["value"] is None
        assert total["unit"] is None
        assert total["basis"] is None
        ev = metrics["ev"]
        assert ev["status"] == "missing"
        assert ev["reason_code"] == "unavailable"
        assert ev["value"] is None
        assert ev["unit"] is None
        assert "total_debt" in data["missing"]
        assert "ev" in data["missing"]
        reasons = {metric.get("reason_code") for metric in metrics.values()
                   if isinstance(metric, dict)}
        assert "statement_scope_unresolved" not in reasons
