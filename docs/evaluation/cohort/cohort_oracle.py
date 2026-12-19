"""Independent verifier for an ATL-GT-001 cohort, revision 0.6.

This file imports nothing from the authoring modules.  It re-parses the raw
`companyfacts` payload, re-derives every value with `Decimal`, re-states the
six question templates itself, parses acceptance instants itself, and
re-computes the accession the frozen rule would choose.  The only sibling it
reads is `cohort_evidence`, which verifies extract consistency and never
certifies.

Repairs from the GT-R4 review:

  * every declared input is read and hashed before any payload is parsed,
    including one that no item references, and the bytes parsed are the bytes
    hashed.  A changed payload that keeps the same CIK, name and values is a
    `source_digest_mismatch`, and a source with no declared hash is
    `source_digest_unrecorded` (GT-R4-B1, GT-R4-B1.1);
  * a structurally invalid payload is one `source_unreadable` per issuer, not a
    traceback and not one problem per item: `facts` must be an object of
    objects with a `units` object of row lists, every row needs a finite
    numeric `val`, a real ISO `end`, no malformed `start`, and a non-empty
    string `accn` (GT-R4-B2, GT-R4-B2.1, GT-R4-B2.2);
  * acceptance instants are parsed, converted to UTC and compared as times.
    A fraction and an offset normalise to the same instant, and an unsupported
    stamp is unusable rather than silently comparable (GT-R4-B5);
  * one accession-level rule is reproduced here: the instant of an accession is
    its latest usable row stamp (GT-R4-B5);
  * the redundant top-level `period_start`, `period_end` and `instant` must
    agree with the located row, and every operand must carry the same
    unavailable-scope contract as the item (GT-R4-B1, GT-R4-B3);
  * the current operand is bound to the item's selected main fact, and the
    prior operand must be a complete annual period that ends 330-400 days
    before it (GT-R4-B3);
  * CERTIFICATION IS DISABLED.  The result reports extract consistency, never
    certified gold (GT-R3-B2).

Usage:
    python cohort_oracle.py --cohort /tmp/pilot.json [--out /tmp/oracle.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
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

STAMP = re.compile(
    r"^(?P<day>\d{4}-\d{2}-\d{2})"
    r"(?:T(?P<clock>\d{2}:\d{2}:\d{2})(?:\.(?P<fraction>\d{1,6}))?"
    r"(?P<zone>Z|[+-]\d{2}:\d{2}))?$"
)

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


def parse_instant(text: Any) -> datetime | None:
    """Parse a supported acceptance instant, or return None.

    This is a deliberate independent copy of the rule's parser, so the oracle
    does not share an implementation defect with the authoring path.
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
        fraction = match.group("fraction") or ""
        micro = int(fraction.ljust(6, "0")) if fraction else 0
        if hour > 23 or minute > 59 or second > 59:
            return None
        zone = match.group("zone")
        if zone == "Z":
            offset = 0
        else:
            hours, minutes = zone[1:].split(":")
            if int(hours) > 23 or int(minutes) > 59:
                return None
            offset = int(hours) * 60 + int(minutes)
            if zone[0] == "-":
                offset = -offset
        return (
            datetime(day.year, day.month, day.day, hour, minute, second, micro, tzinfo=timezone.utc)
            - timedelta(minutes=offset)
        )
    except (OverflowError, ValueError):
        return None


def format_instant(value: datetime) -> str:
    utc = value.astimezone(timezone.utc)
    base = utc.strftime("%Y-%m-%dT%H:%M:%S")
    return base + ("Z" if utc.microsecond == 0 else f".{utc.microsecond:06d}Z")


def _cutoff() -> datetime:
    parsed = parse_instant(CUTOFF_UTC)
    assert parsed is not None
    return parsed


def _stamp(row: dict[str, Any]) -> str:
    """The row's acceptance instant, or "" when it is unusable.

    A supplied acceptance stamp is authoritative: a malformed one makes the
    row unusable and does not fall back to the filing date (GT-R4-B5.1).  The
    `filed` date is used only when the payload supplies no acceptance stamp.
    """
    explicit = row.get("acceptanceDateTime")
    if explicit not in (None, ""):
        parsed = parse_instant(explicit)
        return format_instant(parsed) if parsed is not None else ""
    filed = row.get("filed")
    parsed = parse_instant(filed) if filed not in (None, "") else None
    return format_instant(parsed) if parsed is not None else ""


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _require_shape(doc: Any, path: Path) -> None:
    """Reject a structurally invalid payload as one source error."""
    if not isinstance(doc, dict) or "facts" not in doc or "cik" not in doc:
        raise SourceError(f"not a companyfacts payload: {path.name}")
    if not isinstance(doc["facts"], dict):
        raise SourceError(f"facts is not an object: {path.name}")
    for namespace, tags in doc["facts"].items():
        if not isinstance(tags, dict):
            raise SourceError(f"taxonomy {namespace!r} is not an object: {path.name}")
        for tag, body in tags.items():
            if not isinstance(body, dict):
                raise SourceError(f"concept {tag!r} is not an object: {path.name}")
            units = body.get("units")
            if not isinstance(units, dict):
                raise SourceError(f"units of {tag!r} is not an object: {path.name}")
            for unit, values in units.items():
                if not isinstance(values, list):
                    raise SourceError(f"unit {unit!r} of {tag!r} is not a list: {path.name}")
                for row in values:
                    if not isinstance(row, dict):
                        raise SourceError(f"row of {tag!r} is not an object: {path.name}")
                    if "end" not in row or "accn" not in row or "val" not in row:
                        raise SourceError(f"row of {tag!r} lacks end, accn or val: {path.name}")
                    value = row.get("end")
                    if not isinstance(value, str) or not _is_iso_date(value):
                        raise SourceError(f"row of {tag!r} has a malformed end: {path.name}")
                    if "start" in row:
                        value = row["start"]
                        if not isinstance(value, str) or not _is_iso_date(value):
                            raise SourceError(f"row of {tag!r} has a malformed start: {path.name}")
                    if not isinstance(row["accn"], str) or not row["accn"].strip():
                        raise SourceError(f"row of {tag!r} has a malformed accn: {path.name}")
                    try:
                        number = Decimal(str(row["val"]))
                    except (InvalidOperation, ValueError) as error:
                        raise SourceError(f"row of {tag!r} has a non-numeric val: {path.name}") from error
                    if not number.is_finite():
                        raise SourceError(f"row of {tag!r} has a non-finite val: {path.name}")


def _is_iso_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def _parse_bytes(data: bytes, path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    """Parse the exact bytes that were hashed.  A bad source is an error."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise SourceError(f"unreadable source {path.name}: {error}") from error
    _require_shape(doc, path)
    cik = str(doc["cik"]).zfill(10)
    name = str(doc.get("entityName") or doc.get("name") or "")
    rows: list[dict[str, Any]] = []
    for namespace, tags in doc["facts"].items():
        if namespace not in ("us-gaap", "ifrs-full"):
            continue
        for tag, body in tags.items():
            for unit, values in body["units"].items():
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


def _parse(path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    """Read a source once, then parse those same bytes."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise SourceError(f"unreadable source {path.name}: {error}") from error
    return _parse_bytes(data, path)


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
        if not isinstance(row["start"], str):
            raise ValueError(f"malformed start {tag} {end} {accn}")
        days = _days(row["start"], row["end"])
        if not DURATION_MIN <= days <= DURATION_MAX:
            raise ValueError(f"non-annual duration {days}d")
    return values.pop(), row


def _accession_instant(rows: list[dict[str, Any]], accn: str) -> datetime | None:
    """The accession-level rule: its latest usable row stamp."""
    best: datetime | None = None
    for row in rows:
        if row["accn"] != accn:
            continue
        parsed = parse_instant(row["stamp"])
        if parsed is None:
            continue
        if best is None or parsed > best:
            best = parsed
    return best


def _chosen_accession(rows: list[dict[str, Any]], end: str) -> str | None:
    """The accession the frozen rule chooses: latest instant, then accession."""
    candidates = {
        row["accn"]
        for row in rows
        if row["tag"] == "Assets" and row["end"] == end and row["unit"] == "USD"
    }
    usable: dict[str, datetime] = {}
    for accn in candidates:
        instant = _accession_instant(rows, accn)
        if instant is not None and instant < _cutoff():
            usable[accn] = instant
    if not usable:
        return None
    return max(usable, key=lambda accn: (usable[accn], accn))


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


def _check_operands(
    rows: list[dict[str, Any]],
    item: dict[str, Any],
    accn: str,
    fail,
    main_row: dict[str, Any],
) -> None:
    operands = item.get("operands", [])
    if [operand.get("role") for operand in operands] != list(SLOT_ROLES[item["slot"]]):
        fail(item, "operand_role_mismatch", f"{[operand.get('role') for operand in operands]}")
        return
    values: list[Decimal] = []
    periods: list[tuple[str | None, str, bool]] = []
    located: list[dict[str, Any]] = []
    for operand in operands:
        identity = operand.get("identity", {})
        missing = _missing(identity)
        if missing:
            fail(item, "incomplete_provenance", "operand " + ",".join(missing))
            return
        if identity.get("accession") != accn or identity.get("issuer") != item["cik"]:
            fail(item, "identity_mismatch", "operand accession or issuer differs")
            return
        if (identity.get("scope"), identity.get("dimensions")) != UNAVAILABLE_SCOPE:
            fail(item, "scope_claim_not_supported", f"operand {operand.get('role')} claims a verified scope")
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
        located.append(row)
    if len(values) != 2:
        return

    current, denominator = values
    current_identity = operands[0]["identity"]
    for field in ("taxonomy", "start", "end", "instant", "unit"):
        if current_identity.get(field) != main_row[field]:
            fail(item, "identity_mismatch", f"current operand {field} differs from the item fact")
    if current_identity.get("accession") != accn:
        fail(item, "identity_mismatch", "current operand accession differs from the item fact")
    if current_identity.get("concept") != item["tag"]:
        fail(item, "operand_role_mismatch", "current operand concept differs from the item tag")
    if current_identity.get("end") != item["identity"].get("end"):
        fail(item, "identity_mismatch", "current operand end differs from the item identity")

    prior_identity = operands[1]["identity"]
    if item["slot"] == "S5":
        if periods[0][1] != item["period_end"] or periods[1][1] != item["period_end"]:
            fail(item, "period_mismatch", "ratio operands are not in the item period")
        if periods[0][0] != item["period_start"] or periods[1][0] != item["period_start"]:
            fail(item, "period_mismatch", "ratio operands have a different start")
        if prior_identity["concept"] not in REVENUE_TAGS:
            fail(item, "operand_role_mismatch", "denominator is not a revenue concept")
    else:
        if periods[0][1] != item["period_end"]:
            fail(item, "period_mismatch", "current operand is not the item period")
        prior_days = _days(periods[1][0], periods[1][1]) if periods[1][0] else 0
        if not DURATION_MIN <= prior_days <= DURATION_MAX:
            fail(item, "period_mismatch", f"prior operand is not an annual period: {prior_days}d")
        if periods[1][1] >= periods[0][1]:
            fail(item, "period_mismatch", "prior operand does not end before the current period")
        gap = _days(periods[1][1], periods[0][1])
        if not DURATION_MIN <= gap <= DURATION_MAX:
            fail(item, "period_mismatch", f"prior gap {gap}d")
        if prior_identity["concept"] != item["tag"]:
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
    """Verify a cohort.  Every declared input is hashed before any parse.

    The digest check covers every declared input, including one that no item
    references.  A source that is not declared at all is
    `source_digest_unrecorded`.  The bytes hashed are the bytes parsed.  A
    source that cannot be read or parsed is one `source_unreadable` per issuer
    (GT-R4-B1.1, GT-R4-B2.1).
    """
    declared = cohort.get("inputs") if isinstance(cohort.get("inputs"), dict) else {}
    integrity = "declared" if declared else "not_declared"
    sources = {issuer["cik"]: str(issuer["source"]) for issuer in cohort["issuers"]}
    payloads: dict[str, bytes] = {}
    failed_declared: set[str] = set()
    parsed: dict[str, tuple[str, str, list[dict[str, Any]]]] = {}
    errors: dict[str, str] = {}
    unreported_sources: set[str] = set()
    reported_unreadable: set[str] = set()
    problems: list[dict[str, str]] = []
    consistency: dict[str, int] = {}
    consistent = 0
    operand_evidence_missing = 0
    manifest, manifest_state = load_manifest(root, cohort, manifest_path)

    def fail(item: dict[str, Any], kind: str, detail: str) -> None:
        problems.append({"id": item.get("id", "?"), "kind": kind, "detail": detail})

    # Every declared input is read and hashed once, whether or not an item uses
    # it.  The bytes kept here are also the bytes that are parsed, so the digest
    # and the parsed payload cannot diverge (GT-R4-B1.1).
    for relative in sorted(declared):
        expected = declared[relative]
        try:
            data = (root / relative).read_bytes()
        except OSError:
            # A declared input that cannot be read is never retried, so a source
            # that becomes readable later cannot be parsed without a digest
            # check (GT-R5-B1).
            failed_declared.add(relative)
            fail({"id": "input"}, "source_digest_mismatch", f"{relative} is declared but missing")
            continue
        payloads[relative] = data
        if _digest(data) != expected:
            fail({"id": "input"}, "source_digest_mismatch", f"{relative} changed since the cohort was frozen")

    for item in cohort["items"]:
        cik = item["cik"]
        accn = item["accession"]
        relative = sources.get(cik, "")

        if declared and relative not in declared and relative not in unreported_sources:
            unreported_sources.add(relative)
            fail(item, "source_digest_unrecorded", relative or "no source path")

        if cik not in parsed and cik not in errors:
            if relative in failed_declared:
                errors[cik] = f"declared source {relative} could not be read"
            else:
                try:
                    data = payloads.get(relative)
                    if data is None:
                        data = (root / relative).read_bytes()
                    parsed[cik] = _parse_bytes(data, root / relative)
                except (SourceError, OSError) as error:
                    errors[cik] = str(error) or "source missing"

        if cik in errors:
            # One source error per issuer, however many of its items follow.
            if cik not in reported_unreadable:
                reported_unreadable.add(cik)
                fail(item, "source_unreadable", errors[cik])
                consistency["source_unreadable"] = consistency.get("source_unreadable", 0) + 1
            continue
        payload_cik, payload_name, rows = parsed[cik]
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

        if not row["stamp"] or (parse_instant(row["stamp"]) or _cutoff()) >= _cutoff():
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

        for field, wanted in (("period_start", row["start"]), ("period_end", row["end"]), ("instant", row["instant"])):
            if item.get(field) != wanted:
                fail(item, "identity_mismatch", f"top-level {field}: {item.get(field)!r} != {wanted!r}")

        if item.get("class") == "lookup":
            if Decimal(str(item["value"])) != value:
                fail(item, "value_mismatch", f"{item['value']} != {value}")
        else:
            _check_operands(rows, item, accn, fail, row)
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

    return {
        "items_total": len(cohort["items"]),
        "certified": 0,
        "certification_status": "disabled" if not CERTIFICATION_ENABLED else "enabled",
        "certification_reason": "no trusted manifest commitment and no source binding",
        "certification_requirements": list(CERTIFICATION_REQUIREMENTS),
        "source_integrity": integrity,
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
