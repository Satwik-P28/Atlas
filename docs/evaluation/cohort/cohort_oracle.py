"""Independent verifier for an ATL-GT-001 cohort, revision 0.5.

This file imports nothing from the authoring modules.  It re-parses the raw
`companyfacts` payload, re-derives every value with `Decimal`, re-states the
six question templates itself, and re-computes the accession the frozen rule
would choose.  The only sibling it reads is `cohort_evidence`, which now
verifies extract consistency and never certifies.

Repairs from the GT-R3 review:

  * a record with an incompatible unit is a failure, not a filter, so the
    oracle cannot ignore a record that the authoring rule would reject
    (GT-R3-B1);
  * all identity fields that the source can establish are compared: issuer
    CIK from the payload, taxonomy, concept, accession, start, end, instant and
    unit.  Verified scope cannot be established from `companyfacts`, so the
    item's scope must stay `unverified`; a verified-scope claim is a problem
    (GT-R3-B1);
  * the question is rebuilt from the payload's own entity name, so the name is
    source-bound (GT-R3-B1);
  * the concept and the tag are paired explicitly.  A gross-profit question
    backed by an operating-income tag is a problem, and so is the mirror case
    for margins (GT-R3-B3);
  * the selected accession must be the one the frozen rule would choose, by
    full acceptance timestamp and then accession (GT-R3-B7);
  * CERTIFICATION IS DISABLED.  The result reports extract consistency, never
    certified gold.  See `cohort_evidence.CERTIFICATION_REQUIREMENTS`
    (GT-R3-B2).

Usage:
    python cohort_oracle.py --cohort /tmp/pilot.json [--out /tmp/oracle.json]
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date
from pathlib import Path
from typing import Any

from cohort_evidence import (
    CERTIFICATION_ENABLED,
    CERTIFICATION_REQUIREMENTS,
    EVIDENCE_SCHEMA,
    MANIFEST_SCHEMA,
    NO_EXTRACT_REASONS,
    INCONSISTENT_KINDS,
    extract_consistency,
    load_manifest,
)

DURATION_MIN, DURATION_MAX = 330, 400
CENT = Decimal("0.01")
CUTOFF_UTC = "2026-12-12T00:00:00Z"
UNAVAILABLE_SCOPE = ("unverified", "not_in_companyfacts")

REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)
INSTANT_TAGS = ("Assets",)
SLOT_CLASS = {"S1": "lookup", "S2": "lookup", "S3": "lookup", "S4": "lookup", "S5": "ratio", "S6": "change"}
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
SLOT_ROLES = {"S5": ("numerator", "denominator"), "S6": ("current", "prior")}
LABELS = {
    "gross_profit": "gross profit",
    "operating_income": "operating income",
    "gross_profit_margin": "gross profit",
    "operating_income_margin": "operating income",
}
IDENTITY_FIELDS = (
    "issuer", "taxonomy", "concept", "accession", "start", "end", "instant", "unit", "scope", "dimensions",
)


class SourceError(Exception):
    """The source document is missing, unreadable or not a companyfacts payload."""


def _stamp(row: dict[str, Any]) -> str:
    stamp = str(row.get("acceptance") or "").strip()
    if stamp:
        return stamp if len(stamp) > 10 else f"{stamp}T00:00:00Z"
    filed = str(row.get("filed") or "").strip()
    return f"{filed}T00:00:00Z" if len(filed) == 10 else filed


def _parse(path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    """Return (payload CIK, entity name, rows).  A bad source is an error."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise SourceError(f"unreadable source {path.name}: {error}") from error
    if not isinstance(doc, dict) or "facts" not in doc or "cik" not in doc:
        raise SourceError(f"not a companyfacts payload: {path.name}")
    cik = str(doc["cik"]).zfill(10)
    name = str(doc.get("entityName") or doc.get("name") or "")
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
                            "value": Decimal(str(row["val"])),
                            "accn": row["accn"],
                            "stamp": _stamp(row),
                        }
                    )
    return cik, name, rows


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _percent(numerator: Decimal, denominator: Decimal) -> Decimal:
    if denominator == 0:
        raise ZeroDivisionError("zero denominator")
    raw = (numerator / denominator) * Decimal(100)
    sign = -1 if raw < 0 else 1
    return (raw.copy_abs().quantize(CENT, rounding=ROUND_HALF_UP) * sign)


def _rows_for(rows: list[dict[str, Any]], tag: str, end: str, accn: str) -> list[dict[str, Any]]:
    return [row for row in rows if row["tag"] == tag and row["end"] == end and row["accn"] == accn]


def _locate(rows: list[dict[str, Any]], tag: str, end: str, accn: str) -> tuple[Decimal, dict[str, Any]]:
    """One fact by complete identity.  An incompatible unit is a failure."""
    hits = _rows_for(rows, tag, end, accn)
    if not hits:
        raise LookupError(f"no fact {tag} {end} {accn}")
    units = {row["unit"] for row in hits}
    if units != {"USD"}:
        raise ValueError(f"incompatible unit {tag} {end} {accn}: {sorted(units)}")
    keys = {(row["taxonomy"], row["start"], row["end"], row["instant"], row["unit"]) for row in hits}
    if len(keys) > 1:
        raise ValueError(f"ambiguous context {tag} {end} {accn}: {len(keys)} contexts")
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


def _chosen_accession(rows: list[dict[str, Any]], end: str) -> str | None:
    """The accession the frozen rule chooses: latest stamp, then accession."""
    stamps: dict[str, str] = {}
    for row in rows:
        if row["tag"] != "Assets" or row["end"] != end or row["unit"] != "USD":
            continue
        if not row["stamp"] or row["stamp"] >= CUTOFF_UTC:
            continue
        stamps[row["accn"]] = max(row["stamp"], stamps.get(row["accn"], ""))
    if not stamps:
        return None
    return max(stamps, key=lambda accn: (stamps[accn], accn))


def _expected_question(item: dict[str, Any], name: str, prior_end: str | None) -> str:
    end = item["period_end"]
    slot = item["slot"]
    if slot == "S1":
        return f"What did {name} report as revenue for the fiscal year ended {end}?"
    if slot == "S2":
        return f"What did {name} report as net income for the fiscal year ended {end}?"
    if slot == "S3":
        return f"What were {name}'s total assets at {end}?"
    if slot in ("S4", "S5"):
        label = LABELS.get(item["concept"], item["concept"].replace("_", " "))
        if slot == "S4":
            return f"What did {name} report as {label} for the fiscal year ended {end}?"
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


def _check_operands(rows: list[dict[str, Any]], item: dict[str, Any], accn: str, fail) -> None:
    operands = item.get("operands", [])
    if [operand.get("role") for operand in operands] != list(SLOT_ROLES[item["slot"]]):
        fail(item, "operand_role_mismatch", f"{[operand.get('role') for operand in operands]}")
        return
    values: list[Decimal] = []
    periods: list[tuple[str | None, str, bool]] = []
    for operand in operands:
        identity = operand.get("identity", {})
        missing = _missing(identity)
        if missing:
            fail(item, "incomplete_provenance", "operand " + ",".join(missing))
            return
        if identity.get("accession") != accn or identity.get("issuer") != item["cik"]:
            fail(item, "identity_mismatch", "operand accession or issuer differs")
            return
        try:
            value, row = _locate(rows, identity["concept"], identity["end"], accn)
        except (LookupError, ValueError) as error:
            fail(item, "missing_fact", str(error))
            return
        if value != Decimal(operand["value"]):
            fail(item, "value_mismatch", f"operand {operand['value']} != {value}")
        if (identity.get("start"), identity.get("instant"), identity.get("end")) != (row["start"], row["instant"], row["end"]):
            fail(item, "identity_mismatch", "operand period differs")
        if identity.get("taxonomy") != row["taxonomy"] or identity.get("unit") != row["unit"]:
            fail(item, "identity_mismatch", "operand taxonomy or unit differs")
        values.append(value)
        periods.append((row["start"], row["end"], row["instant"]))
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
        if not DURATION_MIN <= _days(periods[1][1], periods[0][1]) <= DURATION_MAX:
            fail(item, "period_mismatch", f"prior gap {_days(periods[1][1], periods[0][1])}d")
        if operands[0]["identity"]["concept"] != item["tag"]:
            fail(item, "operand_role_mismatch", "current operand concept differs from item tag")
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
    cache: dict[str, tuple[str, str, list[dict[str, Any]]]] = {}
    problems: list[dict[str, str]] = []
    consistency: dict[str, int] = {}
    consistent = 0
    operand_evidence_missing = 0
    manifest, manifest_state = load_manifest(root, cohort, manifest_path)

    def fail(item: dict[str, Any], kind: str, detail: str) -> None:
        problems.append({"id": item.get("id", "?"), "kind": kind, "detail": detail})

    for item in cohort["items"]:
        cik = item["cik"]
        accn = item["accession"]
        before = len(problems)

        if cik not in cache:
            try:
                cache[cik] = _parse(sources[cik])
            except SourceError as error:
                fail(item, "source_unreadable", str(error))
                consistency["source_unreadable"] = consistency.get("source_unreadable", 0) + 1
                continue
        payload_cik, payload_name, rows = cache[cik]
        if payload_cik != cik:
            fail(item, "source_issuer_mismatch", f"{payload_cik} != {cik}")

        expected_tag = CONCEPT_TAGS.get((item["slot"], item.get("concept")), ())
        if item.get("class") != SLOT_CLASS.get(item["slot"]):
            fail(item, "slot_class_mismatch", f"{item['slot']} {item.get('class')}")
        if not expected_tag:
            fail(item, "concept_mismatch", f"{item['slot']} {item.get('concept')}")
        elif item.get("tag") not in expected_tag:
            fail(item, "concept_tag_mismatch", f"{item.get('concept')} with {item.get('tag')}")
        expected_unit = "USD" if item.get("class") == "lookup" else "percent"
        if item.get("unit") != expected_unit:
            fail(item, "unit_mismatch", f"{item.get('unit')} != {expected_unit}")

        try:
            value, row = _locate(rows, item["tag"], item["period_end"], accn)
        except (LookupError, ValueError) as error:
            fail(item, "missing_fact", str(error))
            continue

        if not row["stamp"] or row["stamp"] >= CUTOFF_UTC:
            fail(item, "accession_after_cutoff", f"{accn} accepted {row['stamp'] or 'unknown'}")
        if _chosen_accession(rows, item["period_end"]) != accn:
            fail(item, "accession_not_chosen", f"{accn} is not the latest accepted accession")

        identity = item.get("identity", {})
        missing = _missing(identity)
        if missing:
            fail(item, "incomplete_provenance", ",".join(missing))
        else:
            expected = {
                "issuer": payload_cik,
                "taxonomy": row["taxonomy"],
                "concept": item["tag"],
                "accession": accn,
                "start": row["start"],
                "end": row["end"],
                "instant": row["instant"],
                "unit": row["unit"],
            }
            for field, wanted in expected.items():
                if identity.get(field) != wanted:
                    fail(item, "identity_mismatch", f"identity {field}: {identity.get(field)!r} != {wanted!r}")
            if (identity.get("scope"), identity.get("dimensions")) != UNAVAILABLE_SCOPE:
                fail(item, "scope_claim_not_supported", "scope cannot be verified from the payload")
        if (item.get("scope"), item.get("dimensions")) != UNAVAILABLE_SCOPE:
            fail(item, "scope_claim_not_supported", "item claims a verified scope")

        if item.get("class") == "lookup":
            if Decimal(str(item["value"])) != value:
                fail(item, "value_mismatch", f"{item['value']} != {value}")
        else:
            _check_operands(rows, item, accn, fail)
            evidence = [bool(operand.get("evidence")) for operand in item.get("operands", [])]
            if not all(evidence) or len(evidence) != 2:
                operand_evidence_missing += 1

        prior_end = None
        if item["slot"] == "S6" and len(item.get("operands", [])) == 2:
            prior_end = str(item["operands"][1].get("identity", {}).get("end") or "")
        try:
            expected_question = _expected_question(item, payload_name, prior_end)
        except ValueError as error:
            fail(item, "question_mismatch", str(error))
        else:
            if item.get("question") != expected_question:
                fail(item, "question_mismatch", "question does not match the source issuer and slot template")

        ok, reason = extract_consistency(root, item, manifest, value)
        consistency[reason] = consistency.get(reason, 0) + 1
        if ok:
            consistent += 1
        elif reason in INCONSISTENT_KINDS:
            fail(item, reason, "extract is not consistent")
        assert before <= len(problems)

    return {
        "items_total": len(cohort["items"]),
        "certified": 0,
        "certification_status": "disabled" if not CERTIFICATION_ENABLED else "enabled",
        "certification_reason": "no trusted manifest commitment and no source binding",
        "certification_requirements": list(CERTIFICATION_REQUIREMENTS),
        "extract_consistency": {"consistent": consistent, "by_reason": dict(sorted(consistency.items()))},
        "derived_operand_evidence_missing": operand_evidence_missing,
        "uncertified_by_reason": {"certification_disabled": len(cohort["items"])},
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
