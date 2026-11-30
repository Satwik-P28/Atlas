"""Every verdict in the duplicate-fact classifier, with the arithmetic that produces it.

The point of these tests is that the classifier is not vacuous: a rule that reconciles everything
would report no contradictions at all, and a rule that reconciles nothing would call rounding
differences financial errors. Both failure modes are pinned here.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from atlas.institutional.fact_consistency import (
    CATEGORIES,
    FactGroup,
    Observation,
    classify_group,
    decimal_tolerance,
    is_power_of_ten,
    reconcile,
    summarise,
)


def group(*observations: Observation, concept: str = "us-gaap:Assets",
          namespace: str = "http://fasb.org/us-gaap/2026") -> FactGroup:
    return FactGroup(concept=concept, context="ctx", unit="iso4217:USD", namespace=namespace,
                     observations=list(observations))


def value(number: str, decimals: str | int | None = None, **kwargs: object) -> Observation:
    return Observation(concept="us-gaap:Assets", value=number, decimals=decimals, **kwargs)


def test_decimal_tolerance_is_half_a_unit_in_the_last_place() -> None:
    assert decimal_tolerance(-6) == Decimal("500000")
    assert decimal_tolerance("-8") == Decimal("50000000")
    assert decimal_tolerance("0") == Decimal("0.5")
    assert decimal_tolerance("INF") == Decimal(0)
    assert decimal_tolerance(None) is None
    assert decimal_tolerance("not-a-number") is None


def test_powers_of_ten() -> None:
    assert is_power_of_ten(Decimal("1000"), Decimal("1000000"))
    assert is_power_of_ten(Decimal("5000000"), Decimal("5000000000"))
    assert not is_power_of_ten(Decimal("1000000"), Decimal("2000000"))  # factor 2
    assert not is_power_of_ten(Decimal("1000"), Decimal("10000"))  # k=1, too small to be a scale bug
    assert not is_power_of_ten(Decimal(0), Decimal("1000"))


def test_identical_values_are_not_a_contradiction() -> None:
    assert classify_group(group(value("512000000", -6), value("512000000", -6))) \
        == "identical_duplicate"


def test_rounding_to_different_precisions_is_consistent() -> None:
    # Apple's UnrecognizedTaxBenefits: 22,487 million at -6 and 22,500 million at -8. The
    # difference (13 million) is inside the wider fact's 50 million allowance.
    assert classify_group(group(value("22487000000", -6), value("22500000000", -8))) \
        == "precision_consistent"


def test_the_allowance_boundary_is_inclusive_and_one_unit_beyond_is_not() -> None:
    # Both facts claim precision to the nearest million, so the allowance is 500,000 + 500,000.
    assert classify_group(group(value("512000000", -6), value("513000000", -6))) \
        == "precision_consistent"
    assert classify_group(group(value("512000000", -6), value("513000001", -6))) \
        == "genuine_contradiction"


def test_same_precision_with_a_real_gap_is_a_contradiction() -> None:
    # Both claim accuracy to the nearest million, but differ by 19 million.
    assert classify_group(group(value("11200000000", -6), value("11219000000", -6))) \
        == "genuine_contradiction"


def test_exact_claims_that_disagree_are_a_contradiction() -> None:
    assert classify_group(group(value("100", "INF"), value("101", "INF"))) \
        == "genuine_contradiction"


def test_missing_precision_only_accepts_exact_equality() -> None:
    assert classify_group(group(value("100"), value("100"))) == "identical_duplicate"
    # Different values with no declared precision were previously reported as
    # "missing_precision_consistent"; they are not consistent, they are unexplained.
    assert classify_group(group(value("100"), value("101"))) == "genuine_contradiction"


def test_scale_defect_is_named_as_such() -> None:
    assert classify_group(group(value("1000000", -6), value("1000000000", -6))) \
        == "scale_or_magnitude_mismatch"


def test_sign_flip_is_named_as_such() -> None:
    assert classify_group(group(value("100", 0), value("-100", 0))) == "sign_conflict"


def test_nil_beside_a_value_is_a_tagging_defect() -> None:
    assert classify_group(group(value("100", -6), value(None, -6, nil=True))) == "nil_and_value"


def test_text_values_are_not_numeric_contradictions() -> None:
    assert classify_group(group(value("WFC", "INF"), value("WFC.PRA", "INF"),
                                concept="dei:TradingSymbol")) == "non_numeric_values"


def test_a_parser_placeholder_is_not_a_filing_error() -> None:
    assert classify_group(group(value("(ixTransformValueError)"), value("P1Y"))) \
        == "parser_transform_error"


def test_extension_elements_stay_unresolved() -> None:
    assert classify_group(group(value("5675000000", -6), value("5700000000", -6),
                                namespace="http://www.bankofamerica.com/20260101")) \
        == "extension_concept_unresolved"


def test_reconcile_reports_the_allowance_it_used() -> None:
    consistent, allowance = reconcile([value("22487000000", -6), value("22500000000", -8)])
    assert consistent is True
    assert allowance == Decimal("50500000")
    consistent, _allowance = reconcile([value("100", "INF"), value("100.5", "INF")])
    assert consistent is False


def test_every_category_is_declared_once_and_summarise_counts_absent_ones() -> None:
    keys = [key for key, _definition, _determination in CATEGORIES]
    assert len(keys) == len(set(keys))
    assert classify_group(group(value("1000000", -6), value("9000000", -6))) in set(keys)
    counts = summarise([group(value("1000000", -6), value("9000000", -6))])
    assert set(counts) == set(keys)
    assert counts["genuine_contradiction"] == 1
    assert counts["scale_or_magnitude_mismatch"] == 0


def test_definitions_are_attached_to_every_verdict() -> None:
    for key, definition, determination in CATEGORIES:
        assert definition and determination, key
        assert key.islower()


@pytest.mark.parametrize("decimals,expected", [(-3, "500"), (-6, "500000"), (2, "0.005")])
def test_tolerance_scales_with_the_last_reported_place(decimals: int, expected: str) -> None:
    assert decimal_tolerance(decimals) == Decimal(expected)
