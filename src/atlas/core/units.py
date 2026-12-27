"""Units, money and exact decimal arithmetic.

Financial values are never stored as binary floats. SQLite has no decimal type, so
values are persisted as canonical decimal *strings* (see :func:`canonical_decimal`)
and converted with :class:`decimal.Decimal` on read. This keeps 0.1 + 0.2 exact and
makes stored values byte-identical for identical economic quantities, which the
evidence dedup logic relies on.

Units are modelled explicitly because "USD", "shares", "USD/shares" and "pure" are
not interchangeable: adding an EPS figure to a revenue figure is a bug, not a
rounding difference.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum

from .errors import CurrencyMismatchError, UnitMismatchError, ValidationError

# Currencies Atlas understands as ISO-4217 alphabetic codes. Unknown codes are still
# accepted (vendors invent them) but must look like a code.
_KNOWN_CURRENCIES = frozenset(
    {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY", "HKD", "INR", "BRL", "MXN", "SEK", "NOK", "DKK", "SGD", "KRW", "TWD", "ZAR"}
)


class UnitKind(str, Enum):
    """Economic dimension of a measured quantity."""

    MONETARY = "monetary"
    SHARES = "shares"
    PER_SHARE = "per_share"
    PURE = "pure"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Unit:
    """A parsed unit such as ``USD``, ``shares``, ``USD/shares`` or ``pure``."""

    raw: str
    kind: UnitKind
    currency: str | None = None

    @property
    def key(self) -> str:
        """Stable storage key for this unit."""
        return self.raw

    def is_compatible_with(self, other: "Unit") -> bool:
        if self.kind != other.kind:
            return False
        if self.kind in (UnitKind.MONETARY, UnitKind.PER_SHARE):
            return self.currency == other.currency
        return True

    def require_compatible(self, other: "Unit") -> None:
        if self.is_compatible_with(other):
            return
        if self.kind == other.kind and self.currency != other.currency:
            raise CurrencyMismatchError(
                "cannot combine monetary values in different currencies",
                left=self.raw,
                right=other.raw,
            )
        raise UnitMismatchError(
            "cannot combine values with incompatible units", left=self.raw, right=other.raw
        )

    def __str__(self) -> str:  # pragma: no cover - formatting only
        return self.raw


_PURE_UNITS: dict[str, UnitKind] = {
    "pure": UnitKind.PURE,
    "ratio": UnitKind.PURE,
    "number": UnitKind.PURE,
    "percent": UnitKind.PURE,
    "shares": UnitKind.SHARES,
    "share": UnitKind.SHARES,
    "share(s)": UnitKind.SHARES,
}

#: The single authoritative scale table. Values are (power-of-ten exponent, canonical word).
#: Suffixes map to an exponent; values are compared, never rescaled, by financial callers.
SCALE_TABLE: dict[str, tuple[int, str | None]] = {
    "": (0, None),
    "thousand": (3, "thousand"),
    "thousands": (3, "thousand"),
    "000": (3, "thousand"),
    "million": (6, "million"),
    "millions": (6, "million"),
    "mm": (6, "million"),
    "billion": (9, "billion"),
    "billions": (9, "billion"),
    "bn": (9, "billion"),
    "trillion": (12, "trillion"),
    "trillions": (12, "trillion"),
}


@dataclass(frozen=True, slots=True)
class CanonicalUnit:
    """A unit parsed under the ATL-WO-4 canonical scale grammar."""

    raw: str | None
    kind: UnitKind
    currency: str | None
    scale: int | None
    canonical: str | None
    valid: bool


def _canonical_unknown(raw: str | None, currency: str | None = None) -> CanonicalUnit:
    return CanonicalUnit(
        raw=raw, kind=UnitKind.UNKNOWN, currency=currency,
        scale=None, canonical=None, valid=False,
    )


def currency_token(raw: str | None) -> str | None:
    """Return a standalone leading 3-letter currency token for diagnostics, else ``None``.

    Used for mismatch metadata on invalid units (for example ``USD crore`` keeps
    ``USD`` while ``USDD``/``USD-mm``/``$$USD`` yield ``None``). It never validates
    the rest of the unit string.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text.startswith("$"):
        text = text[1:].lstrip()
    match = re.match(r"^([A-Za-z]{3})(?=$|[\s/])", text)
    if not match or not match.group(1).isascii():
        return None
    return match.group(1).upper()


def parse_canonical_unit(raw: str | None) -> CanonicalUnit:
    """Parse a reported unit text under the exact ATL-WO-4 scale grammar.

    Normalize for comparison: trim, collapse internal whitespace, strip exactly
    one leading ``$`` and trim spaces after it, lowercase. A monetary unit is one
    3-letter ASCII currency token optionally followed by one scale suffix from
    :data:`SCALE_TABLE`. Anything else fails as ``unknown_unit``. No scale factor
    is ever applied to a value here.
    """
    if raw is None:
        return _canonical_unknown(None)
    text = str(raw)
    diagnostic_currency = currency_token(text)
    compact = " ".join(text.strip().split())
    if not compact:
        return _canonical_unknown(text)
    if compact.startswith("$"):
        compact = compact[1:].lstrip()
    if not compact or "$" in compact:
        return _canonical_unknown(text, diagnostic_currency)
    lowered = compact.lower()

    if "/" in lowered:
        if lowered.count("/") != 1:
            return _canonical_unknown(text, diagnostic_currency)
        numerator, _, denominator = lowered.partition("/")
        numerator = numerator.strip()
        denominator = denominator.strip()
        if (
            len(numerator) == 3
            and numerator.isascii()
            and numerator.isalpha()
            and denominator in {"share", "shares", "share(s)"}
        ):
            currency = numerator.upper()
            return CanonicalUnit(
                raw=text, kind=UnitKind.PER_SHARE, currency=currency,
                scale=0, canonical=f"{currency}/shares", valid=True,
            )
        return _canonical_unknown(text, diagnostic_currency)

    if lowered in _PURE_UNITS:
        return CanonicalUnit(
            raw=text, kind=_PURE_UNITS[lowered], currency=None,
            scale=0, canonical=lowered, valid=True,
        )

    parts = lowered.split(" ")
    if len(parts) > 2:
        return _canonical_unknown(text, diagnostic_currency)
    token = parts[0]
    if len(token) != 3 or not token.isascii() or not token.isalpha():
        return _canonical_unknown(text, diagnostic_currency)
    suffix = parts[1] if len(parts) == 2 else ""
    if suffix not in SCALE_TABLE:
        return _canonical_unknown(text, token.upper())
    scale, scale_word = SCALE_TABLE[suffix]
    currency = token.upper()
    canonical = currency if scale_word is None else f"{currency} {scale_word}"
    return CanonicalUnit(
        raw=text, kind=UnitKind.MONETARY, currency=currency,
        scale=scale, canonical=canonical, valid=True,
    )


#: Backwards-compatible name for the shared strict parser.
parse_strict_unit = parse_canonical_unit


def parse_unit(raw: str | None) -> Unit:
    """Parse an XBRL/vendor unit string into a :class:`Unit`.

    Delegates to :func:`parse_canonical_unit` so ingestion, validation and
    financial arithmetic agree on currency, kind, denominator and scale grammar.
    Valid units keep their raw source text for provenance.
    """
    text = None if raw is None else str(raw)
    canonical = parse_canonical_unit(text)
    if canonical.valid:
        assert text is not None
        return Unit(raw=text, kind=canonical.kind, currency=canonical.currency)
    raw_out = text if text is not None and text.strip() else "unknown"
    return Unit(raw=raw_out, kind=UnitKind.UNKNOWN, currency=canonical.currency)


def declared_unit_scale(raw: str | None) -> int | None:
    """Return the declared power-of-ten exponent of a unit string, or ``None``."""
    parsed = parse_canonical_unit(raw)
    if not parsed.valid:
        return None
    return parsed.scale


def same_unit_and_scale(left: str, right: str) -> bool:
    """True only when two raw units share kind, currency and declared scale.

    Different declared scales are not converted implicitly; callers refuse them.
    """
    left_unit = parse_canonical_unit(left)
    right_unit = parse_canonical_unit(right)
    if not left_unit.valid or not right_unit.valid:
        return False
    if left_unit.kind is UnitKind.UNKNOWN or right_unit.kind is UnitKind.UNKNOWN:
        return False
    if left_unit.kind is not right_unit.kind:
        return False
    if (left_unit.kind in (UnitKind.MONETARY, UnitKind.PER_SHARE)
            and left_unit.currency != right_unit.currency):
        return False
    return left_unit.scale is not None and left_unit.scale == right_unit.scale


# ------------------------------------------------------------------ shared text helpers
# Footnote-text boundary only: normalize ``000s`` to ``000`` before scanning a
# footnote passage. General unit parsing never accepts ``000s`` as a suffix.
_FOOTNOTE_000S = re.compile(r"(?<![A-Za-z0-9])000s(?![A-Za-z0-9])", re.IGNORECASE)
_SCALE_WORD_PATTERN = "|".join(
    sorted((re.escape(token) for token in SCALE_TABLE if token and token != "000"),
           key=len, reverse=True)
)
_SCALE_WORD_RE = re.compile(
    rf"(?<![A-Za-z0-9/\-])({_SCALE_WORD_PATTERN})(?![A-Za-z0-9/\-])",
    re.IGNORECASE,
)
_SCALE_000_RE = re.compile(
    r"(?<![A-Za-z0-9,./\-])000(?![A-Za-z0-9/\-]|\.\d)"
)


def normalize_footnote_000s(text: str) -> str:
    """Normalize ``000s`` to ``000`` at a footnote-text boundary."""
    return _FOOTNOTE_000S.sub("000", str(text))


def _scale_token_matches(text: str, *, footnote_boundary: bool) -> list[re.Match[str]]:
    work = normalize_footnote_000s(text) if footnote_boundary else str(text)
    matches = [*_SCALE_WORD_RE.finditer(work), *_SCALE_000_RE.finditer(work)]
    matches.sort(key=lambda match: match.start())
    return matches


def scale_tokens_in_text(text: str | None, *, footnote_boundary: bool = False) -> list[str]:
    """Return scale tokens found in prose/table text, in reading order."""
    if not text:
        return []
    return [match.group(0).lower() for match in _scale_token_matches(text, footnote_boundary=footnote_boundary)]


def contains_scale_token(text: str | None, *, footnote_boundary: bool = False) -> bool:
    return bool(scale_tokens_in_text(text, footnote_boundary=footnote_boundary))


def scale_exponents_in_text(text: str | None, *, footnote_boundary: bool = False) -> set[int]:
    found: set[int] = set()
    for token in scale_tokens_in_text(text, footnote_boundary=footnote_boundary):
        entry = SCALE_TABLE.get(token)
        if entry is not None:
            found.add(entry[0])
    return found


def strip_scale_tokens(text: str, *, footnote_boundary: bool = False) -> str:
    """Remove scale tokens (and optional footnote ``000s``) from text."""
    work = normalize_footnote_000s(text) if footnote_boundary else str(text)
    matches = _scale_token_matches(work, footnote_boundary=False)
    if not matches:
        return work
    parts: list[str] = []
    last = 0
    for match in matches:
        if match.start() < last:
            continue
        parts.append(work[last:match.start()])
        parts.append(" ")
        last = match.end()
    parts.append(work[last:])
    return "".join(parts)


def is_canonical_scale_exponent(scale: object) -> bool:
    """True when ``scale`` is an exponent in the canonical table."""
    return type(scale) is int and any(entry[0] == scale for entry in SCALE_TABLE.values())


def canonical_scale_name(scale: int) -> str | None:
    """Canonical singular suffix for an exponent; ``""`` for exponent 0, else ``None``."""
    if not is_canonical_scale_exponent(scale):
        return None
    if scale == 0:
        return ""
    for exponent, word in SCALE_TABLE.values():
        if exponent == scale and word:
            return word
    return None


def canonical_unit_from_parts(currency: str | None, scale: int) -> str | None:
    """Canonical monetary unit text (for example ``USD million``) or ``None``."""
    if currency is None:
        return None
    code = str(currency).strip().upper()
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        return None
    word = canonical_scale_name(scale)
    if word is None:
        return None
    return code if word == "" else f"{code} {word}"


def apply_scale_exponent(value: object, exponent: int) -> object:
    """Multiply ``value`` by ``10**exponent`` after validating the canonical exponent."""
    if not is_canonical_scale_exponent(exponent):
        raise ValidationError("unknown unit scale exponent", exponent=exponent)
    return value * (10 ** exponent)  # type: ignore[operator]


def apply_unit_scale(value: object, raw: str | None, *, footnote_boundary: bool = False) -> object:
    """Apply the parsed scale exponent of ``raw`` to an exact value."""
    text = normalize_footnote_000s(str(raw)) if footnote_boundary and raw is not None else raw
    parsed = parse_canonical_unit(text)
    if not parsed.valid or parsed.scale is None:
        raise ValidationError("unknown unit for scale conversion", unit=raw)
    return apply_scale_exponent(value, parsed.scale)

def canonical_decimal(value: Decimal | int | str | float) -> str:
    """Canonical decimal string: no exponent, no redundant trailing zeros.

    ``Decimal("1000.00")`` -> ``"1000"``; ``Decimal("1E+3")`` -> ``"1000"``;
    ``Decimal("0.123456789")`` -> ``"0.123456789"``. Negative zero collapses to
    ``"0"`` so that ``-0.00`` and ``0`` dedupe as the same observation.
    """
    if isinstance(value, float):
        # Never let a binary float silently define a financial value.
        raise ValidationError("binary floats are not accepted for financial values", value=value)
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:  # pragma: no cover - defensive
        raise ValidationError("value is not a valid decimal", value=value) from exc
    if not dec.is_finite():
        raise ValidationError("value must be finite", value=value)
    if dec == 0:
        return "0"
    text = format(dec.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def parse_decimal(value: str | int | Decimal) -> Decimal:
    """Parse a stored decimal string back to :class:`Decimal`."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ValidationError("binary floats are not accepted for financial values", value=value)
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("value is not a valid decimal", value=value) from exc
    if not dec.is_finite():
        raise ValidationError("value must be finite", value=value)
    return dec


@dataclass(frozen=True, slots=True)
class Money:
    """An amount with a currency, using exact decimal arithmetic."""

    amount: Decimal
    currency: str
    unit_raw: str | None = None

    def __post_init__(self) -> None:
        currency = str(self.currency).strip().upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValidationError("invalid ISO-4217 currency", currency=self.currency)
        object.__setattr__(self, "currency", currency)
        if isinstance(self.amount, float):
            raise ValidationError("binary floats are not accepted for financial values")
        if not isinstance(self.amount, Decimal):
            object.__setattr__(self, "amount", parse_decimal(self.amount))
        if not self.amount.is_finite():
            raise ValidationError("amount must be finite", amount=str(self.amount))

    def _assert_same_currency(self, other: "Money") -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(
                "cannot combine money in different currencies",
                left=self.currency,
                right=other.currency,
            )

    def add(self, other: "Money") -> "Money":
        self._assert_same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def subtract(self, other: "Money") -> "Money":
        self._assert_same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def scale(self, factor: Decimal | int | str) -> "Money":
        return Money(self.amount * parse_decimal(factor), self.currency)

    def negate(self) -> "Money":
        return Money(-self.amount, self.currency)

    @property
    def is_negative(self) -> bool:
        return self.amount < 0

    def __str__(self) -> str:  # pragma: no cover - formatting only
        return f"{canonical_decimal(self.amount)} {self.currency}"


@dataclass(frozen=True, slots=True)
class Quantity:
    """A measured quantity with an arbitrary parsed unit."""

    amount: Decimal
    unit: Unit

    def __post_init__(self) -> None:
        if isinstance(self.amount, float):
            raise ValidationError("binary floats are not accepted for financial values")
        if not isinstance(self.amount, Decimal):
            object.__setattr__(self, "amount", parse_decimal(self.amount))

    def add(self, other: "Quantity") -> "Quantity":
        self.unit.require_compatible(other.unit)
        return Quantity(self.amount + other.amount, self.unit)

    def subtract(self, other: "Quantity") -> "Quantity":
        self.unit.require_compatible(other.unit)
        return Quantity(self.amount - other.amount, self.unit)

    def as_money(self) -> Money:
        if self.unit.kind is not UnitKind.MONETARY or not self.unit.currency:
            raise UnitMismatchError("quantity is not monetary", unit=self.unit.raw)
        return Money(self.amount, self.unit.currency, self.unit.raw)


def ensure_same_unit(left: Unit, right: Unit) -> None:
    """Raise unless two units are economically interchangeable."""
    left.require_compatible(right)
