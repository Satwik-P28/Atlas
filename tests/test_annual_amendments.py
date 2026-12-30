"""Synthetic annual statements. An amendment is a vintage, never an automatic replacement."""

import pytest

from atlas.entities.master import SecurityMaster
from atlas.mcp.tools import ToolContext, resolve_financial_question
from atlas.research.financial_concepts import ConceptResolver
from atlas.research.knowledge import KnowledgeEngine
from atlas.storage.db import Database
from atlas.storage.sources import ensure_default_sources


def annual_pair(path, revised="480", unit="millions"):
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    issuer = SecurityMaster(db).register_issuer(
        legal_name="Synthetic Amendment Co", cik="0000000042", source_id="sec-edgar")
    for i, (form, date, value, scale) in enumerate([
        ("10-K", "2026-02-10", "500", "millions"),
        ("10-K/A", "2026-03-10", revised, unit),
    ], start=1):
        accession = f"0000000042-26-{i:06d}"
        html = f"""<html><body><p>Item 8. Financial Statements</p>
        <table><caption>Consolidated Statements of Income ($ in {scale})</caption>
        <tr><td>Year</td><td>2025</td></tr>
        <tr><td>Net sales</td><td>{value}</td></tr></table></body></html>"""
        KnowledgeEngine(db).ingest_document(
            issuer_id=issuer, accession=accession, form_type=form, html=html,
            filed_date=date, acceptance_time=f"{date}T12:00:00Z",
            period_of_report="2025-12-31", rights="public_domain",
            primary_document_url=f"https://www.sec.gov/Archives/{accession}.htm")
    db.close()
    return {"issuer_id": issuer, "concept": "revenue", "period": "2025", "as_of": "2026-04-01"}


@pytest.mark.parametrize("route", ["resolve", "certificate"])
def test_changed_amendment_blocks_rest(tmp_path, route):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from atlas.terminal.api import create_app

    path = tmp_path / "amend.db"
    question = annual_pair(path)
    with TestClient(create_app(path), headers={"host": "127.0.0.1:8000"}) as client:
        result = client.post(f"/api/answers/{route}", json=question)
    assert result.status_code == 422
    context = result.json()["error"]["context"]
    assert context["reason"] == "multiple_filings_disagree"
    assert {r["value"] for r in context["candidates"]} == {"480", "500"}
    assert {r["accession"] for r in context["candidates"]} == {
        "0000000042-26-000001", "0000000042-26-000002"}


def test_mcp_respects_amendment_vintage(tmp_path):
    path = tmp_path / "amend.db"
    question = annual_pair(path)
    ctx = ToolContext(db_path=str(path))
    earlier = resolve_financial_question(ctx, {**question, "as_of": "2026-03-09"})
    assert earlier["answered"] and earlier["resolution"]["cell"]["value"] == "500"
    later = resolve_financial_question(ctx, question)
    assert not later["answered"]
    assert later["resolution"]["status"] == "vintage_conflict"


@pytest.mark.parametrize("scale, status", [
    ("millions", "resolved"), ("thousands", "vintage_conflict"),
])
def test_equal_digits_need_matching_scale(tmp_path, scale, status):
    path = tmp_path / "amend.db"
    question = annual_pair(path, "500", scale)
    db = Database(path, create=False)
    try:
        result = ConceptResolver(KnowledgeEngine(db)).resolve(
            question["issuer_id"], "revenue", "2025", "2026-04-01T00:00:00Z")
        assert result.status == status
    finally:
        db.close()


@pytest.mark.parametrize("revised, unit", [("480", "millions"), ("500", "thousands")])
def test_direct_lookup_reports_cross_document_conflict(tmp_path, revised, unit):
    path = tmp_path / "amend.db"
    question = annual_pair(path, revised, unit)
    db = Database(path, create=False)
    try:
        engine = ConceptResolver(KnowledgeEngine(db)).answers
        result = engine.lookup(question["issuer_id"], "2026-04-01T00:00:00Z",
                               metric="Net sales", period="2025")
        assert result["outcome"] == "abstained"
        assert result["reason"] == "vintage_conflict"
    finally:
        db.close()


def test_exact_amendment_cutoff_and_direct_operations(tmp_path):
    path = tmp_path / "amend.db"
    question = annual_pair(path)
    db = Database(path, create=False)
    try:
        resolver = ConceptResolver(KnowledgeEngine(db))
        issuer = question["issuer_id"]
        earlier = resolver.resolve(issuer, "revenue", "2025", "2026-03-10T14:14:59+02:00")
        assert earlier.cell is not None and earlier.cell.value == "500"
        cutoff = "2026-03-10T14:15:00+02:00"
        engine = resolver.answers
        for result in (
            engine.lookup(issuer, cutoff, metric="Net sales", period="2025"),
            engine.total(issuer, cutoff, components=["Net sales"], period="2025"),
            engine.ratio(issuer, cutoff, numerator="Net sales", denominator="Net sales", period="2025"),
        ):
            assert result["reason"] == "vintage_conflict"
            evidence = result["context"]["candidates"]
            assert {item["raw"] for item in evidence} == {"500", "480"}
            assert {item["availability_time"] for item in evidence} == {
                "2026-02-10T12:15:00Z", "2026-03-10T12:15:00Z"}
            assert all(item["entity_scope"] == "consolidated" for item in evidence)
    finally:
        db.close()


def test_bounded_evidence_keeps_an_amendment_even_if_it_repeats_one_candidate(tmp_path):
    from dataclasses import replace

    path = tmp_path / "amend.db"
    question = annual_pair(path)
    db = Database(path, create=False)
    try:
        engine = ConceptResolver(KnowledgeEngine(db)).answers
        cells = engine.cells(question["issuer_id"], "2026-04-01")
        original, amendment = sorted(cells, key=lambda c: c.accession)
        repeated = replace(original, value=amendment.value, raw=amendment.raw)
        candidates = engine._disagreement_evidence([original, repeated, amendment])
        assert {item["accession"] for item in candidates} == {original.accession, amendment.accession}
        assert len({item["value"] for item in candidates}) == 2
    finally:
        db.close()


def test_three_vintages_keep_all_disagreeing_accessions_in_any_order(tmp_path):
    from dataclasses import replace
    from itertools import permutations

    path = tmp_path / "amend.db"
    question = annual_pair(path)
    db = Database(path, create=False)
    try:
        engine = ConceptResolver(KnowledgeEngine(db)).answers
        cells = engine.cells(question["issuer_id"], "2026-04-01")
        third = replace(cells[0], document_id="comparative", accession="0000000042-26-000003",
                        value="490", raw="490")
        for order in permutations([*cells, third]):
            candidates = engine._disagreement_evidence(list(order))
            assert {item["accession"] for item in candidates} == {cell.accession for cell in order}
    finally:
        db.close()


def test_conflict_reports_both_disputed_operands(tmp_path):
    from dataclasses import replace

    path = tmp_path / "amend.db"
    question = annual_pair(path)
    db = Database(path, create=False)
    try:
        engine = ConceptResolver(KnowledgeEngine(db)).answers
        sales = engine.cells(question["issuer_id"], "2026-04-01")
        income = [replace(c, row_label="Net income", raw=v, value=v)
                  for c, v in zip(sales, ("100", "90"))]
        refused, _, _ = engine._require_selection(sales, income, "2025", "2025", allow_same_period=True)
        evidence = refused["context"]["candidates"]
        assert {item["row_label"] for item in evidence} == {"Net sales", "Net income"}
    finally:
        db.close()
