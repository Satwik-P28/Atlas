# ADR 0004 — Temporal evidence model

- **Status**: accepted (Phase 1)
- **Date**: 2026-11-03

## Context

The specification calls this the most important architectural component of Phase 1 and
requires that an as-of query must never substitute a later restatement for the
information available at the requested historical date. It also requires distinguishing:

* **Question A** — what information was *publicly available* at time T?
* **Question B** — what information had *Atlas actually ingested* by time T?

Conflating event time, reporting period, publication time and ingestion time is the
canonical source of look-ahead bias in financial research.

## Decision

### 1. Evidence records are immutable assertions

One record = one source document asserting one concept for one entity over one period in
one unit. Corrections and restatements **insert**; they never update. The identity tuple
includes source, entity, concept, accession, full period, unit, value, evidenced
availability and revision kind, which makes ingestion idempotent and makes a changed
value a genuinely different record.

### 2. Four times, stored separately

Reporting period (`period_start`, `period_end`, `period_type`), effective interval
(`valid_from`, `valid_to`), publication (`filed_date`, `acceptance_datetime`,
`availability_time` + `precision` + `basis`), and system observation (`observed_at`,
`ingest_seq`).

### 3. Availability must be evidenced, and its absence is data

* `exact` — SEC `acceptanceDateTime`.
* `date` — only a filing date is known; pinned to **end of day UTC**. A query for that
  day therefore does not see the fact, which is the conservative direction.
* `unknown` — no timing evidence. Stored, excluded from availability queries by default,
  and counted in `excluded_unknown_availability` so the result is not misrepresented as
  complete.

Atlas never invents a timestamp, and never upgrades unknown to known.

### 4. Two explicit query modes, no default that hides the distinction

`AsOfMode.PUBLIC_AVAILABLE` filters on `availability_time`; `AsOfMode.ATLAS_INGESTED`
filters on `observed_at`. Both are exposed in the API and the CLI, results carry the mode
and the policy id, and tests assert they give different answers for the same instant when
publication and ingestion differ.

### 5. Supersession only with an explicit revision and target link

A later filing repeating a prior value is a new observation, not a revision. Marking it
superseded would misstate the source history. A supersession edge is created only when all
of these hold: the records share the same lineage key; both have non-empty distinct
accessions; the later record's revision kind is `amendment`, `restatement` or `correction`
with direct provenance for that kind; exactly one target link resolves inside the lineage
(`record.supersedes` and/or `filing.amends_accession`); and both records have known public
availability with the revision not earlier than its target. Form `/A` alone is
filing-level evidence only and is not a target link. Value change, chronology, different
accessions or ingestion order never create an edge. A later or same-instant filing that
does not validly supersede is a competing assertion: differing values are a conflict and
no value is selected.

### 6. Conflicts are refused, not adjudicated

Two records can share an availability instant or differ in availability date and still
assert different values for the same fact. Quality, verification, `ingest_seq`, ingestion
order, availability order and accession order are never used to choose a winner. The
conflict keeps both candidates with full provenance, reports `reason_code="conflicting"`
and a `conflict_kind` (`same_filing`, `unresolved_revision`, `cross_filing` or
`same_instant`), and leaves `selected=null`. Deterministic ordering still applies to the
earliest evidence of an unchanged value and to candidate lists.

### 7. Selection policy is versioned and explained

`atlas.select.point_in_time.v3`: lowest basis tier first (source beats derived); eligible
candidates at the query instant grouped by lineage; valid evidenced revision edges only;
conflicts refused with both candidates; earliest evidence of an unchanged value; restated
or amended values retain their predecessors in `superseded_assertions` and
`supersessions`. Results always carry completeness, exclusions, contradictions and
supersessions. Earlier policy ids remain named on historical results (ADR 0009 records
v2 and the v3 change).

## Consequences

* Look-ahead prevention lives in the data layer, so every future backtester inherits it.
* Storage grows monotonically: a full restatement history is retained. At 5.7k facts per
  large issuer this is trivial; at whole-market scale, archival policy will be needed.
* Consumers must choose a mode. That is intentional friction: silence is how look-ahead
  bugs are born.
* Date-precision availability is deliberately pessimistic; researchers who need intraday
  precision must ingest the filing metadata that provides acceptance timestamps (Phase 1
  already does this for the filings it fetches).
