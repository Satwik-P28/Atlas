"""Sealed-evidence reading for the ATL-GT-001 oracle, revision 0.4.

This module holds the one path by which a printed cell can reach certification.
It is separate from `cohort_oracle` only so each file stays small; it imports
nothing from the authoring code and it trusts nothing an item asserts.

A printed cell is accepted only through:

  * a committed manifest that maps a source path to a SHA-256 digest;
  * a committed filing extract in the fixed `SCHEMA` / `ACCESSION` / `CONTEXT` /
    `CELL` format, parsed here;
  * a byte digest that matches the seal;
  * an accession, a context and a cell that the extract itself provides;
  * a printed amount times the extract's scale that equals the derived value.

A supplied `printed_value` string and a supplied `scope: \"consolidated\"` string
are never read (GT-R2-B3).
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

PROBLEM_KINDS = (
    "evidence_digest_mismatch",
    "evidence_accession_mismatch",
    "evidence_scale_mismatch",
    "printed_text_mismatch",
    "evidence_unreadable",
    "evidence_cell_ambiguous",
    "evidence_context_ambiguous",
    "evidence_context_not_consolidated",
    "evidence_source_unsealed",
)
NO_SCOPE_REASONS = (
    "printed_missing",
    "evidence_manifest_missing",
    "evidence_source_missing",
    "evidence_context_missing",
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
    relative = manifest_path or cohort.get("evidence_manifest") or DEFAULT_MANIFEST
    path = Path(relative)
    if not path.is_absolute():
        path = root / relative
    if not path.exists():
        return None, "missing"
    doc = json.loads(path.read_text())
    if doc.get("schema") != MANIFEST_SCHEMA or not isinstance(doc.get("files"), dict):
        return None, "invalid"
    return doc, "sealed"


def scope_from_extract(doc: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str]:
    """The scope is the extract's, never the item's."""
    matches = [
        record for record in doc["contexts"]
        if record["start"] == str(item.get("period_start") or "")
        and record["end"] == item["period_end"]
        and record["unit"] == "USD"
    ]
    if not matches:
        return False, "evidence_context_missing"
    if len(matches) > 1:
        return False, "evidence_context_ambiguous"
    if matches[0]["dimensions"] not in ("none", "", "consolidated"):
        return False, "evidence_context_not_consolidated"
    return True, "consolidated"


def verify_evidence(
    root: Path,
    item: dict[str, Any],
    manifest: dict[str, Any] | None,
    derived: Decimal,
) -> tuple[bool, str]:
    """Return (certified, reason).  Nothing supplied by the item is trusted."""
    evidence = item.get("evidence")
    if not isinstance(evidence, dict):
        return False, "printed_missing"
    if manifest is None:
        return False, "evidence_manifest_missing"
    source = str(evidence.get("source") or "")
    sealed = manifest["files"].get(source)
    if sealed is None:
        return False, "evidence_source_unsealed"
    path = root / source
    if not path.exists():
        return False, "evidence_source_missing"
    digest = sha256_file(path)
    if digest != sealed:
        return False, "evidence_digest_mismatch"
    claimed = evidence.get("source_sha256")
    if claimed is not None and str(claimed) != digest:
        return False, "evidence_digest_mismatch"
    try:
        doc = read_extract(path)
    except (OSError, ValueError):
        return False, "evidence_unreadable"
    if doc["schema"] != EVIDENCE_SCHEMA:
        return False, "evidence_unreadable"
    if doc["accession"] != item["accession"]:
        return False, "evidence_accession_mismatch"
    scope_ok, scope_reason = scope_from_extract(doc, item)
    if not scope_ok:
        return False, scope_reason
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
        return False, "evidence_cell_missing"
    if len(cells) > 1:
        return False, "evidence_cell_ambiguous"
    cell = cells[0]
    if str(evidence.get("scale")) != cell["scale"]:
        return False, "evidence_scale_mismatch"
    try:
        printed = Decimal(parse_amount(cell["text"])) * Decimal(cell["scale"])
    except (ValueError, InvalidOperation):
        return False, "evidence_text_unparseable"
    if printed != derived:
        return False, "printed_text_mismatch"
    return True, "consolidated"
