"""ATL-GT-001 cohort authoring rule, frozen.

Builds a cohort from committed SEC snapshots only.  It reads no network
resource, writes no fixture, and produces the same bytes from the same inputs
and seed.

Rule, in order:
  1. discover issuers from committed snapshots, full snapshots win over filtered
     duplicates (`cohort_sources`);
  2. drop issuers used by the answer-semantics development or v1 cohort when
     ``exclude_used`` is true;
  3. rank issuers by sha256(seed|cik), ascending;
  4. choose one fiscal year per issuer: the latest year where revenue, net
     income and total assets all pass the two-accession check;
  5. fill six fixed slots: revenue, net income, total assets, gross profit else
     operating income, one margin, one revenue change;
  6. refuse, never repair, any slot the deriver cannot check.

Usage:
    python cohort_author.py author --out /tmp/pilot.json
    python cohort_author.py verify --cohort /tmp/pilot.json
"""

from __future__ import annotations

import argparse
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

from cohort_rules import (  # noqa: F401  (names are part of this module's API)
    REASONS,
    SCHEMA,
    SEED,
    SINGLE_TAGS,
    SLOT_CLASS,
    SLOTS,
    Refusal,
    canonical,
    check_fact,
    choose_year,
    load_facts,
    percent_2dp,
    resolve_revenue,
    sha256_bytes,
    year_ends,
)
from cohort_sources import discover_issuers, used_issuers


def _item(
    issuer: dict[str, Any],
    slot: str,
    concept: str,
    end: str,
    question: str,
    value: str,
    tag: str,
    accns: list[str],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item = {
        "id": "",
        "cik": issuer["cik"],
        "issuer": issuer["name"],
        "slot": slot,
        "class": SLOT_CLASS[slot],
        "concept": concept,
        "tag": tag,
        "period_end": end,
        "fiscal_year": int(end[:4]),
        "unit": "USD",
        "value": value,
        "accessions": accns,
        "authorities": len(accns),
        "check": "xbrl_multi_accession",
        "printed": "unavailable",
        "question": question,
    }
    if extra:
        item.update(extra)
    return item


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
        issuer["period_stratum"] = "none"
        issuer["slots_itemised"] = 0
        issuer["slots_refused"] = 0
        if exclude_used and issuer["used_before"]:
            for slot in SLOTS:
                refuse(issuer, slot, Refusal("used_issuer", issuer["cik"]))
                issuer["slots_refused"] += 1
            continue

        facts = load_facts(root, issuer["source"])
        try:
            year_end = choose_year(facts)
        except Refusal as refusal:
            for slot in SLOTS:
                refuse(issuer, slot, refusal)
                issuer["slots_refused"] += 1
            continue

        issuer["period_end"] = year_end
        year = int(year_end[:4])
        issuer["period_stratum"] = "<=2020" if year <= 2020 else ("2021-2023" if year <= 2023 else ">=2024")
        produced: dict[str, dict[str, Any]] = {}

        def produce(slot: str, concept: str, question: str, value: str, tag: str, accns: list[str], extra: dict[str, Any] | None = None) -> None:
            item = _item(issuer, slot, concept, year_end, question, value, tag, accns, extra)
            produced[slot] = item
            items.append(item)

        try:
            tag, value, accns = resolve_revenue(facts, year_end)
            produce("S1", "revenue", f"What did {issuer['name']} report as revenue for the fiscal year ended {year_end}?", str(value), tag, accns)
        except Refusal as refusal:
            refuse(issuer, "S1", refusal)

        try:
            value, accns = check_fact(facts, SINGLE_TAGS["net_income"], year_end)
            produce("S2", "net_income", f"What did {issuer['name']} report as net income for the fiscal year ended {year_end}?", str(value), SINGLE_TAGS["net_income"], accns)
        except Refusal as refusal:
            refuse(issuer, "S2", refusal)

        try:
            value, accns = check_fact(facts, SINGLE_TAGS["total_assets"], year_end)
            produce("S3", "total_assets", f"What were {issuer['name']}'s total assets at {year_end}?", str(value), SINGLE_TAGS["total_assets"], accns)
        except Refusal as refusal:
            refuse(issuer, "S3", refusal)

        chosen = None
        for concept, tag_name, label in (
            ("gross_profit", SINGLE_TAGS["gross_profit"], "gross profit"),
            ("operating_income", SINGLE_TAGS["operating_income"], "operating income"),
        ):
            try:
                value, accns = check_fact(facts, tag_name, year_end)
            except Refusal:
                continue
            chosen = (concept, tag_name, label, value, accns)
            break
        if chosen:
            concept, tag_name, label, value, accns = chosen
            produce("S4", concept, f"What did {issuer['name']} report as {label} for the fiscal year ended {year_end}?", str(value), tag_name, accns)
            try:
                revenue, _ = check_fact(facts, produced["S1"]["tag"], year_end)
            except (KeyError, Refusal):
                refuse(issuer, "S5", Refusal("no_fact", "revenue operand unavailable"))
            else:
                margin = Fraction(value * 100, revenue)
                produce(
                    "S5",
                    f"{concept}_margin",
                    f"What was {issuer['name']}'s {label} margin, as {label} divided by revenue, for the fiscal year ended {year_end}?",
                    percent_2dp(margin),
                    tag_name,
                    accns,
                    {
                        "numerator_tag": tag_name,
                        "denominator_tag": produced["S1"]["tag"],
                        "display": percent_2dp(margin),
                    },
                )
        else:
            refusal = Refusal("no_gross_profit_or_operating_income", year_end)
            refuse(issuer, "S4", refusal)
            refuse(issuer, "S5", refusal)

        try:
            revenue_tag = produced["S1"]["tag"]
            prior = max((end for end in year_ends(facts, revenue_tag) if end < year_end), default=None)
            if prior is None:
                raise Refusal("prior_period_unavailable", f"no end before {year_end}")
            prior_value, prior_accns = check_fact(facts, revenue_tag, prior)
            current_value, current_accns = check_fact(facts, revenue_tag, year_end)
            if prior_value == 0:
                raise Refusal("zero_denominator", prior)
            change = Fraction((current_value - prior_value) * 100, prior_value)
            produce(
                "S6",
                "revenue_change",
                f"By what percentage did {issuer['name']}'s revenue change from the fiscal year ended {prior} to the fiscal year ended {year_end}?",
                percent_2dp(change),
                revenue_tag,
                sorted(set(current_accns) | set(prior_accns)),
                {"prior_period_end": prior, "display": percent_2dp(change), "prior_value": str(prior_value)},
            )
        except (KeyError, Refusal) as refusal:
            if isinstance(refusal, KeyError):
                refuse(issuer, "S6", Refusal("no_fact", "revenue operand unavailable"))
            else:
                refuse(issuer, "S6", refusal)

        issuer["slots_itemised"] = len(produced)
        issuer["slots_refused"] = 6 - len(produced)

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
            "class_counts": class_counts,
            "reason_counts": dict(sorted(reason_counts.items())),
            "period_strata": {
                name: sum(1 for issuer in issuers if issuer["period_stratum"] == name)
                for name in ("<=2020", "2021-2023", ">=2024", "none")
            },
            "fiscal_months": sorted({issuer["fiscal_month"] for issuer in issuers}),
        },
    }


def verify(root: Path, cohort: dict[str, Any]) -> dict[str, Any]:
    """Re-derive every item, then compare with any printed authority."""
    by_cik = {issuer["cik"]: issuer for issuer in cohort["issuers"]}
    cache: dict[str, list[dict[str, Any]]] = {}
    disagreements: list[dict[str, str]] = []
    printed_checked = 0
    printed_unavailable = 0
    checked = 0

    for item in cohort["items"]:
        if item["cik"] not in cache:
            cache[item["cik"]] = load_facts(root, by_cik[item["cik"]]["source"])
        facts = cache[item["cik"]]
        try:
            if item["class"] == "lookup":
                derived = str(check_fact(facts, item["tag"], item["period_end"])[0])
            elif item["class"] == "ratio":
                numerator = check_fact(facts, item["numerator_tag"], item["period_end"])[0]
                denominator = check_fact(facts, item["denominator_tag"], item["period_end"])[0]
                derived = percent_2dp(Fraction(numerator * 100, denominator))
            else:
                current = check_fact(facts, item["tag"], item["period_end"])[0]
                prior = check_fact(facts, item["tag"], item["prior_period_end"])[0]
                derived = percent_2dp(Fraction((current - prior) * 100, prior))
        except Refusal as refusal:
            disagreements.append({"id": item["id"], "kind": "rederivation_refused", "detail": refusal.code})
            continue
        checked += 1
        if derived != item["value"]:
            disagreements.append({"id": item["id"], "kind": "value_mismatch", "detail": f"{derived} != {item['value']}"})
        printed = item.get("printed_value")
        if printed is None:
            printed_unavailable += 1
        else:
            printed_checked += 1
            if str(printed) != derived:
                disagreements.append({"id": item["id"], "kind": "gold_inconsistent", "detail": f"printed {printed} != xbrl {derived}"})

    return {
        "items_checked": checked,
        "items_total": len(cohort["items"]),
        "printed_authority_checked": printed_checked,
        "printed_authority_unavailable": printed_unavailable,
        "disagreements": disagreements,
        "disagreement_count": len(disagreements),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("author", "verify"))
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--out", default="/tmp/atl-gt-001-pilot.json")
    parser.add_argument("--cohort", default="/tmp/atl-gt-001-pilot.json")
    parser.add_argument("--exclude-used", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)

    if args.command == "author":
        cohort = author(root, exclude_used=args.exclude_used)
        data = canonical(cohort)
        Path(args.out).write_bytes(data)
        print(f"items={len(cohort['items'])} refusals={len(cohort['refusals'])}")
        print(f"sha256={sha256_bytes(data)}")
        return 0

    result = verify(root, json.loads(Path(args.cohort).read_text()))
    print(json.dumps(result, indent=1, sort_keys=True))
    return 0 if result["disagreement_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
