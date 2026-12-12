"""Frozen checks for the ATL-GT-001 cohort rule, revision 0.2.

Changes from 0.1, from the GT-B review:
  * a fact is identified by issuer, taxonomy, concept, accession, start, end,
    instant/duration, unit and scope, not by tag and end alone (GT-B4);
  * an annual duration must run 330-400 days, because a fourth quarter and a
    fiscal year can share an end date (GT-B4);
  * a frozen accession answers the question; agreement across filing vintages
    is a diagnostic, not a gate (GT-B10);
  * percentages round half away from zero and carry unit "percent" (GT-B6);
  * zero and negative denominators are refusals, not exceptions (GT-B6).

Scope is not recoverable from `companyfacts`: the payload has no dimension
member.  Every item therefore records `scope: "unverified"` and cannot be
certified as gold until the filing instance is read.
"""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

SEED = "atl-gt-001-2026-12"
SCHEMA = "atlas.atl-gt-001.cohort.v2"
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
REASONS = (
    "used_issuer",
    "no_facts",
    "no_common_year",
    "no_common_accession",
    "no_fact",
    "conflicting_values",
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
    "used_issuer_after_cutoff",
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
    from datetime import date

    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def integral_value(value: Any) -> int:
    if isinstance(value, bool):
        raise Refusal("non_integral_value", repr(value))
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise Refusal("non_integral_value", repr(value))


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
    """One value for one concept, one period and one filing."""
    rows = [
        row
        for row in facts
        if row["tag"] == tag and row["end"] == end
        and (accession is None or row["accn"] == accession)
    ]
    if not rows:
        raise Refusal("no_fact", f"{tag} {end} accession={accession}")
    for row in rows:
        _context_ok(row, tag)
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
            if refusal.code in ("conflicting_values", "non_annual_duration", "non_usd"):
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
    """Accession -> filed date, for 10-K filings at or before the cutoff."""
    out: dict[str, str] = {}
    for row in facts:
        if row["filed"] and row["filed"] <= CUTOFF:
            out[row["accn"]] = max(row["filed"], out.get(row["accn"], ""))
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


def vintage(facts: list[dict[str, Any]], tag: str, end: str) -> dict[str, Any]:
    """Values across filing vintages.  A diagnostic, never a gate (GT-B10)."""
    by_accn: dict[str, set[int]] = {}
    for row in facts:
        if row["tag"] == tag and row["end"] == end and row["unit"] == "USD":
            by_accn.setdefault(row["accn"], set()).add(integral_value(row["val"]))
    values = sorted({value for group in by_accn.values() for value in group})
    return {
        "accessions": sorted(by_accn),
        "values": values,
        "agree": len(values) <= 1,
    }


def load_facts(root: Path, relative: str) -> list[dict[str, Any]]:
    return normalise(json.loads((root / relative).read_text()))
