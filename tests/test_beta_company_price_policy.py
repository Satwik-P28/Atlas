"""ATLAS-COMMUNITY-BETA-001: one price policy for company market metrics.

A synthetic quote from a demonstration fixture must never be combined with a later
fiscal period of a real issuer. The synthetic demonstration issuer may still show its
own synthetic price.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from atlas.core.temporal import ReportingPeriod, availability_from_instant
from atlas.entities.master import SecurityMaster
from atlas.evidence.kernel import EvidenceKernel
from atlas.evidence.model import EvidenceRecord
from atlas.market.bars import Bar, BarStore
from atlas.storage.db import Database
from atlas.storage.sources import ensure_default_sources
from atlas.terminal import metric_store, read_models

PRICE_DAY = "2020-09-02"


def _fact(kernel: EvidenceKernel, issuer_id: str, concept: str, value: str, *, end: date,
          start: date | None, unit: str = "USD", available: str) -> None:
    record = EvidenceRecord.build(
        entity_id=issuer_id,
        entity_kind="issuer",
        concept=concept,
        source_id="sec-edgar",
        unit=unit,
        availability=availability_from_instant(available, "test.acceptance"),
        period=ReportingPeriod(end=end, start=start, fiscal_year=end.year, fiscal_period="FY"),
        value=Decimal(value),
        accession_number="0000320193-25-000123",
        form_type="10-K",
        filed_date=available[:10],
        observed_at=available,
        quality="verified",
        verification="source_primary",
        source_dataset="sec_companyfacts",
        taxonomy="us-gaap",
        source_concept=f"us-gaap:{concept}",
    )
    kernel.ingest(record)


def _seed(tmp_path, *, legal_name: str, cik: str, source_kind: str = "synthetic"):
    db = Database(tmp_path / f"{cik}.db")
    db.migrate()
    ensure_default_sources(db)
    master = SecurityMaster(db)
    issuer = master.register_issuer(
        legal_name=legal_name, cik=cik, entity_type="corporation",
        fiscal_year_end="0927", source_id="sec-edgar",
    )
    master.ensure_venue("XNAS", "Nasdaq Global Select Market", country="US")
    security = master.ensure_security(issuer, class_designation="common stock", currency="USD")
    listing = master.ensure_listing(security, "XNAS", valid_from="1980-12-12", is_primary=True)
    master.assign_ticker(
        listing, "TST", valid_from="2024-01-01", confidence=1.0,
        status="confirmed", source_id="sec-edgar",
    )

    kernel = EvidenceKernel(db)
    _fact(kernel, issuer, "revenue", "391035000000",
          end=date(2025, 9, 27), start=date(2024, 9, 28), available="2025-11-01T16:05:00Z")
    _fact(kernel, issuer, "net_income", "93736000000",
          end=date(2025, 9, 27), start=date(2024, 9, 28), available="2025-11-01T16:05:00Z")
    _fact(kernel, issuer, "shares_outstanding", "14773260000",
          end=date(2025, 9, 27), start=None, unit="shares",
          available="2025-11-01T16:05:00Z")

    source_id = (
        "synthetic-demo" if source_kind == "synthetic" else "Provider A"
    )
    if source_kind == "synthetic":
        db.execute(
            "INSERT OR IGNORE INTO source (source_id, name, kind, redistribution, created_at) "
            "VALUES (?,?,?,?,datetime('now'))",
            (source_id, "Atlas synthetic demonstration series", "synthetic", "project_authored"),
        )
    BarStore(db).ingest([
        Bar(
            security_id=security,
            mic="XNAS",
            ts_utc=f"{PRICE_DAY}T20:00:00Z",
            open=Decimal("100"), high=Decimal("100"), low=Decimal("100"),
            close=Decimal("100"), volume=Decimal("1000000"),
            currency="USD", source_id=source_id,
            observed_at=f"{PRICE_DAY}T21:00:00Z",
        )
    ])
    return db, issuer


def test_real_issuer_with_stale_synthetic_price_excludes_market_metrics(tmp_path):
    db, issuer = _seed(
        tmp_path, legal_name="Apple Inc.", cik="0000320193",
    )
    try:
        payload = read_models.issuer_metrics(db, issuer)
        metrics = payload["metrics"]
        assert payload["period_end"] == "2025-09-27"
        assert payload["price_policy"]["status"] == "excluded"
        assert payload["price_policy"]["reason"] == "synthetic_price_stale"
        assert payload["price_policy"]["price_as_of"] == PRICE_DAY
        assert payload["price_policy"]["period_end"] == "2025-09-27"
        assert payload["price_policy"]["gap_days"] > 90

        market_cap = metrics["market_cap"]
        assert market_cap["status"] == "missing"
        assert market_cap["value"] is None
        assert market_cap["reason_code"] == "inapplicable"
        assert {"key": "price", "reason_code": "inapplicable"} in market_cap["missing_inputs"]
        assert "synthetic price" in market_cap["note"]
        assert "does not apply" in market_cap["note"]

        pe = metrics["pe"]
        assert pe["status"] == "missing"
        assert pe["value"] is None
        assert {"key": "market_cap", "reason_code": "inapplicable"} in pe["missing_inputs"]
        assert "synthetic price" in pe["note"]

        assert "market_cap" in payload["missing"]
        assert "pe" in payload["missing"]
        assert any("synthetic price" in note for note in payload["notes"])
    finally:
        db.close()


def test_synthetic_demo_issuer_may_use_its_own_synthetic_price(tmp_path):
    db, issuer = _seed(
        tmp_path,
        legal_name="Atlas Demonstration Industries, Inc. (synthetic)",
        cik="0001900003",
    )
    try:
        payload = read_models.issuer_metrics(db, issuer)
        metrics = payload["metrics"]
        assert payload["price_policy"]["status"] == "included"
        assert payload["price_policy"]["reason"] is None

        market_cap = metrics["market_cap"]
        assert market_cap["status"] == "derived"
        assert market_cap["value"] == pytest.approx(100.0 * 14773260000.0)
        assert market_cap["price_as_of"] == PRICE_DAY

        pe = metrics["pe"]
        assert pe["status"] == "derived"
        assert pe["value"] is not None
        assert "market_cap" not in payload["missing"]
        assert "pe" not in payload["missing"]
    finally:
        db.close()


def test_price_policy_revision_invalidates_pre_policy_cached_snapshot(tmp_path):
    import json

    revision = metric_store.PRICE_POLICY_REVISION
    assert isinstance(revision, str) and revision
    assert metric_store.MODEL_VERSION == "atlas.materialized_metrics.v4"

    db, issuer = _seed(
        tmp_path, legal_name="Apple Inc.", cik="0000320193",
    )
    try:
        # Simulate an existing 0.3.0b1 database: a v4 snapshot written before the price
        # policy, under a generation token that has no price-policy revision.
        fresh = metric_store.get_issuer_metrics(db, issuer)
        row = db.query_one(
            "SELECT generation, payload_json FROM metric_snapshot WHERE issuer_id = ? "
            "AND model_version = ?",
            (issuer, metric_store.MODEL_VERSION),
        )
        assert row is not None
        assert revision in row["generation"], row
        old_generation = row["generation"].replace(f"|{revision}", "")
        assert old_generation != row["generation"]
        stale_payload = {
            "schema": fresh["schema"],
            "period_end": fresh["period_end"],
            "metrics": {
                "market_cap": {
                    "key": "market_cap", "value": 1477326000000.0,
                    "status": "derived",
                },
                "pe": {
                    "key": "pe", "value": 15.760497567636767,
                    "status": "derived",
                },
            },
            "missing": [],
            "price_as_of": PRICE_DAY,
            "price_source": "synthetic",
            "unit_scale_semantics_revision": metric_store.UNIT_SCALE_SEMANTICS_REVISION,
        }
        db.execute(
            "UPDATE metric_snapshot SET generation = ?, payload_json = ? "
            "WHERE issuer_id = ? AND model_version = ?",
            (old_generation, json.dumps(stale_payload, sort_keys=True),
             issuer, metric_store.MODEL_VERSION),
        )

        warm = metric_store.get_issuer_metrics(db, issuer)
        assert warm["price_policy"]["status"] == "excluded"
        assert warm["price_policy"]["reason"] == "synthetic_price_stale"
        assert warm["metrics"]["market_cap"]["value"] is None
        assert warm["metrics"]["market_cap"]["status"] == "missing"
        assert warm["metrics"]["pe"]["value"] is None
        assert warm["metrics"]["pe"]["status"] == "missing"

        stored = db.query_one(
            "SELECT generation, payload_json FROM metric_snapshot WHERE issuer_id = ? "
            "AND model_version = ?",
            (issuer, metric_store.MODEL_VERSION),
        )
        assert stored is not None
        assert revision in stored["generation"], stored
        assert json.loads(stored["payload_json"])["price_policy"]["status"] == "excluded"
    finally:
        db.close()
