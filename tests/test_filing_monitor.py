"""Filing monitor, tested by replaying a real archived SEC response.

The Apple payload is the one in ``fixtures/sec``. ``_as_of`` keeps only what had been filed by a
date, so "before" and "after" are real states and not invented filings. The amendment case uses
the repository's synthetic restatement issuer, because the Apple archive holds no amended report.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from atlas.cli import main
from atlas.core.errors import ValidationError
from atlas.ingestion.sec_client import SecClient
from atlas.ingestion.sec_sync import SecIngestor
from atlas.research import filing_monitor as monitor
from atlas.research.objects import ResearchObjectStore
from conftest import APPLE_CIK, RESTATEMENT_CIK, RESTATEMENT_FIXTURES, SEC_FIXTURES

BEFORE = "2026-04-25"


def _load(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def apple():
    return _load(SEC_FIXTURES, f"submissions_CIK{APPLE_CIK}.json")


def _as_of(payload, day):
    result = copy.deepcopy(payload)
    recent = result["filings"]["recent"]
    keep = [i for i, filed in enumerate(recent["filingDate"]) if filed <= day]
    result["filings"]["recent"] = {
        key: [values[i] for i in keep] for key, values in recent.items()}
    return result


class Sec:
    """Stands in for the network. Everything above the socket is production code."""

    def __init__(self, payloads):
        self.payloads, self.calls, self.failing = payloads, [], set()

    def __call__(self, request, timeout):
        cik = request.full_url.rsplit("CIK", 1)[1].split(".")[0]
        self.calls.append(cik)
        if cik in self.failing:
            return 503, {}, b""
        return 200, {"Content-Type": "application/json"}, json.dumps(self.payloads[cik]).encode()


def _client(db, sec):
    return SecClient(user_agent="Atlas/0.1 offline@example.com", db=db, transport=sec,
                     max_retries=1, sleep=lambda _s: None, jitter=lambda: 0.0)


@pytest.fixture()
def loaded(db, apple):
    SecIngestor(db).sync_payloads(
        APPLE_CIK, submissions_payload=_as_of(apple, BEFORE),
        companyfacts_payload=_load(SEC_FIXTURES, f"companyfacts_CIK{APPLE_CIK}.json"))
    return db


def _issuer(db, cik):
    return db.scalar("SELECT issuer_id FROM issuer WHERE cik = ?", (cik,))


def _save_memo(db, issuer_id, cutoff, *, name="thesis", version="1.0.0", evidence=None):
    evidence = evidence or [db.scalar(
        "SELECT evidence_id FROM evidence WHERE entity_id = ? ORDER BY evidence_id LIMIT 1",
        (issuer_id,))]
    return ResearchObjectStore(db).create({
        "schema_version": "atlas.research_object.v1", "kind": "memo", "name": name,
        "version": version, "status": "draft", "description": "test memo", "as_of": cutoff,
        "mode": "public_available", "evidence_ids": evidence,
        "spec": {"issuer_id": issuer_id, "cutoff": cutoff, "sections": [], "claims": [],
                 "integrity": {}, "manifest": {"evidence_dependencies": evidence}},
    })["object_id"]


# --------------------------------------------------------------------------- detection
def test_real_filings_after_the_stored_state_are_reported(loaded, apple):
    sec = Sec({APPLE_CIK: apple})
    result = monitor.check(loaded, _client(loaded, sec))
    recent = apple["filings"]["recent"]
    expected = {a for a, filed in zip(recent["accessionNumber"], recent["filingDate"])
                if filed > BEFORE}
    assert {event["accession_number"] for event in result["events"]} == expected
    assert len(expected) > 10
    by_date = {(e["form_type"], e["filed_date"]): e for e in result["events"]}
    results = by_date["8-K", "2026-07-30"]
    assert (results["items"], results["priority"]) == (["2.02", "9.01"], "medium")
    assert by_date["10-Q", "2026-07-31"]["priority"] == "medium"
    assert all(e["epistemic_state"] == "observed" and e["source_tier"] == "official"
               for e in result["events"])
    assert result["complete"] is True and result["automatic_changes"] is False


def test_the_same_answer_twice_reports_nothing_new(loaded, apple):
    client = _client(loaded, Sec({APPLE_CIK: apple}))
    assert monitor.check(loaded, client)["events"]
    rows = loaded.row_count("filing")
    again = monitor.check(loaded, client)
    assert again["events"] == [] and again["companies"][0]["status"] == "checked"
    assert loaded.row_count("filing") == rows


def test_an_older_filing_atlas_lacked_is_stored_but_is_not_news(loaded, apple):
    gone = loaded.scalar("SELECT accession_number FROM filing WHERE cik = ? "
                         "ORDER BY filed_date LIMIT 1", (APPLE_CIK,))
    loaded.execute("UPDATE evidence SET accession_number = accession_number")
    loaded.execute("DELETE FROM filing WHERE accession_number = ?", (gone,))
    result = monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: _as_of(apple, BEFORE)})))
    assert result["events"] == []
    assert result["companies"][0]["older_filings_added"] == 1


def test_monitoring_changes_no_evidence_and_no_saved_memo(loaded, apple):
    issuer = _issuer(loaded, APPLE_CIK)
    memo = _save_memo(loaded, issuer, "2026-04-26T00:00:00Z")
    before = (loaded.row_count("evidence"), ResearchObjectStore(loaded).get(memo))
    monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: apple})))
    assert (loaded.row_count("evidence"), ResearchObjectStore(loaded).get(memo)) == before


# --------------------------------------------------------------------------- failure
def test_an_outage_is_not_reported_as_nothing_new(loaded, apple):
    sec = Sec({APPLE_CIK: _as_of(apple, BEFORE)})
    client = _client(loaded, sec)
    first = datetime(2026, 12, 1, tzinfo=timezone.utc)
    monitor.check(loaded, client, clock=lambda: first)
    sec.failing.add(APPLE_CIK)
    result = monitor.check(loaded, client, clock=lambda: first + timedelta(days=1))
    company = result["companies"][0]
    assert result["complete"] is False
    assert (company["status"], company["error"]) == ("not_checked", "provider_unavailable")
    assert company["last_checked_at"].startswith("2026-12-01")
    assert "could not be checked" in result["summary"]


def test_one_failing_company_does_not_stop_the_others(loaded, apple):
    SecIngestor(loaded).sync_payloads(
        RESTATEMENT_CIK, submissions_payload=_load(RESTATEMENT_FIXTURES, "submissions.json"),
        companyfacts_payload=_load(RESTATEMENT_FIXTURES, "companyfacts.json"))
    sec = Sec({APPLE_CIK: apple})
    sec.failing.add(RESTATEMENT_CIK)
    result = monitor.check(loaded, _client(loaded, sec))
    assert {c["cik"]: c["status"] for c in result["companies"]} == {
        APPLE_CIK: "checked", RESTATEMENT_CIK: "not_checked"}
    assert result["events"]


@pytest.mark.parametrize("body", [{}, [], {"cik": "789019", "name": "Another company"}])
def test_a_wrong_answer_is_refused_and_stores_no_filing(loaded, body):
    rows = loaded.row_count("filing")
    result = monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: body})))
    assert result["companies"][0]["status"] == "not_checked"
    assert loaded.row_count("filing") == rows


def test_an_unknown_company_is_refused_before_any_request(loaded, apple):
    sec = Sec({APPLE_CIK: apple})
    with pytest.raises(ValidationError):
        monitor.check(loaded, _client(loaded, sec), ciks=["789019"])
    assert sec.calls == []


# --------------------------------------------------------------------------- saved research
def test_a_saved_memo_is_listed_only_for_filings_after_its_cutoff(loaded, apple):
    issuer = _issuer(loaded, APPLE_CIK)
    old = _save_memo(loaded, issuer, "2026-04-26T00:00:00Z", name="old")
    new = _save_memo(loaded, issuer, "2026-12-21T00:00:00Z", name="new")
    monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: apple})))
    queue = monitor.review_queue(loaded)
    named = {item["object_id"] for event in queue["events"] for item in event["affected_research"]}
    assert old in named and new not in named
    # Item numbers are recovered from the archived response, so the priority survives the run.
    assert any(event["items"] == ["2.02", "9.01"] for event in queue["events"])


def test_only_the_newest_version_of_a_memo_is_listed(loaded, apple):
    issuer = _issuer(loaded, APPLE_CIK)
    _save_memo(loaded, issuer, "2026-04-26T00:00:00Z", version="1.0.0")
    _save_memo(loaded, issuer, "2026-12-21T00:00:00Z", version="1.0.1")
    monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: apple})))
    assert monitor.review_queue(loaded)["events"] == []


def test_an_amendment_names_the_memo_that_cites_the_amended_report(db):
    payload = _load(RESTATEMENT_FIXTURES, "submissions.json")
    recent = payload["filings"]["recent"]
    index = next(i for i, form in enumerate(recent["form"]) if form.endswith("/A"))
    day = recent["filingDate"][index]
    earlier = (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()
    SecIngestor(db).sync_payloads(
        RESTATEMENT_CIK, submissions_payload=_as_of(payload, earlier),
        companyfacts_payload=_load(RESTATEMENT_FIXTURES, "companyfacts.json"))
    issuer = _issuer(db, RESTATEMENT_CIK)
    original = db.scalar(
        "SELECT accession_number FROM filing WHERE period_of_report = ? AND is_amendment = 0",
        (recent["reportDate"][index],))
    cited = db.scalar("SELECT evidence_id FROM evidence WHERE accession_number = ? "
                      "ORDER BY evidence_id LIMIT 1", (original,))
    memo = _save_memo(db, issuer, f"{earlier}T00:00:00Z", evidence=[cited])
    other = db.scalar("SELECT evidence_id FROM evidence WHERE accession_number != ? "
                      "ORDER BY evidence_id LIMIT 1", (original,))
    unrelated = _save_memo(db, issuer, f"{earlier}T00:00:00Z", name="other", evidence=[other])
    result = monitor.check(db, _client(db, Sec({RESTATEMENT_CIK: payload})))
    event = next(e for e in result["events"] if e["is_amendment"])
    assert event["priority"] == "high"
    by_memo = {item["object_id"]: item for item in event["affected_research"]}
    assert by_memo[unrelated]["reason"] == "filed_after_cutoff"
    affected = by_memo[memo]
    assert (affected["object_id"], affected["reason"]) == (memo, "cites_amended_filing")
    assert affected["cited_filings"] == [original] and "inferred" in affected["link_basis"]


def test_an_evening_filing_is_not_missed_by_the_date_window(loaded, apple):
    # Edited times: filed on 1 May Eastern time, accepted at 01:00 UTC on 2 May.
    monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: apple})))
    accession = loaded.scalar("SELECT accession_number FROM filing WHERE form_type = '10-Q' "
                              "AND filed_date = '2026-05-01'")
    loaded.execute("UPDATE filing SET acceptance_datetime = '2026-05-02T01:00:00Z' "
                   "WHERE accession_number = ?", (accession,))
    _save_memo(loaded, _issuer(loaded, APPLE_CIK), "2026-05-02T00:30:00Z")
    queue = monitor.review_queue(loaded)
    assert accession in {event["accession_number"] for event in queue["events"]}


# --------------------------------------------------------------------------- rules
@pytest.mark.parametrize("form,items,priority", [
    ("8-K", ["4.02"], "high"), ("8-K", ["2.02", "4.01"], "high"), ("8-K/A", ["1.03"], "high"),
    ("8-K", ["2.02"], "medium"), ("8-K", ["5.02"], "low"), ("8-K", [], "low"),
    ("10-K", [], "medium"), ("10-K/A", [], "high"), ("10-q/a", [], "high"), ("4", [], "low"),
    ("", [], "low"),
])
def test_priority_rules(form, items, priority):
    decided = monitor.classify(form, items)
    assert decided["priority"] == priority and decided["rule"] and decided["reason"]


def test_priority_filter_hides_rows_but_keeps_the_count(loaded, apple):
    result = monitor.check(loaded, _client(loaded, Sec({APPLE_CIK: apple})),
                           minimum_priority="medium")
    company = result["companies"][0]
    assert {e["priority"] for e in result["events"]} == {"medium"}
    assert company["new_filings"] > company["shown"] > 0


def test_command_line_review_needs_no_network(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "a.db"), "--json", "monitor", "review"]) == 0
    assert json.loads(capsys.readouterr().out)["events"] == []


def test_command_line_check_requires_a_contact(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("ATLAS_SEC_USER_AGENT", raising=False)
    assert main(["--db", str(tmp_path / "a.db"), "monitor", "check"]) == 2
    assert "User-Agent" in capsys.readouterr().err
