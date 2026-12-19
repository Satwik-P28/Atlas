"""Strict unit/currency guards for derived metrics.

Reported facts keep their declared unit text. A derived metric may only combine
inputs whose parsed unit kind, currency and declared scale are compatible. This
module never converts currencies and never rescales values: incompatible inputs
are classified with an exact ``mismatch_kind`` so the read model can return a
typed missing result.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..core.units import UnitKind, parse_unit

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

_SCALE_SUFFIXES: dict[str, tuple[int, str | None]] = {
    "": (1, None),
    "thousand": (10**3, "thousands"),
    "thousands": (10**3, "thousands"),
    "million": (10**6, "millions"),
    "millions": (10**6, "millions"),
    "billion": (10**9, "billions"),
    "billions": (10**9, "billions"),
    "trillion": (10**12, "trillions"),
    "trillions": (10**12, "trillions"),
}


@dataclass(frozen=True, slots=True)
class StrictUnit:
    """A unit parsed under the ATL-WO-4 scale comparison rule."""

    raw: str | None
    kind: UnitKind
    currency: str | None
    scale: int | None
    canonical: str | None
    valid: bool


def _unknown(raw: str | None, currency: str | None = None) -> StrictUnit:
    return StrictUnit(raw=raw, kind=UnitKind.UNKNOWN, currency=currency, scale=None, canonical=None, valid=False)


def parse_strict_unit(raw: str | None) -> StrictUnit:
    """Parse a reported unit text under the exact scale comparison rule.

    Normalize for comparison: trim, collapse internal whitespace, strip one
    leading ``$``, lowercase. Split at the first space into a 3-letter currency
    token and an optional scale suffix. Unknown suffixes are invalid
    (``unknown_unit``); no scale factor is ever applied to a value.
    """
    if raw is None:
        return _unknown(None)
    text = str(raw)
    compact = " ".join(text.strip().split())
    if not compact:
        return _unknown(text)
    if compact.startswith("$"):
        compact = compact[1:].lstrip()
    if not compact:
        return _unknown(text)
    lowered = compact.lower()
    parsed = parse_unit(compact)

    if "/" in lowered:
        if parsed.kind is UnitKind.UNKNOWN:
            return _unknown(text, parsed.currency)
        canonical = (
            f"{parsed.currency}/shares"
            if parsed.kind is UnitKind.PER_SHARE and parsed.currency
            else lowered
        )
        return StrictUnit(
            raw=text, kind=parsed.kind, currency=parsed.currency,
            scale=1, canonical=canonical, valid=True,
        )

    if parsed.kind in (UnitKind.SHARES, UnitKind.PURE):
        return StrictUnit(
            raw=text, kind=parsed.kind, currency=None,
            scale=1, canonical=lowered, valid=True,
        )

    if parsed.kind is not UnitKind.MONETARY or not parsed.currency:
        return _unknown(text, parsed.currency)

    parts = lowered.split(" ", 1)
    suffix = parts[1] if len(parts) > 1 else ""
    if suffix not in _SCALE_SUFFIXES:
        return _unknown(text, parsed.currency)
    scale, scale_word = _SCALE_SUFFIXES[suffix]
    canonical = parsed.currency if scale_word is None else f"{parsed.currency} {scale_word}"
    return StrictUnit(
        raw=text, kind=UnitKind.MONETARY, currency=parsed.currency,
        scale=scale, canonical=canonical, valid=True,
    )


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
