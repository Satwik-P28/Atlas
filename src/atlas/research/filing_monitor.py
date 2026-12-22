"""On-demand monitoring of new SEC filings for companies already in the database.

``check`` asks the SEC what each company has filed, records the filings Atlas did not have, and
names the saved memos a new filing may affect. ``review_queue`` derives the same list from
storage, so an alert is not lost when nobody read the command's output.

It reuses the SEC client, the submissions parser, the filing table and the run log. It adds no
table, no background process and no language model.

What it does not do:

* It never re-values, rewrites or re-runs saved research.
* It does not say a filing is important to a price. Priority is a published rule over the form
  type and the 8-K item numbers.
* A failed check is reported as "not checked since", never as "nothing new".
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Callable, Iterable, Mapping

from ..core.errors import AtlasError, ParseError, ValidationError
from ..core.ids import ingestion_run_id, normalize_cik
from ..core.temporal import iso, parse_iso, utcnow
from ..ingestion.sec_client import SecClient
from ..ingestion.sec_submissions import FilingInfo, FilingRepository, parse_submissions
from ..ingestion.sec_sync import SEC_SUBMISSIONS_URL
from ..storage.db import Database
from ..storage.sources import SEC_EDGAR, SourceRegistry

SCHEMA = "atlas.filing_monitor.v1"
RULES_VERSION = "atlas.filing_priority.v1"
PRIORITIES = ("high", "medium", "low")

#: Items of Form 8-K that say earlier information can no longer be relied on, or that the
#: company's continuity or audit is in question.
HIGH_ITEMS = {
    "1.03": "bankruptcy or receivership",
    "4.01": "change of certifying accountant",
    "4.02": "earlier financial statements should no longer be relied on",
}
MEDIUM_ITEMS = {"2.02": "results of operations", "2.06": "material impairment"}
PERIODIC_FORMS = frozenset({"10-K", "10-Q", "10-KT", "10-QT", "20-F", "40-F"})
_RUN_COMMAND = "monitor filings "


def classify(form: str, items: Iterable[str] = ()) -> dict[str, Any]:
    """Priority of one filing, with the rule that decided it."""
    name = form.strip().upper()
    base = name[:-2] if name.endswith("/A") else name
    codes = [item.strip() for item in items if item and item.strip()]
    if base == "8-K":
        for table, priority in ((HIGH_ITEMS, "high"), (MEDIUM_ITEMS, "medium")):
            hits = [code for code in codes if code in table]
            if hits:
                return {
                    "priority": priority,
                    "rule": "8-K item " + ", ".join(hits),
                    "reason": "; ".join(table[code] for code in hits),
                }
    if base in PERIODIC_FORMS:
        if name.endswith("/A"):
            return {"priority": "high", "rule": "amended periodic report",
                    "reason": "an earlier annual or quarterly report was amended"}
        return {"priority": "medium", "rule": "periodic report",
                "reason": "new annual or quarterly report"}
    return {"priority": "low", "rule": "other form", "reason": "no specific rule applies"}


def _items_by_accession(payload: Mapping[str, Any]) -> dict[str, list[str]]:
    recent = (payload.get("filings") or {}).get("recent") or {}
    accessions, items = recent.get("accessionNumber") or [], recent.get("items") or []
    return {
        str(accession): [code for code in str(items[index] or "").split(",") if code.strip()]
        for index, accession in enumerate(accessions) if accession and index < len(items)
    }


def _stored_items(db: Database, rows: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    """8-K items for stored filings, read back from the archived SEC response."""
    documents = {row["doc_id"] for row in rows if row.get("doc_id")
                 and row["form_type"].strip().upper().startswith("8-K")}
    items: dict[str, list[str]] = {}
    for doc_id in sorted(documents):
        body = db.scalar("SELECT body FROM raw_document WHERE doc_id = ?", (doc_id,), default=None)
        try:
            payload = json.loads(body) if body else None
        except ValueError:
            continue
        if isinstance(payload, Mapping):
            items.update(_items_by_accession(payload))
    return items


def _available(filed_date: str, acceptance: str | None) -> str:
    # With only a filing date, the filing is treated as public at the end of that day, so it is
    # never reported as available earlier than it could have been.
    return acceptance or f"{filed_date}T23:59:59Z"


def _memos(db: Database, issuer_id: str) -> list[dict[str, Any]]:
    """The newest version of each saved memo for one issuer."""
    newest: dict[str, dict[str, Any]] = {}
    for row in db.query(
        "SELECT object_id, name, version, document_json, created_at FROM research_object "
        "WHERE kind = 'memo' ORDER BY created_at, rowid"
    ):
        spec = json.loads(row["document_json"]).get("spec") or {}
        if spec.get("issuer_id") != issuer_id or not spec.get("cutoff"):
            continue
        manifest = spec.get("manifest") or {}
        newest[row["name"]] = {
            "object_id": row["object_id"], "name": row["name"], "version": row["version"],
            "cutoff": spec["cutoff"],
            "evidence_ids": list(manifest.get("evidence_dependencies") or []),
        }
    return list(newest.values())


def _cited_filings(db: Database, evidence_ids: list[str]) -> set[str]:
    found: set[str] = set()
    for start in range(0, len(evidence_ids), 400):
        chunk = evidence_ids[start:start + 400]
        found.update(
            row["accession_number"] for row in db.query(
                "SELECT DISTINCT accession_number FROM evidence WHERE accession_number IS NOT NULL "
                "AND evidence_id IN (" + ",".join("?" for _ in chunk) + ")", chunk))
    return found


def _affected(db: Database, issuer_id: str, filing: Mapping[str, Any],
              memos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    moment = parse_iso(_available(filing["filed_date"], filing["acceptance_datetime"]))
    amended: set[str] = set()
    if filing["is_amendment"] and filing["period_of_report"]:
        amended = {
            row["accession_number"] for row in db.query(
                "SELECT accession_number FROM filing WHERE issuer_id = ? AND form_type = ? "
                "AND period_of_report = ? AND accession_number != ?",
                (issuer_id, filing["form_type"].strip().upper().removesuffix("/A"),
                 filing["period_of_report"], filing["accession_number"]))
        }
    result = []
    for memo in memos:
        if moment <= parse_iso(memo["cutoff"]):
            continue
        cited = sorted(amended & memo["cited"]) if amended else []
        result.append({
            "object_id": memo["object_id"], "name": memo["name"], "version": memo["version"],
            "cutoff": memo["cutoff"],
            "reason": "cites_amended_filing" if cited else "filed_after_cutoff",
            "cited_filings": cited,
            # The submissions feed does not name the report an amendment corrects.
            "link_basis": "same company, form and period; inferred" if cited else "filing time",
            "action": "review; Atlas has not changed or re-run it",
        })
    return result


def _event(db: Database, issuer: Mapping[str, Any], filing: Mapping[str, Any],
           items: list[str] | None, memos: list[dict[str, Any]]) -> dict[str, Any]:
    decided = classify(filing["form_type"], items or ())
    if items is None and filing["form_type"].strip().upper().startswith("8-K"):
        decided = {"priority": "low", "rule": "8-K items not stored",
                   "reason": "the archived SEC response does not give this filing's item numbers"}
    return {
        "event_id": f"SEC-FILING-{filing['accession_number']}",
        "kind": "filing",
        "epistemic_state": "observed",
        "source_tier": "official",
        "issuer_id": issuer["issuer_id"],
        "issuer": issuer["legal_name"],
        "cik": filing["cik"],
        "accession_number": filing["accession_number"],
        "form_type": filing["form_type"],
        "items": items,
        "is_amendment": bool(filing["is_amendment"]),
        "period_of_report": filing["period_of_report"],
        "filed_date": filing["filed_date"],
        "available_at": _available(filing["filed_date"], filing["acceptance_datetime"]),
        "availability_basis": (
            "sec_acceptance" if filing["acceptance_datetime"] else "end_of_filing_date"),
        "url": (
            f"https://www.sec.gov/Archives/edgar/data/{int(filing['cik'])}/"
            f"{filing['accession_number'].replace('-', '')}/"),
        **decided,
        "affected_research": _affected(db, issuer["issuer_id"], filing, memos),
    }


def _with_citations(db: Database, memos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**memo, "cited": _cited_filings(db, memo["evidence_ids"])} for memo in memos]


def _issuers(db: Database, ciks: Iterable[str] | None) -> list[dict[str, Any]]:
    rows = [dict(row) for row in db.query(
        "SELECT issuer_id, legal_name, cik FROM issuer WHERE cik IS NOT NULL ORDER BY cik")]
    for row in rows:
        row["cik"] = normalize_cik(row["cik"])
    if ciks is None:
        return rows
    wanted = list(dict.fromkeys(normalize_cik(cik) for cik in ciks))
    known = {row["cik"]: row for row in rows}
    missing = [cik for cik in wanted if cik not in known]
    if missing:
        raise ValidationError(
            "these companies are not in the database; run 'atlas sec sync' first", ciks=missing)
    return [known[cik] for cik in wanted]


def _last_success(db: Database, cik: str) -> str | None:
    return db.scalar(
        "SELECT MAX(finished_at) FROM ingestion_run WHERE command = ? AND status = 'completed'",
        (_RUN_COMMAND + cik,), default=None)


def _log(db: Database, cik: str, moment: str, status: str, stats: dict[str, Any],
         error: str | None) -> None:
    command = _RUN_COMMAND + cik
    db.execute(
        "INSERT INTO ingestion_run (run_id, command, started_at, finished_at, status, stats_json, "
        "error) VALUES (?,?,?,?,?,?,?) ON CONFLICT(run_id) DO NOTHING",
        (ingestion_run_id(command, f"{moment}:{status}"), command, moment, moment, status,
         json.dumps(stats, sort_keys=True), error))


def _ordering(filing: FilingInfo) -> tuple[str, str]:
    """Newest-first display order. A date-only filing sorts at the end of its day."""
    return _available(filing.filed_date, filing.acceptance_datetime), filing.accession_number


def check(db: Database, client: SecClient, *, ciks: Iterable[str] | None = None,
          minimum_priority: str = "low",
          clock: Callable[[], Any] = utcnow) -> dict[str, Any]:
    """Ask the SEC for new filings. One failing company does not stop the others."""
    if minimum_priority not in PRIORITIES:
        raise ValidationError("unknown priority", priority=minimum_priority,
                              supported=list(PRIORITIES))
    allowed = PRIORITIES[:PRIORITIES.index(minimum_priority) + 1]
    source_id = SourceRegistry(db).ensure(SEC_EDGAR)
    repository = FilingRepository(db)
    events: list[dict[str, Any]] = []
    companies: list[dict[str, Any]] = []
    for issuer in _issuers(db, ciks):
        cik = issuer["cik"]
        moment = iso(clock())
        previous = _last_success(db, cik)
        row = {"issuer_id": issuer["issuer_id"], "issuer": issuer["legal_name"], "cik": cik}
        try:
            payload, fetched = client.get_json(SEC_SUBMISSIONS_URL.format(cik=cik))
            if not isinstance(payload, Mapping):
                raise ParseError("the SEC response is not an object", cik=cik)
            parsed = parse_submissions(payload)
            if parsed.cik != cik:
                raise ParseError("the SEC answered for another company", cik=cik, found=parsed.cik)
        except AtlasError as exc:
            _log(db, cik, moment, "failed", {}, exc.code)
            companies.append({
                **row, "status": "not_checked", "last_checked_at": previous,
                "error": exc.code, "message": exc.message,
                "note": "New filings may exist. This is not a statement that there are none.",
            })
            continue
        known = repository.filing_index(cik)
        unseen = [item for item in parsed.filings if item.accession_number not in known]
        # Compared by day: the SEC can list two filings from one day in either order.
        newest = max((item.filed_date for item in known.values()), default=None)
        fresh = [item for item in unseen if newest is not None and item.filed_date >= newest]
        with db.transaction():
            repository.upsert_many(unseen, issuer_id=issuer["issuer_id"], source_id=source_id,
                                   doc_id=fetched.doc_id)
            _log(db, cik, moment, "completed",
                 {"new": len(fresh), "older": len(unseen) - len(fresh)}, None)
        items = _items_by_accession(payload)
        memos = _with_citations(db, _memos(db, issuer["issuer_id"])) if fresh else []
        found = []
        for item in sorted(fresh, key=_ordering, reverse=True):
            event = _event(db, issuer, {**item.to_dict(), "cik": cik},
                           items.get(item.accession_number, []), memos)
            if event["priority"] in allowed:
                found.append(event)
        events.extend(found)
        companies.append({
            **row, "status": "baseline" if newest is None else "checked",
            "last_checked_at": moment, "previous_check_at": previous,
            "new_filings": len(fresh), "shown": len(found),
            # Older filings Atlas simply did not hold are stored but are not news.
            "older_filings_added": len(unseen) - len(fresh),
        })
    failed = sum(item["status"] == "not_checked" for item in companies)
    return {
        "schema": SCHEMA, "rules": RULES_VERSION, "checked_at": iso(clock()),
        "companies": companies, "events": events,
        "complete": failed == 0,
        "summary": (
            f"{len(events)} new filing(s) from {len(companies) - failed} of {len(companies)} "
            "companies checked" + (f"; {failed} could not be checked" if failed else "")),
        "automatic_changes": False,
        "facts_note": "Financial values are not updated here. Run 'atlas sec sync' for them.",
    }


def review_queue(db: Database, *, ciks: Iterable[str] | None = None,
                 minimum_priority: str = "medium") -> dict[str, Any]:
    """Saved memos with a later stored filing. Reads storage only and uses no network."""
    if minimum_priority not in PRIORITIES:
        raise ValidationError("unknown priority", priority=minimum_priority,
                              supported=list(PRIORITIES))
    allowed = PRIORITIES[:PRIORITIES.index(minimum_priority) + 1]
    entries, companies = [], []
    for issuer in _issuers(db, ciks):
        companies.append({"issuer": issuer["legal_name"], "cik": issuer["cik"],
                          "last_checked_at": _last_success(db, issuer["cik"])})
        memos = _memos(db, issuer["issuer_id"])
        if not memos:
            continue
        earliest = min(parse_iso(memo["cutoff"]) for memo in memos)
        rows = [dict(row) for row in db.query(
            "SELECT * FROM filing WHERE issuer_id = ? AND filed_date >= ? "
            "ORDER BY filed_date DESC, accession_number DESC",
            # The filing date is Eastern time and a cutoff is UTC, so start two days early. The
            # exact comparison is made per memo below.
            (issuer["issuer_id"], iso(earliest - timedelta(days=2))[:10]))]
        items = _stored_items(db, rows)
        memos = _with_citations(db, memos)
        for row in rows:
            row["cik"] = issuer["cik"]
            event = _event(db, issuer, row, items.get(row["accession_number"]), memos)
            # Without stored 8-K items the priority is unknown, so the filing stays visible.
            if event["affected_research"] and (
                    event["priority"] in allowed or event["rule"] == "8-K items not stored"):
                entries.append(event)
    return {
        "schema": SCHEMA, "rules": RULES_VERSION, "events": entries, "companies": companies,
        "summary": f"{len(entries)} filing(s) are later than a saved memo's cutoff",
        "automatic_changes": False,
    }
