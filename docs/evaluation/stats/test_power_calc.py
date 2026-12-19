"""Tests for the ATL-GT-001 power calculation, revision 0.5.

The expected values are the numbers printed in the two statistical documents,
so a change in the model or a typo in a document breaks a test.  The planning
interval and the empirical cluster sandwich are separate functions on purpose.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import power_calc as pc  # noqa: E402


def test_normal_quantiles() -> None:
    assert pc.z_two_sided() == pytest.approx(1.959964, abs=1e-6)
    assert pc.z_power() == pytest.approx(0.841621, abs=1e-6)


def test_design_effect_is_one_plus_five_rho() -> None:
    assert pc.design_effect(0.15) == pytest.approx(1.75)
    assert pc.design_effect(0.00) == pytest.approx(1.0)
    assert pc.design_effect(0.30) == pytest.approx(2.50)
    with pytest.raises(ValueError):
        pc.design_effect(-0.1)


def test_reference_alternative_is_p10_twice_p01() -> None:
    assert pc.alternatives(0.10, 0.30) == pytest.approx((0.20, 0.10))


def test_planning_requirement_rounds_up_to_whole_issuers() -> None:
    req = pc.required_items()
    assert req.effective_pairs == pytest.approx(227.6, abs=0.05)
    assert req.items_exact == pytest.approx(398.3, abs=0.05)
    assert req.issuers_exact == pytest.approx(66.4, abs=0.05)
    assert req.issuers == 67
    assert req.items == 402
    assert pc.power(0.10, 0.30, 402) >= 0.80
    assert pc.power(0.10, 0.30, 396) < 0.80


def test_detectable_effects_are_the_printed_figures() -> None:
    assert pc.mde(168) * 100 == pytest.approx(15.1, abs=0.05)
    assert pc.mde(288) * 100 == pytest.approx(11.7, abs=0.05)
    assert pc.power(pc.mde(168), 0.30, 168) == pytest.approx(0.80, abs=1e-4)
    assert pc.power(pc.mde(288), 0.30, 288) == pytest.approx(0.80, abs=1e-4)


def test_mde_alternative_keeps_discordance_and_varies_asymmetry() -> None:
    value = pc.mde(168)
    p10, p01 = pc.alternatives(value, 0.30)
    assert p10 + p01 == pytest.approx(0.30)
    assert p10 - p01 == pytest.approx(value)
    assert p10 / 0.30 != pytest.approx(2 / 3)


def test_larger_discordance_or_icc_needs_more_items() -> None:
    low = pc.required_items(discordance=0.20, rho=0.00)
    high = pc.required_items(discordance=0.40, rho=0.30)
    assert high.items > low.items
    assert pc.mde(168, 0.40, 0.30) > pc.mde(168, 0.20, 0.00)


def test_sensitivity_rows_match_the_document_table() -> None:
    expected = {
        (0.20, 0.00): (9.4, 7.3, 150, 25),
        (0.20, 0.15): (12.3, 9.5, 264, 44),
        (0.20, 0.30): (14.5, 11.3, 378, 63),
        (0.30, 0.00): (11.6, 8.9, 228, 38),
        (0.30, 0.15): (15.1, 11.7, 402, 67),
        (0.30, 0.30): (17.7, 13.8, 570, 95),
        (0.40, 0.00): (13.4, 10.3, 312, 52),
        (0.40, 0.15): (17.4, 13.5, 540, 90),
        (0.40, 0.30): (20.5, 16.0, 768, 128),
    }
    for (discordance, rho), (m168, m288, items, issuers) in expected.items():
        row = pc.required_items(discordance=discordance, rho=rho)
        assert round(pc.mde(168, discordance, rho) * 100, 1) == m168
        assert round(pc.mde(288, discordance, rho) * 100, 1) == m288
        assert row.items == items
        assert row.issuers == issuers


def test_planning_interval_widens_with_the_design_effect() -> None:
    narrow = pc.planning_interval(0.10, 0.30, 168, rho=0.00)
    wide = pc.planning_interval(0.10, 0.30, 168, rho=0.15)
    assert wide[1] - wide[0] > narrow[1] - narrow[0]
    low, high = wide
    assert low == pytest.approx(-0.0077, abs=0.0002)
    assert high == pytest.approx(0.2077, abs=0.0002)


def test_report_prints_the_documented_numbers() -> None:
    text = pc.report()
    for fragment in (
        "398.3",
        "402 (67 issuers)",
        "15.1 points",
        "11.7 points",
        "227.6",
        "0.8036",
        "Sensitivity",
        "Empirical cluster sandwich".lower(),
        "conditions over 420 items: 3 of 9".lower(),
        "6.60e-07",
        "confirmation size c = max(288, required_items)".lower(),
    ):
        assert fragment.lower() in text.lower()


def test_confirmation_size_applies_the_floor_inside_the_calculation() -> None:
    """C = max(288, R): the floor binds at 288, not after the result (GT-M7-B1)."""
    low = pc.confirmation_items(discordance=0.20, rho=0.00)
    assert low["required_items"] == 150
    assert low["items"] == 288
    assert low["issuers"] == 48
    assert low["binding"] == "floor"
    for discordance, rho in ((0.20, 0.15), (0.30, 0.00)):
        row = pc.confirmation_items(discordance=discordance, rho=rho)
        assert row["required_items"] < 288
        assert row["items"] == 288
        assert row["binding"] == "floor"
    mid = pc.confirmation_items(discordance=0.30, rho=0.15)
    assert mid["items"] == 402
    assert mid["binding"] == "calculation"
    assert mid["exceeds_ceiling"] is False
    high = pc.confirmation_items(discordance=0.40, rho=0.30)
    assert high["items"] == 768
    assert high["exceeds_ceiling"] is False
    over = pc.confirmation_items(discordance=0.40, rho=0.30, ceiling=768 - 6)
    assert over["exceeds_ceiling"] is True
