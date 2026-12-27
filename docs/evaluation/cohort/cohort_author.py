"""ATL-GT-001 cohort authoring rule, revision 0.6.

GT-R4 repairs: year selection enforces the twelve-month period rule through
`period_eligible`, the prospective planner supplies recruitment when the ticker
universe exists, acceptance requires the exact six unique slots, and every
refusal from a rejected member is kept.  Recruitment separates candidate
allocation, provisional authoring and certified eligibility: six provisional
items are never six certified slots, and no certified slot can exist while
certification is disabled (GT-R3-B6).

Earlier repairs from the GT-R2 review:

  * the answer is bound to one frozen 10-K accession accepted before the
    cutoff, and every operand carries the complete fact identity;
  * a margin may have a negative numerator.  Only the denominator carries the
    sign rule, and the unit rule is enforced independently (GT-R2-B2);
  * every operand states its role: numerator or denominator for a ratio,
    current or prior for a change (GT-R2-B4);
  * recruitment uses three disjoint pools from one ranking, a complete
    exclusion map and a finite reserve, so replacement is bounded and recorded
    (GT-R2-B7).

No item is gold.  `companyfacts` carries no dimension member, so scope is
`unverified` and every item is `provisional` until the filing instance is
read.  No item carries a printed cell in this snapshot; `evidence` stays null
and the oracle certifies nothing.

Usage:
    python cohort_author.py --out /tmp/pilot.json [--exclude-used]
    python cohort_author.py --recruit --out /tmp/recruited.json
"""

from __future__ import annotations

import argparse
import json
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

from cohort_rules import (
    CUTOFF,
    SCHEMA,
    SEED,
    SINGLE_TAGS,
    SLOT_CLASS,
    SLOT_CONCEPTS,
    SLOTS,
    Refusal,
    SourceError,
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
from cohort_sources import (
    MAX_REPLACEMENT_ATTEMPTS,
    MAX_REPLACEMENTS_PER_ISSUER,
    POOL_ORDER,
    period_eligible,
    plan_issuers,
    prospective_plan,
)

SLOT_COUNT = len(SLOTS)


def _complete_slots(items: list[dict[str, Any]]) -> bool:
    """True only for the exact six unique frozen slots (GT-R4-B4)."""
    return len(items) == SLOT_COUNT and {item.get("slot") for item in items} == set(SLOTS)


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
        "pool": issuer.get("pool", "reserve"),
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
        "evidence": None,
        "printed": "unavailable",
        "question": question,
    }
    if operands:
        item["operands"] = operands
    return item


def _operand(cik: str, row: dict[str, Any], role: str) -> dict[str, Any]:
    return {
        "role": role,
        "identity": _identity(cik, row),
        "value": str(row["val"]),
    }


def itemise_issuer(root: Path, issuer: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fill the six frozen slots for one issuer.

    Sets the period fields on the issuer.  Returns items and refusals.  An
    unreadable or structurally invalid payload returns no items and refuses
    every slot once with `source_unreadable`.
    """
    items: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []
    issuer["period_end"] = None
    issuer["accession"] = None
    issuer["period_stratum"] = "none"
    issuer["slots_itemised"] = 0
    issuer["slots_refused"] = 0

    def refuse(slot: str, refusal: Refusal) -> None:
        refusals.append(
            {
                "cik": issuer["cik"],
                "pool": issuer.get("pool", "reserve"),
                "slot": slot,
                "class": SLOT_CLASS[slot],
                "reason": refusal.code,
                "detail": refusal.detail,
            }
        )

    def refuse_all(refusal: Refusal) -> None:
        for slot in SLOTS:
            refuse(slot, refusal)
        issuer["slots_refused"] = SLOT_COUNT

    try:
        facts = load_facts(root, issuer["source"])
    except (OSError, ValueError, KeyError, SourceError) as error:
        refuse_all(Refusal("source_unreadable", f"{issuer['source']}: {error}"))
        return items, refusals
    filed = filings(facts)
    if not facts or not filed:
        refuse_all(Refusal("no_facts", issuer["source"]))
        return items, refusals

    failures: list[str] = []
    chosen: tuple[str, str] | None = None
    for end in year_ends(facts, SINGLE_TAGS["total_assets"]):
        accn = common_accession(facts, SINGLE_TAGS["total_assets"], end, filed)
        if accn is None:
            failures.append(f"{end}:no_common_accession")
            continue
        try:
            revenue_tag, _, _ = resolve_revenue(facts, end, accession=accn)
            check_fact(facts, SINGLE_TAGS["net_income"], end, accession=accn)
            check_fact(facts, SINGLE_TAGS["total_assets"], end, accession=accn)
            prior_available = any(
                row["tag"] == revenue_tag and row["accn"] == accn and row["unit"] == "USD"
                and not row["instant"] and row["end"] < end
                for row in facts
            )
            if not period_eligible(end, CUTOFF, has_prior_year=prior_available):
                raise Refusal("period_not_eligible", f"{end} is inside twelve months of {CUTOFF} or has no prior year")
        except Refusal as refusal:
            failures.append(f"{end}:{refusal.code}")
            continue
        chosen = (end, accn)
        break

    if chosen is None:
        detail = "; ".join(failures[:6]) if failures else "no annual total assets fact"
        refuse_all(Refusal("no_common_year", detail))
        return items, refusals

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
        refuse("S1", refusal)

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
        refuse("S2", refusal)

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
        refuse("S3", refusal)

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
            refuse("S5", Refusal("no_fact", "revenue operand unavailable"))
        else:
            try:
                revenue_value, revenue_row = check_fact(facts, revenue_item["tag"], year_end, accession=accession)
            except Refusal as refusal:
                refuse("S5", refusal)
            else:
                if revenue_value == 0:
                    refuse("S5", Refusal("zero_denominator", revenue_item["tag"]))
                elif revenue_value < 0:
                    refuse("S5", Refusal("negative_denominator", revenue_item["tag"]))
                else:
                    # A negative numerator is valid: a gross or operating loss
                    # gives a negative margin.  Only the denominator is gated.
                    margin = Fraction(value * 100, revenue_value)
                    produce(
                        _item(
                            issuer, "S5", f"{concept}_margin", year_end,
                            f"What was {issuer['name']}'s {label} margin, as {label} divided by revenue, for the fiscal year ended {year_end}?",
                            "percent", percent_2dp(margin), tag_name, accession, [row],
                            [
                                _operand(issuer["cik"], row, "numerator"),
                                _operand(issuer["cik"], revenue_row, "denominator"),
                            ],
                        )
                    )
    else:
        refusal = Refusal("no_gross_profit_or_operating_income", year_end)
        refuse("S4", refusal)
        refuse("S5", refusal)

    revenue_item = produced.get("S1")
    if revenue_item is None:
        refuse("S6", Refusal("no_fact", "revenue operand unavailable"))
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
                refuse("S6", Refusal("prior_period_unavailable", f"{tag} in {accession}"))
            else:
                prior_row = max(same_filing, key=lambda row: row["end"])
                prior_value, prior_row = check_fact(facts, tag, prior_row["end"], accession=accession)
                gap = duration_days(prior_row["end"], year_end)
                if not 330 <= gap <= 400:
                    refuse("S6", Refusal("prior_period_gap", f"{prior_row['end']}..{year_end} {gap}d"))
                elif prior_value == 0:
                    refuse("S6", Refusal("zero_denominator", prior_row["end"]))
                elif prior_value < 0:
                    refuse("S6", Refusal("negative_denominator", prior_row["end"]))
                else:
                    change = Fraction((current_value - prior_value) * 100, prior_value)
                    produce(
                        _item(
                            issuer, "S6", "revenue_change", year_end,
                            f"By what percentage did {issuer['name']}'s revenue change from the fiscal year ended {prior_row['end']} to the fiscal year ended {year_end}?",
                            "percent", percent_2dp(change), tag, accession, [current_row],
                            [
                                _operand(issuer["cik"], current_row, "current"),
                                _operand(issuer["cik"], prior_row, "prior"),
                            ],
                        )
                    )
        except Refusal as refusal:
            refuse("S6", refusal)

    issuer["slots_itemised"] = len(produced)
    issuer["slots_refused"] = SLOT_COUNT - len(produced)
    return items, refusals


def _attach_vintage(root: Path, items: list[dict[str, Any]], by_cik: dict[str, dict[str, Any]]) -> None:
    cache: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        cik = item["cik"]
        if cik not in cache:
            cache[cik] = load_facts(root, by_cik[cik]["source"])
        item["vintage"] = vintage(
            cache[cik],
            item["tag"],
            item["period_end"],
            taxonomy=item["identity"]["taxonomy"],
            start=item["period_start"],
            instant=item["instant"],
        )


def _finalise(
    items: list[dict[str, Any]],
    refusals: list[dict[str, Any]],
    issuers: list[dict[str, Any]],
    plan: dict[str, Any],
) -> dict[str, Any]:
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
        "inputs": plan.get("inputs", {}),
        "duplicates": plan.get("duplicates", []),
        "issuers": issuers,
        "items": items,
        "refusals": refusals,
        "pools": plan["pools"],
        "reserve": plan["reserve"],
        "exclusions": plan["exclusions"],
        "counts": {
            "issuers_discovered": len(issuers),
            "issuers_with_items": sum(1 for issuer in issuers if issuer["slots_itemised"] > 0),
            "issuers_excluded_used": sum(1 for issuer in issuers if issuer["used_before"] and issuer["pool"] == "excluded"),
            "issuers_used_before": sum(1 for issuer in issuers if issuer["used_before"]),
            "items": len(items),
            "refusals": len(refusals),
            "slots_attempted": len(issuers) * SLOT_COUNT,
            "gold_status": {"provisional": len(items), "certified": 0},
            "class_counts": class_counts,
            "reason_counts": dict(sorted(reason_counts.items())),
            "period_strata": {
                name: sum(1 for issuer in issuers if issuer["period_stratum"] == name)
                for name in ("<=2020", "2021-2023", ">=2024", "none")
            },
            "fiscal_months": sorted({issuer["fiscal_month"] for issuer in issuers}),
            "pools": plan.get("counts", {}),
            "plan_source": plan.get("plan_source", "snapshot"),
        },
    }


def author(root: Path, *, exclude_used: bool) -> dict[str, Any]:
    """Itemise every discovered issuer.  The pilot and audit path."""
    plan = plan_issuers(root)
    issuers = plan["issuers"]
    items: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []

    used = {row["cik"] for row in issuers if row["used_before"]}
    for issuer in issuers:
        if exclude_used and issuer["cik"] in used:
            for slot in SLOTS:
                refusals.append(
                    {
                        "cik": issuer["cik"],
                        "pool": issuer["pool"],
                        "slot": slot,
                        "class": SLOT_CLASS[slot],
                        "reason": "used_issuer",
                        "detail": issuer["cik"],
                    }
                )
            issuer["slots_refused"] = SLOT_COUNT
            continue
        issuer_items, issuer_refusals = itemise_issuer(root, issuer)
        items.extend(issuer_items)
        refusals.extend(issuer_refusals)

    _attach_vintage(root, items, {issuer["cik"]: issuer for issuer in issuers})
    return _finalise(items, refusals, issuers, plan)


def fill_pool(
    members: list[dict[str, Any]],
    itemise: Callable[[dict[str, Any]], tuple[list[dict[str, Any]], list[dict[str, Any]]]],
    reserve: list[dict[str, Any]],
    *,
    attempts: int = MAX_REPLACEMENT_ATTEMPTS,
) -> dict[str, Any]:
    """Fill one split from ranked members, with a finite, recorded reserve.

    An issuer that cannot fill six slots is removed whole.  Its replacement
    comes from the front of the shared reserve in rank order.  At most three
    reserve issuers are tried per removed member, whatever the caller asks for,
    so replacement is bounded by the rule and not by a parameter (GT-R3-B6).
    A refused candidate's refusals are kept, not dropped.
    """
    attempts = max(1, min(int(attempts), MAX_REPLACEMENT_ATTEMPTS))
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    replacements: list[dict[str, Any]] = []
    exhausted: list[dict[str, Any]] = []
    kept_refusals: list[dict[str, Any]] = []
    consumed = 0

    for member in members:
        items, refusals = itemise(member)
        if _complete_slots(items):
            accepted.append({"issuer": member, "items": items, "refusals": refusals, "replaces": None})
            continue
        rejected.append(
            {
                "cik": member["cik"],
                "pool": member.get("pool"),
                "slots_filled": len(items),
                "reason": "incomplete_slots",
            }
        )
        kept_refusals.extend(refusals)
        placed = False
        for _ in range(attempts):
            if not reserve:
                break
            candidate = reserve.pop(0)
            consumed += 1
            candidate["pool"] = member.get("pool", "reserve")
            candidate["replaces"] = member["cik"]
            candidate_items, candidate_refusal_rows = itemise(candidate)
            kept_refusals.extend(candidate_refusal_rows)
            if _complete_slots(candidate_items):
                accepted.append(
                    {
                        "issuer": candidate,
                        "items": candidate_items,
                        "refusals": candidate_refusal_rows,
                        "replaces": member["cik"],
                    }
                )
                replacements.append({"cik": candidate["cik"], "replaces": member["cik"], "pool": candidate["pool"]})
                placed = True
                break
            rejected.append(
                {
                    "cik": candidate["cik"],
                    "pool": candidate.get("pool"),
                    "slots_filled": len(candidate_items),
                    "reason": "incomplete_slots",
                }
            )
        if not placed:
            exhausted.append({"cik": member["cik"], "pool": member.get("pool")})

    return {
        "accepted": accepted,
        "rejected": rejected,
        "replacements": replacements,
        "exhausted": exhausted,
        "reserve_consumed": consumed,
        "candidate_refusals": kept_refusals,
        "reconciliation": {
            "members": len(members),
            "accepted": len(accepted),
            "replaced": sum(1 for entry in accepted if entry["replaces"] is not None),
            "rejected": len(rejected),
            "exhausted": len(exhausted),
            "reserve_consumed": consumed,
            "final_membership": sorted(
                entry["issuer"]["cik"] for entry in accepted
            ),
            "attempts_allowed": attempts,
        },
        "certified_slots": 0,
    }


def recruit(root: Path, *, plan: dict[str, Any] | None = None) -> dict[str, Any]:
    """Author the three splits only, with bounded replacement from the reserve.

    When `company_tickers.json` exists, the prospective planner supplies the
    candidates; otherwise the committed snapshot does, and that source is
    recorded in `plan_source`.  A prospective member has no local payload, so
    it is refused with `no_facts` and the shortfall is reported, not hidden
    (GT-R4-B4).

    Acceptance here is provisional authoring.  An issuer that yields the exact
    six unique slots holds six provisional slots, not six certified slots, and
    no certified slot can exist while certification is disabled (GT-R3-B6).
    """
    if plan is None:
        if (root / "company_tickers.json").exists():
            plan = prospective_plan(root)
            plan["plan_source"] = "prospective"
        else:
            plan = plan_issuers(root)
            plan["plan_source"] = "snapshot"
    issuers = plan["issuers"]
    for issuer in issuers:
        issuer.setdefault("used_before", False)
        issuer.setdefault("fiscal_month", 0)
        issuer.setdefault("period_stratum", "none")
        issuer.setdefault("period_end", None)
        issuer.setdefault("accession", None)
        issuer.setdefault("slots_itemised", 0)
        issuer.setdefault("slots_refused", 0)
    reserve = [issuer for issuer in issuers if issuer["pool"] == "reserve"]
    items: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []
    report: dict[str, Any] = {}

    def itemise(issuer: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return itemise_issuer(root, issuer)

    for name in POOL_ORDER:
        members = [issuer for issuer in issuers if issuer["pool"] == name]
        result = fill_pool(members, itemise, reserve)
        for entry in result["accepted"]:
            if entry["replaces"] is not None:
                entry["issuer"]["pool"] = name
                for item in entry["items"]:
                    item["pool"] = name
            items.extend(entry["items"])
            refusals.extend(entry["refusals"])
        refusals.extend(result["candidate_refusals"])
        report[name] = {
            "members": len(members),
            "accepted": len(result["accepted"]),
            "rejected": result["rejected"],
            "replacements": result["replacements"],
            "exhausted": result["exhausted"],
            "items": sum(len(entry["items"]) for entry in result["accepted"]),
            "certified_slots": 0,
            "provisional_slots": sum(len(entry["items"]) for entry in result["accepted"]),
            "reconciliation": result["reconciliation"],
        }

    _attach_vintage(root, items, {issuer["cik"]: issuer for issuer in issuers})
    cohort = _finalise(items, refusals, issuers, plan)
    cohort["recruit"] = report
    cohort["counts"]["recruit"] = {
        name: {"members": report[name]["members"], "items": report[name]["items"]} for name in POOL_ORDER
    }
    cohort["counts"]["certification"] = {
        "status": "disabled",
        "certified_slots": 0,
        "provisional_slots": len(items),
        "note": "six provisional items are not six certified slots",
    }
    cohort["reconciliation"] = {
        name: report[name]["reconciliation"] for name in POOL_ORDER
    }
    cohort["plan_source"] = plan.get("plan_source", "snapshot")
    return cohort


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--out", default="/tmp/atl-gt-001-pilot.json")
    parser.add_argument("--exclude-used", action="store_true")
    parser.add_argument("--recruit", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    cohort = recruit(root) if args.recruit else author(root, exclude_used=args.exclude_used)
    data = canonical(cohort)
    Path(args.out).write_bytes(data)
    print(f"items={len(cohort['items'])} refusals={len(cohort['refusals'])}")
    print(f"sha256={sha256_bytes(data)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
