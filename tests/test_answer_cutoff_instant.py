"""A timestamped ``as_of`` is an instant; only a bare date means the end of that UTC day.

The filing below is accepted at 12:00Z and modelled as public at 12:15Z. Widening a cutoff
of 12:14:59Z to the end of the day would let every answer surface quote it before it was
public, which is the lookahead these tests pin shut.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("fastapi", reason="the terminal API requires the terminal extra")

from fastapi.testclient import TestClient  # noqa: E402

from atlas.core.errors import TemporalError  # noqa: E402
from atlas.core.temporal import iso, utcnow  # noqa: E402
from atlas.mcp.tools import ToolContext, resolve_financial_question, search_filings  # noqa: E402
from atlas.research.certificate_verify import build_source_manifest  # noqa: E402
from atlas.research.comparison import CompanyComparisonService  # noqa: E402
from atlas.research.filing_evidence import cutoff_instant  # noqa: E402
from atlas.research.financial_concepts import ConceptResolver, bind  # noqa: E402
from atlas.research.knowledge import KnowledgeEngine  # noqa: E402
from atlas.storage.db import Database  # noqa: E402
from atlas.terminal.api import create_app  # noqa: E402

ISSUER = "ISS-CUTOFF"
ACCESSION = "0000000044-23-000001"
LOCAL = {"host": "127.0.0.1:8000"}
AVAILABLE_AT = "2023-02-10T12:15:00Z"
JUST_BEFORE = ["2023-02-10T12:14:59Z", "2023-02-10T07:14:59-05:00", "2023-02-10T12:14:59.999Z"]
AT_OR_AFTER = [AVAILABLE_AT, "2023-02-10T07:15:00-05:00", "2023-02-10"]

HTML = b"""<html><body>
<p>Item 8. Financial Statements</p>
<p>CONSOLIDATED STATEMENTS OF INCOME</p>
<p>($ in millions)</p>
<table>
<tr><td>Year</td><td>2022</td><td>2021</td></tr>
<tr><td>Net sales</td><td>34,229</td><td>35,355</td></tr>
<tr><td>Cost of sales</td><td>21,000</td><td>21,500</td></tr>
<tr><td>Gross profit</td><td>13,229</td><td>13,855</td></tr>
</table></body></html>"""


def _build(path, *, acceptance: str | None = "2023-02-10T12:00:00Z") -> None:
    database = Database(path)
    database.migrate()
    now = iso(utcnow())
    database.execute(
        "INSERT INTO source (source_id, name, kind, redistribution, created_at) "
        "VALUES ('sec-edgar','SEC EDGAR','sec_edgar','public_domain',?)", (now,))
    database.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,'company',1,'test',?,?)",
        (ISSUER, "0000000044", "Cutoff Fixture Co", now, now))
    KnowledgeEngine(database).ingest_document(
        issuer_id=ISSUER, accession=ACCESSION, form_type="10-K", html=HTML,
        filed_date="2023-02-10", acceptance_time=acceptance,
        period_of_report="2022-12-31", rights="public_domain",
        primary_document_url=f"https://www.sec.gov/Archives/{ACCESSION}.htm")
    database.close()


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "cutoff.db"
    _build(path)
    return path


@pytest.fixture()
def date_only_path(tmp_path):
    """A filing whose publication is evidenced only to a calendar date."""
    path = tmp_path / "date_only.db"
    _build(path, acceptance=None)
    return path


def _question(as_of: str) -> dict:
    return {"issuer_id": ISSUER, "concept": "revenue", "period": "2022", "as_of": as_of}


def _post(path, route: str, body: dict):
    client = TestClient(create_app(path), raise_server_exceptions=False)
    return client.post(route, headers=LOCAL, json=body)


# ------------------------------------------------------------------ the shared cutoff rule
@pytest.mark.parametrize("given, expected", [
    ("2023-02-10", "2023-02-10T23:59:59Z"),
    ("20230210", "2023-02-10T23:59:59Z"),
    ("2023-02-10T00:00:00Z", "2023-02-10T00:00:00Z"),
    ("2023-02-10T20:59:00Z", "2023-02-10T20:59:00Z"),
    ("2023-02-10T20:59:00-05:00", "2023-02-11T01:59:00Z"),
    ("2023-02-10T20:59:59.900Z", "2023-02-10T20:59:59Z"),
    ("20230210", "2023-02-10T23:59:59Z"),
    # ``date`` and ``datetime`` read this differently: ISO week 6, day 5 or Monday 10:00.
    ("2023W06510", "2023-02-06T10:00:00Z"),
    (None, None),
    ("", None),
])
def test_only_a_bare_date_means_end_of_day(given, expected) -> None:
    assert cutoff_instant(given) == expected


@pytest.mark.parametrize("value", [
    "2023-02-30", "2023-13-01T00:00:00Z", "yesterday",
    # ``date.fromisoformat`` ignores the tail of these and would call them bare dates.
    "20230210T0", "20230210T9", "20230210 9", "2023021000",
    # Real wall-clock times whose UTC instant does not exist.
    "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-10:00",
])
def test_an_impossible_cutoff_is_a_typed_refusal(value) -> None:
    with pytest.raises(TemporalError):
        cutoff_instant(value)


def test_a_date_only_availability_is_pinned_to_the_end_of_its_day() -> None:
    from atlas.core.temporal import conservative_instant
    assert conservative_instant("2023-02-10") == "2023-02-10T23:59:59Z"
    assert conservative_instant(AVAILABLE_AT) == AVAILABLE_AT


def test_an_early_year_sorts_before_every_filing() -> None:
    """Cutoffs are compared as text, so the year must keep its four digits."""
    assert cutoff_instant("0999-01-01") == "0999-01-01T23:59:59Z"


# --------------------------------------------------------------------- every answer surface
@pytest.mark.parametrize("route", ["/api/answers/resolve", "/api/answers/certificate"])
@pytest.mark.parametrize("as_of", JUST_BEFORE)
def test_rest_refuses_a_filing_that_was_not_yet_public(db_path, route, as_of) -> None:
    response = _post(db_path, route, _question(as_of))
    assert response.status_code == 422, response.text
    assert response.json()["error"]["context"]["reason"] == "no_candidate_row"


@pytest.mark.parametrize("as_of", AT_OR_AFTER)
def test_rest_answers_once_the_filing_is_public(db_path, as_of) -> None:
    response = _post(db_path, "/api/answers/certificate", _question(as_of))
    assert response.status_code == 200, response.text
    certificate = response.json()["certificate"]
    assert certificate["information_cutoff"] == cutoff_instant(as_of)


@pytest.mark.parametrize("as_of", JUST_BEFORE)
def test_mcp_refuses_a_filing_that_was_not_yet_public(db_path, as_of) -> None:
    payload = resolve_financial_question(ToolContext(db_path=str(db_path)), _question(as_of))
    assert payload["answered"] is False
    assert payload["question"]["as_of"] == "2023-02-10T12:14:59Z"


def test_mcp_answers_at_the_exact_availability_instant(db_path) -> None:
    payload = resolve_financial_question(ToolContext(db_path=str(db_path)),
                                         _question(AVAILABLE_AT))
    assert payload["answered"] is True


@pytest.mark.parametrize("as_of, value", [("2023-02-10T12:14:59Z", None),
                                          (AVAILABLE_AT, "34229")])
def test_comparison_honours_the_exact_instant(db_path, as_of, value) -> None:
    database = Database(db_path, create=False)
    try:
        payload = CompanyComparisonService(database).compare(
            [ISSUER, ISSUER], concepts=["revenue"], period="2022", cutoff=as_of)
    finally:
        database.close()
    assert payload["cutoff"] == as_of
    assert {row.get("value") for row in payload["concepts"][0]["rows"]} == {value}


@pytest.mark.parametrize("route", ["/api/answers/resolve", "/api/answers/certificate"])
@pytest.mark.parametrize("as_of", ["2023-02-30", "20230210T0", "0001-01-01T00:00:00+14:00"])
def test_an_impossible_as_of_is_not_a_server_error(db_path, route, as_of) -> None:
    assert _post(db_path, route, _question(as_of)).status_code == 422


def test_an_impossible_search_cutoff_is_not_a_server_error(db_path) -> None:
    response = _post(db_path, "/api/knowledge/search",
                     {"query": "net sales", "cutoff": "2023-02-30"})
    assert response.status_code == 422, response.text


def test_mcp_filing_list_honours_as_of_without_a_query(db_path) -> None:
    def listed(as_of: str) -> int:
        return search_filings(ToolContext(db_path=db_path),
                              {"issuer_id": ISSUER, "as_of": as_of})["count"]
    assert [listed("2023-02-10T12:14:59Z"), listed(AVAILABLE_AT)] == [0, 1]


def test_python_callers_may_pass_an_offset_cutoff(db_path) -> None:
    """The engine compares instants itself; it does not rely on each surface to normalise."""
    database = Database(db_path, create=False)
    try:
        resolver = ConceptResolver(KnowledgeEngine(database))
        early, exact = "2023-02-10T21:14:59+09:00", "2023-02-10T21:15:00+09:00"
        assert resolver.resolve(ISSUER, "revenue", "2022", early).status == "not_found"
        binding = bind(resolver.resolve(ISSUER, "revenue", "2022", exact), ISSUER, "revenue")
        assert resolver.answers.lookup_bound(binding, exact)["outcome"] == "answered"
        assert resolver.answers.lookup_bound(binding, early)["outcome"] == "abstained"
        # A binding cannot vouch for its own availability against the stored filing.
        backdated = replace(binding, availability_time="2020-01-01T00:00:00Z")
        assert resolver.answers.lookup_bound(backdated, early)["outcome"] == "abstained"
        cells = build_source_manifest(database, [backdated])
        assert AVAILABLE_AT in str(cells) and "2020-01-01" not in str(cells)
    finally:
        database.close()


def test_a_date_only_filing_is_not_usable_during_its_own_day(date_only_path) -> None:
    response = _post(date_only_path, "/api/answers/resolve", _question("2023-02-10T23:59:58Z"))
    assert response.status_code == 422, response.text


def test_a_date_only_filing_gives_a_certificate_its_own_verifier_accepts(date_only_path) -> None:
    response = _post(date_only_path, "/api/answers/certificate", _question("2023-02-10"))
    assert response.status_code == 200, response.text
    report = _post(date_only_path, "/api/certificates/verify",
                   {"certificate": response.json()["certificate"]}).json()["report"]
    assert report["level"] == "ARITHMETIC_VERIFIED", report


@pytest.mark.parametrize("legacy", [True, False])
@pytest.mark.parametrize("cutoff, found", [("2023-02-10T08:00:00Z", False),
                                           ("2023-02-10T23:59:59Z", True),
                                           # Search reads a bare date as the start of the day.
                                           ("2023-02-10", False), ("2023-02-11", True)])
def test_search_does_not_use_a_date_only_filing_during_its_day(date_only_path, cutoff, found, legacy) -> None:
    database = Database(date_only_path, create=False)
    try:
        if legacy:  # rows written before availability was stored as an instant
            database.execute("UPDATE knowledge_document SET availability_time = '2023-02-10'")
        result = KnowledgeEngine(database).search("net sales", cutoff=cutoff)
    finally:
        database.close()
    assert bool(result["count"]) is found
    assert bool(result["excluded"]["later_than_cutoff"]) is not found


def test_a_legacy_date_only_row_still_matches_its_source_manifest(date_only_path) -> None:
    database = Database(date_only_path, create=False)
    try:
        database.execute("UPDATE knowledge_document SET availability_time='2023-02-10'")
        resolver = ConceptResolver(KnowledgeEngine(database))
        binding = bind(resolver.resolve(ISSUER, "revenue", "2022", "2023-02-11"), ISSUER, "revenue")
        assert binding.availability_time in str(build_source_manifest(database, [binding]))
    finally:
        database.close()


def test_a_legacy_date_only_row_is_not_usable_during_its_own_day(date_only_path) -> None:
    database = Database(date_only_path, create=False)
    database.execute("UPDATE knowledge_document SET availability_time = '2023-02-10'")
    database.close()
    assert _post(date_only_path, "/api/answers/resolve",
                 _question("2023-02-10T23:59:58Z")).status_code == 422
    assert _post(date_only_path, "/api/answers/resolve", _question("2023-02-10")).status_code == 200


@pytest.mark.parametrize("lag", [0, 900])
def test_fractional_acceptance_never_moves_earlier(tmp_path, lag):
    from atlas.research.knowledge import _lagged
    assert _lagged("2023-02-10T12:00:00.900Z", lag) == (
        "2023-02-10T12:15:01Z" if lag else "2023-02-10T12:00:01Z")


@pytest.mark.parametrize("availability", ["", "2023-02-10T12:15:00.900Z"])
def test_missing_or_fractional_legacy_availability(db_path, availability):
    database = Database(db_path, create=False)
    try:
        database.execute("UPDATE knowledge_document SET availability_time = ?", (availability,))
        engine = KnowledgeEngine(database)
        assert not engine.list_documents(cutoff="2023-02-10T12:15:00.100Z")
    finally:
        database.close()
    assert _post(db_path, "/api/answers/certificate",
                 _question("2023-02-10T12:15:00.100Z")).status_code == 422
    if availability:
        assert _post(db_path, "/api/answers/certificate",
                     _question("2023-02-10T12:15:01Z")).status_code == 200


def test_listing_does_not_switch_policy_on_typo(db_path):
    from atlas.core.errors import ValidationError
    database = Database(db_path, create=False)
    try:
        with pytest.raises(ValidationError):
            KnowledgeEngine(database).list_documents(cutoff=AVAILABLE_AT, policy="public_availble")
    finally:
        database.close()


def test_bound_is_a_whole_second_and_idempotent():
    from atlas.core.temporal import availability_bound
    bound = availability_bound("2023-02-10T12:15:00.900Z")
    assert bound == "2023-02-10T12:15:01Z"
    assert availability_bound(bound) == bound
    assert iso("2023-02-10T12:15:00.900Z") == "2023-02-10T12:15:00Z"


@pytest.mark.parametrize("value, expected", [
    ("2023-02-10T12:15:00.900Z", "2023-02-10T12:15:01Z"),
    ("2023-W06-5", "2023-02-10T23:59:59Z"),
    ("2023-02-10", "2023-02-10T23:59:59Z"),
])
def test_submission_bound(value, expected):
    from atlas.research.filing_evidence import filing_availability
    assert filing_availability({"acceptance_datetime": value})[0] == expected


@pytest.mark.parametrize("value", [
    "2023-02-10T11:15:00.9-01:00:00.5", "2023-02-10.000000.0000001Z",
])
def test_unsupported_evidence_syntax_is_not_a_bound(value):
    from atlas.core.temporal import availability_bound
    assert availability_bound(value) is None


@pytest.mark.parametrize("text", ["2023-02-10T12:15:00+00:00:00.5", "2023-02-10T12:15:00-00:99"])
def test_invalid_offset_cannot_advance_cutoff(text):
    from atlas.research.certificate_verify import _instant
    with pytest.raises(TemporalError):
        cutoff_instant(text)
    assert _instant(text) is None


def test_truncated_legacy_publication_time(db_path):
    database = Database(db_path, create=False)
    try:
        database.execute("UPDATE knowledge_document SET acceptance_time = '2023-02-10T12:00:00.9Z'")
        assert not KnowledgeEngine(database).list_documents(cutoff=AVAILABLE_AT)
    finally:
        database.close()
    assert _post(db_path, "/api/answers/certificate", _question(AVAILABLE_AT)).status_code == 422
    assert not resolve_financial_question(ToolContext(db_path=str(db_path)), _question(AVAILABLE_AT))["answered"]


def test_submission_preserves_fractional_evidence():
    from atlas.ingestion.sec_submissions import filing_from_record
    row = filing_from_record({"accessionNumber": ACCESSION, "filingDate": "2023-02-10",
                              "acceptanceDateTime": "2023-02-10T12:00:00.9Z"}, cik="44")
    assert row.acceptance_datetime == "2023-02-10T12:00:01Z"


def test_certificate_does_not_truncate_submicrosecond_evidence():
    from atlas.research.certificate_verify import _instant
    assert _instant("2023-02-10T12:15:00.0000001Z") is None


def test_legacy_lag_is_not_assumed_to_be_the_default(db_path):
    cutoff = "2023-02-10T12:30:00Z"
    database = Database(db_path, create=False)
    try:
        database.execute("UPDATE knowledge_document SET acceptance_time = '2023-02-10T12:00:00.900Z', "
                         "availability_time = ?", (cutoff,))
        assert not KnowledgeEngine(database).list_documents(cutoff=cutoff)
    finally:
        database.close()
    assert _post(db_path, "/api/answers/certificate", _question(cutoff)).status_code == 422
    assert _post(db_path, "/api/answers/certificate",
                 _question("2023-02-10T12:30:01Z")).status_code == 200
