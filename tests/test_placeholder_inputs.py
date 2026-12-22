"""A DCF input Atlas had to invent is named as such. No calculated value changes.

Expected values were recorded on public ``main`` at 3703e1db from the archived SEC payloads.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from atlas.fec import valuation
from atlas.research.equity import EquityResearchService
from atlas.research.memo import ResearchMemoService, render_markdown
from atlas.storage.db import Database

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-21T00:00:00Z"
#: Companies whose stored filings give no operating income, with the value at the base commit.
WITHOUT_MARGIN = {
    "XOM": 69.34161984442495, "IBM": 213.69672548637055, "DE": 214.67659721289291,
    "CVX": 78.60363820505866, "JNJ": 83.59058271808607, "PFE": 17.0203438500953,
}
WITH_MARGIN = {"AAPL": 246.96604367521903, "KO": 40.3052991711714}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("placeholder") / "atlas.db"
    artifact = ROOT / "artifacts" / "phase9_coverage_build.json"
    before = artifact.read_bytes()
    try:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_phase9_db.py"), "--db", str(path),
             "--tickers", ",".join([*WITHOUT_MARGIN, *WITH_MARGIN])],
            check=True, capture_output=True)
    finally:
        artifact.write_bytes(before)
    database = Database(path, create=False)
    yield database
    database.close()


def _value(db, ticker, **assumptions):
    return EquityResearchService(db).valuation(
        ticker, as_of=AS_OF, assumptions={"debt": 0.0, **assumptions})


def _codes(result):
    return [item["code"] for item in result["audit"]["findings"]]


@pytest.mark.parametrize("ticker,expected", WITHOUT_MARGIN.items())
def test_an_invented_margin_is_reported_and_the_value_is_unchanged(db, ticker, expected):
    result = _value(db, ticker)
    assert result["dcf"]["outputs"]["value_per_share"] == pytest.approx(expected, rel=1e-12)
    assert [item["input"] for item in result["dcf"]["placeholder_inputs"]] == ["operating_margin"]
    assert _codes(result).count("placeholder_input") == 1
    assert result["audit"]["verdict"] == "supported_with_findings"
    assert "15%" in next(i["message"] for i in result["audit"]["findings"]
                         if i["code"] == "placeholder_input")


@pytest.mark.parametrize("ticker,expected", WITH_MARGIN.items())
def test_a_reported_margin_raises_no_finding(db, ticker, expected):
    result = _value(db, ticker)
    assert result["dcf"]["outputs"]["value_per_share"] == pytest.approx(expected, rel=1e-12)
    assert result["dcf"]["placeholder_inputs"] == [] and "placeholder_input" not in _codes(result)


def test_a_caller_who_sets_the_margin_owns_it(db):
    result = _value(db, "XOM", operating_margin=0.11)
    assert result["dcf"]["placeholder_inputs"] == [] and "placeholder_input" not in _codes(result)


def test_the_memo_does_not_attribute_the_placeholder_to_an_analyst(db):
    memo = ResearchMemoService(db).build("XOM", as_of=AS_OF, name="x", assumptions={"debt": 0.0})
    claims = {claim["key"]: claim for claim in memo["claims"]}
    margin, wacc = claims["assumption.operating_margin"], claims["assumption.wacc"]
    assert margin["statement"] == "Atlas placeholder `operating_margin` is set to 0.15."
    assert "No analyst chose this value" in margin["limitations"][0]
    assert wacc["statement"].startswith("Analyst assumption")
    assert "Atlas placeholder `operating_margin`" in render_markdown(memo)


def test_the_engine_and_the_defaults_route_report_it(db):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from atlas.terminal.api import create_app

    body = TestClient(create_app(db.path)).get(
        "/api/valuation/defaults/XOM", params={"as_of": AS_OF}).json()
    assert [item["input"] for item in body["placeholder_inputs"]] == ["operating_margin"]
    assert body["defaults"]["operating_margin"] == 0.15
    direct = valuation.run_dcf(db, "XOM", {"debt": 0.0}, as_of=AS_OF, persist=False)
    assert [item["input"] for item in direct["placeholder_inputs"]] == ["operating_margin"]


@pytest.mark.parametrize("metrics,used,expected", [
    ({}, {"operating_margin": 0.15, "revenue_growth": [0.05] * 5, "capex_pct_revenue": 0.05,
          "cash": 0.0}, ["operating_margin", "revenue_growth", "capex_pct_revenue", "cash"]),
    ({"cash_and_equivalents": {"value": 0.0}}, {"cash": 0.0}, []),
    ({"operating_margin": {"value": 0.15}}, {"operating_margin": 0.15}, []),
    ({"capex": {"value": 0.0}}, {"capex_pct_revenue": 0.05}, ["capex_pct_revenue"]),
    ({}, {"revenue_growth": [0.05, 0.04]}, []),
    ({}, {"cash": None}, []),
])
def test_what_counts_as_a_placeholder(metrics, used, expected):
    found = valuation.placeholder_inputs({"metrics": metrics}, used)
    assert [item["input"] for item in found] == expected
