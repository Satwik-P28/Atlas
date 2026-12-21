"""Strict unit/currency guards for derived metrics.

Reported facts keep their declared unit text. A derived metric may only combine
inputs whose parsed unit kind, currency and declared scale are compatible. This
module never converts currencies and never rescales values: incompatible inputs
are classified with an exact ``mismatch_kind`` so the read model can return a
typed missing result.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from ..core.units import CanonicalUnit, UnitKind, parse_canonical_unit

#: Result-level reason precedence, highest first (lower rank wins).
REASON_PRECEDENCE: dict[str, int] = {
    "conflicting": 0,
    "ambiguous": 1,
    "unit_mismatch": 2,
    "incomplete": 3,
    "inapplicable": 4,
    "unavailable": 5,
}

#: mismatch_kind precedence when reason_code == "unit_mismatch" (lower rank wins).
MISMATCH_KIND_PRECEDENCE: dict[str, int] = {
    "unknown_unit": 0,
    "dimension": 1,
    "currency": 2,
    "scale": 3,
}

StrictUnit = CanonicalUnit


def parse_strict_unit(raw: str | None) -> StrictUnit:
    """Parse a reported unit text under the shared canonical scale parser."""
    return parse_canonical_unit(raw)

def classify_operation(
    inputs: Sequence[tuple[str, StrictUnit]],
    expected: UnitKind | Mapping[str, UnitKind],
    *,
    compare_kinds: bool = True,
    compare_currencies: bool = True,
    compare_scales: bool = True,
) -> str | None:
    """Return the exact ``mismatch_kind`` for present inputs, or ``None``.

    Priority: unknown_unit, dimension, currency, scale.
    """
    if not inputs:
        return None
    if any((not unit.valid) or unit.kind is UnitKind.UNKNOWN for _, unit in inputs):
        return "unknown_unit"
    for key, unit in inputs:
        required = expected.get(key) if isinstance(expected, Mapping) else expected
        if required is not None and unit.kind is not required:
            return "dimension"
    if compare_kinds and len({unit.kind for _, unit in inputs}) > 1:
        return "dimension"
    if compare_currencies:
        currencies = {
            unit.currency for _, unit in inputs
            if unit.kind in (UnitKind.MONETARY, UnitKind.PER_SHARE)
        }
        if len(currencies) > 1:
            return "currency"
    if compare_scales:
        scales = {unit.scale for _, unit in inputs}
        if len(scales) > 1:
            return "scale"
    return None


def pick_reason(reasons: Sequence[str]) -> str:
    """Choose the highest-precedence result-level reason."""
    return min(reasons, key=lambda reason: REASON_PRECEDENCE.get(reason, 99))


def pick_mismatch_kind(kinds: Sequence[str | None]) -> str | None:
    present = [kind for kind in kinds if kind]
    if not present:
        return None
    return min(present, key=lambda kind: MISMATCH_KIND_PRECEDENCE.get(kind, 99))
