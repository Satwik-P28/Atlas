"""ATL-WO-4 acceptance tests: derived metrics refuse unit and currency mismatches.

These tests use only the production HTTP path and base-revision entry points so the
same file can run on unmodified main 276a7946 (fail-before) and on the fixed branch
(pass-after). All inputs are deterministic local synthetic fixtures in fixtures/units/.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.core.temporal import ReportingPeriod, availability_from_instant
from atlas.entities.master import SecurityMaster
from atlas.evidence.kernel import EvidenceKernel
from atlas.evidence.model import EvidenceRecord
from atlas.market.bars import Bar, BarStore
from atlas.storage.db import Database
from atlas.storage.sources import ensure_default_sources
from atlas.terminal import metric_store
from atlas.terminal.api import create_app
from atlas.terminal.read_models import DERIVED_FORMULAS

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "units" / "cases.json"
FIXTURES = json.loads(FIXTURE_PATH.read_text())
PRE_WO4_MODEL_VERSION = "atlas.materialized_metrics.v2"


def _period(kind: str) -> ReportingPeriod:
    if kind == "fy":
        return ReportingPeriod(
            end=date(2024, 12, 31), start=date(2024, 1, 1),
            fiscal_year=2024, fiscal_period="FY",
        )
    if kind == "fy_prior":
        return ReportingPeriod(
            end=date(2023, 12, 31), start=date(2023, 1, 1),
            fiscal_year=2023, fiscal_period="FY",
        )
    if kind == "instant":
        return ReportingPeriod(
            end=date(2024, 12, 31), start=None,
            fiscal_year=2024, fiscal_period="FY",
        )
    raise AssertionError(f"unknown fixture period {kind}")


def _available(kind: str) -> str:
    return "2024-02-01T16:00:00Z" if kind == "fy_prior" else "2025-02-01T16:00:00Z"


def _accession(kind: str) -> str:
    return "A-2023" if kind == "fy_prior" else "A-2024"


def _setup(tmp_path: Path, case_name: str, *, tag: str | None = None,
           extra_overrides: dict[str, dict] | None = None) -> dict:
    case = FIXTURES["cases"][case_name]
    facts = {item["id"]: dict(item) for item in FIXTURES["common"]["facts"]}
    for removed in case.get("remove", []):
        facts.pop(removed, None)
    for fact_id, patch in case.get("override", {}).items():
        facts[fact_id].update(patch)
    for extra in case.get("add", []):
        facts[extra["id"]] = dict(extra)
    if extra_overrides:
        for fact_id, patch in extra_overrides.items():
            facts[fact_id].update(patch)

    path = tmp_path / f"{tag or case_name}.db"
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    master = SecurityMaster(db)
    issuer = master.register_issuer(
        legal_name="Synthetic Units Co",
        cik="0000450001",
        entity_type="corporation",
        fiscal_year_end="1231",
        source_id="sec-edgar",
    )
    master.ensure_venue("XNAS", "Nasdaq Global Select Market", country="US")
    price = dict(FIXTURES["common"]["price"])
    price.update(case.get("price", {}))
    price_currency = case.get("price_currency", price["currency"])
    security_currency = case.get("security_currency", price_currency)
    security = master.ensure_security(
        issuer, class_designation="common stock", currency=security_currency
    )
    master.ensure_listing(security, "XNAS", valid_from="2020-01-01", is_primary=True)

    kernel = EvidenceKernel(db)
    for fact in facts.values():
        period_kind = fact["period"]
        available = _available(period_kind)
        record = EvidenceRecord.build(
            entity_id=issuer,
            entity_kind="issuer",
            concept=fact["concept"],
            source_id="sec-edgar",
            unit=fact.get("unit"),
            availability=availability_from_instant(available, "test.wo4"),
            period=_period(period_kind),
            value=Decimal(str(fact["value"])),
            accession_number=_accession(period_kind),
            form_type="10-K",
            filed_date=available[:10],
            observed_at=available,
            quality="verified",
            verification="source_primary",
            source_dataset="sec_companyfacts",
            taxonomy="us-gaap",
            source_concept=f"us-gaap:{fact['concept']}",
        )
        kernel.ingest(record)

    close = Decimal(str(price["close"]))
    BarStore(db).ingest(
        [
            Bar(
                security_id=security,
                mic="XNAS",
                ts_utc=f"{price['session']}T20:00:00Z",
                open=close,
                high=close,
                low=close,
                close=close,
                volume=Decimal("1000000"),
                currency=price_currency,
                source_id=price["source_id"],
                observed_at=f"{price['session']}T21:00:00Z",
            )
        ]
    )
    db.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    return {"client": client, "path": path, "issuer": issuer}


def _metrics(env: dict, issuer: str | None = None) -> dict:
    identifier = issuer or env["issuer"]
    response = env["client"].get(f"/api/companies/{identifier}/metrics")
    assert response.status_code == 200, response.text
    return response.json()


def _entry(data: dict, key: str) -> dict:
    metric = data["metrics"].get(key)
    assert metric is not None, f"contract-shape: derived key {key!r} is absent from metrics"
    return metric


def _assert_refused(metric: dict, key: str, *, reason: str,
                    kind: str | None = None,
                    missing_keys: list[str] | None = None,
                    mismatch_keys: list[str] | None = None,
                    mismatch_inputs_null: bool | None = None) -> None:
    # Base fail-then-pass anchor: on 276a7946 a mismatch returns a numeric value
    # with no reason_code. The message names that wrong number.
    assert not (metric.get("value") is not None and metric.get("reason_code") is None), (
        f"base returned numeric result for {key}: value={metric.get('value')!r} "
        f"unit={metric.get('unit')!r}"
    )
    assert metric.get("status") == "missing", metric
    assert metric.get("value") is None, metric
    assert metric.get("unit") is None, metric
    assert metric.get("reason_code") == reason, metric
    if reason == "unit_mismatch":
        assert metric.get("mismatch_kind") == kind, metric
    else:
        assert metric.get("mismatch_kind") is None, metric
    missing = metric.get("missing_inputs")
    assert isinstance(missing, list) and missing, metric
    for item in missing:
        assert set(item) >= {"key", "reason_code"}, item
        assert item["reason_code"], item
    if missing_keys is not None:
        got = [item["key"] for item in missing]
        for expected in missing_keys:
            assert expected in got, (key, got)
    if mismatch_inputs_null is True:
        assert metric.get("mismatch_inputs") is None, metric
    if mismatch_inputs_null is False:
        mismatch = metric.get("mismatch_inputs")
        assert isinstance(mismatch, list) and mismatch, metric
        for item in mismatch:
            assert set(item) == {"key", "unit", "currency"}, item
        if mismatch_keys is not None:
            assert {item["key"] for item in mismatch} == set(mismatch_keys), mismatch
    assert isinstance(metric.get("inputs"), list) and metric["inputs"], metric


def _assert_derived(metric: dict, key: str, value: float, unit: str, *,
                    require_status: bool = False,
                    evidence: bool = True) -> None:
    if require_status:
        assert metric.get("status") == "derived", metric
        assert isinstance(metric.get("inputs"), list) and metric["inputs"], metric
    assert metric.get("reason_code") is None, metric
    assert metric.get("value") == pytest.approx(value), metric
    assert metric.get("unit") == unit, metric
    assert metric.get("formula") == DERIVED_FORMULAS[key], metric
    if evidence:
        assert metric.get("evidence_ids"), metric


# ------------------------------------------------------------------ currency
def test_t_currency_margin(tmp_path):
    data = _metrics(_setup(tmp_path, "currency_margin"))
    margin = _entry(data, "gross_margin")
    _assert_refused(
        margin, "gross_margin", reason="unit_mismatch", kind="currency",
        missing_keys=["gross_profit", "revenue"],
        mismatch_keys=["gross_profit", "revenue"], mismatch_inputs_null=False,
    )
    mismatch = {item["key"]: item for item in margin["mismatch_inputs"]}
    assert (mismatch["gross_profit"]["unit"], mismatch["gross_profit"]["currency"]) == ("EUR", "EUR")
    assert (mismatch["revenue"]["unit"], mismatch["revenue"]["currency"]) == ("USD", "USD")
    assert "gross_margin" in data["missing"]
    # Reported source metrics keep their values and units; no conversion or rescale.
    assert data["metrics"]["gross_profit"]["value"] == pytest.approx(400.0)
    assert data["metrics"]["gross_profit"]["unit"] == "EUR"
    assert data["metrics"]["revenue"]["value"] == pytest.approx(1000.0)
    assert data["metrics"]["revenue"]["unit"] == "USD"
    assert margin["evidence_ids"]


def test_t_currency_fcf_yield(tmp_path):
    data = _metrics(_setup(tmp_path, "currency_fcf"))
    fcf = _entry(data, "free_cash_flow")
    _assert_refused(
        fcf, "free_cash_flow", reason="unit_mismatch", kind="currency",
        missing_keys=["operating_cash_flow", "capex"],
        mismatch_keys=["operating_cash_flow", "capex"], mismatch_inputs_null=False,
    )
    yield_metric = _entry(data, "fcf_yield")
    _assert_refused(
        yield_metric, "fcf_yield", reason="unit_mismatch", kind="currency",
        missing_keys=["free_cash_flow"], mismatch_inputs_null=True,
    )
    assert yield_metric["value"] is None
    assert "free_cash_flow" in data["missing"] and "fcf_yield" in data["missing"]
    assert data["metrics"]["operating_cash_flow"]["unit"] == "USD"
    assert data["metrics"]["capex"]["unit"] == "EUR"


def test_t_currency_market_ratio(tmp_path):
    data = _metrics(_setup(tmp_path, "currency_market_ratio"))
    pe = _entry(data, "pe")
    _assert_refused(
        pe, "pe", reason="unit_mismatch", kind="currency",
        missing_keys=["market_cap", "net_income"],
        mismatch_keys=["market_cap", "net_income"], mismatch_inputs_null=False,
    )
    earnings_yield = _entry(data, "earnings_yield")
    _assert_refused(
        earnings_yield, "earnings_yield", reason="unit_mismatch", kind="currency",
        missing_keys=["net_income", "market_cap"],
        mismatch_keys=["net_income", "market_cap"], mismatch_inputs_null=False,
    )
    book = _entry(data, "book_to_market")
    _assert_derived(book, "book_to_market", 0.5, "fraction")
    assert data["metrics"]["net_income"]["unit"] == "EUR"
    assert data["metrics"]["market_cap"]["unit"] == "USD"


def test_t_multi_currency(tmp_path):
    env = _setup(tmp_path, "multi_currency")
    data = _metrics(env)
    revenue = _entry(data, "revenue")
    assert not (revenue.get("value") is not None and revenue.get("reason_code") is None), (
        f"base picked one numeric revenue fact: value={revenue.get('value')!r} "
        f"unit={revenue.get('unit')!r}"
    )
    assert revenue["status"] == "missing"
    assert revenue["value"] is None
    assert revenue["unit"] is None
    assert revenue["reason_code"] == "ambiguous"
    assert revenue["mismatch_kind"] is None
    assert revenue["kind"] == "source_observation"
    assert revenue["missing_inputs"] == [{"key": "revenue", "reason_code": "ambiguous"}]
    candidates = revenue["candidates"]
    assert len(candidates) == 2
    assert [(c["unit"], c["currency"], c["value"]) for c in candidates] == [
        ("EUR", "EUR", 900.0),
        ("USD", "USD", 1000.0),
    ]
    assert all(set(c) == {"key", "value", "unit", "currency", "evidence_id"} for c in candidates)
    assert [c["unit"] for c in candidates] == sorted(c["unit"] for c in candidates)
    assert set(revenue["evidence_ids"]) == {c["evidence_id"] for c in candidates}
    for candidate in candidates:
        response = env["client"].get(f"/api/evidence/{candidate['evidence_id']}")
        assert response.status_code == 200, response.text
        record = response.json()["record"]
        assert record["unit"] == candidate["unit"]
        assert record["concept"] == "revenue"
    margin = _entry(data, "gross_margin")
    _assert_refused(
        margin, "gross_margin", reason="ambiguous",
        missing_keys=["revenue"], mismatch_inputs_null=True,
    )
    assert "revenue" in data["missing"]
    assert "gross_margin" in data["missing"]


# ---------------------------------------------------------------- dimensions
def test_t_dimension(tmp_path):
    data = _metrics(_setup(tmp_path, "dimension"))
    margin = _entry(data, "gross_margin")
    _assert_refused(
        margin, "gross_margin", reason="unit_mismatch", kind="dimension",
        missing_keys=["gross_profit", "revenue"],
        mismatch_keys=["gross_profit", "revenue"], mismatch_inputs_null=False,
    )
    mismatch = {item["key"]: item for item in margin["mismatch_inputs"]}
    assert mismatch["gross_profit"]["unit"] == "shares"
    assert mismatch["gross_profit"]["currency"] is None
    assert mismatch["revenue"]["unit"] == "USD"
    assert mismatch["revenue"]["currency"] == "USD"


def test_t_dimension_downstream(tmp_path):
    data = _metrics(_setup(tmp_path, "dimension_downstream"))
    fcf = _entry(data, "free_cash_flow")
    _assert_refused(
        fcf, "free_cash_flow", reason="unit_mismatch", kind="dimension",
        missing_keys=["operating_cash_flow", "capex"],
        mismatch_keys=["operating_cash_flow", "capex"], mismatch_inputs_null=False,
    )
    yield_metric = _entry(data, "fcf_yield")
    _assert_refused(
        yield_metric, "fcf_yield", reason="unit_mismatch", kind="dimension",
        missing_keys=["free_cash_flow"], mismatch_inputs_null=True,
    )
    assert yield_metric["value"] is None


def test_t_downstream_kind(tmp_path):
    data = _metrics(_setup(tmp_path, "downstream_kind"))
    fcf = _entry(data, "free_cash_flow")
    _assert_refused(
        fcf, "free_cash_flow", reason="unit_mismatch", kind="currency",
        missing_keys=["operating_cash_flow", "capex"],
    )
    cap = _entry(data, "market_cap")
    _assert_refused(
        cap, "market_cap", reason="unit_mismatch", kind="dimension",
        mismatch_keys=["price", "shares_outstanding"], mismatch_inputs_null=False,
    )
    yield_metric = _entry(data, "fcf_yield")
    _assert_refused(
        yield_metric, "fcf_yield", reason="unit_mismatch", kind="dimension",
        missing_keys=["free_cash_flow", "market_cap"], mismatch_inputs_null=True,
    )
    missing = {item["key"]: item["reason_code"] for item in yield_metric["missing_inputs"]}
    assert missing == {"free_cash_flow": "unit_mismatch", "market_cap": "unit_mismatch"}


# --------------------------------------------------------------------- scale
@pytest.mark.parametrize("case_name", ["scale_thousands", "scale_millions"])
def test_t_scale(tmp_path, case_name):
    data = _metrics(_setup(tmp_path, case_name))
    margin = _entry(data, "gross_margin")
    _assert_refused(
        margin, "gross_margin", reason="unit_mismatch", kind="scale",
        missing_keys=["gross_profit", "revenue"],
        mismatch_keys=["gross_profit", "revenue"], mismatch_inputs_null=False,
    )


@pytest.mark.parametrize(
    "case_name",
    ["scale_case_lower", "scale_case_dollar", "scale_case_millions"],
)
def test_t_scale_case(tmp_path, case_name):
    data = _metrics(_setup(tmp_path, case_name))
    margin = _entry(data, "gross_margin")
    _assert_derived(margin, "gross_margin", 0.4, "fraction", require_status=True)
    assert margin.get("mismatch_kind") is None
    assert "gross_margin" not in data["missing"]


# ------------------------------------------------------------------- unknown
@pytest.mark.parametrize("bad_unit", [None, "", "unknown"])
def test_t_unknown(tmp_path, bad_unit):
    data = _metrics(
        _setup(tmp_path, "unknown", tag=f"unknown-{bad_unit!r}",
               extra_overrides={"gross_profit": {"unit": bad_unit}})
    )
    margin = _entry(data, "gross_margin")
    _assert_refused(
        margin, "gross_margin", reason="unit_mismatch", kind="unknown_unit",
        missing_keys=["gross_profit", "revenue"],
        mismatch_keys=["gross_profit", "revenue"], mismatch_inputs_null=False,
    )
    mismatch = {item["key"]: item for item in margin["mismatch_inputs"]}
    assert mismatch["revenue"]["unit"] == "USD"
    assert data["metrics"]["gross_profit"]["unit"] in {"unknown", "", None}


# ------------------------------------------------------- missing / inapplicable
def test_t_missing(tmp_path):
    data = _metrics(_setup(tmp_path, "missing"))
    margin = _entry(data, "gross_margin")
    assert margin.get("status") == "missing", "contract-shape exception: base omits derived key"
    assert margin.get("value") is None
    assert margin.get("unit") is None
    assert margin.get("reason_code") == "unavailable"
    assert margin.get("mismatch_kind") is None
    assert {"key": "gross_profit", "reason_code": "unavailable"} in margin["missing_inputs"]
    assert "gross_margin" in data["missing"]


def test_t_pe_ps_nonpositive(tmp_path):
    pe_data = _metrics(_setup(tmp_path, "pe_negative", tag="pe_negative"))
    pe = _entry(pe_data, "pe")
    assert pe.get("status") == "missing", "contract-shape exception: base omits derived key"
    assert pe.get("value") is None
    assert pe.get("unit") is None
    assert pe.get("reason_code") == "inapplicable"
    assert pe.get("mismatch_kind") is None
    assert {"key": "net_income", "reason_code": "inapplicable"} in pe["missing_inputs"]
    assert "pe" in pe_data["missing"]
    _assert_derived(_entry(pe_data, "ps"), "ps", 0.5, "ratio")

    for index, case_name in enumerate(("ps_zero", "ps_negative")):
        ps_data = _metrics(_setup(tmp_path, case_name, tag=f"ps-{index}"))
        ps = _entry(ps_data, "ps")
        assert ps.get("status") == "missing", "contract-shape exception: base omits derived key"
        assert ps.get("value") is None
        assert ps.get("unit") is None
        assert ps.get("reason_code") == "inapplicable"
        assert ps.get("mismatch_kind") is None
        assert {"key": "revenue", "reason_code": "inapplicable"} in ps["missing_inputs"]
        assert "ps" in ps_data["missing"]


def test_t_revenue_growth(tmp_path):
    data = _metrics(_setup(tmp_path, "revenue_growth_currency"))
    growth = _entry(data, "revenue_growth")
    _assert_refused(
        growth, "revenue_growth", reason="unit_mismatch", kind="currency",
        missing_keys=["revenue", "prior_revenue"],
        mismatch_keys=["revenue", "prior_revenue"], mismatch_inputs_null=False,
    )
    mismatch = {item["key"]: item for item in growth["mismatch_inputs"]}
    assert (mismatch["revenue"]["unit"], mismatch["revenue"]["currency"]) == ("USD", "USD")
    assert (mismatch["prior_revenue"]["unit"], mismatch["prior_revenue"]["currency"]) == ("EUR", "EUR")
    assert "revenue_growth" in data["missing"]


# ----------------------------------------------------------- positive controls
def test_t_positive_usd(tmp_path):
    data = _metrics(_setup(tmp_path, "positive_usd"))
    expected = {
        "gross_margin": (0.4, "fraction"),
        "operating_margin": (0.2, "fraction"),
        "net_margin": (0.1, "fraction"),
        "liabilities_to_assets": (0.4, "fraction"),
        "roe": (0.4, "fraction"),
        "free_cash_flow": (100.0, "USD"),
        "market_cap": (500.0, "USD"),
        "pe": (5.0, "ratio"),
        "ps": (0.5, "ratio"),
        "earnings_yield": (0.2, "fraction"),
        "fcf_yield": (0.2, "fraction"),
        "book_to_market": (0.5, "fraction"),
        "revenue_growth": (0.25, "fraction"),
    }
    for key, (value, unit) in expected.items():
        _assert_derived(_entry(data, key), key, value, unit)
    assert data["metrics"]["liabilities_to_assets"]["unit"] == "fraction"
    assert data["missing"] == []


def test_t_positive_eur(tmp_path):
    data = _metrics(_setup(tmp_path, "positive_eur"))
    cap = _entry(data, "market_cap")
    assert cap.get("unit") == "EUR", f"base hard-coded unit={cap.get('unit')!r} for EUR market"
    assert cap["value"] == pytest.approx(500.0)
    fcf = _entry(data, "free_cash_flow")
    assert fcf.get("unit") == "EUR", f"base hard-coded unit={fcf.get('unit')!r} for EUR FCF"
    assert fcf["value"] == pytest.approx(100.0)
    expected = {
        "gross_margin": (0.4, "fraction"),
        "operating_margin": (0.2, "fraction"),
        "net_margin": (0.1, "fraction"),
        "liabilities_to_assets": (0.4, "fraction"),
        "roe": (0.4, "fraction"),
        "pe": (5.0, "ratio"),
        "ps": (0.5, "ratio"),
        "earnings_yield": (0.2, "fraction"),
        "fcf_yield": (0.2, "fraction"),
        "book_to_market": (0.5, "fraction"),
        "revenue_growth": (0.25, "fraction"),
    }
    for key, (value, unit) in expected.items():
        _assert_derived(_entry(data, key), key, value, unit)
    assert data["metrics"]["liabilities_to_assets"]["unit"] == "fraction"


# ------------------------------------------------------------------- screener
def test_t_screener(tmp_path):
    env = _setup(tmp_path, "screener_fcf")
    body = {"filters": [{"metric": "fcf_yield", "op": "gt", "value": 0.1}]}
    response = env["client"].post("/api/screeners/run", json=body)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["matched"] == 0, (
        f"base matched the refused numeric fcf_yield: matched={data['matched']} rows={data['rows']}"
    )
    assert data["rows"] == []
    assert data["universe"]["excluded_for_missing_inputs"] == 1
    assert data["skipped"] and "fcf_yield" in data["skipped"][0]["missing"]


def test_t_screener_catalog(tmp_path):
    env = _setup(tmp_path, "positive_usd")
    response = env["client"].get("/api/screeners/metrics")
    assert response.status_code == 200, response.text
    items = {item["key"]: item for item in response.json()["items"]}
    assert items["market_cap"]["unit"] != "USD", items["market_cap"]
    assert items["free_cash_flow"]["unit"] != "USD", items["free_cash_flow"]
    assert items["liabilities_to_assets"]["unit"] == "fraction", items["liabilities_to_assets"]


# ---------------------------------------------------------------------- cache
def test_t_cache(tmp_path):
    assert metric_store.MODEL_VERSION != PRE_WO4_MODEL_VERSION, (
        "MODEL_VERSION must change from the pre-WO4 version so old snapshots are not served"
    )
    env = _setup(tmp_path, "cache_margin")
    first = _metrics(env)
    margin = _entry(first, "gross_margin")
    assert not (margin.get("value") is not None and margin.get("reason_code") is None), (
        f"base returned numeric result for gross_margin: value={margin.get('value')!r}"
    )
    assert margin["status"] == "missing" and margin["reason_code"] == "unit_mismatch"

    # Replace the stored snapshot with a pre-WO4 sentinel under the old model version.
    db = Database(env["path"])
    try:
        old_payload = json.dumps(
            {
                "schema": "atlas.terminal.v1",
                "metrics": {
                    "gross_margin": {
                        "key": "gross_margin", "value": 0.4, "unit": "fraction"
                    }
                },
                "missing": [],
            }
        )
        db.execute(
            "UPDATE metric_snapshot SET model_version = ?, payload_json = ?",
            (PRE_WO4_MODEL_VERSION, old_payload),
        )
    finally:
        db.close()
    warm = env["client"].get(f"/api/companies/{env['issuer']}/metrics")
    assert warm.status_code == 200, warm.text
    warm_data = warm.json()
    warm_margin = _entry(warm_data, "gross_margin")
    assert warm_margin.get("value") is None, (
        f"stale pre-WO4 snapshot was served: {warm_margin!r}"
    )
    assert warm_margin["status"] == "missing"
    assert warm_margin["reason_code"] == "unit_mismatch"
    assert warm_data == first


# ---------------------------------------------------- WO1 conditional guard
def test_t_wo1_compat(tmp_path):
    data = _metrics(_setup(tmp_path, "wo1_compat"))
    total_debt = data["metrics"].get("total_debt")
    if not isinstance(total_debt, dict) or not (
        "basis" in total_debt or "support" in total_debt
    ):
        pytest.skip("T-WO1-COMPAT runs only on WO1-enabled revisions (no WO1 contract fields)")
    _assert_refused(
        total_debt, "total_debt", reason="unit_mismatch", kind="currency",
        missing_keys=["long_term_debt", "short_term_debt"],
    )
    ev = _entry(data, "ev")
    _assert_refused(ev, "ev", reason="unit_mismatch", kind="currency",
                    missing_keys=["total_debt"], mismatch_inputs_null=True)
    ev_revenue = _entry(data, "ev_revenue")
    _assert_refused(ev_revenue, "ev_revenue", reason="unit_mismatch", kind="currency",
                    missing_keys=["ev"], mismatch_inputs_null=True)
