"""Rounding and denominator tests for the deriver, revision 0.2.

The convention is half away from zero.  Python's built-in round is half to
even, so it cannot be used.  Negative and zero denominators refuse.
"""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import derive_gold as g  # noqa: E402


def test_negative_halfway_rounds_away_from_zero() -> None:
    assert g.round_half_up_2dp(Fraction(-1235, 1000)) == "-1.24"
    assert g.round_half_up_2dp(Fraction(1235, 1000)) == "1.24"
    assert g.round_half_up_2dp(Fraction(-4, 1000)) == "0.00"
    assert g.round_half_up_2dp(Fraction(0)) == "0.00"


def test_negative_and_zero_denominators_refuse() -> None:
    with pytest.raises(g.Refusal) as zero:
        g.ratio_percent(Fraction(10), Fraction(0))
    assert zero.value.code == "zero_denominator"
    with pytest.raises(g.Refusal) as negative:
        g.ratio_percent(Fraction(10), Fraction(-5))
    assert negative.value.code == "negative_denominator"
    with pytest.raises(g.Refusal) as change:
        g.percentage_change(Fraction(10), Fraction(-5))
    assert change.value.code == "negative_denominator"
    with pytest.raises(g.Refusal) as change_zero:
        g.percentage_change(Fraction(10), Fraction(0))
    assert change_zero.value.code == "zero_denominator"
