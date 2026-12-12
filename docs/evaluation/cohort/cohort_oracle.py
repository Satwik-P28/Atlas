"""Independent verifier for an ATL-GT-001 cohort, revision 0.4.

This file deliberately imports nothing from `cohort_author`, `cohort_rules` or
`cohort_sources`.  It re-parses the raw `companyfacts` payload, re-derives every
value with `Decimal`, re-states the six question templates itself and compares.
One defect in the authoring helpers cannot hide in the verifier (GT-B7).  The
only sibling it reads is `cohort_evidence`, which holds the sealed-extract path
and trusts no item assertion either.

Repairs from the GT-R2 review:

  * a fact is identified by its complete identity.  Two records with the same
    value but a different start, instant, unit or taxonomy are ambiguous, not
    interchangeable (GT-R2-B1);
  * a denominator rule and a unit rule are checked independently, and a
    negative numerator is valid (GT-R2-B2);
  * certification needs a sealed, hash-checked filing extract.  A supplied
    `printed_value` string and a supplied `scope: \"consolidated\"` assertion are
    never trusted (GT-R2-B3);
  * question semantics, operand roles, operand periods and complete provenance
    are verified, not assumed (GT-R2-B4);
  * the cutoff is checked at the acceptance time, not only at the filing date
    (GT-R2-B8).

The committed snapshot has no printed cells, no filing extract and no
dimensional context, so every pilot item is reported uncertified with a reason.

Usage:
    python cohort_oracle.py --cohort /tmp/pilot.json [--out /tmp/oracle.json]
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from cohort_evidence import (
    EVIDENCE_SCHEMA,
    MANIFEST_SCHEMA,
    NO_SCOPE_REASONS,
    PROBLEM_KINDS,
    load_manifest,
    verify_evidence,
)

DURATION_MIN, DURATION_MAX = 330, 400
CENT = Decimal("0.01")
DEFAULT_CUTOFF = "2026-12-12"

REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)
INSTANT_TAGS = ("Assets",)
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
SLOT_TAGS = {
    "S1": REVENUE_TAGS,
    "S2": ("NetIncomeLoss",),
    "S3": ("Assets",),
    "S4": ("GrossProfit", "OperatingIncomeLoss"),
    "S5": ("GrossProfit", "OperatingIncomeLoss"),
    "S6": REVENUE_TAGS,
}
SLOT_ROLES = {
    "S5": ("numerator", "denominator"),
    "S6": ("current", "prior"),
}
LABELS = {
    "gross_profit": "gross profit",
    "operating_income": "operating income",
    "gross_profit_margin": "gross profit",
    "operating_income_margin": "operating income",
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


def _parse(path: Path) -> list[dict[str, Any]]:
    doc = json.loads(path.read_text())
    out: list[dict[str, Any]] = []
    for namespace, tags in doc.get("facts", {}).items():
        if namespace not in ("us-gaap", "ifrs-full"):
            continue
        for tag, body in tags.items():
            for unit, rows in body.get("units", {}).items():
                for row in rows:
                    if row.get("form") != "10-K" or row.get("fp") != "FY":
                        continue
                    out.append(
                        {
                            "taxonomy": namespace,
                            "tag": tag,
                            "unit": unit,
                            "start": row.get("start"),
                            "end": row["end"],
                            "instant": "start" not in row,
                            "value": Decimal(str(row["val"])),
                            "accn": row["accn"],
                            "filed": row.get("filed", ""),
                            "acceptance": row.get("acceptanceDateTime", ""),
                        }
                    )
    return out


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _acceptance(row: dict[str, Any]) -> str:
    stamp = str(row.get("acceptance") or "")
    if stamp:
        return stamp[:10]
    return str(row.get("filed") or "")


def _accepted_by(row: dict[str, Any], cutoff: str) -> bool:
    stamp = _acceptance(row)
    if not stamp:
        return False
    return stamp < (date.fromisoformat(cutoff) + timedelta(days=1)).isoformat()


def _percent(numerator: Decimal, denominator: Decimal) -> Decimal:
    """Exact ratio times 100, two decimals, half away from zero."""
    if denominator == 0:
        raise ZeroDivisionError("zero denominator")
    raw = (numerator / denominator) * Decimal(100)
    sign = -1 if raw < 0 else 1
    return (raw.copy_abs().quantize(CENT, rounding=ROUND_HALF_UP) * sign)


def _find(rows: list[dict[str, Any]], tag: str, end: str, accn: str) -> list[dict[str, Any]]:
    return [
        row for row in rows
        if row["tag"] == tag and row["end"] == end and row["accn"] == accn and row["unit"] == "USD"
    ]


def _locate(rows: list[dict[str, Any]], tag: str, end: str, accn: str) -> tuple[Decimal, dict[str, Any]]:
    """One fact by complete identity.  Ambiguity is an error, not a pick."""
    hits = _find(rows, tag, end, accn)
    if not hits:
        raise LookupError(f"no fact {tag} {end} {accn}")
    keys = {
        (row["taxonomy"], row["start"], row["end"], row["instant"], row["unit"]) for row in hits
    }
    if len(keys) > 1:
        raise ValueError(f"ambiguous identity {tag} {end} {accn}: {len(keys)} contexts")
    values = {row["value"] for row in hits}
    if len(values) > 1:
        raise ValueError(f"conflicting values {tag} {end} {accn}")
    row = hits[0]
    if row["instant"] != (tag in INSTANT_TAGS):
        raise ValueError(f"instant/duration mismatch {tag}")
    if not row["instant"]:
        days = _days(row["start"], row["end"])
        if not DURATION_MIN <= days <= DURATION_MAX:
            raise ValueError(f"non-annual duration {days}d")
    return values.pop(), row


def _expected_question(item: dict[str, Any], prior_end: str | None) -> str:
    name = item["issuer"]
    end = item["period_end"]
    slot = item["slot"]
    if slot == "S1":
        return f"What did {name} report as revenue for the fiscal year ended {end}?"
    if slot == "S2":
        return f"What did {name} report as net income for the fiscal year ended {end}?"
    if slot == "S3":
        return f"What were {name}'s total assets at {end}?"
    if slot == "S4":
        label = LABELS.get(item["concept"], item["concept"].replace("_", " "))
        return f"What did {name} report as {label} for the fiscal year ended {end}?"
    if slot == "S5":
        label = LABELS.get(item["concept"], item["concept"].replace("_", " "))
        return f"What was {name}'s {label} margin, as {label} divided by revenue, for the fiscal year ended {end}?"
    if slot == "S6":
        return (
            f"By what percentage did {name}'s revenue change from the fiscal year ended "
            f"{prior_end} to the fiscal year ended {end}?"
        )
    raise ValueError(f"unknown slot {slot!r}")


def _missing(identity: dict[str, Any]) -> list[str]:
    return [
        field for field in IDENTITY_FIELDS
        if field not in identity
        or identity.get(field) in (None, "")
        and not (field == "start" and identity.get("instant") is True)
    ]


def _check_operands(
    rows: list[dict[str, Any]],
    item: dict[str, Any],
    accn: str,
    fail,
) -> None:
    operands = item.get("operands", [])
    roles = [operand.get("role") for operand in operands]
    if roles != list(SLOT_ROLES[item["slot"]]):
        fail(item, "operand_role_mismatch", f"{roles}")
        return
    values: list[Decimal] = []
    periods: list[tuple[str | None, str, bool]] = []
    for operand in operands:
        op_identity = operand.get("identity", {})
        missing = _missing(op_identity)
        if missing:
            fail(item, "incomplete_provenance", "operand " + ",".join(missing))
            return
        if op_identity.get("accession") != accn:
            fail(item, "identity_mismatch", "operand from a different accession")
            return
        if op_identity.get("issuer") != item["cik"]:
            fail(item, "identity_mismatch", "operand issuer differs")
            return
        try:
            op_value, op_row = _locate(rows, op_identity["concept"], op_identity["end"], accn)
        except (LookupError, ValueError) as error:
            fail(item, "missing_fact", str(error))
            return
        if op_value != Decimal(operand["value"]):
            fail(item, "value_mismatch", f"operand {operand['value']} != {op_value}")
        if (op_identity.get("start"), op_identity.get("instant")) != (op_row["start"], op_row["instant"]):
            fail(item, "identity_mismatch", "operand period differs")
        values.append(op_value)
        periods.append((op_row["start"], op_row["end"], op_row["instant"]))
    if len(values) != 2:
        return
    current, denominator = values
    if item["slot"] == "S5":
        if periods[0][1] != item["period_end"] or periods[1][1] != item["period_end"]:
            fail(item, "period_mismatch", "ratio operands are not in the item period")
        if periods[0][0] != item["period_start"] or periods[1][0] != item["period_start"]:
            fail(item, "period_mismatch", "ratio operands have a different start")
        if operands[0]["identity"]["concept"] != item["tag"]:
            fail(item, "operand_role_mismatch", "numerator concept differs from item tag")
        if operands[1]["identity"]["concept"] not in REVENUE_TAGS:
            fail(item, "operand_role_mismatch", "denominator is not a revenue concept")
    else:
        if periods[0][1] != item["period_end"]:
            fail(item, "period_mismatch", "current operand is not the item period")
        gap = _days(periods[1][1], periods[0][1])
        if not DURATION_MIN <= gap <= DURATION_MAX:
            fail(item, "period_mismatch", f"prior gap {gap}d")
        if operands[1]["identity"]["concept"] != item["tag"]:
            fail(item, "operand_role_mismatch", "prior concept differs from item tag")
    if denominator == 0:
        fail(item, "zero_denominator", "zero denominator")
    elif denominator < 0:
        fail(item, "negative_denominator", "negative denominator")
    else:
        try:
            expected = _percent(current, denominator) if item["slot"] == "S5" else _percent(current - denominator, denominator)
        except (ZeroDivisionError, InvalidOperation) as error:
            fail(item, "arithmetic_mismatch", str(error))
        else:
            if Decimal(str(item["value"])) != expected:
                fail(item, "arithmetic_mismatch", f"{item['value']} != {expected}")


def verify(
    root: Path,
    cohort: dict[str, Any],
    *,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    sources = {issuer["cik"]: root / issuer["source"] for issuer in cohort["issuers"]}
    cutoff = cohort.get("cutoff", DEFAULT_CUTOFF)
    cache: dict[str, list[dict[str, Any]]] = {}
    problems: list[dict[str, str]] = []
    certified = 0
    uncertified: dict[str, int] = {}
    manifest, manifest_state = load_manifest(root, cohort, manifest_path)

    def fail(item: dict[str, Any], kind: str, detail: str) -> None:
        problems.append({"id": item.get("id", "?"), "kind": kind, "detail": detail})

    def uncertified_for(reason: str) -> None:
        uncertified[reason] = uncertified.get(reason, 0) + 1

    for item in cohort["items"]:
        cik = item["cik"]
        before = len(problems)
        if cik not in cache:
            cache[cik] = _parse(sources[cik])
        rows = cache[cik]
        accn = item["accession"]

        if item.get("class") != SLOT_CLASS.get(item["slot"]):
            fail(item, "slot_class_mismatch", f"{item['slot']} {item.get('class')}")
        if item.get("concept") not in SLOT_CONCEPTS.get(item["slot"], ()):
            fail(item, "slot_concept_mismatch", f"{item['slot']} {item.get('concept')}")
        if item.get("tag") not in SLOT_TAGS.get(item["slot"], ()):
            fail(item, "slot_tag_mismatch", f"{item['slot']} {item.get('tag')}")
        expected_unit = "USD" if item.get("class") == "lookup" else "percent"
        if item.get("unit") != expected_unit:
            fail(item, "unit_mismatch", f"{item.get('unit')} != {expected_unit}")

        try:
            value, row = _locate(rows, item["tag"], item["period_end"], accn)
        except (LookupError, ValueError) as error:
            fail(item, "missing_fact", str(error))
            uncertified_for("missing_fact")
            continue

        if not _accepted_by(row, cutoff):
            fail(item, "accession_after_cutoff", f"{accn} accepted {_acceptance(row) or 'unknown'}")
        if (row["start"], row["end"], row["instant"]) != (
            item.get("period_start"), item.get("period_end"), item.get("instant")
        ):
            fail(item, "identity_mismatch", f"{row['start']}..{row['end']} instant={row['instant']}")

        identity = item.get("identity", {})
        missing = _missing(identity)
        if missing:
            fail(item, "incomplete_provenance", ",".join(missing))
        else:
            if identity.get("accession") != accn:
                fail(item, "identity_mismatch", "identity accession differs")
            if identity.get("concept") != item["tag"]:
                fail(item, "identity_mismatch", "identity concept differs from tag")
            if identity.get("issuer") != cik:
                fail(item, "identity_mismatch", "identity issuer differs")
            if identity.get("taxonomy") != row["taxonomy"] or identity.get("unit") != row["unit"]:
                fail(item, "identity_mismatch", "identity taxonomy or unit differs")
            if identity.get("start") != row["start"] or identity.get("instant") != row["instant"]:
                fail(item, "identity_mismatch", "identity period or instant differs")

        if item.get("class") == "lookup":
            if Decimal(str(item["value"])) != value:
                fail(item, "value_mismatch", f"{item['value']} != {value}")
        else:
            _check_operands(rows, item, accn, fail)

        prior_end = None
        if item["slot"] == "S6" and item.get("operands") and len(item["operands"]) == 2:
            prior_end = str(item["operands"][1].get("identity", {}).get("end") or "")
        try:
            expected_question = _expected_question(item, prior_end)
        except ValueError as error:
            fail(item, "question_mismatch", str(error))
        else:
            if item.get("question") != expected_question:
                fail(item, "question_mismatch", "question does not match the slot template")

        certified_here, evidence_reason = verify_evidence(root, item, manifest, value)
        if not certified_here:
            uncertified_for(evidence_reason)
            if evidence_reason in PROBLEM_KINDS:
                fail(item, evidence_reason, "sealed evidence did not verify")
            if evidence_reason in NO_SCOPE_REASONS:
                uncertified_for("scope_unverified")
        if certified_here and len(problems) == before:
            certified += 1

    return {
        "items_total": len(cohort["items"]),
        "certified": certified,
        "uncertified_by_reason": dict(sorted(uncertified.items())),
        "problem_count": len(problems),
        "problems": problems,
        "evidence_manifest": manifest_state,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--cohort", default="/tmp/atl-gt-001-pilot.json")
    parser.add_argument("--manifest", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    cohort = json.loads(Path(args.cohort).read_text())
    result = verify(Path(args.root), cohort, manifest_path=args.manifest or None)
    payload = json.dumps(result, indent=1, sort_keys=True)
    if args.out:
        Path(args.out).write_text(payload + "\n")
    print(payload)
    return 0 if result["problem_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
