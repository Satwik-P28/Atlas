"""Frozen checks for the ATL-GT-001 cohort rule, revision 0.4.

Changes from 0.2 and 0.3, from the GT-R2 review:

  * a fact is identified by the complete identity -- issuer, taxonomy, concept,
    accession, start, end, instant, unit and scope.  Two rows with the same
    value but a different period, unit or taxonomy are a refusal, never a
    silent first-record pick (GT-R2-B1);
  * the cutoff is enforced at the acceptance time, not only at the filing
    date.  `acceptanceDateTime` wins when the payload carries it, and `filed`
    is only a fallback (GT-R2-B8);
  * a vintage comparison only compares rows with the same taxonomy, start,
    end, instant and unit.  A row from another context is reported as
    incompatible and never mixed into the agreement test (GT-R2-B8);
  * a numerator may be negative.  Only the denominator carries the sign rule,
    and unit and denominator rules are enforced independently (GT-R2-B2).

Scope is not recoverable from `companyfacts`: the payload has no dimension
member.  Every item therefore records `scope: "unverified"` and cannot be
certified as gold until the filing instance is read.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

SEED = "atl-gt-001-2026-12"
SCHEMA = "atlas.atl-gt-001.cohort.v3"
CUTOFF = "2026-12-12"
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
    "zero_denominator",
    "negative_denominator",
    "non_integral_value",
    "non_usd",
    "accession_after_cutoff",
)


class Refusal(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        assert code in REASONS, code
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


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


def acceptance_date(row: dict[str, Any]) -> str:
    """The acceptance date, from `acceptanceDateTime` when present.

    A filing is usable only if it was accepted at or before the cutoff.  The
    filing date is a fallback for payloads that carry no acceptance stamp.
    """
    stamp = str(row.get("acceptance") or "")
    if stamp:
        return stamp[:10]
    return str(row.get("filed") or "")


def cutoff_end() -> str:
    return (date.fromisoformat(CUTOFF) + timedelta(days=1)).isoformat()


def accepted_by_cutoff(row: dict[str, Any]) -> bool:
    stamp = acceptance_date(row)
    return bool(stamp) and stamp < cutoff_end()


def normalise(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per reported fact, with the context the review asked for."""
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
                            "fy": row.get("fy"),
                            "frame": row.get("frame"),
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
    """The complete identity that makes two records the same fact."""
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

    Two records with the same value but a different start, instant, unit or
    taxonomy are not interchangeable.  They refuse as `conflicting_identity`
    instead of the first one being picked (GT-R2-B1).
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
            raise Refusal("accession_after_cutoff", f"{row['accn']} accepted {acceptance_date(row) or 'unknown'}")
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


def filings(facts: list[dict[str, Any]]) -> dict[str, str]:
    """Accession -> acceptance date, for 10-K filings accepted at or before the cutoff."""
    out: dict[str, str] = {}
    for row in facts:
        if not accepted_by_cutoff(row):
            continue
        stamp = acceptance_date(row)
        out[row["accn"]] = max(stamp, out.get(row["accn"], ""))
    return out


def common_accession(
    facts: list[dict[str, Any]], tag: str, end: str, filed: dict[str, str]
) -> str | None:
    accns = sorted(
        {
            row["accn"]
            for row in facts
            if row["tag"] == tag and row["end"] == end and row["unit"] == "USD"
            and row["accn"] in filed
        },
        key=lambda accn: (filed[accn], accn),
        reverse=True,
    )
    return accns[0] if accns else None


def vintage(
    facts: list[dict[str, Any]],
    tag: str,
    end: str,
    *,
    taxonomy: str,
    start: str | None,
    instant: bool,
) -> dict[str, Any]:
    """Values across filing vintages, for one compatible context only.

    Rows with a different taxonomy, start, end, instant or unit describe a
    different fact.  They are counted as incompatible and never enter the
    agreement test (GT-R2-B8).  A diagnostic, never a gate.
    """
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


def load_facts(root: Path, relative: str) -> list[dict[str, Any]]:
    return normalise(json.loads((root / relative).read_text()))
