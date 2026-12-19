"""Frozen checks for the ATL-GT-001 cohort rule, revision 0.6.

Changes from revision 0.5, from the GT-R4 review:

  * acceptance instants are parsed and normalised, not compared as raw strings.
    `2026-12-12T00:00:00Z` and `2026-12-12T00:00:00.000Z` are the same instant
    and both are the cutoff, so both are excluded; an offset is converted to
    UTC.  An unsupported stamp is unusable and is recorded as unknown, never
    silently compared (GT-R4-B5);
  * one accession-level rule: the instant of an accession is the latest usable
    stamp across all of its rows, and an accession with no usable stamp is
    unusable.  The oracle states and reproduces the same rule (GT-R4-B5);
  * only original annual 10-K filings are eligible.  An amendment is outside
    the scored population; this is a restricted policy, not a resolution of
    amendment authority (GT-R4-B5).

Revision 0.6.1 adds two repairs: a supplied but malformed acceptance stamp is
unusable and does not fall back to the filing date (GT-R4-B5.1), and an offset
whose components are out of range is refused instead of renormalised
(GT-R4-B5.2).

Carried from revision 0.5: one strict UTC cutoff, full timestamps, a stated
date-only fallback, the concept-to-tag pair, and the v4 schema.  Scope is not
recoverable from `companyfacts`, so every item records `scope: "unverified"`.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any

SEED = "atl-gt-001-2026-12"
SCHEMA = "atlas.atl-gt-001.cohort.v4"
CUTOFF = "2026-12-12"
CUTOFF_UTC = "2026-12-12T00:00:00Z"
DURATION_MIN, DURATION_MAX = 330, 400

REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)
DURATION_TAGS = REVENUE_TAGS + ("NetIncomeLoss", "GrossProfit", "OperatingIncomeLoss")
INSTANT_TAGS = ("Assets",)
SINGLE_TAGS = {
    "net_income": "NetIncomeLoss",
    "total_assets": "Assets",
    "gross_profit": "GrossProfit",
    "operating_income": "OperatingIncomeLoss",
}
SLOTS = ("S1", "S2", "S3", "S4", "S5", "S6")
SLOT_CLASS = {
    "S1": "lookup",
    "S2": "lookup",
    "S3": "lookup",
    "S4": "lookup",
    "S5": "ratio",
    "S6": "change",
}
SLOT_CONCEPTS = {
    "S1": ("revenue",),
    "S2": ("net_income",),
    "S3": ("total_assets",),
    "S4": ("gross_profit", "operating_income"),
    "S5": ("gross_profit_margin", "operating_income_margin"),
    "S6": ("revenue_change",),
}
CONCEPT_TAGS = {
    ("S1", "revenue"): REVENUE_TAGS,
    ("S2", "net_income"): ("NetIncomeLoss",),
    ("S3", "total_assets"): ("Assets",),
    ("S4", "gross_profit"): ("GrossProfit",),
    ("S4", "operating_income"): ("OperatingIncomeLoss",),
    ("S5", "gross_profit_margin"): ("GrossProfit",),
    ("S5", "operating_income_margin"): ("OperatingIncomeLoss",),
    ("S6", "revenue_change"): REVENUE_TAGS,
}
IDENTITY_FIELDS = (
    "issuer",
    "taxonomy",
    "concept",
    "accession",
    "start",
    "end",
    "instant",
    "unit",
    "scope",
    "dimensions",
)
REASONS = (
    "used_issuer",
    "no_facts",
    "source_unreadable",
    "no_common_year",
    "no_common_accession",
    "no_fact",
    "conflicting_values",
    "conflicting_identity",
    "non_annual_duration",
    "instant_duration_mismatch",
    "tag_ambiguity",
    "no_gross_profit_or_operating_income",
    "prior_period_unavailable",
    "prior_period_gap",
    "period_not_eligible",
    "zero_denominator",
    "negative_denominator",
    "non_integral_value",
    "non_usd",
    "accession_after_cutoff",
)

STAMP = re.compile(
    r"^(?P<day>\d{4}-\d{2}-\d{2})"
    r"(?:T(?P<clock>\d{2}:\d{2}:\d{2})(?:\.(?P<fraction>\d{1,6}))?"
    r"(?P<zone>Z|[+-]\d{2}:\d{2}))?$"
)


class Refusal(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        assert code in REASONS, code
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class SourceError(Exception):
    """The source is not a structurally valid companyfacts payload."""


def canonical(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def percent_2dp(value: Fraction) -> str:
    """Two decimals, half away from zero.  -1.235 -> -1.24, not -1.23."""
    scaled = value * 100
    negative = scaled < 0
    magnitude = -scaled if negative else scaled
    whole, remainder = divmod(magnitude.numerator, magnitude.denominator)
    if 2 * remainder >= magnitude.denominator:
        whole += 1
    sign = "-" if negative and whole else ""
    return f"{sign}{whole // 100}.{whole % 100:02d}"


def duration_days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def integral_value(value: Any) -> int:
    if isinstance(value, bool):
        raise Refusal("non_integral_value", repr(value))
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise Refusal("non_integral_value", repr(value))


def parse_instant(text: Any) -> datetime | None:
    """Parse a supported acceptance instant, or return None.

    Supported: `YYYY-MM-DD`, `YYYY-MM-DDTHH:MM:SSZ`,
    `YYYY-MM-DDTHH:MM:SS.sssZ`, and the same clock with a `+HH:MM` or `-HH:MM`
    offset.  A bare clock with no zone is not supported.  The result is UTC.
    A clock or offset component out of range returns None, and so does any
    date arithmetic that overflows (GT-R4-B5.2).
    """
    raw = str(text or "").strip()
    match = STAMP.match(raw)
    if not match:
        return None
    try:
        day = date.fromisoformat(match.group("day"))
        clock = match.group("clock")
        if clock is None:
            return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        hour, minute, second = (int(part) for part in clock.split(":"))
        if hour > 23 or minute > 59 or second > 59:
            return None
        fraction = match.group("fraction") or ""
        micro = int(fraction.ljust(6, "0")) if fraction else 0
        zone = match.group("zone")
        if zone == "Z":
            offset_minutes = 0
        else:
            hours, minutes = zone[1:].split(":")
            if int(hours) > 23 or int(minutes) > 59:
                return None
            offset_minutes = int(hours) * 60 + int(minutes)
            if zone[0] == "-":
                offset_minutes = -offset_minutes
        from datetime import timedelta

        return (
            datetime(day.year, day.month, day.day, hour, minute, second, micro, tzinfo=timezone.utc)
            - timedelta(minutes=offset_minutes)
        )
    except (OverflowError, ValueError):
        return None


def format_instant(value: datetime) -> str:
    base = value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    micro = value.astimezone(timezone.utc).microsecond
    return base + ("Z" if micro == 0 else f".{micro:06d}Z")


def cutoff_instant() -> datetime:
    parsed = parse_instant(CUTOFF_UTC)
    assert parsed is not None
    return parsed


def acceptance_stamp(row: dict[str, Any]) -> str:
    """The normalised UTC acceptance instant, or "" when unusable.

    An acceptance stamp that is supplied is authoritative: if it is malformed
    or unsupported, the row is unusable and the result is "", because an
    invalid instant is not the same thing as an absent one (GT-R4-B5.1).  The
    `filed` date is a fallback only for a payload that supplies no acceptance
    stamp at all, and that fallback is treated as the start of that date.
    """
    explicit = row.get("acceptanceDateTime")
    if explicit in (None, ""):
        explicit = row.get("acceptance")
    if explicit not in (None, ""):
        parsed = parse_instant(explicit)
        return format_instant(parsed) if parsed is not None else ""
    filed = row.get("filed")
    parsed = parse_instant(filed) if filed not in (None, "") else None
    return format_instant(parsed) if parsed is not None else ""


def acceptance_date(row: dict[str, Any]) -> str:
    return acceptance_stamp(row)[:10]


def accepted_by_cutoff(row: dict[str, Any]) -> bool:
    """Strictly before the cutoff instant, compared as a time, not a string."""
    parsed = parse_instant(acceptance_stamp(row))
    return parsed is not None and parsed < cutoff_instant()


def normalise(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per reported fact, with the context the review asked for.

    Only `form: 10-K` is read.  A `10-K/A` amendment is outside the scored
    population by this restricted policy; the rule does not resolve amendment
    authority (GT-R4-B5).
    """
    rows: list[dict[str, Any]] = []
    for namespace, tags in doc.get("facts", {}).items():
        if namespace not in ("us-gaap", "ifrs-full"):
            continue
        for tag, body in tags.items():
            for unit, values in body.get("units", {}).items():
                for row in values:
                    if row.get("form") != "10-K" or row.get("fp") != "FY":
                        continue
                    rows.append(
                        {
                            "taxonomy": namespace,
                            "tag": tag,
                            "unit": unit,
                            "start": row.get("start"),
                            "end": row["end"],
                            "instant": "start" not in row,
                            "val": row["val"],
                            "accn": row["accn"],
                            "filed": row.get("filed", ""),
                            "acceptance": row.get("acceptanceDateTime", ""),
                            "form": row.get("form"),
                        }
                    )
    return rows


def identity(row: dict[str, Any], cik: str) -> dict[str, Any]:
    return {
        "issuer": cik,
        "taxonomy": row["taxonomy"],
        "concept": row["tag"],
        "accession": row["accn"],
        "start": row["start"],
        "end": row["end"],
        "instant": row["instant"],
        "unit": row["unit"],
        "scope": "unverified",
        "dimensions": "not_in_companyfacts",
    }


def fact_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        row["taxonomy"],
        row["tag"],
        row["accn"],
        row["start"],
        row["end"],
        row["instant"],
        row["unit"],
    )


def _context_ok(row: dict[str, Any], tag: str) -> None:
    if row["unit"] != "USD":
        raise Refusal("non_usd", f"{row['unit']} {tag} {row['end']}")
    if tag in INSTANT_TAGS and not row["instant"]:
        raise Refusal("instant_duration_mismatch", f"{tag} {row['end']} has a start")
    if tag in DURATION_TAGS:
        if row["instant"]:
            raise Refusal("instant_duration_mismatch", f"{tag} {row['end']} has no start")
        days = duration_days(row["start"], row["end"])
        if not DURATION_MIN <= days <= DURATION_MAX:
            raise Refusal("non_annual_duration", f"{tag} {row['start']}..{row['end']} {days}d")


def check_fact(
    facts: list[dict[str, Any]],
    tag: str,
    end: str,
    *,
    accession: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """One value for one concept, one period and one complete identity.

    A record with an incompatible unit is a refusal, not a filter, so the
    authoring rule and the oracle cannot disagree (GT-R3-B1).
    """
    rows = [
        row
        for row in facts
        if row["tag"] == tag and row["end"] == end
        and (accession is None or row["accn"] == accession)
    ]
    if not rows:
        raise Refusal("no_fact", f"{tag} {end} accession={accession}")
    for row in rows:
        if not accepted_by_cutoff(row):
            raise Refusal("accession_after_cutoff", f"{row['accn']} accepted {acceptance_stamp(row) or 'unknown'}")
    for row in rows:
        _context_ok(row, tag)
    keys = sorted({fact_key(row) for row in rows}, key=repr)
    if len(keys) > 1:
        raise Refusal("conflicting_identity", f"{tag} {end} {len(keys)} identities")
    values = {integral_value(row["val"]) for row in rows}
    if len(values) > 1:
        raise Refusal("conflicting_values", f"{tag} {end} {sorted(values)}")
    return values.pop(), rows[0]


def resolve_revenue(
    facts: list[dict[str, Any]], end: str, *, accession: str
) -> tuple[str, int, dict[str, Any]]:
    present: list[tuple[str, int, dict[str, Any]]] = []
    for tag in REVENUE_TAGS:
        try:
            value, row = check_fact(facts, tag, end, accession=accession)
        except Refusal as refusal:
            if refusal.code in ("conflicting_values", "conflicting_identity", "non_annual_duration", "non_usd", "accession_after_cutoff"):
                raise
            continue
        present.append((tag, value, row))
    if not present:
        raise Refusal("no_fact", f"revenue {end} accession={accession}")
    if len({value for _, value, _ in present}) > 1:
        raise Refusal("tag_ambiguity", f"revenue {end} {[(t, v) for t, v, _ in present]}")
    return present[0]


def year_ends(facts: list[dict[str, Any]], tag: str) -> list[str]:
    return sorted(
        {row["end"] for row in facts if row["tag"] == tag and row["unit"] == "USD"},
        reverse=True,
    )


def accession_instant(facts: list[dict[str, Any]], accession: str) -> datetime | None:
    """One accession-level rule: the latest usable row stamp of that accession.

    Both the authoring path and the oracle use this rule.  A row with an
    unsupported stamp does not contribute.  An accession with no usable stamp
    is unusable (GT-R4-B5).
    """
    best: datetime | None = None
    for row in facts:
        if row["accn"] != accession:
            continue
        parsed = parse_instant(acceptance_stamp(row))
        if parsed is None:
            continue
        if best is None or parsed > best:
            best = parsed
    return best


def filings(facts: list[dict[str, Any]]) -> dict[str, str]:
    """Accession -> its normalised instant, only when strictly before cutoff."""
    out: dict[str, str] = {}
    for accession in {row["accn"] for row in facts}:
        instant = accession_instant(facts, accession)
        if instant is not None and instant < cutoff_instant():
            out[accession] = format_instant(instant)
    return out


def common_accession(
    facts: list[dict[str, Any]], tag: str, end: str, filed: dict[str, str]
) -> str | None:
    """The accession the frozen rule chooses: latest instant, then accession."""
    accns = {
        row["accn"]
        for row in facts
        if row["tag"] == tag and row["end"] == end and row["unit"] == "USD"
        and row["accn"] in filed
    }
    if not accns:
        return None
    return max(accns, key=lambda accn: (parse_instant(filed[accn]) or cutoff_instant(), accn))


def vintage(
    facts: list[dict[str, Any]],
    tag: str,
    end: str,
    *,
    taxonomy: str,
    start: str | None,
    instant: bool,
) -> dict[str, Any]:
    """Values across filing vintages, for one compatible context only."""
    compatible: dict[str, set[int]] = {}
    incompatible: dict[str, list[str]] = {}
    for row in facts:
        if row["tag"] != tag or row["end"] != end or row["unit"] != "USD":
            continue
        if not accepted_by_cutoff(row):
            continue
        same_context = (
            row["taxonomy"] == taxonomy
            and row["start"] == start
            and row["instant"] == instant
            and row["unit"] == "USD"
        )
        if not same_context:
            key = f"{row['taxonomy']}|{row['start']}|{row['end']}|{row['instant']}|{row['unit']}"
            incompatible.setdefault(key, []).append(row["accn"])
            continue
        compatible.setdefault(row["accn"], set()).add(integral_value(row["val"]))
    values = sorted({value for group in compatible.values() for value in group})
    return {
        "context": {
            "taxonomy": taxonomy,
            "start": start,
            "end": end,
            "instant": instant,
            "unit": "USD",
        },
        "accessions": sorted(compatible),
        "values": values,
        "agree": len(values) <= 1,
        "incompatible_contexts": {
            key: sorted(accns) for key, accns in sorted(incompatible.items())
        },
    }


def _is_iso_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def require_shape(doc: Any, label: str = "") -> None:
    """Reject a structurally invalid payload before any row is used."""
    if not isinstance(doc, dict) or "facts" not in doc or "cik" not in doc:
        raise SourceError(f"not a companyfacts payload: {label}")
    if not isinstance(doc["facts"], dict):
        raise SourceError(f"facts is not an object: {label}")
    for namespace, tags in doc["facts"].items():
        if not isinstance(tags, dict):
            raise SourceError(f"taxonomy {namespace!r} is not an object: {label}")
        for tag, body in tags.items():
            if not isinstance(body, dict):
                raise SourceError(f"concept {tag!r} is not an object: {label}")
            units = body.get("units")
            if not isinstance(units, dict):
                raise SourceError(f"units of {tag!r} is not an object: {label}")
            for unit, values in units.items():
                if not isinstance(values, list):
                    raise SourceError(f"unit {unit!r} of {tag!r} is not a list: {label}")
                for row in values:
                    if not isinstance(row, dict):
                        raise SourceError(f"row of {tag!r} is not an object: {label}")
                    if "end" not in row or "accn" not in row or "val" not in row:
                        raise SourceError(f"row of {tag!r} lacks end, accn or val: {label}")
                    value = row.get("end")
                    if not isinstance(value, str) or not _is_iso_date(value):
                        raise SourceError(f"row of {tag!r} has a malformed end: {label}")
                    if "start" in row:
                        value = row["start"]
                        if not isinstance(value, str) or not _is_iso_date(value):
                            raise SourceError(f"row of {tag!r} has a malformed start: {label}")
                    if not isinstance(row["accn"], str) or not row["accn"].strip():
                        raise SourceError(f"row of {tag!r} has a malformed accn: {label}")
                    try:
                        number = Decimal(str(row["val"]))
                    except (InvalidOperation, ValueError) as error:
                        raise SourceError(f"row of {tag!r} has a non-numeric val: {label}") from error
                    if not number.is_finite():
                        raise SourceError(f"row of {tag!r} has a non-finite val: {label}")


def load_facts(root: Path, relative: str) -> list[dict[str, Any]]:
    doc = json.loads((root / relative).read_text())
    require_shape(doc, Path(relative).name)
    return normalise(doc)
