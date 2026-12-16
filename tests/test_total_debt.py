"""ATL-FIX-003 regressions: evidence-covered total debt and downstream EV."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.cli import main as cli_main
from atlas.core.debt import DEBT_SCOPE, resolve_total_debt
from atlas.core.errors import MissingDataError
from atlas.core.temporal import ReportingPeriod, availability_from_instant
from atlas.entities.master import SecurityMaster
from atlas.evidence.kernel import EvidenceKernel
from atlas.evidence.model import EvidenceRecord
from atlas.fec.valuation import defaults_from_metrics
from atlas.ingestion.sec_sync import (
    SecIngestor,
    load_fixture_payloads,
    register_fixture_documents,
)
from atlas.market.bars import Bar, BarStore
from atlas.mcp.server import AtlasMCPServer, MCPServerConfig
from atlas.research.certificate import fingerprint
from atlas.research.certificate_verify import verify_payload
from atlas.research.debt_certificate import build_debt_certificate
from atlas.research.equity import EquityResearchService
from atlas.storage.db import Database
from atlas.storage.sources import SourceRegistry, ensure_default_sources
from atlas.terminal.api import create_app
from atlas.terminal.metric_store import get_issuer_metrics

ROOT = Path(__file__).resolve().parents[1]
GOOGL_CIK = "0001652044"
GOOGL_ISSUER = "ISS-CIK0001652044"
GOOGL_CUTOFF = "2021-06-30T00:00:00Z"
GOOGL_PERIOD = "2020-12-31"


def _fact(
    concept: str,
    value: str,
    *,
    period_end: str = "2020-12-31",
    unit: str = "USD",
    accession: str = "ACC-2020",
    evidence_id: str | None = None,
    source_concept: str | None = None,
    availability: str = "2021-02-03T16:00:00Z",
) -> dict:
    return {
        "concept": concept,
        "source_concept": source_concept or f"us-gaap:{concept}",
        "value": value,
        "unit": unit,
        "period_end": period_end,
        "period_start": None,
        "fiscal_year": int(period_end[:4]),
        "fiscal_period": "FY",
        "evidence_id": evidence_id or f"EV-{concept}-{period_end}",
        "accession_number": accession,
        "form_type": "10-K",
        "availability_time": availability,
        "availability_precision": "exact",
        "quality": "verified",
        "quality_flags": [],
    }


def _components(resolution: dict) -> list[tuple[str, str, str]]:
    return [
        (component["concept"], component["source_concept"], component["value_exact"])
        for component in resolution["components"]
    ]


def test_reported_total_that_already_includes_current_maturities_is_not_double_counted() -> None:
    facts = [
        _fact("long_term_debt_total", "15319000000", source_concept="us-gaap:LongTermDebt"),
        _fact(
            "long_term_debt_current",
            "999000000",
            source_concept="us-gaap:LongTermDebtCurrent",
        ),
        _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
    ]
    resolution = resolve_total_debt(facts)
    assert resolution["status"] == "resolved"
    assert resolution["value_exact"] == "15319000000"
    assert resolution["value"] == 15319000000.0
    assert resolution["value"] != 16318000000.0
    assert [item["concept"] for item in resolution["components"]] == [
        "long_term_debt_total",
        "commercial_paper",
    ]
    excluded = {item["concept"]: item for item in resolution["excluded"]}
    assert "long_term_debt_current" in excluded
    assert excluded["long_term_debt_current"]["value_exact"] == "999000000"
    assert excluded["long_term_debt_current"]["reason_code"] == (
        "already_included_in_reported_long_term_debt"
    )
    # The reported total already includes current maturities; adding them again is the defect.
    assert all(item["concept"] != "long_term_debt_current" for item in resolution["components"])


def test_separate_non_overlapping_current_and_noncurrent_components_are_aggregated() -> None:
    facts = [
        _fact("long_term_debt", "100000000", source_concept="us-gaap:LongTermDebtNoncurrent"),
        _fact(
            "long_term_debt_current",
            "20000000",
            source_concept="us-gaap:LongTermDebtCurrent",
        ),
        _fact("short_term_borrowings", "5000000", source_concept="us-gaap:ShortTermBorrowings"),
    ]
    resolution = resolve_total_debt(facts)
    assert resolution["status"] == "resolved"
    assert resolution["value_exact"] == "125000000"
    assert _components(resolution) == [
        ("long_term_debt", "us-gaap:LongTermDebtNoncurrent", "100000000"),
        ("long_term_debt_current", "us-gaap:LongTermDebtCurrent", "20000000"),
        ("short_term_borrowings", "us-gaap:ShortTermBorrowings", "5000000"),
    ]
    assert all(
        item.get("reason_code") != "already_included_in_reported_long_term_debt"
        for item in resolution["excluded"]
    )


def test_independently_reported_short_term_borrowings_are_included_once() -> None:
    facts = [
        _fact("long_term_debt_total", "100000000", source_concept="us-gaap:LongTermDebt"),
        _fact("short_term_borrowings", "30000000", source_concept="us-gaap:ShortTermBorrowings"),
    ]
    resolution = resolve_total_debt(facts)
    assert resolution["status"] == "resolved"
    assert resolution["value_exact"] == "130000000"
    assert _components(resolution) == [
        ("long_term_debt_total", "us-gaap:LongTermDebt", "100000000"),
        ("short_term_borrowings", "us-gaap:ShortTermBorrowings", "30000000"),
    ]
    assert resolution["evidence_ids"] == [
        "EV-long_term_debt_total-2020-12-31",
        "EV-short_term_borrowings-2020-12-31",
    ]

    overlapping = resolve_total_debt(
        facts
        + [
            _fact(
                "commercial_paper",
                "5000000",
                source_concept="us-gaap:CommercialPaper",
            )
        ]
    )
    assert overlapping["status"] == "refused"
    assert overlapping["refusal"]["code"] == "definitional_ambiguity"
    assert overlapping["value"] is None


def test_missing_component_is_refused_while_explicitly_reported_zero_is_accepted() -> None:
    missing = resolve_total_debt(
        [_fact("long_term_debt_total", "100000000", source_concept="us-gaap:LongTermDebt")]
    )
    assert missing["status"] == "refused"
    assert missing["refusal"]["code"] == "missing_input"
    assert missing["refusal"]["context"]["missing_role"] == "short_term_borrowings"
    assert missing["value"] is None

    explicit_zero = resolve_total_debt(
        [
            _fact("long_term_debt_total", "100000000", source_concept="us-gaap:LongTermDebt"),
            _fact(
                "commercial_paper",
                "0",
                source_concept="us-gaap:CommercialPaper",
                evidence_id="EV-CP-ZERO",
            ),
        ]
    )
    assert explicit_zero["status"] == "resolved"
    assert explicit_zero["value_exact"] == "100000000"
    assert [c["evidence_id"] for c in explicit_zero["components"]] == [
        "EV-long_term_debt_total-2020-12-31",
        "EV-CP-ZERO",
    ]
    assert explicit_zero["components"][1]["value_exact"] == "0"

    # Downstream valuation refuses instead of reading a missing debt component as zero.
    with pytest.raises(MissingDataError) as caught:
        defaults_from_metrics(
            {
                "metrics": {
                    "revenue": {"value": 500.0},
                    "cash_and_equivalents": {"value": 50.0},
                    "shares_outstanding": {"value": 10.0},
                },
                "debt": missing,
            }
        )
    assert caught.value.code == "missing_input"
    assert caught.value.context["refusal_code"] == "missing_input"


def test_ambiguous_lease_liability_coverage_is_refused_or_excluded_by_policy() -> None:
    policies = resolve_total_debt(
        [
            _fact("long_term_debt_total", "100", source_concept="us-gaap:LongTermDebt"),
            _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
        ]
    )["aggregation"]["policies"]
    assert {
        "short_term_borrowings",
        "current_maturities",
        "long_term_borrowings",
        "lease_liabilities",
    } <= set(policies)

    ambiguous = resolve_total_debt(
        [
            _fact(
                "debt_including_capital_leases",
                "100000000",
                source_concept="us-gaap:LongTermDebtAndCapitalLeaseObligations",
            ),
            _fact(
                "finance_lease_liability",
                "10000000",
                source_concept="us-gaap:FinanceLeaseLiability",
            ),
        ]
    )
    assert ambiguous["status"] == "refused"
    assert ambiguous["refusal"]["code"] == "definitional_ambiguity"
    assert "lease" in ambiguous["refusal"]["reason"].lower()

    lease_only = resolve_total_debt(
        [
            _fact(
                "operating_lease_liability",
                "50000000",
                source_concept="us-gaap:OperatingLeaseLiability",
            )
        ]
    )
    assert lease_only["status"] == "refused"
    assert lease_only["refusal"]["code"] == "definitional_ambiguity"

    # Lease liabilities are excluded by explicit policy when borrowings themselves resolve.
    resolved = resolve_total_debt(
        [
            _fact("long_term_debt_total", "100000000", source_concept="us-gaap:LongTermDebt"),
            _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
            _fact(
                "finance_lease_liability",
                "10000000",
                source_concept="us-gaap:FinanceLeaseLiability",
            ),
            _fact(
                "operating_lease_liability",
                "50000000",
                source_concept="us-gaap:OperatingLeaseLiability",
            ),
        ]
    )
    assert resolved["status"] == "resolved"
    assert resolved["value_exact"] == "100000000"
    lease_excluded = {
        item["concept"]: item for item in resolved["excluded"] if "lease" in item["concept"]
    }
    assert lease_excluded["finance_lease_liability"]["reason_code"] == (
        "lease_liabilities_excluded_from_total_debt_scope"
    )
    assert lease_excluded["operating_lease_liability"]["included"] is False


def test_multiple_filing_vintages_select_latest_complete_accession() -> None:
    def vintage(
        accession: str,
        availability: str,
        long_term_total: str,
        commercial_paper: str,
        *,
        form_type: str = "10-Q",
    ) -> list[dict]:
        facts = [
            _fact(
                "long_term_debt_total",
                long_term_total,
                period_end="2024-09-28",
                accession=accession,
                availability=availability,
                source_concept="us-gaap:LongTermDebt",
            ),
            _fact(
                "commercial_paper",
                commercial_paper,
                period_end="2024-09-28",
                accession=accession,
                availability=availability,
                source_concept="us-gaap:CommercialPaper",
            ),
            _fact(
                "long_term_debt",
                "85750000000",
                period_end="2024-09-28",
                accession=accession,
                availability=availability,
                source_concept="us-gaap:LongTermDebtNoncurrent",
            ),
            _fact(
                "long_term_debt_current",
                "10912000000",
                period_end="2024-09-28",
                accession=accession,
                availability=availability,
                source_concept="us-gaap:LongTermDebtCurrent",
            ),
        ]
        for fact in facts:
            fact["form_type"] = form_type
        return facts

    facts = (
        vintage(
            "0000320193-24-000123",
            "2024-11-01T10:01:36Z",
            "96662000000",
            "9967000000",
            form_type="10-K",
        )
        + vintage(
            "0000320193-25-000008",
            "2025-01-31T11:01:27Z",
            "96700000000",
            "9967000000",
        )
        + vintage(
            "0000320193-25-000057",
            "2025-05-02T10:00:46Z",
            "96700000000",
            "9967000000",
        )
        # A later accession with only one component must not displace a complete vintage.
        + [
            _fact(
                "long_term_debt_total",
                "96700000000",
                period_end="2024-09-28",
                accession="0000320193-25-000073",
                availability="2025-08-01T10:00:42Z",
                source_concept="us-gaap:LongTermDebt",
            )
        ]
    )
    # The latest complete vintage contains a 38,000,000 aggregate/split contradiction.
    # An older consistent vintage must not silently supersede it.
    resolution = resolve_total_debt(facts, period_end="2024-09-28")
    assert resolution["status"] == "refused"
    assert resolution["value"] is None
    assert resolution["refusal"]["code"] == "incompatible_operands"
    contradiction = resolution["contradictions"][0]
    assert contradiction["kind"] == "aggregate_component_mismatch"
    assert contradiction["aggregate"]["value_exact"] == "96700000000"
    assert contradiction["component_total"] == "96662000000"
    assert contradiction["difference"] == "38000000"
    assert resolution["refusal"]["context"]["selected_vintage"]["accession_number"] == (
        "0000320193-25-000057"
    )
    assert resolution["refusal"]["context"]["contradiction"] == contradiction

    # Explicitly selecting the older consistent vintage resolves its own facts.
    historical = resolve_total_debt(
        facts,
        period_end="2024-09-28",
        accession="0000320193-24-000123",
    )
    assert historical["status"] == "resolved"
    assert historical["value_exact"] == "106629000000"
    assert _components(historical) == [
        ("long_term_debt_total", "us-gaap:LongTermDebt", "96662000000"),
        ("commercial_paper", "us-gaap:CommercialPaper", "9967000000"),
    ]
    assert {item["accession_number"] for item in historical["components"]} == {
        "0000320193-24-000123"
    }

    # A historical query cutoff before the conflicting filings sees only the consistent vintage.
    as_of_before_conflict = [
        fact
        for fact in facts
        if str(fact.get("availability_time") or "") <= "2024-12-01T00:00:00Z"
    ]
    historical_cutoff = resolve_total_debt(as_of_before_conflict, period_end="2024-09-28")
    assert historical_cutoff["status"] == "resolved"
    assert historical_cutoff["value_exact"] == "106629000000"
    assert {item["accession_number"] for item in historical_cutoff["components"]} == {
        "0000320193-24-000123"
    }

    # A genuinely consistent newer vintage does resolve, with its own provenance.
    consistent_facts = facts + vintage(
        "0000320193-25-000079",
        "2025-10-31T10:01:26Z",
        "96662000000",
        "9967000000",
        form_type="10-K",
    )
    consistent = resolve_total_debt(consistent_facts, period_end="2024-09-28")
    assert consistent["status"] == "resolved"
    assert consistent["value_exact"] == "106629000000"
    assert _components(consistent) == [
        ("long_term_debt_total", "us-gaap:LongTermDebt", "96662000000"),
        ("commercial_paper", "us-gaap:CommercialPaper", "9967000000"),
    ]
    assert {item["accession_number"] for item in consistent["components"]} == {
        "0000320193-25-000079"
    }

    incomplete = resolve_total_debt(
        [
            _fact(
                "long_term_debt_total",
                "100000000",
                period_end="2024-09-28",
                accession="ACC-A",
                source_concept="us-gaap:LongTermDebt",
            ),
            _fact(
                "commercial_paper",
                "10000000",
                period_end="2024-09-28",
                accession="ACC-B",
                source_concept="us-gaap:CommercialPaper",
            ),
        ],
        period_end="2024-09-28",
    )
    assert incomplete["status"] == "refused"
    assert incomplete["refusal"]["code"] == "incompatible_operands"


def test_conflicting_aggregate_and_complete_split_are_refused_with_contradiction() -> None:
    facts = [
        _fact("long_term_debt_total", "100", source_concept="us-gaap:LongTermDebt"),
        _fact("long_term_debt", "80", source_concept="us-gaap:LongTermDebtNoncurrent"),
        _fact(
            "long_term_debt_current",
            "30",
            source_concept="us-gaap:LongTermDebtCurrent",
        ),
        _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
    ]
    resolution = resolve_total_debt(facts)
    assert resolution["status"] == "refused"
    assert resolution["value"] is None
    assert resolution["value_exact"] is None
    assert resolution["refusal"]["code"] == "incompatible_operands"
    contradiction = resolution["contradictions"][0]
    assert contradiction["kind"] == "aggregate_component_mismatch"
    assert contradiction["aggregate"]["value_exact"] == "100"
    assert contradiction["component_total"] == "110"
    assert contradiction["difference"] == "-10"
    assert contradiction["tolerance"] == {
        "basis": "exact_normalized_decimal",
        "applied": False,
        "note": "No rounding tolerance is applied without documented source precision.",
    }
    assert resolution["refusal"]["context"]["contradiction"] == contradiction

    # Exact equality after decimal normalization is accepted.
    equal = resolve_total_debt(
        [
            _fact("long_term_debt_total", "100.00", source_concept="us-gaap:LongTermDebt"),
            _fact("long_term_debt", "70", source_concept="us-gaap:LongTermDebtNoncurrent"),
            _fact(
                "long_term_debt_current",
                "30.0",
                source_concept="us-gaap:LongTermDebtCurrent",
            ),
            _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
        ]
    )
    assert equal["status"] == "resolved"
    assert equal["value_exact"] == "100"
    assert equal["contradictions"] == []


def test_unit_currency_and_scale_are_validated_independently_and_source_identity_is_required() -> None:
    currency_mismatch = resolve_total_debt(
        [
            _fact(
                "long_term_debt_total",
                "100",
                unit="USD",
                source_concept="us-gaap:LongTermDebt",
            )
            | {"currency": "EUR"},
            _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
        ]
    )
    assert currency_mismatch["status"] == "refused"
    assert currency_mismatch["refusal"]["code"] == "unit_mismatch"
    assert currency_mismatch["refusal"]["context"]["reason"] == "unit_currency_mismatch"

    scale_mismatch = resolve_total_debt(
        [
            _fact(
                "long_term_debt_total",
                "100",
                unit="USD",
                source_concept="us-gaap:LongTermDebt",
            )
            | {"scale": 1},
            _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
        ]
    )
    assert scale_mismatch["status"] == "refused"
    assert scale_mismatch["refusal"]["code"] == "unit_mismatch"
    assert scale_mismatch["refusal"]["context"]["reason"] == "unsupported_scale"

    mixed_accession = resolve_total_debt(
        [
            _fact(
                "long_term_debt_total",
                "100",
                accession="ACC-2020",
                source_concept="us-gaap:LongTermDebt",
            ),
            _fact(
                "commercial_paper",
                "0",
                accession=None,
                source_concept="us-gaap:CommercialPaper",
            ),
        ]
    )
    assert mixed_accession["status"] == "refused"
    assert mixed_accession["refusal"]["code"] == "incompatible_operands"
    assert mixed_accession["refusal"]["context"]["classification"] == (
        "source_identity_not_established"
    )

    # A common explicit document identity is an acceptable alternative to an accession.
    same_document = resolve_total_debt(
        [
            _fact(
                "long_term_debt_total",
                "100",
                accession=None,
                source_concept="us-gaap:LongTermDebt",
            )
            | {"raw_doc_id": "DOC-1"},
            _fact(
                "commercial_paper",
                "0",
                accession=None,
                source_concept="us-gaap:CommercialPaper",
            )
            | {"raw_doc_id": "DOC-1"},
        ]
    )
    assert same_document["status"] == "resolved"
    assert same_document["value_exact"] == "100"
    assert all(item.get("raw_doc_id") == "DOC-1" for item in same_document["components"])

    # A direct aggregate also requires a reliable source identity.
    anonymous_direct = resolve_total_debt(
        [
            _fact(
                "reported_total_debt",
                "250000000",
                accession=None,
                source_concept="us-gaap:DebtLongtermAndShorttermCombinedAmount",
                evidence_id="EV-DIRECT-TOTAL",
            )
        ]
    )
    assert anonymous_direct["status"] == "refused"
    assert anonymous_direct["value"] is None
    assert anonymous_direct["refusal"]["code"] == "incompatible_operands"
    assert anonymous_direct["refusal"]["context"]["classification"] == (
        "source_identity_not_established"
    )


def test_conflicting_reported_aggregates_are_refused() -> None:
    facts = [
        _fact(
            "reported_total_debt",
            "100000000",
            source_concept="us-gaap:DebtLongtermAndShorttermCombinedAmount",
        ),
        _fact("long_term_debt_total", "80000000", source_concept="us-gaap:LongTermDebt"),
        _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
    ]
    resolution = resolve_total_debt(facts)
    assert resolution["status"] == "refused"
    assert resolution["refusal"]["code"] == "vintage_conflict"
    context = resolution["refusal"]["context"]
    assert context["reported_total"] == "100000000"
    assert context["derived_component_total"] == "80000000"
    assert resolution["value"] is None

    duplicate = resolve_total_debt(
        [
            _fact(
                "long_term_debt_total",
                "100000000",
                source_concept="us-gaap:LongTermDebt",
                evidence_id="EV-LT-1",
            ),
            _fact(
                "long_term_debt_total",
                "90000000",
                source_concept="us-gaap:LongTermDebt",
                evidence_id="EV-LT-2",
            ),
            _fact("commercial_paper", "0", source_concept="us-gaap:CommercialPaper"),
        ]
    )
    assert duplicate["status"] == "refused"
    assert duplicate["refusal"]["code"] == "vintage_conflict"


def test_incompatible_reporting_periods_or_units_are_refused() -> None:
    period_mismatch = resolve_total_debt(
        [
            _fact("long_term_debt_total", "100000000", period_end="2020-12-31"),
            _fact("commercial_paper", "0", period_end="2019-12-31"),
        ],
        period_end="2020-12-31",
    )
    assert period_mismatch["status"] == "refused"
    assert period_mismatch["refusal"]["code"] == "period_mismatch"

    unit_mismatch = resolve_total_debt(
        [
            _fact("long_term_debt_total", "100000000", unit="USD"),
            _fact("commercial_paper", "0", unit="EUR"),
        ]
    )
    assert unit_mismatch["status"] == "refused"
    assert unit_mismatch["refusal"]["code"] == "unit_mismatch"
    assert unit_mismatch["refusal"]["context"]["units"] == ["EUR", "USD"]


def test_directly_reported_complete_debt_aggregate_without_breakdown_is_accepted() -> None:
    resolution = resolve_total_debt(
        [
            _fact(
                "reported_total_debt",
                "250000000",
                source_concept="us-gaap:DebtLongtermAndShorttermCombinedAmount",
                evidence_id="EV-DIRECT-TOTAL",
            )
        ]
    )
    assert resolution["status"] == "resolved"
    assert resolution["value_exact"] == "250000000"
    assert resolution["scope"] == DEBT_SCOPE
    assert len(resolution["components"]) == 1
    component = resolution["components"][0]
    assert component["concept"] == "reported_total_debt"
    assert component["source_concept"] == "us-gaap:DebtLongtermAndShorttermCombinedAmount"
    assert component["evidence_id"] == "EV-DIRECT-TOTAL"
    assert "Directly reported" in resolution["aggregation"]["rationale"]

    scope_mismatch = resolve_total_debt(
        [
            _fact(
                "debt_including_capital_leases",
                "250000000",
                source_concept="us-gaap:LongTermDebtAndCapitalLeaseObligations",
            )
        ]
    )
    assert scope_mismatch["status"] == "refused"
    assert scope_mismatch["refusal"]["code"] == "scope_mismatch"


@pytest.fixture(scope="module")
def googl_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("atl-fix-003") / "phase9-googl.db"
    fixture = ROOT / "fixtures" / "phase9"
    manifest = json.loads((fixture / "sec_manifest.json").read_text(encoding="utf-8"))
    item = next(
        document for document in manifest["documents"] if document["ticker"] == "GOOGL"
    )
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    identity_source = SourceRegistry(db).ensure_custom(
        "Atlas Phase 9 coverage manifest",
        kind="catalog",
        licence="Apache-2.0 (selection metadata)",
        redistribution="public_domain",
        notes="Curated CIK-to-ticker/exchange mapping for the Phase 9 fixture.",
        source_id="phase9-coverage",
    )
    folder = fixture / "sec" / item["ticker"]
    submissions, facts, _, _ = load_fixture_payloads(folder, item["cik"])
    facts_body = json.dumps(facts, separators=(",", ":"), sort_keys=True).encode()
    submissions_doc, facts_doc = register_fixture_documents(
        db, folder, item["cik"], companyfacts_body=facts_body
    )
    report = SecIngestor(db).sync_payloads(
        item["cik"],
        submissions_payload=submissions,
        companyfacts_payload=facts,
        submissions_doc_id=submissions_doc,
        companyfacts_doc_id=facts_doc,
        observed_at=manifest["retrieved_at"],
    )
    assert report.issuer_id == GOOGL_ISSUER
    db.execute(
        "UPDATE ticker_assignment SET confidence = MAX(confidence, 0.6), evidence_note = ? "
        "WHERE ticker = ? AND valid_to IS NULL AND listing_id IN ("
        "SELECT listing_id FROM listing WHERE security_id IN ("
        "SELECT security_id FROM security WHERE issuer_id = ?))",
        (
            "primary ticker declared by the Phase 9 coverage manifest; SEC submissions "
            "lists multiple unaffiliated instruments and does not map share classes",
            item["ticker"],
            report.issuer_id,
        ),
    )
    security_id = db.scalar(
        "SELECT security_id FROM security WHERE issuer_id = ? LIMIT 1",
        (GOOGL_ISSUER,),
        "",
    )
    BarStore(db).ingest(
        [
            Bar(
                security_id=security_id,
                mic="XNAS",
                ts_utc="2021-06-30T20:00:00Z",
                open=Decimal("99"),
                high=Decimal("102"),
                low=Decimal("98"),
                close=Decimal("100"),
                volume=Decimal("1000000"),
                currency="USD",
                source_id="atlas-synthetic",
                observed_at="2021-06-30T21:00:00Z",
            )
        ]
    )
    db.close()
    return path


@pytest.fixture(scope="module")
def aapl_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("atl-fix-003-aapl") / "aapl.db"
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    folder = ROOT / "fixtures" / "sec"
    submissions, facts, _, _ = load_fixture_payloads(folder, "0000320193")
    facts_body = json.dumps(facts, separators=(",", ":"), sort_keys=True).encode()
    submissions_doc, facts_doc = register_fixture_documents(
        db, folder, "0000320193", companyfacts_body=facts_body
    )
    report = SecIngestor(db).sync_payloads(
        "0000320193",
        submissions_payload=submissions,
        companyfacts_payload=facts,
        submissions_doc_id=submissions_doc,
        companyfacts_doc_id=facts_doc,
        observed_at="2025-07-01T00:00:00Z",
    )
    assert report.issuer_id == "ISS-CIK0000320193"
    db.close()
    return path


def test_aapl_conflicting_latest_vintage_is_refused_and_consistent_vintage_resolves(
    aapl_db: Path,
) -> None:
    db = Database(aapl_db)
    try:
        # At the 2025-06-30 cutoff the latest complete filing vintage for 2024-09-28 is
        # 0000320193-25-000057 (LongTermDebt 96,700,000,000 versus split 96,662,000,000).
        metrics = get_issuer_metrics(db, "ISS-CIK0000320193", as_of="2025-06-30")
        assert metrics["period_end"] == "2024-09-28"
        debt = metrics["debt"]
        assert debt["status"] == "refused"
        assert debt["value"] is None
        assert debt["refusal"]["code"] == "incompatible_operands"
        contradiction = debt["contradictions"][0]
        assert contradiction["aggregate"]["value_exact"] == "96700000000"
        assert contradiction["component_total"] == "96662000000"
        assert contradiction["difference"] == "38000000"
        unfinished = defaults_from_metrics(metrics, allow_unresolved_debt=True)
        assert unfinished["debt"] is None
        assert unfinished["debt_status"]["status"] == "unresolved"
        assert unfinished["debt_status"]["reason_code"] == "incompatible_operands"
        with pytest.raises(MissingDataError) as caught:
            defaults_from_metrics(metrics)
        assert caught.value.code == "incompatible_operands"

        # The current default query also hits a newer conflicting comparative vintage
        # (LongTermDebt 90,700,000,000 versus split 90,678,000,000), so it refuses.
        current_metrics = get_issuer_metrics(db, "ISS-CIK0000320193", as_of="2026-12-16")
        assert current_metrics["period_end"] == "2025-09-27"
        current_debt = current_metrics["debt"]
        assert current_debt["status"] == "refused"
        assert current_debt["refusal"]["code"] == "incompatible_operands"
        current_contradiction = current_debt["contradictions"][0]
        assert current_contradiction["aggregate"]["value_exact"] == "90700000000"
        assert current_contradiction["component_total"] == "90678000000"
        assert current_contradiction["difference"] == "22000000"

        # A historical cutoff before the conflicting comparative vintages uses the older,
        # genuinely consistent 10-K accession and resolves its value.
        historical = get_issuer_metrics(db, "ISS-CIK0000320193", as_of="2024-12-01")
        assert historical["period_end"] == "2024-09-28"
        historical_debt = historical["debt"]
        assert historical_debt["status"] == "resolved"
        assert historical_debt["value_exact"] == "106629000000"
        assert _components(historical_debt) == [
            ("long_term_debt_total", "us-gaap:LongTermDebt", "96662000000"),
            ("commercial_paper", "us-gaap:CommercialPaper", "9967000000"),
        ]
        assert {item["accession_number"] for item in historical_debt["components"]} == {
            "0000320193-24-000123"
        }
        defaults = defaults_from_metrics(historical)
        assert defaults["debt"] == 106629000000.0
        package = EquityResearchService(db).create_package("AAPL", as_of="2024-12-01")
        assert package["reproducibility"] == "computationally_reproducible"
    finally:
        db.close()


@pytest.fixture(scope="module")
def jpm_cost_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("atl-fix-003-jpm-cost") / "phase9.db"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "build_phase9_db.py"),
            "--db",
            str(path),
            "--force",
            "--tickers",
            "JPM,COST",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return path


def test_valuation_defaults_returns_200_when_debt_coverage_is_unresolved(
    jpm_cost_db: Path,
) -> None:
    client = TestClient(create_app(jpm_cost_db))
    expected = {
        "ISS-CIK0000909832": "period_mismatch",
        "ISS-CIK0000019617": "missing_input",
    }
    for issuer_id, refusal_code in expected.items():
        response = client.get(
            f"/api/valuation/defaults/{issuer_id}", params={"mode": "public_available"}
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["defaults"]["debt"] is None
        assert payload["debt"] is None
        assert "total_debt" not in payload["defaults"]["provenance"]
        status = payload["debt_status"]
        assert status["status"] == "unresolved"
        assert status["reason_code"] == refusal_code
        assert isinstance(status["reason"], str) and status["reason"]
        assert status["value"] is None
        assert status["evidence_derived"] is False
        assert payload["defaults"]["debt_status"] == status
        assert payload["currency"] == "USD"
        assert any(
            "Total debt coverage is unresolved" in note and refusal_code in note
            for note in payload["notes"]
        )
        debt = client.get(
            f"/api/companies/{issuer_id}/debt", params={"mode": "public_available"}
        )
        assert debt.status_code == 200
        assert debt.json()["status"] == "refused"
        assert debt.json()["refusal"]["code"] == refusal_code
        db = Database(jpm_cost_db, create=False)
        try:
            metrics = get_issuer_metrics(db, issuer_id, mode="public_available")
        finally:
            db.close()
        with pytest.raises(MissingDataError) as caught:
            defaults_from_metrics(metrics)
        assert caught.value.code == refusal_code


def _seed_unresolved_issuer(path: Path) -> str:
    db = Database(path)
    ensure_default_sources(db)
    master = SecurityMaster(db)
    issuer = master.register_issuer(
        legal_name="Unresolved Debt Co",
        cik="0000000777",
        entity_type="corporation",
        sic="3571",
        fiscal_year_end="1231",
        source_id="sec-edgar",
    )
    master.ensure_venue("XNAS", "Nasdaq Global Select Market", country="US")
    security = master.ensure_security(issuer, class_designation="common stock", currency="USD")
    listing = master.ensure_listing(security, "XNAS", valid_from="2020-01-01", is_primary=True)
    master.assign_ticker(
        listing,
        "UNRES",
        valid_from="2020-01-01",
        confidence=1.0,
        status="confirmed",
        source_id="sec-edgar",
    )
    kernel = EvidenceKernel(db)
    availability = availability_from_instant("2021-02-03T16:00:00Z", "test.acceptance")

    def ingest(
        concept: str,
        value: str,
        *,
        start: date | None,
        end: date,
        source_concept: str,
        unit: str = "USD",
    ) -> None:
        kernel.ingest(
            EvidenceRecord.build(
                entity_id=issuer,
                entity_kind="issuer",
                concept=concept,
                source_id="sec-edgar",
                unit=unit,
                availability=availability,
                period=ReportingPeriod(
                    start=start, end=end, fiscal_year=2020, fiscal_period="FY"
                ),
                value=Decimal(value),
                accession_number="0000000777-21-000001",
                form_type="10-K",
                filed_date="2021-02-03",
                observed_at="2021-02-03T16:00:00Z",
                quality="verified",
                verification="source_primary",
                source_dataset="sec_companyfacts",
                taxonomy="us-gaap",
                source_concept=f"us-gaap:{source_concept}",
            )
        )

    # Long-term debt is reported at the requested period, but short-term borrowings are
    # absent: coverage is unresolved rather than zero.
    ingest(
        "long_term_debt_total",
        "1000000000",
        start=None,
        end=date(2020, 12, 31),
        source_concept="LongTermDebt",
    )
    ingest(
        "revenue",
        "5000000000",
        start=date(2020, 1, 1),
        end=date(2020, 12, 31),
        source_concept="Revenues",
    )
    ingest(
        "cash_and_equivalents",
        "100000000",
        start=None,
        end=date(2020, 12, 31),
        source_concept="CashAndCashEquivalentsAtCarryingValue",
    )
    ingest(
        "shares_outstanding",
        "100000000",
        start=None,
        end=date(2020, 12, 31),
        source_concept="CommonStockSharesOutstanding",
        unit="shares",
    )
    db.close()
    return issuer


def test_googl_fy2020_corrected_total_debt_and_downstream_enterprise_value(googl_db: Path) -> None:
    db = Database(googl_db)
    try:
        metrics = get_issuer_metrics(db, GOOGL_ISSUER, as_of=GOOGL_CUTOFF)
    finally:
        db.close()
    assert metrics["period_end"] == GOOGL_PERIOD
    debt = metrics["debt"]
    assert debt["status"] == "resolved"
    assert debt["value"] == 15319000000.0
    assert debt["value_exact"] == "15319000000"
    assert debt["scope"] == DEBT_SCOPE
    assert _components(debt) == [
        (
            "long_term_debt_total",
            "us-gaap:LongTermDebt",
            "15319000000",
        ),
        (
            "commercial_paper",
            "us-gaap:CommercialPaper",
            "0",
        ),
    ]
    excluded = {item["source_concept"]: item for item in debt["excluded"]}
    assert excluded["us-gaap:LongTermDebtCurrent"]["value_exact"] == "999000000"
    assert excluded["us-gaap:LongTermDebtCurrent"]["reason_code"] == (
        "already_included_in_reported_long_term_debt"
    )
    assert all("LongTermDebtCurrent" not in c["source_concept"] for c in debt["components"])

    total_debt = metrics["metrics"]["total_debt"]
    assert total_debt["value"] == 15319000000.0
    assert total_debt["debt_coverage"]["value_exact"] == "15319000000"
    assert metrics["metrics"]["total_debt"]["value"] != 16318000000.0

    # Downstream EV must use the corrected debt.
    market_cap = metrics["metrics"]["market_cap"]["value"]
    cash = metrics["metrics"]["cash_and_equivalents"]["value"]
    assert metrics["price"] == 100.0
    ev = metrics["metrics"]["ev"]
    assert ev["value"] == pytest.approx(market_cap + 15319000000.0 - cash, abs=1e-6)
    assert ev["value"] != pytest.approx(market_cap + 16318000000.0 - cash, abs=1e-6)
    assert set(total_debt["evidence_ids"]) <= set(ev["evidence_ids"])

    defaults = defaults_from_metrics(metrics)
    assert defaults["debt"] == 15319000000.0
    provenance = defaults["provenance"]["total_debt"]
    assert provenance["debt_coverage"]["scope"] == DEBT_SCOPE
    assert "us-gaap:LongTermDebt" in provenance["debt_coverage"]["aggregation"]["rationale"]


def _cli_json(arguments: list[str]) -> tuple[int, dict]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = cli_main(arguments)
    return code, json.loads(buffer.getvalue())


def _mcp_call(path: Path, name: str, arguments: dict) -> dict:
    server = AtlasMCPServer(MCPServerConfig(db_path=str(path)))
    response = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    assert response is not None and "result" in response
    return response["result"]


def test_dcf_and_mcp_scenario_accept_explicit_debt_only_when_user_supplies_it(
    jpm_cost_db: Path,
) -> None:
    path = jpm_cost_db
    client = TestClient(create_app(path))
    issuer = "ISS-CIK0000019617"

    # Missing and null debt assumptions cannot execute an unresolved valuation.
    for assumptions in ({}, {"debt": None}):
        http_response = client.post(
            "/api/valuation/dcf",
            json={"issuer": issuer, "mode": "public_available", "assumptions": assumptions},
        )
        assert http_response.status_code == 422
        assert http_response.json()["error"]["code"] == "missing_input"
        mcp_response = _mcp_call(
            path,
            "run_scenario",
            {"identifier": issuer, "mode": "public_available", "assumptions": assumptions},
        )
        assert mcp_response["isError"] is True
        assert mcp_response["structuredContent"]["error"]["code"] == "missing_input"

    # Explicit zero is allowed only as a hypothetical user assumption.
    zero_http = client.post(
        "/api/valuation/dcf",
        json={
            "issuer": issuer,
            "mode": "public_available",
            "assumptions": {"debt": 0.0},
        },
    )
    assert zero_http.status_code == 200, zero_http.text
    zero = zero_http.json()
    assert zero["assumptions"]["debt"] == 0.0
    assert zero["debt_basis"]["source"] == "user_supplied_assumption"
    assert zero["debt_basis"]["hypothetical"] is True
    assert zero["debt_basis"]["evidence_derived"] is False
    assert zero["debt_basis"]["value"] == 0.0
    assert zero["debt_basis"]["currency"] == "USD"
    assert zero["debt_basis"]["units"] == "USD (one unit = one US dollar)"
    assert zero["debt_basis"]["valuation_context"]["currency"] == "USD"
    assert "total_debt" not in zero["audit"]["observed_inputs"]
    assert any(
        item["key"] == "debt"
        and item["kind"] == "user_assumption"
        and item["evidence_derived"] is False
        for item in zero["audit"]["assumptions"]
    )
    assert any(
        item.get("key") == "debt" and item.get("kind") == "user_assumption"
        for item in zero["model_spec"]["assumptions"]
    )
    assert zero["audit"]["debt_basis"]["evidence_derived"] is False

    # Valid positive override succeeds through HTTP and MCP and is clearly disclosed.
    positive_http = client.post(
        "/api/valuation/dcf",
        json={
            "issuer": issuer,
            "mode": "public_available",
            "assumptions": {"debt": 123456789.0},
        },
    )
    assert positive_http.status_code == 200, positive_http.text
    positive = positive_http.json()
    assert positive["debt_basis"]["value"] == 123456789.0
    assert positive["debt_basis"]["source"] == "user_supplied_assumption"
    assert positive["debt_basis"]["hypothetical"] is True
    assert positive["debt_basis"]["evidence_derived"] is False
    assert positive["debt_basis"]["valuation_context"]["model"] == "unlevered_fcff_dcf"
    assert positive["outputs"]["equity_value"] == pytest.approx(
        zero["outputs"]["equity_value"] - 123456789.0, rel=1e-9
    )
    for key in {"value_per_share", "equity_value", "enterprise_value"}:
        assert key in positive["outputs"]
    for key in {"debt_basis", "valuation_context", "currency", "units"}:
        assert key in positive

    positive_mcp = _mcp_call(
        path,
        "run_scenario",
        {
            "identifier": issuer,
            "mode": "public_available",
            "assumptions": {"debt": 123456789.0},
        },
    )
    assert positive_mcp["isError"] is False
    scenario_payload = positive_mcp["structuredContent"]["scenarios"]
    assert scenario_payload["debt_basis"]["evidence_derived"] is False
    assert scenario_payload["debt_basis"]["source"] == "user_supplied_assumption"
    assert scenario_payload["debt_basis"]["value"] == 123456789.0
    assert scenario_payload["scenarios"]["base"]["debt_basis"]["hypothetical"] is True
    assert scenario_payload["currency"] == "USD"
    assert scenario_payload["valuation_context"]["currency"] == "USD"
    assert positive_mcp["structuredContent"]["debt_basis"]["evidence_derived"] is False

    zero_mcp = _mcp_call(
        path,
        "run_scenario",
        {
            "identifier": issuer,
            "mode": "public_available",
            "assumptions": {"debt": 0.0},
        },
    )
    assert zero_mcp["isError"] is False
    assert zero_mcp["structuredContent"]["scenarios"]["debt_basis"]["value"] == 0.0
    assert zero_mcp["structuredContent"]["scenarios"]["debt_basis"]["hypothetical"] is True

    # Invalid debt assumptions are rejected across both surfaces.
    for invalid in (-1.0, "not-a-number", True):
        http_bad = client.post(
            "/api/valuation/dcf",
            json={
                "issuer": issuer,
                "mode": "public_available",
                "assumptions": {"debt": invalid},
            },
        )
        assert http_bad.status_code == 422, http_bad.text
        mcp_bad = _mcp_call(
            path,
            "run_scenario",
            {
                "identifier": issuer,
                "mode": "public_available",
                "assumptions": {"debt": invalid},
            },
        )
        assert mcp_bad["isError"] is True


def test_consistent_debt_answers_and_refusals_across_cli_http_mcp_and_certificate(
    googl_db: Path, tmp_path: Path
) -> None:
    path = googl_db
    _seed_unresolved_issuer(path)
    app = create_app(path)
    client = TestClient(app)

    # --- resolved answer: CLI, HTTP, MCP and certificate agree on the value and sources.
    cli_code, cli_resolved = _cli_json(
        [
            "--db",
            str(path),
            "--json",
            "debt",
            "--identifier",
            "GOOGL",
            "--period-end",
            GOOGL_PERIOD,
            "--as-of",
            GOOGL_CUTOFF,
        ]
    )
    assert cli_code == 0
    assert cli_resolved["status"] == "resolved"
    assert cli_resolved["value_exact"] == "15319000000"
    assert cli_resolved["refusal"] is None

    http_resolved = client.get(
        "/api/companies/GOOGL/debt",
        params={"period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF},
    )
    assert http_resolved.status_code == 200
    http_payload = http_resolved.json()
    assert http_payload["status"] == "resolved"
    assert http_payload["value_exact"] == cli_resolved["value_exact"]
    assert http_payload["evidence_ids"] == cli_resolved["evidence_ids"]

    mcp_result = _mcp_call(
        path,
        "get_company_debt",
        {"identifier": "GOOGL", "period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF},
    )
    assert mcp_result["isError"] is False
    mcp_payload = mcp_result["structuredContent"]
    assert mcp_payload["status"] == "resolved"
    assert mcp_payload["value_exact"] == "15319000000"
    assert mcp_payload["components"] == cli_resolved["components"]

    cert_response = client.post(
        "/api/debt/certificate",
        json={"identifier": "GOOGL", "period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF},
    )
    assert cert_response.status_code == 200, cert_response.text
    certificate = cert_response.json()
    assert certificate["result"]["value_exact"] == "15319000000"
    assert certificate["result"]["period_end"] == GOOGL_PERIOD
    assert certificate["result"]["unit"] == {"kind": "USD", "scale": 0}
    assert certificate["normalized_requirement"]["concept"] == "total_debt"
    bindings = certificate["input_bindings"]
    assert [(b["concept"], b["source_concept"], b["value_exact"]) for b in bindings] == [
        ("long_term_debt_total", "us-gaap:LongTermDebt", "15319000000"),
        ("commercial_paper", "us-gaap:CommercialPaper", "0"),
    ]
    assert all(b["period_end"] == GOOGL_PERIOD and b["period"] == "2020" for b in bindings)
    assert all(b["unit"] == "USD" and b["scale"] == 0 for b in bindings)
    aggregation = certificate["typed_computation"]["aggregation"]
    assert aggregation["metric"] == "total_debt"
    assert aggregation["scope"] == DEBT_SCOPE
    assert aggregation["rationale"]
    assert aggregation["policies"]["lease_liabilities"]
    assert {
        "long_term_debt_total",
        "commercial_paper",
    } == {component["concept"] for component in aggregation["included_components"]}
    assert any(
        component["source_concept"] == "us-gaap:LongTermDebtCurrent"
        for component in aggregation["excluded_components"]
    )
    verified = verify_payload(certificate)
    assert verified["level"] == "ARITHMETIC_VERIFIED"
    assert not [check for check in verified["checks"] if not check.get("passed")]
    assert any(
        "arithmetic and structural only" in limitation
        for limitation in verified["limitations"]
    )

    # A structured certificate that double counts an overlapping component is rejected.
    overlapping = copy.deepcopy(certificate)
    duplicate_binding = copy.deepcopy(overlapping["input_bindings"][0])
    duplicate_component = copy.deepcopy(
        overlapping["typed_computation"]["aggregation"]["included_components"][0]
    )
    overlapping["input_bindings"].append(duplicate_binding)
    overlapping["typed_computation"]["aggregation"]["included_components"].append(
        duplicate_component
    )
    overlapping["selected_sources"].append(
        copy.deepcopy(overlapping["selected_sources"][0])
    )
    overlapping["financial_concepts"].append(duplicate_binding["concept"])
    doubled = "30638000000"
    overlapping["result"]["value"] = 30638000000
    overlapping["result"]["value_exact"] = doubled
    overlapping["result"]["economic_amount"] = 30638000000
    overlapping["certificate_fingerprint"] = fingerprint(
        {key: value for key, value in overlapping.items() if key != "certificate_fingerprint"}
    )
    invalid = verify_payload(overlapping)
    assert invalid["level"] == "INVALID"
    failed = {check["check"] for check in invalid["checks"] if not check.get("passed")}
    assert "debt_aggregation_no_overlap" in failed

    # Same scenario with an explicit current-maturities overlap is also rejected.
    overlap_current = copy.deepcopy(certificate)
    extra_binding = copy.deepcopy(overlap_current["input_bindings"][0])
    extra_binding["concept"] = "long_term_debt_current"
    extra_binding["source_concept"] = "us-gaap:LongTermDebtCurrent"
    extra_binding["raw"] = "999000000"
    extra_binding["value"] = 999000000
    extra_binding["value_exact"] = "999000000"
    extra_binding["evidence_id"] = "EV-CURRENT-DUPLICATE"
    extra_component = copy.deepcopy(
        overlap_current["typed_computation"]["aggregation"]["included_components"][0]
    )
    extra_component["concept"] = "long_term_debt_current"
    extra_component["source_concept"] = "us-gaap:LongTermDebtCurrent"
    extra_component["value"] = "999000000"
    extra_component["value_exact"] = "999000000"
    extra_component["evidence_id"] = "EV-CURRENT-DUPLICATE"
    overlap_current["input_bindings"].insert(1, extra_binding)
    overlap_current["typed_computation"]["aggregation"]["included_components"].insert(
        1, extra_component
    )
    overlap_current["selected_sources"].insert(
        1, copy.deepcopy(overlap_current["selected_sources"][0])
    )
    overlap_current["financial_concepts"].append("long_term_debt_current")
    overlap_current["result"]["value"] = 16318000000
    overlap_current["result"]["value_exact"] = "16318000000"
    overlap_current["result"]["economic_amount"] = 16318000000
    overlap_current["certificate_fingerprint"] = fingerprint(
        {key: value for key, value in overlap_current.items()
         if key != "certificate_fingerprint"}
    )
    invalid_current = verify_payload(overlap_current)
    assert invalid_current["level"] == "INVALID"
    failed_current = {
        check["check"] for check in invalid_current["checks"] if not check.get("passed")
    }
    assert "debt_aggregation_no_overlap" in failed_current

    # Certificate verification through the CLI verifies the same artifact.
    cert_path = tmp_path / "googl-debt-certificate.json"
    cert_path.write_text(json.dumps(certificate), encoding="utf-8")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        verify_code = cli_main(["verify-certificate", str(cert_path)])
    assert verify_code == 0
    assert json.loads(buffer.getvalue())["level"] == "ARITHMETIC_VERIFIED"

    # --- refused answer: all interfaces preserve the same refusal code and no value.
    cli_refused_code, cli_refused = _cli_json(
        [
            "--db",
            str(path),
            "--json",
            "debt",
            "--identifier",
            "UNRES",
            "--period-end",
            GOOGL_PERIOD,
            "--as-of",
            GOOGL_CUTOFF,
            "--certificate",
        ]
    )
    assert cli_refused_code == 0
    assert cli_refused["status"] == "refused"
    assert cli_refused["value"] is None
    assert cli_refused["certificate"] is None
    refusal_code = cli_refused["refusal"]["code"]
    assert refusal_code == "missing_input"

    http_refused = client.get(
        "/api/companies/UNRES/debt",
        params={"period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF, "certificate": "true"},
    )
    assert http_refused.status_code == 200
    http_refused_payload = http_refused.json()
    assert http_refused_payload["status"] == "refused"
    assert http_refused_payload["value"] is None
    assert http_refused_payload["certificate"] is None
    assert http_refused_payload["refusal"]["code"] == refusal_code

    mcp_refused_result = _mcp_call(
        path,
        "get_company_debt",
        {
            "identifier": "UNRES",
            "period_end": GOOGL_PERIOD,
            "as_of": GOOGL_CUTOFF,
            "certificate": True,
        },
    )
    assert mcp_refused_result["isError"] is False
    mcp_refused = mcp_refused_result["structuredContent"]
    assert mcp_refused["status"] == "refused"
    assert mcp_refused["value"] is None
    assert mcp_refused["certificate"] is None
    assert mcp_refused["refusal"]["code"] == refusal_code

    cert_refused = client.post(
        "/api/debt/certificate",
        json={"identifier": "UNRES", "period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF},
    )
    assert cert_refused.status_code == 422
    assert cert_refused.json()["error"]["code"] == refusal_code

    # Downstream valuation refuses consistently through HTTP and MCP when coverage is unresolved.
    valuation_http = client.post(
        "/api/valuation/dcf",
        json={"issuer": "UNRES", "as_of": GOOGL_CUTOFF},
    )
    assert valuation_http.status_code == 422
    assert valuation_http.json()["error"]["code"] == refusal_code

    valuation_mcp = _mcp_call(
        path,
        "run_scenario",
        {"identifier": "UNRES", "assumptions": {}, "as_of": GOOGL_CUTOFF},
    )
    assert valuation_mcp["isError"] is True
    assert valuation_mcp["structuredContent"]["error"]["code"] == refusal_code


def _refingerprint(payload: dict) -> dict:
    payload = copy.deepcopy(payload)
    payload["certificate_fingerprint"] = fingerprint(
        {key: value for key, value in payload.items() if key != "certificate_fingerprint"}
    )
    return payload


def test_real_sec_debt_evidence_is_whole_unit_usd_with_identity(googl_db: Path) -> None:
    db = Database(googl_db, create=False)
    try:
        metrics = get_issuer_metrics(db, GOOGL_ISSUER, as_of=GOOGL_CUTOFF)
    finally:
        db.close()
    components = metrics["debt"]["components"]
    assert components
    for component in components:
        assert component["unit"] == "USD"
        assert component["currency"] == "USD"
        assert component["accession_number"] == "0001652044-21-000010"
        assert component.get("raw_doc_id")
        value = Decimal(component["value_exact"])
        assert value == value.to_integral_value()


def test_debt_certificate_verifier_rejects_role_scope_and_excluded_tampering(
    googl_db: Path,
) -> None:
    client = TestClient(create_app(googl_db))
    response = client.post(
        "/api/debt/certificate",
        json={"identifier": "GOOGL", "period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF},
    )
    assert response.status_code == 200, response.text
    certificate = response.json()
    assert verify_payload(certificate)["level"] == "ARITHMETIC_VERIFIED"
    bindings = certificate["input_bindings"]
    assert bindings[0]["accession"] == "0001652044-21-000010"
    assert bindings[0]["document_id"] != bindings[0]["evidence_id"]
    assert bindings[0]["raw_doc_id"] == bindings[0]["document_id"]

    # Relabel LongTermDebt to long_term_debt and add current maturities: both the
    # authoritative source-concept role and the overlap rules must reject it.
    relabeled = copy.deepcopy(certificate)
    relabeled["input_bindings"][0]["concept"] = "long_term_debt"
    relabeled["typed_computation"]["aggregation"]["included_components"][0][
        "concept"
    ] = "long_term_debt"
    extra_binding = copy.deepcopy(relabeled["input_bindings"][0])
    extra_binding.update(
        {
            "concept": "long_term_debt_current",
            "source_concept": "us-gaap:LongTermDebtCurrent",
            "aggregation_role": "current_maturities",
            "raw": "999000000",
            "value": 999000000,
            "value_exact": "999000000",
            "evidence_id": "EV-CURRENT-TAMPER",
        }
    )
    extra_component = copy.deepcopy(
        relabeled["typed_computation"]["aggregation"]["included_components"][0]
    )
    extra_component.update(
        {
            "concept": "long_term_debt_current",
            "source_concept": "us-gaap:LongTermDebtCurrent",
            "aggregation_role": "current_maturities",
            "value": "999000000",
            "value_exact": "999000000",
            "evidence_id": "EV-CURRENT-TAMPER",
        }
    )
    relabeled["input_bindings"].insert(1, extra_binding)
    relabeled["typed_computation"]["aggregation"]["included_components"].insert(
        1, extra_component
    )
    relabeled["financial_concepts"] = [b["concept"] for b in relabeled["input_bindings"]]
    relabeled["selected_sources"].append(copy.deepcopy(relabeled["selected_sources"][0]))
    relabeled["result"]["value"] = 16318000000
    relabeled["result"]["value_exact"] = "16318000000"
    relabeled["result"]["economic_amount"] = 16318000000
    invalid_relabel = verify_payload(_refingerprint(relabeled))
    assert invalid_relabel["level"] == "INVALID"
    failed_relabel = {
        check["check"] for check in invalid_relabel["checks"] if not check.get("passed")
    }
    assert "debt_aggregation_no_overlap" in failed_relabel

    # Scope tampering to include lease liabilities must fail even with a new fingerprint.
    scope_tampered = copy.deepcopy(certificate)
    scope_tampered["typed_computation"]["aggregation"]["scope"] = (
        "gross_borrowings_including_lease_liabilities"
    )
    scope_tampered["normalized_requirement"]["scope"] = (
        "gross_borrowings_including_lease_liabilities"
    )
    scope_tampered["result"]["scope"] = (
        "gross_borrowings_including_lease_liabilities"
    )
    invalid_scope = verify_payload(_refingerprint(scope_tampered))
    assert invalid_scope["level"] == "INVALID"
    failed_scope = {
        check["check"] for check in invalid_scope["checks"] if not check.get("passed")
    }
    assert "debt_aggregation_scope" in failed_scope

    # Excluded components that contradict an included aggregate must be rejected.
    excluded_conflict = copy.deepcopy(certificate)
    excluded_conflict["typed_computation"]["aggregation"]["excluded_components"].append(
        {
            "concept": "long_term_debt",
            "source_concept": "us-gaap:LongTermDebtNoncurrent",
            "value": "14000000000",
            "value_exact": "14000000000",
            "unit": "USD",
            "currency": "USD",
            "period_end": GOOGL_PERIOD,
            "accession_number": "0001652044-21-000010",
            "aggregation_role": "long_term_debt_noncurrent",
            "evidence_id": "EV-CONFLICT-SPLIT",
            "included": False,
        }
    )
    invalid_excluded = verify_payload(_refingerprint(excluded_conflict))
    assert invalid_excluded["level"] == "INVALID"
    failed_excluded = {
        check["check"] for check in invalid_excluded["checks"] if not check.get("passed")
    }
    assert "debt_aggregation_excluded_consistency" in failed_excluded

    # A consistent excluded split remains structurally valid.
    excluded_consistent = copy.deepcopy(excluded_conflict)
    excluded_consistent["typed_computation"]["aggregation"]["excluded_components"][-1][
        "value"
    ] = "14320000000"
    excluded_consistent["typed_computation"]["aggregation"]["excluded_components"][-1][
        "value_exact"
    ] = "14320000000"
    assert verify_payload(_refingerprint(excluded_consistent))["level"] == (
        "ARITHMETIC_VERIFIED"
    )


def _excluded_debt_component(
    concept: str,
    source_concept: str,
    role: str,
    value: str,
    *,
    evidence_id: str,
    period_end: str = GOOGL_PERIOD,
    unit: str = "USD",
    currency: str = "USD",
    accession: str = "0001652044-21-000010",
) -> dict:
    return {
        "concept": concept,
        "source_concept": source_concept,
        "value": value,
        "value_exact": value,
        "unit": unit,
        "currency": currency,
        "period_end": period_end,
        "accession_number": accession,
        "aggregation_role": role,
        "evidence_id": evidence_id,
        "included": False,
    }


def _googl_certificate(googl_db: Path) -> dict:
    client = TestClient(create_app(googl_db))
    response = client.post(
        "/api/debt/certificate",
        json={"identifier": "GOOGL", "period_end": GOOGL_PERIOD, "as_of": GOOGL_CUTOFF},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_debt_certificate_verifier_bounds_excluded_components_and_lease_aggregates(
    googl_db: Path,
) -> None:
    certificate = _googl_certificate(googl_db)
    baseline = verify_payload(certificate)
    assert baseline["level"] == "ARITHMETIC_VERIFIED"
    assert not [check for check in baseline["checks"] if not check.get("passed")]
    baseline_excluded = certificate["typed_computation"]["aggregation"]["excluded_components"]
    assert any(
        component["source_concept"] == "us-gaap:LongTermDebtCurrent"
        and component["value_exact"] == "999000000"
        for component in baseline_excluded
    )

    def assert_excluded_rejected(mutate) -> None:
        payload = copy.deepcopy(certificate)
        mutate(payload)
        report = verify_payload(_refingerprint(payload))
        assert report["level"] == "INVALID"
        failed = {check["check"] for check in report["checks"] if not check.get("passed")}
        assert "debt_aggregation_excluded_consistency" in failed

    def assert_accepted(mutate) -> None:
        payload = copy.deepcopy(certificate)
        mutate(payload)
        report = verify_payload(_refingerprint(payload))
        assert report["level"] == "ARITHMETIC_VERIFIED"
        assert not [check for check in report["checks"] if not check.get("passed")]

    # A lone excluded current-maturities component above the included LongTermDebt
    # aggregate is an arithmetic contradiction.
    def lone_current_above(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        current = next(
            component
            for component in components
            if component["source_concept"] == "us-gaap:LongTermDebtCurrent"
        )
        current["value"] = "20000000000"
        current["value_exact"] = "20000000000"
        assert not any(
            component["source_concept"] == "us-gaap:LongTermDebtNoncurrent"
            for component in components
        )

    assert_excluded_rejected(lone_current_above)

    # A lone excluded noncurrent component above the included aggregate is rejected.
    def lone_noncurrent_above(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components[:] = [
            component
            for component in components
            if component["source_concept"]
            not in {"us-gaap:LongTermDebtCurrent", "us-gaap:LongTermDebtNoncurrent"}
        ]
        components.append(
            _excluded_debt_component(
                "long_term_debt",
                "us-gaap:LongTermDebtNoncurrent",
                "long_term_debt_noncurrent",
                "20000000000",
                evidence_id="EV-LONE-NONCURRENT-ABOVE",
            )
        )

    assert_excluded_rejected(lone_noncurrent_above)

    # A complete current/noncurrent split that does not reconcile with the included
    # aggregate is rejected.
    def complete_split_mismatch(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components.append(
            _excluded_debt_component(
                "long_term_debt",
                "us-gaap:LongTermDebtNoncurrent",
                "long_term_debt_noncurrent",
                "14000000000",
                evidence_id="EV-SPLIT-MISMATCH-PASS4",
            )
        )

    assert_excluded_rejected(complete_split_mismatch)

    # An excluded lease-inclusive aggregate below the included borrowings-only aggregate
    # is rejected, for both total and long-term lease-inclusive concepts.
    def lease_aggregate_below(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components.append(
            _excluded_debt_component(
                "debt_including_capital_leases",
                "us-gaap:DebtAndCapitalLeaseObligations",
                "aggregate_including_leases",
                "10000000000",
                evidence_id="EV-LEASE-AGGREGATE-BELOW",
            )
        )

    assert_excluded_rejected(lease_aggregate_below)

    def long_term_lease_aggregate_below(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components.append(
            _excluded_debt_component(
                "debt_including_capital_leases",
                "us-gaap:LongTermDebtAndCapitalLeaseObligations",
                "aggregate_including_leases",
                "10000000000",
                evidence_id="EV-LT-LEASE-AGGREGATE-BELOW",
            )
        )

    assert_excluded_rejected(long_term_lease_aggregate_below)

    # Compatible positive cases remain accepted: excluded current below the aggregate,
    # valid finance lease evidence, and a lease-inclusive aggregate above borrowings.
    def current_below_aggregate(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        current = next(
            component
            for component in components
            if component["source_concept"] == "us-gaap:LongTermDebtCurrent"
        )
        current["value"] = "15000000000"
        current["value_exact"] = "15000000000"

    assert_accepted(current_below_aggregate)

    def valid_finance_lease(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components.append(
            _excluded_debt_component(
                "finance_lease_liability",
                "us-gaap:FinanceLeaseLiability",
                "finance_lease_liability",
                "500000000",
                evidence_id="EV-FINANCE-LEASE-VALID",
            )
        )

    assert_accepted(valid_finance_lease)

    def lease_aggregate_above(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components.append(
            _excluded_debt_component(
                "debt_including_capital_leases",
                "us-gaap:DebtAndCapitalLeaseObligations",
                "aggregate_including_leases",
                "16000000000",
                evidence_id="EV-LEASE-AGGREGATE-ABOVE",
            )
        )

    assert_accepted(lease_aggregate_above)

    # Incompatible period, currency, reporting scope or accession values are not compared
    # and therefore are not accepted or rejected as arithmetic contradictions.
    incompatible_fields = (
        {"period_end": "2019-12-31"},
        {"unit": "EUR", "currency": "EUR"},
        {"entity_scope": "parent_only"},
        {"accession_number": "0001652044-20-000001"},
    )
    for updates in incompatible_fields:
        def incompatible_current(payload: dict, field_updates=updates) -> None:
            components = payload["typed_computation"]["aggregation"]["excluded_components"]
            current = next(
                component
                for component in components
                if component["source_concept"] == "us-gaap:LongTermDebtCurrent"
            )
            current["value"] = "20000000000"
            current["value_exact"] = "20000000000"
            current.update(field_updates)

        assert_accepted(incompatible_current)

        def incompatible_lease(payload: dict, field_updates=updates) -> None:
            components = payload["typed_computation"]["aggregation"]["excluded_components"]
            component = _excluded_debt_component(
                "debt_including_capital_leases",
                "us-gaap:DebtAndCapitalLeaseObligations",
                "aggregate_including_leases",
                "10000000000",
                evidence_id=f"EV-INCOMPATIBLE-LEASE-{len(components)}",
            )
            component.update(field_updates)
            components.append(component)

        assert_accepted(incompatible_lease)


def test_debt_certificate_preserves_alternative_document_identity_without_accession() -> None:
    facts = [
        _fact(
            "long_term_debt_total",
            "100000000",
            accession=None,
            source_concept="us-gaap:LongTermDebt",
            evidence_id="EV-LT-DOC",
        )
        | {"raw_doc_id": "DOC-RAW-7", "source_document_id": "SRC-DOC-9"},
        _fact(
            "commercial_paper",
            "20000000",
            accession=None,
            source_concept="us-gaap:CommercialPaper",
            evidence_id="EV-CP-DOC",
        )
        | {"raw_doc_id": "DOC-RAW-7", "source_document_id": "SRC-DOC-9"},
    ]
    resolution = resolve_total_debt(facts)
    assert resolution["status"] == "resolved"
    certificate = build_debt_certificate(
        None,  # type: ignore[arg-type] - resolution and issuer are supplied directly
        "ISS-DOC-1",
        resolution=resolution,
        issuer={"issuer_id": "ISS-DOC-1", "legal_name": "Document Identity Co", "cik": "0000000001"},
        as_of="2021-02-04T00:00:00Z",
    )
    bindings = certificate["input_bindings"]
    assert bindings[0]["document_id"] == "DOC-RAW-7"
    assert bindings[0]["raw_doc_id"] == "DOC-RAW-7"
    assert bindings[0]["source_document_id"] == "SRC-DOC-9"
    assert bindings[0]["accession"] == ""
    assert bindings[0]["evidence_id"] == "EV-LT-DOC"
    assert bindings[0]["document_id"] != bindings[0]["evidence_id"]
    sources = certificate["selected_sources"]
    assert sources[0]["document_id"] == "DOC-RAW-7"
    assert sources[0]["accession"] == ""
    assert sources[0]["evidence_id"] == "EV-LT-DOC"
    included = certificate["typed_computation"]["aggregation"]["included_components"]
    assert included[0]["raw_doc_id"] == "DOC-RAW-7"
    assert included[0]["source_document_id"] == "SRC-DOC-9"
    assert verify_payload(certificate)["level"] == "ARITHMETIC_VERIFIED"


def test_debt_summary_preserves_resolver_contradiction_top_level(tmp_path: Path) -> None:
    path = tmp_path / "debt-conflict.db"
    db = Database(path)
    db.migrate()
    ensure_default_sources(db)
    master = SecurityMaster(db)
    issuer = master.register_issuer(
        legal_name="Conflict Debt Co",
        cik="0000000888",
        entity_type="corporation",
        sic="3571",
        fiscal_year_end="1231",
        source_id="sec-edgar",
    )
    master.ensure_venue("XNAS", "Nasdaq Global Select Market", country="US")
    security = master.ensure_security(issuer, class_designation="common stock", currency="USD")
    listing = master.ensure_listing(security, "XNAS", valid_from="2020-01-01", is_primary=True)
    master.assign_ticker(
        listing,
        "CONFL",
        valid_from="2020-01-01",
        confidence=1.0,
        status="confirmed",
        source_id="sec-edgar",
    )
    kernel = EvidenceKernel(db)
    availability = availability_from_instant("2021-02-03T16:00:00Z", "test.acceptance")
    for concept, value, source_concept in (
        ("long_term_debt_total", "100000000", "LongTermDebt"),
        ("long_term_debt", "80000000", "LongTermDebtNoncurrent"),
        ("long_term_debt_current", "30000000", "LongTermDebtCurrent"),
        ("commercial_paper", "0", "CommercialPaper"),
    ):
        kernel.ingest(
            EvidenceRecord.build(
                entity_id=issuer,
                entity_kind="issuer",
                concept=concept,
                source_id="sec-edgar",
                unit="USD",
                availability=availability,
                period=ReportingPeriod(
                    start=None, end=date(2020, 12, 31), fiscal_year=2020, fiscal_period="FY"
                ),
                value=Decimal(value),
                accession_number="0000000888-21-000001",
                form_type="10-K",
                filed_date="2021-02-03",
                observed_at="2021-02-03T16:00:00Z",
                quality="verified",
                verification="source_primary",
                source_dataset="sec_companyfacts",
                taxonomy="us-gaap",
                source_concept=f"us-gaap:{source_concept}",
            )
        )

    from atlas.terminal.debt import debt_summary

    summary = debt_summary(db, "CONFL", period_end="2020-12-31")
    db.close()
    assert summary["status"] == "refused"
    assert summary["refusal"]["code"] == "incompatible_operands"
    assert summary["contradictions"]
    contradiction = summary["contradictions"][0]
    assert contradiction["kind"] == "aggregate_component_mismatch"
    assert contradiction["aggregate"]["value_exact"] == "100000000"
    assert contradiction["component_total"] == "110000000"
    assert summary["refusal"]["context"]["contradiction"] == contradiction

    client = TestClient(create_app(path))
    response = client.get("/api/companies/CONFL/debt", params={"period_end": "2020-12-31"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "refused"
    assert payload["contradictions"][0]["kind"] == "aggregate_component_mismatch"


def _audit_module():
    spec = importlib.util.spec_from_file_location(
        "audit_phase9_financials_test", ROOT / "scripts" / "audit_phase9_financials.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_debt_audit_detects_deliberately_incorrect_expected_result(googl_db: Path) -> None:
    module = _audit_module()
    raw = json.loads(
        (ROOT / "fixtures" / "phase9" / "sec" / "GOOGL" / "companyfacts.json").read_text(
            encoding="utf-8"
        )
    )
    expected = module._independent_total_debt(raw, "2025-12-31")
    assert expected["status"] == "resolved"
    assert expected["value"] == "48543000000"

    db = Database(googl_db, create=False)
    try:
        baseline = module.audit_issuer(db, "GOOGL", raw)
        debt_check = next(check for check in baseline["checks"] if check["name"] == "total_debt")
        assert debt_check["status"] == "pass"
        assert debt_check["outcome"] == "correctly_resolved"

        original = module._independent_total_debt

        def wrong_expected(raw_payload, period_end):
            result = dict(original(raw_payload, period_end))
            result["value"] = "999999999999"
            return result

        module._independent_total_debt = wrong_expected
        try:
            tampered = module.audit_issuer(db, "GOOGL", raw)
        finally:
            module._independent_total_debt = original
    finally:
        db.close()
    assert tampered["status"] == "fail"
    tampered_check = next(
        check for check in tampered["checks"] if check["name"] == "total_debt"
    )
    assert tampered_check["status"] == "fail"
    assert tampered_check["outcome"] == "incorrect_resolution"
    assert "999999999999" in tampered_check["reason"]
