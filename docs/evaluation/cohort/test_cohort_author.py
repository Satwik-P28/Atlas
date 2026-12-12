"""Tests for the frozen ATL-GT-001 cohort authoring rule.

They read committed fixtures only.  The expected cohort hash is frozen here on
purpose: a change to the rule, the seed or the snapshot breaks the test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cohort_author as ca  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]

EXPECTED_PILOT_SHA256 = "18e98cd8f681db8606f4cd499235abc180c3ff6468390d9b6677dfcffb9c8a9c"
EXPECTED_PILOT_ITEMS = 86
EXPECTED_PILOT_REFUSALS = 34
EXPECTED_PILOT_ISSUERS = 16


@pytest.fixture(scope="module")
def pilot() -> dict:
    return ca.author(ROOT, exclude_used=False)


def test_authoring_is_byte_identical_from_the_same_inputs(pilot: dict) -> None:
    again = ca.author(ROOT, exclude_used=False)
    first = ca.canonical(pilot)
    second = ca.canonical(again)
    assert first == second
    assert ca.sha256_bytes(first) == ca.sha256_bytes(second)


def test_committed_pilot_hash_and_counts_are_frozen(pilot: dict) -> None:
    assert ca.sha256_bytes(ca.canonical(pilot)) == EXPECTED_PILOT_SHA256
    assert pilot["counts"]["items"] == EXPECTED_PILOT_ITEMS
    assert pilot["counts"]["refusals"] == EXPECTED_PILOT_REFUSALS
    assert pilot["counts"]["issuers_with_items"] == EXPECTED_PILOT_ISSUERS
    assert pilot["seed"] == ca.SEED
    assert pilot["schema"] == ca.SCHEMA


def test_issuer_strata_are_complete_and_disjoint(pilot: dict) -> None:
    strata = {"<=2020", "2021-2023", ">=2024", "none"}
    ranks = [issuer["rank"] for issuer in pilot["issuers"]]
    assert len(ranks) == len(set(ranks))
    assert ranks == sorted(ranks)
    for issuer in pilot["issuers"]:
        assert issuer["period_stratum"] in strata
        assert 0 <= issuer["fiscal_month"] <= 12
        assert issuer["snapshot"] in {"full", "filtered"}
        expected = ca.sha256_bytes(f"{ca.SEED}|{issuer['cik']}".encode())
        assert issuer["rank"] == expected


def test_every_slot_is_an_item_or_a_refusal(pilot: dict) -> None:
    per_issuer: dict[str, set[str]] = {}
    for item in pilot["items"]:
        per_issuer.setdefault(item["cik"], set()).add(item["slot"])
    for refusal in pilot["refusals"]:
        assert refusal["reason"] in ca.REASONS
        per_issuer.setdefault(refusal["cik"], set()).add(refusal["slot"])
    assert len(per_issuer) == pilot["counts"]["issuers_discovered"]
    for cik, slots in per_issuer.items():
        assert slots == set(ca.SLOTS), cik
        assert len(slots) == 6
    assert pilot["counts"]["items"] + pilot["counts"]["refusals"] == pilot["counts"]["slots_attempted"]


def test_class_mix_follows_the_slot_rule(pilot: dict) -> None:
    expected = {"lookup": 0, "ratio": 0, "change": 0}
    for item in pilot["items"]:
        assert item["class"] == ca.SLOT_CLASS[item["slot"]]
        expected[item["class"]] += 1
    assert pilot["counts"]["class_counts"] == expected
    for cik in {item["cik"] for item in pilot["items"]}:
        slots = {item["slot"]: item["class"] for item in pilot["items"] if item["cik"] == cik}
        assert slots.get("S5") in (None, "ratio")
        assert slots.get("S6") in (None, "change")
        assert [s for s, k in slots.items() if k == "lookup"] == sorted(s for s, k in slots.items() if k == "lookup")


def test_used_issuers_are_excluded_on_request() -> None:
    cohort = ca.author(ROOT, exclude_used=True)
    used = {issuer["cik"] for issuer in cohort["issuers"] if issuer["used_before"]}
    assert len(used) == 11
    assert cohort["counts"]["issuers_excluded_used"] == len(used)
    assert not [item for item in cohort["items"] if item["cik"] in used]
    reasons = {refusal["reason"] for refusal in cohort["refusals"] if refusal["cik"] in used}
    assert reasons == {"used_issuer"}
    assert cohort["counts"]["items"] < 168


def test_negative_printed_xbrl_disagreement_is_rejected(pilot: dict) -> None:
    item = next(row for row in pilot["items"] if row["class"] == "lookup")
    agreed = dict(item)
    agreed["printed_value"] = item["value"]
    clean = ca.verify(ROOT, {"issuers": pilot["issuers"], "items": [agreed]})
    assert clean["disagreement_count"] == 0
    assert clean["printed_authority_checked"] == 1

    planted = dict(item)
    planted["printed_value"] = str(int(item["value"]) * 100)
    caught = ca.verify(ROOT, {"issuers": pilot["issuers"], "items": [planted]})
    assert caught["disagreement_count"] == 1
    assert caught["disagreements"][0]["kind"] == "gold_inconsistent"


def test_fact_checks_refuse_the_cases_the_rule_names() -> None:
    facts = [
        {"tag": "Assets", "unit": "USD", "end": "2024-12-31", "val": 10, "accn": "a-1"},
        {"tag": "Assets", "unit": "USD", "end": "2024-12-31", "val": 10, "accn": "a-2"},
    ]
    assert ca.check_fact(facts, "Assets", "2024-12-31") == (10, ["a-1", "a-2"])

    with pytest.raises(ca.Refusal) as single:
        ca.check_fact(facts[:1], "Assets", "2024-12-31")
    assert single.value.code == "single_authority"

    with pytest.raises(ca.Refusal) as conflict:
        ca.check_fact(facts + [dict(facts[0], val=11)], "Assets", "2024-12-31")
    assert conflict.value.code == "multi_authority_disagreement"

    two_tags = facts + [
        {"tag": "Revenues", "unit": "USD", "end": "2024-12-31", "val": 100, "accn": "a-1"},
        {"tag": "Revenues", "unit": "USD", "end": "2024-12-31", "val": 100, "accn": "a-2"},
        {"tag": "SalesRevenueNet", "unit": "USD", "end": "2024-12-31", "val": 90, "accn": "a-1"},
        {"tag": "SalesRevenueNet", "unit": "USD", "end": "2024-12-31", "val": 90, "accn": "a-2"},
    ]
    with pytest.raises(ca.Refusal) as ambiguous:
        ca.resolve_revenue(two_tags, "2024-12-31")
    assert ambiguous.value.code == "tag_ambiguity"


def test_verification_counts_unavailable_printed_authority(pilot: dict) -> None:
    result = ca.verify(ROOT, pilot)
    assert result["items_checked"] == pilot["counts"]["items"]
    assert result["disagreement_count"] == 0
    assert result["printed_authority_checked"] == 0
    assert result["printed_authority_unavailable"] == pilot["counts"]["items"]
