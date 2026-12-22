"""A valuation input comes from the filings, from the caller, or not at all.

Values were recorded on public ``main`` at 3703e1db from the archived SEC payloads.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from atlas.core.errors import MissingDataError
from atlas.fec import valuation
from atlas.research.equity import EquityResearchService
from atlas.research.memo import ResearchMemoService
from atlas.storage.db import Database

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-21T00:00:00Z"
#: These filings give no operating income for the period. The base commit used 15% and returned
#: the value shown.
WITHOUT_MARGIN = {
    "XOM": 69.34161984442495, "IBM": 213.69672548637055, "DE": 214.67659721289291,
    "CVX": 78.60363820505866, "JNJ": 83.59058271808607, "PFE": 17.0203438500953,
}
WITH_MARGIN = {"AAPL": 246.96604367521903, "KO": 40.3052991711714}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("inputs") / "atlas.db"
    artifact = ROOT / "artifacts" / "phase9_coverage_build.json"
    before = artifact.read_bytes()
    try:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_phase9_db.py"), "--db", str(path),
             "--tickers", ",".join([*WITHOUT_MARGIN, *WITH_MARGIN, "NVDA", "JPM", "UNH"])],
            check=True, capture_output=True)
    finally:
        artifact.write_bytes(before)
    database = Database(path, create=False)
    yield database
    database.close()


def _value(db, ticker, **assumptions):
    return EquityResearchService(db).valuation(
        ticker, as_of=AS_OF, assumptions={"debt": 0.0, **assumptions})


def _per_share(result):
    return result["dcf"]["outputs"]["value_per_share"]


# --------------------------------------------------------------------------- refusal
@pytest.mark.parametrize("ticker", WITHOUT_MARGIN)
def test_no_value_without_a_supported_margin(db, ticker):
    result = _value(db, ticker)
    assert (result["status"], result["executes"], result["dcf"]) == ("unsupported_data", False, None)
    assert "operating margin" in result["reason"] and "operating_margin" in result["reason"]
    missing = result["context"]["missing_inputs"]
    assert [(i["input"], i["reason_code"]) for i in missing] == [
        ("operating_margin", "input_not_reported")]


@pytest.mark.parametrize("ticker,expected", WITHOUT_MARGIN.items())
def test_a_margin_from_the_user_is_used_and_attributed_to_them(db, ticker, expected):
    result = _value(db, ticker, operating_margin=0.15)
    assert _per_share(result) == pytest.approx(expected, rel=1e-12)
    assert result["dcf"]["input_origins"]["operating_margin"] == "caller"


@pytest.mark.parametrize("ticker,expected", WITH_MARGIN.items())
def test_supported_companies_keep_their_values(db, ticker, expected):
    result = _value(db, ticker)
    assert _per_share(result) == pytest.approx(expected, rel=1e-12)
    assert result["dcf"]["input_origins"]["operating_margin"] == "evidence"


def test_every_engine_function_refuses(db):
    calls = [
        lambda: valuation.run_dcf(db, "XOM", {"debt": 0.0}, as_of=AS_OF, persist=False),
        lambda: valuation.scenarios(db, "XOM", {"debt": 0.0}, as_of=AS_OF),
        lambda: valuation.sensitivity(db, "XOM", assumptions={"debt": 0.0}, as_of=AS_OF),
        lambda: valuation.reverse_dcf(db, "XOM", 100.0, assumptions={"debt": 0.0}, as_of=AS_OF),
        lambda: valuation.run_dcf(
            db, "XOM", {"debt": 0.0, "operating_margin": None}, as_of=AS_OF, persist=False),
    ]
    for call in calls:
        with pytest.raises(MissingDataError, match="do not report operating margin"):
            call()


def test_a_missing_debt_error_also_names_the_missing_margin(db):
    with pytest.raises(MissingDataError, match="total debt is missing") as caught:
        valuation.run_dcf(db, "XOM", None, as_of=AS_OF, persist=False)
    assert [i["input"] for i in caught.value.context["also_missing"]] == ["operating_margin"]


def test_a_refused_company_gets_a_memo_without_a_value(db):
    memo = ResearchMemoService(db).build("XOM", as_of=AS_OF, name="x", assumptions={"debt": 0.0})
    assert not [c for c in memo["claims"] if c["claim_type"] == "model_output"]


# --------------------------------------------------------------------------- other inputs
def _metrics(**changes):
    values = {
        "revenue": 100.0, "operating_margin": 0.2, "revenue_growth": 0.04, "capex": 6.0,
        "cash_and_equivalents": 5.0, "total_debt": 10.0, "shares_outstanding": 10.0, **changes}
    return {"metrics": {k: {"value": v} for k, v in values.items() if v is not None}}


@pytest.mark.parametrize("metric,key", [
    ("operating_margin", "operating_margin"), ("revenue_growth", "revenue_growth"),
    ("capex", "capex_pct_revenue"), ("cash_and_equivalents", "cash")])
@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), "not a number"])
def test_no_missing_or_unusable_figure_gets_a_stand_in(metric, key, value):
    defaults = valuation.defaults_from_metrics(_metrics(**{metric: value}))
    assert defaults[key] is None
    assert [item["input"] for item in defaults["missing_inputs"]] == [key]


def test_a_reported_zero_is_a_figure_and_not_a_gap():
    defaults = valuation.defaults_from_metrics(
        _metrics(capex=0.0, cash_and_equivalents=0.0, operating_margin=0.0, revenue_growth=0.0))
    assert defaults["missing_inputs"] == []
    assert (defaults["capex_pct_revenue"], defaults["cash"], defaults["operating_margin"]) == (0, 0, 0)


def test_a_loss_is_a_figure_too():
    defaults = valuation.defaults_from_metrics(_metrics(operating_margin=-0.4))
    assert defaults["operating_margin"] == -0.4 and defaults["missing_inputs"] == []


# --------------------------------------------------------------------------- adjusted growth
def test_limited_growth_is_reported_and_the_value_is_unchanged(db):
    """NVIDIA reported 65.5% growth; the forecast used 30% and said nothing."""
    result = _value(db, "NVDA")
    adjusted = result["dcf"]["adjusted_inputs"]
    assert [(i["input"], round(i["reported"], 3), i["used"]) for i in adjusted] == [
        ("revenue_growth", 0.655, 0.3)]
    assert result["dcf"]["assumptions"]["revenue_growth"] == [0.3] * 5
    assert result["dcf"]["input_origins"]["revenue_growth"] == "evidence_adjusted"
    message = next(f["message"] for f in result["audit"]["findings"] if f["code"] == "input_adjusted")
    assert "65.5%" in message and "30.0%" in message


def test_a_growth_path_from_the_user_is_not_called_adjusted(db):
    result = _value(db, "NVDA", revenue_growth=[0.5, 0.4, 0.3, 0.2, 0.1])
    assert result["dcf"]["adjusted_inputs"] == []
    assert "input_adjusted" not in [f["code"] for f in result["audit"]["findings"]]
    assert result["dcf"]["input_origins"]["revenue_growth"] == "caller"


def test_growth_inside_the_range_is_not_reported_as_adjusted(db):
    assert _value(db, "AAPL")["dcf"]["adjusted_inputs"] == []


# --------------------------------------------------------------------------- attribution
def _claims(db, ticker, assumptions):
    memo = ResearchMemoService(db).build(ticker, as_of=AS_OF, name="x", assumptions=assumptions)
    return {claim["key"]: claim for claim in memo["claims"]}


def test_the_memo_names_who_chose_each_input(db):
    claims = _claims(db, "AAPL", {"debt": 0.0, "wacc": 0.08})
    lead = {key: claims[f"assumption.{key}"]["statement"].split(" `")[0]
            for key in ("wacc", "debt", "tax_rate", "terminal_growth", "operating_margin")}
    assert lead == {
        "wacc": "Analyst assumption", "debt": "Analyst assumption",
        "tax_rate": "Atlas default", "terminal_growth": "Atlas default",
        "operating_margin": "Forecast input"}
    assert "No analyst chose this value" in claims["assumption.tax_rate"]["limitations"][0]


def test_institution_defaults_are_not_called_analyst_choices(db):
    claims = _claims(db, "JPM", {"cost_of_equity": 0.12})
    assert claims["assumption.cost_of_equity"]["statement"].startswith("Analyst assumption")
    assert claims["assumption.payout_ratio"]["statement"].startswith("Atlas default")
    assert claims["assumption.sustainable_roe"]["statement"].startswith("Forecast input")


def test_values_sent_back_unchanged_keep_their_origin(db):
    """The Studio page returns every default with the request."""
    from atlas.terminal.metric_store import get_issuer_metrics
    issuer = db.scalar("SELECT issuer_id FROM issuer WHERE legal_name LIKE 'Apple%'")
    defaults = valuation.defaults_from_metrics(
        get_issuer_metrics(db, issuer, as_of=AS_OF, mode=None))
    sent = {k: v for k, v in defaults.items() if k in valuation.ASSUMPTION_KEYS}
    origins = valuation.run_dcf(
        db, issuer, {**sent, "debt": 0.0}, as_of=AS_OF, persist=False)["input_origins"]
    assert (origins["operating_margin"], origins["wacc"], origins["debt"]) == (
        "evidence", "atlas_default", "caller")


def test_the_defaults_route_gives_null_and_the_reason(db):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from atlas.terminal.api import create_app

    with TestClient(create_app(db.path)) as client:
        body = client.get("/api/valuation/defaults/XOM", params={"as_of": AS_OF}).json()
        assert body["defaults"]["operating_margin"] is None
        assert [i["input"] for i in body["missing_inputs"]] == ["operating_margin"]
        refused = client.post("/api/valuation/dcf", json={
            "issuer": "XOM", "as_of": AS_OF, "assumptions": {"debt": 0.0}})
        assert refused.status_code == 422, refused.text[:300]
