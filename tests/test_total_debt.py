"""ATL-FIX-003 regressions: evidence-covered total debt and downstream EV."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import itertools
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
from atlas.core.debt import (
    DEBT_POLICIES,
    DEBT_RULE_ID,
    DEBT_SCOPE,
    DEBT_SCOPE_DESCRIPTION,
    resolve_total_debt,
)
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


_EXCLUDED_CONSISTENCY_FAILURE = (
    "Debt aggregation consistency could not be established: excluded evidence is "
    "contradictory, incompatible, or has an unestablished containment relationship."
)
_MATRIX_PERIOD = "2020-12-31"
_MATRIX_ACCESSION = "0000000001-21-000001"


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


def _assert_excluded_invalid(
    report: dict,
    reason_fragment: str,
    excluded_ref: str,
    included_refs: tuple[str, ...] | list[str] = (),
) -> None:
    assert report["level"] == "INVALID"
    failed = {
        check["check"]: check for check in report["checks"] if not check.get("passed")
    }
    assert "debt_aggregation_excluded_consistency" in failed
    detail = str(failed["debt_aggregation_excluded_consistency"].get("detail") or "")
    assert detail.startswith(_EXCLUDED_CONSISTENCY_FAILURE)
    assert reason_fragment in detail
    assert excluded_ref in detail
    if included_refs:
        assert any(ref in detail for ref in included_refs)
    assert any(
        reason.startswith("debt_aggregation_excluded_consistency:")
        for reason in report["reasons"]
    )


def _assert_accepted_verification(report: dict) -> None:
    assert report["level"] == "ARITHMETIC_VERIFIED"
    assert not [check for check in report["checks"] if not check.get("passed")]
    excluded_check = next(
        check
        for check in report["checks"]
        if check["check"] == "debt_aggregation_excluded_consistency"
    )
    assert excluded_check["passed"] is True


def _synthetic_debt_component(
    concept: str,
    source_concept: str,
    role: str,
    value: str,
    evidence_id: str,
) -> dict:
    return {
        "concept": concept,
        "source_concept": source_concept,
        "value": value,
        "value_exact": value,
        "unit": "USD",
        "currency": "USD",
        "scale": 0,
        "period_end": _MATRIX_PERIOD,
        "fiscal_year": "2020",
        "evidence_id": evidence_id,
        "accession_number": _MATRIX_ACCESSION,
        "form_type": "10-K",
        "availability_time": "2021-02-03T16:00:00Z",
        "availability_precision": "exact",
        "quality": "verified",
        "aggregation_role": role,
        "included": True,
        "rationale": f"Synthetic {role} component for the reconciliation matrix.",
    }


_MATRIX_BASES: dict[str, dict] = {
    "direct_total": {
        "components": [
            (
                "reported_total_debt",
                "us-gaap:DebtLongtermAndShorttermCombinedAmount",
                "reported_total_debt",
                "1000",
                "EV-INC-DIRECT",
            )
        ],
        "total": "1000",
    },
    "long_term_aggregate": {
        "components": [
            (
                "long_term_debt_total",
                "us-gaap:LongTermDebt",
                "long_term_debt_including_current",
                "800",
                "EV-INC-LT-AGG",
            ),
            (
                "commercial_paper",
                "us-gaap:CommercialPaper",
                "commercial_paper",
                "0",
                "EV-INC-CP",
            ),
        ],
        "total": "800",
    },
    "long_term_split": {
        "components": [
            (
                "long_term_debt",
                "us-gaap:LongTermDebtNoncurrent",
                "long_term_debt_noncurrent",
                "600",
                "EV-INC-LTNC",
            ),
            (
                "long_term_debt_current",
                "us-gaap:LongTermDebtCurrent",
                "current_maturities",
                "200",
                "EV-INC-LTC",
            ),
            (
                "commercial_paper",
                "us-gaap:CommercialPaper",
                "commercial_paper",
                "0",
                "EV-INC-CP",
            ),
        ],
        "total": "800",
    },
    "short_term_aggregate": {
        "components": [
            (
                "short_term_borrowings",
                "us-gaap:ShortTermBorrowings",
                "short_term_borrowings_aggregate",
                "100",
                "EV-INC-ST-AGG",
            )
        ],
        "total": "100",
    },
    "short_term_split": {
        "components": [
            (
                "commercial_paper",
                "us-gaap:CommercialPaper",
                "commercial_paper",
                "60",
                "EV-INC-CP",
            ),
            (
                "other_short_term_borrowings",
                "us-gaap:OtherShortTermBorrowings",
                "other_short_term_borrowings",
                "40",
                "EV-INC-OTHER-ST",
            ),
        ],
        "total": "100",
    },
    "individual_component": {
        "components": [
            (
                "long_term_debt",
                "us-gaap:LongTermDebtNoncurrent",
                "long_term_debt_noncurrent",
                "600",
                "EV-INC-LTNC",
            )
        ],
        "total": "600",
    },
}

_MATRIX_ROLE_SPECS: dict[str, tuple[str, str]] = {
    "reported_total_debt": (
        "reported_total_debt",
        "us-gaap:DebtLongtermAndShorttermCombinedAmount",
    ),
    "long_term_debt_including_current": ("long_term_debt_total", "us-gaap:LongTermDebt"),
    "long_term_debt_noncurrent": ("long_term_debt", "us-gaap:LongTermDebtNoncurrent"),
    "current_maturities": ("long_term_debt_current", "us-gaap:LongTermDebtCurrent"),
    "short_term_borrowings_aggregate": (
        "short_term_borrowings",
        "us-gaap:ShortTermBorrowings",
    ),
    "other_short_term_borrowings": (
        "other_short_term_borrowings",
        "us-gaap:OtherShortTermBorrowings",
    ),
    "commercial_paper": ("commercial_paper", "us-gaap:CommercialPaper"),
    "aggregate_including_leases": (
        "debt_including_capital_leases",
        "us-gaap:DebtAndCapitalLeaseObligations",
    ),
    "finance_lease_liability": ("finance_lease_liability", "us-gaap:FinanceLeaseLiability"),
    "capital_lease_obligation": (
        "capital_lease_obligation",
        "us-gaap:CapitalLeaseObligations",
    ),
    "operating_lease_liability": (
        "operating_lease_liability",
        "us-gaap:OperatingLeaseLiability",
    ),
}


def _matrix_excluded(
    role: str,
    value: str,
    *,
    evidence_id: str,
    source_concept: str | None = None,
    **updates: object,
) -> dict:
    concept, default_source = _MATRIX_ROLE_SPECS[role]
    component = _excluded_debt_component(
        concept,
        source_concept if source_concept is not None else default_source,
        role,
        value,
        evidence_id=evidence_id,
        period_end=_MATRIX_PERIOD,
        accession=_MATRIX_ACCESSION,
    )
    component.update(updates)
    return component


def _matrix_certificate(basis_key: str, excluded_components: list[dict]) -> dict:
    basis = _MATRIX_BASES[basis_key]
    included = [
        _synthetic_debt_component(concept, source, role, value, evidence_id)
        for concept, source, role, value, evidence_id in basis["components"]
    ]
    resolution = {
        "status": "resolved",
        "value_exact": basis["total"],
        "unit": "USD",
        "period_end": _MATRIX_PERIOD,
        "scope": DEBT_SCOPE,
        "scope_description": DEBT_SCOPE_DESCRIPTION,
        "rule_id": DEBT_RULE_ID,
        "components": included,
        "excluded": [dict(component) for component in excluded_components],
        "aggregation": {
            "rationale": "Synthetic reconciliation matrix test aggregation.",
            "formula": "sum(included debt components)",
            "policies": dict(DEBT_POLICIES),
        },
        "evidence_ids": [component["evidence_id"] for component in included],
        "limitations": ["Synthetic reconciliation matrix test."],
    }
    return build_debt_certificate(
        None,  # type: ignore[arg-type] - resolution and issuer are supplied directly
        "ISS-SYNTHETIC",
        resolution=resolution,
        issuer={
            "issuer_id": "ISS-SYNTHETIC",
            "legal_name": "Synthetic Reconciliation Co",
            "cik": "0000000001",
        },
        as_of="2021-06-30T00:00:00Z",
    )


def _row(
    role: str,
    *,
    pos: str | None,
    neg: str | None = None,
    reason: str | None = None,
    source: str | None = None,
    neg_updates: dict | None = None,
) -> dict:
    return {
        "role": role,
        "pos": pos,
        "neg": neg,
        "reason": reason,
        "source": source,
        "neg_updates": neg_updates,
    }


_LONG_TERM_LEASE_SOURCE = "us-gaap:LongTermDebtAndCapitalLeaseObligations"
_MATRIX_CASES: dict[str, list[dict]] = {
    "direct_total": [
        _row("reported_total_debt", pos="1000", neg="1001", reason="contradicts included reported_total_debt"),
        _row("long_term_debt_including_current", pos="800", neg="1001", reason="exceeds included reported total-debt aggregate"),
        _row("long_term_debt_noncurrent", pos="600", neg="1001", reason="exceeds included reported total-debt aggregate"),
        _row("current_maturities", pos="200", neg="1001", reason="exceeds included reported total-debt aggregate"),
        _row("short_term_borrowings_aggregate", pos="100", neg="1001", reason="exceeds included reported total-debt aggregate"),
        _row("other_short_term_borrowings", pos="40", neg="1001", reason="exceeds included reported total-debt aggregate"),
        _row("commercial_paper", pos="60", neg="1001", reason="exceeds included reported total-debt aggregate"),
        _row("aggregate_including_leases", pos="1200", neg="999", reason="is smaller than included borrowings-only total"),
        _row("aggregate_including_leases", pos=None, neg="900", reason="unestablished containment relationship", source=_LONG_TERM_LEASE_SOURCE),
        _row("finance_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("capital_lease_obligation", pos="500", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("operating_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
    ],
    "long_term_aggregate": [
        _row("reported_total_debt", pos="800", neg="900", reason="contradicts included borrowings-only total"),
        _row("long_term_debt_including_current", pos="800", neg="801", reason="contradicts included long_term_debt_including_current"),
        _row("long_term_debt_noncurrent", pos="600", neg="801", reason="exceeds included long-term debt aggregate"),
        _row("current_maturities", pos="200", neg="801", reason="exceeds included long-term debt aggregate"),
        _row("short_term_borrowings_aggregate", pos="0", neg="100", reason="complete split"),
        _row("other_short_term_borrowings", pos="0", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("commercial_paper", pos="0", neg="60", reason="contradicts included commercial_paper"),
        _row("aggregate_including_leases", pos="1200", neg="799", reason="is smaller than included borrowings-only total"),
        _row("aggregate_including_leases", pos="1200", neg="799", reason="is smaller than included long-term borrowings", source=_LONG_TERM_LEASE_SOURCE),
        _row("finance_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("capital_lease_obligation", pos="500", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("operating_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
    ],
    "long_term_split": [
        _row("reported_total_debt", pos="800", neg="900", reason="contradicts included borrowings-only total"),
        _row("long_term_debt_including_current", pos="800", neg="900", reason="contradicts included complete long-term split"),
        _row("long_term_debt_noncurrent", pos="600", neg="601", reason="contradicts included long_term_debt_noncurrent"),
        _row("current_maturities", pos="200", neg="201", reason="contradicts included current_maturities"),
        _row("short_term_borrowings_aggregate", pos="0", neg="100", reason="complete split"),
        _row("other_short_term_borrowings", pos="0", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("commercial_paper", pos="0", neg="70", reason="contradicts included commercial_paper"),
        _row("aggregate_including_leases", pos="1200", neg="799", reason="is smaller than included borrowings-only total"),
        _row("aggregate_including_leases", pos="1200", neg="799", reason="is smaller than included long-term borrowings", source=_LONG_TERM_LEASE_SOURCE),
        _row("finance_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("capital_lease_obligation", pos="500", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("operating_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
    ],
    "short_term_aggregate": [
        _row("reported_total_debt", pos="100", neg="150", reason="contradicts included borrowings-only total"),
        _row("long_term_debt_including_current", pos="0", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("long_term_debt_noncurrent", pos="0", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("current_maturities", pos="0", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
        _row("short_term_borrowings_aggregate", pos="100", neg="150", reason="contradicts included short_term_borrowings_aggregate"),
        _row("other_short_term_borrowings", pos="40", neg="101", reason="exceeds included short-term borrowings aggregate"),
        _row("commercial_paper", pos="60", neg="101", reason="exceeds included short-term borrowings aggregate"),
        _row("aggregate_including_leases", pos="500", neg="50", reason="is smaller than included borrowings-only total"),
        _row("aggregate_including_leases", pos=None, neg="900", reason="unestablished containment relationship", source=_LONG_TERM_LEASE_SOURCE),
        _row("finance_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("capital_lease_obligation", pos="500", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("operating_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
    ],
    "short_term_split": [
        _row("reported_total_debt", pos="100", neg="150", reason="contradicts included borrowings-only total"),
        _row("long_term_debt_including_current", pos="0", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("long_term_debt_noncurrent", pos="0", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("current_maturities", pos="0", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
        _row("short_term_borrowings_aggregate", pos="100", neg="150", reason="contradicts included complete short-term split"),
        _row("other_short_term_borrowings", pos="40", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("commercial_paper", pos="60", neg="70", reason="contradicts included commercial_paper"),
        _row("aggregate_including_leases", pos="500", neg="50", reason="is smaller than included borrowings-only total"),
        _row("aggregate_including_leases", pos=None, neg="900", reason="unestablished containment relationship", source=_LONG_TERM_LEASE_SOURCE),
        _row("finance_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("capital_lease_obligation", pos="500", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("operating_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
    ],
    "individual_component": [
        _row("reported_total_debt", pos="600", neg="700", reason="contradicts included borrowings-only total"),
        _row("long_term_debt_including_current", pos="600", neg="500", reason="is smaller than contained components total"),
        _row("long_term_debt_noncurrent", pos="600", neg="601", reason="contradicts included long_term_debt_noncurrent"),
        _row("current_maturities", pos="0", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("short_term_borrowings_aggregate", pos="0", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("other_short_term_borrowings", pos="0", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
        _row("commercial_paper", pos="0", reason="cannot be compared with included", neg_updates={"accession_number": "0000000002-21-000001"}),
        _row("aggregate_including_leases", pos="800", neg="599", reason="is smaller than included borrowings-only total"),
        _row("aggregate_including_leases", pos="800", neg="599", reason="is smaller than included long-term borrowings", source=_LONG_TERM_LEASE_SOURCE),
        _row("finance_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"period_end": "2019-12-31"}),
        _row("capital_lease_obligation", pos="500", reason="cannot be compared with included", neg_updates={"unit": "EUR", "currency": "EUR"}),
        _row("operating_lease_liability", pos="500", reason="cannot be compared with included", neg_updates={"entity_scope": "parent_only"}),
    ],
}


def _matrix_test_cases() -> list:
    cases = []
    for basis_key, rows in _MATRIX_CASES.items():
        for index, row in enumerate(rows):
            kind = "long-term" if row["source"] == _LONG_TERM_LEASE_SOURCE else "default"
            cases.append(
                pytest.param(
                    basis_key,
                    row,
                    index,
                    id=f"{basis_key}-{row['role']}-{kind}-{index}",
                )
            )
    return cases


def test_reconciliation_matrix_covers_every_included_basis_and_excluded_role() -> None:
    from atlas.research import certificate_verify as verifier

    assert set(verifier._DEBT_ROLE_BASIS) == set(_MATRIX_ROLE_SPECS)
    for aggregate, contained in verifier._DEBT_CONTAINMENT.items():
        assert aggregate in verifier._DEBT_ROLE_BASIS
        assert contained <= set(verifier._DEBT_ROLE_BASIS)
    for aggregate, split in verifier._DEBT_COMPLETE_SPLITS.items():
        assert aggregate in verifier._DEBT_ROLE_BASIS
        assert set(split) <= set(verifier._DEBT_ROLE_BASIS)
    for basis_key, rows in _MATRIX_CASES.items():
        assert basis_key in _MATRIX_BASES
        assert {row["role"] for row in rows} == set(_MATRIX_ROLE_SPECS)
        for row in rows:
            if "aggregate_including_leases" == row["role"] and row["source"] is None:
                assert row["pos"] is not None
                assert row["neg"] is not None


@pytest.mark.parametrize("basis_key,row,index", _matrix_test_cases())
def test_debt_certificate_verifier_reconciliation_matrix(
    basis_key: str, row: dict, index: int
) -> None:
    role = row["role"]
    source = row["source"]
    baseline = _matrix_certificate(basis_key, [])
    _assert_accepted_verification(verify_payload(baseline))
    included_refs = [
        component["evidence_id"]
        for component in baseline["typed_computation"]["aggregation"]["included_components"]
    ]
    if row["pos"] is not None:
        positive = _matrix_excluded(
            role,
            row["pos"],
            evidence_id=f"EV-MATRIX-POS-{basis_key}-{index}",
            source_concept=source,
        )
        report = verify_payload(_matrix_certificate(basis_key, [positive]))
        _assert_accepted_verification(report)
    if row["neg"] is not None or row["neg_updates"]:
        negative_value = row["neg"] if row["neg"] is not None else row["pos"]
        assert negative_value is not None
        negative = _matrix_excluded(
            role,
            negative_value,
            evidence_id=f"EV-MATRIX-NEG-{basis_key}-{index}",
            source_concept=source,
        )
        if row["neg_updates"]:
            negative.update(row["neg_updates"])
        report = verify_payload(_matrix_certificate(basis_key, [negative]))
        _assert_excluded_invalid(
            report,
            row["reason"],
            f"EV-MATRIX-NEG-{basis_key}-{index}",
            included_refs,
        )


def test_debt_certificate_verifier_rejects_split_included_component_bounds() -> None:
    # Round BQ finding 1: a split-included certificate must bound excluded current and
    # noncurrent components against the split, not bypass them.
    included = [
        _synthetic_debt_component(
            "long_term_debt",
            "us-gaap:LongTermDebtNoncurrent",
            "long_term_debt_noncurrent",
            "14320000000",
            "EV-INC-LTNC",
        ),
        _synthetic_debt_component(
            "long_term_debt_current",
            "us-gaap:LongTermDebtCurrent",
            "current_maturities",
            "999000000",
            "EV-INC-LTC",
        ),
        _synthetic_debt_component(
            "commercial_paper",
            "us-gaap:CommercialPaper",
            "commercial_paper",
            "0",
            "EV-INC-CP",
        ),
    ]
    basis = {
        "components": [
            (
                component["concept"],
                component["source_concept"],
                component["aggregation_role"],
                component["value_exact"],
                component["evidence_id"],
            )
            for component in included
        ],
        "total": "15319000000",
    }
    _MATRIX_BASES["finding_one_split"] = basis
    try:
        baseline = _matrix_certificate("finding_one_split", [])
        _assert_accepted_verification(verify_payload(baseline))
        for role, concept, source_concept in (
            ("current_maturities", "long_term_debt_current", "us-gaap:LongTermDebtCurrent"),
            (
                "long_term_debt_noncurrent",
                "long_term_debt",
                "us-gaap:LongTermDebtNoncurrent",
            ),
        ):
            excluded = _matrix_excluded(
                role,
                "20000000000",
                evidence_id=f"EV-FINDING1-{role}",
                source_concept=source_concept,
            )
            report = verify_payload(_matrix_certificate("finding_one_split", [excluded]))
            _assert_excluded_invalid(
                report,
                "contradicts included",
                f"EV-FINDING1-{role}",
                ("EV-INC-LTNC", "EV-INC-LTC"),
            )
        # An excluded component not above the split total remains reconciled.
        compatible = _matrix_excluded(
            "long_term_debt_including_current",
            "15319000000",
            evidence_id="EV-FINDING1-LT-AGG-FIT",
        )
        _assert_accepted_verification(
            verify_payload(_matrix_certificate("finding_one_split", [compatible]))
        )
    finally:
        _MATRIX_BASES.pop("finding_one_split", None)


def test_debt_certificate_verifier_rejects_incompatible_metadata_and_unknown_containment(
    googl_db: Path,
) -> None:
    # Round BQ finding 2: incompatible metadata must not skip comparisons and pass.
    certificate = _googl_certificate(googl_db)
    _assert_accepted_verification(verify_payload(certificate))
    aggregation = certificate["typed_computation"]["aggregation"]
    included = aggregation["included_components"]
    included_refs = [component["evidence_id"] for component in included]
    baseline_current = next(
        component
        for component in aggregation["excluded_components"]
        if component["source_concept"] == "us-gaap:LongTermDebtCurrent"
    )
    current_ref = baseline_current["evidence_id"]
    incompatible_fields = (
        ({"period_end": "2019-12-31"}, "incompatible"),
        ({"unit": "EUR", "currency": "EUR"}, "incompatible"),
        ({"entity_scope": "parent_only"}, "incompatible"),
        ({"accession_number": "0001652044-20-000001"}, "incompatible"),
    )

    def verify_mutated(mutate) -> dict:
        payload = copy.deepcopy(certificate)
        mutate(payload)
        return verify_payload(_refingerprint(payload))

    for updates, reason_fragment in incompatible_fields:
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

        report = verify_mutated(incompatible_current)
        _assert_excluded_invalid(
            report, reason_fragment, current_ref, included_refs
        )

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

        lease_ref = f"EV-INCOMPATIBLE-LEASE-{len(aggregation['excluded_components'])}"
        report = verify_mutated(incompatible_lease)
        _assert_excluded_invalid(report, reason_fragment, lease_ref, included_refs)

    # A lease-inclusive aggregate with a missing source_concept has unknown containment.
    def missing_source_concept(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        component = _excluded_debt_component(
            "debt_including_capital_leases",
            "",
            "aggregate_including_leases",
            "10000000000",
            evidence_id="EV-LEASE-NO-SOURCE",
        )
        component.pop("source_concept", None)
        components.append(component)

    report = verify_mutated(missing_source_concept)
    _assert_excluded_invalid(
        report, "unestablished containment relationship", "EV-LEASE-NO-SOURCE", included_refs
    )

    # The same unknown containment fails against an included reported total aggregate.
    excluded = _matrix_excluded(
        "aggregate_including_leases",
        "900",
        evidence_id="EV-DIRECT-LEASE-NO-SOURCE",
        source_concept="",
    )
    excluded.pop("source_concept", None)
    included_cert = _matrix_certificate("direct_total", [])
    report = verify_payload(_matrix_certificate("direct_total", [excluded]))
    _assert_excluded_invalid(
        report,
        "unestablished containment relationship",
        "EV-DIRECT-LEASE-NO-SOURCE",
        [c["evidence_id"] for c in included_cert["typed_computation"]["aggregation"]["included_components"]],
    )


def test_debt_certificate_verifier_reconciles_equivalent_representations() -> None:
    # Aggregate and complete-split representations of the same debt reconcile exactly.
    def verify_excluded(basis: str, excluded_list: list[dict]) -> dict:
        return verify_payload(_matrix_certificate(basis, excluded_list))

    # Direct total aggregate vs excluded complete decomposition through LT aggregate + ST aggregate.
    complete_aggregate = [
        _matrix_excluded(
            "long_term_debt_including_current", "800", evidence_id="EV-EQ-LT"
        ),
        _matrix_excluded(
            "short_term_borrowings_aggregate", "200", evidence_id="EV-EQ-ST"
        ),
    ]
    _assert_accepted_verification(verify_excluded("direct_total", complete_aggregate))
    mismatched_aggregate = copy.deepcopy(complete_aggregate)
    mismatched_aggregate[1]["value"] = "201"
    mismatched_aggregate[1]["value_exact"] = "201"
    _assert_excluded_invalid(
        verify_excluded("direct_total", mismatched_aggregate),
        "contradicts excluded complete split",
        "EV-EQ-ST",
        ("EV-INC-DIRECT",),
    )

    # Direct total aggregate vs excluded LT split + CP split decomposition.
    complete_split = [
        _matrix_excluded("long_term_debt_noncurrent", "600", evidence_id="EV-EQ-NC"),
        _matrix_excluded("current_maturities", "200", evidence_id="EV-EQ-CUR"),
        _matrix_excluded("commercial_paper", "200", evidence_id="EV-EQ-CP"),
    ]
    _assert_accepted_verification(verify_excluded("direct_total", complete_split))
    mismatched_split = copy.deepcopy(complete_split)
    mismatched_split[2]["value"] = "201"
    mismatched_split[2]["value_exact"] = "201"
    _assert_excluded_invalid(
        verify_excluded("direct_total", mismatched_split),
        "exceeds included reported total-debt aggregate",
        "EV-EQ-CP",
        ("EV-INC-DIRECT",),
    )

    # Included LT aggregate vs excluded complete LT split, and excluded ST split.
    lt_split = [
        _matrix_excluded("long_term_debt_noncurrent", "600", evidence_id="EV-EQ-LTNC"),
        _matrix_excluded("current_maturities", "200", evidence_id="EV-EQ-LTC"),
    ]
    _assert_accepted_verification(verify_excluded("long_term_aggregate", lt_split))
    bad_lt_split = copy.deepcopy(lt_split)
    bad_lt_split[0]["value"] = "601"
    bad_lt_split[0]["value_exact"] = "601"
    _assert_excluded_invalid(
        verify_excluded("long_term_aggregate", bad_lt_split),
        "contradicts excluded complete split",
        "EV-EQ-LTNC",
        ("EV-INC-LT-AGG",),
    )
    st_split = [
        _matrix_excluded("commercial_paper", "40", evidence_id="EV-EQ-CP2"),
        _matrix_excluded("other_short_term_borrowings", "60", evidence_id="EV-EQ-OST"),
    ]
    _assert_accepted_verification(verify_excluded("short_term_aggregate", st_split))
    bad_st_split = copy.deepcopy(st_split)
    bad_st_split[0]["value"] = "41"
    bad_st_split[0]["value_exact"] = "41"
    _assert_excluded_invalid(
        verify_excluded("short_term_aggregate", bad_st_split),
        "contradicts excluded complete split",
        "EV-EQ-CP2",
        ("EV-INC-ST-AGG",),
    )

    # Included ST split vs excluded ST aggregate, both exact and contradictory.
    st_aggregate = _matrix_excluded(
        "short_term_borrowings_aggregate", "100", evidence_id="EV-EQ-ST-AGG"
    )
    _assert_accepted_verification(verify_excluded("short_term_split", [st_aggregate]))
    bad_st_aggregate = copy.deepcopy(st_aggregate)
    bad_st_aggregate["value"] = "99"
    bad_st_aggregate["value_exact"] = "99"
    _assert_excluded_invalid(
        verify_excluded("short_term_split", [bad_st_aggregate]),
        "contradicts included complete short-term split",
        "EV-EQ-ST-AGG",
        ("EV-INC-CP", "EV-INC-OTHER-ST"),
    )


def test_debt_certificate_verifier_enforces_exact_decimal_and_lease_boundaries() -> None:
    # Exact Decimal equality, no tolerance: source-precision normalization is preserved.
    included = _matrix_certificate("long_term_aggregate", [])
    included_refs = [
        component["evidence_id"]
        for component in included["typed_computation"]["aggregation"]["included_components"]
    ]
    exact_current = _matrix_excluded(
        "current_maturities", "800.00", evidence_id="EV-EXACT-CURRENT"
    )
    _assert_accepted_verification(
        verify_payload(_matrix_certificate("long_term_aggregate", [exact_current]))
    )
    over_tiny = _matrix_excluded(
        "current_maturities", "800.0000000001", evidence_id="EV-OVER-TINY"
    )
    _assert_excluded_invalid(
        verify_payload(_matrix_certificate("long_term_aggregate", [over_tiny])),
        "exceeds included long-term debt aggregate",
        "EV-OVER-TINY",
        included_refs,
    )
    for role, source, label in (
        ("aggregate_including_leases", None, "total"),
        ("aggregate_including_leases", _LONG_TERM_LEASE_SOURCE, "long-term"),
    ):
        exact_lease = _matrix_excluded(
            role,
            "800.00",
            evidence_id=f"EV-LEASE-EXACT-{label}",
            source_concept=source,
        )
        _assert_accepted_verification(
            verify_payload(_matrix_certificate("long_term_aggregate", [exact_lease]))
        )
        below_lease = _matrix_excluded(
            role,
            "799.9999999999",
            evidence_id=f"EV-LEASE-BELOW-{label}",
            source_concept=source,
        )
        _assert_excluded_invalid(
            verify_payload(_matrix_certificate("long_term_aggregate", [below_lease])),
            "smaller than included",
            f"EV-LEASE-BELOW-{label}",
            included_refs,
        )


def test_debt_certificate_verifier_googl_excluded_reconciliation_regressions(
    googl_db: Path,
) -> None:
    certificate = _googl_certificate(googl_db)
    baseline = verify_payload(certificate)
    _assert_accepted_verification(baseline)
    aggregation = certificate["typed_computation"]["aggregation"]
    baseline_excluded = aggregation["excluded_components"]
    current_ref = next(
        component["evidence_id"]
        for component in baseline_excluded
        if component["source_concept"] == "us-gaap:LongTermDebtCurrent"
    )
    included_refs = [component["evidence_id"] for component in aggregation["included_components"]]

    def assert_excluded_rejected(mutate, reason: str, excluded_ref: str) -> None:
        payload = copy.deepcopy(certificate)
        mutate(payload)
        report = verify_payload(_refingerprint(payload))
        _assert_excluded_invalid(report, reason, excluded_ref, included_refs)

    def assert_accepted(mutate) -> None:
        payload = copy.deepcopy(certificate)
        mutate(payload)
        _assert_accepted_verification(verify_payload(_refingerprint(payload)))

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

    assert_excluded_rejected(
        lone_current_above, "exceeds included long-term debt aggregate", current_ref
    )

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

    assert_excluded_rejected(
        lone_noncurrent_above,
        "exceeds included long-term debt aggregate",
        "EV-LONE-NONCURRENT-ABOVE",
    )

    # A complete current/noncurrent split that does not reconcile with the included
    # aggregate is rejected; an exact split remains accepted.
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

    assert_excluded_rejected(
        complete_split_mismatch,
        "contradicts excluded complete split",
        "EV-SPLIT-MISMATCH-PASS4",
    )

    def complete_split_match(payload: dict) -> None:
        complete_split_mismatch(payload)
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components[-1]["value"] = "14320000000"
        components[-1]["value_exact"] = "14320000000"

    assert_accepted(complete_split_match)

    # An excluded lease-inclusive aggregate below the included borrowings-only aggregate
    # is rejected for both total and long-term lease-inclusive concepts.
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

    assert_excluded_rejected(
        lease_aggregate_below,
        "is smaller than included borrowings-only total",
        "EV-LEASE-AGGREGATE-BELOW",
    )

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

    assert_excluded_rejected(
        long_term_lease_aggregate_below,
        "is smaller than included long-term borrowings",
        "EV-LT-LEASE-AGGREGATE-BELOW",
    )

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

    def lease_aggregate_equal(payload: dict) -> None:
        components = payload["typed_computation"]["aggregation"]["excluded_components"]
        components.append(
            _excluded_debt_component(
                "debt_including_capital_leases",
                "us-gaap:DebtAndCapitalLeaseObligations",
                "aggregate_including_leases",
                "15319000000",
                evidence_id="EV-LEASE-AGGREGATE-EQUAL",
            )
        )

    assert_accepted(lease_aggregate_equal)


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


def _failed_excluded_detail(report: dict) -> str:
    assert report["level"] == "INVALID"
    excluded_check = next(
        check
        for check in report["checks"]
        if check["check"] == "debt_aggregation_excluded_consistency"
    )
    assert excluded_check["passed"] is False
    detail = str(excluded_check.get("detail") or "")
    assert detail.startswith(_EXCLUDED_CONSISTENCY_FAILURE)
    return detail


def _assert_reconciliation_invalid(
    report: dict,
    reason_fragment: str,
    excluded_refs: tuple[str, ...] | list[str],
    included_refs: tuple[str, ...] | list[str] = (),
) -> str:
    detail = _failed_excluded_detail(report)
    assert reason_fragment in detail
    for ref in excluded_refs:
        assert ref in detail
    for ref in included_refs:
        assert ref in detail
    assert any(
        reason.startswith("debt_aggregation_excluded_consistency:")
        for reason in report["reasons"]
    )
    return detail


def test_debt_certificate_verifier_rejects_round_br_excluded_only_contradictions() -> None:
    # One excluded aggregate and its complete excluded split must agree.
    long_term_conflict = [
        _matrix_excluded(
            "long_term_debt_including_current", "800", evidence_id="EV-BR1-LT"
        ),
        _matrix_excluded(
            "long_term_debt_noncurrent", "600", evidence_id="EV-BR1-LTNC"
        ),
        _matrix_excluded("current_maturities", "300", evidence_id="EV-BR1-CUR"),
    ]
    # Two excluded aggregates conflict with the excluded split of the second aggregate.
    short_term_split_conflict = [
        _matrix_excluded(
            "long_term_debt_including_current", "800", evidence_id="EV-BR2-LT"
        ),
        _matrix_excluded(
            "short_term_borrowings_aggregate", "200", evidence_id="EV-BR2-ST"
        ),
        _matrix_excluded("commercial_paper", "60", evidence_id="EV-BR2-CP"),
        _matrix_excluded(
            "other_short_term_borrowings", "60", evidence_id="EV-BR2-OST"
        ),
    ]
    # An excluded short-term component exceeds the excluded short-term aggregate.
    included_component_conflict = [
        _matrix_excluded(
            "short_term_borrowings_aggregate", "100", evidence_id="EV-BR3-ST"
        ),
        _matrix_excluded(
            "other_short_term_borrowings", "150", evidence_id="EV-BR3-OST"
        ),
    ]
    # Excluded partial components sum above the included total without any excluded
    # aggregate, so overlap and containment establish the contradiction directly.
    partial_sum_conflict = [
        _matrix_excluded(
            "long_term_debt_noncurrent", "900", evidence_id="EV-BR4-LTNC"
        ),
        _matrix_excluded("commercial_paper", "200", evidence_id="EV-BR4-CP"),
    ]
    cases = [
        (
            "direct_total",
            long_term_conflict,
            "contradicts excluded complete split",
            ("EV-BR1-LT", "EV-BR1-LTNC", "EV-BR1-CUR"),
            (),
        ),
        (
            "direct_total",
            short_term_split_conflict,
            "contradicts excluded complete split",
            ("EV-BR2-ST", "EV-BR2-CP", "EV-BR2-OST"),
            (),
        ),
        (
            "long_term_aggregate",
            included_component_conflict,
            "contradicts complete split",
            ("EV-BR3-ST", "EV-BR3-OST"),
            ("EV-INC-CP",),
        ),
        (
            "direct_total",
            partial_sum_conflict,
            "contained components total 1100 exceeds included reported total-debt aggregate 1000",
            ("EV-BR4-LTNC", "EV-BR4-CP"),
            ("EV-INC-DIRECT",),
        ),
    ]
    for basis_key, excluded, reason, excluded_refs, included_refs in cases:
        report = verify_payload(_matrix_certificate(basis_key, excluded))
        detail = _assert_reconciliation_invalid(
            report, reason, excluded_refs, included_refs
        )
        # Every ordering of the same evidence set must produce the same decision.
        for permutation in itertools.permutations(excluded):
            permuted = verify_payload(_matrix_certificate(basis_key, list(permutation)))
            assert _failed_excluded_detail(permuted) == detail


def test_debt_certificate_verifier_reconciliation_is_order_and_representation_invariant() -> None:
    # Nested aggregates and their contained split agree and are counted once, not twice.
    nested_valid = [
        _matrix_excluded(
            "long_term_debt_including_current", "800", evidence_id="EV-INV-LT"
        ),
        _matrix_excluded(
            "long_term_debt_noncurrent", "600", evidence_id="EV-INV-LTNC"
        ),
        _matrix_excluded("current_maturities", "200", evidence_id="EV-INV-CUR"),
        _matrix_excluded(
            "short_term_borrowings_aggregate", "200", evidence_id="EV-INV-ST"
        ),
        _matrix_excluded("commercial_paper", "100", evidence_id="EV-INV-CP"),
        _matrix_excluded(
            "other_short_term_borrowings", "100", evidence_id="EV-INV-OST"
        ),
    ]
    for permutation in itertools.permutations(nested_valid):
        _assert_accepted_verification(
            verify_payload(_matrix_certificate("direct_total", list(permutation)))
        )

    # Included component ordering must not change a valid or invalid decision.
    basis = _MATRIX_BASES["long_term_split"]
    _MATRIX_BASES["included_order"] = {
        "components": tuple(reversed(basis["components"])),
        "total": basis["total"],
    }
    try:
        total = _matrix_excluded("reported_total_debt", "800", evidence_id="EV-ORD-T")
        _assert_accepted_verification(
            verify_payload(_matrix_certificate("long_term_split", [total]))
        )
        _assert_accepted_verification(
            verify_payload(_matrix_certificate("included_order", [total]))
        )
        bad_st = _matrix_excluded(
            "short_term_borrowings_aggregate", "100", evidence_id="EV-ORD-ST"
        )
        normal_detail = _failed_excluded_detail(
            verify_payload(_matrix_certificate("long_term_split", [bad_st]))
        )
        reversed_detail = _failed_excluded_detail(
            verify_payload(_matrix_certificate("included_order", [bad_st]))
        )
        assert normal_detail == reversed_detail
    finally:
        _MATRIX_BASES.pop("included_order", None)

    # Aggregate and complete-split representations of short-term and long-term debt
    # reconcile identically; invalid variants are rejected in both representations.
    accepted_direct = [
        [
            _matrix_excluded(
                "long_term_debt_including_current", "800", evidence_id="EV-REP-LT"
            ),
            _matrix_excluded(
                "short_term_borrowings_aggregate", "200", evidence_id="EV-REP-ST"
            ),
        ],
        [
            _matrix_excluded(
                "long_term_debt_noncurrent", "600", evidence_id="EV-REP-LTNC"
            ),
            _matrix_excluded(
                "current_maturities", "200", evidence_id="EV-REP-CUR"
            ),
            _matrix_excluded("commercial_paper", "100", evidence_id="EV-REP-CP"),
            _matrix_excluded(
                "other_short_term_borrowings", "100", evidence_id="EV-REP-OST"
            ),
        ],
    ]
    for excluded in accepted_direct:
        _assert_accepted_verification(
            verify_payload(_matrix_certificate("direct_total", excluded))
        )

    # Partial non-overlapping components are within the aggregate bound and invalid only
    # when their exact Decimal sum exceeds the aggregate.
    within_bound = [
        _matrix_excluded(
            "long_term_debt_noncurrent", "999.9999999999", evidence_id="EV-TINY-LTNC"
        ),
        _matrix_excluded(
            "commercial_paper", "0.0000000001", evidence_id="EV-TINY-CP"
        ),
    ]
    _assert_accepted_verification(
        verify_payload(_matrix_certificate("direct_total", within_bound))
    )
    over_bound = copy.deepcopy(within_bound)
    over_bound[1]["value"] = "0.0000000002"
    over_bound[1]["value_exact"] = "0.0000000002"
    _assert_reconciliation_invalid(
        verify_payload(_matrix_certificate("direct_total", over_bound)),
        "contained components total 1000.0000000001 exceeds included reported total-debt aggregate 1000",
        ("EV-TINY-LTNC", "EV-TINY-CP"),
        ("EV-INC-DIRECT",),
    )

    # Complete splits must equal their aggregate exactly, in either direction.
    exact_split = [
        _matrix_excluded(
            "long_term_debt_noncurrent", "600.00", evidence_id="EV-EXACT-NC"
        ),
        _matrix_excluded(
            "current_maturities", "200.0000000001", evidence_id="EV-EXACT-CUR"
        ),
    ]
    exact_split[1]["value"] = "200.0000000000"
    exact_split[1]["value_exact"] = "200.0000000000"
    _assert_accepted_verification(
        verify_payload(_matrix_certificate("long_term_aggregate", exact_split))
    )
    over_split = copy.deepcopy(exact_split)
    over_split[1]["value"] = "200.0000000001"
    over_split[1]["value_exact"] = "200.0000000001"
    _assert_reconciliation_invalid(
        verify_payload(_matrix_certificate("long_term_aggregate", over_split)),
        "contradicts excluded complete split",
        ("EV-EXACT-NC", "EV-EXACT-CUR"),
        ("EV-INC-LT-AGG",),
    )

    # An included complete short-term split rejects an excluded aggregate mismatch.
    good_st = _matrix_excluded(
        "short_term_borrowings_aggregate", "100", evidence_id="EV-GOOD-ST"
    )
    _assert_accepted_verification(
        verify_payload(_matrix_certificate("short_term_split", [good_st]))
    )
    bad_st = copy.deepcopy(good_st)
    bad_st["value"] = "100.0000000001"
    bad_st["value_exact"] = "100.0000000001"
    _assert_reconciliation_invalid(
        verify_payload(_matrix_certificate("short_term_split", [bad_st])),
        "contradicts included complete short-term split",
        ("EV-GOOD-ST",),
        ("EV-INC-CP", "EV-INC-OTHER-ST"),
    )

    # A nested excluded aggregate above the total debt root is rejected even without a
    # complete split of that root.
    nested_overshoot = _matrix_excluded(
        "short_term_borrowings_aggregate", "1001", evidence_id="EV-NESTED-OVER"
    )
    _assert_reconciliation_invalid(
        verify_payload(_matrix_certificate("direct_total", [nested_overshoot])),
        "contained components total 1001 exceeds included reported total-debt aggregate 1000",
        ("EV-NESTED-OVER",),
        ("EV-INC-DIRECT",),
    )
