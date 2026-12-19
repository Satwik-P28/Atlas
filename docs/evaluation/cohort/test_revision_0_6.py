"""Targeted controls for revision 0.6, and the 0.6.1 repairs GT-R4-B1.1 to B5.2.

Each test names one remaining defect from the GT-R4 review.  They use invented
rows, payloads and metadata in a temporary tree; no committed fixture is
changed.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stats"))

import cohort_author as ca  # noqa: E402
import cohort_oracle as oracle  # noqa: E402
import cohort_rules as rules  # noqa: E402
import cohort_sources as sources  # noqa: E402
import power_calc as pc  # noqa: E402

CIK = "0000000001"


def fact(tag, start, end, val, accn="A-25", filed="2026-02-01", unit="USD", form="10-K", acceptance=None):
    row = {"start": start, "end": end, "val": val, "accn": accn, "filed": filed, "form": form, "fp": "FY"}
    if start is None:
        row.pop("start")
    if acceptance is not None:
        row["acceptanceDateTime"] = acceptance
    return {"tag": tag, "unit": unit, **row}


def base_rows():
    return [
        fact("Revenues", "2023-01-01", "2023-12-31", 1000),
        fact("Revenues", "2024-01-01", "2024-12-31", 1100),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 450),
        fact("Assets", None, "2024-12-31", 5000),
    ]


def write_payload(tmp_path, rows, *, name="Test Co", cik=CIK, container="companyfacts"):
    folder = tmp_path / "fixtures" / "phase9" / "sec" / "TST"
    folder.mkdir(parents=True, exist_ok=True)
    facts: dict = {}
    for row in rows:
        tag = row["tag"]
        unit = row.get("unit", "USD")
        payload = {k: v for k, v in row.items() if k not in ("tag", "unit")}
        if payload.get("start") is None:
            payload.pop("start", None)
        units = facts.setdefault("us-gaap", {}).setdefault(tag, {"units": {}})["units"]
        units.setdefault(unit, []).append(payload)
    path = folder / f"{container}.json"
    path.write_text(json.dumps({"cik": cik, "entityName": name, "facts": facts}))
    (folder / "submissions.json").write_text(json.dumps({"cik": cik, "fiscalYearEnd": "1231", "sic": "3571"}))
    return path


def cohort_for(tmp_path, rows):
    write_payload(tmp_path, rows)
    return tmp_path, ca.author(tmp_path, exclude_used=False)


def verify_one(root, cohort, item):
    return oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]})


def kinds(result):
    return {problem["kind"] for problem in result["problems"]}


# --- GT-R4-B1: declared source hashes and operand scope ---------------------


def test_a_changed_payload_with_declared_hashes_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    assert cohort["inputs"]
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    doc["entityName"] = "Renamed Co"
    path.write_text(json.dumps(doc))
    result = oracle.verify(root, cohort)
    assert "source_digest_mismatch" in kinds(result)
    assert result["source_integrity"] == "declared"


def test_a_declared_hash_that_names_no_source_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    cohort["inputs"] = {"fixtures/other.json": "0" * 64}
    result = oracle.verify(root, cohort)
    assert "source_digest_unrecorded" in kinds(result)


def test_a_failed_declared_read_is_not_retried_and_parsed(tmp_path, monkeypatch) -> None:
    """A declared read that fails is never retried without a hash (GT-R5-B1)."""
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    real = Path.read_bytes
    calls = {"n": 0}

    def flaky(target):
        if target == path:
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("transient read failure")
        return real(target)

    monkeypatch.setattr(Path, "read_bytes", flaky)
    result = oracle.verify(root, cohort)
    assert "source_digest_mismatch" in kinds(result)
    assert "source_unreadable" in kinds(result)
    assert result["certified"] == 0
    # The source is read once, in the digest pass, and is never retried.
    assert calls["n"] == 1


def test_a_declared_input_that_no_item_uses_is_still_checked(tmp_path) -> None:
    """Every declared input is verified, not only the payloads items point at."""
    root, cohort = cohort_for(tmp_path, base_rows())
    extra = tmp_path / "fixtures" / "extra.json"
    extra.write_text('{"note": "no item references this file"}')
    cohort["inputs"]["fixtures/extra.json"] = "0" * 64
    result = oracle.verify(root, cohort)
    assert "source_digest_mismatch" in kinds(result)
    assert any("extra.json" in problem["detail"] for problem in result["problems"])


def test_an_undeclared_cohort_is_reported_not_trusted(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    cohort.pop("inputs")
    result = oracle.verify(root, cohort)
    assert result["source_integrity"] == "not_declared"
    assert result["problem_count"] == 0


def test_an_operand_with_a_verified_scope_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["class"] == "ratio")))
    item["operands"][0]["identity"]["scope"] = "consolidated"
    result = verify_one(root, cohort, item)
    assert "scope_claim_not_supported" in kinds(result)


def test_a_top_level_period_start_that_disagrees_with_the_row_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S1")))
    item["period_start"] = "2023-01-01"
    result = verify_one(root, cohort, item)
    assert "identity_mismatch" in kinds(result)


def test_a_top_level_instant_that_disagrees_with_the_row_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S3")))
    item["instant"] = False
    result = verify_one(root, cohort, item)
    assert "identity_mismatch" in kinds(result)


# --- GT-R4-B3: the current operand is bound to the item fact ----------------


def test_a_current_operand_with_a_different_start_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S6")))
    item["operands"][0]["identity"]["start"] = "2024-01-02"
    result = verify_one(root, cohort, item)
    assert "identity_mismatch" in kinds(result)


def test_a_prior_operand_with_a_wrong_start_is_a_problem(tmp_path) -> None:
    """The prior operand carries its own complete period identity.

    A prior row that is not annual cannot be located at all: `_locate` refuses
    a non-annual duration before the relationship check, and the authoring rule
    refuses such a row when it selects the prior year.  This control covers the
    remaining hole: a tampered start on an otherwise locatable prior row.
    """
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S6")))
    item["operands"][1]["identity"]["start"] = "2022-01-01"
    result = verify_one(root, cohort, item)
    assert "identity_mismatch" in kinds(result)


# --- GT-R4-B2: structural source errors -------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda doc: doc.__setitem__("facts", []),
        lambda doc: doc["facts"]["us-gaap"].__setitem__("Revenues", {"units": []}),
        lambda doc: doc["facts"]["us-gaap"]["Revenues"].__setitem__("units", {"USD": {"val": 1}}),
        lambda doc: doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0].pop("end"),
        lambda doc: doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0].__setitem__("val", "abc"),
        lambda doc: doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"].__setitem__(0, "row"),
    ],
)
def test_a_structurally_invalid_payload_is_one_source_error(tmp_path, mutate) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    mutate(doc)
    path.write_text(json.dumps(doc))
    cohort.pop("inputs")
    result = oracle.verify(root, cohort)
    assert "source_unreadable" in kinds(result)
    assert result["certified"] == 0
    assert result["problem_count"] == 1


def test_a_broken_source_is_reported_once_per_issuer(tmp_path) -> None:
    """One unreadable source gives one problem, not one per item."""
    root, cohort = cohort_for(tmp_path, base_rows())
    assert len(cohort["items"]) == 6
    (root / "fixtures/phase9/sec/TST/companyfacts.json").write_text("{not json")
    cohort.pop("inputs")
    result = oracle.verify(root, cohort)
    assert [problem["kind"] for problem in result["problems"]].count("source_unreadable") == 1


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_a_non_finite_value_is_one_source_error(tmp_path, value) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]["val"] = value
    path.write_text(json.dumps(doc))
    cohort.pop("inputs")
    result = oracle.verify(root, cohort)
    assert "source_unreadable" in kinds(result)
    assert result["certified"] == 0


@pytest.mark.parametrize(
    "mutation",
    ["end", "end_type", "start", "start_null", "start_type", "accn", "val"],
)
def test_a_malformed_row_field_is_one_source_error(tmp_path, mutation) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    row = doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]
    if mutation == "end":
        row["end"] = "2024-13-01"
    elif mutation == "end_type":
        row["end"] = 20241231
    elif mutation == "start":
        row["start"] = "2024-13-01"
    elif mutation == "start_null":
        row["start"] = None
    elif mutation == "start_type":
        row["start"] = 20240101
    elif mutation == "accn":
        row["accn"] = None
    else:
        row["val"] = "NaN"
    path.write_text(json.dumps(doc))
    cohort.pop("inputs")
    result = oracle.verify(root, cohort)
    assert [problem["kind"] for problem in result["problems"]] == ["source_unreadable"]
    assert result["problem_count"] == 1
    assert result["certified"] == 0


@pytest.mark.parametrize(
    "mutation",
    ["start_null", "start", "end", "end_type", "accn", "val"],
)
def test_a_malformed_row_is_a_structured_refusal_in_authoring(tmp_path, mutation) -> None:
    """The authoring path refuses a malformed payload once per issuer, not a crash."""
    path = write_payload(tmp_path, base_rows())
    doc = json.loads(path.read_text())
    row = doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]
    if mutation == "start_null":
        row["start"] = None
    elif mutation == "start":
        row["start"] = "2024-13-01"
    elif mutation == "end":
        row["end"] = "2024-13-01"
    elif mutation == "end_type":
        row["end"] = 20241231
    elif mutation == "accn":
        row["accn"] = None
    else:
        row["val"] = "NaN"
    path.write_text(json.dumps(doc))
    cohort = ca.author(tmp_path, exclude_used=False)
    assert cohort["items"] == []
    refusals = cohort["refusals"]
    assert refusals
    assert {refusal["reason"] for refusal in refusals} == {"source_unreadable"}
    assert {refusal["cik"] for refusal in refusals} == {CIK}
    assert {refusal["slot"] for refusal in refusals} == set(rules.SLOTS)
    assert len({refusal["detail"] for refusal in refusals}) == 1


# --- GT-R4-B5: timestamps and the accession-level rule ----------------------


def test_a_fractional_instant_at_the_cutoff_is_excluded() -> None:
    rows = rules.normalise(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 1100, "accn": "A-25",
             "acceptanceDateTime": "2026-12-12T00:00:00.000Z", "form": "10-K", "fp": "FY"},
        ]}}}}}
    )
    assert rules.accepted_by_cutoff(rows[0]) is False
    assert rules.filings(rows) == {}


def test_an_offset_instant_is_converted_to_utc() -> None:
    rows = rules.normalise(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 1100, "accn": "A-25",
             "acceptanceDateTime": "2026-12-12T01:00:00+02:00", "form": "10-K", "fp": "FY"},
        ]}}}}}
    )
    assert rules.accepted_by_cutoff(rows[0]) is True
    assert rules.filings(rows) == {"A-25": "2026-12-11T23:00:00Z"}


def test_a_malformed_acceptance_stamp_does_not_fall_back_to_the_filing_date() -> None:
    """An invalid supplied instant is unusable, not an absent one (GT-R4-B5.1)."""
    rows = rules.normalise(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 1100, "accn": "A-25",
             "filed": "2026-12-11", "acceptanceDateTime": "12/11/2026 23:00",
             "form": "10-K", "fp": "FY"},
        ]}}}}}
    )
    assert rules.filings(rows) == {}
    assert rules.accepted_by_cutoff(rows[0]) is False
    assert oracle._stamp({"acceptanceDateTime": "not-a-date", "filed": "2026-12-11"}) == ""
    assert oracle._stamp({"filed": "2026-12-11"}) == "2026-12-11T00:00:00Z"


def test_an_out_of_range_offset_is_refused() -> None:
    """Both parsers reject an impossible offset instead of renormalising it."""
    for text in ("2026-12-12T01:00:00+00:99", "2026-12-12T01:00:00+24:00", "2026-12-12T25:00:00Z"):
        assert rules.parse_instant(text) is None
        assert oracle.parse_instant(text) is None
    # A valid maximum date pushed past year 9999 by its offset must not raise.
    assert oracle.parse_instant("9999-12-31T23:59:59-00:01") is None
    assert rules.parse_instant("9999-12-31T23:59:59-00:01") is None


def test_an_unsupported_stamp_is_unusable_and_recorded() -> None:
    rows = rules.normalise(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 1100, "accn": "A-25",
             "acceptanceDateTime": "12/11/2026 23:00", "form": "10-K", "fp": "FY"},
        ]}}}}}
    )
    assert rules.accepted_by_cutoff(rows[0]) is False
    assert rules.filings(rows) == {}


def test_the_accession_instant_is_the_latest_usable_row_stamp(tmp_path) -> None:
    rows = [
        fact("Revenues", "2024-01-01", "2024-12-31", 1100, acceptance="2026-02-01T10:00:00Z"),
        fact("Assets", None, "2024-12-31", 5000, acceptance="2026-02-01T12:00:00Z"),
    ]
    payload = rules.normalise({"facts": {"us-gaap": {
        tag: {"units": {"USD": [
            {key: value for key, value in row.items() if key not in ("tag", "unit")}
        ]}} for tag in ("Revenues", "Assets")
        for row in [next(item for item in rows if item["tag"] == tag)]
    }}})
    filed = rules.filings(payload)
    assert filed["A-25"] == "2026-02-01T12:00:00Z"
    assert oracle._accession_instant(oracle._parse(write_payload(tmp_path, rows))[2], "A-25").isoformat().startswith("2026-02-01T12:00:00")


# --- GT-R4-B3: frozen denominators and zero variance ------------------------


def test_an_incomplete_record_set_is_an_integrity_failure() -> None:
    result = pc.cluster_sandwich({"a": [1, 0], "b": [1, 0]}, planned_items=6)
    assert result["reason"] == "incomplete_records"
    assert result["missing"] == 2
    assert result["se"] is None


def test_an_entirely_missing_record_set_is_an_integrity_failure() -> None:
    """A planned denominator is checked before the empty-sample error (B3.1)."""
    result = pc.cluster_sandwich({}, planned_items=168)
    assert result["reason"] == "incomplete_records"
    assert result["missing"] == 168
    assert result["se"] is None
    with pytest.raises(ValueError):
        pc.cluster_sandwich({})


def test_zero_variance_does_not_establish_significance() -> None:
    result = pc.cluster_sandwich({"a": [0, 0], "b": [0, 0]})
    assert result["reason"] == "zero_variance"
    assert result["significance"] == "not_established"


def test_a_planned_item_count_that_is_exceeded_raises() -> None:
    with pytest.raises(ValueError):
        pc.cluster_sandwich({"a": [1, 0]}, planned_items=1)


# --- GT-R4-B4: period age, unique slots and refusal accounting --------------


def test_period_eligibility_handles_a_leap_day_freeze() -> None:
    assert sources.period_eligible("2027-02-28", "2028-02-29", has_prior_year=True) is True
    assert sources.period_eligible("2027-03-01", "2028-02-29", has_prior_year=True) is False
    assert sources.period_eligible("2027-02-28", "2028-02-29", has_prior_year=False) is False


def test_a_period_inside_twelve_months_is_not_authorable(tmp_path) -> None:
    """Every fact matches a recent year, so only the period rule can refuse."""
    rows = [
        fact("Revenues", "2024-07-01", "2025-06-30", 1000),
        fact("Revenues", "2025-07-01", "2026-06-30", 1100),
        fact("NetIncomeLoss", "2025-07-01", "2026-06-30", 600),
        fact("GrossProfit", "2025-07-01", "2026-06-30", 450),
        fact("Assets", None, "2026-06-30", 5000),
    ]
    write_payload(tmp_path, rows)
    cohort = ca.author(tmp_path, exclude_used=False)
    assert cohort["items"] == []
    assert {row["reason"] for row in cohort["refusals"]} == {"no_common_year"}
    assert all("period_not_eligible" in row["detail"] for row in cohort["refusals"])


def test_the_period_rule_decides_the_selected_year(tmp_path) -> None:
    """A complete but recent year is skipped; the older eligible year is used."""
    rows = base_rows() + [
        fact("Assets", None, "2025-12-31", 5500),
        fact("Revenues", "2025-01-01", "2025-12-31", 1200),
        fact("NetIncomeLoss", "2025-01-01", "2025-12-31", 650),
        fact("GrossProfit", "2025-01-01", "2025-12-31", 500),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    assert len(cohort["items"]) == 6
    assert {item["period_end"] for item in cohort["items"]} == {"2024-12-31"}


def test_six_items_with_a_duplicate_slot_are_not_accepted() -> None:
    def itemise(issuer):
        return [{"slot": slot} for slot in ("S1", "S2", "S3", "S4", "S5", "S5")], []

    result = ca.fill_pool([{"cik": "X", "pool": "development"}], itemise, [])
    assert result["accepted"] == []


def test_a_rejected_member_keeps_its_refusals() -> None:
    def itemise(issuer):
        return [], [{"cik": issuer["cik"], "slot": "S1", "reason": "no_facts"}]

    result = ca.fill_pool([{"cik": "X", "pool": "development"}], itemise, [])
    assert result["candidate_refusals"]
    assert result["candidate_refusals"][0]["cik"] == "X"


def test_the_prospective_planner_records_its_input_provenance(tmp_path) -> None:
    path = tmp_path / "universe.json"
    path.write_text(json.dumps([{"cik": "0000000001", "ticker": "AAA", "name": "Alpha"}]))
    result = sources.prospective_plan(tmp_path, path=str(path))
    assert result["provenance"]["used"] == "repository"
    assert result["provenance"]["pr81"] == "unavailable"
    assert result["status"]["pr81"] == "not_merged"
    assert result["provenance"]["sic"] == "unavailable"
    assert result["exclusions"]["0000000001"] == ["sic_unavailable", "fact_eligibility_unverified"]


def test_a_caller_supplied_exclusion_set_is_labelled_caller(tmp_path) -> None:
    """Provenance follows the input path, not the size of the set (B4.1)."""
    path = tmp_path / "universe.json"
    path.write_text(json.dumps([{"cik": "0000000001", "ticker": "AAA", "name": "Alpha"}]))
    empty = sources.prospective_plan(
        tmp_path, path=str(path), used=set(), phase9=set(), financebench=set(), pr81=set(),
    )
    assert empty["provenance"]["used"] == "caller"
    assert empty["provenance"]["phase9"] == "caller"
    assert empty["provenance"]["financebench"] == "caller"
    assert empty["provenance"]["pr81"] == "caller"
    assert empty["status"]["pr81"] == "caller_supplied"
    nonempty = sources.prospective_plan(
        tmp_path, path=str(path), used={"0000000001"}, phase9=set(), financebench=set(),
    )
    assert nonempty["provenance"]["used"] == "caller"
    assert nonempty["provenance"]["phase9"] == "caller"
    assert nonempty["provenance"]["pr81"] == "unavailable"
    # The nonempty caller set has its documented exclusion effect.
    assert "used_prior_cohort" in nonempty["exclusions"]["0000000001"]
    assert nonempty["counts"]["excluded"] == 1
    assert nonempty["pools"]["development"] == []


def test_recruit_uses_the_prospective_planner_when_a_universe_exists(tmp_path) -> None:
    (tmp_path / "company_tickers.json").write_text(
        json.dumps([{"cik": "0000000001", "ticker": "AAA", "name": "Alpha"}])
    )
    cohort = ca.recruit(tmp_path)
    assert cohort["plan_source"] == "prospective"
    assert cohort["counts"]["certification"]["certified_slots"] == 0
    assert cohort["items"] == []


def test_the_committed_snapshot_still_reports_a_snapshot_plan() -> None:
    root = Path(__file__).resolve().parents[3]
    cohort = ca.recruit(root)
    assert cohort["plan_source"] == "snapshot"
