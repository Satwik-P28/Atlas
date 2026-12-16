"""Strict, independent verification of research certificates.

The verifier is the part of the system allowed to say "this number is trustworthy, and here is
why". It shares no arithmetic with the Financial-Economic Compiler: it parses printed source text
with its own regular expression and computes with ``fractions.Fraction``. Agreement between two
implementations that share no code is evidence; agreement of an implementation with itself is not.

Verification levels
-------------------
``ARITHMETIC_VERIFIED``
    The payload is well formed, its fingerprint matches its body, the recorded inputs recompute to
    the recorded result under this module's own arithmetic, the typed display precision matches, and
    the recorded economic amount is consistent with the recorded scale. Nothing about the source
    is claimed.
``SOURCE_VERIFIED``
    Additionally: the accession is pinned in a source manifest, the manifest's document digest
    equals the certificate's, the original document bytes hash to that digest, the source table is
    located inside those bytes by content hash, the printed text at the recorded row and column is
    reproduced, every semantic field matches the pin, and the arithmetic recomputed from the
    *snapshot's* text equals the result.
``SOURCE_UNVERIFIED``
    Arithmetic holds but authoritative source evidence was unavailable (no manifest, no bytes, or
    a legacy caller-supplied hash map). Explicitly not an error.
``INVALID``
    A required check failed; ``reasons`` names the failures.

What source verification does and does not establish
----------------------------------------------------
It establishes that the answer's cell exists, at those coordinates, in the document whose bytes
were authenticated, and that the arithmetic over that printed text is correct.

It does **not** establish: that the document was publicly available at ``information_cutoff``
(availability is a modelled timestamp, not a witnessed publication event); that the resolved
concept is the economically intended one; that an unsigned manifest was authored honestly; or that
an unsigned certificate came from Atlas at all.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .certificate import SCHEMA, fingerprint
from .table_cells import (
    assess_footnotes,
    cell_footnote_markers,
    extract_cells,
    parse_number,
    printed_column_header,
    printed_period_context,
    split_footnote_markers,
)

VERIFIER_SCHEMA = "atlas.research_certificate.verify.v1"
VERIFIER_VERSION = "1.1.0"
MANIFEST_SCHEMA = "atlas.focus.source_manifest.v1"

OPERATORS = ("lookup", "percentage_change", "ratio", "margin", "total")
_ANSWER_TYPE_OPERATOR = {
    "reported_value": "lookup",
    "percentage_change": "percentage_change",
    "margin_percent": "margin",
    "ratio": "ratio",
    "sum": "total",
}

#: Operators whose result has no currency dimension, so no scaled economic amount exists.
_DIMENSIONLESS = {"ratio", "margin", "percentage_change"}
_UNIT_KIND = {"percentage_change": "percent", "margin": "percent", "ratio": "ratio"}
#: A column header can corroborate a period only if it prints one.
_YEAR = re.compile(r"(?:19|20)\d{2}")

#: Fields the schema makes mandatory. ``currency`` and ``economic_amount`` may be null, but the
#: key must be present so a verifier can tell "declared dimensionless" from "quietly deleted".
MANDATORY_RESULT_FIELDS = ("value", "value_exact", "display_places", "economic_amount",
                           "period", "currency", "unit")


class VerificationLevel(str, Enum):
    ARITHMETIC_VERIFIED = "ARITHMETIC_VERIFIED"
    SOURCE_VERIFIED = "SOURCE_VERIFIED"
    SOURCE_UNVERIFIED = "SOURCE_UNVERIFIED"
    INVALID = "INVALID"


class VerificationError(ValueError):
    """Raised when trusted evidence cannot be interpreted."""


# ------------------------------------------------------------------ independent arithmetic
_RAW = re.compile(
    r"^(?P<open>\()?\s*(?P<sign>[-+])?\s*\$?\s*(?P<body>\d[\d,]*(?:\.\d+)?)\s*%?\s*\)?$")
_NON_NUMERIC = {"", "-", "--", "—", "–", "n/a", "na", "nm", "*"}
_FOOTNOTE_MARKER = r"(?:\(\s*(?:[a-z]{1,2}|\d{1,2})\s*\)|[*\u2020\u2021]+)"
_FOOTNOTE_SUFFIX = re.compile(
    rf"^(?P<numeric>.+?)(?P<suffix>(?:\s*[,;]?\s*{_FOOTNOTE_MARKER})+)\s*$", re.IGNORECASE)
_FOOTNOTE_TOKEN = re.compile(r"\(\s*([a-z]{1,2}|\d{1,2})\s*\)|([*\u2020\u2021]+)",
                             re.IGNORECASE)


def _split_printed_footnotes(text: str) -> tuple[str, list[str]]:
    match = _FOOTNOTE_SUFFIX.match(text)
    if not match:
        return text, []
    numeric = match.group("numeric").strip()
    if not numeric:
        return text, []
    markers: list[str] = []
    for token in _FOOTNOTE_TOKEN.finditer(match.group("suffix")):
        marker = token.group(1) or token.group(2) or ""
        marker = marker.lower() if token.group(1) else marker
        if marker and marker not in markers:
            markers.append(marker)
    return (numeric, markers) if markers else (text, [])


def parse_printed(text: Any) -> Fraction:
    """Parse one printed filing value. Parentheses are negative; a dash is never zero."""
    cleaned = "" if text is None else str(text).strip()
    cleaned, _markers = _split_printed_footnotes(cleaned)
    if cleaned.lower() in _NON_NUMERIC:
        raise VerificationError(f"not a numeric value: {text!r}")
    match = _RAW.match(cleaned)
    if not match:
        raise VerificationError(f"unparseable printed value: {text!r}")
    if bool(match.group("open")) != cleaned.endswith(")"):
        raise VerificationError(f"unbalanced parentheses: {text!r}")
    magnitude = Fraction(match.group("body").replace(",", ""))
    negative = bool(match.group("open")) or match.group("sign") == "-"
    return -magnitude if negative else magnitude


def round_half_up(value: Fraction, places: int = 2) -> Decimal:
    """Quantize with half-up rounding, without touching ``decimal`` context state."""
    scaled = value * (10 ** places)
    numerator, denominator = scaled.numerator, scaled.denominator
    sign = -1 if numerator < 0 else 1
    quotient, remainder = divmod(abs(numerator), denominator)
    if remainder * 2 >= denominator:
        quotient += 1
    return Decimal(sign * quotient).scaleb(-places)


def compute(operator: str, raws: list[str]) -> Fraction:
    if operator not in OPERATORS:
        raise VerificationError(f"unsupported operator: {operator}")
    values = [parse_printed(raw) for raw in raws]
    if not values:
        raise VerificationError("no inputs")
    if operator in {"lookup", "total"}:
        return values[0] if operator == "lookup" else sum(values, Fraction(0))
    if len(values) < 2:
        raise VerificationError(f"{operator} needs two inputs")
    numerator, denominator = values[0], values[1]
    if denominator == 0:
        raise VerificationError("zero denominator")
    if operator == "ratio":
        return numerator / denominator
    if operator == "margin":
        return numerator / denominator * 100
    return (numerator - denominator) / denominator * 100


# ------------------------------------------------------------------ trusted evidence
#: Only SEC document endpoints may be fetched. Anything else is refused rather than followed.
_LIVE_HOSTS = {"www.sec.gov"}
_LIVE_PATH_PREFIX = "/Archives/edgar/data/"
_LIVE_MAX_BYTES = 45 * 1024 * 1024


def fetch_source_bytes(url: str, user_agent: str | None = None) -> bytes | None:
    """Fetch an SEC document, refusing anything outside the approved endpoint shape."""
    parsed = urlparse(str(url or ""))
    if parsed.scheme != "https":
        return None
    if parsed.hostname not in _LIVE_HOSTS:
        return None
    if not parsed.path.startswith(_LIVE_PATH_PREFIX):
        return None
    # Restrict the exact URL shape, including encoded paths and credentials.
    if (parsed.query or parsed.fragment or parsed.username or parsed.password or
            parsed.port not in (None, 443) or "%" in parsed.path or
            any(piece in (".", "..") for piece in parsed.path.split("/"))):
        return None
    if not user_agent:
        return None

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    try:
        opener = build_opener(_NoRedirect())
        with opener.open(Request(url, headers={"User-Agent": user_agent,
                                              "Accept-Encoding": "identity"}),  # noqa: S310
                         timeout=45) as response:
            payload = response.read(_LIVE_MAX_BYTES + 1)
    except Exception:  # noqa: BLE001 - unavailable network is reported, not raised
        return None
    if len(payload) > _LIVE_MAX_BYTES:
        return None
    return payload


@dataclass(slots=True)
class TrustedEvidence:
    """Evidence the verifier accepts, constructed outside the certificate."""

    manifest: dict[str, Any]
    snapshots: Mapping[str, bytes] = field(default_factory=dict)
    live_sec: bool = False
    user_agent: str | None = None

    @classmethod
    def from_manifest_file(cls, path: Any, *, snapshots: Mapping[str, bytes] | None = None,
                           live_sec: bool = False, user_agent: str | None = None) -> "TrustedEvidence":
        manifest = json.loads(Path(path).read_text(encoding="utf-8"))
        if manifest.get("schema") != MANIFEST_SCHEMA:
            raise VerificationError(f"unexpected manifest schema: {manifest.get('schema')!r}")
        return cls(manifest=manifest, snapshots=snapshots or {}, live_sec=live_sec,
                   user_agent=user_agent)

    def document_entry(self, accession: str) -> dict[str, Any] | None:
        return (self.manifest.get("documents") or {}).get(accession)

    def source_bytes(self, accession: str, entry: Mapping[str, Any]) -> tuple[bytes | None, str]:
        if accession in self.snapshots:
            return self.snapshots[accession], "snapshot"
        if not self.live_sec:
            return None, "unavailable"
        payload = fetch_source_bytes(str(entry.get("primary_document_url") or ""), self.user_agent)
        return payload, "sec_live" if payload is not None else "unavailable"


def _stored_source_cell(db: Any, document: Mapping[str, Any], table: Mapping[str, Any],
                        rows: list[list[str]], row_index: int,
                        column_index: int) -> Any:
    """Reconstruct one stored table cell from the ingested source and its units."""
    from .financial_answers import _statement_context

    units = {unit["unit_id"]: dict(unit) for unit in db.query(
        "SELECT unit_id, ordinal, heading, body FROM knowledge_unit WHERE document_id = ?",
        (document["document_id"],))}
    payload = dict(table)
    payload["rows"] = rows
    payload.update(_statement_context(units, payload))
    cells = extract_cells(payload, document=dict(document))
    return next((cell for cell in cells
                 if cell.row == row_index and cell.column == column_index), None)


def build_source_manifest(db: Any, bindings: list[Any], *,
                          generated_at: str | None = None) -> dict[str, Any]:
    """Pin the cells a certificate will cover, from the store and the resolver.

    Derived from ingested documents and resolver bindings, never from a certificate, so the
    verifier has something the certificate does not control. Cells are keyed by content-addressed
    table hash, row and column because document and table identifiers are regenerated per ingestion.
    """
    documents: dict[str, Any] = {}
    for binding in bindings:
        document = db.query_one(
            "SELECT document_id, accession, sha256, form_type, primary_document_url, "
            "availability_time, availability_precision, rights, issuer_id "
            "FROM knowledge_document WHERE document_id = ?", (binding.document_id,))
        if document is None:
            raise VerificationError(f"unknown document for binding {binding.document_id}")
        issuer = db.query_one("SELECT legal_name, cik FROM issuer WHERE issuer_id = ?",
                              (document["issuer_id"],))
        table = db.query_one(
            "SELECT table_id, document_id, unit_id, section_path, caption, units, "
            "sha256, rows_json, footnotes FROM knowledge_table WHERE table_id = ?",
            (binding.table_id,))
        if table is None:
            raise VerificationError(f"binding {binding.table_id} is not backed by a stored table")
        entry = documents.setdefault(document["accession"], {
            "accession": document["accession"],
            "document_sha256": document["sha256"],
            "form_type": document["form_type"],
            "primary_document_url": document["primary_document_url"],
            "issuer_id": document["issuer_id"],
            "issuer_name": issuer["legal_name"] if issuer else None,
            "cik": issuer["cik"] if issuer else None,
            "tables": [],
            "cells": [],
        })
        if table["sha256"] not in entry["tables"]:
            entry["tables"].append(table["sha256"])
        key = (table["sha256"], int(binding.row), int(binding.column))
        if any((cell["table_sha256"], cell["row"], cell["column"]) == key
               for cell in entry["cells"]):
            continue
        # Derive the pinned evidence from the ingested source, never from the binding's own
        # claims. A tampered binding cannot make the manifest pin a forged note or raw value.
        rows = json.loads(table["rows_json"] or "[]")
        row_index, column_index = int(binding.row), int(binding.column)
        if not (0 <= row_index < len(rows) and 0 <= column_index < len(rows[row_index])):
            raise VerificationError(
                f"binding coordinates ({row_index}, {column_index}) are not in the stored table")
        printed = " ".join(str(rows[row_index][column_index]).split())
        parsed_value, _sign, parsed_reason = parse_number(printed)
        if parsed_value is None or parsed_reason not in {"parsed", "percent"}:
            raise VerificationError(f"stored cell does not parse: {printed!r}")
        source_cell = _stored_source_cell(
            db, document, table, rows, row_index, column_index)
        if source_cell is None:
            raise VerificationError(
                f"stored cell ({row_index}, {column_index}) could not be reconstructed")
        markers = list(source_cell.footnotes)
        content = [dict(entry) for entry in source_cell.footnote_content]
        footnote_status = source_cell.footnote_status
        interpretation_supported = source_cell.interpretation_supported
        reason = source_cell.interpretation_reason
        cell_record = {
            "table_sha256": table["sha256"],
            "row": row_index,
            "column": column_index,
            "raw": printed,
            "value": str(parsed_value),
            "row_label": source_cell.row_label,
            "column_label": source_cell.column_label,
            "period": source_cell.period,
            "scale": source_cell.scale,
            "currency": source_cell.currency,
            "concept": binding.concept,
            "statement_family": source_cell.statement_family,
            "availability_time": binding.availability_time or document["availability_time"],
        }
        if markers:
            cell_record.update({
                "footnotes": markers,
                "footnote_content": content,
                "footnote_status": footnote_status,
                "interpretation_supported": interpretation_supported,
                "interpretation_reason": reason,
            })
        entry["cells"].append(cell_record)
    return {
        "schema": MANIFEST_SCHEMA,
        "generated_at": generated_at,
        "documents": documents,
        "limitations": [
            "This manifest pins what the ingested documents contain. It is unsigned and is not a "
            "signature; it does not prove which bytes the SEC served.",
            "Cells are keyed by content hash, row and column because document and table identifiers "
            "are regenerated on every ingestion.",
        ],
    }


# ------------------------------------------------------------------ report
@dataclass(slots=True)
class VerificationReport:
    level: VerificationLevel
    certificate_fingerprint: str | None
    checks: list[dict[str, Any]] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    recomputed_value: str | None = None
    method: str | None = None
    source_route: str | None = None
    problems: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    semantic_status: dict[str, Any] | None = None

    def add(self, name: str, passed: bool, detail: Any = None) -> bool:
        self.checks.append({"check": name, "passed": bool(passed),
                            **({"detail": detail} if detail is not None else {})})
        if not passed:
            self.reasons.append(name if detail is None else f"{name}:{detail}")
        return bool(passed)

    @property
    def status(self) -> str:
        return {VerificationLevel.SOURCE_VERIFIED: "valid",
                VerificationLevel.ARITHMETIC_VERIFIED: "arithmetic_only",
                VerificationLevel.SOURCE_UNVERIFIED: "unverified",
                VerificationLevel.INVALID: "invalid"}[self.level]

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": VERIFIER_SCHEMA,
            "verifier_version": VERIFIER_VERSION,
            "level": self.level.value,
            "status": self.status,
            "certificate_fingerprint": self.certificate_fingerprint,
            "method": self.method,
            "source_route": self.source_route,
            "recomputed_value": self.recomputed_value,
            "checks": self.checks,
            "reasons": self.reasons,
            "problems": sorted(set(self.reasons)) or [],
            "limitations": self.limitations,
            "semantic_status": self.semantic_status,
        }


# ------------------------------------------------------------------ verification
def _normalise(text: Any) -> str:
    return " ".join(str(text or "").split())


def _period_in_label(label: Any) -> str | None:
    """Return the quarter/year a column header prints, or None if it prints no period."""
    match = _YEAR.search(str(label or ""))
    return match.group(0) if match else None


def period_assignment(bindings: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Say whether the pinned column header actually corroborates the bound period.

    A column header that prints a different period from the one the binding claims means the
    table's header geometry does not support the period assignment, even when the value itself is
    authentic. That is reported as ``unresolved`` rather than certified: the certificate may still
    be source-verified for the cell, its coordinates and the arithmetic.
    """
    details: list[dict[str, Any]] = []
    for index, binding in enumerate(bindings):
        header = _period_in_label(binding.get("column_label"))
        period = str(binding.get("period") or "")
        if header is None:
            state = "not_determined"
        elif header == period:
            state = "header_confirmed"
        else:
            state = "conflict"
        details.append({"binding": index, "period": period,
                        "column_label": binding.get("column_label"), "state": state})
    if any(entry["state"] == "conflict" for entry in details):
        status = "unresolved"
    elif all(entry["state"] == "header_confirmed" for entry in details):
        status = "header_confirmed"
    else:
        status = "not_determined"
    return {"period_assignment": status, "details": details}


EXPECTED_DEBT_SCOPE = "gross_borrowings_excluding_lease_liabilities"

_DEBT_CONCEPT_ROLES = {
    "reported_total_debt": "reported_total_debt",
    "long_term_debt_total": "long_term_debt_including_current",
    "long_term_debt": "long_term_debt_noncurrent",
    "long_term_debt_current": "current_maturities",
    "short_term_borrowings": "short_term_borrowings_aggregate",
    "other_short_term_borrowings": "other_short_term_borrowings",
    "commercial_paper": "commercial_paper",
    "debt_including_capital_leases": "aggregate_including_leases",
    "finance_lease_liability": "finance_lease_liability",
    "capital_lease_obligation": "capital_lease_obligation",
    "operating_lease_liability": "operating_lease_liability",
}

_DEBT_SOURCE_ROLES = {
    "debtlongtermandshorttermcombinedamount": "reported_total_debt",
    "longtermdebt": "long_term_debt_including_current",
    "longtermdebtnoncurrent": "long_term_debt_noncurrent",
    "longtermdebtcurrent": "current_maturities",
    "shorttermborrowings": "short_term_borrowings_aggregate",
    "othershorttermborrowings": "other_short_term_borrowings",
    "commercialpaper": "commercial_paper",
    "debtandcapitalleaseobligations": "aggregate_including_leases",
    "longtermdebtandcapitalleaseobligations": "aggregate_including_leases",
    "debtandfinanceleaseobligations": "aggregate_including_leases",
    "longtermdebtandfinanceleaseobligations": "aggregate_including_leases",
    "financeleaseliability": "finance_lease_liability",
    "capitalleaseobligations": "capital_lease_obligation",
    "capitalleaseobligation": "capital_lease_obligation",
    "operatingleaseliability": "operating_lease_liability",
}
_DEBT_LEASE_ROLES = {
    "aggregate_including_leases",
    "finance_lease_liability",
    "capital_lease_obligation",
    "operating_lease_liability",
}


def _source_concept_token(source_concept: Any) -> str:
    text = str(source_concept or "").strip().lower()
    if ":" in text:
        text = text.rsplit(":", 1)[-1]
    return text.replace("_", "").replace("-", "").strip()


def _debt_component_role(component: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Resolve a debt component's authoritative role from its concept and source concept."""
    concept = str(component.get("concept") or "").strip().lower()
    claimed = str(component.get("aggregation_role") or "").strip().lower()
    source_concept = component.get("source_concept")
    if not concept:
        return None, "debt aggregation component has no concept"
    concept_role = _DEBT_CONCEPT_ROLES.get(concept)
    if concept_role is None:
        return None, f"unknown debt concept {concept!r}"
    source_role = None
    if source_concept not in (None, ""):
        source_role = _DEBT_SOURCE_ROLES.get(_source_concept_token(source_concept))
        if source_role is None:
            return None, f"unknown debt source concept {source_concept!r}"
    authoritative = source_role or concept_role
    if source_role is not None and concept_role != source_role:
        return None, (
            f"concept {concept!r} (role {concept_role!r}) disagrees with authoritative "
            f"source_concept {source_concept!r} (role {source_role!r})"
        )
    if not claimed or claimed != authoritative:
        return None, (
            f"aggregation_role {claimed or None!r} for {concept!r} does not match the "
            f"authoritative role {authoritative!r} of its source concept"
        )
    return authoritative, None


def _debt_aggregation_non_overlapping(components: Any) -> tuple[bool, str | None]:
    """Reject debt structures with inconsistent roles, leases or double counting."""
    if not isinstance(components, list):
        return False, "debt aggregation components must be a list"
    concepts: list[str] = []
    roles: list[str] = []
    evidence_ids: list[str] = []
    for component in components:
        if not isinstance(component, Mapping):
            return False, "debt aggregation component is not an object"
        concept = str(component.get("concept") or "").strip().lower()
        evidence_id = str(component.get("evidence_id") or "").strip()
        role, detail = _debt_component_role(component)
        if role is None:
            return False, detail
        if role in _DEBT_LEASE_ROLES or "lease" in concept:
            return False, (
                f"lease-related component {concept!r} (role {role!r}) is outside the "
                "borrowings-only debt scope"
            )
        concepts.append(concept)
        roles.append(role)
        if evidence_id:
            evidence_ids.append(evidence_id)
    if len(concepts) != len(set(concepts)):
        return False, f"duplicate debt component concept(s): {concepts!r}"
    if len(evidence_ids) != len(set(evidence_ids)):
        return False, f"duplicate debt evidence component(s): {evidence_ids!r}"
    if len(roles) != len(set(roles)):
        return False, f"duplicate debt component role(s): {roles!r}"
    role_set = set(roles)
    if "reported_total_debt" in role_set and len(roles) > 1:
        return False, "a reported total-debt aggregate cannot be included beside component debt values"
    if "long_term_debt_including_current" in role_set and role_set & {
        "long_term_debt_noncurrent", "current_maturities"
    }:
        return False, (
            "LongTermDebt already includes current maturities and cannot be included "
            "beside its noncurrent/current split"
        )
    if "short_term_borrowings_aggregate" in role_set and role_set & {
        "commercial_paper", "other_short_term_borrowings"
    }:
        return False, (
            "ShortTermBorrowings aggregate cannot be included beside commercial paper or "
            "other short-term borrowings"
        )
    return True, None


def _debt_aggregation_scope_valid(
    aggregation: Mapping[str, Any],
    requirement: Mapping[str, Any],
    result: Mapping[str, Any],
) -> tuple[bool, str | None]:
    """Require the documented borrowings-only scope and lease exclusion treatment."""
    scope = _normalise(aggregation.get("scope"))
    if scope != EXPECTED_DEBT_SCOPE:
        return False, f"debt aggregation scope {scope!r} is not {EXPECTED_DEBT_SCOPE!r}"
    requirement_scope = requirement.get("scope")
    if requirement_scope not in (None, "") and _normalise(requirement_scope) != EXPECTED_DEBT_SCOPE:
        return False, f"requirement scope {requirement_scope!r} is not {EXPECTED_DEBT_SCOPE!r}"
    result_scope = result.get("scope")
    if result_scope not in (None, "") and _normalise(result_scope) != EXPECTED_DEBT_SCOPE:
        return False, f"result scope {result_scope!r} is not {EXPECTED_DEBT_SCOPE!r}"
    policies = aggregation.get("policies")
    if not isinstance(policies, Mapping):
        return False, "debt aggregation policies are missing"
    lease_policy = str(policies.get("lease_liabilities") or "").lower()
    if "lease" not in lease_policy or "exclud" not in lease_policy:
        return False, "debt aggregation policies do not state lease-liability exclusion"
    description = str(aggregation.get("scope_description") or "").lower()
    if description and ("lease" not in description or "exclud" not in description):
        return False, "debt scope_description does not state lease-liability exclusion"
    return True, None


def _debt_value(component: Mapping[str, Any]) -> Decimal | None:
    raw = component.get("value_exact")
    if raw in (None, ""):
        raw = component.get("value")
    if raw in (None, ""):
        return None
    try:
        value = Decimal(str(raw))
    except Exception:  # noqa: BLE001 - malformed value is a structural failure
        return None
    return value if value.is_finite() else None


def _debt_reporting_scope(component: Mapping[str, Any]) -> str:
    for field_name in ("entity_scope", "reporting_scope", "reporting_entity_scope"):
        value = _normalise(component.get(field_name))
        if value:
            return value
    return ""


_DEBT_BORROWINGS_ROLE_ORDER = (
    "reported_total_debt",
    "long_term_debt_including_current",
    "long_term_debt_noncurrent",
    "current_maturities",
    "short_term_borrowings_aggregate",
    "commercial_paper",
    "other_short_term_borrowings",
)
_DEBT_BORROWINGS_ROLES = frozenset(_DEBT_BORROWINGS_ROLE_ORDER)
_DEBT_ROLE_LABELS = {
    "reported_total_debt": "reported total-debt",
    "long_term_debt_including_current": "long-term debt",
    "long_term_debt_noncurrent": "long-term noncurrent",
    "current_maturities": "current maturities",
    "short_term_borrowings_aggregate": "short-term borrowings",
    "other_short_term_borrowings": "other short-term borrowings",
    "commercial_paper": "commercial paper",
    "aggregate_including_leases": "lease-inclusive",
    "finance_lease_liability": "finance lease",
    "capital_lease_obligation": "capital lease",
    "operating_lease_liability": "operating lease",
}
_DEBT_LEASE_COMPONENT_ROLES = frozenset({
    "finance_lease_liability",
    "capital_lease_obligation",
    "operating_lease_liability",
})
_DEBT_ROLE_BASIS = {
    "reported_total_debt": "inclusive_aggregate",
    "long_term_debt_including_current": "inclusive_aggregate",
    "short_term_borrowings_aggregate": "inclusive_aggregate",
    "long_term_debt_noncurrent": "split_component",
    "current_maturities": "split_component",
    "other_short_term_borrowings": "split_component",
    "commercial_paper": "split_component",
    "aggregate_including_leases": "lease_inclusive_aggregate",
    "finance_lease_liability": "lease_component",
    "capital_lease_obligation": "lease_component",
    "operating_lease_liability": "lease_component",
}
# Complete splits: an aggregate role and the pair of component roles that decompose it.
_DEBT_COMPLETE_SPLITS: dict[str, tuple[str, str]] = {
    "long_term_debt_including_current": (
        "long_term_debt_noncurrent",
        "current_maturities",
    ),
    "short_term_borrowings_aggregate": (
        "commercial_paper",
        "other_short_term_borrowings",
    ),
}
# One reconciliation tree for included and excluded borrowings facts. Every aggregate
# node contains its listed children; the tree is the single source for containment,
# complete-split equality and partial-component bounds.
_DEBT_RECONCILIATION_TREE: dict[str, tuple[str, str]] = {
    "reported_total_debt": (
        "long_term_debt_including_current",
        "short_term_borrowings_aggregate",
    ),
    **{role: split for role, split in _DEBT_COMPLETE_SPLITS.items()},
}


def _debt_descendant_roles(role: str) -> frozenset[str]:
    descendants: set[str] = set()
    for child in _DEBT_RECONCILIATION_TREE.get(role, ()):
        descendants.add(child)
        descendants.update(_debt_descendant_roles(child))
    return frozenset(descendants)


_DEBT_CONTAINMENT: dict[str, frozenset[str]] = {
    role: _debt_descendant_roles(role) for role in _DEBT_RECONCILIATION_TREE
}
_DEBT_SPLIT_LABELS = {
    "long_term_debt_including_current": "long-term",
    "short_term_borrowings_aggregate": "short-term",
}
_DEBT_LEASE_TOTAL_KEY = "lease_inclusive_total"
_DEBT_LEASE_LONG_TERM_KEY = "lease_inclusive_long_term"
_DEBT_CANONICAL_ROLE_ORDER = {
    role: index
    for index, role in enumerate(
        _DEBT_BORROWINGS_ROLE_ORDER
        + (
            "aggregate_including_leases",
            "finance_lease_liability",
            "capital_lease_obligation",
            "operating_lease_liability",
        )
    )
}
_EXCLUDED_FAILURE_PREFIX = (
    "Debt aggregation consistency could not be established: excluded evidence is "
    "contradictory, incompatible, or has an unestablished containment relationship."
)


def _excluded_consistency_failure(
    reason: str,
    *,
    excluded_refs: Any = (),
    included_refs: Any = (),
) -> tuple[bool, str]:
    parts: list[str] = []
    included_list = sorted({str(ref) for ref in included_refs if ref})
    excluded_list = sorted({str(ref) for ref in excluded_refs if ref})
    if included_list:
        parts.append("included evidence " + ", ".join(included_list))
    if excluded_list:
        parts.append("excluded evidence " + ", ".join(excluded_list))
    detail = f"{_EXCLUDED_FAILURE_PREFIX} {reason}"
    if parts:
        detail += " (" + "; ".join(parts) + ")"
    return False, detail


def _debt_component_ref(component: Mapping[str, Any], role: str | None, index: int) -> str:
    evidence_id = str(component.get("evidence_id") or "").strip()
    return evidence_id or f"{role or 'component'}#{index}"


def _debt_metadata_mismatch(
    excluded: Mapping[str, Any],
    included: Mapping[str, Any],
    reporting_scope: str | None,
    *,
    right_label: str = "included",
) -> str | None:
    """Return why two debt evidence items cannot be reconciled."""
    left_period = _normalise(excluded.get("period_end"))
    right_period = _normalise(included.get("period_end"))
    if not left_period or not right_period:
        return "period_end is missing so period comparability cannot be established"
    if left_period != right_period:
        return (
            f"period_end {excluded.get('period_end')!r} is incompatible with {right_label} "
            f"period_end {included.get('period_end')!r}"
        )
    left_currency = _normalise(excluded.get("currency") or excluded.get("unit"))
    right_currency = _normalise(included.get("currency") or included.get("unit"))
    left_unit = _normalise(excluded.get("unit") or excluded.get("currency"))
    right_unit = _normalise(included.get("unit") or included.get("currency"))
    if not left_currency or not right_currency or not left_unit or not right_unit:
        return "currency or unit is missing so unit comparability cannot be established"
    if left_currency != right_currency or left_unit != right_unit:
        return (
            f"currency/unit {left_currency!r}/{left_unit!r} is incompatible with {right_label} "
            f"currency/unit {right_currency!r}/{right_unit!r}"
        )
    default_scope = _normalise(reporting_scope)
    left_scope = _debt_reporting_scope(excluded) or default_scope
    right_scope = _debt_reporting_scope(included) or default_scope
    if not left_scope or not right_scope:
        return "reporting scope is missing so scope comparability cannot be established"
    if left_scope != right_scope:
        return (
            f"reporting scope {left_scope!r} is incompatible with {right_label} reporting scope "
            f"{right_scope!r}"
        )
    left_accession = _normalise(excluded.get("accession_number") or excluded.get("accession"))
    right_accession = _normalise(included.get("accession_number") or included.get("accession"))
    if left_accession and right_accession:
        if left_accession != right_accession:
            return (
                f"accession {left_accession!r} is incompatible with {right_label} accession "
                f"{right_accession!r}"
            )
        return None
    if left_accession or right_accession:
        return (
            f"accession {left_accession or None!r} cannot be reconciled with {right_label} "
            f"accession {right_accession or None!r}"
        )
    identity_fields = ("document_id", "raw_doc_id", "source_document_id")
    left_ids = {
        _normalise(excluded.get(field_name))
        for field_name in identity_fields
        if _normalise(excluded.get(field_name))
    }
    right_ids = {
        _normalise(included.get(field_name))
        for field_name in identity_fields
        if _normalise(included.get(field_name))
    }
    if not (left_ids & right_ids):
        return "no common accession or document identity establishes source comparability"
    return None


def _lease_inclusive_kind(component: Mapping[str, Any]) -> str:
    """Classify a lease-inclusive aggregate as long-term, total or unknown."""
    source_concept = component.get("source_concept")
    if source_concept in (None, ""):
        return "unknown"
    token = _source_concept_token(source_concept)
    if token.startswith("longtermdebtand"):
        return "long_term"
    if token in {"debtandcapitalleaseobligations", "debtandfinanceleaseobligations"}:
        return "total"
    return "unknown"


def _debt_aggregation_excluded_consistent(
    included: Any,
    excluded: Any,
    reporting_scope: str | None = None,
) -> tuple[bool, str | None]:
    """Reconcile included and excluded debt evidence as one financial fact set.

    All facts share one reconciliation tree: reported total-debt contains long-term and
    short-term aggregates; those aggregates contain their complete splits. A node with
    both immediate children established requires exact equality; a node with incomplete
    non-overlapping children requires only that their sum does not exceed the node.
    Topmost established aggregates replace their descendants in parent sums, so an
    aggregate and its contained components are never counted twice. Lease-inclusive
    aggregates are explicit parent nodes with unknown containment rejected.
    """
    if excluded in (None, []):
        return True, None
    if not isinstance(excluded, list) or not all(isinstance(item, Mapping) for item in excluded):
        return _excluded_consistency_failure("debt excluded_components must be a list of objects")
    if not isinstance(included, list):
        return _excluded_consistency_failure("debt included_components must be a list")

    included_facts: list[dict[str, Any]] = []
    included_roles_seen: dict[str, str] = {}
    for index, component in enumerate(included):
        if not isinstance(component, Mapping):
            return _excluded_consistency_failure("an included debt component is not an object")
        role, role_detail = _debt_component_role(component)
        ref = _debt_component_ref(component, role, index)
        if role is None:
            return _excluded_consistency_failure(
                f"included debt component is structurally invalid: {role_detail}",
                included_refs=[ref],
            )
        if role in included_roles_seen:
            return _excluded_consistency_failure(
                f"duplicate included debt role {role!r}",
                included_refs=[included_roles_seen[role], ref],
            )
        if role not in _DEBT_BORROWINGS_ROLES:
            return _excluded_consistency_failure(
                f"included role {role!r} is outside the borrowings-only reconciliation basis",
                included_refs=[ref],
            )
        value = _debt_value(component)
        if value is None:
            return _excluded_consistency_failure(
                f"included {role} component has no valid numeric value",
                included_refs=[ref],
            )
        included_roles_seen[role] = ref
        included_facts.append(
            {
                "component": component,
                "role": role,
                "key": role,
                "value": value,
                "ref": ref,
                "side": "included",
            }
        )
    if not included_facts:
        return _excluded_consistency_failure(
            "no included borrowings component exists to reconcile excluded evidence"
        )
    included_refs_all = [fact["ref"] for fact in included_facts]

    excluded_facts: list[dict[str, Any]] = []
    for index, component in enumerate(excluded):
        role, role_detail = _debt_component_role(component)
        ref = _debt_component_ref(component, role, index)
        if role is None:
            return _excluded_consistency_failure(
                f"excluded debt component is structurally invalid: {role_detail}",
                excluded_refs=[ref],
                included_refs=included_refs_all,
            )
        if role not in _DEBT_ROLE_BASIS:
            return _excluded_consistency_failure(
                f"excluded role {role!r} has no reconciliation matrix row",
                excluded_refs=[ref],
                included_refs=included_refs_all,
            )
        value = _debt_value(component)
        if value is None:
            return _excluded_consistency_failure(
                f"excluded {role} component has no valid numeric value",
                excluded_refs=[ref],
                included_refs=included_refs_all,
            )
        key = role
        if role == "aggregate_including_leases":
            lease_kind = _lease_inclusive_kind(component)
            if lease_kind == "unknown":
                return _excluded_consistency_failure(
                    f"excluded lease-inclusive aggregate {value} has an unestablished "
                    f"containment relationship: source_concept "
                    f"{component.get('source_concept')!r} does not identify total or "
                    f"long-term debt",
                    excluded_refs=[ref],
                    included_refs=included_refs_all,
                )
            key = (
                _DEBT_LEASE_TOTAL_KEY
                if lease_kind == "total"
                else _DEBT_LEASE_LONG_TERM_KEY
            )
        excluded_facts.append(
            {
                "component": component,
                "role": role,
                "key": key,
                "value": value,
                "ref": ref,
                "side": "excluded",
            }
        )

    def fact_sort_key(fact: Mapping[str, Any]) -> tuple[int, str, str, str]:
        return (
            _DEBT_CANONICAL_ROLE_ORDER.get(str(fact["role"]), 99),
            str(fact["key"]),
            str(fact["side"]),
            str(fact["ref"]),
        )

    included_sorted = sorted(included_facts, key=fact_sort_key)
    excluded_sorted = sorted(excluded_facts, key=fact_sort_key)

    def fact_label(fact: Mapping[str, Any]) -> str:
        if fact["role"] == "aggregate_including_leases":
            if fact["key"] == _DEBT_LEASE_TOTAL_KEY:
                return "lease-inclusive total-debt aggregate"
            return "lease-inclusive long-term aggregate"
        return _DEBT_ROLE_LABELS.get(str(fact["role"]), str(fact["role"]))

    # Every pair in the pooled evidence set must be comparable. Cross-set pairs are
    # checked first so incompatible excluded descriptions name the included reference.
    for excluded_fact in excluded_sorted:
        for included_fact in included_sorted:
            mismatch = _debt_metadata_mismatch(
                excluded_fact["component"],
                included_fact["component"],
                reporting_scope,
            )
            if mismatch is not None:
                return _excluded_consistency_failure(
                    f"excluded {fact_label(excluded_fact)} cannot be compared with included "
                    f"{fact_label(included_fact)}: {mismatch}",
                    excluded_refs=[excluded_fact["ref"]],
                    included_refs=[included_fact["ref"]],
                )
    for left_index, left in enumerate(excluded_sorted):
        for right in excluded_sorted[left_index + 1 :]:
            mismatch = _debt_metadata_mismatch(
                left["component"],
                right["component"],
                reporting_scope,
                right_label="excluded",
            )
            if mismatch is not None:
                return _excluded_consistency_failure(
                    f"excluded {fact_label(left)} cannot be reconciled with excluded "
                    f"{fact_label(right)}: {mismatch}",
                    excluded_refs=[left["ref"], right["ref"]],
                    included_refs=included_refs_all,
                )
    for left_index, left in enumerate(included_sorted):
        for right in included_sorted[left_index + 1 :]:
            mismatch = _debt_metadata_mismatch(
                left["component"],
                right["component"],
                reporting_scope,
                right_label="included",
            )
            if mismatch is not None:
                return _excluded_consistency_failure(
                    f"included {fact_label(left)} cannot be reconciled with included "
                    f"{fact_label(right)}: {mismatch}",
                    included_refs=[left["ref"], right["ref"]],
                )

    facts_by_key: dict[str, list[dict[str, Any]]] = {}
    for fact in sorted(included_facts + excluded_facts, key=fact_sort_key):
        facts_by_key.setdefault(str(fact["key"]), []).append(fact)

    def key_sort_order(key: str) -> tuple[int, str]:
        role = str(facts_by_key[key][0]["role"])
        return (_DEBT_CANONICAL_ROLE_ORDER.get(role, 99), key)

    values_by_key: dict[str, Decimal] = {}
    for key in sorted(facts_by_key, key=key_sort_order):
        facts = facts_by_key[key]
        distinct = sorted({fact["value"] for fact in facts})
        if len(distinct) > 1:
            excluded_values = sorted(
                {fact["value"] for fact in facts if fact["side"] == "excluded"}
            )
            included_values = sorted(
                {fact["value"] for fact in facts if fact["side"] == "included"}
            )
            role = str(facts[0]["role"])
            name = "lease-inclusive aggregate" if key.startswith("lease_inclusive") else role
            excluded_refs = [fact["ref"] for fact in facts if fact["side"] == "excluded"]
            if len(excluded_values) > 1:
                values_text = sorted(str(value) for value in excluded_values)
                return _excluded_consistency_failure(
                    f"excluded {name} components carry conflicting values {values_text}",
                    excluded_refs=excluded_refs,
                    included_refs=included_refs_all,
                )
            if excluded_values and included_values:
                excluded_fact = next(
                    fact
                    for fact in facts
                    if fact["side"] == "excluded" and fact["value"] == excluded_values[0]
                )
                included_fact = next(
                    fact
                    for fact in facts
                    if fact["side"] == "included" and fact["value"] == included_values[0]
                )
                return _excluded_consistency_failure(
                    f"excluded {name} value {excluded_fact['value']} contradicts included "
                    f"{name} value {included_fact['value']} for the same role",
                    excluded_refs=[excluded_fact["ref"]],
                    included_refs=[included_fact["ref"]],
                )
            included_text = sorted(str(value) for value in included_values)
            return _excluded_consistency_failure(
                f"included {name} components carry conflicting values {included_text}",
                excluded_refs=excluded_refs,
                included_refs=[fact["ref"] for fact in facts if fact["side"] == "included"],
            )
        values_by_key[key] = distinct[0]

    included_total = sum(
        (values_by_key[role] for role in included_roles_seen),
        Decimal("0"),
    )

    def branch_evidence(role: str) -> dict[str, Any] | None:
        """Return a branch value and completeness without double counting overlaps."""
        if role in values_by_key:
            return {
                "value": values_by_key[role],
                "complete": True,
                "facts": list(facts_by_key[role]),
            }
        children = _DEBT_RECONCILIATION_TREE.get(role)
        if not children:
            return None
        results = [branch_evidence(child) for child in children]
        present = [result for result in results if result is not None]
        if not present:
            return None
        branch_facts: list[dict[str, Any]] = []
        seen_facts: set[tuple[str, str, str]] = set()
        for result in present:
            assert result is not None
            for fact in result["facts"]:
                marker = (str(fact["side"]), str(fact["ref"]), str(fact["key"]))
                if marker not in seen_facts:
                    seen_facts.add(marker)
                    branch_facts.append(fact)
        total = sum(
            (result["value"] for result in present),
            Decimal("0"),
        )
        complete = all(result is not None and result["complete"] for result in results)
        return {"value": total, "complete": complete, "facts": branch_facts}

    def fail_facts(
        reason: str,
        facts: list[Mapping[str, Any]],
        *,
        include_all_included: bool = False,
    ) -> tuple[bool, str]:
        included_refs = {
            str(fact["ref"]) for fact in facts if fact["side"] == "included"
        }
        excluded_refs = {
            str(fact["ref"]) for fact in facts if fact["side"] == "excluded"
        }
        if include_all_included:
            included_refs.update(included_refs_all)
        return _excluded_consistency_failure(
            reason,
            excluded_refs=sorted(excluded_refs),
            included_refs=sorted(included_refs),
        )

    # A directly reported total-debt aggregate is an alternative representation of the
    # certificate's established borrowings-only total and must equal it.
    total_facts = facts_by_key.get("reported_total_debt", [])
    if total_facts:
        reported_total = values_by_key["reported_total_debt"]
        if reported_total != included_total:
            excluded_totals = [
                fact for fact in total_facts if fact["side"] == "excluded"
            ]
            if excluded_totals:
                return fail_facts(
                    f"excluded reported_total_debt value {reported_total} contradicts "
                    f"included borrowings-only total {included_total} as an equivalent "
                    f"total-debt representation",
                    excluded_totals,
                    include_all_included=True,
                )
            return fail_facts(
                f"included reported_total_debt value {reported_total} contradicts "
                f"borrowings-only total {included_total}",
                list(total_facts),
            )

    def aggregate_failure(
        role: str,
        aggregate_value: Decimal,
        aggregate_facts: list[Mapping[str, Any]],
        *,
        force_included_side: bool = False,
    ) -> tuple[bool, str] | None:
        children = _DEBT_RECONCILIATION_TREE[role]
        child_results = [branch_evidence(child) for child in children]
        if all(result is None for result in child_results):
            return None
        child_facts: list[dict[str, Any]] = []
        seen_facts: set[tuple[str, str, str]] = set()
        for result in child_results:
            if result is None:
                continue
            for fact in result["facts"]:
                marker = (str(fact["side"]), str(fact["ref"]), str(fact["key"]))
                if marker not in seen_facts:
                    seen_facts.add(marker)
                    child_facts.append(fact)
        total = sum(
            (result["value"] for result in child_results if result is not None),
            Decimal("0"),
        )
        complete = all(
            result is not None and result["complete"] for result in child_results
        )
        aggregate_side = (
            "included"
            if force_included_side
            or any(fact["side"] == "included" for fact in aggregate_facts)
            else "excluded"
        )
        label = _DEBT_ROLE_LABELS.get(role, role)
        involved = list(aggregate_facts) + child_facts
        if complete:
            if total == aggregate_value:
                return None
            child_sides = {str(fact["side"]) for fact in child_facts}
            if aggregate_side == "included" and child_sides == {"excluded"}:
                split_description = "excluded complete split"
            elif aggregate_side == "excluded" and child_sides == {"included"}:
                split_label = _DEBT_SPLIT_LABELS.get(role, "")
                split_description = f"included complete {split_label} split".strip()
            elif aggregate_side == "excluded" and child_sides == {"excluded"}:
                split_description = "excluded complete split"
            else:
                split_description = "complete split"
            pieces: list[str] = []
            for child, result in zip(children, child_results):
                assert result is not None
                child_label = " ".join(_DEBT_ROLE_LABELS.get(child, child).split())
                pieces.append(f"{child_label} {result['value']}")
            expression = " + ".join(pieces)
            aggregate_word = "included" if aggregate_side == "included" else "excluded"
            return fail_facts(
                f"{aggregate_word} {label} aggregate {aggregate_value} contradicts "
                f"{split_description} {expression} = {total}",
                involved,
                include_all_included=role == "reported_total_debt",
            )
        if total <= aggregate_value:
            return None
        if aggregate_side == "included":
            return fail_facts(
                f"contained components total {total} exceeds included {label} aggregate "
                f"{aggregate_value}",
                involved,
                include_all_included=role == "reported_total_debt",
            )
        return fail_facts(
            f"excluded {label} aggregate {aggregate_value} is smaller than contained "
            f"components total {total} it contains",
            involved,
        )

    # Check each established borrowing aggregate against its children bottom-up, then
    # reconcile the certificate's total-debt root against the pooled branches.
    for role in (
        "short_term_borrowings_aggregate",
        "long_term_debt_including_current",
    ):
        if role not in values_by_key:
            continue
        failure = aggregate_failure(role, values_by_key[role], facts_by_key[role])
        if failure is not None:
            return failure
    failure = aggregate_failure(
        "reported_total_debt",
        included_total,
        facts_by_key.get("reported_total_debt", []),
        force_included_side=True,
    )
    if failure is not None:
        return failure

    lease_total_facts = facts_by_key.get(_DEBT_LEASE_TOTAL_KEY, [])
    lease_long_term_facts = facts_by_key.get(_DEBT_LEASE_LONG_TERM_KEY, [])
    if lease_total_facts and lease_long_term_facts:
        lease_total = values_by_key[_DEBT_LEASE_TOTAL_KEY]
        lease_long_term = values_by_key[_DEBT_LEASE_LONG_TERM_KEY]
        if lease_total < lease_long_term:
            return fail_facts(
                f"excluded lease-inclusive total aggregate {lease_total} is smaller than "
                f"contained long-term lease-inclusive aggregate {lease_long_term}",
                lease_total_facts + lease_long_term_facts,
                include_all_included=True,
            )
    if lease_total_facts:
        lease_total = values_by_key[_DEBT_LEASE_TOTAL_KEY]
        if lease_total < included_total:
            return fail_facts(
                f"excluded lease-inclusive aggregate {lease_total} is smaller than included "
                f"borrowings-only total {included_total} it contains",
                lease_total_facts,
                include_all_included=True,
            )
    if lease_long_term_facts:
        lease_long_term = values_by_key[_DEBT_LEASE_LONG_TERM_KEY]
        lt_branch = branch_evidence("long_term_debt_including_current")
        if lt_branch is None:
            return fail_facts(
                f"excluded long-term lease-inclusive aggregate {lease_long_term} has an "
                f"unestablished containment relationship with the included basis: no "
                f"included long-term borrowing amount is available",
                lease_long_term_facts,
                include_all_included=True,
            )
        if lease_long_term < lt_branch["value"]:
            lt_is_included = any(
                fact["side"] == "included" for fact in lt_branch["facts"]
            )
            borrowed_description = (
                "included long-term borrowings"
                if lt_is_included
                else "long-term borrowings"
            )
            return fail_facts(
                f"excluded long-term lease-inclusive aggregate {lease_long_term} is smaller "
                f"than {borrowed_description} {lt_branch['value']} it contains",
                lease_long_term_facts + list(lt_branch["facts"]),
                include_all_included=True,
            )

    return True, None

def _instant(value: Any) -> datetime | None:
    """Parse offset-aware ISO timestamps to UTC before comparison."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def resolve_operator(payload: Mapping[str, Any]) -> str | None:
    """The operator is a fact the certificate states; never infer it from prose."""
    requirement = payload.get("normalized_requirement")
    if not isinstance(requirement, Mapping):
        requirement = {}
    candidate = str(requirement.get("operator") or "")
    if candidate in OPERATORS:
        return candidate
    computation = payload.get("typed_computation")
    if not isinstance(computation, Mapping):
        computation = {}
    candidate = str(computation.get("operator") or "")
    if candidate in OPERATORS:
        return candidate
    answer_type = str(computation.get("answer_type")
                      or (payload.get("result") or {}).get("answer_type") or "")
    return _ANSWER_TYPE_OPERATOR.get(answer_type)


def _table_from_snapshot(payload: bytes,
                        table_sha256: str) -> tuple[list[list[str]] | None, str | None]:
    """Locate the source table inside the original document by content hash, not position."""
    rows, _units, _index = _table_unit_from_snapshot(payload, table_sha256)
    if rows is None:
        return None, "table_not_found_in_source_bytes"
    return rows, None


def _table_unit_from_snapshot(payload: bytes, table_sha256: str
                              ) -> tuple[list[list[str]] | None,
                                         list[dict[str, Any]], int | None]:
    from .knowledge import extract_units

    units = extract_units(payload.decode("utf-8", errors="replace"))
    for index, unit in enumerate(units):
        if unit.get("kind") != "table":
            continue
        digest = hashlib.sha256(str(unit.get("body") or "").encode("utf-8")).hexdigest()
        if digest == table_sha256:
            return list(unit.get("rows") or []), units, index
    return None, units, None


_SNAPSHOT_MARKER_CELL = re.compile(
    r"^\s*(?:\(\s*(?:[a-z]{1,2}|\d{1,2})\s*\)|(?:[a-z]{1,2}|\d{1,2})[.)]|"
    r"[*\u2020\u2021]+)\s*$", re.IGNORECASE)
_SNAPSHOT_NOTE_LEADING = re.compile(
    r"^\s*(?:note\s+[a-z0-9]{1,2}\b|\(\s*(?:[a-z]{1,2}|\d{1,2})\s*\)|"
    r"(?:[a-z]{1,2}|\d{1,2})[.)]\s|[*\u2020\u2021]+\s)", re.IGNORECASE)
_SNAPSHOT_NOTE_DEFINITION = re.compile(
    r"^\s*(?:note\s+)?(?:\(\s*([a-z]{1,2}|\d{1,2})\s*\)|([a-z]{1,2}|\d{1,2})[.):]|"
    r"([*\u2020\u2021]+))\s*(?:[:.\-\u2013\u2014]\s*)?(.*)$", re.IGNORECASE)


def _snapshot_note_definition(text: str) -> tuple[str, str] | None:
    match = _SNAPSHOT_NOTE_DEFINITION.match(text)
    if not match:
        return None
    raw_marker = match.group(1) or match.group(2) or match.group(3) or ""
    marker = raw_marker.lower() if raw_marker.isalnum() else raw_marker
    content = " ".join((match.group(4) or "").split())
    return (marker, content) if marker else None


def _snapshot_footnote_entries(units: list[dict[str, Any]], table_index: int,
                               rows: list[list[str]]) -> list[dict[str, str]]:
    """Reconstruct footnote text and its printed location from the trusted snapshot alone."""
    entries: list[dict[str, str]] = []
    for row_index, row in enumerate(rows):
        cells = [" ".join(str(cell).split()) for cell in row]
        cells = [cell for cell in cells if cell]
        if not cells:
            continue
        note_text: str | None = None
        if len(cells) >= 2 and _SNAPSHOT_MARKER_CELL.fullmatch(cells[0]):
            content = " ".join(cells[1:])
            if re.search(r"[A-Za-z]", content):
                note_text = f"{cells[0]} {content}"
        else:
            combined = " ".join(cells)
            if _SNAPSHOT_NOTE_LEADING.match(combined) and re.search(r"[A-Za-z]{2,}", combined):
                note_text = combined
        if note_text:
            parsed = _snapshot_note_definition(note_text)
            if parsed and parsed[1]:
                entries.append({"marker": parsed[0], "text": parsed[1],
                                "location": f"table_row:{row_index}"})
    for offset in range(table_index + 1, min(len(units), table_index + 9)):
        unit = units[offset]
        if unit.get("kind") != "paragraph":
            break
        body = " ".join(str(unit.get("body") or "").split())
        if _SNAPSHOT_NOTE_LEADING.match(body) and re.search(r"[A-Za-z]{2,}", body):
            parsed = _snapshot_note_definition(body)
            if parsed and parsed[1]:
                entries.append({"marker": parsed[0], "text": parsed[1],
                                "location": f"paragraph:{offset}"})
            continue
        break
    return entries


def _snapshot_scale_currency(units: list[dict[str, Any]], table_index: int,
                             rows: list[list[str]]) -> tuple[int | None, str | None, str]:
    candidates: list[str] = []
    caption = str(units[table_index].get("caption") or "").strip()
    if caption:
        candidates.append(caption)
    for offset in range(table_index - 1, max(-1, table_index - 5), -1):
        unit = units[offset]
        if unit.get("kind") == "table":
            break
        body = " ".join(str(unit.get("body") or "").split())
        if body:
            candidates.append(body)
    for row in rows[:3]:
        cells = [" ".join(str(cell).split()) for cell in row]
        cells = [cell for cell in cells if cell]
        if not cells:
            continue
        if _SNAPSHOT_MARKER_CELL.fullmatch(cells[0]):
            continue
        candidates.append(" ".join(cells))
    scale_words = re.compile(
        r"\b(thousand|thousands|million|millions|billion|billions|mm|bn)\b|"
        r"\(\s*000s?\s*\)", re.IGNORECASE)
    powers = {"thousand": 3, "thousands": 3, "million": 6, "millions": 6,
              "billion": 9, "billions": 9, "mm": 6, "bn": 9}
    selected = next((candidate for candidate in candidates
                     if scale_words.search(candidate)), None)
    if selected is None:
        return None, None, "scale_undetected"
    found: set[int] = set()
    for match in scale_words.finditer(selected):
        word = (match.group(1) or "000").lower()
        found.add(powers.get(word, 3))
    if len(found) > 1:
        return None, None, "conflicting_units"
    scale = next(iter(found))
    lowered = selected.lower()
    currencies: set[str] = set()
    if "$" in lowered or "usd" in lowered or "u.s. dollar" in lowered:
        currencies.add("USD")
    if "€" in lowered or "eur" in lowered:
        currencies.add("EUR")
    if "£" in lowered or "gbp" in lowered:
        currencies.add("GBP")
    if len(currencies) > 1:
        return None, None, "conflicting_currencies"
    return scale, next(iter(currencies)) if currencies else None, "detected"


def _snapshot_entity_scope(units: list[dict[str, Any]], table_index: int,
                           rows: list[list[str]]) -> str:
    """Reconstruct reporting scope from the snapshot title, caption and table content."""
    from .statement_scope import classify

    for row in rows[:3]:
        for text in row[:3]:
            found = classify(str(text))
            if found.family not in {"unknown", "note"}:
                return found.scope
    caption = str(units[table_index].get("caption") or "").strip()
    if caption:
        found = classify(caption)
        if found.family != "unknown":
            return found.scope
    for offset in range(table_index - 1, max(-1, table_index - 5), -1):
        unit = units[offset]
        if unit.get("kind") == "table":
            break
        texts = [str(unit.get("heading") or "")]
        for line in str(unit.get("body") or "").splitlines()[:8]:
            if 0 < len(line) <= 130 and not line.rstrip().endswith((".", ";", ":")):
                texts.append(line)
        for text in texts:
            found = classify(text)
            if found.family not in {"unknown", "note"}:
                return found.scope
    return "unknown"


def _snapshot_period_context(units: list[dict[str, Any]], table_index: int,
                             rows: list[list[str]], row_index: int,
                             column_index: int) -> str:
    extras: list[str] = []
    caption = str(units[table_index].get("caption") or "").strip()
    if caption:
        extras.append(caption)
    for offset in range(table_index - 1, max(-1, table_index - 3), -1):
        unit = units[offset]
        if unit.get("kind") == "table":
            break
        body = " ".join(str(unit.get("body") or "").split())
        if body and len(body) <= 130:
            extras.append(body)
    return printed_period_context(rows, row_index, *extras)


def _snapshot_period(rows: list[list[str]], row_index: int, column_index: int) -> str | None:
    header: list[str] | None = None
    best_key = (0, 0)
    for index in range(0, min(row_index, len(rows))):
        cells = [str(cell) for cell in rows[index]]
        years = {year for cell in cells for year in _YEAR.findall(cell)}
        key = (len(years), len(cells))
        if years and key > best_key:
            header, best_key = cells, key
    if header is None:
        return None
    if column_index < len(header):
        years = set(_YEAR.findall(header[column_index]))
        if len(years) == 1:
            return next(iter(years))
    header_years: list[str] = []
    for cell in header:
        header_years.extend(_YEAR.findall(cell))
    if row_index >= len(rows):
        return None
    numeric_columns: list[int] = []
    for column in range(1, len(rows[row_index])):
        try:
            parse_printed(str(rows[row_index][column]))
        except VerificationError:
            continue
        numeric_columns.append(column)
    if (len(header_years) == len(set(header_years)) == len(numeric_columns)
            and column_index in numeric_columns):
        return header_years[numeric_columns.index(column_index)]
    return None


def verify_payload(payload: Mapping[str, Any], *, evidence: TrustedEvidence | None = None,
                   trusted_sources: Mapping[str, Mapping[str, Any]] | None = None
                   ) -> dict[str, Any]:
    """Verify a certificate payload and return a machine-readable report."""
    if not isinstance(payload, Mapping):
        report = VerificationReport(level=VerificationLevel.INVALID, certificate_fingerprint=None)
        report.add("structure", False, "certificate is not an object")
        return report.as_dict()
    report = VerificationReport(
        level=VerificationLevel.INVALID,
        certificate_fingerprint=str(payload.get("certificate_fingerprint") or "") or None,
    )
    if not report.add("schema", payload.get("schema") == SCHEMA,
                      f"expected {SCHEMA}, found {payload.get('schema')!r}"):
        return report.as_dict()
    body = {key: value for key, value in payload.items() if key != "certificate_fingerprint"}
    actual = fingerprint(body)
    if not report.add("certificate_fingerprint", actual == payload.get("certificate_fingerprint"),
                      None if actual == payload.get("certificate_fingerprint")
                      else f"recomputed {actual}"):
        return report.as_dict()

    bindings = list(payload.get("input_bindings") or [])
    if not report.add("bindings", bool(bindings), "no input bindings"):
        return report.as_dict()
    if not report.add("binding_objects", all(isinstance(b, Mapping) for b in bindings),
                      "all input bindings must be objects"):
        return report.as_dict()
    operator = resolve_operator(payload)
    if not report.add("operator", operator in OPERATORS,
                      f"cannot resolve operator from {payload.get('normalized_requirement')!r}"):
        return report.as_dict()
    assert operator is not None
    expected_inputs = {"lookup": 1, "percentage_change": 2, "ratio": 2, "margin": 2}
    if operator in expected_inputs and not report.add(
            "binding_count", len(bindings) == expected_inputs[operator],
            f"{operator} needs {expected_inputs[operator]} inputs, certificate has {len(bindings)}"):
        return report.as_dict()

    # The displayed answer is a signed claim too. A certificate may only carry the fields the
    # schema makes mandatory; deleting one is a schema violation, not a reason to skip its check.
    result = payload.get("result")
    if not isinstance(result, Mapping):
        report.add("result_object", False, "result is not an object")
        return report.as_dict()
    missing = [name for name in MANDATORY_RESULT_FIELDS if name not in result]
    if not report.add("result_fields_present", not missing, missing):
        return report.as_dict()

    # Compare actual instants, not strings: +00:00 and Z sort differently.
    cutoff = payload.get("information_cutoff")
    cutoff_instant = _instant(cutoff)
    if cutoff_instant is None:
        report.add("cutoff_valid", False, "an explicit offset-aware ISO cutoff is required")
        return report.as_dict()
    for index, binding in enumerate(bindings):
        available = binding.get("availability_time")
        if not report.add(f"availability_present_{index}", bool(available),
                          "binding has no availability time"):
            return report.as_dict()
        available_instant = _instant(available)
        if available_instant is None:
            report.add(f"availability_valid_{index}", False,
                       f"invalid or timezone-naive availability timestamp: {available!r}")
            return report.as_dict()
        if not report.add(f"not_future_evidence_{index}",
                          available_instant <= cutoff_instant,
                          f"available {available} after cutoff {cutoff}"):
            return report.as_dict()
        scale = binding.get("scale")
        if not report.add(f"scale_present_{index}",
                          type(scale) is int and -12 <= scale <= 18,
                          "scale must be an integer exponent between -12 and 18"):
            return report.as_dict()

    # Scale compatibility across operands is a precondition of the arithmetic, not a label on the
    # answer. A ratio, margin or percentage change of printed values is economically meaningless
    # when one operand is printed in thousands and another in millions, even though every printed
    # number and every source pin agrees. The production engine refuses that before computing;
    # this verifier must reach the same conclusion from its own evidence instead of trusting the
    # producer's earlier unit check. Checking it once here, before any operator branch, also keeps
    # a scaled result (``total``) from depending on whether it carries an economic amount.
    scales = {binding.get("scale") for binding in bindings}
    if not report.add("binding_scale_consistent", len(scales) == 1 and None not in scales,
                      f"input scales {sorted(str(scale) for scale in scales)} must agree"):
        return report.as_dict()

    # Each binding's numeric value must be the parse of its own printed raw text.
    for index, binding in enumerate(bindings):
        raw_text = str(binding.get("raw") or "")
        try:
            parsed_printed = parse_printed(raw_text)
        except VerificationError as exc:
            report.add(f"binding_value_{index}", False, str(exc))
            return report.as_dict()
        claimed_value = binding.get("value")
        try:
            value_ok = claimed_value is not None and Fraction(str(claimed_value)) == parsed_printed
        except (ValueError, ZeroDivisionError):
            value_ok = False
        if not report.add(f"binding_value_{index}", value_ok,
                          f"claimed {claimed_value!r}, printed value parses to {parsed_printed}"):
            return report.as_dict()

    # Footnote annotations are part of the evidence contract. A certificate may not strip a
    # marker from raw text, drop its references/content, or present an unresolved qualifier as
    # an answered value. Declared content is classified fail-closed independently of the
    # certificate's own status fields; source verification later reconstructs it from the
    # trusted snapshot rather than trusting these declarations.
    lone_footnote_marks = []
    for index, binding in enumerate(bindings):
        raw_text = str(binding.get("raw") or "")
        associated_markers = cell_footnote_markers(
            raw_text, str(binding.get("row_label") or ""),
            str(binding.get("column_label") or ""))
        declared = binding.get("footnotes")
        declared_markers = ([str(marker).lower() for marker in declared]
                            if isinstance(declared, list) else [])
        content = binding.get("footnote_content")
        content_entries = (content if isinstance(content, list)
                           and all(isinstance(item, Mapping) for item in content) else None)
        if associated_markers:
            lone_footnote_marks.append(True)
            if not report.add(f"declared_footnote_references_{index}",
                              declared_markers == associated_markers,
                              f"associated markers {associated_markers!r}, "
                              f"certificate claims {declared!r}"):
                return report.as_dict()
            content_ok = content_entries is not None
            if content_ok:
                content_markers = [str(item.get("marker") or "").lower()
                                   for item in content_entries]
                content_ok = (content_markers == associated_markers and
                              all(str(item.get("text") or "").strip()
                                  for item in content_entries))
            if not report.add(f"declared_footnote_content_{index}", content_ok,
                              "footnote references lack associated content"):
                return report.as_dict()
            definitions: dict[str, str] = {}
            for item in content_entries or []:
                marker = str(item.get("marker") or "").lower()
                text = _normalise(item.get("text"))
                if marker and marker not in definitions:
                    definitions[marker] = text
            _expected, _missing, expected_status, expected_supported, expected_reason = (
                assess_footnotes(
                    associated_markers, definitions, scale=binding.get("scale"),
                    period=str(binding.get("period") or "") or None,
                    currency=binding.get("currency"),
                    row_label=str(binding.get("row_label") or ""),
                    entity_scope=str(binding.get("entity_scope") or "") or None,
                    raw=raw_text,
                    period_context=" ".join(str(binding.get(name) or "")
                                            for name in ("statement_title", "column_label"))))
            interpretation_ok = (expected_status == "resolved" and expected_supported
                                 and binding.get("footnote_status") == "resolved"
                                 and binding.get("interpretation_supported") is True)
            if not report.add(f"declared_footnote_interpretation_supported_{index}",
                              interpretation_ok,
                              f"independent classification {expected_status!r}"
                              f"/{expected_reason!r}, declared status "
                              f"{binding.get('footnote_status')!r}, supported "
                              f"{binding.get('interpretation_supported')!r}"):
                return report.as_dict()
        elif declared_markers:
            report.add(f"declared_footnote_references_{index}", False,
                       "certificate carries footnote references but raw text prints no marker")
            return report.as_dict()
        elif content_entries:
            report.add(f"declared_footnote_content_{index}", False,
                       "certificate carries footnote content but no printed references")
            return report.as_dict()

    # Arithmetic over the inputs the certificate carries.
    raws = [str(binding.get("raw") or "") for binding in bindings]
    try:
        computed = compute(operator, raws)
    except VerificationError as exc:
        report.add("independent_arithmetic", False, str(exc))
        return report.as_dict()
    try:
        raw_places = result.get("display_places")
        places = 2 if raw_places is None else int(raw_places)
    except (TypeError, ValueError, OverflowError):
        report.add("display_places_valid", False, "display precision is not an integer")
        return report.as_dict()
    if not 0 <= places <= 12:
        report.add("display_places_valid", False, "display precision outside 0..12")
        return report.as_dict()
    displayed = round_half_up(computed, places=places)
    report.recomputed_value = str(displayed)
    report.method = "fraction_reimplementation_v2"
    claimed = result.get("value")
    try:
        agrees = claimed is not None and Decimal(str(claimed)) == displayed
    except Exception:  # noqa: BLE001 - non-numeric claim is a failure, not a crash
        agrees = False
    if not report.add("independent_arithmetic", agrees,
                      None if agrees else f"claimed {claimed!r} recomputed {displayed}"):
        return report.as_dict()

    # ``value_exact`` is mandatory: a certificate that drops the exact value is asking the
    # verifier to trust the rounded display string alone.
    exact = result.get("value_exact")
    if exact is None:
        report.add("exact_result_present", False, "value_exact is missing")
        return report.as_dict()
    try:
        exact_agrees = Fraction(str(exact)) == computed
    except (ValueError, ZeroDivisionError):
        exact_agrees = False
    if not report.add("exact_result", exact_agrees,
                      None if exact_agrees else f"claimed {exact} recomputed {computed}"):
        return report.as_dict()

    dimensionless = operator in _DIMENSIONLESS
    economic = result.get("economic_amount")
    # A scaled result must carry a scaled amount that follows from the exact value and the
    # recorded scale; a dimensionless result must declare null rather than invent one. A resigned
    # certificate that changes the scale passes the arithmetic check above; this catches it.
    if dimensionless:
        if not report.add("economic_amount_not_applicable", economic is None,
                          f"dimensionless {operator} must not carry {economic!r}"):
            return report.as_dict()
    elif economic is None:
        report.add("economic_amount_present", False,
                   f"scaled {operator} requires an economic amount")
        return report.as_dict()
    else:
        scale = int(next(iter(scales)))
        expected_amount = Decimal(computed.numerator) / Decimal(computed.denominator) \
            * (Decimal(10) ** scale)
        if not report.add("economic_amount",
                          Decimal(str(economic)) == expected_amount,
                          f"claimed {economic}, expected {expected_amount}"):
            return report.as_dict()

    # --- displayed result metadata must agree with the verified inputs --------------------
    # These checks are internal consistency, so they apply at every level. They stop a resigning
    # attacker from leaving authentic bindings in place while relabelling the displayed answer.
    periods = [str(binding.get("period") or "") for binding in bindings]
    if operator == "percentage_change":
        shape_ok = len(periods) == 2 and periods[0] != periods[1]
        expected_period = f"{periods[0]} vs {periods[1]}"
    else:
        shape_ok = len(set(periods)) == 1
        expected_period = periods[0]
    if not report.add("binding_period_shape", shape_ok, periods):
        return report.as_dict()
    claimed_period = _normalise(result.get("period"))
    if not report.add("result_period", claimed_period == _normalise(expected_period),
                      f"claimed {result.get('period')!r}, inputs give {expected_period!r}"):
        return report.as_dict()

    currencies = {_normalise(binding.get("currency")) for binding in bindings}
    if not report.add("binding_currency_consistent", len(currencies) == 1,
                      sorted(currencies)):
        return report.as_dict()
    pinned_currency = next(iter(currencies))
    if not report.add("result_currency",
                      _normalise(result.get("currency")) == pinned_currency,
                      f"claimed {result.get('currency')!r}, inputs carry "
                      f"{pinned_currency or None!r}"):
        return report.as_dict()

    # A dimensionless result is not scaled, and its unit kind is the answer type; a scaled result
    # inherits the binding's exponent and currency attribution.
    unit = result.get("unit")
    if not isinstance(unit, Mapping):
        report.add("result_unit", False, "unit is not an object")
        return report.as_dict()
    expected_scale = 0 if dimensionless else int(next(iter(scales)))
    if not report.add("result_unit_scale", unit.get("scale") == expected_scale,
                      f"claimed {unit.get('scale')!r}, inputs give {expected_scale}"):
        return report.as_dict()
    expected_kind = _UNIT_KIND[operator] if dimensionless else pinned_currency
    if not report.add("result_unit_kind", _normalise(unit.get("kind")) == _normalise(expected_kind),
                      f"claimed {unit.get('kind')!r}, expected {expected_kind!r}"):
        return report.as_dict()

    # The requirement, the compiled computation, the concept list, the reporting scope and the
    # displayed result must describe the same operation. This is consistency, not semantics: it
    # cannot show that the concept or period is the economically correct reading.
    requirement = payload.get("normalized_requirement")
    computation = payload.get("typed_computation")
    if not report.add("requirement_objects",
                      isinstance(requirement, Mapping) and isinstance(computation, Mapping),
                      "normalized_requirement and typed_computation must be objects"):
        return report.as_dict()
    assert isinstance(requirement, Mapping) and isinstance(computation, Mapping)
    if not report.add("operator_agreement",
                      requirement.get("operator") == computation.get("operator") == operator,
                      f"requirement {requirement.get('operator')!r}, computation "
                      f"{computation.get('operator')!r}, resolved {operator!r}"):
        return report.as_dict()
    aggregation = computation.get("aggregation")
    is_aggregation = isinstance(aggregation, Mapping)
    if is_aggregation:
        included_components = aggregation.get("included_components")
        aggregation_ok = (
            isinstance(included_components, list)
            and len(included_components) == len(bindings)
            and bool(aggregation.get("rationale"))
            and isinstance(aggregation.get("policies"), Mapping)
            and bool(aggregation.get("policies"))
            and _normalise(aggregation.get("metric")) == _normalise(requirement.get("concept"))
        )
        if aggregation_ok:
            for binding, component in zip(bindings, included_components):
                if not isinstance(component, Mapping):
                    aggregation_ok = False
                    break
                if (
                    _normalise(binding.get("concept")) != _normalise(component.get("concept"))
                    or _normalise(binding.get("source_concept"))
                    != _normalise(component.get("source_concept"))
                    or str(binding.get("value_exact") or binding.get("raw"))
                    != str(component.get("value_exact") or component.get("value"))
                    or str(binding.get("period_end") or "")
                    != str(component.get("period_end") or "")
                    or _normalise(binding.get("currency"))
                    != _normalise(component.get("unit") or component.get("currency"))
                    or str(binding.get("rationale") or "")
                    != str(component.get("rationale") or "")
                ):
                    aggregation_ok = False
                    break
        if not report.add(
            "debt_aggregation_preserved",
            aggregation_ok,
            "typed_computation.aggregation must preserve included components, scope, policies and rationale",
        ):
            return report.as_dict()
        if not report.add(
            "debt_aggregation_period",
            _normalise(result.get("period_end"))
            == _normalise(aggregation.get("period_end"))
            and all(
                _normalise(binding.get("period_end"))
                == _normalise(aggregation.get("period_end"))
                for binding in bindings
            ),
            f"aggregation period_end {aggregation.get('period_end')!r}, result "
            f"{result.get('period_end')!r}",
        ):
            return report.as_dict()
        if _normalise(aggregation.get("metric")) == "total_debt":
            overlap_ok, overlap_detail = _debt_aggregation_non_overlapping(included_components)
            if not report.add(
                "debt_aggregation_no_overlap",
                overlap_ok,
                overlap_detail or "debt components establish overlapping coverage",
            ):
                return report.as_dict()
            scope_ok, scope_detail = _debt_aggregation_scope_valid(
                aggregation, requirement, result
            )
            if not report.add(
                "debt_aggregation_scope",
                scope_ok,
                scope_detail or "debt aggregation scope is not the expected borrowings-only scope",
            ):
                return report.as_dict()
            excluded_ok, excluded_detail = _debt_aggregation_excluded_consistent(
                included_components,
                aggregation.get("excluded_components"),
                reporting_scope=payload.get("reporting_entity_scope"),
            )
            if not report.add(
                "debt_aggregation_excluded_consistency",
                excluded_ok,
                excluded_detail or "excluded debt components contradict included aggregates",
            ):
                return report.as_dict()
        concept_ok = (
            _normalise(requirement.get("concept")) == _normalise(aggregation.get("metric"))
            and all(
                _normalise(binding.get("concept")) == _normalise(component.get("concept"))
                for binding, component in zip(bindings, included_components)
                if isinstance(component, Mapping)
            )
        )
    else:
        concept_ok = _normalise(requirement.get("concept")) == _normalise(
            bindings[0].get("concept")
        )
    if not report.add("requirement_concept", concept_ok,
                      f"requirement {requirement.get('concept')!r}, inputs "
                      f"{[binding.get('concept') for binding in bindings]!r}"):
        return report.as_dict()
    if not report.add("requirement_period",
                      _normalise(requirement.get("period")) == _normalise(periods[0]),
                      f"requirement {requirement.get('period')!r}, input {periods[0]!r}"):
        return report.as_dict()
    bound_concepts = [_normalise(binding.get("concept")) for binding in bindings]
    if not report.add("financial_concepts",
                      [_normalise(concept) for concept in
                       (payload.get("financial_concepts") or [])] == bound_concepts,
                      f"declared {payload.get('financial_concepts')!r}, bound {bound_concepts!r}"):
        return report.as_dict()
    expected_answer_type = next((name for name, mapped in _ANSWER_TYPE_OPERATOR.items()
                                 if mapped == operator), None)
    if not report.add("answer_type",
                      expected_answer_type is not None and
                      str(computation.get("answer_type") or "") == expected_answer_type,
                      f"claimed {computation.get('answer_type')!r} for {operator!r}"):
        return report.as_dict()
    scope = _normalise(payload.get("reporting_entity_scope"))
    issuer_scope = _normalise((payload.get("issuer_identity") or {})
                             .get("reporting_entity_scope"))
    if not report.add("reporting_scope",
                      bool(scope) and scope == issuer_scope and
                      all(_normalise(binding.get("entity_scope")) == scope
                          for binding in bindings),
                      f"certificate {scope!r}, issuer {issuer_scope!r}, inputs "
                      f"{[binding.get('entity_scope') for binding in bindings]!r}"):
        return report.as_dict()

    # Period meaning is not certified from a header that does not print the claimed period.
    report.semantic_status = period_assignment(bindings)
    if any(lone_footnote_marks):
        report.semantic_status["footnote_qualification"] = {
            "status": "declared_only_not_source_verified",
            "detail": ("Footnote markers are preserved in the certificate's raw text and its "
                       "declared content passes internal fail-closed classification. At this "
                       "level no footnote text or printed location is reconstructed from a "
                       "trusted source snapshot."),
        }
    if report.semantic_status["period_assignment"] == "unresolved":
        conflicts = [detail for detail in report.semantic_status["details"]
                     if detail["state"] == "conflict"]
        report.limitations.append(
            "period_assignment_unresolved: the pinned column header does not print the bound "
            f"period {[detail['period'] for detail in conflicts]!r} at the selected column "
            f"({[detail['column_label'] for detail in conflicts]!r}). The cell, its coordinates and "
            "the arithmetic are source-verified; the meaning of the period is not.")
    report.limitations.append(
        "Requirement, computation, concept, scope and result metadata are checked for internal "
        "agreement only. Agreeing with each other does not establish that the concept or period is "
        "the economically correct reading of the statement.")
    if (isinstance(computation, Mapping)
            and isinstance(computation.get("aggregation"), Mapping)
            and _normalise(computation["aggregation"].get("metric")) == "total_debt"):
        report.limitations.append(
            "Debt aggregation verification is arithmetic and structural only. Authoritative "
            "source-concept roles, overlap, the expected borrowings-only scope, and excluded "
            "component contradictions in the structured certificate are checked, but without "
            "trusted source evidence the verifier cannot establish that components are complete, "
            "source-verified, or economically correct beyond those structural rules."
        )

    for name in ("operator_version", "execution_fingerprint"):
        if not report.add(name, bool(computation.get(name)), f"{name} missing"):
            return report.as_dict()

    if evidence is None:
        if any(lone_footnote_marks):
            report.limitations.append(
                "Footnote scope: arithmetic-only verification does not independently verify "
                "footnote authenticity, association, printed location, text preservation or "
                "materiality; declared content passes internal consistency checks only.")
        if trusted_sources is not None:
            report.level = VerificationLevel.SOURCE_UNVERIFIED
            report.reasons.append("legacy_trusted_sources_insufficient")
            report.limitations.append(
                "Caller-supplied hashes are not evidence: they can be copied from the certificate "
                "under test. Supply a pinned manifest and the original bytes instead.")
            return report.as_dict()
        report.level = VerificationLevel.ARITHMETIC_VERIFIED
        report.limitations.append(
            "No trusted source evidence was supplied. The computation matches the inputs the "
            "certificate carries; whether those inputs match the filing was not established.")
        return report.as_dict()

    # One document per certificate is the verifier's current trust scope. Do not use
    # source bytes for the first accession to validate inputs from another filing.
    first_accession = str(bindings[0].get("accession") or "")
    first_issuer = bindings[0].get("issuer_id")
    first_digest = bindings[0].get("document_sha256")
    if not report.add("single_source_document",
                      all(str(b.get("accession") or "") == first_accession
                          and b.get("issuer_id") == first_issuer
                          and b.get("document_sha256") == first_digest
                          for b in bindings),
                      "all inputs must refer to the same accession, issuer and document"):
        return report.as_dict()

    # --- pinned manifest: semantics the certificate does not control -----------------------
    manifest_entry = evidence.document_entry(first_accession)
    if not report.add("manifest_document", manifest_entry is not None,
                      "accession is not pinned in the source manifest"):
        return report.as_dict()
    assert manifest_entry is not None

    issuer_identity = payload.get("issuer_identity") or {}
    if not isinstance(issuer_identity, Mapping):
        report.add("issuer_identity", False, "issuer identity is not an object")
        return report.as_dict()
    for name in ("issuer_id", "cik", "issuer_name"):
        if not report.add(f"manifest_{name}",
                          _normalise(issuer_identity.get(name)) ==
                          _normalise(manifest_entry.get(name)),
                          f"certificate {name} differs from pinned source"):
            return report.as_dict()
    if not report.add("binding_issuer",
                      all(_normalise(b.get("issuer_id")) ==
                          _normalise(manifest_entry.get("issuer_id")) for b in bindings),
                      "input binding issuer differs from pinned source"):
        return report.as_dict()

    # Selected source records are signed claims too. They must not silently
    # contradict the bound cells or the independently pinned accession.
    selected = payload.get("selected_sources")
    if not report.add("selected_source_count",
                      isinstance(selected, list) and len(selected) == len(bindings) and
                      all(isinstance(item, Mapping) for item in selected),
                      "selected source records do not match bound inputs"):
        return report.as_dict()
    assert isinstance(selected, list)
    for index, (source, binding) in enumerate(zip(selected, bindings)):
        for name in ("accession", "document_sha256", "source_table_sha256",
                     "document_id", "table_id", "unit_id", "cell_id",
                     "availability_time", "rights"):
            if not report.add(f"selected_{name}_{index}",
                              _normalise(source.get(name)) == _normalise(binding.get(name)),
                              f"selected source {name} differs from bound input"):
                return report.as_dict()
        for name in ("form_type", "primary_document_url"):
            if not report.add(f"manifest_source_{name}_{index}",
                              _normalise(source.get(name)) ==
                              _normalise(manifest_entry.get(name)),
                              f"selected source {name} differs from pinned document"):
                return report.as_dict()

    claimed_document = bindings[0].get("document_sha256")
    if not report.add("document_digest_present", bool(claimed_document),
                      "certificate does not record a document digest"):
        return report.as_dict()
    if not report.add("manifest_document_sha256",
                      _normalise(manifest_entry.get("document_sha256")) == _normalise(claimed_document),
                      "document digest differs from the pinned manifest"):
        return report.as_dict()
    issuer = payload.get("issuer_identity") or {}
    for name, pinned in (("issuer_id", manifest_entry.get("issuer_id")),
                         ("cik", manifest_entry.get("cik"))):
        claimed_value = issuer.get(name) if name == "issuer_id" else issuer.get(name)
        if name == "issuer_id" and claimed_value is None:
            claimed_value = bindings[0].get("issuer_id")
        if not report.add(f"manifest_{name}", _normalise(claimed_value) == _normalise(pinned),
                          f"pinned {pinned!r} claimed {claimed_value!r}"):
            return report.as_dict()

    pinned_cells = {(cell["table_sha256"], int(cell["row"]), int(cell["column"])): cell
                    for cell in manifest_entry.get("cells", [])}
    semantic_fields = ("raw", "value", "row_label", "column_label", "period", "scale", "currency",
                       "concept", "statement_family", "availability_time")
    footnote_fields = ("footnotes", "footnote_content", "footnote_status",
                       "interpretation_supported", "interpretation_reason")
    for index, binding in enumerate(bindings):
        key = (binding.get("source_table_sha256"), int(binding.get("row")),
               int(binding.get("column")))
        pinned = pinned_cells.get(key)
        if not report.add(f"manifest_cell_{index}", pinned is not None,
                          f"cell {key} is not pinned"):
            return report.as_dict()
        assert pinned is not None
        fields = list(semantic_fields) + [name for name in footnote_fields
                                          if name in binding or name in pinned]
        for name in fields:
            if not report.add(f"manifest_{name}_{index}",
                              _normalise(pinned.get(name)) == _normalise(binding.get(name)),
                              f"pinned {pinned.get(name)!r} claimed {binding.get(name)!r}"):
                return report.as_dict()

    # --- original bytes: authenticity the certificate cannot manufacture --------------------
    source_payload, route = evidence.source_bytes(str(bindings[0]["accession"]), manifest_entry)
    report.source_route = route
    if source_payload is None:
        report.level = VerificationLevel.SOURCE_UNVERIFIED
        report.reasons.append("no_source_bytes")
        report.limitations.append(
            "The pinned manifest matched, but the original document bytes were unavailable, so "
            "authenticity was not established. A manifest cannot prove which bytes were served.")
        if any(lone_footnote_marks):
            report.limitations.append(
                "Footnote scope: without trusted snapshot bytes, footnote text and location "
                "were not independently reconstructed and remain declared only.")
        return report.as_dict()

    actual_digest = hashlib.sha256(source_payload).hexdigest()
    if not report.add("source_bytes_sha256", actual_digest == claimed_document,
                      None if actual_digest == claimed_document else f"bytes hash to {actual_digest}"):
        return report.as_dict()

    snapshot_raws: list[str] = []
    source_footnote_evidence: list[dict[str, str]] = []
    for index, binding in enumerate(bindings):
        rows, units, table_index = _table_unit_from_snapshot(
            source_payload, str(binding["source_table_sha256"]))
        if not report.add(f"source_table_{index}", rows is not None,
                          None if rows is not None else "table_not_found_in_source_bytes"):
            return report.as_dict()
        assert rows is not None and table_index is not None
        row, column = int(binding["row"]), int(binding["column"])
        if not report.add(f"source_coordinates_{index}",
                          0 <= row < len(rows) and 0 <= column < len(rows[row]),
                          f"row {row} column {column} outside the source table"):
            return report.as_dict()
        printed = _normalise(rows[row][column])
        if not report.add(f"source_cell_text_{index}", printed == _normalise(binding.get("raw")),
                          f"source prints {printed!r}, certificate claims {binding.get('raw')!r}"):
            return report.as_dict()
        if rows[row]:
            source_label = _normalise(rows[row][0])
            if not report.add(f"source_row_label_{index}",
                              source_label == _normalise(binding.get("row_label")),
                              f"source row label {source_label!r}, certificate claims "
                              f"{binding.get('row_label')!r}"):
                return report.as_dict()

        # Units, scale, currency and reporting period are reconstructed from the snapshot,
        # not copied from the certificate or manifest.
        source_scale, source_currency, source_basis = _snapshot_scale_currency(
            units, table_index, rows)
        if not report.add(f"source_scale_{index}",
                          source_basis == "detected" and source_scale == binding.get("scale"),
                          f"snapshot gives scale {source_scale!r} ({source_basis}), certificate "
                          f"claims {binding.get('scale')!r}"):
            return report.as_dict()
        if not report.add(f"source_currency_{index}",
                          _normalise(source_currency) == _normalise(binding.get("currency")),
                          f"snapshot gives currency {source_currency!r}, certificate claims "
                          f"{binding.get('currency')!r}"):
            return report.as_dict()
        source_period = _snapshot_period(rows, row, column)
        if source_period is not None:
            if not report.add(f"source_period_{index}",
                              source_period == str(binding.get("period") or ""),
                              f"snapshot header gives {source_period!r}, certificate claims "
                              f"{binding.get('period')!r}"):
                return report.as_dict()
        else:
            report.limitations.append(
                f"Source period reconstruction was not determinate for binding {index}; the "
                f"declared period {binding.get('period')!r} is not independently confirmed.")

        # Reporting scope is reconstructed from the snapshot itself; a binding cannot declare a
        # segment disclosure to be a consolidated statement to bypass a scope qualifier.
        source_scope = _snapshot_entity_scope(units, table_index, rows)
        if source_scope != "unknown":
            if not report.add(f"source_entity_scope_{index}",
                              _normalise(source_scope) == _normalise(binding.get("entity_scope")),
                              f"snapshot gives entity scope {source_scope!r}, certificate claims "
                              f"{binding.get('entity_scope')!r}"):
                return report.as_dict()

        snapshot_row_label = _normalise(rows[row][0]) if rows[row] else ""
        snapshot_column_label = (printed_column_header(rows, row, column)
                                 or str(binding.get("column_label") or ""))
        snapshot_binding_markers = cell_footnote_markers(
            printed, snapshot_row_label, snapshot_column_label)
        declared_markers = ([str(marker).lower() for marker in binding.get("footnotes")]
                            if isinstance(binding.get("footnotes"), list) else [])
        if not report.add(f"source_footnote_references_{index}",
                          declared_markers == snapshot_binding_markers,
                          f"snapshot associates {snapshot_binding_markers!r}, certificate "
                          f"declares {binding.get('footnotes')!r}"):
            return report.as_dict()
        if snapshot_binding_markers:
            entries = _snapshot_footnote_entries(units, table_index, rows)
            by_marker: dict[str, dict[str, str]] = {}
            conflicts: set[str] = set()
            for entry in entries:
                current = by_marker.get(entry["marker"])
                if current is None:
                    by_marker[entry["marker"]] = entry
                elif _normalise(current["text"]) == _normalise(entry["text"]):
                    continue
                elif not current["text"] or not entry["text"]:
                    if not current["text"] and entry["text"]:
                        by_marker[entry["marker"]] = entry
                else:
                    conflicts.add(entry["marker"])
            conflicted = sorted(conflicts & set(snapshot_binding_markers))
            if conflicted:
                report.add(f"source_footnote_content_{index}", False,
                           f"snapshot has conflicting definitions for marker(s) {conflicted}")
                return report.as_dict()
            declared_content = binding.get("footnote_content")
            if not isinstance(declared_content, list) or not all(
                    isinstance(item, Mapping) for item in declared_content):
                report.add(f"source_footnote_content_{index}", False,
                           "certificate footnote content is missing or malformed")
                return report.as_dict()
            declared_by_marker: dict[str, str] = {}
            for item in declared_content:
                marker = str(item.get("marker") or "").lower()
                if marker and marker not in declared_by_marker:
                    declared_by_marker[marker] = _normalise(item.get("text"))
            source_definitions: dict[str, str] = {}
            for marker in snapshot_binding_markers:
                entry = by_marker.get(marker)
                if entry is None or not entry["text"]:
                    report.add(f"source_footnote_content_{index}", False,
                               f"snapshot has no definition for marker {marker!r}")
                    return report.as_dict()
                source_definitions[marker] = entry["text"]
                source_footnote_evidence.append(
                    {"marker": marker, "text": entry["text"],
                     "location": entry["location"]})
            if not report.add(f"source_footnote_content_{index}",
                              declared_by_marker == source_definitions,
                              f"snapshot footnote content {source_definitions!r}, certificate "
                              f"declares {declared_by_marker!r}"):
                return report.as_dict()
            _expected, _missing, source_status, source_supported, source_reason = (
                assess_footnotes(
                    snapshot_binding_markers, source_definitions, scale=source_scale,
                    period=source_period or str(binding.get("period") or "") or None,
                    currency=source_currency,
                    row_label=_normalise(rows[row][0]) if rows[row] else "",
                    entity_scope=source_scope if source_scope != "unknown" else None,
                    raw=printed,
                    period_context=_snapshot_period_context(
                        units, table_index, rows, row, column)))
            if not report.add(f"source_footnote_interpretation_{index}",
                              source_status == "resolved" and source_supported,
                              f"snapshot footnote classification {source_status!r}"
                              f"/{source_reason!r}"):
                return report.as_dict()
        snapshot_raws.append(printed)

    try:
        from_source = compute(operator, snapshot_raws)
    except VerificationError as exc:
        report.add("source_arithmetic", False, str(exc))
        return report.as_dict()
    if not report.add("source_arithmetic",
                      round_half_up(from_source, places=places) == displayed,
                      f"source {round_half_up(from_source, places=places)} vs certificate {displayed}"):
        return report.as_dict()

    if any(lone_footnote_marks):
        report.semantic_status["footnote_qualification"] = {
            "status": "snapshot_verified_association_and_content",
            "detail": ("Printed markers, raw cell text, associated footnote text and printed "
                       "locations were independently reconstructed from the trusted source "
                       "snapshot and match the certificate. This establishes evidence "
                       "correspondence, not economic materiality or intent."),
            "evidence": source_footnote_evidence,
        }
        report.limitations.append(
            "Footnote scope: markers, associated note text and printed locations were "
            "independently reconstructed from the trusted snapshot; verification does not "
            "establish the economic intent or materiality of a footnote.")
    report.level = VerificationLevel.SOURCE_VERIFIED
    report.limitations.append(
        "Source verification authenticates the printed cell, its coordinates, the document digest "
        "and the arithmetic. It does not prove the filing's publication time, that the resolved "
        "concept is the economically intended one, or that an unsigned manifest was authored "
        "honestly.")
    return report.as_dict()


def verify_certificate_file(path: str | Path, *, evidence: TrustedEvidence | None = None,
                            trusted_sources: Mapping[str, Mapping[str, Any]] | None = None
                            ) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    result = verify_payload(payload, evidence=evidence, trusted_sources=trusted_sources)
    result["path"] = str(path)
    return result


def load_certificate(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


__all__ = [
    "MANIFEST_SCHEMA", "OPERATORS", "VERIFIER_SCHEMA", "VERIFIER_VERSION", "TrustedEvidence",
    "VerificationError", "VerificationLevel", "VerificationReport", "build_source_manifest",
    "compute", "fetch_source_bytes", "load_certificate", "parse_printed", "resolve_operator",
    "round_half_up", "verify_certificate_file", "verify_payload",
]
