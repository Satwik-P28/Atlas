"""Tests for the mechanical gold derivation, on committed fixtures only.

Run from the repository root:

    python -m pytest docs/evaluation/mechanical_check/test_derive_gold.py -q
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

import derive_gold as g

ROOT = Path(__file__).resolve().parents[3]
QUESTIONS, FACTS = g.load_fixtures(ROOT)


def test_fixture_shape_is_what_the_plan_states() -> None:
    assert len(QUESTIONS) == 54
    answerable = [q for q in QUESTIONS if q["gold_class"] == "xbrl_verified"]
    abstention = [q for q in QUESTIONS if q["gold_class"] == "structurally_unanswerable"]
    assert len(answerable) == 47
    assert len(abstention) == 7
    assert sum(1 for q in QUESTIONS if q.get("operator") == "percentage_change") == 12


def test_every_printed_cell_equals_its_same_accession_xbrl_fact() -> None:
    pairs = 0
    for question in QUESTIONS:
        if question["gold_class"] != "xbrl_verified":
            continue
        printed = question["review"]["printed"]
        refs = question["xbrl"]
        if question["operator"] == "percentage_change":
            ordered = sorted(refs, key=lambda ref: ref["end"])
            expected = [
                (ordered[0]["tag"], ordered[0]["end"], printed["prior_raw"]),
                (ordered[1]["tag"], ordered[1]["end"], printed["raw"]),
            ]
        else:
            expected = [(refs[0]["tag"], refs[0]["end"], printed["raw"])]
        for tag, end, raw in expected:
            by_print = g.printed_value(raw, printed["scale_exponent"])
            by_xbrl = g.select_fact(
                g.facts_for(FACTS, question["issuer_cik"]),
                tag=tag,
                accession=question["accession"],
                end=end,
            )
            assert g.agree(by_print, by_xbrl), question["id"]
            pairs += 1
    assert pairs == 59


def test_arithmetic_recomputes_exactly_from_the_printed_cells() -> None:
    checks = 0
    for question in QUESTIONS:
        if question.get("operator") != "percentage_change":
            continue
        computation = question["review"]["computation"]
        derived = g.derive_percentage_change(question, FACTS)
        assert derived["display"] == computation["display_two_dp"], question["id"]
        expected = Fraction(computation["exact_fraction_times_100"])
        assert derived["value"] == expected, question["id"]
        checks += 1
    assert checks == 12


def test_both_paths_agree_on_every_answerable_item() -> None:
    for question in QUESTIONS:
        if question["gold_class"] != "xbrl_verified":
            continue
        if question["operator"] == "percentage_change":
            g.derive_percentage_change(question, FACTS)
        else:
            g.derive_lookup(question, FACTS)


def test_each_abstention_item_is_structurally_absent() -> None:
    checked = 0
    for question in QUESTIONS:
        if question["gold_class"] != "structurally_unanswerable":
            continue
        g.prove_absent(question, FACTS, "GrossProfit")
        checked += 1
    assert checked == 7


# --------------------------------------------------------------------------
# Negative controls: the deriver must fail closed, not guess
# --------------------------------------------------------------------------

def _first_lookup() -> dict:
    return next(
        q
        for q in QUESTIONS
        if q["gold_class"] == "xbrl_verified" and q["operator"] == "lookup"
    )


def test_a_hundred_fold_scale_error_is_refused() -> None:
    question = _first_lookup()
    wrong = json.loads(json.dumps(question))
    wrong["review"]["printed"]["scale_exponent"] += 2
    with pytest.raises(g.Refusal) as exc:
        g.derive_lookup(wrong, FACTS)
    assert exc.value.code == "gold_inconsistent"


def test_a_wrong_accession_is_refused() -> None:
    question = _first_lookup()
    wrong = json.loads(json.dumps(question))
    wrong["accession"] = "0000000000-00-000000"
    with pytest.raises(g.Refusal) as exc:
        g.derive_lookup(wrong, FACTS)
    assert exc.value.code == "fact_absent"


def test_a_wrong_period_end_is_refused() -> None:
    question = _first_lookup()
    wrong = json.loads(json.dumps(question))
    wrong["xbrl"][0]["end"] = "1999-12-31"
    with pytest.raises(g.Refusal) as exc:
        g.derive_lookup(wrong, FACTS)
    assert exc.value.code == "fact_absent"


def test_two_dimensional_facts_with_different_values_are_refused() -> None:
    question = _first_lookup()
    ref = question["xbrl"][0]
    base = {
        "tag": ref["tag"],
        "accn": question["accession"],
        "end": ref["end"],
        "unit": "USD",
    }
    with pytest.raises(g.Refusal) as exc:
        g.select_fact(
            [dict(base, val=100), dict(base, val=101)],
            tag=ref["tag"],
            accession=question["accession"],
            end=ref["end"],
        )
    assert exc.value.code == "fact_ambiguous"


def test_parenthesised_losses_and_zero_denominators_are_handled() -> None:
    assert g.parse_printed("(1,234)") == Fraction(-1234)
    assert g.parse_printed("2,368.4") == Fraction(23684, 10)
    with pytest.raises(g.Refusal) as exc:
        g.percentage_change(Fraction(5), Fraction(0))
    assert exc.value.code == "zero_denominator"


def test_two_decimal_rendering_is_half_up_and_exact() -> None:
    assert g.round_half_up_2dp(Fraction(1, 3) * 100) == "33.33"
    assert g.round_half_up_2dp(Fraction(2, 3) * 100) == "66.67"
    assert g.round_half_up_2dp(Fraction(-1, 8) * 100) == "-12.50"
    assert g.round_half_up_2dp(Fraction(845600, 50971)) == "16.59"
