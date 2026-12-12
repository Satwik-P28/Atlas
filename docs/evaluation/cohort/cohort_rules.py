"""Frozen checks for the ATL-GT-001 cohort rule.

A fact passes only when at least two 10-K accessions report the same value for
the same tag and period end, in USD. Two distinct values is a restatement
conflict and a refusal. One accession alone is not enough.
"""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

SEED = "atl-gt-001-2026-12"
SCHEMA = "atlas.atl-gt-001.cohort.v1"

REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)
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
    "no_fact",
    "single_authority",
    "multi_authority_disagreement",
    "tag_ambiguity",
    "no_gross_profit_or_operating_income",
    "prior_period_unavailable",
    "zero_denominator",
    "gold_inconsistent",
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


def percent_2dp(value: Fraction) -> str:
    scaled = value * 100
    whole, remainder = divmod(scaled.numerator, scaled.denominator)
    if 2 * remainder >= scaled.denominator:
        whole += 1
    sign = "-" if whole < 0 else ""
    whole = abs(whole)
    return f"{sign}{whole // 100}.{whole % 100:02d}"


def annual_facts(doc: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for namespace, tags in doc.get("facts", {}).items():
        if namespace != "us-gaap":
            continue
        for tag, body in tags.items():
            for unit, values in body.get("units", {}).items():
                for row in values:
                    if row.get("form") != "10-K" or row.get("fp") != "FY":
                        continue
                    rows.append(
                        {
                            "tag": tag,
                            "unit": unit,
                            "end": row["end"],
                            "val": int(row["val"]),
                            "accn": row["accn"],
                        }
                    )
    return rows


def check_fact(facts: list[dict[str, Any]], tag: str, end: str) -> tuple[int, list[str]]:
    rows = [row for row in facts if row["tag"] == tag and row["end"] == end and row["unit"] == "USD"]
    if not rows:
        raise Refusal("no_fact", f"{tag} {end}")
    values = {row["val"] for row in rows}
    if len(values) > 1:
        raise Refusal("multi_authority_disagreement", f"{tag} {end} {sorted(values)}")
    accns = sorted({row["accn"] for row in rows})
    if len(accns) < 2:
        raise Refusal("single_authority", f"{tag} {end} {accns}")
    return values.pop(), accns


def resolve_revenue(facts: list[dict[str, Any]], end: str) -> tuple[str, int, list[str]]:
    present: list[tuple[str, int, list[str]]] = []
    for tag in REVENUE_TAGS:
        try:
            value, accns = check_fact(facts, tag, end)
        except Refusal as refusal:
            if refusal.code == "multi_authority_disagreement":
                raise
            continue
        present.append((tag, value, accns))
    if not present:
        raise Refusal("no_fact", f"revenue {end}")
    if len({value for _, value, _ in present}) > 1:
        raise Refusal("tag_ambiguity", f"revenue {end} {[(t, v) for t, v, _ in present]}")
    return present[0]


def year_ends(facts: list[dict[str, Any]], tag: str) -> list[str]:
    return sorted({row["end"] for row in facts if row["tag"] == tag and row["unit"] == "USD"}, reverse=True)


def choose_year(facts: list[dict[str, Any]]) -> str:
    """Latest year where revenue, net income and assets all pass.

    A year that fails for any reason is skipped, never repaired; the refusal
    for the latest candidate is reported when no year passes.
    """
    first: tuple[str, Refusal] | None = None
    for end in year_ends(facts, SINGLE_TAGS["total_assets"]):
        try:
            resolve_revenue(facts, end)
            check_fact(facts, SINGLE_TAGS["net_income"], end)
            check_fact(facts, SINGLE_TAGS["total_assets"], end)
        except Refusal as refusal:
            if first is None:
                first = (end, refusal)
            continue
        return end
    if first is None:
        raise Refusal("no_common_year", "no annual total assets fact")
    end, refusal = first
    raise Refusal("no_common_year", f"latest candidate {end} {refusal.code}: {refusal.detail}")


def load_facts(root: Path, relative: str) -> list[dict[str, Any]]:
    return annual_facts(json.loads((root / relative).read_text()))
