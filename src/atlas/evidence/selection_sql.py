"""SQL implementation of candidate retrieval for point-in-time selection.

The Python engine fetches eligible candidates and the SQL engine expresses the same
temporal eligibility, concept filter and lineage grouping in SQL. Both then apply the
single shared ``atlas.select.point_in_time.v3`` contract for evidenced revision edges,
current tips, conflict refusal and candidate payloads. The differential test
``tests/test_selection_engines.py`` proves the two engines agree on facts,
contradictions and supersessions.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Sequence

from ..core.errors import ValidationError
from ..storage.db import Database
from .model import COLUMNS, EvidenceRecord

_SELECT_COLUMNS = ", ".join(COLUMNS)

_SQL_TEMPLATE = (
    f"SELECT {_SELECT_COLUMNS} FROM evidence "
    "WHERE entity_id = ? AND {temporal_clause}{concept_clause}"
)


@dataclass(slots=True)
class GroupSelection:
    """Eligible records grouped by lineage key before the shared policy resolves them."""

    concept: str
    period_start: str | None
    period_end: str | None
    unit: str
    revisions: int
    tier: int
    latest_instant: str
    chosen: EvidenceRecord | None = None
    conflicting: list[EvidenceRecord] | None = None
    records: list[EvidenceRecord] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.concept, self.period_start or "", self.period_end or "", self.unit)


def select_sql(
    db: Database,
    *,
    entity_id: str,
    ts: str,
    column: str,
    wanted: Sequence[str] | None,
    include_unknown: bool = False,
) -> list[GroupSelection]:
    """Return eligible lineage groups using SQL filtering and grouping."""
    if column not in {"availability_time", "observed_at"}:
        raise ValidationError("unsupported temporal column", column=column)
    if column == "availability_time" and include_unknown:
        temporal_clause = (
            "((availability_time IS NOT NULL AND availability_time <= ?) "
            "OR availability_precision = 'unknown')"
        )
    elif column == "availability_time":
        temporal_clause = "availability_time IS NOT NULL AND availability_time <= ?"
    else:
        temporal_clause = "observed_at IS NOT NULL AND observed_at <= ?"
    params: list[Any] = [entity_id, ts]
    concept_clause = ""
    if wanted:
        concept_clause = f" AND concept IN ({', '.join('?' for _ in wanted)})"
        params.extend(wanted)
    rows = db.query(
        _SQL_TEMPLATE.format(temporal_clause=temporal_clause, concept_clause=concept_clause),
        params,
    )
    by_group: dict[tuple[str, ...], list[EvidenceRecord]] = defaultdict(list)
    for row in rows:
        record = EvidenceRecord.from_row(row)
        by_group[record.lineage_key()].append(record)

    # Tier precedence: only the lowest tier per economic fact is eligible.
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
