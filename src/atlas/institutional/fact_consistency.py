"""Duplicate-fact consistency for one filing, with the *reason* attached to every verdict.

Two facts that name the same element in the same context with the same unit are supposed to be
the same number. When they are not, the cause is usually not a financial error: the same quantity
is rounded to millions in one table and to hundreds of millions in another, or a text-valued
``dei`` element legitimately carries one value per listed security. Calling all of those
"contradictions" is the mistake this module exists to avoid.

The verdicts, in the order they are tried:

``identical_duplicate``
    One distinct value. Not a contradiction, but still a duplicate worth collapsing.
``parser_transform_error``
    The reference implementation could not convert the tagged text and left a placeholder.
``non_numeric_values``
    The values are not numbers (symbols, titles, dates).
``precision_consistent``
    Different numerals whose declared ``decimals`` intervals overlap.
``missing_precision_consistent``
    Exactly equal, with at least one fact declaring no precision.
``scale_or_magnitude_mismatch``
    An exact power of ten apart: a tagging/scale defect, not two measurements.
``sign_conflict``
    Exact negation: a sign convention defect.
``nil_and_value``
    A nil fact beside a valued fact for the same concept and context.
``extension_concept_unresolved``
    An issuer extension element whose two values do not reconcile. Atlas has no canonical
    definition for it, so it reports the fact as unresolved rather than correcting it.
``genuine_contradiction``
    Everything above fails: disjoint decimal intervals on the same concept, context and unit.

The precision rule is the XBRL one. ``decimals=d`` states that the true value lies within
``0.5 * 10**-d`` of the reported value, so two facts are consistent exactly when
``|a - b| <= 0.5*10**-d_a + 0.5*10**-d_b``. ``decimals="INF"`` claims an exact value, so it
contributes a zero allowance. Reconciling at the *stated* precision is not an assertion that the
figure is economically right; it says the filing did not contradict itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Iterable, Sequence

__all__ = [
    "CATEGORIES",
    "CATEGORY_INDEX",
    "Observation",
    "FactGroup",
    "classify_group",
    "decimal_tolerance",
    "is_power_of_ten",
    "reconcile",
    "TRANSFORM_ERROR_PLACEHOLDER",
]

#: Arelle writes this string into ``fact.value`` when an inline transform fails. It is a
#: reference-implementation artifact and must never be read as a reported number.
TRANSFORM_ERROR_PLACEHOLDER = "(ixTransformValueError)"

#: Ordered classification. The first test that explains a group wins, and the order runs from
#: "not a contradiction at all" to "unexplained".
CATEGORIES: tuple[tuple[str, str, str], ...] = (
    (
        "identical_duplicate",
        "The same value appears more than once.",
        "One distinct value across the grouped facts.",
    ),
    (
        "parser_transform_error",
        "The reference implementation failed to transform an inline value.",
        "A value equal to '(ixTransformValueError)' means the parser could not convert the tagged "
        "text; the filing was not shown to contain two different quantities.",
    ),
    (
        "non_numeric_values",
        "Text-valued facts that share a concept, context and unit.",
        "The values do not parse as decimals, so decimal-precision reconciliation does not apply. "
        "Cover-page facts legitimately carry one value per listed security.",
    ),
    (
        "precision_consistent",
        "Different numerals whose stated ``decimals`` intervals overlap.",
        "Consistent when |a-b| <= 0.5*10^-d_a + 0.5*10^-d_b, with INF contributing no allowance. "
        "Rounding one copy to millions and another to hundreds of millions is not a disagreement "
        "about the quantity.",
    ),
    (
        "missing_precision_consistent",
        "Values agree exactly while at least one fact declares no ``decimals``.",
        "With no declared precision there is no rounding allowance, so only exact equality is "
        "accepted.",
    ),
    (
        "scale_or_magnitude_mismatch",
        "One value is an exact power of ten multiple of another.",
        "An exact factor 10^k (k>=3) between otherwise identical facts is a scale or tagging "
        "defect, not two different measurements.",
    ),
    (
        "sign_conflict",
        "One value is the negation of another.",
        "A sign disagreement on an identical context is a sign-convention defect.",
    ),
    (
        "nil_and_value",
        "A nil fact accompanies a valued fact for the same concept and context.",
        "One of the two is wrong, but there is no second number to reconcile.",
    ),
    (
        "extension_concept_unresolved",
        "An issuer extension element whose values do not reconcile.",
        "Atlas has no canonical definition for an extension element, so it cannot decide whether "
        "the two values are meant to be the same quantity. Reported as unresolved, never "
        "corrected.",
    ),
    (
        "genuine_contradiction",
        "Same concept, same context, same unit, values that cannot both be true.",
        "Decimal intervals are disjoint, and the difference is not a power of ten, not a sign "
        "flip, and not an extension element.",
    ),
)

CATEGORY_INDEX = {key: (definition, determination) for key, definition, determination in CATEGORIES}


@dataclass(frozen=True, slots=True)
class Observation:
    """One reported fact, as the parser saw it."""

    concept: str
    value: str | None
    decimals: str | int | None = None
    scale: str | int | None = None
    nil: bool = False
    hidden: bool = False
    namespace: str = ""
    fact_id: str = ""


@dataclass(slots=True)
class FactGroup:
    """Facts that claim to be the same quantity."""

    concept: str
    context: str
    unit: str
    namespace: str = ""
    observations: list[Observation] = field(default_factory=list)

    @property
    def distinct_values(self) -> list[str]:
        return sorted({item.value for item in self.observations if item.value is not None})


def decimal_tolerance(decimals: str | int | None) -> Decimal | None:
    """Half a unit in the last reported place, or ``None`` when no precision is declared."""
    if decimals is None:
        return None
    text = str(decimals).strip().upper()
    if text in {"INF", "INFINITY"}:
        return Decimal(0)
    try:
        return Decimal("0.5") * (Decimal(10) ** (-int(text)))
    except (InvalidOperation, ValueError):
        return None


def is_power_of_ten(low: Decimal, high: Decimal) -> bool:
    """True when ``high / low`` is exactly 10^k with k >= 3 in either direction."""
    if low == 0 or high == 0:
        return False
    ratio = abs(high / low)
    if ratio <= 1:
        ratio = 1 / ratio
    exponent = ratio.adjusted()
    return exponent >= 3 and ratio == Decimal(10) ** exponent


def _as_decimal(value: str) -> Decimal | None:
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _is_extension(group: FactGroup) -> bool:
    namespace = group.namespace or ""
    return bool(namespace) and not any(
        token in namespace for token in ("us-gaap", "dei", "srt", "country", "xbrli", "xbrldi",
                                         "iso4217", "fasb.org", "xbrl.sec.gov"))


def reconcile(observations: Sequence[Observation]) -> tuple[bool, Decimal | None]:
    """Whether the numeric values can all be true at their declared precision.

    Returns ``(consistent, widest_allowance)``. Non-numeric values are not handled here; callers
    classify those first.
    """
    numbers = [(value, decimal_tolerance(item.decimals))
               for value, item in
               ((value, next(observation for observation in observations
                             if observation.value == value))
                for value in sorted({item.value for item in observations
                                     if item.value is not None}))]
    parsed = [(number, tolerance) for number, tolerance in
              ((_as_decimal(value), tolerance) for value, tolerance in numbers)]
    if any(number is None for number, _tolerance in parsed):
        return False, None
    widest: Decimal | None = Decimal(0)
    consistent = True
    for index, (left, left_tolerance) in enumerate(parsed):
        left_allowance = left_tolerance if left_tolerance is not None else Decimal(0)
        for right, right_tolerance in parsed[index + 1:]:
            allowance = left_allowance + (right_tolerance if right_tolerance is not None
                                          else Decimal(0))
            widest = max(widest, allowance) if widest is not None else allowance
            if abs(left - right) > allowance:  # type: ignore[operator]
                consistent = False
    return consistent, widest


def classify_group(group: FactGroup) -> str:
    """Name the reason this group is or is not a contradiction."""
    values = group.distinct_values
    if any(value == TRANSFORM_ERROR_PLACEHOLDER for value in values):
        return "parser_transform_error"
    # A nil fact usually carries no value at all, so this test has to run before the
    # single-value test: nil beside a value is a defect even though only one number exists.
    if any(item.nil for item in group.observations) and values:
        return "nil_and_value"
    if len(values) <= 1:
        return "identical_duplicate"

    numbers = [_as_decimal(value) for value in values]
    if any(number is None for number in numbers):
        return "non_numeric_values"

    # Precision belongs to the fact that carries the value, not to the observation's position:
    # one value can be reported twice, so take the widest stated precision for each.
    tolerance_of: dict[str, Decimal | None] = {}
    for observation in group.observations:
        if observation.value is None:
            continue
        declared = decimal_tolerance(observation.decimals)
        if observation.value not in tolerance_of:
            tolerance_of[observation.value] = declared
        elif declared is None or tolerance_of[observation.value] is None:
            tolerance_of[observation.value] = None
        else:
            tolerance_of[observation.value] = max(tolerance_of[observation.value], declared)

    consistent = True
    by_value = dict(zip(values, numbers))
    for index, value in enumerate(values):
        left = by_value[value]
        left_tolerance = tolerance_of.get(value)
        left_allowance = left_tolerance if left_tolerance is not None else Decimal(0)
        for other in values[index + 1:]:
            right = by_value[other]
            right_tolerance = tolerance_of.get(other)
            allowance = left_allowance + (right_tolerance if right_tolerance is not None
                                          else Decimal(0))
            if abs(left - right) > allowance:  # type: ignore[operator]
                consistent = False
                break
        if not consistent:
            break

    if consistent:
        declared = all(tolerance is not None for tolerance in tolerance_of.values())
        return "precision_consistent" if declared else "missing_precision_consistent"

    low, high = min(numbers), max(numbers)  # type: ignore[type-var]
    if is_power_of_ten(low, high):
        return "scale_or_magnitude_mismatch"
    if low == -high:
        return "sign_conflict"
    if _is_extension(group):
        return "extension_concept_unresolved"
    return "genuine_contradiction"


def summarise(groups: Iterable[FactGroup]) -> dict[str, int]:
    """Count groups by verdict, including the categories with no members."""
    counts = {key: 0 for key, _definition, _determination in CATEGORIES}
    for group in groups:
        counts[classify_group(group)] += 1
    return counts
