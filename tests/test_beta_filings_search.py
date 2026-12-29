"""ATLAS-COMMUNITY-BETA-001: /filings search abstains for an unsupported question.

The page sends the strict support policy. A question that shares only incidental
common words with the corpus abstains through the existing abstained response path;
a supported question still returns its passages.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi", reason="the terminal API requires the terminal extra")

from fastapi.testclient import TestClient  # noqa: E402

from atlas.core.temporal import iso, utcnow  # noqa: E402
from atlas.research.knowledge import KnowledgeEngine  # noqa: E402
from atlas.storage.db import Database  # noqa: E402
from atlas.terminal.api import create_app  # noqa: E402

ISSUER = "ISS-BETA-FILING"
ACCESSION = "0000000077-24-000001"
LOCAL = {"host": "127.0.0.1:8000"}

HTML = """<html><body>
<h1>Item 1A. Risk Factors</h1>
<p>We depend on a small number of customers. Customer concentration risk is material to our results.</p>
<h1>Item 7. Management's Discussion</h1>
<p>Total net sales increased in the current fiscal year.</p>
</body></html>"""


@pytest.fixture()
def client(tmp_path):
    path = tmp_path / "filings.db"
    database = Database(path)
    database.migrate()
    now = iso(utcnow())
    database.execute(
        "INSERT INTO source (source_id, name, kind, redistribution, created_at) "
        "VALUES ('sec-edgar','SEC EDGAR','sec_edgar','public_domain',?)", (now,)
    )
    database.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,'company',1,'test',?,?)",
        (ISSUER, "0000000077", "Filing Fixture Co", now, now),
    )
    KnowledgeEngine(database).ingest_document(
        issuer_id=ISSUER,
        accession=ACCESSION,
        form_type="10-K",
        html=HTML,
        filed_date="2024-03-01",
        acceptance_time="2024-03-01T12:00:00.000Z",
        period_of_report="2023-12-31",
        rights="public_domain",
        primary_document_url=f"https://www.sec.gov/Archives/{ACCESSION}.htm",
    )
    database.close()
    return TestClient(create_app(path), raise_server_exceptions=False)


def test_unsupported_question_abstains_under_strict_support_policy(client: TestClient):
    response = client.post("/api/knowledge/search", headers=LOCAL, json={
        "query": "What is the chief customer's favourite colour?",
        "issuer_id": ISSUER,
        "limit": 8,
        "support_policy": "strict",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["abstained"] is True
    assert body["abstention_reason"] == "query_term_absent_from_corpus"
    assert body["support_policy"] == "strict"


def test_supported_question_still_returns_passages_under_strict_support_policy(client: TestClient):
    response = client.post("/api/knowledge/search", headers=LOCAL, json={
        "query": "customer concentration risk",
        "issuer_id": ISSUER,
        "limit": 8,
        "support_policy": "strict",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["abstained"] is False
    assert body["count"] >= 1
    assert body["results"]
    assert any("Customer concentration risk" in row["excerpt"] or
               "Customer concentration risk" in row["section_path"] or
               row["accession"] == ACCESSION
               for row in body["results"])
    assert body["support_policy"] == "strict"
