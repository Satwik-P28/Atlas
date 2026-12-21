"""Targeted controls for revision 0.5, GT-R3-B1 to GT-R3-B7.

Each test names one defect from the GT-R3 review and asserts the exact failure
that defect would allow if the repair were missing.  They use invented rows,
extracts and metadata in a temporary tree; no committed fixture is changed.
"""

from __future__ import annotations

import hashlib
import json
import sys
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
MANIFEST_SCHEMA = "atlas.atl-gt-001.evidence-manifest.v1"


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
        fact("NetIncomeLoss", "2023-01-01", "2023-12-31", 500),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
        fact("GrossProfit", "2023-01-01", "2023-12-31", 400),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 450),
        fact("Assets", None, "2024-12-31", 5000),
        fact("Assets", None, "2025-12-31", 5500),
    ]


def make_root(tmp_path, rows, *, cik=CIK, name="Test Co"):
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
    (folder / "companyfacts.json").write_text(json.dumps({"cik": cik, "entityName": name, "facts": facts}))
    (folder / "submissions.json").write_text(json.dumps({"cik": cik, "fiscalYearEnd": "1231", "sic": "3571"}))
    return tmp_path


def cohort_for(tmp_path, rows, **kwargs):
    root = make_root(tmp_path, rows, **kwargs)
    return root, ca.author(root, exclude_used=False)


def verify_one(root, cohort, item, manifest=None):
    kwargs = {"manifest_path": str(manifest)} if manifest else {}
    return oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]}, **kwargs)


def kinds(result):
    return {problem["kind"] for problem in result["problems"]}


# --- GT-R3-B1: source issuer and complete identity ---------------------------


def test_a_payload_with_the_wrong_cik_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    doc["cik"] = "0000000009"
    path.write_text(json.dumps(doc))
    result = oracle.verify(root, cohort)
    assert "source_issuer_mismatch" in kinds(result)


def test_a_wrong_identity_end_date_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(cohort["items"][0]))
    item["identity"]["end"] = "2023-12-31"
    result = verify_one(root, cohort, item)
    assert "identity_mismatch" in kinds(result)


def test_a_wrong_operand_taxonomy_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["class"] == "ratio")))
    item["operands"][1]["identity"]["taxonomy"] = "ifrs-full"
    result = verify_one(root, cohort, item)
    assert "identity_mismatch" in kinds(result)


def test_a_mixed_unit_record_is_refused_not_filtered(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-01-01", "2024-12-31", 999, unit="EUR")]
    root = make_root(tmp_path, rows)
    parsed = oracle._parse(root / "fixtures/phase9/sec/TST/companyfacts.json")[2]
    with pytest.raises(ValueError, match="incompatible unit"):
        oracle._locate(parsed, "Revenues", "2024-12-31", "A-25")


def test_a_mixed_context_record_is_ambiguous(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-01-02", "2024-12-31", 1100)]
    root = make_root(tmp_path, rows)
    parsed = oracle._parse(root / "fixtures/phase9/sec/TST/companyfacts.json")[2]
    with pytest.raises(ValueError, match="ambiguous context"):
        oracle._locate(parsed, "Revenues", "2024-12-31", "A-25")


def test_a_verified_scope_claim_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = dict(cohort["items"][0], scope="consolidated")
    result = verify_one(root, cohort, item)
    assert "scope_claim_not_supported" in kinds(result)


# --- GT-R3-B3: concept, tag and operand semantics ----------------------------


def test_a_gross_profit_question_backed_by_operating_income_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S4")))
    assert item["concept"] == "gross_profit"
    item["tag"] = "OperatingIncomeLoss"
    item["identity"]["concept"] = "OperatingIncomeLoss"
    result = verify_one(root, cohort, item)
    assert "concept_tag_mismatch" in kinds(result)


def test_a_margin_concept_with_the_mirror_tag_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S5")))
    item["concept"] = "operating_income_margin"
    result = verify_one(root, cohort, item)
    assert "concept_tag_mismatch" in kinds(result)


def test_a_revenue_change_with_a_wrong_current_operand_concept_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S6")))
    item["operands"][0]["identity"]["concept"] = "NetIncomeLoss"
    result = verify_one(root, cohort, item)
    assert "operand_role_mismatch" in kinds(result)


def test_the_question_name_is_bound_to_the_source_payload(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    path = root / "fixtures/phase9/sec/TST/companyfacts.json"
    doc = json.loads(path.read_text())
    doc["entityName"] = "Other Co"
    path.write_text(json.dumps(doc))
    result = oracle.verify(root, cohort)
    assert "question_mismatch" in kinds(result)


# --- GT-R3-B7: accession selection and acceptance time ----------------------


def test_the_item_accession_must_be_the_chosen_one(tmp_path) -> None:
    rows = base_rows() + [
        fact("Assets", None, "2024-12-31", 5600, accn="A-26", filed="2026-06-01"),
        fact("Revenues", "2023-01-01", "2023-12-31", 1000, accn="A-26", filed="2026-06-01"),
        fact("Revenues", "2024-01-01", "2024-12-31", 1150, accn="A-26", filed="2026-06-01"),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 610, accn="A-26", filed="2026-06-01"),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 460, accn="A-26", filed="2026-06-01"),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S3")))
    assert item["accession"] == "A-26"
    item["accession"] = "A-25"
    item["identity"]["accession"] = "A-25"
    item["value"] = "5000"
    result = verify_one(root, cohort, item)
    assert "accession_not_chosen" in kinds(result)


def test_same_day_filings_are_ordered_by_time_not_by_accession() -> None:
    """The later instant wins even when its accession sorts first (GT-R4-B2)."""
    facts = rules.normalise(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 1100, "accn": "Z-25",
             "filed": "2026-02-01", "acceptanceDateTime": "2026-02-01T10:00:00Z", "form": "10-K", "fp": "FY"},
            {"start": "2024-01-01", "end": "2024-12-31", "val": 1200, "accn": "A-26",
             "filed": "2026-02-01", "acceptanceDateTime": "2026-02-01T14:00:00Z", "form": "10-K", "fp": "FY"},
        ]}}}}}
    )
    filed = rules.filings(facts)
    assert filed["A-26"] == "2026-02-01T14:00:00Z"
    assert rules.common_accession(facts, "Revenues", "2024-12-31", filed) == "A-26"


def test_an_amendment_form_is_invisible() -> None:
    facts = rules.normalise(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 9999, "accn": "A-25X",
             "filed": "2026-03-01", "form": "10-K/A", "fp": "FY"},
        ]}}}}}
    )
    assert facts == []
    assert rules.filings(facts) == {}


# --- GT-R3-B2: nothing certifies --------------------------------------------


def test_a_fabricated_manifest_and_extract_never_certify(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = next(row for row in cohort["items"] if row["slot"] == "S1")
    relative = "extract/fabricated.txt"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    path.write_text(
        "\n".join([
            f"SCHEMA\t{oracle.EVIDENCE_SCHEMA}",
            f"ACCESSION\t{item['accession']}",
            f"CONTEXT\t2024-01-01\t2024-12-31\tUSD\tnone",
            "CELL\t1\tFabricated\tRevenue\t2024\t1\t1,100",
        ]) + "\n"
    )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"schema": MANIFEST_SCHEMA, "files": {relative: digest}}))
    invented = dict(item, evidence={
        "source": relative, "source_sha256": digest, "page": "1", "table": "Fabricated",
        "row": "Revenue", "column": "2024", "scale": "1",
    })
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [invented]}, manifest_path=str(manifest))
    assert result["extract_consistency"]["consistent"] == 1
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"
    assert result["certification_requirements"]


def test_a_derived_answer_without_operand_evidence_is_counted(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    ratio = next(row for row in cohort["items"] if row["class"] == "ratio")
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [ratio]})
    assert result["derived_operand_evidence_missing"] == 1
    assert result["certified"] == 0


def test_a_deleted_source_document_is_a_problem_not_a_crash(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    (root / "fixtures/phase9/sec/TST/companyfacts.json").unlink()
    result = oracle.verify(root, cohort)
    assert "source_unreadable" in kinds(result)
    assert result["certified"] == 0


def test_a_malformed_source_document_is_a_problem(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    (root / "fixtures/phase9/sec/TST/companyfacts.json").write_text("{not json")
    result = oracle.verify(root, cohort)
    assert "source_unreadable" in kinds(result)


# --- GT-R3-B6: recruitment accounting and bounds ----------------------------


def test_replacement_attempts_are_capped_by_the_rule() -> None:
    def itemise(issuer):
        return [{"slot": "S1"}], []

    members = [{"cik": "X", "pool": "development"}]
    reserve = [{"cik": f"R{index}", "pool": "reserve"} for index in range(6)]
    result = ca.fill_pool(members, itemise, reserve, attempts=99)
    assert result["reconciliation"]["attempts_allowed"] == sources.MAX_REPLACEMENT_ATTEMPTS
    assert result["reserve_consumed"] <= sources.MAX_REPLACEMENT_ATTEMPTS
    assert result["certified_slots"] == 0


def test_provisionally_authored_items_are_never_certified_slots() -> None:
    cohort = ca.recruit(Path(__file__).resolve().parents[3])
    assert cohort["counts"]["certification"]["certified_slots"] == 0
    assert cohort["counts"]["certification"]["status"] == "disabled"


def test_prospective_plan_applies_every_exclusion_code(tmp_path) -> None:
    universe = [
        {"cik": f"{index:010d}", "ticker": f"T{index}", "name": f"Issuer {index}"}
        for index in range(1, 105)
    ]
    path = tmp_path / "universe.json"
    path.write_text(json.dumps(universe))
    result = sources.prospective_plan(
        tmp_path,
        path=str(path),
        used={"0000000001"},
        phase9={"0000000002"},
        financebench={"0000000003"},
        pr81={"0000000004"},
        sic={**{f"{index:010d}": 3571 for index in range(1, 105)}, "0000000005": 6211},
        annual_usd_facts={f"{index:010d}": True for index in range(1, 105)},
    )
    counts = result["counts"]
    assert counts["universe"] == 104
    assert counts["excluded"] == 5
    assert counts["eligible"] == 99
    assert counts["accounted_complete"] is True
    assert result["exclusions"]["0000000001"] == ["used_prior_cohort"]
    assert result["exclusions"]["0000000005"] == ["financial_sic"]
    assert len(result["pools"]["development"]) == 50
    assert len(result["pools"]["validation"]) == 28
    assert len(result["pools"]["confirmation"]) == 21
    assert counts["certified_slots"] == 0


def test_unknown_fact_eligibility_is_not_silently_eligible(tmp_path) -> None:
    path = tmp_path / "universe.json"
    path.write_text(json.dumps([{"cik": "0000000001", "ticker": "AAA", "name": "Alpha"}]))
    result = sources.prospective_plan(tmp_path, path=str(path))
    assert result["exclusions"]["0000000001"] == ["sic_unavailable", "fact_eligibility_unverified"]
    assert result["pools"]["development"] == []


def test_period_eligibility_enforces_twelve_months() -> None:
    assert sources.period_eligible("2024-06-30", "2026-06-01", has_prior_year=True) is True
    assert sources.period_eligible("2025-12-31", "2026-06-01", has_prior_year=True) is False
    assert sources.period_eligible("2024-06-30", "2026-06-01", has_prior_year=False) is False


# --- GT-R3-B5: the planning interval and the empirical estimator ------------


def test_the_planning_interval_is_not_the_empirical_estimator() -> None:
    assert pc.planning_interval(0.10, 0.30, 168)[0] < 0.10
    with pytest.raises(AttributeError):
        pc.cluster_interval  # noqa: B018 - the old name is gone


def test_cluster_sandwich_matches_a_hand_calculation() -> None:
    result = pc.cluster_sandwich({"a": [1, 1, 0, 0, 0, 0], "b": [0, 0, 0, 0, 0, 0]})
    assert result["delta"] == pytest.approx(1 / 6)
    assert result["se"] == pytest.approx(1 / 6)
    assert result["clusters"] == 2


def test_cluster_sandwich_edge_cases() -> None:
    assert pc.cluster_sandwich({"a": [0, 0], "b": [0, 0]})["reason"] == "zero_variance"
    assert pc.cluster_sandwich({"a": [1, 0]})["reason"] == "too_few_clusters"
    with pytest.raises(ValueError):
        pc.cluster_sandwich({})


def test_the_sensitivity_range_is_not_covered_by_420_items() -> None:
    over = [
        pc.required_items(discordance=discordance, rho=rho).items
        for discordance in (0.20, 0.30, 0.40)
        for rho in (0.00, 0.15, 0.30)
    ]
    assert len([count for count in over if count > 420]) == 3
    assert max(over) == 768
