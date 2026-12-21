"""Tests for the frozen ATL-GT-001 cohort authoring rule, revision 0.6.

They read committed fixtures only.  The revision-0.6 cohort hash is frozen here
on purpose: a change to the rule, the seed, the cutoff, the period rule, the
concept-tag pair or the snapshot breaks it.  The revision-0.2 and revision-0.4
hashes stay in their own reports, which are historical results and are never
rewritten.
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
import cohort_sources as sources  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]

EXPECTED_PILOT_SHA256 = "03a51dad74005cfade32e9fee0f7811753e3fff1df73334ab03a9e1bb02273c5"
EXPECTED_PILOT_ITEMS = 88
EXPECTED_PILOT_REFUSALS = 32
EXPECTED_PILOT_ISSUERS = 16
HISTORICAL_PILOT_SHA256 = "5c195ae76d51f7d8f9b07f2267c0ece9291ddf1e33e26cf5dc73615d348230ed"


@pytest.fixture(scope="module")
def pilot() -> dict:
    return ca.author(ROOT, exclude_used=False)


@pytest.fixture(scope="module")
def plan() -> dict:
    return sources.plan_issuers(ROOT)


def test_authoring_is_byte_identical_from_the_same_inputs(pilot: dict) -> None:
    again = ca.author(ROOT, exclude_used=False)
    assert ca.canonical(pilot) == ca.canonical(again)


def test_committed_pilot_hash_and_counts_are_frozen(pilot: dict) -> None:
    assert rules.sha256_bytes(ca.canonical(pilot)) == EXPECTED_PILOT_SHA256
    assert pilot["counts"]["items"] == EXPECTED_PILOT_ITEMS
    assert pilot["counts"]["refusals"] == EXPECTED_PILOT_REFUSALS
    assert pilot["counts"]["issuers_with_items"] == EXPECTED_PILOT_ISSUERS
    assert pilot["seed"] == rules.SEED
    assert pilot["schema"] == rules.SCHEMA
    assert pilot["cutoff"] == rules.CUTOFF


def test_the_revision_0_2_pilot_result_is_still_recorded_unchanged() -> None:
    report = (ROOT / "docs" / "evaluation" / "ATL-GT-001-PILOT-REPORT.md").read_text()
    assert HISTORICAL_PILOT_SHA256 in report


def test_issuer_strata_are_complete_and_disjoint(pilot: dict) -> None:
    strata = {"<=2020", "2021-2023", ">=2024", "none"}
    ranks = [issuer["rank"] for issuer in pilot["issuers"]]
    assert len(ranks) == len(set(ranks))
    assert ranks == sorted(ranks)
    for issuer in pilot["issuers"]:
        assert issuer["period_stratum"] in strata
        assert 0 <= issuer["fiscal_month"] <= 12
        assert issuer["snapshot"] in {"full", "filtered"}
        assert issuer["rank"] == rules.sha256_bytes(f"{rules.SEED}|{issuer['cik']}".encode())


def test_pools_are_disjoint_and_every_issuer_is_accounted_once(plan: dict) -> None:
    pools = plan["pools"]
    placed = [cik for name in sources.POOL_ORDER for cik in pools[name]]
    assert len(placed) == len(set(placed))
    assert not set(placed) & set(plan["reserve"])
    assert not set(placed) & set(plan["exclusions"])
    assert not set(plan["reserve"]) & set(plan["exclusions"])
    assert plan["counts"]["accounted_complete"] is True
    assert plan["counts"]["accounted"] == plan["counts"]["issuers_discovered"]
    for cik, codes in plan["exclusions"].items():
        assert codes, cik
        assert set(codes) <= set(sources.EXCLUSION_CODES)
    for name in sources.POOL_ORDER:
        assert len(pools[name]) <= sources.POOL_SIZES[name]


def test_every_slot_is_an_item_or_a_refusal(pilot: dict) -> None:
    per_issuer: dict[str, set[str]] = {}
    for item in pilot["items"]:
        per_issuer.setdefault(item["cik"], set()).add(item["slot"])
    for refusal in pilot["refusals"]:
        assert refusal["reason"] in rules.REASONS
        per_issuer.setdefault(refusal["cik"], set()).add(refusal["slot"])
    assert len(per_issuer) == pilot["counts"]["issuers_discovered"]
    for cik, slots in per_issuer.items():
        assert slots == set(rules.SLOTS), cik
    assert pilot["counts"]["items"] + pilot["counts"]["refusals"] == pilot["counts"]["slots_attempted"]


def test_class_mix_and_units_follow_the_slot_rule(pilot: dict) -> None:
    expected = {"lookup": 0, "ratio": 0, "change": 0}
    for item in pilot["items"]:
        assert item["class"] == rules.SLOT_CLASS[item["slot"]]
        assert item["unit"] == ("USD" if item["class"] == "lookup" else "percent")
        expected[item["class"]] += 1
    assert pilot["counts"]["class_counts"] == expected


def test_every_item_is_provisional_with_a_full_identity(pilot: dict) -> None:
    for item in pilot["items"]:
        assert item["gold_status"] == "provisional"
        assert item["scope"] == "unverified"
        assert item["dimensions"] == "not_in_companyfacts"
        assert item["evidence"] is None
        assert item["accession"]
        assert item["identity"]["accession"] == item["accession"]
        assert item["identity"]["concept"] == item["tag"]
        assert item["identity"]["end"] == item["period_end"]
        assert item["identity"]["issuer"] == item["cik"]
        assert item["identity"]["dimensions"]
        if item["class"] in ("ratio", "change"):
            assert len(item["operands"]) == 2
            assert [operand["role"] for operand in item["operands"]] == list(
                oracle.SLOT_ROLES[item["slot"]]
            )
            assert {operand["identity"]["accession"] for operand in item["operands"]} == {item["accession"]}
    assert pilot["counts"]["gold_status"] == {"provisional": len(pilot["items"]), "certified": 0}


def test_vintage_is_a_compatible_context_diagnostic(pilot: dict) -> None:
    for item in pilot["items"]:
        vintage = item["vintage"]
        assert vintage["context"]["end"] == item["period_end"]
        assert vintage["context"]["start"] == item["period_start"]
        assert vintage["context"]["instant"] == item["instant"]
        assert isinstance(vintage["incompatible_contexts"], dict)


def test_used_issuers_are_excluded_on_request() -> None:
    cohort = ca.author(ROOT, exclude_used=True)
    used = {issuer["cik"] for issuer in cohort["issuers"] if issuer["used_before"]}
    assert len(used) == 11
    assert cohort["counts"]["issuers_excluded_used"] == len(used)
    assert not [item for item in cohort["items"] if item["cik"] in used]
    reasons = {refusal["reason"] for refusal in cohort["refusals"] if refusal["cik"] in used}
    assert reasons == {"used_issuer"}
    assert cohort["counts"]["items"] < 168


def test_the_independent_oracle_certifies_nothing(pilot: dict) -> None:
    result = oracle.verify(ROOT, pilot)
    assert result["problem_count"] == 0
    assert result["certified"] == 0
    assert result["certification_status"] == "disabled"
    assert result["evidence_manifest"] == "missing"
    assert result["extract_consistency"]["by_reason"]["extract_missing"] == len(pilot["items"])
    assert result["uncertified_by_reason"]["certification_disabled"] == len(pilot["items"])


def test_recruit_reports_an_empty_shortfall_honestly() -> None:
    cohort = ca.recruit(ROOT)
    plan = sources.plan_issuers(ROOT)
    assert plan["counts"]["issuers_eligible"] == 0
    assert cohort["items"] == []
    for name in sources.POOL_ORDER:
        assert cohort["recruit"][name]["members"] == 0
        assert cohort["recruit"][name]["items"] == 0
        assert cohort["recruit"][name]["certified_slots"] == 0
    assert cohort["counts"]["certification"]["certified_slots"] == 0
