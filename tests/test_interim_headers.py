"""An interim duration cannot corroborate a full-year answer, even inside a 10-K."""

import pytest

from atlas.entities.master import SecurityMaster
from atlas.mcp.tools import ToolContext, resolve_financial_question
from atlas.research.knowledge import KnowledgeEngine
from atlas.research.table_cells import extract_cells
from atlas.storage.db import Database
from atlas.storage.sources import ensure_default_sources


@pytest.mark.parametrize("header", [
    "Three months ended December 31, 2025",
    "Six months ended June 30, 2025",
    "Nine Months Ended September 30, 2025",
    "13 weeks ended December 31, 2025",
    "Quarter ended December 31, 2025",
    "3-month period ended December 31, 2025",
])
def test_interim_statement_cannot_be_certified_as_annual(tmp_path, header):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from atlas.terminal.api import create_app

    path = tmp_path / "period.db"
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    issuer = SecurityMaster(db).register_issuer(
        legal_name="Synthetic Duration Co", cik="0000000042", source_id="sec-edgar")
    html = f"""<html><body><p>Item 8. Financial Statements</p>
    <table><caption>Consolidated Statements of Income ($ in millions)</caption>
    <tr><td></td><td>{header}</td></tr>
    <tr><td>Net sales</td><td>500</td></tr></table></body></html>"""
    KnowledgeEngine(db).ingest_document(
        issuer_id=issuer, accession="0000000042-26-000001", form_type="10-K", html=html,
        filed_date="2026-02-10", acceptance_time="2026-02-10T12:00:00Z",
        period_of_report="2025-12-31", rights="public_domain",
        primary_document_url="https://www.sec.gov/Archives/0000000042-26-000001.htm")
    db.close()
    question = {"issuer_id": issuer, "concept": "revenue", "period": "2025", "as_of": "2026-04-01"}
    with TestClient(create_app(path), headers={"host": "127.0.0.1:8000"}) as client:
        for route in ("certificate", "resolve"):
            result = client.post(f"/api/answers/{route}", json=question)
            assert result.status_code == 422
            assert result.json()["error"]["context"]["reason"] == "interim_period"
    response = resolve_financial_question(ToolContext(db_path=str(path)), question)
    assert not response["answered"]
    assert response["resolution"]["reason"] == "interim_period"


@pytest.mark.parametrize("banner, caption, annual", [
    ("Three Months Ended", "", False),
    ("Three and Twelve Months Ended", "", False),
    ("", "Six Months Ended", False),
    ("26 Weeks Ended", "", False),
    ("", "Year Ended", True),
    ("Twelve Months Ended", "", True),
    ("52 Weeks Ended", "", True),
    ("53 Weeks Ended", "", True),
])
def test_duration_above_year_row_or_in_caption(banner, caption, annual):
    table = {"table_id": "T", "unit_id": "U", "sha256": "1" * 64,
             "rows": [[banner], ["", "2025"], ["Revenue", "500"]],
             "caption": f"{caption} ($ in millions)", "units": "USD"}
    cells = extract_cells(table, document={"document_id": "D", "accession": "A", "sha256": "0" * 64})
    cell = next(c for c in cells if c.raw == "500")
    if annual:
        assert (cell.status, cell.period, cell.value) == ("verified", "2025", "500")
    else:
        assert (cell.status, cell.reason, cell.value) == ("unresolved", "interim_period", None)
