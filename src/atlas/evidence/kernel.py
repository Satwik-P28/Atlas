"""The temporal evidence kernel.

Responsibilities:

* persist immutable evidence records with idempotent semantics;
* maintain explicit supersession links between versions of the same fact;
* answer the two distinct temporal questions (``PUBLIC_AVAILABLE`` vs
  ``ATLAS_INGESTED``) without leaking later information;
* expose complete provenance for any value, in both structured and narrative form.

The selection policy is deliberately simple and documented rather than clever:
within a lineage, the version that was known *latest at or before the query instant*
wins, and a direct observation always outranks a derived value. When a value has not
changed across re-publications, the earliest evidence of that value is reported so
that provenance points at the first document that established it.

Nothing here mutates past records. ``supersedes`` lives on the newer record and the
pair is also recorded in ``evidence_supersession`` for fast traversal in both
directions.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence
from datetime import datetime

from ..core.concepts import CONCEPTS, DERIVATIONS, concept_keys
from ..core.errors import MissingDataError, TemporalError, ValidationError
from ..core.temporal import AsOfMode, iso, to_utc, utcnow
from ..core.units import canonical_decimal, parse_decimal
from ..storage.db import Database
from .model import COLUMNS, EvidenceRecord, Verification, basis_tier
from .selection_sql import GroupSelection, select_sql

#: Identifier of the point-in-time selection policy. Stored on every result so a
#: future policy change is visible rather than silently altering historical answers.
SELECTION_POLICY = "atlas.select.point_in_time.v3"
_REVISION_KINDS = frozenset({"amendment", "restatement", "correction"})

#: Selection implementations. ``sql`` and ``python`` must agree exactly; the
#: differential test ``tests/test_selection_engines.py`` is the guard.
ENGINE_PYTHON = "python"
ENGINE_SQL = "sql"
ENGINES = (ENGINE_PYTHON, ENGINE_SQL)

_INSERT_SQL = (
    f"INSERT INTO evidence ({', '.join(COLUMNS)}) VALUES ({', '.join('?' for _ in COLUMNS)})"
)
_SELECT_SQL = f"SELECT {', '.join(COLUMNS)} FROM evidence"


class IngestStatus(str):
    INSERTED = "inserted"
    DUPLICATE = "duplicate"
    SUPERSEDING = "superseding"
    REJECTED = "rejected"


@dataclass(slots=True)
class IngestOutcome:
    status: str
    evidence_id: str
    concept: str
    superseded: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)

    @property
    def inserted(self) -> bool:
        return self.status in {IngestStatus.INSERTED, IngestStatus.SUPERSEDING}


@dataclass(slots=True)
class IngestSummary:
    inserted: int = 0
    duplicates: int = 0
    superseding: int = 0
    rejected: int = 0
    supersessions: int = 0
    outcomes: list[IngestOutcome] = field(default_factory=list)
    rejections: list[dict[str, Any]] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)

    def add(self, outcome: IngestOutcome) -> None:
        self.supersessions += len(outcome.superseded)
        self.issues.extend(outcome.issues)
        if outcome.status == IngestStatus.INSERTED:
            self.inserted += 1
        elif outcome.status == IngestStatus.SUPERSEDING:
            self.superseding += 1
        elif outcome.status == IngestStatus.DUPLICATE:
            self.duplicates += 1
        else:
            self.rejected += 1
        self.outcomes.append(outcome)

    @property
    def written(self) -> int:
        return self.inserted + self.superseding

    def to_dict(self) -> dict[str, Any]:
        return {
            "inserted": self.inserted,
            "duplicates": self.duplicates,
            "superseding": self.superseding,
            "rejected": self.rejected,
            "supersessions": self.supersessions,
            "issues": len(self.issues),
            "written": self.written,
        }


@dataclass(slots=True)
class RevisionResolution:
    status: str
    target_id: str | None = None
    evidence_kind: str | None = None
    reason: str | None = None
    issue_code: str | None = None
    issue_detail: str | None = None


@dataclass(slots=True)
class SelectedFact:
    """One fact selected for a point in time, with its evidence attached."""

    concept: str
    concept_label: str
    value: str | None
    value_text: str | None
    unit: str
    currency: str | None
    period_start: str | None
    period_end: str | None
    period_type: str | None
    fiscal_year: int | None
    fiscal_period: str | None
    evidence_id: str
    source_id: str
    source_concept: str | None
    derivation_kind: str
    derivation_rule: str | None
    quality: str
    verification: str
    availability_time: str | None
    availability_precision: str
    availability_basis: str | None
    observed_at: str
    accession_number: str | None
    form_type: str | None
    revision_kind: str
    revision_count: int
    superseded_versions: list[str]
    availability_unknown: bool
    quality_flags: list[str] = field(default_factory=list)
    lineage: dict[str, Any] = field(default_factory=dict)
    limitations: str | None = None
    status: str = "selected"
    reason_code: str | None = None
    superseded_assertions: list[dict[str, Any]] = field(default_factory=list)
    supersessions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = {name: getattr(self, name) for name in self.__slots__}
        payload.pop("quality_flags", None)
        payload["flags"] = list(self.quality_flags)
        return payload


@dataclass(slots=True)
class SelectionResult:
    """Result of a point-in-time query, including what it *could not* show."""

    entity_id: str
    as_of: str
    mode: str
    policy: str
    facts: list[SelectedFact]
    excluded_not_yet_available: int = 0
    excluded_unknown_availability: int = 0
    contradictions: list[dict[str, Any]] = field(default_factory=list)
    supersessions: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    truncated: bool = False

    @property
    def completeness(self) -> str:
        if self.excluded_unknown_availability and not self.facts:
            return "incomplete: no evidenced availability for any candidate record"
        if self.excluded_unknown_availability:
            return (
                f"partial: {self.excluded_unknown_availability} candidate record(s) excluded "
                "because public availability is not evidenced"
            )
        return "complete_for_query"

    def by_concept(self) -> dict[str, SelectedFact]:
        return {fact.concept: fact for fact in self.facts}

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "as_of": self.as_of,
            "mode": self.mode,
            "mode_description": AsOfMode(self.mode).description,
            "policy": self.policy,
            "completeness": self.completeness,
            "excluded_not_yet_available": self.excluded_not_yet_available,
            "excluded_unknown_availability": self.excluded_unknown_availability,
            "contradictions": self.contradictions,
            "supersessions": self.supersessions,
            "notes": self.notes,
            "truncated": self.truncated,
            "facts": [fact.to_dict() for fact in self.facts],
        }


@dataclass(slots=True)
class ProvenanceReport:
    """Financial X-Ray: value -> transformation -> source record -> filing."""

    evidence_id: str
    record: EvidenceRecord
    source: dict[str, Any] | None
    raw_document: dict[str, Any] | None
    filing: dict[str, Any] | None
    transformation: list[dict[str, Any]]
    revision_chain: list[dict[str, Any]]
    derived_inputs: list[dict[str, Any]]
    limitations: list[str]
    narrative: list[str]

    def to_dict(self) -> dict[str, Any]:
        record = self.record.to_dict()
        # The stored record separates exact text from a numeric projection. Consumers
        # (X-Ray, exports) expect one displayable `value`; prefer the canonical string.
        record.setdefault("value", record.get("value_text") or record.get("value_numeric"))
        return {
            "evidence_id": self.evidence_id,
            "record": record,
            "source": self.source,
            "raw_document": self.raw_document,
            "filing": self.filing,
            "transformation": self.transformation,
            "revision_chain": self.revision_chain,
            "derived_inputs": self.derived_inputs,
            "limitations": self.limitations,
            "narrative": self.narrative,
        }


class EvidenceKernel:
    """Storage and query engine for versioned financial evidence."""

    def __init__(self, db: Database) -> None:
        self.db = db
        # Bulk ingestion writes thousands of records through one kernel. Reading
        # MAX(ingest_seq) per record turns an indexed insert into a full-table scan, so
        # the counter is read once and advanced in memory. The kernel is the writer for
        # this sequence; an external writer would need a fresh kernel instance.
        self._next_ingest_seq: int | None = None

    # ------------------------------------------------------------------ writes
    def ingest(
        self,
        record: EvidenceRecord,
        *,
        supersede: bool = True,
        reason: str | None = None,
    ) -> IngestOutcome:
        """Persist one record idempotently, linking it to the version it replaces."""
        existing = self.db.query_one("SELECT evidence_id FROM evidence WHERE content_hash = ?", (record.content_hash,))
        if existing is not None:
            return IngestOutcome(
                status=IngestStatus.DUPLICATE,
                evidence_id=str(existing["evidence_id"]),
                concept=record.concept,
                notes=["identical evidence already stored (content hash match)"],
            )
        # A collision here would mean two economically different observations hash to
        # the same identity. That is a defect in the identity tuple, not a duplicate, so
        # it is surfaced loudly instead of being swallowed as idempotent.
        identity_clash = self.db.query_one(
            "SELECT content_hash FROM evidence WHERE evidence_id = ?", (record.evidence_id,)
        )
        if identity_clash is not None:
            from ..core.errors import StorageError

            raise StorageError(
                "evidence identity collision: same evidence_id with different content",
                evidence_id=record.evidence_id,
                incoming_hash=record.content_hash,
                stored_hash=identity_clash["content_hash"],
                hint="the evidence identity tuple is missing a discriminating field",
            )

        prior = self._lineage_versions(record.lineage_key(), exclude_id=record.evidence_id) if supersede else []
        superseded: list[str] = []
        revisions: list[str] = []
        issues: list[dict[str, Any]] = []
        edge_reason: str | None = None
        if supersede:
            resolution = self._resolve_revision(record, prior)
            if resolution.issue_code:
                issues.append(
                    self._record_ingestion_issue(
                        record, resolution.issue_code, resolution.issue_detail or resolution.issue_code
                    )
                )
            if resolution.status == "valid" and resolution.target_id:
                target = next((item for item in prior if item.evidence_id == resolution.target_id), None)
                if target is not None and not record.same_value(target):
                    superseded.append(target.evidence_id)
                    revisions.append(target.source_concept or target.concept)
                    edge_reason = resolution.reason
        # Ingestion order is assigned by the kernel, not the caller: it is a property of
        # when Atlas learned the fact, and it breaks ties between records whose public
        # availability timestamps are identical.
        if self._next_ingest_seq is None:
            self._next_ingest_seq = int(
                self.db.scalar("SELECT COALESCE(MAX(ingest_seq), 0) FROM evidence", default=0) or 0
            ) + 1
        record.ingest_seq = self._next_ingest_seq
        self._next_ingest_seq += 1
        row = record.to_row()
        # Section 3.2 condition 5: a record whose target link does not match a stored
        # record creates no edge, records an ingestion issue, and lets the normal
        # conflict rule apply. The record stays stored. A dangling record.supersedes
        # value cannot satisfy the foreign key, so store it as NULL and always record
        # the ingestion issue; paths that skip _resolve_revision (revision_kind not a
        # revision, or supersede=False) have not recorded it yet.
        if record.supersedes and self.db.query_one(
            "SELECT evidence_id FROM evidence WHERE evidence_id = ?", (record.supersedes,)
        ) is None:
            if not any(issue["code"] == "supersession_target_not_found" for issue in issues):
                issues.append(
                    self._record_ingestion_issue(
                        record,
                        "supersession_target_not_found",
                        f"record.supersedes={record.supersedes} does not resolve inside this lineage",
                    )
                )
            row = list(row)
            row[COLUMNS.index("supersedes")] = None
            row = tuple(row)
        self.db.execute(_INSERT_SQL, row)
        for old_id in superseded:
            self._link_supersession(old_id, record.evidence_id, reason or edge_reason or "")
        # A derived record that names its inputs is indexed immediately, so the reverse
        # dependency question is answerable without a later scan. Recording is inside the
        # caller's transaction: if an input does not exist, the whole ingest rolls back
        # rather than persisting a derived value with broken provenance.
        if record.derivation_kind == "derived_calculation" and record.lineage.get("inputs"):
            from ..dependencies import DependencyIndex

            DependencyIndex(self.db).record_for_derived(record)
        status = IngestStatus.SUPERSEDING if superseded else IngestStatus.INSERTED
        notes = []
        if revisions:
            notes.append(
                "value differs from an earlier version of the same fact in "
                + ", ".join(sorted(set(revisions)))
            )
        return IngestOutcome(
            status=status,
            evidence_id=record.evidence_id,
            concept=record.concept,
            superseded=superseded,
            notes=notes,
            issues=issues,
        )

    def ingest_many(
        self,
        records: Iterable[EvidenceRecord],
        *,
        continue_on_error: bool = False,
        batch_size: int = 1,
    ) -> IngestSummary:
        """Ingest records in batched transactions, isolating a bad record.

        ``batch_size=1`` keeps the historical one-transaction-per-record behaviour.
        A larger batch is materially faster for a bulk archive, but a single rejected
        record must not discard the whole batch or hide the valid records around it:
        if a batch rolls back, it is retried one record at a time so only the genuinely
        invalid observation is rejected.
        """
        summary = IngestSummary()
        batch: list[EvidenceRecord] = []
        size = max(1, int(batch_size))

        def _ingest_batch(chunk: list[EvidenceRecord]) -> None:
            outcomes: list[IngestOutcome] = []
            with self.db.transaction():
                for record in chunk:
                    outcomes.append(self.ingest(record))
            for outcome in outcomes:
                summary.add(outcome)

        def _ingest_singly(chunk: list[EvidenceRecord]) -> None:
            for record in chunk:
                try:
                    with self.db.transaction():
                        summary.add(self.ingest(record))
                except Exception as exc:  # noqa: BLE001 - recorded, optionally re-raised
                    summary.rejected += 1
                    summary.rejections.append({
                        "evidence_id": record.evidence_id,
                        "concept": record.concept,
                        "accession_number": record.accession_number,
                        "error": str(exc),
                    })
                    if not continue_on_error:
                        raise

        def _flush() -> None:
            chunk, batch[:] = list(batch), []
            if not chunk:
                return
            if len(chunk) == 1 or size == 1:
                _ingest_singly(chunk)
                return
            try:
                _ingest_batch(chunk)
            except Exception:  # noqa: BLE001 - isolate the offending observation
                _ingest_singly(chunk)

        for record in records:
            batch.append(record)
            if len(batch) >= size:
                _flush()
        _flush()
        return summary

    def _link_supersession(self, superseded_id: str, superseding_id: str, reason: str) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO evidence_supersession (superseded_id, superseding_id, reason, created_at) "
            "VALUES (?,?,?,?)",
            (superseded_id, superseding_id, reason, iso(utcnow())),
        )

    def _filing_row(self, accession_number: str | None) -> Mapping[str, Any] | None:
        if not accession_number:
            return None
        return self.db.query_one(
            "SELECT accession_number, form_type, is_amendment, amends_accession "
            "FROM filing WHERE accession_number = ?",
            (accession_number,),
        )

    def _record_ingestion_issue(
        self, record: EvidenceRecord, code: str, detail: str
    ) -> dict[str, Any]:
        issue = {
            "code": code,
            "severity": "warning",
            "subject_id": record.evidence_id,
            "accession_number": record.accession_number,
            "detail": detail,
        }
        issue_id = "DQI-" + hashlib.sha256(
            f"ingestion|{record.evidence_id}|{code}|{detail}".encode("utf-8")
        ).hexdigest()[:20].upper()
        self.db.execute(
            "INSERT OR IGNORE INTO data_quality_issue "
            "(issue_id, scope, subject_id, code, severity, detail, detected_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (issue_id, "ingestion", record.evidence_id, code, "warning", detail, iso(utcnow())),
        )
        return issue

    def _resolve_revision(
        self, record: EvidenceRecord, lineage_peers: Sequence[EvidenceRecord]
    ) -> RevisionResolution:
        """Resolve one record's claimed revision against explicit evidence only."""
        if record.revision_kind not in _REVISION_KINDS:
            return RevisionResolution("none")
        filing = self._filing_row(record.accession_number)
        if record.revision_kind == "amendment":
            form_ok = bool(record.form_type and record.form_type.strip().upper().endswith("/A"))
            filing_ok = bool(filing is not None and int(filing["is_amendment"] or 0) == 1)
            if not (form_ok or filing_ok):
                return RevisionResolution(
                    "failed",
                    issue_detail="amendment revision kind lacks form /A or filing is_amendment evidence",
                )
        record_link = record.supersedes or None
        filing_link = str(filing["amends_accession"]) if filing is not None and filing["amends_accession"] else None
        if not record_link and not filing_link:
            return RevisionResolution("failed", issue_detail="claimed revision has no target link")
        peers = [item for item in lineage_peers if item.evidence_id != record.evidence_id]

        def by_record(link: str) -> EvidenceRecord | None:
            return next((item for item in peers if item.evidence_id == link), None)

        def by_filing(link: str) -> list[EvidenceRecord]:
            return [item for item in peers if item.accession_number == link]

        evidence_kind: str
        target: EvidenceRecord | None
        if record_link and filing_link:
            record_target = by_record(record_link)
            filing_matches = by_filing(filing_link)
            filing_target = filing_matches[0] if len(filing_matches) == 1 else None
            if (
                record_target is None
                or filing_target is None
                or record_target.evidence_id != filing_target.evidence_id
            ):
                return RevisionResolution(
                    "failed",
                    issue_code="conflicting_supersession_targets",
                    issue_detail=(
                        f"record.supersedes={record_link} and filing.amends_accession={filing_link} "
                        "do not resolve to the same predecessor"
                    ),
                )
            target = record_target
            evidence_kind = "record.supersedes"
        elif record_link:
            target = by_record(record_link)
            evidence_kind = "record.supersedes"
            if target is None:
                exists = self.get(record_link, required=False)
                code = "supersession_target_invalid" if exists is not None else "supersession_target_not_found"
                return RevisionResolution(
                    "failed",
                    issue_code=code,
                    issue_detail=f"record.supersedes={record_link} does not resolve inside this lineage",
                )
        else:
            assert filing_link is not None
            matches = by_filing(filing_link)
            evidence_kind = "filing.amends_accession"
            if len(matches) == 0:
                exists = self.db.query_one(
                    "SELECT evidence_id FROM evidence WHERE accession_number = ? LIMIT 1",
                    (filing_link,),
                )
                code = "supersession_target_invalid" if exists is not None else "supersession_target_not_found"
                return RevisionResolution(
                    "failed",
                    issue_code=code,
                    issue_detail=f"filing.amends_accession={filing_link} does not resolve inside this lineage",
                )
            if len(matches) > 1:
                return RevisionResolution(
                    "failed",
                    issue_code="supersession_target_invalid",
                    issue_detail=f"filing.amends_accession={filing_link} matches multiple records in this lineage",
                )
            target = matches[0]
        assert target is not None
        if (
            not record.accession_number
            or not target.accession_number
            or record.accession_number == target.accession_number
        ):
            return RevisionResolution(
                "failed",
                issue_detail="supersession requires distinct non-empty accession numbers",
            )
        if not record.availability_known or not target.availability_known:
            return RevisionResolution(
                "failed",
                issue_detail="supersession requires known public availability for both records",
            )
        assert record.availability_time is not None and target.availability_time is not None
        if record.availability_time < target.availability_time:
            return RevisionResolution(
                "failed",
                issue_detail="revision is publicly available earlier than its target",
            )
        return RevisionResolution(
            "valid",
            target_id=target.evidence_id,
            evidence_kind=evidence_kind,
            reason=f"{record.revision_kind}_of_{target.accession_number}",
        )

    def _lineage_versions(self, key: Sequence[str], exclude_id: str | None = None) -> list[EvidenceRecord]:
        sql = (
            f"{_SELECT_SQL} WHERE entity_id = ? AND record_kind = ? AND concept = ? AND unit = ? "
            "AND COALESCE(period_start,'') = ? AND COALESCE(period_end,'') = ? "
            "ORDER BY availability_time NULLS LAST, ingest_seq"
        )
        rows = self.db.query(sql, (key[0], key[1], key[2], key[3], key[4], key[5]))
        records = [EvidenceRecord.from_row(row) for row in rows]
        records = [r for r in records if str(r.tier) == str(key[6])]
        if exclude_id:
            records = [r for r in records if r.evidence_id != exclude_id]
        return records

    # ------------------------------------------------------------------- reads
    def get(self, evidence_id: str, *, required: bool = True) -> EvidenceRecord | None:
        row = self.db.query_one(f"{_SELECT_SQL} WHERE evidence_id = ?", (evidence_id,))
        if row is None:
            if required:
                raise MissingDataError("no such evidence record", evidence_id=evidence_id)
            return None
        return EvidenceRecord.from_row(row)

    def count(self, *, entity_id: str | None = None) -> int:
        if entity_id:
            return int(self.db.scalar("SELECT COUNT(*) FROM evidence WHERE entity_id = ?", (entity_id,), 0) or 0)
        return int(self.db.scalar("SELECT COUNT(*) FROM evidence", default=0) or 0)

    def history(
        self,
        entity_id: str,
        concept: str,
        *,
        period_end: str | None = None,
        unit: str | None = None,
        include_derived: bool = True,
    ) -> list[EvidenceRecord]:
        """Every stored version of a fact, oldest availability first."""
        sql = f"{_SELECT_SQL} WHERE entity_id = ? AND concept = ?"
        params: list[Any] = [entity_id, concept]
        if period_end:
            sql += " AND period_end = ?"
            params.append(period_end)
        if unit:
            sql += " AND unit = ?"
            params.append(unit)
        sql += " ORDER BY availability_time NULLS LAST, observed_at, ingest_seq, evidence_id"
        records = [EvidenceRecord.from_row(row) for row in self.db.query(sql, params)]
        if not include_derived:
            records = [r for r in records if not r.is_derived()]
        return records

    def lineage(self, evidence_id: str) -> list[dict[str, Any]]:
        record = self.get(evidence_id)
        chain = self._lineage_versions(record.lineage_key())
        return [self._chain_entry(item) for item in sorted(chain, key=lambda r: r.ordering_key())]

    def revision_chain(self, evidence_id: str) -> list[dict[str, Any]]:
        return self.lineage(evidence_id)

    def _chain_entry(self, record: EvidenceRecord) -> dict[str, Any]:
        superseded_by = [
            row["superseding_id"]
            for row in self.db.query(
                "SELECT superseding_id FROM evidence_supersession WHERE superseded_id = ? ORDER BY created_at",
                (record.evidence_id,),
            )
        ]
        return {
            "evidence_id": record.evidence_id,
            "concept": record.concept,
            "value": record.value_numeric or record.value_text,
            "unit": record.unit,
            "period_start": record.period_start,
            "period_end": record.period_end,
            "revision_kind": record.revision_kind,
            "derivation_kind": record.derivation_kind,
            "availability_time": record.availability_time,
            "availability_precision": record.availability_precision,
            "observed_at": record.observed_at,
            "ingest_seq": record.ingest_seq,
            "accession_number": record.accession_number,
            "superseded_by": superseded_by,
            "quality": record.quality,
        }

    # -------------------------------------------------------------- as-of query
    def as_of(
        self,
        entity_id: str,
        as_of: datetime | str,
        *,
        mode: AsOfMode | str = AsOfMode.PUBLIC_AVAILABLE,
        concepts: Sequence[str] | None = None,
        statement: str | None = None,
        include_unknown: bool = False,
        include_derived: bool = True,
        limit: int | None = None,
        offset: int = 0,
        engine: str = ENGINE_PYTHON,
    ) -> SelectionResult:
        """Select the fact versions knowable at ``as_of`` under explicit semantics.

        ``engine`` selects the implementation only; both must return identical results
        (guarded by a differential test). ``sql`` avoids transferring the whole
        candidate set and is the faster path on large histories.
        """
        resolved_mode = mode if isinstance(mode, AsOfMode) else AsOfMode(str(mode))
        ts = iso(to_utc(as_of))
        column = resolved_mode.column
        if engine not in ENGINES:
            raise ValidationError(
                "unknown selection engine", engine=engine, supported=list(ENGINES)
            )

        wanted = self._resolve_concept_filter(concepts, statement, include_derived)
        not_yet_available = self._count_not_yet_available(entity_id, ts, column, wanted)

        # A record with unevidenced *public availability* cannot be placed in time, so it
        # is excluded and counted. Under ``atlas_ingested`` semantics the observation
        # time is itself the evidenced instant, so such a record is genuinely knowable
        # and must not be reported as excluded (nor included twice).
        availability_mode = resolved_mode is AsOfMode.PUBLIC_AVAILABLE
        unknown_candidates = (
            [EvidenceRecord.from_row(row) for row in self._unknown_rows(entity_id, wanted)]
            if availability_mode
            else []
        )

        include_unknown_rows = bool(include_unknown and availability_mode)
        if engine == ENGINE_SQL:
            groups = select_sql(
                self.db,
                entity_id=entity_id,
                ts=ts,
                column=column,
                wanted=wanted,
                include_unknown=include_unknown_rows,
            )
        else:
            rows = list(self._fetch_known_candidates(entity_id, ts, column, wanted))
            if include_unknown_rows:
                seen_ids = {str(row["evidence_id"]) for row in rows}
                rows.extend(
                    dict(row)
                    for row in self._unknown_rows(entity_id, wanted)
                    if str(row["evidence_id"]) not in seen_ids
                )
            groups = self._groups_from_records(rows, column=column)

        facts: list[SelectedFact] = []
        contradictions: list[dict[str, Any]] = []
        supersessions: list[dict[str, Any]] = []
        for group in groups:
            fact, contradiction, group_edges = self._resolve_group(group.records, column=column)
            if contradiction is not None:
                contradictions.append(contradiction)
            if fact is not None:
                facts.append(fact)
            supersessions.extend(self._edge_payload(edge) for edge in group_edges)

        contradictions.sort(
            key=lambda item: (
                item["concept"],
                item.get("period_start") or "",
                item.get("period_end") or "",
                item.get("unit") or "",
            )
        )
        supersessions.sort(
            key=lambda item: (
                item["predecessor"].get("availability_time") or "",
                item["predecessor"]["evidence_id"],
                item["successor"].get("availability_time") or "",
                item["successor"]["evidence_id"],
            )
        )
        facts.sort(key=lambda f: (f.period_end or "", f.period_start or "", f.concept, f.unit))
        truncated = False
        if limit is not None:
            window = facts[offset : offset + limit]
            truncated = (offset + limit) < len(facts)
            facts = window

        notes: list[str] = []
        if unknown_candidates and not include_unknown:
            notes.append(
                "candidate records without evidenced public availability were excluded; "
                "the reconstruction is therefore not provably complete"
            )
        if not_yet_available:
            notes.append(f"{not_yet_available} record(s) existed but were not available at the requested instant")
        if resolved_mode is AsOfMode.ATLAS_INGESTED:
            notes.append(
                "selection used Atlas ingestion time, not public availability; a value may have "
                "been publicly available before Atlas stored it"
            )

        return SelectionResult(
            entity_id=entity_id,
            as_of=ts,
            mode=resolved_mode.value,
            policy=SELECTION_POLICY,
            facts=facts,
            excluded_not_yet_available=not_yet_available,
            excluded_unknown_availability=(
                0 if (include_unknown or not availability_mode) else len(unknown_candidates)
            ),
            contradictions=contradictions,
            supersessions=supersessions,
            notes=notes,
            truncated=truncated,
        )

    def _resolve_concept_filter(
        self,
        concepts: Sequence[str] | None,
        statement: str | None,
        include_derived: bool,
    ) -> list[str] | None:
        if concepts:
            wanted = list(concepts)
        elif statement:
            wanted = [c.key for c in CONCEPTS.values() if c.statement == statement]
            wanted += [d.key for d in DERIVATIONS.values() if d.statement == statement]
        elif include_derived:
            return None
        else:
            return [c.key for c in CONCEPTS.values()]
        if not include_derived:
            wanted = [c for c in wanted if c not in DERIVATIONS]
        unknown = [c for c in wanted if c not in CONCEPTS and c not in DERIVATIONS]
        if unknown:
            raise ValidationError(
                "unknown concept(s) requested; Atlas does not invent concept mappings",
                concepts=unknown,
            )
        return wanted

    def _concept_clause(self, wanted: Sequence[str] | None) -> str:
        if not wanted:
            return ""
        return f" AND concept IN ({', '.join('?' for _ in wanted)})"

    def _fetch_known_candidates(
        self,
        entity_id: str,
        ts: str,
        column: str,
        wanted: Sequence[str] | None,
    ) -> list[Mapping[str, Any]]:
        params: list[Any] = [entity_id, ts]
        params.extend(wanted or [])
        sql = (
            f"{_SELECT_SQL} WHERE entity_id = ? AND {column} IS NOT NULL AND {column} <= ?"
            + self._concept_clause(wanted)
        )
        return list(self.db.query(sql, params))

    def _unknown_rows(self, entity_id: str, wanted: Sequence[str] | None) -> list[Mapping[str, Any]]:
        params: list[Any] = [entity_id]
        params.extend(wanted or [])
        sql = (
            f"{_SELECT_SQL} WHERE entity_id = ? AND availability_precision = 'unknown'"
            + self._concept_clause(wanted)
        )
        return list(self.db.query(sql, params))

    def _count_not_yet_available(
        self, entity_id: str, ts: str, column: str, wanted: Sequence[str] | None
    ) -> int:
        concept_clause = ""
        params: list[Any] = [entity_id, ts]
        if wanted:
            concept_clause = f" AND concept IN ({', '.join('?' for _ in wanted)})"
            params.extend(wanted)
        sql = f"SELECT COUNT(*) FROM evidence WHERE entity_id = ? AND {column} IS NOT NULL AND {column} > ?" + concept_clause
        return int(self.db.scalar(sql, params, 0) or 0)

    def _candidate(self, record: EvidenceRecord) -> dict[str, Any]:
        return {
            "evidence_id": record.evidence_id,
            "value": record.value_numeric if record.value_numeric is not None else record.value_text,
            "value_numeric": record.value_numeric,
            "value_text": record.value_text,
            "unit": record.unit,
            "concept": record.concept,
            "period_start": record.period_start,
            "period_end": record.period_end,
            "source_id": record.source_id,
            "source_concept": (
                f"{record.taxonomy}:{record.source_concept}"
                if record.taxonomy and record.source_concept
                else record.source_concept
            ),
            "accession_number": record.accession_number,
            "form_type": record.form_type,
            "filed_date": record.filed_date,
            "acceptance_datetime": record.acceptance_datetime,
            "availability_time": record.availability_time,
            "availability_precision": record.availability_precision,
            "availability_basis": record.availability_basis,
            "observed_at": record.observed_at,
            "ingest_seq": record.ingest_seq,
            "revision_kind": record.revision_kind,
            "quality": record.quality,
            "verification": record.verification,
            "derivation_kind": record.derivation_kind,
            "raw_doc_id": record.raw_doc_id,
            "limitations": record.limitations,
        }

    def _edge_payload(self, edge: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "reason": edge["reason"],
            "evidence_kind": edge["evidence_kind"],
            "predecessor": self._candidate(edge["predecessor"]),
            "successor": self._candidate(edge["successor"]),
        }

    def _groups_from_records(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        column: str,
    ) -> list[GroupSelection]:
        """Group eligible candidates by their full lineage key."""
        by_group: dict[tuple[str, ...], list[EvidenceRecord]] = defaultdict(list)
        for row in rows:
            record = EvidenceRecord.from_row(row)
            by_group[record.lineage_key()].append(record)
        # Tier precedence is an existing rule: a source observation outranks a derived
        # value for the same economic fact. Keep only the lowest tier per economic key.
        min_tier: dict[tuple[str, ...], int] = {}
        for key in by_group:
            econ = key[:6]
            min_tier[econ] = min(min_tier.get(econ, int(key[6])), int(key[6]))
        groups: list[GroupSelection] = []
        for key, records in by_group.items():
            if int(key[6]) != min_tier[key[:6]]:
                continue
            records.sort(key=lambda r: (r.evidence_id, r.ingest_seq))
            latest_instant = max((getattr(r, column) or "" for r in records), default="")
            groups.append(
                GroupSelection(
                    concept=key[2],
                    period_start=key[4] or None,
                    period_end=key[5] or None,
                    unit=key[3],
                    revisions=len(records),
                    tier=int(key[6]),
                    latest_instant=latest_instant,
                    chosen=None,
                    records=records,
                )
            )
        groups.sort(key=lambda g: (g.period_end or "", g.period_start or "", g.concept, g.unit, g.tier))
        return groups

    def _conflict_kind(
        self,
        tips: Sequence[EvidenceRecord],
        resolutions: Mapping[str, RevisionResolution],
    ) -> str:
        def value(record: EvidenceRecord) -> str:
            return record.value_numeric if record.value_numeric is not None else (record.value_text or "")

        for left_index, left in enumerate(tips):
            for right in tips[left_index + 1 :]:
                if value(left) == value(right):
                    continue
                if left.accession_number and left.accession_number == right.accession_number:
                    return "same_filing"
        for tip in tips:
            if not any(value(tip) != value(other) for other in tips if other.evidence_id != tip.evidence_id):
                continue
            resolution = resolutions.get(tip.evidence_id)
            if tip.revision_kind in _REVISION_KINDS and resolution is not None and resolution.status == "failed":
                return "unresolved_revision"
        for left_index, left in enumerate(tips):
            for right in tips[left_index + 1 :]:
                if value(left) == value(right):
                    continue
                if (
                    (left.accession_number or "") != (right.accession_number or "")
                    and (left.availability_time or "") != (right.availability_time or "")
                ):
                    return "cross_filing"
        return "same_instant"

    def _resolve_group(
        self,
        records: Sequence[EvidenceRecord],
        *,
        column: str,
    ) -> tuple[SelectedFact | None, dict[str, Any] | None, list[dict[str, Any]]]:
        if not records:
            return None, None, []
        records = list(records)
        resolutions = {record.evidence_id: self._resolve_revision(record, records) for record in records}
        edges: list[dict[str, Any]] = []
        superseded_ids: set[str] = set()
        for record in records:
            resolution = resolutions[record.evidence_id]
            if resolution.status != "valid" or not resolution.target_id:
                continue
            target = next((item for item in records if item.evidence_id == resolution.target_id), None)
            if target is None or record.same_value(target):
                continue
            edges.append(
                {
                    "predecessor": target,
                    "successor": record,
                    "reason": resolution.reason,
                    "evidence_kind": resolution.evidence_kind,
                }
            )
            superseded_ids.add(target.evidence_id)
        tips = [record for record in records if record.evidence_id not in superseded_ids]
        if not tips:
            tips = list(records)
        latest_instant = max((getattr(record, column) or "" for record in tips), default="")
        values = {
            record.value_numeric if record.value_numeric is not None else (record.value_text or "")
            for record in tips
        }
        if len(values) > 1:
            conflict_kind = self._conflict_kind(tips, resolutions)
            ordered_candidates = sorted(tips, key=lambda record: (record.availability_time or "", record.evidence_id))
            contradiction = {
                "reason_code": "conflicting",
                "conflict_kind": conflict_kind,
                "concept": records[0].concept,
                "period_start": records[0].period_start,
                "period_end": records[0].period_end or "",
                "unit": records[0].unit,
                "time": latest_instant,
                "values": sorted(values),
                "evidence_ids": sorted(record.evidence_id for record in tips),
                "selected": None,
                "candidates": [self._candidate(record) for record in ordered_candidates],
                "accessions": sorted({record.accession_number for record in tips if record.accession_number}),
                "form_types": sorted({record.form_type for record in tips if record.form_type}),
                "note": "conflicting assertions are unresolved; no value is selected",
            }
            return None, contradiction, edges

        chosen = sorted(
            tips,
            key=lambda record: (
                getattr(record, column) or "",
                record.quality_rank()[0],
                record.quality_rank()[1],
                record.ingest_seq,
                record.evidence_id,
            ),
        )[0]
        predecessor_ids: set[str] = set()
        stack = [chosen.evidence_id]
        while stack:
            successor_id = stack.pop()
            for edge in edges:
                if edge["successor"].evidence_id != successor_id:
                    continue
                predecessor_id = edge["predecessor"].evidence_id
                if predecessor_id not in predecessor_ids:
                    predecessor_ids.add(predecessor_id)
                    stack.append(predecessor_id)
        predecessors = sorted(
            (record for record in records if record.evidence_id in predecessor_ids),
            key=lambda record: (record.availability_time or "", record.evidence_id),
        )
        applied_edges = [
            edge
            for edge in edges
            if edge["successor"].evidence_id in predecessor_ids | {chosen.evidence_id}
            and edge["predecessor"].evidence_id in predecessor_ids
        ]
        applied_edges.sort(
            key=lambda edge: (
                edge["predecessor"].availability_time or "",
                edge["predecessor"].evidence_id,
                edge["successor"].availability_time or "",
                edge["successor"].evidence_id,
            )
        )
        flags: list[str] = []
        if chosen.quality in {"suspect", "quarantined"}:
            flags.append(f"quality_{chosen.quality}")
        if len(records) > 1:
            flags.append("multiple_versions")
        if chosen.derivation_kind == "estimate":
            flags.append("estimated_value")
        if not chosen.availability_known:
            flags.append("availability_unknown")
        fact = self._fact_from_record(
            chosen,
            revisions=len(records),
            superseded=[record.evidence_id for record in predecessors],
            superseded_assertions=[self._candidate(record) for record in predecessors],
            supersessions=[self._edge_payload(edge) for edge in applied_edges],
            flags=flags,
        )
        return fact, None, edges

    def _fact_from_record(
        self,
        record: EvidenceRecord,
        *,
        revisions: int,
        superseded: list[str],
        flags: list[str],
        superseded_assertions: list[dict[str, Any]] | None = None,
        supersessions: list[dict[str, Any]] | None = None,
    ) -> SelectedFact:
        return SelectedFact(
            concept=record.concept,
            concept_label=record.concept_label,
            value=record.value_numeric,
            value_text=record.value_text,
            unit=record.unit,
            currency=record.currency,
            period_start=record.period_start,
            period_end=record.period_end,
            period_type=record.period_type,
            fiscal_year=record.fiscal_year,
            fiscal_period=record.fiscal_period,
            evidence_id=record.evidence_id,
            source_id=record.source_id,
            source_concept=f"{record.taxonomy}:{record.source_concept}" if record.taxonomy and record.source_concept else record.source_concept,
            derivation_kind=record.derivation_kind,
            derivation_rule=record.derivation_rule,
            quality=record.quality,
            verification=record.verification,
            availability_time=record.availability_time,
            availability_precision=record.availability_precision,
            availability_basis=record.availability_basis,
            observed_at=record.observed_at,
            accession_number=record.accession_number,
            form_type=record.form_type,
            revision_kind=record.revision_kind,
            revision_count=revisions,
            superseded_versions=superseded,
            availability_unknown=not record.availability_known,
            quality_flags=flags,
            lineage=record.lineage,
            limitations=record.limitations,
            status="selected",
            reason_code=None,
            superseded_assertions=superseded_assertions or [],
            supersessions=supersessions or [],
        )

    # --------------------------------------------------------------- provenance
    def provenance(self, evidence_id: str, *, include_raw_body: bool = False) -> ProvenanceReport:
        record = self.get(evidence_id)
        source = self.db.query_one("SELECT * FROM source WHERE source_id = ?", (record.source_id,))
        raw_document = None
        if record.raw_doc_id:
            row = self.db.query_one(
                "SELECT doc_id, url, content_hash, media_type, http_status, byte_size, retrieved_at, etag, last_modified"
                + (", body" if include_raw_body else "")
                + " FROM raw_document WHERE doc_id = ?",
                (record.raw_doc_id,),
            )
            if row is not None:
                raw_document = {key: row[key] for key in row.keys()}
                if raw_document.get("body") is not None:
                    raw_document["body"] = f"<{len(raw_document['body'])} bytes>"
        filing = None
        if record.accession_number:
            row = self.db.query_one("SELECT * FROM filing WHERE accession_number = ?", (record.accession_number,))
            if row is not None:
                filing = {key: row[key] for key in row.keys() if key != "doc_id"}

        lineage = record.lineage
        transformation: list[dict[str, Any]] = []
        if lineage:
            if "steps" in lineage and isinstance(lineage["steps"], list):
                transformation = list(lineage["steps"])
            elif "rule" in lineage:
                transformation = [{"step": "derived", "rule": lineage.get("rule"), "detail": lineage.get("description")}]

        derived_inputs: list[dict[str, Any]] = []
        for entry in lineage.get("inputs", []) if isinstance(lineage.get("inputs"), list) else []:
            input_id = entry.get("evidence_id")
            if not input_id:
                continue
            input_record = self.get(input_id, required=False)
            derived_inputs.append(
                {
                    "evidence_id": input_id,
                    "concept": entry.get("concept"),
                    "value": entry.get("value"),
                    "unit": entry.get("unit"),
                    "found": input_record is not None,
                    "availability_time": input_record.availability_time if input_record else None,
                    "accession_number": input_record.accession_number if input_record else None,
                }
            )

        limitations: list[str] = []
        if record.limitations:
            limitations.append(record.limitations)
        if not record.availability_known:
            limitations.append(
                "Public availability is not evidenced for this record; it is excluded from "
                "public-availability as-of queries by default."
            )
        elif record.availability_precision == "date":
            limitations.append(
                "Availability is known only to a calendar date and is treated as end-of-day UTC, "
                "so intraday as-of queries on that date will not return it."
            )
        if record.verification == Verification.UNCHECKED.value:
            limitations.append("Value has not been independently cross-validated.")
        if record.revision_kind != "original":
            limitations.append(
                f"This record is a {record.revision_kind} superseding an earlier version; earlier values are retained."
            )

        narrative = self._narrative(record, source, raw_document, filing, transformation, derived_inputs)
        return ProvenanceReport(
            evidence_id=evidence_id,
            record=record,
            source={k: source[k] for k in source.keys()} if source is not None else None,
            raw_document=raw_document,
            filing=filing,
            transformation=transformation,
            revision_chain=self.lineage(evidence_id),
            derived_inputs=derived_inputs,
            limitations=limitations,
            narrative=narrative,
        )

    def _narrative(
        self,
        record: EvidenceRecord,
        source: Mapping[str, Any] | None,
        raw_document: Mapping[str, Any] | None,
        filing: Mapping[str, Any] | None,
        transformation: list[dict[str, Any]],
        derived_inputs: list[dict[str, Any]],
    ) -> list[str]:
        lines: list[str] = []
        value = record.value_numeric or record.value_text
        lines.append(
            f"{record.concept} = {value} {record.unit} for period "
            f"{record.period_start or '(instant)'}..{record.period_end or '(none)'}."
        )
        lines.append(
            f"Asserted by source '{record.source_id}'"
            + (f" as element {record.taxonomy}:{record.source_concept}" if record.source_concept else "")
            + "."
        )
        if filing:
            lines.append(
                f"Filing {filing['accession_number']} ({filing['form_type']}) filed {filing['filed_date']}"
                + (f", accepted {filing['acceptance_datetime']}" if filing["acceptance_datetime"] else "")
                + "."
            )
        elif record.accession_number:
            lines.append(
                f"Filing {record.accession_number}"
                + (f" ({record.form_type})" if record.form_type else "")
                + (f" filed {record.filed_date}" if record.filed_date else "")
                + " (filing metadata not stored in this dataset)."
            )
        if record.availability_time:
            lines.append(
                f"Public availability: {record.availability_time} (precision {record.availability_precision}, "
                f"basis {record.availability_basis})."
            )
        else:
            lines.append("Public availability: NOT EVIDENCED.")
        lines.append(f"Atlas observed this record at {record.observed_at} (derivation: {record.derivation_kind}).")
        for step in transformation:
            detail = f" - {step.get('detail')}" if step.get("detail") else ""
            lines.append(f"Transformation: {step.get('step')}{detail}")
        for item in derived_inputs:
            lines.append(
                f"Derived from {item['concept']} = {item['value']} (evidence {item['evidence_id']}"
                + (f", accession {item['accession_number']}" if item.get("accession_number") else "")
                + ")."
            )
        if raw_document:
            lines.append(
                f"Raw document {raw_document.get('doc_id')} retrieved {raw_document.get('retrieved_at')} "
                f"(sha256 {str(raw_document.get('content_hash'))[:16]}..., {raw_document.get('byte_size')} bytes)."
            )
        return lines

    # -------------------------------------------------------------------- stats
    def stats(self, *, entity_id: str | None = None) -> dict[str, Any]:
        where = " WHERE entity_id = ?" if entity_id else ""
        params: tuple[Any, ...] = (entity_id,) if entity_id else ()
        total = int(self.db.scalar(f"SELECT COUNT(*) FROM evidence{where}", params, 0) or 0)
        by_concept = {
            row["concept"]: row["n"]
            for row in self.db.query(
                f"SELECT concept, COUNT(*) AS n FROM evidence{where} GROUP BY concept ORDER BY n DESC", params
            )
        }
        by_quality = {
            row["quality"]: row["n"]
            for row in self.db.query(f"SELECT quality, COUNT(*) AS n FROM evidence{where} GROUP BY quality", params)
        }
        by_derivation = {
            row["derivation_kind"]: row["n"]
            for row in self.db.query(
                f"SELECT derivation_kind, COUNT(*) AS n FROM evidence{where} GROUP BY derivation_kind", params
            )
        }
        unknown_availability = int(
            self.db.scalar(
                f"SELECT COUNT(*) FROM evidence{where}{' AND' if where else ' WHERE'} availability_precision = 'unknown'",
                params,
                0,
            )
            or 0
        )
        supersessions = int(self.db.scalar("SELECT COUNT(*) FROM evidence_supersession", default=0) or 0)
        accessions = int(
            self.db.scalar(
                f"SELECT COUNT(DISTINCT accession_number) FROM evidence{where}", params, 0
            )
            or 0
        )
        return {
            "entity_id": entity_id,
            "evidence_records": total,
            "distinct_accessions": accessions,
            "supersession_links": supersessions,
            "unknown_availability": unknown_availability,
            "by_concept": by_concept,
            "by_quality": by_quality,
            "by_derivation": by_derivation,
        }


def decimal_or_none(value: str | None):
    return parse_decimal(value) if value is not None else None
