"""Extract consistency verification for the ATL-GT-001 cohort, revision 0.5.

CERTIFICATION IS DISABLED.  Revision 0.4 called this path certification.  The
GT-R3 review showed that it cannot establish four things offline:

  1. a trusted external commitment.  The manifest digest is checked against a
     file the caller can choose, so a match shows only that two inputs agree;
  2. source binding.  The committed extract is our own text format, not the
     filing HTML or the XBRL instance, so a fabricated extract can be
     self-consistent;
  3. semantic binding of a cell.  The check finds the page, table, row and
     column that the item names.  It does not establish that the row is the
     requested financial concept or that the column is the required period;
  4. derived-answer evidence.  A margin or a change needs two verified printed
     operands.  The revision-0.4 path checked one.

So this module now verifies extract consistency only:

  * the manifest maps a source path to a SHA-256 digest;
  * the extract's bytes match that digest;
  * the extract's accession and context match the item;
  * the named cell exists once, and its printed amount times the extract's
    scale equals the derived XBRL value.

A consistent extract is reported as consistent.  It is never reported as
certified gold.  `CERTIFICATION_REQUIREMENTS` lists what a future certification
path must add; none of it exists yet, and no filing fetch is authorized.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

EVIDENCE_SCHEMA = "atlas.atl-gt-001.filing-extract.v1"
MANIFEST_SCHEMA = "atlas.atl-gt-001.evidence-manifest.v1"
DEFAULT_MANIFEST = "docs/evaluation/cohort/evidence_manifest.json"
CERTIFICATION_ENABLED = False
CERTIFICATION_REQUIREMENTS = (
    "a trusted manifest commitment that does not come from the cohort or the caller",
    "binding of the XBRL payload and the printed cell to authorized original source bytes",
    "concept and period verification for each printed cell",
    "verification of every operand before a derived answer is certified",
)

INCONSISTENT_KINDS = (
    "extract_digest_mismatch",
    "extract_accession_mismatch",
    "extract_scale_mismatch",
    "printed_text_mismatch",
    "extract_unreadable",
    "extract_cell_ambiguous",
    "extract_context_ambiguous",
)

NO_EXTRACT_REASONS = (
    "extract_missing",
    "manifest_missing",
    "extract_source_missing",
    "extract_context_missing",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_amount(text: str) -> int:
    """Printed text to an integer.  Commas, spaces and parentheses only."""
    cleaned = text.strip().replace(",", "").replace(" ", "").replace("$", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    if negative:
        cleaned = cleaned[1:-1]
    if not cleaned.lstrip("-").isdigit():
        raise ValueError(f"unparseable printed amount {text!r}")
    value = int(cleaned)
    return -value if negative else value


def read_extract(path: Path) -> dict[str, Any]:
    """Parse a committed filing extract.  Only this format is accepted."""
    doc: dict[str, Any] = {"schema": "", "accession": "", "contexts": [], "cells": []}
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.rstrip("\n").split("\t")
        head = parts[0]
        if head == "SCHEMA" and len(parts) == 2:
            doc["schema"] = parts[1].strip()
        elif head == "ACCESSION" and len(parts) == 2:
            doc["accession"] = parts[1].strip()
        elif head == "CONTEXT" and len(parts) == 5:
            doc["contexts"].append(
                {
                    "start": parts[1].strip(),
                    "end": parts[2].strip(),
                    "unit": parts[3].strip(),
                    "dimensions": parts[4].strip(),
                }
            )
        elif head == "CELL" and len(parts) == 7:
            doc["cells"].append(
                {
                    "page": parts[1].strip(),
                    "table": parts[2].strip(),
                    "row": parts[3].strip(),
                    "column": parts[4].strip(),
                    "scale": parts[5].strip(),
                    "text": parts[6].strip(),
                }
            )
        else:
            raise ValueError(f"line {number}: unknown extract record {head!r}")
    return doc


def load_manifest(
    root: Path, cohort: dict[str, Any], manifest_path: str | None
) -> tuple[dict[str, Any] | None, str]:
    """Read a manifest for consistency checking.

    This manifest is not trusted.  It can be chosen by the caller, so a match
    between it and an extract proves consistency between two inputs, nothing
    more.  That is why certification stays disabled (GT-R3-B2).
    """
    relative = manifest_path or cohort.get("evidence_manifest") or DEFAULT_MANIFEST
    path = Path(relative)
    if not path.is_absolute():
        path = root / relative
    if not path.exists():
        return None, "missing"
    doc = json.loads(path.read_text())
    if doc.get("schema") != MANIFEST_SCHEMA or not isinstance(doc.get("files"), dict):
        return None, "invalid"
    return doc, "untrusted"


def context_matches(doc: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str]:
    """A date-and-currency context.  It is not yet bound to the fact."""
    matches = [
        record for record in doc["contexts"]
        if record["start"] == str(item.get("period_start") or "")
        and record["end"] == item["period_end"]
        and record["unit"] == "USD"
    ]
    if not matches:
        return False, "extract_context_missing"
    if len(matches) > 1:
        return False, "extract_context_ambiguous"
    return True, "context_present"


def extract_consistency(
    root: Path,
    item: dict[str, Any],
    manifest: dict[str, Any] | None,
    derived: Decimal,
) -> tuple[bool, str]:
    """Return (consistent, reason).  Never a certification."""
    evidence = item.get("evidence")
    if not isinstance(evidence, dict):
        return False, "extract_missing"
    if manifest is None:
        return False, "manifest_missing"
    source = str(evidence.get("source") or "")
    sealed = manifest["files"].get(source)
    if sealed is None:
        return False, "manifest_missing"
    path = root / source
    if not path.exists():
        return False, "extract_source_missing"
    digest = sha256_file(path)
    if digest != sealed:
        return False, "extract_digest_mismatch"
    claimed = evidence.get("source_sha256")
    if claimed is not None and str(claimed) != digest:
        return False, "extract_digest_mismatch"
    try:
        doc = read_extract(path)
    except (OSError, ValueError):
        return False, "extract_unreadable"
    if doc["schema"] != EVIDENCE_SCHEMA:
        return False, "extract_unreadable"
    if doc["accession"] != item["accession"]:
        return False, "extract_accession_mismatch"
    context_ok, context_reason = context_matches(doc, item)
    if not context_ok:
        return False, context_reason
    wanted = (
        str(evidence.get("page") or ""),
        str(evidence.get("table") or ""),
        str(evidence.get("row") or ""),
        str(evidence.get("column") or ""),
    )
    cells = [
        cell for cell in doc["cells"]
        if (cell["page"], cell["table"], cell["row"], cell["column"]) == wanted
    ]
    if not cells:
        return False, "extract_cell_missing"
    if len(cells) > 1:
        return False, "extract_cell_ambiguous"
    cell = cells[0]
    if str(evidence.get("scale")) != cell["scale"]:
        return False, "extract_scale_mismatch"
    try:
        printed = Decimal(parse_amount(cell["text"])) * Decimal(cell["scale"])
    except (ValueError, InvalidOperation):
        return False, "extract_text_unparseable"
    if printed != derived:
        return False, "printed_text_mismatch"
    return True, "consistent"
