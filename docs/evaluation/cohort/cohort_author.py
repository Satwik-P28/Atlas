"""ATL-GT-001 cohort authoring rule, revision 0.2.

Repairs the GT-B review:
  * the answer is bound to one frozen 10-K accession (GT-B10);
  * every operand carries the full fact identity (GT-B4);
  * arithmetic uses operands from that same accession, proven by the
    accession being the one selected for each operand (GT-B5);
  * percentages carry unit "percent", zero and negative denominators refuse,
    and rounding is half away from zero (GT-B6).

No item is gold.  `companyfacts` carries no dimension member, so scope is
`unverified` and every item is `provisional` until the filing instance is read.

Usage:
    python cohort_author.py --out /tmp/pilot.json [--exclude-used]
"""

from __future__ import annotations

import argparse
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

from cohort_rules import (
    CUTOFF,
    REASONS,
    SCHEMA,
    SEED,
    SINGLE_TAGS,
    SLOT_CLASS,
    SLOTS,
    Refusal,
    canonical,
    check_fact,
    common_accession,
    duration_days,
    filings,
    identity,
    load_facts,
    percent_2dp,
    resolve_revenue,
    sha256_bytes,
    vintage,
    year_ends,
)
from cohort_sources import discover_issuers, used_issuers


def _identity(cik: str, row: dict[str, Any]) -> dict[str, Any]:
    return identity(row, cik)


def _item(
    issuer: dict[str, Any],
    slot: str,
    concept: str,
    end: str,
    question: str,
    unit: str,
    value: str,
    tag: str,
    accession: str,
    rows: list[dict[str, Any]],
    operands: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    head = rows[0]
    item = {
        "id": "",
        "cik": issuer["cik"],
        "issuer": issuer["name"],
        "slot": slot,
        "class": SLOT_CLASS[slot],
        "concept": concept,
        "tag": tag,
        "accession": accession,
        "period_start": head["start"],
        "period_end": end,
        "instant": head["instant"],
        "unit": unit,
        "value": value,
        "identity": _identity(issuer["cik"], head),
        "scope": "unverified",
        "dimensions": "not_in_companyfacts",
        "gold_status": "provisional",
        "printed": "unavailable",
        "question": question,
    }
    if operands:
        item["operands"] = operands
    if len(rows) > 1:
        item["same_period_values"] = sorted({str(row["val"]) for row in rows})
    return item


def _operand(cik: str, row: dict[str, Any]) -> dict[str, Any]:
    return {
        "identity": _identity(cik, row),
        "value": str(row["val"]),
    }


def author(root: Path, *, exclude_used: bool) -> dict[str, Any]:
    issuers, duplicates, inputs = discover_issuers(root)
    used = used_issuers(root)
    for issuer in issuers:
        issuer["rank"] = sha256_bytes(f"{SEED}|{issuer['cik']}".encode())
        issuer["used_before"] = issuer["cik"] in used
        month = issuer["fiscal_year_end"][:2]
        issuer["fiscal_month"] = int(month) if month.isdigit() and 1 <= int(month) <= 12 else 0
    issuers.sort(key=lambda row: row["rank"])

    items: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []

    def refuse(issuer: dict[str, Any], slot: str, refusal: Refusal) -> None:
        refusals.append(
            {
                "cik": issuer["cik"],
                "slot": slot,
                "class": SLOT_CLASS[slot],
                "reason": refusal.code,
                "detail": refusal.detail,
            }
        )

    for issuer in issuers:
        issuer["period_end"] = None
        issuer["accession"] = None
        issuer["period_stratum"] = "none"
        issuer["slots_itemised"] = 0
        issuer["slots_refused"] = 0
        if exclude_used and issuer["used_before"]:
            for slot in SLOTS:
                refuse(issuer, slot, Refusal("used_issuer", issuer["cik"]))
                issuer["slots_refused"] += 1
            continue

        facts = load_facts(root, issuer["source"])
        filed = filings(facts)
        if not facts or not filed:
            for slot in SLOTS:
                refuse(issuer, slot, Refusal("no_facts", issuer["source"]))
                issuer["slots_refused"] += 1
            continue

        failures: list[str] = []
        chosen: tuple[str, str] | None = None
        for end in year_ends(facts, SINGLE_TAGS["total_assets"]):
            accn = common_accession(facts, SINGLE_TAGS["total_assets"], end, filed)
            if accn is None:
                failures.append(f"{end}:no_common_accession")
                continue
            try:
                resolve_revenue(facts, end, accession=accn)
                check_fact(facts, SINGLE_TAGS["net_income"], end, accession=accn)
                check_fact(facts, SINGLE_TAGS["total_assets"], end, accession=accn)
            except Refusal as refusal:
                failures.append(f"{end}:{refusal.code}")
                continue
            chosen = (end, accn)
            break

        if chosen is None:
            detail = "; ".join(failures[:6]) if failures else "no annual total assets fact"
            refusal = Refusal("no_common_year", detail)
            for slot in SLOTS:
                refuse(issuer, slot, refusal)
                issuer["slots_refused"] += 1
            continue

        year_end, accession = chosen
        issuer["period_end"] = year_end
        issuer["accession"] = accession
        year = int(year_end[:4])
        issuer["period_stratum"] = "<=2020" if year <= 2020 else ("2021-2023" if year <= 2023 else ">=2024")
        produced: dict[str, dict[str, Any]] = {}

        def produce(item: dict[str, Any]) -> None:
            produced[item["slot"]] = item
            items.append(item)

        try:
            tag, value, row = resolve_revenue(facts, year_end, accession=accession)
            produce(
                _item(
                    issuer, "S1", "revenue", year_end,
                    f"What did {issuer['name']} report as revenue for the fiscal year ended {year_end}?",
                    "USD", str(value), tag, accession, [row],
                )
            )
        except Refusal as refusal:
            refuse(issuer, "S1", refusal)

        try:
            value, row = check_fact(facts, SINGLE_TAGS["net_income"], year_end, accession=accession)
            produce(
                _item(
                    issuer, "S2", "net_income", year_end,
                    f"What did {issuer['name']} report as net income for the fiscal year ended {year_end}?",
                    "USD", str(value), SINGLE_TAGS["net_income"], accession, [row],
                )
            )
        except Refusal as refusal:
            refuse(issuer, "S2", refusal)

        try:
            value, row = check_fact(facts, SINGLE_TAGS["total_assets"], year_end, accession=accession)
            produce(
                _item(
                    issuer, "S3", "total_assets", year_end,
                    f"What were {issuer['name']}'s total assets at {year_end}?",
                    "USD", str(value), SINGLE_TAGS["total_assets"], accession, [row],
                )
            )
        except Refusal as refusal:
            refuse(issuer, "S3", refusal)

        chosen_gp = None
        for concept, tag_name, label in (
            ("gross_profit", SINGLE_TAGS["gross_profit"], "gross profit"),
            ("operating_income", SINGLE_TAGS["operating_income"], "operating income"),
        ):
            try:
                value, row = check_fact(facts, tag_name, year_end, accession=accession)
            except Refusal:
                continue
            chosen_gp = (concept, tag_name, label, value, row)
            break

        if chosen_gp:
            concept, tag_name, label, value, row = chosen_gp
            produce(
                _item(
                    issuer, "S4", concept, year_end,
                    f"What did {issuer['name']} report as {label} for the fiscal year ended {year_end}?",
                    "USD", str(value), tag_name, accession, [row],
                )
            )
            revenue_item = produced.get("S1")
            if revenue_item is None:
                refuse(issuer, "S5", Refusal("no_fact", "revenue operand unavailable"))
            else:
                try:
                    revenue_value, revenue_row = check_fact(facts, revenue_item["tag"], year_end, accession=accession)
                except Refusal as refusal:
                    refuse(issuer, "S5", refusal)
                else:
                    if revenue_value == 0:
                        refuse(issuer, "S5", Refusal("zero_denominator", revenue_item["tag"]))
                    elif revenue_value < 0:
                        refuse(issuer, "S5", Refusal("negative_denominator", revenue_item["tag"]))
                    elif value < 0:
                        refuse(issuer, "S5", Refusal("negative_denominator", tag_name))
                    else:
                        margin = Fraction(value * 100, revenue_value)
                        produce(
                            _item(
                                issuer, "S5", f"{concept}_margin", year_end,
                                f"What was {issuer['name']}'s {label} margin, as {label} divided by revenue, for the fiscal year ended {year_end}?",
                                "percent", percent_2dp(margin), tag_name, accession, [row],
                                [_operand(issuer["cik"], row), _operand(issuer["cik"], revenue_row)],
                            )
                        )
        else:
            refusal = Refusal("no_gross_profit_or_operating_income", year_end)
            refuse(issuer, "S4", refusal)
            refuse(issuer, "S5", refusal)

        revenue_item = produced.get("S1")
        if revenue_item is None:
            refuse(issuer, "S6", Refusal("no_fact", "revenue operand unavailable"))
        else:
            tag = revenue_item["tag"]
            try:
                current_value, current_row = check_fact(facts, tag, year_end, accession=accession)
                same_filing = [
                    row for row in facts
                    if row["tag"] == tag and row["accn"] == accession and row["unit"] == "USD"
                    and row["end"] < year_end and not row["instant"]
                ]
                if not same_filing:
                    refuse(issuer, "S6", Refusal("prior_period_unavailable", f"{tag} in {accession}"))
                else:
                    prior_row = max(same_filing, key=lambda row: row["end"])
                    prior_value, prior_row = check_fact(facts, tag, prior_row["end"], accession=accession)
                    gap = duration_days(prior_row["end"], year_end)
                    if not 330 <= gap <= 400:
                        refuse(issuer, "S6", Refusal("prior_period_gap", f"{prior_row['end']}..{year_end} {gap}d"))
                    elif prior_value == 0:
                        refuse(issuer, "S6", Refusal("zero_denominator", prior_row["end"]))
                    elif prior_value < 0:
                        refuse(issuer, "S6", Refusal("negative_denominator", prior_row["end"]))
                    else:
                        change = Fraction((current_value - prior_value) * 100, prior_value)
                        produce(
                            _item(
                                issuer, "S6", "revenue_change", year_end,
                                f"By what percentage did {issuer['name']}'s revenue change from the fiscal year ended {prior_row['end']} to the fiscal year ended {year_end}?",
                                "percent", percent_2dp(change), tag, accession, [current_row],
                                [_operand(issuer["cik"], current_row), _operand(issuer["cik"], prior_row)],
                            )
                        )
            except Refusal as refusal:
                refuse(issuer, "S6", refusal)

        issuer["slots_itemised"] = len(produced)
        issuer["slots_refused"] = 6 - len(produced)

    for item in items:
        operand_tag = item["tag"]
        item["vintage"] = vintage(
            load_facts(root, next(issuer["source"] for issuer in issuers if issuer["cik"] == item["cik"])),
            operand_tag,
            item["period_end"],
        )

    items.sort(key=lambda row: (row["cik"], row["slot"]))
    for index, item in enumerate(items, start=1):
        item["id"] = f"GT-P-{index:04d}"
    refusals.sort(key=lambda row: (row["cik"], row["slot"]))

    class_counts = {name: sum(1 for item in items if item["class"] == name) for name in ("lookup", "ratio", "change")}
    reason_counts: dict[str, int] = {}
    for refusal in refusals:
        reason_counts[refusal["reason"]] = reason_counts.get(refusal["reason"], 0) + 1

    return {
        "schema": SCHEMA,
        "seed": SEED,
        "cutoff": CUTOFF,
        "exclude_used": exclude_used,
        "inputs": inputs,
        "duplicates": duplicates,
        "issuers": issuers,
        "items": items,
        "refusals": refusals,
        "counts": {
            "issuers_discovered": len(issuers),
            "issuers_with_items": sum(1 for issuer in issuers if issuer["slots_itemised"] > 0),
            "issuers_excluded_used": sum(1 for issuer in issuers if issuer["used_before"] and exclude_used),
            "issuers_used_before": sum(1 for issuer in issuers if issuer["used_before"]),
            "items": len(items),
            "refusals": len(refusals),
            "slots_attempted": len(issuers) * len(SLOTS),
            "gold_status": {"provisional": len(items), "certified": 0},
            "class_counts": class_counts,
            "reason_counts": dict(sorted(reason_counts.items())),
            "period_strata": {
                name: sum(1 for issuer in issuers if issuer["period_stratum"] == name)
                for name in ("<=2020", "2021-2023", ">=2024", "none")
            },
            "fiscal_months": sorted({issuer["fiscal_month"] for issuer in issuers}),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--out", default="/tmp/atl-gt-001-pilot.json")
    parser.add_argument("--exclude-used", action="store_true")
    args = parser.parse_args()
    cohort = author(Path(args.root), exclude_used=args.exclude_used)
    data = canonical(cohort)
    Path(args.out).write_bytes(data)
    print(f"items={len(cohort['items'])} refusals={len(cohort['refusals'])}")
    print(f"sha256={sha256_bytes(data)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
