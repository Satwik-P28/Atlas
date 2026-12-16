"""ATL-FIX-002: footnoted numerical evidence and controlled qualification.

Every filing fragment in this module is a **synthetic** test fixture written by the project.
It is not a real filing and carries no real issuer data. The tests pin the difference between
the printed evidence (including its footnote markers), the parsed number, the unit/scale, the
referenced footnote content, and whether that evidence supports an unqualified answer.
"""

from __future__ import annotations

import copy
from decimal import Decimal
from pathlib import Path

import pytest

from atlas.core.temporal import iso, utcnow
from atlas.research.certificate import build_certificate, fingerprint
from atlas.research.certificate_verify import (
    TrustedEvidence,
    VerificationLevel,
    build_source_manifest,
    parse_printed,
    verify_payload,
)
from atlas.research.financial_answers import FinancialAnswerEngine
from atlas.research.financial_concepts import ConceptResolver, bind
from atlas.research.financial_verification import VerificationError, parse_raw
from atlas.research.knowledge import KnowledgeEngine
from atlas.research.table_cells import extract_cells, parse_number
from atlas.storage.db import Database

CUTOFF = "2025-01-01T00:00:00Z"
ISSUER = "ISS-FOOTNOTE-SYNTHETIC"
ACCESSION = "0000000001-24-000777"
NEUTRAL_NOTE = "Reported on the consolidated basis; no adjustment applies."
SCOPE_NOTE = "Includes only the North America segment."
SYNTHETIC_MARK = "SYNTHETIC TEST FIXTURE — ATL-FIX-002 — project-authored, no real issuer"


def _synthetic_html(
    *,
    cell: str = "21,690 (a)",
    footnotes: tuple[tuple[str, str], ...] = (("a", NEUTRAL_NOTE),),
    extra_rows: tuple[tuple[str, str], ...] = (),
    footnote_location: str = "row",
) -> bytes:
    rows = [
        "<tr><td>Year ended December 31,</td><td>2023</td><td>2022</td></tr>",
        "<tr><td>Net sales</td><td>48,200</td><td>44,900</td></tr>",
        f"<tr><td>Gross profit</td><td>{cell}</td><td>19,720</td></tr>",
    ]
    for label, value in extra_rows:
        rows.append(f"<tr><td>{label}</td><td>{value}</td><td>15,000</td></tr>")
    if footnote_location == "row":
        for marker, text in footnotes:
            rows.append(f"<tr><td>({marker})</td><td>{text}</td></tr>")
    paragraphs = ""
    if footnote_location == "paragraph":
        paragraphs = "".join(f"<p>({marker}) {text}</p>"
                             for marker, text in footnotes)
    return f"""<!DOCTYPE html><html><head><title>{SYNTHETIC_MARK}</title></head>
<body><p>{SYNTHETIC_MARK}</p>
<p>Item 8. Financial Statements</p>
<p>CONSOLIDATED STATEMENTS OF INCOME</p>
<p>($ in millions)</p>
<table>
{''.join(rows)}
</table>
{paragraphs}
</body></html>""".encode("utf-8")


def _ingest(
    *,
    cell: str = "21,690 (a)",
    footnotes: tuple[tuple[str, str], ...] = (("a", NEUTRAL_NOTE),),
    extra_rows: tuple[tuple[str, str], ...] = (),
    footnote_location: str = "row",
    path: str | Path = ":memory:",
    issuer: str = ISSUER,
) -> tuple[Database, bytes]:
    html = _synthetic_html(cell=cell, footnotes=footnotes, extra_rows=extra_rows,
                           footnote_location=footnote_location)
    database = Database(path)
    database.migrate()
    now = iso(utcnow())
    database.execute(
        "INSERT INTO source (source_id, name, kind, redistribution, created_at) "
        "VALUES ('sec-edgar','SEC EDGAR','sec_edgar','public_domain',?)", (now,))
    database.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,'company',1,'test',?,?)",
        (issuer, "0000000001", "Synthetic Footnote Fixture Corp", now, now))
    KnowledgeEngine(database).ingest_document(
        issuer_id=issuer, accession=ACCESSION, form_type="10-K", html=html,
        filed_date="2024-02-15", acceptance_time="2024-02-15T21:30:00Z",
        period_of_report="2023-12-31", rights="public_domain",
        primary_document_url=f"https://www.sec.gov/Archives/{ACCESSION}.htm")
    return database, html


def _answer(database: Database, *, issuer: str = ISSUER) -> tuple[object, object, dict]:
    engine = KnowledgeEngine(database)
    resolver = ConceptResolver(engine)
    resolution = resolver.resolve(issuer, "gross_profit", "2023", CUTOFF)
    assert resolution.cell is not None, resolution.as_dict()
    binding = bind(resolution, issuer, "gross_profit")
    assert binding is not None
    answer = resolver.answers.lookup_bound(binding, CUTOFF)
    return resolution.cell, binding, answer


def test_footnoted_value_parses_and_preserves_original_text_and_marker() -> None:
    database, _html = _ingest()
    cell, binding, answer = _answer(database)
    assert parse_number("21,690 (a)")[0] == Decimal("21690")
    assert parse_raw("21,690 (a)") == 21690
    assert cell.raw == "21,690 (a)"
    assert cell.value == "21690"
    assert cell.footnotes == ["a"]
    assert cell.footnote_status == "resolved"
    assert cell.interpretation_supported is True
    assert cell.footnote_content == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert binding.raw == "21,690 (a)"
    assert binding.value == "21690"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"
    assert answer["value_exact"] == "21690"
    assert answer["inputs"][0]["raw"] == "21,690 (a)"
    assert answer["inputs"][0]["footnotes"] == ["a"]
    assert answer["inputs"][0]["footnote_content"] == [
        {"marker": "a", "text": NEUTRAL_NOTE}]
    assert answer["evidence"]["rows"][0]["printed_value"] == "21,690 (a)"
    assert answer["evidence"]["rows"][0]["footnote_references"] == ["a"]
    assert answer["evidence"]["footnotes"][0]["content"] == [
        {"marker": "a", "text": NEUTRAL_NOTE}]


def test_footnoted_parenthesised_value_preserves_negative_accounting_sign() -> None:
    database, _html = _ingest(cell="(21,690) (a)")
    cell, binding, answer = _answer(database)
    assert cell.sign_convention == "parentheses_negative"
    assert cell.raw == "(21,690) (a)"
    assert cell.value == "-21690"
    assert binding.value == "-21690"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "-21690.00"
    assert answer["value_exact"] == "-21690"
    assert answer["economic_amount"] == "-21690000000"
    assert answer["inputs"][0]["raw"] == "(21,690) (a)"


def test_footnoted_decimal_value_preserves_precision() -> None:
    database, _html = _ingest(cell="1,234.56 (a)")
    cell, _binding, answer = _answer(database)
    assert cell.value == "1234.56"
    assert answer["outcome"] == "answered"
    assert Decimal(answer["value"]) == Decimal("1234.56")
    assert answer["display_places"] == 2
    assert Decimal(answer["economic_amount"]) == Decimal("1234560000")


def test_footnoted_value_reported_in_millions_applies_scale() -> None:
    database, _html = _ingest(cell="21,690 (a)")
    cell, _binding, answer = _answer(database)
    assert cell.scale == 6
    assert answer["outcome"] == "answered"
    assert answer["unit"] == {"kind": "USD", "scale": 6}
    assert answer["economic_amount"] == "21690000000"
    assert answer["evidence"]["scale"] == 6


def test_multiple_footnote_markers_preserve_every_reference_and_note() -> None:
    database, _html = _ingest(
        cell="21,690 (a)(b)",
        footnotes=(("a", NEUTRAL_NOTE), ("b", "Stated in units of millions.")),
    )
    cell, _binding, answer = _answer(database)
    assert cell.raw == "21,690 (a)(b)"
    assert cell.value == "21690"
    assert cell.footnotes == ["a", "b"]
    assert [entry["marker"] for entry in cell.footnote_content] == ["a", "b"]
    assert answer["outcome"] == "answered"
    assert answer["inputs"][0]["raw"] == "21,690 (a)(b)"
    assert answer["inputs"][0]["footnotes"] == ["a", "b"]
    assert [entry["marker"] for entry in
            answer["inputs"][0]["footnote_content"]] == ["a", "b"]


def test_missing_potentially_material_footnote_causes_controlled_refusal() -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=())
    cell, _binding, answer = _answer(database)
    assert cell.value == "21690"
    assert cell.footnotes == ["a"]
    assert cell.footnote_content == []
    assert cell.footnote_status == "unresolved"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_unresolved"
    reject = answer["context"]["footnotes"][0]
    assert reject["raw"] == "21,690 (a)"
    assert reject["footnote_references"] == ["a"]
    assert reject["footnote_content"] == []
    direct = FinancialAnswerEngine(KnowledgeEngine(database)).lookup(
        ISSUER, CUTOFF, metric="Gross profit", period="2023")
    assert direct["outcome"] == "abstained"
    assert direct["reason"] == "footnote_unresolved"


def test_footnote_changing_reporting_scope_blocks_unqualified_answer() -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", SCOPE_NOTE),))
    cell, _binding, answer = _answer(database)
    assert cell.value == "21690"
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_scope_change"
    reject = answer["context"]["footnotes"][0]
    assert reject["raw"] == "21,690 (a)"
    assert reject["footnote_content"] == [{"marker": "a", "text": SCOPE_NOTE}]


def test_footnote_on_a_different_table_cell_is_not_associated() -> None:
    database, _html = _ingest(
        cell="21,690",
        footnotes=(("a", SCOPE_NOTE),),
        extra_rows=(("Other revenue", "48,200 (a)"),),
    )
    engine = KnowledgeEngine(database)
    engine_cells = FinancialAnswerEngine(engine).cells(ISSUER, CUTOFF)
    gross = next(cell for cell in engine_cells
                 if cell.row_label == "Gross profit" and cell.period == "2023")
    revenue = next(cell for cell in engine_cells
                   if cell.row_label == "Other revenue" and cell.period == "2023")
    assert revenue.footnotes == ["a"]
    assert revenue.footnote_content == [{"marker": "a", "text": SCOPE_NOTE}]
    assert revenue.footnote_status == "qualified"
    assert gross.footnotes == []
    assert gross.footnote_content == []
    assert gross.footnote_status == "none"
    assert gross.interpretation_supported is True
    _cell, _binding, answer = _answer(database)
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"


def test_malformed_numeric_text_is_rejected_not_partially_parsed() -> None:
    database, _html = _ingest(cell="21,690 (a", footnotes=())
    engine = KnowledgeEngine(database)
    cell = next(cell for cell in FinancialAnswerEngine(engine).cells(ISSUER, CUTOFF)
                if cell.row_label == "Gross profit" and cell.period == "2023")
    assert cell.status == "unresolved"
    assert cell.reason == "unparseable"
    assert cell.value is None
    with pytest.raises(VerificationError):
        parse_raw("21,690 (a")
    with pytest.raises(Exception):
        parse_printed("21,690 (unaudited)")
    resolution = ConceptResolver(engine).resolve(ISSUER, "gross_profit", "2023", CUTOFF)
    assert resolution.status == "not_found"
    assert resolution.cell is None


def test_malformed_tampered_binding_is_a_controlled_refusal() -> None:
    import dataclasses

    database, _html = _ingest(cell="21,690")
    engine = KnowledgeEngine(database)
    resolution = ConceptResolver(engine).resolve(ISSUER, "gross_profit", "2023", CUTOFF)
    binding = bind(resolution, ISSUER, "gross_profit")
    assert binding is not None
    tampered = dataclasses.replace(binding, raw="21,690 (a", value="21690")
    answer = FinancialAnswerEngine(engine).lookup_bound(tampered, CUTOFF)
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "input_unverified"


def test_ordinary_unannotated_value_is_unchanged() -> None:
    database, _html = _ingest(cell="21,690", footnotes=())
    cell, binding, answer = _answer(database)
    assert cell.raw == "21,690"
    assert cell.value == "21690"
    assert cell.footnotes == []
    assert cell.footnote_status == "none"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"
    assert answer["inputs"][0]["raw"] == "21,690"
    assert "footnotes" not in answer["inputs"][0]
    assert "footnotes" not in answer["evidence"]
    assert all("Footnote" not in item for item in answer["limitations"])
    again = engine_answer = FinancialAnswerEngine(KnowledgeEngine(database)).lookup_bound(
        binding, CUTOFF)
    assert again["reproducibility_fingerprint"] == answer["reproducibility_fingerprint"]


def test_original_blocker_reproduction_answers_end_to_end() -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", NEUTRAL_NOTE),))
    _cell, binding, answer = _answer(database)
    assert answer["outcome"] == "answered"
    assert binding.raw == "21,690 (a)"
    assert answer["value"] == "21690.00"
    record = database.query_one(
        "SELECT footnotes FROM knowledge_table WHERE table_id = ?", (binding.table_id,))
    assert record["footnotes"] and "(a)" in record["footnotes"]
    assert NEUTRAL_NOTE in record["footnotes"]


def test_footnote_paragraph_after_table_is_associated() -> None:
    database, _html = _ingest(
        cell="21,690 (a)", footnotes=(("a", NEUTRAL_NOTE),), footnote_location="paragraph")
    cell, _binding, answer = _answer(database)
    assert cell.footnote_content == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert answer["outcome"] == "answered"


def test_certificate_retains_original_evidence_and_verification_scope() -> None:
    database, html = _ingest(cell="21,690 (a)")
    _cell, binding, answer = _answer(database)
    document = database.query_one(
        "SELECT sha256, primary_document_url, form_type FROM knowledge_document "
        "WHERE document_id = ?", (binding.document_id,))
    certificate = build_certificate(
        research_question="What was synthetic gross profit in 2023?",
        answer=answer, bindings=[binding], cutoff=CUTOFF,
        source_documents={binding.document_id: dict(document)},
        issuer_identity={"cik": "0000000001", "issuer_name": "Synthetic Footnote Fixture Corp"},
    )
    recorded = certificate["input_bindings"][0]
    assert recorded["raw"] == "21,690 (a)"
    assert recorded["value"] == "21690"
    assert recorded["footnotes"] == ["a"]
    assert recorded["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert recorded["footnote_status"] == "resolved"
    assert recorded["interpretation_supported"] is True
    arithmetic = verify_payload(certificate)
    assert arithmetic["level"] == VerificationLevel.ARITHMETIC_VERIFIED.value
    assert arithmetic["semantic_status"]["footnote_qualification"]["status"] == (
        "supported_with_markers_preserved")
    assert any("Footnote scope" in item for item in arithmetic["limitations"])

    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})
    sourced = verify_payload(certificate, evidence=evidence)
    assert sourced["level"] == VerificationLevel.SOURCE_VERIFIED.value, sourced["reasons"]
    assert sourced["semantic_status"]["footnote_qualification"]["status"] == (
        "supported_with_markers_preserved")
    assert any("Footnote scope" in item for item in sourced["limitations"])

    stripped = copy.deepcopy(certificate)
    stripped["input_bindings"][0].pop("footnotes")
    stripped["input_bindings"][0].pop("footnote_content")
    body = {key: value for key, value in stripped.items() if key != "certificate_fingerprint"}
    stripped["certificate_fingerprint"] = fingerprint(body)
    invalid = verify_payload(stripped)
    assert invalid["level"] == VerificationLevel.INVALID.value
    assert any("footnote_references" in reason for reason in invalid["reasons"])


def test_api_preserves_footnotes_and_refuses_qualifier(tmp_path) -> None:
    pytest.importorskip("fastapi", reason="the terminal API requires the terminal extra")
    from fastapi.testclient import TestClient

    from atlas.terminal.api import create_app

    path = tmp_path / "footnote-api.db"
    database, _html = _ingest(path=path)
    database.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    local = {"host": "127.0.0.1:8000"}
    resolved = client.post("/api/answers/resolve", headers=local, json={
        "issuer_id": ISSUER, "concept": "gross_profit", "period": "2023", "as_of": CUTOFF})
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert Decimal(body["answer"]["value"]) == Decimal("21690")
    assert body["answer"]["inputs"][0]["raw"] == "21,690 (a)"
    assert body["answer"]["inputs"][0]["footnotes"] == ["a"]
    assert body["evidence"]["raw"] == "21,690 (a)"
    assert body["evidence"]["footnotes"] == ["a"]
    assert body["evidence"]["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]

    certificate_response = client.post("/api/answers/certificate", headers=local, json={
        "issuer_id": ISSUER, "concept": "gross_profit", "period": "2023", "as_of": CUTOFF})
    assert certificate_response.status_code == 200, certificate_response.text
    certificate = certificate_response.json()["certificate"]
    assert certificate["input_bindings"][0]["raw"] == "21,690 (a)"
    assert certificate["input_bindings"][0]["footnotes"] == ["a"]
    assert certificate["input_bindings"][0]["footnote_content"] == [
        {"marker": "a", "text": NEUTRAL_NOTE}]

    refused_path = tmp_path / "footnote-scope.db"
    refused_db, _html = _ingest(path=refused_path, issuer="ISS-FOOTNOTE-SCOPE",
                                footnotes=(("a", SCOPE_NOTE),))
    refused_db.close()
    refused_client = TestClient(create_app(refused_path), raise_server_exceptions=False)
    refused = refused_client.post("/api/answers/resolve", headers=local, json={
        "issuer_id": "ISS-FOOTNOTE-SCOPE", "concept": "gross_profit", "period": "2023",
        "as_of": CUTOFF})
    assert refused.status_code == 422
    error = refused.json()["error"]
    assert error["code"] == "answer_refused"
    assert error["context"]["reason"] == "footnote_scope_change"


def test_mcp_preserves_footnotes_and_refuses_qualifier(tmp_path) -> None:
    from atlas.mcp.server import AtlasMCPServer, MCPServerConfig
    from atlas.mcp.tools import TOOLS

    def call(server: AtlasMCPServer, arguments: dict) -> dict:
        response = server.handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "resolve_financial_question", "arguments": arguments},
        })
        return response["result"]["structuredContent"]

    assert "resolve_financial_question" in TOOLS
    path = tmp_path / "footnote-mcp.db"
    database, _html = _ingest(path=path)
    database.close()
    server = AtlasMCPServer(config=MCPServerConfig(db_path=str(path), call_timeout=10.0))
    payload = call(server, {"issuer_id": ISSUER, "concept": "gross_profit",
                            "period": "2023", "as_of": CUTOFF})
    assert payload["answered"] is True
    assert Decimal(payload["answer"]["value"]) == Decimal("21690")
    assert payload["answer"]["inputs"][0]["raw"] == "21,690 (a)"
    assert payload["answer"]["inputs"][0]["footnotes"] == ["a"]
    assert payload["evidence"]["footnotes"] == ["a"]
    assert payload["evidence"]["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]

    refused_path = tmp_path / "footnote-mcp-scope.db"
    refused_db, _html = _ingest(path=refused_path, issuer="ISS-FOOTNOTE-SCOPE",
                                footnotes=(("a", SCOPE_NOTE),))
    refused_db.close()
    refused_server = AtlasMCPServer(config=MCPServerConfig(
        db_path=str(refused_path), call_timeout=10.0))
    refused = call(refused_server, {"issuer_id": "ISS-FOOTNOTE-SCOPE",
                                    "concept": "gross_profit", "period": "2023",
                                    "as_of": CUTOFF})
    assert refused["answered"] is False
    assert refused["refused"] is True
    assert refused["refusal"]["reason"] == "footnote_scope_change"
    assert refused["evidence"]["footnotes"] == ["a"]


def test_cli_demo_exposes_footnote_marker_and_note(tmp_path, monkeypatch, capsys) -> None:
    from atlas.cli import main

    monkeypatch.chdir(tmp_path)
    database = tmp_path / "cli-footnote-demo.db"
    assert main(["--db", str(database), "demo", "--keep"]) == 0
    output = capsys.readouterr().out
    assert "21,690 (a)" in output
    assert "footnotes  : (a)" in output
    assert NEUTRAL_NOTE in output
