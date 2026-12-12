"""Independent verifier for an ATL-GT-001 cohort, revision 0.2.

This file deliberately imports nothing from `cohort_author`, `cohort_rules` or
`cohort_sources`.  It re-parses the raw `companyfacts` payload, re-derives every
value with `Decimal`, and compares.  One defect in the authoring helpers cannot
hide in the verifier (GT-B7).

Certification is stricter than reproduction.  An item is certified only when:
  * a printed cell is bound and equals the derived amount;
  * the fact scope is known consolidated, not `unverified`;
  * the fact sits in the item's frozen accession and has the recorded identity;
  * the recomputed value matches with no residual.
The committed snapshot has neither printed cells nor dimensional context, so
every pilot item is reported uncertified with a reason.

Usage:
    python cohort_oracle.py --cohort /tmp/pilot.json [--out /tmp/oracle.json]
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

DURATION_MIN, DURATION_MAX = 330, 400
CENT = Decimal("0.01")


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
                        }
                    )
    return out


def _days(start: str, end: str) -> int:
    from datetime import date

    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _percent(numerator: Decimal, denominator: Decimal) -> Decimal:
    raw = (numerator / denominator) * Decimal(100)
    sign = -1 if raw < 0 else 1
    return (raw.copy_abs().quantize(CENT, rounding=ROUND_HALF_UP) * sign)


def _find(rows: list[dict[str, Any]], tag: str, end: str, accn: str) -> list[dict[str, Any]]:
    return [
        row for row in rows
        if row["tag"] == tag and row["end"] == end and row["accn"] == accn and row["unit"] == "USD"
    ]


def _value(rows: list[dict[str, Any]], tag: str, end: str, accn: str) -> tuple[Decimal, dict[str, Any]]:
    hits = _find(rows, tag, end, accn)
    if not hits:
        raise LookupError(f"no fact {tag} {end} {accn}")
    values = {row["value"] for row in hits}
    if len(values) > 1:
        raise ValueError(f"conflicting values {tag} {end} {accn}")
    row = hits[0]
    if row["instant"] != (tag in ("Assets",)):
        raise ValueError(f"instant/duration mismatch {tag}")
    if not row["instant"]:
        days = _days(row["start"], row["end"])
        if not DURATION_MIN <= days <= DURATION_MAX:
            raise ValueError(f"non-annual duration {days}d")
    return values.pop(), row


def verify(root: Path, cohort: dict[str, Any]) -> dict[str, Any]:
    sources = {issuer["cik"]: root / issuer["source"] for issuer in cohort["issuers"]}
    cutoff = cohort.get("cutoff", "9999-12-31")
    cache: dict[str, list[dict[str, Any]]] = {}
    problems: list[dict[str, str]] = []
    certified = 0
    uncertified: dict[str, int] = {}

    def fail(item: dict[str, Any], kind: str, detail: str) -> None:
        problems.append({"id": item.get("id", "?"), "kind": kind, "detail": detail})

    def uncertified_for(item: dict[str, Any], reason: str) -> None:
        uncertified[reason] = uncertified.get(reason, 0) + 1

    for item in cohort["items"]:
        cik = item["cik"]
        if cik not in cache:
            cache[cik] = _parse(sources[cik])
        rows = cache[cik]
        accn = item["accession"]
        try:
            value, row = _value(rows, item["tag"], item["period_end"], accn)
        except (LookupError, ValueError) as error:
            fail(item, "missing_fact", str(error))
            uncertified_for(item, "missing_fact")
            continue

        if (row["start"], row["end"], row["instant"]) != (
            item["period_start"], item["period_end"], item["instant"]
        ):
            fail(item, "identity_mismatch", f"{row['start']}..{row['end']} instant={row['instant']}")
        if row["filed"] > cutoff:
            fail(item, "accession_after_cutoff", f"{accn} filed {row['filed']}")
        identity = item.get("identity", {})
        if identity.get("accession") != accn:
            fail(item, "identity_mismatch", "identity accession differs")
        if identity.get("concept") != item["tag"]:
            fail(item, "identity_mismatch", "identity concept differs from tag")

        if item["class"] == "lookup":
            if Decimal(str(item["value"])) != value:
                fail(item, "value_mismatch", f"{item['value']} != {value}")
        else:
            operands = item.get("operands", [])
            if len(operands) != 2:
                fail(item, "missing_fact", "two operands required")
                uncertified_for(item, "missing_operand")
                continue
            seen = []
            for operand in operands:
                op_identity = operand["identity"]
                if op_identity["accession"] != accn:
                    fail(item, "identity_mismatch", "operand from a different accession")
                    break
                try:
                    op_value, _ = _value(rows, op_identity["concept"], op_identity["end"], accn)
                except (LookupError, ValueError) as error:
                    fail(item, "missing_fact", str(error))
                    break
                if op_value != Decimal(operand["value"]):
                    fail(item, "value_mismatch", f"operand {operand['value']} != {op_value}")
                seen.append(op_value)
            if len(seen) == 2:
                expected = _percent(seen[0], seen[1]) if item["class"] == "ratio" else _percent(seen[0] - seen[1], seen[1])
                if Decimal(str(item["value"])) != expected:
                    fail(item, "arithmetic_mismatch", f"{item['value']} != {expected}")

        printed = item.get("printed_value")
        if printed is None:
            uncertified_for(item, "printed_missing")
        else:
            try:
                printed_value = Decimal(str(printed))
            except Exception:
                printed_value = None
            if printed_value != value:
                fail(item, "printed_mismatch", f"printed {printed} != xbrl {value}")
        if item.get("scope") != "consolidated":
            uncertified_for(item, "scope_unverified")
        if printed is not None and item.get("scope") == "consolidated" and not any(
            problem["id"] == item.get("id") for problem in problems
        ):
            certified += 1

    return {
        "items_total": len(cohort["items"]),
        "certified": certified,
        "uncertified_by_reason": dict(sorted(uncertified.items())),
        "problem_count": len(problems),
        "problems": problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--cohort", default="/tmp/atl-gt-001-pilot.json")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    cohort = json.loads(Path(args.cohort).read_text())
    result = verify(Path(args.root), cohort)
    payload = json.dumps(result, indent=1, sort_keys=True)
    if args.out:
        Path(args.out).write_text(payload + "\n")
    print(payload)
    return 0 if result["problem_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
