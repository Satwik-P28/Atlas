"""Failure-mode tests for the revision 0.6 cohort rule and oracle.

Each test is a case the rule must refuse, a case the oracle must catch, or a
control that replaces a misleading earlier control.  They use small invented
fact rows, filing extracts and manifests in a temporary tree; no committed
fixture, result or seal is changed.

GT-R3-B4 adds the controls this file could not express: an actual deleted
source, a malformed source, a payload with the wrong CIK, a mixed-unit record,
a fabricated manifest with a matching extract, and a derived answer with one
printed operand.  Those live in `test_revision_0_5.py`.

GT-R4 adds source-digest, operand-scope, top-level period, structural mutation,
timestamp and denominator controls.  Those live in `test_revision_0_6.py`.

The four revision-0.2 controls this file replaced (GT-R2-B5):

  * `test_unverified_scope_is_never_certified` asserted certification from a
    supplied `scope: "consolidated"` string and a supplied printed value.  It is
    replaced by sealed-extract certification tests;
  * `test_equal_numbers_from_the_wrong_row_are_caught` only changed a concept
    label.  It is replaced by a complete-identity ambiguity test;
  * `test_a_missing_source_document_is_not_structural_absence` is kept but now
    requires the certification reason, not only a problem kind;
  * `test_tampered_source_bytes_are_caught` rewrote the XBRL payload.  It is
    replaced by a digest test on the sealed filing extract.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cohort_author as ca  # noqa: E402
import cohort_oracle as oracle  # noqa: E402
import cohort_rules as rules  # noqa: E402
import cohort_sources as sources  # noqa: E402

CIK = "0000000001"
MANIFEST_SCHEMA = "atlas.atl-gt-001.evidence-manifest.v1"


def fact(
    tag,
    start,
    end,
    val,
    accn="A-25",
    filed="2026-02-01",
    unit="USD",
    form="10-K",
    acceptance=None,
):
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
    (folder / "submissions.json").write_text(
        json.dumps({"cik": CIK, "fiscalYearEnd": "1231", "sic": "3571"})
    )
    return tmp_path


def cohort_for(tmp_path, rows):
    root = make_root(tmp_path, rows)
    return root, ca.author(root, exclude_used=False)


def sealed_item(
    tmp_path, cohort, *, text="1,100", scale="1", dimensions="none", slot="S1",
    cell_row="Revenues", evidence_row=None,
):
    """Bind one item to a synthetic filing extract and a sealed manifest."""
    item = next(row for row in cohort["items"] if row["slot"] == slot)
    relative = "extract/TST-A-25.txt"
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"SCHEMA\t{oracle.EVIDENCE_SCHEMA}",
        f"ACCESSION\t{item['accession']}",
        f"CONTEXT\t{item['period_start'] or ''}\t{item['period_end']}\tUSD\t{dimensions}",
        f"CELL\t42\tConsolidated Statements of Operations\t{cell_row}\t2024\t{scale}\t{text}",
    ]
    path.write_text("\n".join(lines) + "\n")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"schema": MANIFEST_SCHEMA, "files": {relative: digest}}))
    evidence = {
        "source": relative,
        "source_sha256": digest,
        "page": "42",
        "table": "Consolidated Statements of Operations",
        "row": evidence_row or cell_row,
        "column": "2024",
        "scale": scale,
    }
    return dict(item, evidence=evidence), manifest


def verify_one(root, cohort, item, manifest):
    return oracle.verify(
        root,
        {"issuers": cohort["issuers"], "items": [item]},
        manifest_path=str(manifest),
    )


# --- GT-R2-B1: complete fact identity ---------------------------------------


def test_two_rows_with_equal_values_but_different_periods_refuse(tmp_path) -> None:
    rows = base_rows() + [fact("NetIncomeLoss", "2024-01-02", "2024-12-31", 600)]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "NetIncomeLoss", "2024-12-31", accession="A-25")
    assert caught.value.code == "conflicting_identity"


def test_identity_ambiguity_is_a_problem_not_a_first_record_pick(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-01-02", "2024-12-31", 1100)]
    root, cohort = cohort_for(tmp_path, rows)
    assert cohort["items"] == []
    refused = {(row["slot"], row["reason"]) for row in cohort["refusals"]}
    assert {(slot, "no_common_year") for slot in rules.SLOTS} == refused
    assert "conflicting_identity" in " ".join(row["detail"] for row in cohort["refusals"])


# --- GT-R2-B2: numerator sign, denominator and unit rules -------------------


def test_a_negative_numerator_is_a_valid_margin(tmp_path) -> None:
    rows = base_rows()
    rows = [row for row in rows if not (row["tag"] == "GrossProfit" and row["end"] == "2024-12-31")]
    rows.append(fact("GrossProfit", "2024-01-01", "2024-12-31", -50))
    root, cohort = cohort_for(tmp_path, rows)
    margin = next(row for row in cohort["items"] if row["slot"] == "S5")
    assert margin["value"] == "-4.55"
    result = oracle.verify(root, cohort)
    assert result["problem_count"] == 0


def test_zero_and_negative_denominators_refuse_with_a_negative_numerator(tmp_path) -> None:
    for denominator, reason in ((0, "zero_denominator"), (-1000, "negative_denominator")):
        rows = [
            fact("Revenues", "2023-01-01", "2023-12-31", 1000),
            fact("Revenues", "2024-01-01", "2024-12-31", denominator),
            fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 600),
            fact("GrossProfit", "2024-01-01", "2024-12-31", -50),
            fact("Assets", None, "2024-12-31", 5000),
        ]
        folder = tmp_path / f"case{abs(denominator)}"
        folder.mkdir()
        root = make_root(folder, rows)
        cohort = ca.author(root, exclude_used=False)
        reasons = {(row["slot"], row["reason"]) for row in cohort["refusals"]}
        assert ("S5", reason) in reasons


def test_units_and_denominator_are_checked_independently(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    margin = next(row for row in cohort["items"] if row["slot"] == "S5")
    wrong_unit = dict(margin, unit="USD")
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [wrong_unit]})
    assert result["problems"][0]["kind"] == "unit_mismatch"


# --- GT-R2-B3: certification needs sealed evidence --------------------------


def test_a_scope_assertion_alone_never_certifies(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = next(row for row in cohort["items"] if row["slot"] == "S1")
    claimed = dict(item, scope="consolidated", printed_value=item["value"])
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [claimed]})
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"
    assert result["extract_consistency"]["by_reason"]["extract_missing"] == 1


def test_fabricated_evidence_without_a_sealed_manifest_certifies_nothing(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort)
    manifest.unlink()
    result = verify_one(root, cohort, item, manifest)
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"
    assert result["extract_consistency"]["by_reason"]["manifest_missing"] == 1


def test_a_consistent_extract_is_consistent_and_still_not_certified(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort)
    result = verify_one(root, cohort, item, manifest)
    assert result["problem_count"] == 0, result["problems"]
    assert result["extract_consistency"]["consistent"] == 1
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"


def test_tampered_extract_bytes_break_the_seal(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort)
    path = tmp_path / item["evidence"]["source"]
    path.write_text(path.read_text().replace("1,100", "1,200"))
    result = verify_one(root, cohort, item, manifest)
    assert result["certified"] == 0
    assert result["extract_consistency"]["by_reason"]["extract_digest_mismatch"] == 1


def test_wrong_printed_text_is_caught_even_with_a_valid_seal(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort, text="1,200")
    result = verify_one(root, cohort, item, manifest)
    assert result["certified"] == 0
    assert result["problems"][0]["kind"] == "printed_text_mismatch"


def test_a_scale_asserted_by_the_item_is_not_trusted(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort)
    item["evidence"] = dict(item["evidence"], scale="1000")
    result = verify_one(root, cohort, item, manifest)
    assert result["certified"] == 0
    assert result["extract_consistency"]["by_reason"]["extract_scale_mismatch"] == 1


def test_a_dimensional_context_never_becomes_certified_gold(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort, dimensions="us-gaap:ProductMember")
    result = verify_one(root, cohort, item, manifest)
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"
    assert result["extract_consistency"]["consistent"] == 1


def test_a_missing_cell_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item, manifest = sealed_item(tmp_path, cohort, evidence_row="Total revenues")
    result = verify_one(root, cohort, item, manifest)
    assert result["certified"] == 0
    assert result["extract_consistency"]["by_reason"]["extract_cell_missing"] == 1


# --- GT-R2-B4: semantics, roles, periods, provenance ------------------------


def test_a_question_that_does_not_match_the_slot_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = next(row for row in cohort["items"] if row["slot"] == "S1")
    tampered = dict(item, question=item["question"].replace("revenue", "sales"))
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [tampered]})
    assert result["problems"][0]["kind"] == "question_mismatch"


def test_swapped_operand_roles_are_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S5")))
    item["operands"][0]["role"], item["operands"][1]["role"] = (
        item["operands"][1]["role"],
        item["operands"][0]["role"],
    )
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]})
    assert result["problems"][0]["kind"] == "operand_role_mismatch"


def test_a_ratio_operand_outside_the_item_period_is_caught(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2023-01-01", "2023-12-31", 1000, accn="A-24", filed="2025-02-01")]
    root, cohort = cohort_for(tmp_path, rows)
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S5")))
    item["operands"][1]["identity"]["end"] = "2023-12-31"
    item["operands"][1]["identity"]["start"] = "2023-01-01"
    item["operands"][1]["value"] = "1000"
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]})
    assert any(problem["kind"] == "period_mismatch" for problem in result["problems"])


def test_a_change_without_a_prior_year_in_the_same_accession_is_refused(tmp_path) -> None:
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


def test_incomplete_operand_provenance_is_caught(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = json.loads(json.dumps(next(row for row in cohort["items"] if row["slot"] == "S6")))
    del item["operands"][1]["identity"]["taxonomy"]
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]})
    assert result["problems"][0]["kind"] == "incomplete_provenance"


def test_a_missing_source_document_is_a_problem_and_uncertified(tmp_path) -> None:
    root, cohort = cohort_for(tmp_path, base_rows())
    item = dict(cohort["items"][0])
    item["accession"] = "NOPE-00"
    item["identity"] = dict(item["identity"], accession="NOPE-00")
    result = oracle.verify(root, {"issuers": cohort["issuers"], "items": [item]})
    assert result["problems"][0]["kind"] == "missing_fact"
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"


# --- GT-R2-B7: pools, exclusions, bounded replacement -----------------------


def test_bounded_replacement_is_recorded_and_finite() -> None:
    def itemise(issuer):
        slots = ["S1", "S2", "S3", "S4", "S5", "S6"]
        size = 6 if issuer["cik"] in ("A", "C") else 3
        return [{"slot": slots[index]} for index in range(size)], []

    members = [{"cik": "A", "pool": "validation"}, {"cik": "B", "pool": "validation"}]
    reserve = [{"cik": cik, "pool": "reserve"} for cik in ("C", "D", "E", "F")]
    result = ca.fill_pool(members, itemise, reserve)
    assert len(result["accepted"]) == 2
    assert result["replacements"] == [{"cik": "C", "replaces": "B", "pool": "validation"}]
    assert result["reserve_consumed"] == 1
    assert [issuer["cik"] for issuer in reserve] == ["D", "E", "F"]


def test_replacement_stops_at_the_attempt_bound() -> None:
    def itemise(issuer):
        return [{"slot": "S1"}], []

    members = [{"cik": "X", "pool": "development"}]
    reserve = [{"cik": cik, "pool": "reserve"} for cik in ("R1", "R2", "R3", "R4")]
    result = ca.fill_pool(members, itemise, reserve)
    assert result["accepted"] == []
    assert result["replacements"] == []
    assert len(result["exhausted"]) == 1
    assert result["reserve_consumed"] <= sources.MAX_REPLACEMENT_ATTEMPTS


# --- GT-R2-B8: acceptance-time cutoff and compatible vintages ---------------


def test_an_acceptance_after_the_cutoff_is_invisible() -> None:
    normalised = rules.normalise(
        {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [{"start": "2024-01-01", "end": "2024-12-31", "val": 1100,
                                          "accn": "A-25", "filed": "2026-02-01",
                                          "acceptanceDateTime": "2026-12-20T10:00:00Z",
                                          "form": "10-K", "fp": "FY"}]}},
            "Assets": {"units": {"USD": [{"end": "2024-12-31", "val": 5000, "accn": "A-25",
                                          "filed": "2026-02-01",
                                          "acceptanceDateTime": "2026-12-20T10:00:00Z",
                                          "form": "10-K", "fp": "FY"}]}},
        }}}
    )
    assert normalised
    assert rules.filings(normalised) == {}
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(normalised, "Revenues", "2024-12-31", accession="A-25")
    assert caught.value.code == "accession_after_cutoff"


def test_the_whole_cutoff_day_is_excluded() -> None:
    facts = rules.normalise(
        {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [{"start": "2024-01-01", "end": "2024-12-31", "val": 1100,
                                            "accn": "A-25", "filed": "2026-12-12",
                                            "acceptanceDateTime": "2026-12-12T23:00:00Z",
                                            "form": "10-K", "fp": "FY"}]}},
        }}}
    )
    assert rules.filings(facts) == {}
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "Revenues", "2024-12-31", accession="A-25")
    assert caught.value.code == "accession_after_cutoff"


def test_a_filed_date_only_payload_falls_back_to_the_start_of_the_day() -> None:
    facts = rules.normalise(
        {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [{"start": "2024-01-01", "end": "2024-12-31", "val": 1100,
                                            "accn": "A-25", "filed": "2026-12-11",
                                            "form": "10-K", "fp": "FY"}]}},
        }}}
    )
    assert rules.filings(facts) == {"A-25": "2026-12-11T00:00:00Z"}


def test_vintage_ignores_an_incompatible_context(tmp_path) -> None:
    rows = [
        fact("Revenues", "2024-01-01", "2024-12-31", 1100),
        fact("Revenues", "2023-12-30", "2024-12-31", 999, accn="B-25", filed="2026-03-01"),
    ]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    result = rules.vintage(
        facts, "Revenues", "2024-12-31", taxonomy="us-gaap", start="2024-01-01", instant=False
    )
    assert result["values"] == [1100]
    assert result["agree"] is True
    assert len(result["incompatible_contexts"]) == 1


def test_conflicting_vintages_in_one_context_are_preserved(tmp_path) -> None:
    rows = base_rows() + [
        fact("Assets", None, "2024-12-31", 5600, accn="A-26", filed="2026-06-01"),
        fact("Revenues", "2023-01-01", "2023-12-31", 1000, accn="A-26", filed="2026-06-01"),
        fact("Revenues", "2024-01-01", "2024-12-31", 1150, accn="A-26", filed="2026-06-01"),
        fact("NetIncomeLoss", "2024-01-01", "2024-12-31", 610, accn="A-26", filed="2026-06-01"),
        fact("GrossProfit", "2024-01-01", "2024-12-31", 460, accn="A-26", filed="2026-06-01"),
    ]
    root, cohort = cohort_for(tmp_path, rows)
    assets = next(row for row in cohort["items"] if row["slot"] == "S3")
    assert assets["accession"] == "A-26"
    assert assets["value"] == "5600"
    assert assets["vintage"]["agree"] is False
    assert assets["vintage"]["values"] == [5000, 5600]


# --- retained controls ------------------------------------------------------


def test_annual_and_quarterly_facts_sharing_an_end_are_refused(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-10-01", "2024-12-31", 300, accn="Q-25")]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "Revenues", "2024-12-31", accession="Q-25")
    assert caught.value.code == "non_annual_duration"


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


def test_a_non_usd_fact_is_refused(tmp_path) -> None:
    rows = base_rows() + [fact("Revenues", "2024-01-01", "2024-12-31", 1100, unit="EUR", accn="E-25")]
    root = make_root(tmp_path, rows)
    facts = rules.load_facts(root, "fixtures/phase9/sec/TST/companyfacts.json")
    with pytest.raises(rules.Refusal) as caught:
        rules.check_fact(facts, "Revenues", "2024-12-31", accession="E-25")
    assert caught.value.code == "non_usd"


def test_negative_halfway_rounding_goes_away_from_zero() -> None:
    from fractions import Fraction

    assert rules.percent_2dp(Fraction(-1235, 1000)) == "-1.24"
    assert rules.percent_2dp(Fraction(1235, 1000)) == "1.24"


def test_a_shared_authoring_defect_is_caught_by_the_oracle(tmp_path, monkeypatch) -> None:
    root = make_root(tmp_path, base_rows())
    monkeypatch.setattr(ca, "percent_2dp", lambda value: "0.00")
    cohort = ca.author(root, exclude_used=False)
    ratio = next(row for row in cohort["items"] if row["class"] == "ratio")
    assert ratio["value"] == "0.00"
    result = oracle.verify(root, cohort)
    assert any(problem["kind"] == "arithmetic_mismatch" for problem in result["problems"])
