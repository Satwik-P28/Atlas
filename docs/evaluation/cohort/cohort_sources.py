"""Issuer discovery from committed snapshots only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cohort_rules import sha256_bytes


def discover_issuers(root: Path) -> tuple[list[dict[str, Any]], list[str], dict[str, str]]:
    """Return unique issuers, duplicate CIKs, and the input file hashes.

    A full snapshot wins a duplicate CIK.  The fiscal year end comes from the
    submissions file beside the facts file.
    """
    by_cik: dict[str, dict[str, Any]] = {}
    duplicates: list[str] = []
    inputs: dict[str, str] = {}

    def add(path: Path, kind: str) -> None:
        doc = json.loads(path.read_text())
        cik = str(doc["cik"]).zfill(10)
        rel = str(path.relative_to(root))
        inputs[rel] = sha256_bytes(path.read_bytes())
        subs_path = next(iter(sorted(path.parent.glob("submissions*.json"))), None)
        fiscal = "0000"
        if subs_path is not None and subs_path.exists():
            fiscal = str(json.loads(subs_path.read_text()).get("fiscalYearEnd") or "0000")
            inputs[str(subs_path.relative_to(root))] = sha256_bytes(subs_path.read_bytes())
        if cik in by_cik:
            duplicates.append(cik)
            if kind != "full":
                return
        by_cik[cik] = {
            "cik": cik,
            "name": doc.get("entityName") or doc.get("name") or cik,
            "snapshot": kind,
            "fiscal_year_end": fiscal,
            "source": rel,
        }

    for path in sorted((root / "fixtures").glob("sec*/companyfacts_CIK*.json")):
        add(path, "full")
    for path in sorted((root / "fixtures" / "phase9" / "sec").glob("*/companyfacts.json")):
        add(path, "filtered")
    return [by_cik[c] for c in sorted(by_cik)], sorted(set(duplicates)), dict(sorted(inputs.items()))


def used_issuers(root: Path) -> set[str]:
    """CIKs already used by the answer-semantics development or v1 cohort."""
    used: set[str] = set()
    for name in ("corpus.json", "holdout_corpus.json"):
        path = root / "fixtures" / "answer_semantics" / name
        if not path.exists():
            continue
        for filing in json.loads(path.read_text())["filings"]:
            used.add(str(filing["cik"]).zfill(10))
    return used
