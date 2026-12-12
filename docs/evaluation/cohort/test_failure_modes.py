"""Failure-mode tests for the revision 0.2 cohort rule and oracle.

Each test is a case the rule must refuse, or the oracle must catch.  They use
small invented fact rows in a temporary tree; no committed fixture is changed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cohort_author as ca  # noqa: E402
import cohort_oracle as oracle  # noqa: E402
import cohort_rules as rules  # noqa: E402

CIK = "0000000001"


def fact(tag, start, end, val, accn="A-25", filed="2026-02-01", unit="USD", form="10-K"):
    row = {"start": start, "end": end, "val": val, "accn": accn, "filed": filed, "form": form, "fp": "FY"}
    if start is None:
        row.pop("start")
    return {"tag": tag, "unit": unit, **row}


def base_rows():
    return [
        fact("Revenues", "2023-01-01", "2023-12-31", 1000),
        fact("Revenues", "2024-01-01", "2024-12-31", 1100),
        fact("NetIncomeLoss", "2023-01-01", "2023-12-31", 500),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("GrossProfit", "2023-01-01", "2023-12-31", 400),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 450),
        fact("Assets", None, "2024-12-31", 5000),
        fact("Assets", None, "2025-12-31", 5500),
    ]


def make_root(tmp_path, rows):
    folder = tmp_path / "fixtures" / "phase9" / "sec" / "TST"
    folder.mkdir(parents=True)
    facts: dict = {}
    for row in rows:
        tag = row["tag"]
        unit = row.get("unit", "USD")
        payload = {k: v for k, v in row.items() if k not in ("tag", "unit")}
        if payload.get("start") is None:
            payload.pop("start", None)
        units = facts.setdefault("us-gaap", {}).setdefault(tag, {"units": {}})["units"]
        units.setdefault(unit, []).append(payload)
    (folder / "companyfacts.json").write_text(
        json.dumps({"cik": CIK, "entityName": "Test Co", "facts": facts})
    )
    (folder / "submissions.json").write_text(json.dumps({"cik": CIK, "fiscalYearEnd": "1231"}))
    return tmp_path


def cohort_for(tmp_path, rows):
    root = make_root(tmp_path, rows)
    return root, ca.author(root, exclude_used=False)


def test_annual_and_quarterly_facts_sharing_an_end_are_refused(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-10-01", "2024-12-31", 300, accn="Q-25")]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, f"fixtures/phase9/sec/TST/companyfacts.json")
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "Revenues", "2024-12-31", accession="Q-25")
    assert caught.value.code == "non_annual_duration"


def test_unverified_scope_is_never_certified(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = next(row for row in cohort["items"] if row["class"] == "lookup")
    certified = dict(item, printed_value=item["value"], scope="consolidated")
    assert oracle.verify(root, {"issuers": cohort["issuers"], "items": [certified]})["certified"] == 1
    unverified = dict(item, printed_value=item["value"])
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [unverified]})
    assert result["certified"] == 0
    assert result["uncertified_by_reason"]["scope_unverified"] == 1


def test_attributable_income_is_not_net_income(tmp_path) -> None:
    rows = [
        fact("NetIncomeLossAvailableToCommonStockholdersBasic", "2024-01-01", "2024-12-31", 600),
        fact("Assets", None, "2024-12-31", 5000),
    ]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "NetIncomeLoss", "2024-12-31", accession="A-25")
    assert caught.value.code == "no_fact"


def test_operands_from_different_accessions_are_rejected(tmp_path) -> None:
    rows = base_rows() + [
        fact("GrossProfit", "2024-01-01", "2024-12-31", 999, accn="B-25", filed="2026-03-01"),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    ratio = next(row for row in cohort["items"] if row["class"] == "ratio")
    tampered = json.loads(json.dumps(ratio))
    tampered["operands"][0]["identity"]["accession"] = "B-25"
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [tampered]})
    assert result["problem_count"] == 1
    assert result["problems"][0]["kind"] == "identity_mismatch"


def test_a_missing_intervening_year_is_refused(tmp_path) -> None:
    rows = [
        fact("Revenues", "2022-01-01", "2022-12-31", 800),
        fact("Revenues", "2024-01-01", "2024-12-31", 1100),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("Assets", None, "2024-12-31", 5000),
        fact("Assets", None, "2025-12-31", 5500),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    reasons = {row["reason"] for row in cohort["refusals"]}
    assert "prior_period_gap" in reasons


def test_an_amendment_after_the_cutoff_is_invisible(tmp_path) -> None:
    rows = base_rows() + [
        fact("Revenues", "2024-01-01", "2024-12-31", 1200, accn="A-25A", filed="2027-01-01"),
    ]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    filed = rules.filings(facts)
    assert "A-25A" not in filed
    assert rules.common_accession(facts, "Assets", "2025-12-31", filed) == "A-25"


def test_conflicting_vintages_are_preserved_not_selected(tmp_path) -> None:
    rows = base_rows() + [
        fact("Assets", None, "2025-12-31", 5600, accn="A-26", filed="2026-06-01"),
        fact("Revenues", "2025-01-01", "2025-12-31", 1150, accn="A-26", filed="2026-06-01"),
        fact("NetIncomeLoss", "2025-01-01", "2025-12-31", 610, accn="A-26", filed="2026-06-01"),
        fact("GrossProfit", "2025-01-01", "2025-12-31", 460, accn="A-26", filed="2026-06-01"),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    assets = next(row for row in cohort["items"] if row["slot"] == "S3")
    assert assets["accession"] == "A-26"
    assert assets["value"] == "5600"
    assert assets["vintage"]["agree"] is False
    assert assets["vintage"]["values"] == [5500, 5600]


def test_a_non_usd_fact_is_refused(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-01-01", "2024-12-31", 1100, unit="EUR", accn="E-25")]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "Revenues", "2024-12-31", accession="E-25")
    assert caught.value.code == "non_usd"


def test_a_wrong_scale_printed_cell_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = next(row for row in cohort["items"] if row["slot"] == "S3")
    planted = dict(item, printed_value=str(int(item["value"]) * 100))
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [planted]})
    assert result["problems"][0]["kind"] == "printed_mismatch"


def test_a_rounded_printed_amount_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = next(row for row in cohort["items"] if row["slot"] == "S1")
    planted = dict(item, printed_value="1100.4", scope="consolidated")
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [planted]})
    assert result["problems"][0]["kind"] == "printed_mismatch"


def test_zero_denominator_is_a_documented_refusal(tmp_path) -> None:
    rows = [
        fact("Revenues", "2023-01-01", "2023-12-31", 0),
        fact("Revenues", "2024-01-01", "2024-12-31", 1100),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 450),
        fact("Assets", None, "2024-12-31", 5000),
        fact("Assets", None, "2025-12-31", 5500),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    reasons = {(row["slot"], row["reason"]) for row in cohort["refusals"]}
    assert ("S6", "zero_denominator") in reasons


def test_negative_denominator_is_refused(tmp_path) -> None:
    rows = [
        fact("Revenues", "2023-01-01", "2023-12-31", -100),
        fact("Revenues", "2024-01-01", "2024-12-31", 1100),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 450),
        fact("Assets", None, "2024-12-31", 5000),
        fact("Assets", None, "2025-12-31", 5500),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    reasons = {(row["slot"], row["reason"]) for row in cohort["refusals"]}
    assert ("S6", "negative_denominator") in reasons


def test_negative_halfway_rounding_goes_away_from_zero() -> None:
    from fractions import Fraction

    assert rules.percent_2dp(Fraction(-1235, 1000)) == "-1.24"
    assert rules.percent_2dp(Fraction(1235, 1000)) == "1.24"


def test_equal_numbers_from_the_wrong_row_are_caught(tmp_path) -> None:
    rows = [
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("Assets", None, "2024-12-31", 600),
    ]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    value, row = rules.check_fact(facts, "NetIncomeLoss", "2024-12-31", accession="A-25")
    item = {
        "id": "GT-P-9999", "cik": CIK, "slot": "S1", "class": "lookup",
        "tag": "NetIncomeLoss", "accession": "A-25", "period_start": row["start"],
        "period_end": "2024-12-31", "instant": False, "unit": "USD", "value": str(value),
        "identity": rules.identity(row, CIK), "scope": "unverified", "printed_value": "600",
    }
    item["identity"]["concept"] = "Assets"
    result = oracle.verify(root, {"issuers": [{"cik": CIK, "source": "fixtures/phase9/sec/TST/companyfacts.json"}], "items": [item]})
    assert result["problems"][0]["kind"] == "identity_mismatch"


def test_a_missing_source_document_is_not_structural_absence(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = dict(cohort["items"][0])
    item["accession"] = "NOPE-00"
    item["identity"] = dict(item["identity"], accession="NOPE-00")
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]})
    assert result["problems"][0]["kind"] == "missing_fact"
    assert result["certified"] == 0


def test_unknown_or_conflicting_revenue_concept_is_refused(tmp_path) -> None:
    rows = base_rows() + [
        fact("SalesRevenueNet", "2024-01-01", "2024-12-31", 900),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    details = " ".join(row["detail"] for row in cohort["refusals"])
    assert "tag_ambiguity" in details


def test_tampered_source_bytes_are_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    doc["facts"]["us-gaap"]["Assets"]["units"]["USD"][0]["val"] = 9999
    path.write_text(json.dumps(doc))
    result = oracle.verify(root, cohort)
    assert result["problem_count"] >= 1
    assert any(problem["kind"] == "value_mismatch" for problem in result["problems"])


def test_a_shared_authoring_defect_is_caught_by_the_oracle(tmp_path, monkeypatch) -> None:
    root = make_root(tmp_path, base_rows())
    monkeypatch.setattr(ca, "percent_2dp", lambda value: "0.00")
    cohort = ca.author(root, exclude_used=False)
    ratio = next(row for row in cohort["items"] if row["class"] == "ratio")
    assert ratio["value"] == "0.00"
    result = oracle.verify(root, cohort)
    assert any(problem["kind"] == "arithmetic_mismatch" for problem in result["problems"])
