"""Issuer discovery and recruitment pools from committed snapshots only.

Revision 0.4 repairs GT-R2-B7:

  * every discovered CIK is accounted for.  It is either placed in exactly one
    of the three disjoint pools (development, validation, confirmation), held
    in the shared reserve, or excluded with at least one recorded reason;
  * the exclusion set is complete: the prior-cohort CIKs, the `phase9/sec`
    CIKs, the FinanceBench filers and the financial SIC range are all applied,
    and a missing SIC is recorded rather than assumed;
  * the reserve is finite and in rank order, so replacement is bounded.  A
    reserve issuer is never a member of a split.

Pools are disjoint by construction: the ranked eligible list is cut into
blocks and each CIK appears once.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cohort_rules import SEED, sha256_bytes

POOL_ORDER = ("development", "validation", "confirmation")
POOL_SIZES = {"development": 50, "validation": 28, "confirmation": 48}
FINANCIAL_SIC_MIN, FINANCIAL_SIC_MAX = 6000, 6799
MAX_REPLACEMENTS_PER_ISSUER = 1
MAX_REPLACEMENT_ATTEMPTS = 3

EXCLUSION_CODES = (
    "used_prior_cohort",
    "phase9_snapshot",
    "financebench_issuer",
    "financial_sic",
    "sic_unavailable",
    "pool_blocks_full",
)


def _read_submissions(path: Path) -> dict[str, Any]:
    for candidate in sorted(path.parent.glob("submissions*.json")):
        return json.loads(candidate.read_text())
    return {}


def discover_issuers(root: Path) -> tuple[list[dict[str, Any]], list[str], dict[str, str]]:
    """Return unique issuers, duplicate CIKs, and the input file hashes.

    A full snapshot wins a duplicate CIK.  The fiscal year end and the SIC code
    come from the submissions file beside the facts file.
    """
    by_cik: dict[str, dict[str, Any]] = {}
    duplicates: list[str] = []
    inputs: dict[str, str] = {}

    def add(path: Path, kind: str) -> None:
        doc = json.loads(path.read_text())
        cik = str(doc["cik"]).zfill(10)
        rel = str(path.relative_to(root))
        inputs[rel] = sha256_bytes(path.read_bytes())
        submissions = _read_submissions(path)
        fiscal = str(submissions.get("fiscalYearEnd") or "0000")
        sic_raw = submissions.get("sic")
        sic = int(sic_raw) if isinstance(sic_raw, (int, str)) and str(sic_raw).isdigit() else None
        for candidate in sorted(path.parent.glob("submissions*.json")):
            inputs[str(candidate.relative_to(root))] = sha256_bytes(candidate.read_bytes())
        if cik in by_cik:
            duplicates.append(cik)
            if kind != "full":
                return
        by_cik[cik] = {
            "cik": cik,
            "name": doc.get("entityName") or doc.get("name") or cik,
            "snapshot": kind,
            "fiscal_year_end": fiscal,
            "sic": sic,
            "sic_description": submissions.get("sicDescription") or "",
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


def phase9_ciks(root: Path) -> set[str]:
    """Every CIK with a committed `fixtures/phase9/sec` snapshot."""
    out: set[str] = set()
    for path in sorted((root / "fixtures" / "phase9" / "sec").glob("*/submissions*.json")):
        cik = json.loads(path.read_text()).get("cik")
        if cik:
            out.add(str(cik).zfill(10))
    for path in sorted((root / "fixtures" / "phase9" / "sec").glob("*/companyfacts.json")):
        cik = json.loads(path.read_text()).get("cik")
        if cik:
            out.add(str(cik).zfill(10))
    return out


def financebench_ciks(root: Path) -> set[str]:
    """Filer CIKs named by the committed FinanceBench manifest.

    The manifest records an accession per target but no separate CIK field.
    The first accession segment is the filer CIK, so it is used and recorded.
    """
    path = root / "artifacts" / "phase9_6_corpus_manifest.json"
    if not path.exists():
        return set()
    doc = json.loads(path.read_text())
    out: set[str] = set()
    for target in doc.get("targets", []):
        accession = str(target.get("accession") or "")
        head = accession.split("-")[0]
        if head.isdigit():
            out.add(head.zfill(10))
    return out


def exclusion_reasons(issuer: dict[str, Any], used: set[str], phase9: set[str], financebench: set[str]) -> list[str]:
    reasons: list[str] = []
    if issuer["cik"] in used:
        reasons.append("used_prior_cohort")
    if issuer["cik"] in phase9:
        reasons.append("phase9_snapshot")
    if issuer["cik"] in financebench:
        reasons.append("financebench_issuer")
    sic = issuer.get("sic")
    if sic is None:
        reasons.append("sic_unavailable")
    elif FINANCIAL_SIC_MIN <= sic <= FINANCIAL_SIC_MAX:
        reasons.append("financial_sic")
    return reasons


def plan_issuers(root: Path) -> dict[str, Any]:
    """Rank the eligible issuers and cut the disjoint pools.

    The result accounts for every discovered CIK exactly once: in a pool, in
    the reserve, or in the exclusion map.  Blocks come out of one ranking, so
    no CIK can sit in two pools.
    """
    issuers, duplicates, inputs = discover_issuers(root)
    used = used_issuers(root)
    phase9 = phase9_ciks(root)
    financebench = financebench_ciks(root)

    for issuer in issuers:
        issuer["rank"] = sha256_bytes(f"{SEED}|{issuer['cik']}".encode())
        issuer["used_before"] = issuer["cik"] in used
        month = str(issuer["fiscal_year_end"])[:2]
        issuer["fiscal_month"] = int(month) if month.isdigit() and 1 <= int(month) <= 12 else 0
        issuer["exclusions"] = exclusion_reasons(issuer, used, phase9, financebench)
        issuer["pool"] = "excluded" if issuer["exclusions"] else "reserve"
        issuer["period_end"] = None
        issuer["accession"] = None
        issuer["period_stratum"] = "none"
        issuer["slots_itemised"] = 0
        issuer["slots_refused"] = 0
    issuers.sort(key=lambda row: row["rank"])

    eligible = [issuer for issuer in issuers if issuer["pool"] == "reserve"]
    cursor = 0
    pools: dict[str, list[str]] = {name: [] for name in POOL_ORDER}
    for name in POOL_ORDER:
        size = POOL_SIZES[name]
        for issuer in eligible[cursor: cursor + size]:
            issuer["pool"] = name
            pools[name].append(issuer["cik"])
        cursor += size
    reserve = [issuer["cik"] for issuer in eligible[cursor:]]
    for issuer in eligible[cursor:]:
        issuer["pool"] = "reserve"

    exclusions: dict[str, list[str]] = {}
    for issuer in issuers:
        if issuer["pool"] == "excluded":
            exclusions[issuer["cik"]] = list(issuer["exclusions"])

    accounted = sum(len(ciks) for ciks in pools.values()) + len(reserve) + len(exclusions)
    reason_counts: dict[str, int] = {}
    for codes in exclusions.values():
        for code in codes:
            reason_counts[code] = reason_counts.get(code, 0) + 1

    return {
        "issuers": issuers,
        "pools": pools,
        "reserve": reserve,
        "exclusions": exclusions,
        "duplicates": duplicates,
        "inputs": inputs,
        "counts": {
            "issuers_discovered": len(issuers),
            "issuers_eligible": len(eligible),
            "issuers_excluded": len(exclusions),
            "duplicates": len(duplicates),
            "pool_sizes": {name: len(pools[name]) for name in POOL_ORDER},
            "pool_targets": dict(POOL_SIZES),
            "reserve": len(reserve),
            "accounted": accounted,
            "accounted_complete": accounted == len(issuers),
            "exclusion_reason_counts": dict(sorted(reason_counts.items())),
            "shortfall": {
                name: max(0, POOL_SIZES[name] - len(pools[name])) for name in POOL_ORDER
            },
        },
    }
