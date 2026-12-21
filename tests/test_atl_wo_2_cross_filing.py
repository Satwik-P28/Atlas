"""ATL-WO-2 acceptance tests: cross-filing contradiction and supersession semantics.

All fixtures are local and synthetic under ``fixtures/evidence_conflict/cases.json``.
The tests avoid symbols added by this work order so the same file runs on base
``276a7946`` and on the changed revision.
"""

from __future__ import annotations

import json
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.cli import main as cli_main
from atlas.core.temporal import (
    PeriodType,
    ReportingPeriod,
    availability_from_date,
    availability_from_instant,
    unknown_availability,
)
from atlas.entities.master import SecurityMaster
from atlas.evidence.kernel import ENGINE_PYTHON, ENGINE_SQL, EvidenceKernel
from atlas.evidence.model import EvidenceRecord
try:  # ATL-WO-1 symbol; absent on base 276a7946.
    from atlas.finance.debt import store_support_records
except ImportError:  # pragma: no cover - only on the unmodified base checkout
    store_support_records = None
from atlas.market.bars import Bar, BarStore
from atlas.mcp.tools import TOOLS, ToolContext
from atlas.open_data.columnar import build_from_archive
from atlas.research.knowledge import KnowledgeEngine
from atlas.storage.db import Database, open_database
from atlas.storage.sources import SourceRegistry, ensure_default_sources
from atlas.terminal import metric_store, read_models
from atlas.terminal.api import create_app

ROOT = Path(__file__).resolve().parents[1]
CASES_FILE = ROOT / "fixtures" / "evidence_conflict" / "cases.json"
AS_OF_AFTER = "2024-09-01T00:00:00Z"
OLD_METRIC_MODEL_VERSION = "atlas.materialized_metrics.v2"
CANDIDATE_FIELDS = {
    "evidence_id",
    "value",
    "value_numeric",
    "value_text",
    "unit",
    "concept",
    "period_start",
    "period_end",
    "source_id",
    "source_concept",
    "accession_number",
    "form_type",
    "filed_date",
    "acceptance_datetime",
    "availability_time",
    "availability_precision",
    "availability_basis",
    "observed_at",
    "ingest_seq",
    "revision_kind",
    "quality",
    "verification",
    "derivation_kind",
    "raw_doc_id",
    "limitations",
}


def _all_cases() -> dict:
    return json.loads(CASES_FILE.read_text(encoding="utf-8"))


def _case(name: str, variant: str | None = None) -> dict:
    payload = _all_cases()
    case = payload["cases"][name]
    if variant is not None:
        case = case["variants"][variant]
    merged = dict(payload["defaults"])
    merged.update({key: value for key, value in case.items() if key != "records"})
    merged["records"] = []
    for record in case["records"]:
        item = dict(payload["defaults"])
        for key, value in case.items():
            if key not in {"records", "variants", "expected", "filing_links"}:
                item[key] = value
        item.update(record)
        merged["records"].append(item)
    return merged


def _availability(spec: dict):
    basis = spec.get("availability_basis") or "test.acceptance"
    if spec.get("availability_precision") != "unknown" and spec.get("availability_date"):
        return availability_from_date(spec["availability_date"], basis)
    if spec.get("availability_precision") == "unknown" or spec.get("availability_time") is None:
        return unknown_availability(basis)
    return availability_from_instant(spec["availability_time"], basis)


def _insert_filings(db: Database, issuer_id: str, records: list[dict], filing_links: dict | None) -> None:
    keys = {record["key"]: record for record in records}
    seen: set[str] = set()
    for index, record in enumerate(records):
        accession = record["accession_number"]
        if accession in seen:
            continue
        seen.add(accession)
        form = record.get("form_type") or "10-Q"
        link_target = None
        if filing_links and record["key"] in filing_links:
            target_key = filing_links[record["key"]]
            link_target = keys.get(target_key, {}).get("accession_number", target_key)
        db.execute(
            "INSERT OR IGNORE INTO filing (filing_id, issuer_id, cik, accession_number, form_type, "
            "filed_date, acceptance_datetime, period_of_report, is_amendment, amends_accession, "
            "is_xbrl, is_inline_xbrl, source_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                f"FIL-{accession}-{index}",
                issuer_id,
                "0000000001",
                accession,
                form,
                record.get("filed_date") or "2024-05-01",
                record.get("availability_time"),
                record.get("period_end"),
                1 if form.strip().upper().endswith("/A") else 0,
                link_target,
                1,
                1,
                "sec-edgar",
            ),
        )


def _seed_market(db: Database, issuer_id: str, market: dict) -> None:
    master = SecurityMaster(db)
    master.ensure_venue("XNAS", "Nasdaq")
    security = master.ensure_security(issuer_id, class_designation="common stock", currency="USD")
    listing = master.ensure_listing(security, "XNAS", valid_from="2020-01-01", is_primary=True)
    master.assign_ticker(
        listing, str(market.get("ticker") or "SYN"), valid_from="2020-01-01",
        confidence=1.0, status="confirmed", source_id="sec-edgar",
    )
    SourceRegistry(db).ensure_custom(
        "Deterministic synthetic test market seed", kind="synthetic",
        source_id="test-market-seed",
        notes="Synthetic deterministic price seed for ATL-WO-2 regression tests; not market data.",
    )
    price = Decimal(str(market.get("price") or "10"))
    session_date = str(market.get("session_date") or "2024-08-30")
    BarStore(db).ingest([
        Bar(
            security_id=security, mic="XNAS", ts_utc=f"{session_date}T20:00:00Z",
            open=price, high=price, low=price, close=price, volume=Decimal("1000000"),
            currency="USD", source_id="test-market-seed",
            observed_at=f"{session_date}T21:00:00Z",
        )
    ])


def _seed(db: Database, case_name: str, variant: str | None = None) -> dict:
    ensure_default_sources(db)
    case = _case(case_name, variant)
    master = SecurityMaster(db)
    issuer_id = master.register_issuer(
        legal_name=f"Synthetic {case_name}",
        cik="0000000001",
        entity_type="corporation",
        source_id="sec-edgar",
    )
    _insert_filings(db, issuer_id, case["records"], case.get("filing_links"))
    kernel = EvidenceKernel(db)
    keys: dict[str, EvidenceRecord] = {}
    outcomes: dict[str, object] = {}
    for spec in case["records"]:
        start = spec.get("period_start")
        period_type = spec.get("period_type") or ("duration" if start else "instant")
        period = ReportingPeriod(
            end=date.fromisoformat(spec["period_end"]),
            start=date.fromisoformat(start) if start else None,
            fiscal_year=spec.get("fiscal_year"),
            fiscal_period=spec.get("fiscal_period"),
            period_type=PeriodType(period_type),
        )
        record = EvidenceRecord.build(
            entity_id=issuer_id,
            entity_kind="issuer",
            concept=spec["concept"],
            source_id=spec.get("source_id") or "sec-edgar",
            unit=spec.get("unit") or "USD",
            availability=_availability(spec),
            period=period,
            value=Decimal(str(spec["value"])),
            revision_kind=spec.get("revision_kind") or "original",
            quality=spec.get("quality") or "verified",
            verification=spec.get("verification") or "source_primary",
            source_dataset="sec_companyfacts",
            taxonomy=spec.get("taxonomy"),
            source_concept=spec.get("source_concept"),
            accession_number=spec["accession_number"],
            form_type=spec.get("form_type"),
            filed_date=spec.get("filed_date"),
            accepted_at=spec.get("availability_time"),
            observed_at=spec.get("observed_at"),
        )
        if spec.get("supersedes_key"):
            record.supersedes = keys[spec["supersedes_key"]].evidence_id
        outcome = kernel.ingest(record)
        keys[spec["key"]] = record
        outcomes[spec["key"]] = outcome
    if case.get("debt_support") and store_support_records is not None:
        store_support_records(
            db, entity_id=issuer_id, source_id="sec-edgar", records=case["debt_support"]
        )
    if case.get("market"):
        _seed_market(db, issuer_id, case["market"])
    return {"case": case, "issuer_id": issuer_id, "kernel": kernel, "keys": keys, "outcomes": outcomes}


def _edges(db: Database, keys: dict[str, EvidenceRecord]) -> list[list[str]]:
    reverse = {record.evidence_id: key for key, record in keys.items()}
    rows = db.query(
        "SELECT superseded_id, superseding_id, reason FROM evidence_supersession "
        "ORDER BY superseded_id, superseding_id"
    )
    return sorted(
        [reverse[row["superseded_id"]], reverse[row["superseding_id"]], row["reason"]]
        for row in rows
    )


def _summary(result) -> dict:
    return {
        "facts": sorted(
            (
                fact.concept,
                fact.value,
                fact.evidence_id,
                fact.revision_count,
                tuple(fact.quality_flags),
                tuple(fact.superseded_versions),
            )
            for fact in result.facts
        ),
        "contradictions": sorted(
            (
                item["reason_code"],
                item["conflict_kind"],
                tuple(item["values"]),
                tuple(item["evidence_ids"]),
                item["selected"],
                tuple(
                    (
                        candidate["evidence_id"],
                        candidate["value"],
                        candidate["accession_number"],
                        candidate["form_type"],
                    )
                    for candidate in item["candidates"]
                ),
            )
            for item in result.contradictions
        ),
        "supersessions": sorted(
            (
                item["reason"],
                item["evidence_kind"],
                item["predecessor"]["evidence_id"],
                item["successor"]["evidence_id"],
            )
            for item in result.supersessions
        ),
        "excluded_not_yet_available": result.excluded_not_yet_available,
        "excluded_unknown_availability": result.excluded_unknown_availability,
        "policy": result.policy,
    }


def _assert_case_conflict_metadata(db: Database, seeded: dict) -> None:
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(
        seeded["issuer_id"], expected.get("as_of", AS_OF_AFTER)
    )
    items = sorted(result.contradictions, key=lambda item: item["concept"])
    assert len(items) == expected["availability_counts"]["contradictions"]
    assert sorted({item["reason_code"] for item in items}) == sorted(expected["reason_codes"])
    assert all(item["selected"] == expected["selected"] for item in items)
    assert sorted({item["conflict_kind"] for item in items}) == sorted(
        expected["conflict_kinds"].values()
        if "conflict_kinds" in expected
        else {expected["conflict_kind"]}
    )
    if "conflict_kinds" in expected:
        assert {item["concept"]: item["conflict_kind"] for item in items} == expected["conflict_kinds"]
    assert sorted({value for item in items for value in item["values"]}) == sorted(expected["values"])
    assert sorted({accession for item in items for accession in item["accessions"]}) == sorted(
        expected["candidate_accessions"]
    )
    conflict_concepts = {item["concept"] for item in items}
    expected_evidence = sorted(
        expected["evidence_ids"][key]
        for key, record in seeded["keys"].items()
        if record.concept in conflict_concepts
    )
    assert sorted(
        evidence_id for item in items for evidence_id in item["evidence_ids"]
    ) == expected_evidence
    for item in items:
        assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == sorted(
            item["accessions"]
        )
        for candidate in item["candidates"]:
            assert CANDIDATE_FIELDS <= set(candidate)
            assert candidate["accession_number"] in expected["candidate_accessions"]


def _file_db(tmp_path: Path, name: str = "atlas.db") -> tuple[Database, Path]:
    path = tmp_path / name
    db = Database(path)
    db.migrate()
    return db, path


def _expected_variants():
    payload = _all_cases()
    for name, case in payload["cases"].items():
        if "variants" in case:
            for variant in case["variants"]:
                yield name, variant
        else:
            yield name, None


def test_t_fixture_evidence_ids_and_availability_counts():
    for name, variant in _expected_variants():
        memory = Database(":memory:")
        try:
            memory.migrate()
            seeded = _seed(memory, name, variant)
            expected = seeded["case"]["expected"]
            assert expected.get("evidence_ids") == {
                key: record.evidence_id for key, record in seeded["keys"].items()
            }, (name, variant)
            as_of = expected.get("as_of", AS_OF_AFTER)
            result = seeded["kernel"].as_of(seeded["issuer_id"], as_of)
            counts = {
                "records": len(seeded["keys"]),
                "facts": len(result.facts),
                "contradictions": len(result.contradictions),
                "excluded_not_yet_available": result.excluded_not_yet_available,
                "excluded_unknown_availability": result.excluded_unknown_availability,
            }
            assert expected.get("availability_counts") == counts, (name, variant)
        finally:
            memory.close()


# --------------------------------------------------------------------------- #
# Kernel acceptance tests
# --------------------------------------------------------------------------- #
def test_t_cross_filing_kernel(db):
    seeded = _seed(db, "cross_filing_originals")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    kernel, issuer_id = seeded["kernel"], seeded["issuer_id"]
    before = kernel.as_of(issuer_id, expected["before_as_of"], concepts=["revenue"])
    assert [fact.value for fact in before.facts] == [expected["before_value"]]
    assert before.excluded_not_yet_available == expected["before_excluded_not_yet_available"]
    for engine in (ENGINE_PYTHON, ENGINE_SQL):
        after = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"], engine=engine)
        assert after.facts == []
        assert len(after.contradictions) == 1
        item = after.contradictions[0]
        assert item["reason_code"] == "conflicting"
        assert item["conflict_kind"] == "cross_filing"
        assert item["selected"] is None
        assert item["values"] == expected["values"]
        assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == expected["candidate_accessions"]
        assert sorted(item["accessions"]) == expected["candidate_accessions"]
        assert sorted(item["form_types"]) == ["10-K", "10-Q"]
        assert sorted(item["evidence_ids"]) == sorted(record.evidence_id for record in seeded["keys"].values())
        for candidate in item["candidates"]:
            assert CANDIDATE_FIELDS <= set(candidate)
            assert candidate["filed_date"] and candidate["availability_time"]


def test_t_same_filing_conflict(db):
    """Section 3.4 rule 3 / done criterion 6: same-filing tips report same_filing."""
    seeded = _seed(db, "same_filing_conflict")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    kernel, issuer_id, keys = seeded["kernel"], seeded["issuer_id"], seeded["keys"]
    assert len(keys) == 2
    for engine in (ENGINE_PYTHON, ENGINE_SQL):
        result = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"], engine=engine)
        assert result.policy == "atlas.select.point_in_time.v3"
        assert result.facts == []
        assert result.supersessions == []
        assert len(result.contradictions) == 1
        item = result.contradictions[0]
        assert item["reason_code"] == "conflicting"
        assert item["conflict_kind"] == "same_filing"
        assert item["selected"] is None
        assert item["concept"] == "revenue"
        assert item["period_start"] == "2024-01-01"
        assert item["period_end"] == "2024-03-31"
        assert item["unit"] == "USD"
        assert item["time"] == "2024-05-01T16:05:12Z"
        assert item["values"] == expected["values"]
        assert item["evidence_ids"] == sorted(record.evidence_id for record in keys.values())
        assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == expected["candidate_accessions"]
        assert item["accessions"] == ["A1"]
        assert item["form_types"] == ["10-Q"]
        assert item["note"] == "conflicting assertions are unresolved; no value is selected"
        assert sorted(candidate["value"] for candidate in item["candidates"]) == expected["values"]
        assert sorted(candidate["evidence_id"] for candidate in item["candidates"]) == item["evidence_ids"]
        for candidate in item["candidates"]:
            assert CANDIDATE_FIELDS <= set(candidate)
            assert candidate["accession_number"] == "A1"
            assert candidate["form_type"] == "10-Q"
            assert candidate["filed_date"] == "2024-05-01"
            assert candidate["availability_time"] == "2024-05-01T16:05:12Z"
            assert candidate["revision_kind"] == "original"
            assert candidate["quality"] == "suspect"
    for record in keys.values():
        assert kernel.get(record.evidence_id).evidence_id == record.evidence_id


def test_t_same_instant_kernel(db):
    seeded = _seed(db, "same_instant_originals")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "same_instant"
    assert item["selected"] is None
    assert item["values"] == expected["values"]
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == expected["candidate_accessions"]


@pytest.mark.parametrize("variant", ["filing_only", "record_only", "both_agree"])
def test_t_amend_link_kernel(db, variant):
    seeded = _seed(db, "amendment_linked", variant)
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    kernel, issuer_id, keys = seeded["kernel"], seeded["issuer_id"], seeded["keys"]
    before = kernel.as_of(issuer_id, "2024-06-01T00:00:00Z", concepts=["revenue"])
    assert [fact.value for fact in before.facts] == [expected["before_value"]]
    assert before.excluded_not_yet_available == 1
    for engine in (ENGINE_PYTHON, ENGINE_SQL):
        after = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"], engine=engine)
        assert after.contradictions == []
        assert len(after.facts) == 1
        fact = after.facts[0]
        assert fact.value == expected["selected"]
        assert fact.evidence_id == keys["A2"].evidence_id
        assert fact.superseded_versions == [keys["A1"].evidence_id]
        assert sorted(item["value"] for item in fact.superseded_assertions) == ["100"]
        assert len(after.supersessions) == 1
        edge = after.supersessions[0]
        assert edge["reason"] == "amendment_of_A1"
        assert edge["evidence_kind"] == expected["evidence_kind"]
        assert edge["predecessor"]["evidence_id"] == keys["A1"].evidence_id
        assert edge["successor"]["evidence_id"] == keys["A2"].evidence_id
        assert kernel.get(keys["A1"].evidence_id).evidence_id == keys["A1"].evidence_id
        assert kernel.get(keys["A2"].evidence_id).evidence_id == keys["A2"].evidence_id


def test_t_link_conflict_kernel(db):
    seeded = _seed(db, "amendment_linked", "both_disagree")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    issues = db.query("SELECT code FROM data_quality_issue WHERE code = ?", ("conflicting_supersession_targets",))
    assert issues
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "unresolved_revision"
    assert item["selected"] is None
    assert item["values"] == expected["values"]
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == expected["candidate_accessions"]


def test_t_amend_no_link_kernel(db):
    seeded = _seed(db, "amendment_no_link")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "unresolved_revision"
    assert item["selected"] is None
    assert item["values"] == expected["values"]


def _link_probe_environment(db):
    ensure_default_sources(db)
    issuer_id = SecurityMaster(db).register_issuer(
        legal_name="Link Probe Co",
        cik="0000000099",
        entity_type="corporation",
        source_id="sec-edgar",
    )
    kernel = EvidenceKernel(db)

    def build(concept, value, accession, form, available, revision_kind="original"):
        return EvidenceRecord.build(
            entity_id=issuer_id,
            entity_kind="issuer",
            concept=concept,
            source_id="sec-edgar",
            unit="USD",
            availability=availability_from_instant(available, "test.acceptance"),
            period=ReportingPeriod(
                end=date(2024, 3, 31),
                start=date(2024, 1, 1),
                fiscal_year=2024,
                fiscal_period="Q1",
                period_type=PeriodType("duration"),
            ),
            value=Decimal(str(value)),
            revision_kind=revision_kind,
            quality="verified",
            verification="source_primary",
            source_dataset="sec_companyfacts",
            accession_number=accession,
            form_type=form,
            filed_date=available[:10],
            accepted_at=available,
            observed_at=available,
        )

    return kernel, issuer_id, build


def test_t_supersession_target_not_found(db):
    """Section 3.2 condition 5: dangling record.supersedes stays stored and conflicts."""
    kernel, issuer_id, build = _link_probe_environment(db)
    original = build("revenue", "100", "A1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(original)
    amendment = build(
        "revenue", "90", "A2", "10-Q/A", "2024-08-15T20:31:44Z", revision_kind="amendment"
    )
    amendment.supersedes = "EV-doesnotexist"
    outcome = kernel.ingest(amendment)
    assert outcome.inserted
    assert outcome.superseded == []
    assert [issue["code"] for issue in outcome.issues] == ["supersession_target_not_found"]
    stored = kernel.get(amendment.evidence_id)
    assert stored.supersedes is None
    issues = db.query(
        "SELECT scope, subject_id, code, detail FROM data_quality_issue WHERE subject_id = ?",
        (amendment.evidence_id,),
    )
    assert len(issues) == 1
    assert issues[0]["scope"] == "ingestion"
    assert issues[0]["code"] == "supersession_target_not_found"
    assert "EV-doesnotexist" in issues[0]["detail"]
    result = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    assert len(result.contradictions) == 1
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "unresolved_revision"
    assert item["selected"] is None
    assert item["values"] == ["100", "90"]
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == ["A1", "A2"]


def test_t_supersession_target_invalid(db):
    """Section 3.2 condition 5: a link to an out-of-lineage record records an issue."""
    kernel, issuer_id, build = _link_probe_environment(db)
    original = build("revenue", "100", "A1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(original)
    outside = build("net_income", "50", "B1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(outside)
    amendment = build(
        "revenue", "90", "A2", "10-Q/A", "2024-08-15T20:31:44Z", revision_kind="amendment"
    )
    amendment.supersedes = outside.evidence_id
    outcome = kernel.ingest(amendment)
    assert outcome.inserted
    assert outcome.superseded == []
    assert [issue["code"] for issue in outcome.issues] == ["supersession_target_invalid"]
    stored = kernel.get(amendment.evidence_id)
    assert stored.supersedes == outside.evidence_id
    issues = db.query(
        "SELECT scope, subject_id, code, detail FROM data_quality_issue WHERE subject_id = ?",
        (amendment.evidence_id,),
    )
    assert len(issues) == 1
    assert issues[0]["scope"] == "ingestion"
    assert issues[0]["code"] == "supersession_target_invalid"
    assert outside.evidence_id in issues[0]["detail"]
    result = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    assert len(result.contradictions) == 1
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "unresolved_revision"
    assert item["selected"] is None
    assert item["values"] == ["100", "90"]
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == ["A1", "A2"]


def test_t_amend_same_value_control(db):
    seeded = _seed(db, "amendment_same_value")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.contradictions == []
    assert len(result.facts) == 1
    fact = result.facts[0]
    assert fact.value == expected["selected"]
    assert fact.accession_number == expected["selected_accession"]
    assert fact.revision_count == 2
    assert fact.superseded_versions == []


def test_t_restatement_link_positive_contract_shape(db):
    seeded = _seed(db, "restatement_linked")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.contradictions == []
    fact = result.facts[0]
    assert fact.value == expected["selected"]
    assert sorted(item["value"] for item in fact.superseded_assertions) == ["100"]
    assert sorted(item["value"] for item in fact.superseded_assertions + [{"value": fact.value}]) == ["100", "90"]
    assert result.supersessions[0]["reason"] == "restatement_of_A1"
    assert result.supersessions[0]["evidence_kind"] == expected["evidence_kind"]
    before = seeded["kernel"].as_of(seeded["issuer_id"], "2024-06-01T00:00:00Z", concepts=["revenue"])
    assert [item.value for item in before.facts] == ["100"]


def test_t_unknown_availability(db):
    seeded = _seed(db, "unknown_availability")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    kernel, issuer_id = seeded["kernel"], seeded["issuer_id"]
    default = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"])
    assert default.contradictions == []
    assert [fact.value for fact in default.facts] == [expected["default_selected"]]
    assert default.excluded_unknown_availability == expected["default_excluded_unknown"]
    included = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"], include_unknown=True)
    assert included.facts == []
    assert len(included.contradictions) == 1
    item = included.contradictions[0]
    assert item["conflict_kind"] == expected["include_unknown_conflict_kind"]
    assert item["values"] == expected["include_unknown_values"]
    assert item["selected"] is None
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == ["A1", "A2"]
    sql_included = kernel.as_of(
        issuer_id, AS_OF_AFTER, concepts=["revenue"], include_unknown=True, engine=ENGINE_SQL
    )
    assert _summary(sql_included) == _summary(included)


def test_t_backfill_ingest_order(db):
    seeded = _seed(db, "backfill_ingest_order")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "cross_filing"
    assert item["selected"] is None
    assert item["values"] == expected["values"]


def test_t_amend_early_availability(db):
    seeded = _seed(db, "amendment_early_availability")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "unresolved_revision"
    assert item["selected"] is None
    assert item["values"] == expected["values"]


def test_t_multi_amend_chain(db):
    seeded = _seed(db, "amendment_chain")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.contradictions == []
    fact = result.facts[0]
    assert fact.value == expected["selected"]
    assert fact.revision_count == 3
    assert sorted(item["value"] for item in fact.superseded_assertions) == expected["superseded_values"]
    assert len(result.supersessions) == 2
    assert sorted(edge["reason"] for edge in result.supersessions) == ["amendment_of_A1", "amendment_of_A2"]
    assert not any(
        edge["predecessor"]["accession_number"] == "A1" and edge["successor"]["accession_number"] == "A3"
        for edge in result.supersessions
    )


def test_t_competing_amendments(db):
    seeded = _seed(db, "competing_amendments")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    result = seeded["kernel"].as_of(seeded["issuer_id"], AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["conflict_kind"] == "cross_filing"
    assert item["conflict_kind"] != "unresolved_revision"
    assert item["selected"] is None
    assert item["values"] == expected["values"]
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == expected["candidate_accessions"]
    assert len(result.supersessions) == 2


def test_t_date_precision_amendment(db):
    seeded = _seed(db, "date_precision_amendment")
    expected = seeded["case"]["expected"]
    assert _edges(db, seeded["keys"]) == expected["edges"]
    kernel, issuer_id = seeded["kernel"], seeded["issuer_id"]
    morning = kernel.as_of(issuer_id, "2024-08-15T12:00:00Z", concepts=["revenue"])
    assert [fact.value for fact in morning.facts] == [expected["morning"]]
    assert morning.excluded_not_yet_available == 1
    evening = kernel.as_of(issuer_id, "2024-08-15T23:59:59Z", concepts=["revenue"])
    assert [fact.value for fact in evening.facts] == [expected["end_of_day"]]
    assert evening.supersessions[0]["reason"] == "amendment_of_A1"


def test_t_sql_parity_all_fixtures(db):
    cases = [
        ("cross_filing_originals", None, AS_OF_AFTER, False),
        ("same_instant_originals", None, AS_OF_AFTER, False),
        ("same_filing_conflict", None, AS_OF_AFTER, False),
        ("amendment_linked", "filing_only", AS_OF_AFTER, False),
        ("amendment_linked", "record_only", AS_OF_AFTER, False),
        ("amendment_linked", "both_agree", AS_OF_AFTER, False),
        ("amendment_linked", "both_disagree", AS_OF_AFTER, False),
        ("amendment_no_link", None, AS_OF_AFTER, False),
        ("amendment_same_value", None, AS_OF_AFTER, False),
        ("restatement_linked", None, AS_OF_AFTER, False),
        ("unknown_availability", None, AS_OF_AFTER, True),
        ("backfill_ingest_order", None, AS_OF_AFTER, False),
        ("amendment_early_availability", None, AS_OF_AFTER, False),
        ("amendment_chain", None, AS_OF_AFTER, False),
        ("competing_amendments", None, AS_OF_AFTER, False),
        ("date_precision_amendment", None, "2024-08-15T23:59:59Z", False),
        ("unchanged_reassertion", None, AS_OF_AFTER, False),
        ("production_conflict", None, AS_OF_AFTER, False),
    ]
    for case_name, variant, as_of, include_unknown in cases:
        memory = Database(":memory:")
        try:
            memory.migrate()
            seeded = _seed(memory, case_name, variant)
            python = seeded["kernel"].as_of(
                seeded["issuer_id"], as_of, include_unknown=include_unknown, engine=ENGINE_PYTHON
            )
            sql = seeded["kernel"].as_of(
                seeded["issuer_id"], as_of, include_unknown=include_unknown, engine=ENGINE_SQL
            )
            assert _summary(sql) == _summary(python), (case_name, variant)
        finally:
            memory.close()


# --------------------------------------------------------------------------- #
# Columnar parity and restatement report
# --------------------------------------------------------------------------- #
def _write_columnar(tmp_path: Path, observations: list[dict]) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    archive = tmp_path / "companyfacts.zip"
    payload = {
        "cik": 1,
        "entityName": "Synthetic Conflict Co",
        "facts": {"us-gaap": {"Revenues": {"units": {"USD": observations}}}},
    }
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("CIK0000000001.json", json.dumps(payload))
    root = tmp_path / "columnar"
    build_from_archive(archive, root, snapshot_id="synthetic", bucket_count=2)
    return root


def test_t_columnar_parity_and_restatement_report(tmp_path):
    observations = [
        {"end": "2024-03-31", "start": "2024-01-01", "val": 100, "accn": "A1", "fy": 2024, "fp": "Q1", "form": "10-Q", "filed": "2024-05-01"},
        {"end": "2024-03-31", "start": "2024-01-01", "val": 90, "accn": "A2", "fy": 2024, "fp": "Q1", "form": "10-Q/A", "filed": "2024-08-15"},
    ]
    cross_root = _write_columnar(tmp_path / "cross", observations[:1] + [{**observations[1], "form": "10-Q"}])
    from atlas.open_data.columnar import ColumnarEvidence

    columnar = ColumnarEvidence(cross_root)
    try:
        statement = columnar.statement("1", as_of=AS_OF_AFTER)
        assert statement["selection_policy"] == "atlas.select.point_in_time.v3"
        assert "revenue" not in statement["concepts"]
        assert "revenue" not in statement["evidence"]
        assert statement["contradictions"]
        item = statement["contradictions"][0]
        assert item["reason_code"] == "conflicting"
        assert item["conflict_kind"] == "cross_filing"
        assert item["selected"] is None
        assert item["values"] == ["100", "90"]
        assert item["accessions"] == ["A1", "A2"]
        assert len(item["candidates"]) == 2
    finally:
        columnar.close()

    columnar = ColumnarEvidence(cross_root)
    parity_db = tmp_path / "parity.db"
    try:
        columnar.materialize("1", parity_db, snapshot_id="synthetic")
    finally:
        columnar.close()
    db = open_database(parity_db)
    try:
        kernel_result = EvidenceKernel(db).as_of("ISS-CIK0000000001", AS_OF_AFTER, concepts=["revenue"])
        assert kernel_result.facts == []
        assert kernel_result.contradictions[0]["conflict_kind"] == "cross_filing"
        assert kernel_result.contradictions[0]["values"] == ["100", "90"]
    finally:
        db.close()

    unlinked_root = _write_columnar(tmp_path / "unlinked", observations)
    columnar = ColumnarEvidence(unlinked_root)
    try:
        statement = columnar.statement("1", as_of=AS_OF_AFTER)
        assert statement["contradictions"][0]["conflict_kind"] == "unresolved_revision"
        assert "revenue" not in statement["concepts"]
        report = columnar.restatement_report("1")
        assert report["findings"]
        assert report["findings"][0]["category"] != "amendment_revision"
        assert report["findings"][0]["category"] == "unresolved_revision"
    finally:
        columnar.close()


def test_t_columnar_linked_amendment_parity(tmp_path):
    from atlas.open_data.columnar import ColumnarEvidence

    observations = [
        {"end": "2024-03-31", "start": "2024-01-01", "val": 100, "accn": "A1", "fy": 2024, "fp": "Q1", "form": "10-Q", "filed": "2024-05-01"},
        {"end": "2024-03-31", "start": "2024-01-01", "val": 90, "accn": "A2", "fy": 2024, "fp": "Q1", "form": "10-Q/A", "filed": "2024-08-15", "amendsAccession": "A1"},
    ]
    root = _write_columnar(tmp_path / "linked", observations)
    columnar = ColumnarEvidence(root)
    try:
        statement = columnar.statement("1", as_of=AS_OF_AFTER)
        assert statement["concepts"]["revenue"] == "90"
        assert statement["contradictions"] == []
        assert len(statement["supersessions"]) == 1
        assert statement["supersessions"][0]["evidence_kind"] == "filing.amends_accession"
        report = columnar.restatement_report("1")
        assert report["findings"]
        assert report["findings"][0]["category"] == "amendment_revision"
        assert report["findings"][0]["evidence_status"] == "evidenced_target_link"
    finally:
        columnar.close()
    parity_db = tmp_path / "linked_parity.db"
    columnar = ColumnarEvidence(root)
    try:
        columnar.materialize("1", parity_db, snapshot_id="synthetic")
    finally:
        columnar.close()
    db = open_database(parity_db)
    try:
        result = EvidenceKernel(db).as_of("ISS-CIK0000000001", AS_OF_AFTER, concepts=["revenue"])
        assert result.contradictions == []
        assert len(result.facts) == 1
        assert result.facts[0].value == "90"
        assert len(result.supersessions) == 1
        assert result.supersessions[0]["evidence_kind"] == "filing.amends_accession"
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Production API: statements, metrics, evidence, revisions, cache, CLI/MCP
# --------------------------------------------------------------------------- #
@pytest.fixture()
def conflict_terminal(tmp_path):
    db, path = _file_db(tmp_path, "conflict.db")
    seeded = _seed(db, "production_conflict")
    db.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    return {"client": client, "path": path, "seeded": seeded}


def test_t_statements_and_metrics_conflict(conflict_terminal):
    client = conflict_terminal["client"]
    seeded = conflict_terminal["seeded"]
    expected = seeded["case"]["expected"]
    keys = seeded["keys"]

    statements = client.get(
        f"/api/companies/{seeded['issuer_id']}/statements"
        f"?statement=income&period=FY&as_of={AS_OF_AFTER}"
    ).json()
    assert statements["policy"] == "atlas.select.point_in_time.v3"
    revenue_row = next(row for row in statements["rows"] if row["concept"] == "revenue")
    cell = revenue_row["cells"][0]
    assert cell["value"] is None
    assert cell["status"] == "missing"
    assert cell["missing"] is True
    assert cell["reason_code"] == "conflicting"
    assert cell["conflict_kind"] == "cross_filing"
    assert cell["evidence_id"] is None
    assert cell["accession_number"] is None
    assert cell["form_type"] is None
    assert cell["revision_kind"] is None
    assert "conflicting_evidence" in cell["flags"]
    assert sorted(candidate["accession_number"] for candidate in cell["candidates"]) == expected["candidate_accessions"]
    assert sorted(cell["evidence_ids"]) == sorted([keys["R1"].evidence_id, keys["R2"].evidence_id])
    assert statements["contradictions"][0]["conflict_kind"] == "cross_filing"
    assert "supersessions" in statements

    metrics = client.get(
        f"/api/companies/{seeded['issuer_id']}/metrics?as_of={AS_OF_AFTER}"
    ).json()
    assert metrics["policy"] == "atlas.select.point_in_time.v3"
    revenue = metrics["metrics"]["revenue"]
    assert set(revenue) == {
        "key", "label", "status", "value", "text", "unit", "kind", "reason_code",
        "conflict_kind", "evidence_ids", "candidates", "missing_inputs", "period_end", "source",
    }
    assert revenue["status"] == "missing"
    assert revenue["value"] is None
    assert revenue["text"] is None
    assert revenue["unit"] is None
    assert revenue["kind"] == "source_observation"
    assert revenue["reason_code"] == "conflicting"
    assert revenue["conflict_kind"] == "cross_filing"
    assert revenue["missing_inputs"] == [{"key": "revenue", "reason_code": "conflicting"}]
    assert sorted(candidate["accession_number"] for candidate in revenue["candidates"]) == expected["candidate_accessions"]
    assert sorted(revenue["evidence_ids"]) == sorted([keys["R1"].evidence_id, keys["R2"].evidence_id])
    for key in ("gross_margin", "operating_margin", "net_margin", "ev_revenue", "revenue_growth"):
        assert metrics["metrics"][key]["status"] == "missing"
        assert metrics["metrics"][key]["value"] is None
        assert metrics["metrics"][key]["reason_code"] == "conflicting"
        assert {"key": "revenue", "reason_code": "conflicting"} in metrics["metrics"][key]["missing_inputs"]
        assert key in metrics["missing"]
    assert "revenue" in metrics["missing"]
    assert metrics["metrics"]["assets"]["value"] == expected["unrelated_valid"]["assets"]
    assert metrics["contradictions"][0]["conflict_kind"] == "cross_filing"
    assert "supersessions" in metrics

    for evidence_id in (keys["R1"].evidence_id, keys["R2"].evidence_id):
        evidence = client.get(f"/api/evidence/{evidence_id}").json()
        assert evidence["record"]["evidence_id"] == evidence_id
        assert "raw_doc_id" in evidence["record"]
        assert evidence["conflict_status"] == "conflicting"
        assert len(evidence["revision_chain"]) >= 2

    revisions = client.get(f"/api/companies/{seeded['issuer_id']}/revisions").json()
    revision_ids = {row["evidence_id"] for row in revisions["revisions"]}
    assert {keys["R1"].evidence_id, keys["R2"].evidence_id} <= revision_ids
    revenue_revisions = [row for row in revisions["revisions"] if row["concept"] == "revenue"]
    assert len(revenue_revisions) == 2
    for row in revenue_revisions:
        assert row["value"] in {"100", "90"}
        assert row["unit"] == "USD"
        assert row["accession_number"] in {"A1", "A2"}
        assert row["form_type"] in {"10-Q", "10-K"}
        assert row["availability_time"]
        assert row["revision_kind"] == "original"


def test_t_cash_conflict_top_missing_and_ev_propagation(tmp_path):
    db, path = _file_db(tmp_path, "cash_conflict.db")
    try:
        seeded = _seed(db, "cash_conflict")
    finally:
        db.close()
    expected = seeded["case"]["expected"]
    client = TestClient(create_app(path), raise_server_exceptions=False)
    payload = client.get(
        f"/api/companies/{seeded['issuer_id']}/metrics?as_of={AS_OF_AFTER}"
    ).json()
    metrics = payload["metrics"]

    cash = metrics["cash_and_equivalents"]
    assert cash["status"] == "missing"
    assert cash["reason_code"] == "conflicting"
    assert cash["conflict_kind"] == expected["conflict_kind"]
    assert cash["value"] is None
    assert set(payload["missing"]) == set(expected["missing_keys"])
    assert "cash_and_equivalents" in payload["missing"]
    assert "ev" in payload["missing"] and "ev_revenue" in payload["missing"]

    ev = metrics["ev"]
    assert ev["status"] == "missing"
    assert ev["reason_code"] == "conflicting"
    assert ev["conflict_kind"] == expected["conflict_kind"]
    assert ev["value"] is None
    assert {"key": "cash_and_equivalents", "reason_code": "conflicting"} in ev["missing_inputs"]
    assert "cash_and_equivalents" in payload["missing"]

    ev_revenue = metrics["ev_revenue"]
    assert ev_revenue["status"] == "missing"
    assert ev_revenue["reason_code"] == "conflicting"
    assert ev_revenue["conflict_kind"] == expected["conflict_kind"]
    assert ev_revenue["value"] is None
    assert {"key": "ev", "reason_code": "conflicting"} in ev_revenue["missing_inputs"]
    assert {"key": "cash_and_equivalents", "reason_code": "conflicting"} in ev_revenue["missing_inputs"]
    assert metrics["market_cap"]["value"] == pytest.approx(expected["unrelated_valid"]["market_cap"])
    assert metrics["total_debt"]["value"] == pytest.approx(expected["unrelated_valid"]["total_debt"])
    assert metrics["assets"]["value"] == pytest.approx(expected["unrelated_valid"]["assets"])
    assert metrics["gross_margin"]["value"] == pytest.approx(0.4)


def test_t_shares_conflict_top_missing_and_market_propagation(tmp_path):
    db, path = _file_db(tmp_path, "shares_conflict.db")
    try:
        seeded = _seed(db, "shares_conflict")
    finally:
        db.close()
    expected = seeded["case"]["expected"]
    client = TestClient(create_app(path), raise_server_exceptions=False)
    payload = client.get(
        f"/api/companies/{seeded['issuer_id']}/metrics?as_of={AS_OF_AFTER}"
    ).json()
    metrics = payload["metrics"]

    shares = metrics["shares_outstanding"]
    assert shares["status"] == "missing"
    assert shares["reason_code"] == "conflicting"
    assert shares["conflict_kind"] == expected["conflict_kind"]
    assert set(payload["missing"]) == set(expected["missing_keys"])
    for key in ("shares_outstanding", "market_cap", "pe", "ps", "earnings_yield", "fcf_yield", "book_to_market", "ev", "ev_revenue"):
        assert key in payload["missing"]
        assert metrics[key]["status"] == "missing"
        assert metrics[key]["reason_code"] == "conflicting"
        assert metrics[key]["conflict_kind"] == expected["conflict_kind"]
    assert {"key": "shares_outstanding", "reason_code": "conflicting"} in metrics["market_cap"]["missing_inputs"]
    assert {"key": "market_cap", "reason_code": "conflicting"} in metrics["pe"]["missing_inputs"]
    assert {"key": "market_cap", "reason_code": "conflicting"} in metrics["ev"]["missing_inputs"]
    assert {"key": "shares_outstanding", "reason_code": "conflicting"} in metrics["ev"]["missing_inputs"]
    assert metrics["ev_revenue"]["conflict_kind"] == expected["conflict_kind"]
    assert metrics["cash_and_equivalents"]["value"] == pytest.approx(50.0)
    assert metrics["assets"]["value"] == pytest.approx(500.0)


@pytest.mark.parametrize(
    ("case_name", "ratio_key", "blocking_keys"),
    [
        ("revenue_conflict_market", "ps", ["revenue"]),
        ("net_income_conflict_market", "pe", ["net_income"]),
        ("net_income_conflict_market", "earnings_yield", ["net_income"]),
        ("equity_conflict_market", "book_to_market", ["equity"]),
        ("ocf_conflict_market", "fcf_yield", ["free_cash_flow", "operating_cash_flow"]),
        ("capex_conflict_market", "fcf_yield", ["free_cash_flow", "capex"]),
    ],
)
def test_t_market_ratio_missing_for_source_conflict(tmp_path, case_name, ratio_key, blocking_keys):
    db, path = _file_db(tmp_path, f"{case_name}.db")
    try:
        seeded = _seed(db, case_name)
        _assert_case_conflict_metadata(db, seeded)
    finally:
        db.close()
    expected = seeded["case"]["expected"]
    client = TestClient(create_app(path), raise_server_exceptions=False)
    payload = client.get(
        f"/api/companies/{seeded['issuer_id']}/metrics?as_of={AS_OF_AFTER}"
    ).json()
    metrics = payload["metrics"]

    assert metrics["market_cap"]["value"] == pytest.approx(100.0)
    ratio = metrics.get(ratio_key)
    assert ratio is not None, f"metrics omitted {ratio_key} instead of a typed missing conflict"
    assert ratio["status"] == "missing"
    assert ratio["value"] is None
    assert ratio["unit"] is None
    assert ratio["reason_code"] == "conflicting"
    assert ratio["conflict_kind"] == expected["conflict_kind"] == "cross_filing"
    pairs = {(item["key"], item["reason_code"]) for item in ratio["missing_inputs"]}
    assert pairs == {(key, "conflicting") for key in blocking_keys}
    assert set(payload["missing"]) == set(expected["missing_keys"])
    assert ratio_key in payload["missing"]


def test_t_market_ratio_multi_conflict_precedence(tmp_path):
    db, path = _file_db(tmp_path, "multi_conflict_precedence.db")
    try:
        seeded = _seed(db, "multi_conflict_precedence")
        _assert_case_conflict_metadata(db, seeded)
    finally:
        db.close()
    expected = seeded["case"]["expected"]
    client = TestClient(create_app(path), raise_server_exceptions=False)
    payload = client.get(
        f"/api/companies/{seeded['issuer_id']}/metrics?as_of={AS_OF_AFTER}"
    ).json()
    metrics = payload["metrics"]

    shares = metrics.get("shares_outstanding")
    assert shares is not None, "metrics omitted shares_outstanding instead of a typed missing conflict"
    assert shares["conflict_kind"] == "cross_filing"
    net_income = metrics.get("net_income")
    assert net_income is not None, "metrics omitted net_income instead of a typed missing conflict"
    assert net_income["conflict_kind"] == "unresolved_revision"
    assert set(payload["missing"]) == set(expected["missing_keys"])
    pe_blocking = {
        ("market_cap", "conflicting"),
        ("shares_outstanding", "conflicting"),
        ("net_income", "conflicting"),
    }
    for ratio_key in ("pe", "earnings_yield"):
        ratio = metrics[ratio_key]
        assert ratio["status"] == "missing"
        assert ratio["value"] is None
        assert ratio["unit"] is None
        assert ratio["reason_code"] == "conflicting"
        assert ratio["conflict_kind"] == "unresolved_revision"
        assert {(item["key"], item["reason_code"]) for item in ratio["missing_inputs"]} == pe_blocking
        assert ratio_key in payload["missing"]
    for ratio_key in ("ps", "fcf_yield", "book_to_market"):
        ratio = metrics[ratio_key]
        assert ratio["status"] == "missing"
        assert ratio["value"] is None
        assert ratio["unit"] is None
        assert ratio["reason_code"] == "conflicting"
        assert ratio["conflict_kind"] == "cross_filing"
        pairs = {(item["key"], item["reason_code"]) for item in ratio["missing_inputs"]}
        assert pairs == {
            ("market_cap", "conflicting"),
            ("shares_outstanding", "conflicting"),
        }
        assert ratio_key in payload["missing"]


def test_t_metric_cache_version_and_stale_snapshot(conflict_terminal):
    db = Database(conflict_terminal["path"])
    try:
        assert metric_store.MODEL_VERSION != OLD_METRIC_MODEL_VERSION
        issuer_id = conflict_terminal["seeded"]["issuer_id"]
        as_of = AS_OF_AFTER
        db.execute(
            "INSERT OR REPLACE INTO metric_snapshot (issuer_id, as_of, mode, model_version, generation, "
            "period_end, payload_json, evidence_count, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                issuer_id, as_of, "public_available", OLD_METRIC_MODEL_VERSION, "old-generation",
                "2024-09-28", json.dumps({"stale": True}), 1, as_of, as_of,
            ),
        )
        payload = metric_store.get_issuer_metrics(db, issuer_id, as_of=as_of)
        assert "stale" not in payload
        assert payload["metrics"]["revenue"]["status"] == "missing"
        assert payload["metrics"]["revenue"]["reason_code"] == "conflicting"
        warm = metric_store.get_issuer_metrics(db, issuer_id, as_of=as_of)
        assert warm["metrics"]["revenue"] == payload["metrics"]["revenue"]
        old_row = db.query_one(
            "SELECT payload_json FROM metric_snapshot WHERE issuer_id = ? AND model_version = ?",
            (issuer_id, OLD_METRIC_MODEL_VERSION),
        )
        assert old_row["payload_json"] == json.dumps({"stale": True})
    finally:
        db.close()


def test_t_answer_control_refuses_cross_filing_disagreement(tmp_path):
    """Positive control: the existing answer path refuses multiple filing vintages."""
    db, path = _file_db(tmp_path, "answer_control.db")
    try:
        ensure_default_sources(db)
        master = SecurityMaster(db)
        issuer_id = master.register_issuer(
            legal_name="Answer Control Co", cik="0000000042", source_id="sec-edgar"
        )
        for accession, filed, value in (
            ("0000000042-23-000001", "2023-02-10", "100"),
            ("0000000042-23-000002", "2023-08-10", "90"),
        ):
            html = (
                "<html><body><p>Item 8. Financial Statements</p>"
                "<p>CONSOLIDATED STATEMENTS OF INCOME</p><p>($ in millions)</p>"
                "<table><tr><td>Year</td><td>2022</td></tr>"
                f"<tr><td>Net sales</td><td>{value}</td></tr>"
                "</table></body></html>"
            ).encode("utf-8")
            KnowledgeEngine(db).ingest_document(
                issuer_id=issuer_id,
                accession=accession,
                form_type="10-K",
                html=html,
                filed_date=filed,
                acceptance_time=f"{filed}T12:00:00Z",
                period_of_report="2022-12-31",
                rights="public_domain",
                primary_document_url=f"https://www.sec.gov/Archives/{accession}.htm",
            )
    finally:
        db.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    response = client.post(
        "/api/answers/resolve",
        headers={"host": "127.0.0.1:8000"},
        json={"issuer_id": issuer_id, "concept": "revenue", "period": "2022", "as_of": "2024-01-01"},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "answer_refused"
    assert error["context"]["reason"] == "multiple_filings_disagree"
    candidates = error["context"]["candidates"]
    assert len(candidates) == 2
    assert {candidate["value"] for candidate in candidates} == {"100", "90"}
    assert len({candidate["document_id"] for candidate in candidates}) == 2
    assert all(candidate["document_id"].startswith("DOC-") for candidate in candidates)
    assert all(candidate["raw"] for candidate in candidates)
    assert any(candidate.get("accession") in {
        "0000000042-23-000001", "0000000042-23-000002"
    } for candidate in candidates)


def test_t_cli_and_mcp_conflict_payload(conflict_terminal, capsys):
    path = conflict_terminal["path"]
    seeded = conflict_terminal["seeded"]
    issuer_id = seeded["issuer_id"]
    keys = seeded["keys"]

    assert cli_main(
        ["--db", str(path), "--json", "facts", "--cik", "0000000001", "--concept", "revenue", "--as-of", AS_OF_AFTER]
    ) == 0
    facts_payload = json.loads(capsys.readouterr().out)
    assert facts_payload["facts"] == []
    assert facts_payload["contradictions"][0]["conflict_kind"] == "cross_filing"
    assert facts_payload["contradictions"][0]["selected"] is None
    assert len(facts_payload["contradictions"][0]["candidates"]) == 2
    assert "no value was selected" in facts_payload["summary"]

    assert cli_main(["--db", str(path), "--json", "explain", "--evidence-id", keys["R1"].evidence_id]) == 0
    explain_payload = json.loads(capsys.readouterr().out)
    assert explain_payload["conflict_status"] == "conflicting"
    assert explain_payload["conflicts"][0]["conflict_kind"] == "cross_filing"
    assert len(explain_payload["conflicts"][0]["candidates"]) == 2

    context = ToolContext(db_path=str(path))
    financials = TOOLS["get_company_financials"].handler(
        context,
        {"identifier": issuer_id, "statement": "income", "period": "FY", "as_of": AS_OF_AFTER},
    )
    statement = financials["statement"]
    assert statement["contradictions"][0]["conflict_kind"] == "cross_filing"
    revenue_row = next(row for row in statement["rows"] if row["concept"] == "revenue")
    assert revenue_row["cells"][0]["value"] is None
    assert revenue_row["cells"][0]["reason_code"] == "conflicting"
    assert len(revenue_row["cells"][0]["candidates"]) == 2
    assert financials["contradictions"][0]["conflict_kind"] == "cross_filing"

    evidence = TOOLS["get_evidence"].handler(context, {"evidence_id": keys["R1"].evidence_id})
    assert evidence["evidence"]["conflict_status"] == "conflicting"
    assert len(evidence["evidence"]["conflicts"][0]["candidates"]) == 2

    root = _write_columnar(
        Path(path).parent / "cli_columnar",
        [
            {"end": "2023-12-31", "start": "2023-01-01", "val": 100, "accn": "A1", "fy": 2023, "fp": "FY", "form": "10-K", "filed": "2024-02-01"},
            {"end": "2023-12-31", "start": "2023-01-01", "val": 95, "accn": "A2", "fy": 2023, "fp": "FY", "form": "10-K", "filed": "2024-08-15"},
        ],
    )
    columnar_context = ToolContext(db_path=str(path), columnar_root=str(root))
    columnar_payload = TOOLS["query_columnar_evidence"].handler(
        columnar_context, {"cik": "1", "as_of": AS_OF_AFTER}
    )
    assert columnar_payload["selection_policy"] == "atlas.select.point_in_time.v3"
    assert columnar_payload["concepts"] == {}
    assert columnar_payload["contradictions"][0]["conflict_kind"] == "cross_filing"
    assert len(columnar_payload["contradictions"][0]["candidates"]) == 2
