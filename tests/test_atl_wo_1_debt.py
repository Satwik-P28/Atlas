"""ATL-WO-1 acceptance tests: total debt missing-as-zero and EV propagation.

These tests are deliberately base-compatible: setup uses only entry points that exist at
base revision 435d6acfbd9c092fcaff394dcb964b43e378c3b6 and reaches answers only through
the FastAPI application and the production ingestion/metric-store path.

On the original revision, each defect test asserts the wrong numeric result or wrong
passed check before failing. T-ZERO is the single accepted contract-shape exception and
is labelled as such. T-DISJOINT is a positive control.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.entities.master import SecurityMaster
from atlas.ingestion.sec_sync import SecIngestor
from atlas.market.bars import Bar, BarStore
from atlas.storage.db import Database
from atlas.storage.sources import SourceRegistry, ensure_default_sources
from atlas.terminal.api import create_app

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "debt"
AS_OF = "2024-06-01T23:59:59Z"
MODE = "public_available"
TICKER = {
    "googl": "GOOGL",
    "missing": "FIX01",
    "reported_total": "FIX02",
    "inclusive": "FIX03",
    "inclusive_plus_disjoint": "FIX04",
    "disjoint": "FIX05",
    "ambiguous_overlap": "FIX06",
    "ambiguous_short_term": "FIX07",
    "reported_zero": "FIX08",
    "inapplicable": "FIX09",
    "inapplicable_reported_total": "FIX10",
    "unit_mismatch": "FIX11",
    "conflict": "FIX12",
    "reported_zero_total": "FIX13",
    "debt_none": "FIX14",
}


def _expected(case: str) -> dict:
    return json.loads((FIXTURES / case / "expected.json").read_text())


def _seed_payload(
    tmp_path: Path,
    key: str,
    *,
    facts: dict,
    submissions: dict,
    expected: dict,
    ticker: str,
    price: Decimal = Decimal("10.00"),
    ts: str = "2024-02-16T20:00:00Z",
    observed: str = "2024-02-16T20:01:00Z",
) -> dict:
    cik = expected["cik"]
    db_path = tmp_path / f"{key}.db"
    db = Database(db_path)
    db.migrate()
    ensure_default_sources(db)
    report = SecIngestor(db).sync_payloads(
        cik,
        submissions_payload=submissions,
        companyfacts_payload=facts,
    )
    security_id = next(
        item["security_id"] for item in report.securities if item.get("ticker") == ticker
    )
    mic = next(item["mic"] for item in report.securities if item.get("ticker") == ticker)
    SourceRegistry(db).ensure_custom(
        "Deterministic synthetic test market seed",
        kind="synthetic",
        source_id="test-market-seed",
        notes="Synthetic deterministic price seed for ATL-WO-1 acceptance tests; not market data.",
    )
    BarStore(db).ingest([
        Bar(
            security_id=security_id,
            mic=mic,
            ts_utc=ts,
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("1000000"),
            currency="USD",
            source_id="test-market-seed",
            observed_at=observed,
        )
    ])
    db.close()
    return {
        "client": TestClient(create_app(db_path), raise_server_exceptions=False),
        "path": db_path,
        "issuer_id": report.issuer_id,
        "security_id": security_id,
        "as_of": expected["as_of"],
        "expected": expected,
        "case": key,
    }


def _seed(tmp_path: Path, case: str) -> dict:
    expected = _expected(case)
    if case == "googl":
        facts = json.loads(
            (ROOT / "fixtures" / "sec_googl" / "companyfacts_CIK0001652044.json").read_text()
        )
        submissions = json.loads(
            (ROOT / "fixtures" / "sec_googl" / "submissions_CIK0001652044.json").read_text()
        )
        # The archive lists four provisional cover-page tickers. Pin the GOOGL primary
        # security for the deterministic market seed without changing any facts.
        submissions = dict(submissions)
        submissions["tickers"] = ["GOOGL"]
        submissions["exchanges"] = ["Nasdaq"]
        return _seed_payload(
            tmp_path, case, facts=facts, submissions=submissions, expected=expected,
            ticker="GOOGL", price=Decimal("100.00"),
            ts="2021-02-04T20:00:00Z", observed="2021-02-04T20:01:00Z",
        )
    facts = json.loads((FIXTURES / case / "companyfacts.json").read_text())
    submissions = json.loads((FIXTURES / case / "submissions.json").read_text())
    return _seed_payload(
        tmp_path, case, facts=facts, submissions=submissions, expected=expected,
        ticker=TICKER[case],
    )


def _get_metrics(ctx: dict) -> dict:
    response = ctx["client"].get(
        f"/api/companies/{ctx['issuer_id']}/metrics",
        params={"as_of": ctx["as_of"], "mode": MODE},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _validation(ctx: dict) -> dict:
    response = ctx["client"].get(
        f"/api/research/validation/{ctx['issuer_id']}",
        params={"as_of": ctx["as_of"], "mode": MODE},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _is_typed(metrics: dict) -> bool:
    total = metrics.get("total_debt")
    return isinstance(total, dict) and "status" in total


def _assert_typed_metric(metric: dict, expected: dict, name: str, *, require_basis: bool = False) -> None:
    assert metric["status"] == expected["status"], name
    assert metric["reason_code"] == expected["reason_code"], name
    if expected["status"] == "missing":
        assert metric["value"] is None, name
        assert metric["unit"] is None, name
        assert metric["missing_inputs"], name
        assert all("key" in item and "reason_code" in item for item in metric["missing_inputs"]), name
    else:
        assert metric["value"] == pytest.approx(expected["value"], abs=1e-6), name
        assert metric["unit"] == expected["unit"], name
        assert metric["missing_inputs"] == [], name
        assert metric["evidence_ids"], name
    if expected.get("evidence_present"):
        assert metric["evidence_ids"], name
    else:
        assert metric["evidence_ids"] == [], name
    if require_basis:
        assert "basis" in metric, name
        assert metric["basis"] == expected.get("basis"), name
    elif "basis" in expected:
        assert metric.get("basis") == expected["basis"], name
    if expected["status"] == "derived":
        assert metric.get("inputs"), name
        assert metric.get("rule_version"), name


def _assert_case_metrics(ctx: dict, *, cases: tuple[str, ...] | None = None) -> dict:
    data = _get_metrics(ctx)
    expected = ctx["expected"]
    metrics = data["metrics"]
    for name in cases or (
        "long_term_debt", "short_term_debt", "reported_total_debt",
        "derived_total_debt", "total_debt",
    ):
        _assert_typed_metric(
            metrics[name], expected["metrics"][name], name,
            require_basis=name == "total_debt",
        )
    valuations = expected["valuations"]
    if valuations["ev"] is None:
        assert metrics["ev"]["status"] == "missing"
        assert metrics["ev"]["value"] is None and metrics["ev"]["unit"] is None
        assert metrics["ev"]["missing_inputs"]
        assert metrics["ev_revenue"]["status"] == "missing"
        assert metrics["ev_revenue"]["value"] is None
        assert metrics["ev_revenue"]["missing_inputs"][0]["key"] == "ev"
        assert metrics["ev_revenue"]["missing_inputs"][0]["reason_code"] == metrics["ev"]["reason_code"]
        assert "ev" in data["missing"] and "ev_revenue" in data["missing"]
        assert "total_debt" in data["missing"]
    else:
        assert metrics["ev"]["status"] == "derived"
        assert metrics["ev"]["value"] == pytest.approx(valuations["ev"], abs=1e-6)
        assert metrics["ev"]["reason_code"] is None
        assert metrics["ev"]["unit"] == "USD"
        assert metrics["ev"]["evidence_ids"]
        assert metrics["ev"]["inputs"]
        assert metrics["ev_revenue"]["status"] == "derived"
        assert metrics["ev_revenue"]["value"] == pytest.approx(valuations["ev_revenue"], abs=1e-6)
        assert metrics["ev_revenue"]["reason_code"] is None
        assert metrics["ev_revenue"]["evidence_ids"]
        assert metrics["ev_revenue"]["inputs"]
        assert "total_debt" not in data["missing"]
        assert "ev" not in data["missing"]
        assert "ev_revenue" not in data["missing"]
    return data


def _base_numeric(ctx: dict) -> tuple[dict, float | None, float | None, float | None]:
    data = _get_metrics(ctx)
    metrics = data["metrics"]
    total = metrics.get("total_debt")
    total_value = total.get("value") if isinstance(total, dict) else None
    ev = metrics.get("ev")
    ev_value = ev.get("value") if isinstance(ev, dict) else None
    ev_rev = metrics.get("ev_revenue")
    ev_rev_value = ev_rev.get("value") if isinstance(ev_rev, dict) else None
    return data, total_value, ev_value, ev_rev_value


# --------------------------------------------------------------------------- tests
def test_atl_wo_1_t_googl(tmp_path):
    ctx = _seed(tmp_path, "googl")
    expected = ctx["expected"]
    data, total_value, ev_value, ev_revenue = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        # Base revision 435d6ac: fails on the pinned wrong numeric results.
        assert data["metrics"]["market_cap"]["value"] == pytest.approx(67522200000.0)
        assert total_value == pytest.approx(16318000000.0)
        assert ev_value == pytest.approx(57375200000.0)
        pytest.fail("base defect: GOOGL inferred LongTermDebt inclusion and emitted EV from unsupported total debt")

    metrics = data["metrics"]
    assert metrics["market_cap"]["value"] == pytest.approx(67522200000.0)
    assert metrics["cash_and_equivalents"]["value"] == pytest.approx(26465000000.0)
    _assert_typed_metric(metrics["long_term_debt"], expected["metrics"]["long_term_debt"], "long_term_debt")
    _assert_typed_metric(metrics["short_term_debt"], expected["metrics"]["short_term_debt"], "short_term_debt")
    _assert_typed_metric(metrics["reported_total_debt"], expected["metrics"]["reported_total_debt"], "reported_total_debt")
    _assert_typed_metric(metrics["derived_total_debt"], expected["metrics"]["derived_total_debt"], "derived_total_debt")
    _assert_typed_metric(metrics["total_debt"], expected["metrics"]["total_debt"], "total_debt", require_basis=True)
    assert metrics["total_debt"]["value"] is None
    assert metrics["total_debt"]["reason_code"] == "ambiguous"
    assert metrics["total_debt"]["basis"] is None
    assert metrics["ev"]["status"] == "missing"
    assert metrics["ev"]["value"] is None
    assert metrics["ev"]["reason_code"] == "ambiguous"
    assert {"key": "total_debt", "reason_code": "ambiguous"} in metrics["ev"]["missing_inputs"]
    assert metrics["ev_revenue"]["status"] == "missing"
    assert metrics["ev_revenue"]["value"] is None
    assert metrics["ev_revenue"]["reason_code"] == "ambiguous"
    assert metrics["ev_revenue"]["missing_inputs"][0] == {"key": "ev", "reason_code": "ambiguous"}
    assert {"key": "total_debt", "reason_code": "ambiguous"} in metrics["ev_revenue"]["missing_inputs"]
    assert 57375200000.0 not in [metrics.get("ev", {}).get("value"), metrics.get("total_debt", {}).get("value")]
    assert "total_debt" in data["missing"] and "ev" in data["missing"] and "ev_revenue" in data["missing"]
    # Warm metric-store read returns the same typed payload.
    warm = _get_metrics(ctx)
    assert warm == data


def test_atl_wo_1_t_missing(tmp_path):
    ctx = _seed(tmp_path, "missing")
    data, total_value, ev_value, ev_revenue = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(300.0)
        assert ev_value == pytest.approx(1200.0)
        assert ev_revenue == pytest.approx(2.4)
        pytest.fail("base defect: absent short-term component was replaced by zero")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["short_term_debt"]["reason_code"] == "unavailable"
    assert metrics["derived_total_debt"]["reason_code"] == "incomplete"
    assert metrics["total_debt"]["reason_code"] == "incomplete"
    assert metrics["ev"]["reason_code"] == "incomplete"
    assert {"key": "total_debt", "reason_code": "incomplete"} in metrics["ev"]["missing_inputs"]
    assert metrics["ev_revenue"]["reason_code"] == "incomplete"
    assert {"key": "total_debt", "reason_code": "incomplete"} in metrics["ev_revenue"]["missing_inputs"]
    for key in ("total_debt", "ev", "ev_revenue"):
        assert metrics[key]["value"] is None


def test_atl_wo_1_t_reported_total(tmp_path):
    ctx = _seed(tmp_path, "reported_total")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(300.0)
        assert ev_value == pytest.approx(1200.0)
        pytest.fail("base defect: supported reported total 400 was ignored and absent component became zero")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["reported_total_debt"]["status"] == "reported"
    assert metrics["reported_total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["reported_total_debt"]["inputs"] == []
    assert metrics["derived_total_debt"]["status"] == "missing"
    assert metrics["derived_total_debt"]["reason_code"] == "incomplete"
    assert metrics["total_debt"]["status"] == "reported"
    assert metrics["total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["total_debt"]["basis"] == "reported"
    assert metrics["ev"]["value"] == pytest.approx(1300.0)
    assert metrics["ev_revenue"]["value"] == pytest.approx(2.6)
    assert metrics["reported_total_debt"]["support"]
    support = metrics["reported_total_debt"]["support"][0]
    assert support["taxonomy"] == "us-gaap"
    assert support["element"] == "DebtLongtermAndShorttermCombinedAmount"
    assert support["accession_number"] == "0000900002-24-000001"
    assert support["period_end"] == "2023-12-31"
    assert support["accounting_support"]


def test_atl_wo_1_t_inclusive(tmp_path):
    # Variant 1: inclusive aggregate with current maturities, no other debt.
    ctx = _seed(tmp_path, "inclusive")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(500.0)
        assert ev_value == pytest.approx(1400.0)
        pytest.fail("base defect: inclusive LongTermDebt 400 and its LongTermDebtCurrent 100 subset were added")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["reported_total_debt"]["status"] == "missing"
    assert metrics["derived_total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["derived_total_debt"]["status"] == "derived"
    assert any(item.get("role") == "excluded_included_subset" for item in metrics["derived_total_debt"]["inputs"])
    assert metrics["total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["total_debt"]["basis"] == "derived"
    assert metrics["ev"]["value"] == pytest.approx(1300.0)
    assert metrics["derived_total_debt"]["support"]
    ref = metrics["derived_total_debt"]["support"][0]
    assert ref["decision"] == "inclusive_of"
    assert ref["components"] == ["us-gaap:LongTermDebtCurrent"]
    assert ref["filing_document"]

    # Variant 2: inclusive aggregate plus supported disjoint commercial paper.
    ctx2 = _seed(tmp_path, "inclusive_plus_disjoint")
    data2, total_value2, ev_value2, _ = _base_numeric(ctx2)
    if not _is_typed(data2["metrics"]):
        assert total_value2 == pytest.approx(550.0)
        assert ev_value2 == pytest.approx(1450.0)
        pytest.fail("base defect: inclusive subset plus disjoint commercial paper double-counted")
    _assert_case_metrics(ctx2)
    assert data2["metrics"]["short_term_debt"]["value"] == pytest.approx(150.0)
    assert data2["metrics"]["derived_total_debt"]["value"] == pytest.approx(450.0)
    assert data2["metrics"]["total_debt"]["value"] == pytest.approx(450.0)
    assert data2["metrics"]["ev"]["value"] == pytest.approx(1350.0)
    assert data2["metrics"]["ev_revenue"]["value"] == pytest.approx(2.7)


def test_atl_wo_1_t_disjoint_positive_control(tmp_path):
    ctx = _seed(tmp_path, "disjoint")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        # Positive control: base may already produce the same correct numeric total.
        assert total_value == pytest.approx(400.0)
        assert ev_value == pytest.approx(1300.0)
        return
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["long_term_debt"]["status"] == "reported"
    assert metrics["short_term_debt"]["status"] == "reported"
    assert metrics["derived_total_debt"]["status"] == "derived"
    assert metrics["derived_total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["total_debt"]["basis"] == "derived"
    assert metrics["ev"]["value"] == pytest.approx(1300.0)
    assert len(metrics["derived_total_debt"]["inputs"]) == 2
    decisions = {item["decision"] for item in metrics["derived_total_debt"]["support"]}
    assert "disjoint_from" in decisions
    assert metrics["derived_total_debt"]["rule_version"] == "atlas.derived.total_debt.v2"
    assert metrics["derived_total_debt"]["evidence_ids"]


def test_atl_wo_1_t_ambiguous(tmp_path):
    ctx = _seed(tmp_path, "ambiguous_overlap")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(500.0)
        assert ev_value == pytest.approx(1400.0)
        pytest.fail("base defect: LongTermDebt and LongTermDebtCurrent were summed without support")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["derived_total_debt"]["reason_code"] == "ambiguous"
    assert metrics["total_debt"]["reason_code"] == "ambiguous"
    assert metrics["ev"]["reason_code"] == "ambiguous"
    assert metrics["ev_revenue"]["reason_code"] == "ambiguous"
    assert metrics["total_debt"]["value"] is None
    assert metrics["ev"]["value"] is None

    ctx2 = _seed(tmp_path, "ambiguous_short_term")
    data2, total_value2, ev_value2, _ = _base_numeric(ctx2)
    if not _is_typed(data2["metrics"]):
        assert total_value2 == pytest.approx(400.0)
        assert ev_value2 == pytest.approx(1300.0)
        pytest.fail("base defect: short-term tags were selected by priority (100) instead of ambiguous")
    _assert_case_metrics(ctx2)
    metrics2 = data2["metrics"]
    assert metrics2["short_term_debt"]["status"] == "missing"
    assert metrics2["short_term_debt"]["reason_code"] == "ambiguous"
    assert {"key": "short_term_debt", "reason_code": "ambiguous"} in metrics2["total_debt"]["missing_inputs"]
    assert metrics2["derived_total_debt"]["reason_code"] == "ambiguous"
    assert metrics2["total_debt"]["reason_code"] == "ambiguous"
    assert metrics2["ev"]["reason_code"] == "ambiguous"


def test_atl_wo_1_t_zero_reported_zero_contract_shape_exception(tmp_path):
    # T-ZERO is the single accepted contract-shape fail-then-pass exception: base gives
    # the same numeric total 300 because zero was reported, but has no typed state.
    ctx = _seed(tmp_path, "reported_zero")
    data, total_value, ev_value, ev_revenue = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(300.0)
        assert ev_value == pytest.approx(1200.0)
        assert ev_revenue == pytest.approx(2.4)
        pytest.fail("T-ZERO contract-shape exception: base lacks typed reported-zero state and basis separation")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    zero = metrics["short_term_debt"]
    assert zero["status"] == "reported"
    assert zero["value"] == pytest.approx(0.0)
    assert zero["value"] == 0.0 and type(zero["value"]) in (int, float)
    assert zero["unit"] == "USD"
    assert zero["reason_code"] is None
    assert zero["evidence_ids"]
    assert metrics["derived_total_debt"]["status"] == "derived"
    assert metrics["derived_total_debt"]["value"] == pytest.approx(300.0)
    assert metrics["total_debt"]["status"] == "derived"
    assert metrics["total_debt"]["value"] == pytest.approx(300.0)
    assert metrics["total_debt"]["basis"] == "derived"
    assert metrics["ev"]["value"] == pytest.approx(1200.0)
    assert metrics["ev_revenue"]["value"] == pytest.approx(2.4)
    assert "short_term_debt" not in data["missing"]


def test_atl_wo_1_t_inapplicable(tmp_path):
    ctx = _seed(tmp_path, "inapplicable")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(300.0)
        assert ev_value == pytest.approx(1200.0)
        pytest.fail("base defect: inapplicable short-term component was treated as zero")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["short_term_debt"]["status"] == "missing"
    assert metrics["short_term_debt"]["reason_code"] == "inapplicable"
    assert metrics["short_term_debt"]["value"] is None
    assert metrics["derived_total_debt"]["reason_code"] == "incomplete"
    assert metrics["total_debt"]["reason_code"] == "incomplete"
    assert metrics["ev"]["reason_code"] == "incomplete"
    assert metrics["short_term_debt"]["support"]

    # Variant with a valid reported total: total may use reported while derived stays missing.
    ctx2 = _seed(tmp_path, "inapplicable_reported_total")
    data2, total_value2, ev_value2, _ = _base_numeric(ctx2)
    if not _is_typed(data2["metrics"]):
        assert total_value2 == pytest.approx(300.0)
        assert ev_value2 == pytest.approx(1200.0)
        pytest.fail("base defect: ignored reported total and treated absent short-term component as zero")
    _assert_case_metrics(ctx2)
    metrics2 = data2["metrics"]
    assert metrics2["short_term_debt"]["reason_code"] == "inapplicable"
    assert metrics2["reported_total_debt"]["status"] == "reported"
    assert metrics2["reported_total_debt"]["value"] == pytest.approx(400.0)
    assert metrics2["derived_total_debt"]["status"] == "missing"
    assert metrics2["derived_total_debt"]["reason_code"] == "incomplete"
    assert metrics2["total_debt"]["status"] == "reported"
    assert metrics2["total_debt"]["value"] == pytest.approx(400.0)
    assert metrics2["total_debt"]["basis"] == "reported"
    assert metrics2["ev"]["value"] == pytest.approx(1300.0)


def test_atl_wo_1_t_unit_and_screener_catalog(tmp_path):
    ctx = _seed(tmp_path, "unit_mismatch")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(400.0)
        assert data["metrics"]["total_debt"]["unit"] == "USD"
        assert ev_value == pytest.approx(1300.0)
        pytest.fail("base defect: mixed USD/EUR debt was summed and labelled USD")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["derived_total_debt"]["reason_code"] == "unit_mismatch"
    assert metrics["derived_total_debt"]["value"] is None
    assert metrics["derived_total_debt"]["unit"] is None
    assert metrics["total_debt"]["reason_code"] == "unit_mismatch"
    assert metrics["total_debt"]["unit"] is None
    assert metrics["long_term_debt"]["unit"] == "USD"
    assert metrics["short_term_debt"]["unit"] == "EUR"
    assert metrics["ev"]["status"] == "missing"
    assert metrics["ev"]["reason_code"] == "unit_mismatch"
    assert metrics["ev"]["value"] is None and metrics["ev"]["unit"] is None

    catalog_response = ctx["client"].get("/api/screeners/metrics")
    assert catalog_response.status_code == 200, catalog_response.text
    catalog = {item["key"]: item for item in catalog_response.json()["items"]}
    for key in ("total_debt", "ev", "ev_revenue"):
        assert catalog[key]["unit"] != "USD"


def test_atl_wo_1_t_conflict(tmp_path):
    ctx = _seed(tmp_path, "conflict")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    if not _is_typed(data["metrics"]):
        assert total_value == pytest.approx(450.0)
        assert ev_value == pytest.approx(1350.0)
        pytest.fail("base defect: conflicting reported total 400 and derived total 450 collapsed into numeric 450")
    _assert_case_metrics(ctx)
    metrics = data["metrics"]
    assert metrics["reported_total_debt"]["status"] == "reported"
    assert metrics["reported_total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["derived_total_debt"]["status"] == "derived"
    assert metrics["derived_total_debt"]["value"] == pytest.approx(450.0)
    assert metrics["total_debt"]["status"] == "missing"
    assert metrics["total_debt"]["value"] is None
    assert metrics["total_debt"]["reason_code"] == "conflicting"
    assert metrics["total_debt"]["basis"] is None
    assert {"key": "reported_total_debt", "reason_code": "conflicting"} in metrics["total_debt"]["missing_inputs"]
    assert {"key": "derived_total_debt", "reason_code": "conflicting"} in metrics["total_debt"]["missing_inputs"]
    assert metrics["ev"]["reason_code"] == "conflicting"
    assert metrics["ev"]["value"] is None
    assert {"key": "total_debt", "reason_code": "conflicting"} in metrics["ev"]["missing_inputs"]


def test_atl_wo_1_t_ev_propagation(tmp_path):
    # Invalid total blocks EV and preserves the specific upstream reason.
    missing = _seed(tmp_path, "missing")
    data, total_value, ev_value, ev_revenue = _base_numeric(missing)
    if not _is_typed(data["metrics"]):
        assert ev_value == pytest.approx(1200.0)
        assert ev_revenue == pytest.approx(2.4)
        pytest.fail("base defect: EV used false total debt 300 from zero-substituted short-term component")
    data = _get_metrics(missing)
    metrics = data["metrics"]
    assert metrics["ev"]["value"] is None and metrics["ev"]["unit"] is None
    assert metrics["ev"]["reason_code"] == "incomplete"
    assert {"key": "total_debt", "reason_code": "incomplete"} in metrics["ev"]["missing_inputs"]
    assert metrics["ev_revenue"]["value"] is None and metrics["ev_revenue"]["unit"] is None
    assert metrics["ev_revenue"]["reason_code"] == "incomplete"
    assert metrics["ev_revenue"]["missing_inputs"][0] == {"key": "ev", "reason_code": "incomplete"}
    assert {"key": "total_debt", "reason_code": "incomplete"} in metrics["ev_revenue"]["missing_inputs"]
    for invalid_case in ("ambiguous_overlap", "ambiguous_short_term", "unit_mismatch", "conflict", "inapplicable", "debt_none"):
        ctx = _seed(tmp_path, invalid_case)
        data = _get_metrics(ctx)
        metrics = data["metrics"]
        total = metrics["total_debt"]
        assert total["status"] == "missing"
        assert metrics["ev"]["status"] == "missing"
        assert metrics["ev"]["value"] is None
        assert metrics["ev"]["reason_code"] == total["reason_code"]
        assert {"key": "total_debt", "reason_code": total["reason_code"]} in metrics["ev"]["missing_inputs"]
        assert metrics["ev_revenue"]["status"] == "missing"
        assert metrics["ev_revenue"]["reason_code"] == total["reason_code"]
        assert metrics["ev_revenue"]["missing_inputs"][0] == {"key": "ev", "reason_code": total["reason_code"]}

    # Valid reported basis arithmetic.
    reported = _seed(tmp_path, "reported_total")
    data = _get_metrics(reported)
    metrics = data["metrics"]
    assert metrics["ev"]["value"] == pytest.approx(1000.0 + 400.0 - 100.0)
    assert metrics["ev_revenue"]["value"] == pytest.approx(1300.0 / 500.0)
    assert {"key": "total_debt", "value": 400.0} in [
        {"key": item["key"], "value": item.get("value")} for item in metrics["ev"]["inputs"]
    ]

    # Valid derived basis arithmetic (inclusive plus disjoint = 450).
    derived = _seed(tmp_path, "inclusive_plus_disjoint")
    data = _get_metrics(derived)
    metrics = data["metrics"]
    assert metrics["total_debt"]["basis"] == "derived"
    assert metrics["ev"]["value"] == pytest.approx(1000.0 + 450.0 - 100.0)
    assert metrics["ev_revenue"]["value"] == pytest.approx(1350.0 / 500.0)

    # Valid reported zero total debt: EV equals market cap minus cash.
    zero_total = _seed(tmp_path, "reported_zero_total")
    data = _get_metrics(zero_total)
    metrics = data["metrics"]
    assert metrics["total_debt"]["status"] == "reported"
    assert metrics["total_debt"]["value"] == pytest.approx(0.0)
    assert metrics["total_debt"]["reason_code"] is None
    assert metrics["ev"]["value"] == pytest.approx(1000.0 - 100.0)
    assert metrics["ev_revenue"]["value"] == pytest.approx(900.0 / 500.0)


def test_atl_wo_1_t_validation(tmp_path):
    ctx = _seed(tmp_path, "missing")
    data, total_value, ev_value, _ = _base_numeric(ctx)
    validation = _validation(ctx)
    checks = validation["checks"]
    debt_checks = [c for c in checks if c["name"].lower().startswith("total debt")]
    ev_checks = [c for c in checks if c["name"].lower().startswith("ev =")]
    if not _is_typed(data["metrics"]):
        assert any(c["passed"] for c in debt_checks), "base should have a passed zero-substituted debt check"
        assert ev_value == pytest.approx(1200.0)
        pytest.fail("base defect: validation reported a passed total-debt check from zero substitution")
    assert debt_checks, "expected an explicit debt dependency check"
    assert ev_checks, "expected an explicit EV dependency check"
    for check in [*debt_checks, *ev_checks]:
        assert check["passed"] is False
        assert check.get("reason_code") in {
            "incomplete", "unavailable", "inapplicable", "ambiguous", "conflicting", "unit_mismatch",
        }
        assert check.get("missing_inputs")
    invalid_checks = {id(c) for c in [*debt_checks, *ev_checks]}
    assert validation["failed"] >= len(invalid_checks)


def test_atl_wo_1_t_cache(tmp_path):
    from atlas.terminal.metric_store import MODEL_VERSION

    assert MODEL_VERSION != "atlas.materialized_metrics.v2"
    ctx = _seed(tmp_path, "missing")
    first = _get_metrics(ctx)
    assert _is_typed(first["metrics"])
    assert first["metrics"]["total_debt"]["status"] == "missing"

    issuer_id = first["issuer"]["issuer_id"]
    db = Database(ctx["path"], create=False)
    # Store a poisoned snapshot under the old model version and the same key shape.
    stale_payload = json.dumps({
        "poison": "old-v2-snapshot",
        "metrics": {"total_debt": {"value": 300.0}, "ev": {"value": 1200.0}},
    })
    db.execute(
        "INSERT INTO metric_snapshot (issuer_id, as_of, mode, model_version, generation, period_end, "
        "payload_json, evidence_count, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(issuer_id, as_of, mode, model_version) DO UPDATE SET payload_json = excluded.payload_json",
        (
            issuer_id, ctx["as_of"], MODE, "atlas.materialized_metrics.v2", "old-generation",
            first.get("period_end"), stale_payload, 0, "2026-12-19T00:00:00Z", "2026-12-19T00:00:00Z",
        ),
    )
    db.close()

    second = _get_metrics(ctx)
    assert "poison" not in second
    assert second == first
    assert second["metrics"]["total_debt"]["status"] == "missing"
    assert second["metrics"]["total_debt"]["value"] is None
    assert second["metrics"]["total_debt"]["reason_code"] == "incomplete"


def test_atl_wo_1_t_valuation_defaults(tmp_path):
    ctx = _seed(tmp_path, "debt_none")
    metrics_data = _get_metrics(ctx)
    response = ctx["client"].get(
        f"/api/valuation/defaults/{ctx['issuer_id']}",
        params={"as_of": ctx["as_of"], "mode": MODE},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    defaults = payload["defaults"]
    if not _is_typed(metrics_data["metrics"]):
        assert "total_debt" not in metrics_data["metrics"]
        assert defaults["debt"] == 0.0
        pytest.fail("base defect: valuation defaults converted missing total_debt into numeric debt 0.0")

    assert "total_debt" in payload["metrics"]
    assert payload["metrics"]["total_debt"]["status"] == "missing"
    assert payload["metrics"]["total_debt"]["reason_code"] == "unavailable"
    assert defaults.get("debt") is None
    assert defaults.get("debt_missing", {}).get("reason_code") in {
        "unavailable", "incomplete", "inapplicable", "ambiguous", "conflicting", "unit_mismatch",
    }
    provenance = defaults.get("provenance", {}).get("total_debt") or {}
    assert provenance.get("status") == "missing"
    assert provenance.get("reason_code") == payload["metrics"]["total_debt"]["reason_code"]

    # DCF must refuse without an explicit caller debt assumption.
    refused = ctx["client"].post(
        "/api/valuation/dcf",
        json={
            "issuer": ctx["issuer_id"],
            "assumptions": {"revenue_growth": [0.05] * 5},
            "as_of": ctx["as_of"],
            "mode": MODE,
        },
    )
    assert refused.status_code == 422, refused.text
    error = refused.json()["error"]
    assert error["code"] == "missing_data"
    assert error["context"]["reason_code"] == "unavailable"
    assert error["context"]["missing_inputs"]

    # Debt alone is not enough: this fixture reports no operating income or capital expenditure,
    # and Atlas no longer fills those in with 15% and 5% of revenue.
    still_refused = ctx["client"].post(
        "/api/valuation/dcf",
        json={
            "issuer": ctx["issuer_id"],
            "assumptions": {"revenue_growth": [0.05] * 5, "debt": 0.0},
            "as_of": ctx["as_of"],
            "mode": MODE,
        },
    )
    assert still_refused.status_code == 422, still_refused.text
    assert {i["input"] for i in still_refused.json()["error"]["context"]["missing_inputs"]} == {
        "operating_margin", "capex_pct_revenue",
    }

    # Explicit caller assumptions let the DCF proceed.
    accepted = ctx["client"].post(
        "/api/valuation/dcf",
        json={
            "issuer": ctx["issuer_id"],
            "assumptions": {
                "revenue_growth": [0.05] * 5, "debt": 0.0,
                "operating_margin": 0.15, "capex_pct_revenue": 0.05,
            },
            "as_of": ctx["as_of"],
            "mode": MODE,
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["assumptions"]["debt"] == 0.0


# --------------------------------------------------- review regression cases
def _modified_case(tmp_path: Path, base_case: str, key: str, mutate) -> dict:
    facts = json.loads((FIXTURES / base_case / "companyfacts.json").read_text())
    submissions = json.loads((FIXTURES / base_case / "submissions.json").read_text())
    expected = _expected(base_case)
    mutate(facts)
    return _seed_payload(
        tmp_path, key, facts=facts, submissions=submissions, expected=expected,
        ticker=TICKER[base_case],
    )


def _set_fact_unit(facts: dict, element: str, new_unit: str) -> None:
    element_facts = facts["facts"]["us-gaap"][element]
    units = element_facts["units"]
    old_unit = next(unit for unit in units if unit != new_unit)
    element_facts["units"] = {new_unit: units[old_unit]}


def _apply_mixed_currency_short_term(facts: dict) -> None:
    _set_fact_unit(facts, "LongTermDebtCurrent", "EUR")
    accession = "0000900007-24-000001"
    support = []
    for element, component in (
        ("CommercialPaper", "us-gaap:LongTermDebtCurrent"),
        ("LongTermDebtCurrent", "us-gaap:CommercialPaper"),
    ):
        support.append({
            "accession": accession,
            "accounting_support": "Fixture filing presentation declares the two short-term tags disjoint.",
            "components": [component],
            "decision": "disjoint_from",
            "element": element,
            "fixture_document": "debt/ambiguous_short_term/companyfacts.json",
            "period_end": "2023-12-31",
            "taxonomy": "us-gaap",
        })
    facts["_atlas_debt_support"] = support


def _apply_scale_mismatch(facts: dict) -> None:
    _set_fact_unit(facts, "LongTermDebtCurrent", "USD millions")


def _apply_reported_total_scale_mismatch(facts: dict) -> None:
    _set_fact_unit(facts, "DebtLongtermAndShorttermCombinedAmount", "USD millions")


_UNIT_REFUSAL_KEYS = ("derived_total_debt", "total_debt", "ev", "ev_revenue")
_SUMMARY_KEYS = ("short_term_debt", *_UNIT_REFUSAL_KEYS)


def _metric_summary(metrics: dict) -> dict:
    return {
        key: {
            "status": metrics[key].get("status"),
            "value": metrics[key].get("value"),
            "unit": metrics[key].get("unit"),
            "reason_code": metrics[key].get("reason_code"),
            "missing_inputs": metrics[key].get("missing_inputs"),
        }
        for key in _SUMMARY_KEYS
    }


def _assert_unit_mismatch_refusal(
    metrics: dict, keys: tuple[str, ...] = _UNIT_REFUSAL_KEYS
) -> None:
    for key in keys:
        metric = metrics[key]
        assert metric["status"] == "missing", key
        assert metric["value"] is None, key
        assert metric["unit"] is None, key
        assert metric["reason_code"] == "unit_mismatch", key
        assert metric["missing_inputs"], key


def _probe_mixed_currency_short_term(tmp_dir: str) -> dict:
    ctx = _modified_case(
        Path(tmp_dir), "ambiguous_short_term", "mixed_currency_probe",
        _apply_mixed_currency_short_term,
    )
    return _metric_summary(_get_metrics(ctx)["metrics"])


def test_atl_wo_1_same_category_mixed_currency_is_deterministic_unit_mismatch(tmp_path):
    ctx = _modified_case(
        tmp_path, "ambiguous_short_term", "mixed_currency",
        _apply_mixed_currency_short_term,
    )
    metrics = _get_metrics(ctx)["metrics"]
    assert metrics["long_term_debt"]["status"] == "reported"
    assert metrics["long_term_debt"]["unit"] == "USD"
    _assert_unit_mismatch_refusal(metrics, keys=_SUMMARY_KEYS)
    assert all(metrics[key]["value"] is None for key in _SUMMARY_KEYS)

    summaries = []
    for seed in ("0", "1", "2", "3"):
        seed_dir = tmp_path / f"seed_{seed}"
        seed_dir.mkdir()
        env = os.environ.copy()
        env["PYTHONHASHSEED"] = seed
        env["PYTHONPATH"] = os.pathsep.join(
            filter(None, [str(ROOT / "src"), env.get("PYTHONPATH")])
        )
        script = (
            "import json, sys; "
            f"sys.path.insert(0, {str(ROOT / 'tests')!r}); "
            "import test_atl_wo_1_debt as t; "
            f"print(json.dumps(t._probe_mixed_currency_short_term({str(seed_dir)!r}), "
            "sort_keys=True))"
        )
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=ROOT, env=env,
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
        summaries.append(json.loads(result.stdout.strip().splitlines()[-1]))
    assert all(summary == summaries[0] for summary in summaries[1:])
    for summary in summaries:
        for key in _SUMMARY_KEYS:
            assert summary[key]["status"] == "missing", (key, summary)
            assert summary[key]["value"] is None, (key, summary)
            assert summary[key]["reason_code"] == "unit_mismatch", (key, summary)


def test_atl_wo_1_scale_mismatched_units_are_not_summed(tmp_path):
    ctx = _modified_case(tmp_path, "disjoint", "scale_mismatch", _apply_scale_mismatch)
    metrics = _get_metrics(ctx)["metrics"]
    assert metrics["long_term_debt"]["status"] == "reported"
    assert metrics["long_term_debt"]["value"] == pytest.approx(300.0)
    assert metrics["long_term_debt"]["unit"] == "USD"
    assert metrics["short_term_debt"]["status"] == "reported"
    assert metrics["short_term_debt"]["value"] == pytest.approx(100.0)
    assert metrics["short_term_debt"]["unit"] == "USD millions"
    _assert_unit_mismatch_refusal(metrics)
    assert all(metrics[key]["value"] is None for key in _UNIT_REFUSAL_KEYS)


def test_atl_wo_1_ev_refuses_scale_mismatched_reported_total(tmp_path):
    ctx = _modified_case(
        tmp_path, "reported_total", "ev_scale_mismatch",
        _apply_reported_total_scale_mismatch,
    )
    metrics = _get_metrics(ctx)["metrics"]
    assert metrics["total_debt"]["status"] == "reported"
    assert metrics["total_debt"]["value"] == pytest.approx(400.0)
    assert metrics["total_debt"]["unit"] == "USD millions"
    _assert_unit_mismatch_refusal(metrics, keys=("ev", "ev_revenue"))
    assert metrics["ev"]["value"] is None
    assert metrics["ev_revenue"]["value"] is None
