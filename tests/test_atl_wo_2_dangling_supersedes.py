"""Regression tests: a dangling record.supersedes must never be dropped silently."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from atlas.core.temporal import PeriodType, ReportingPeriod, availability_from_instant
from atlas.entities.master import SecurityMaster
from atlas.evidence.kernel import EvidenceKernel
from atlas.evidence.model import EvidenceRecord
from atlas.storage.sources import ensure_default_sources

AS_OF_AFTER = "2024-09-01T00:00:00Z"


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


def _assert_dangling_link_recorded(db, kernel, issuer_id, record, outcome, dangling_id):
    assert outcome.inserted
    assert outcome.superseded == []
    assert [issue["code"] for issue in outcome.issues] == ["supersession_target_not_found"]
    stored = kernel.get(record.evidence_id)
    assert stored.supersedes is None
    assert db.query(
        "SELECT * FROM evidence_supersession WHERE superseding_id = ?", (record.evidence_id,)
    ) == []
    issues = db.query(
        "SELECT scope, subject_id, code, detail FROM data_quality_issue WHERE subject_id = ?",
        (record.evidence_id,),
    )
    assert len(issues) == 1
    assert issues[0]["scope"] == "ingestion"
    assert issues[0]["code"] == "supersession_target_not_found"
    assert dangling_id in issues[0]["detail"]
    result = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"])
    assert result.facts == []
    assert len(result.contradictions) == 1
    item = result.contradictions[0]
    assert item["reason_code"] == "conflicting"
    assert item["selected"] is None
    assert sorted(candidate["accession_number"] for candidate in item["candidates"]) == ["A1", "A2"]


def test_t_dangling_supersedes_amendment_without_slash_a(db):
    """A 10-Q amendment with a dangling record.supersedes must report the broken link."""
    kernel, issuer_id, build = _link_probe_environment(db)
    original = build("revenue", "100", "A1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(original)
    amendment = build(
        "revenue", "90", "A2", "10-Q", "2024-08-15T20:31:44Z", revision_kind="amendment"
    )
    amendment.supersedes = "EV-doesnotexist"
    outcome = kernel.ingest(amendment)
    _assert_dangling_link_recorded(db, kernel, issuer_id, amendment, outcome, "EV-doesnotexist")
    result = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"])
    assert result.contradictions[0]["conflict_kind"] == "unresolved_revision"


def test_t_dangling_supersedes_original_kind(db):
    """An original record with a dangling record.supersedes must report the broken link."""
    kernel, issuer_id, build = _link_probe_environment(db)
    original = build("revenue", "100", "A1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(original)
    later = build(
        "revenue", "90", "A2", "10-Q", "2024-08-15T20:31:44Z", revision_kind="original"
    )
    later.supersedes = "EV-doesnotexist"
    outcome = kernel.ingest(later)
    _assert_dangling_link_recorded(db, kernel, issuer_id, later, outcome, "EV-doesnotexist")
    assert kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"]).facts == []


def test_t_dangling_supersedes_supersede_false(db):
    """ingest(supersede=False) with a dangling record.supersedes must report the broken link."""
    kernel, issuer_id, build = _link_probe_environment(db)
    original = build("revenue", "100", "A1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(original)
    amendment = build(
        "revenue", "90", "A2", "10-Q/A", "2024-08-15T20:31:44Z", revision_kind="amendment"
    )
    amendment.supersedes = "EV-doesnotexist"
    outcome = kernel.ingest(amendment, supersede=False)
    _assert_dangling_link_recorded(db, kernel, issuer_id, amendment, outcome, "EV-doesnotexist")
    assert kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"]).facts == []


def test_t_valid_supersedes_control(db):
    """Positive control: a valid record.supersedes still resolves without an issue."""
    kernel, issuer_id, build = _link_probe_environment(db)
    original = build("revenue", "100", "A1", "10-Q", "2024-05-01T16:05:12Z")
    kernel.ingest(original)
    amendment = build(
        "revenue", "90", "A2", "10-Q/A", "2024-08-15T20:31:44Z", revision_kind="amendment"
    )
    amendment.supersedes = original.evidence_id
    outcome = kernel.ingest(amendment)
    assert outcome.inserted
    assert outcome.superseded == [original.evidence_id]
    assert outcome.issues == []
    stored = kernel.get(amendment.evidence_id)
    assert stored.supersedes == original.evidence_id
    assert db.query(
        "SELECT * FROM data_quality_issue WHERE subject_id = ?", (amendment.evidence_id,)
    ) == []
    edges = db.query(
        "SELECT superseded_id, superseding_id FROM evidence_supersession WHERE superseding_id = ?",
        (amendment.evidence_id,),
    )
    assert [(row["superseded_id"], row["superseding_id"]) for row in edges] == [
        (original.evidence_id, amendment.evidence_id)
    ]
    result = kernel.as_of(issuer_id, AS_OF_AFTER, concepts=["revenue"])
    assert result.contradictions == []
    assert len(result.facts) == 1
    assert result.facts[0].value == "90"
