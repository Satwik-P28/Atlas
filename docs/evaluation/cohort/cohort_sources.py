"""Issuer discovery and recruitment pools.

Revision 0.6, from GT-R3-B6 and GT-R4-B4:

  * `discover_issuers` reads committed snapshots.  That is the pilot path and it
    cannot fill the pools, because the snapshot is exhausted under the binding
    exclusions;
  * `load_universe` and `prospective_plan` read the `company_tickers.json`
    issuer universe and allocate candidates.  The prior-cohort, `phase9/sec` and
    FinanceBench exclusions are rebuilt from committed evidence when the caller
    supplies none, PR #81 is recorded as `not_merged`, and an unknown fact check
    is marked `fact_eligibility_unverified`, never eligible;
  * `period_eligible` states the twelve-month minimum period age with a
    date-based comparison and a stated leap-day rule;
  * a plan contains candidate allocation only.  Provisional items are not
    certified slots, and no plan records a certified slot (GT-R3-B6).

Revision 0.6.1 records provenance from the input path, not from the size of the
resulting set, and keeps the PR #81 status separate from that provenance
(GT-R4-B4.1).

Every discovered CIK is still accounted for exactly once: in one disjoint pool,
held in the finite reserve, or excluded with at least one recorded reason.
"""

from __future__ import annotations

import json
from datetime import date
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


PROSPECTIVE_EXCLUSION_CODES = (
    "used_prior_cohort",
    "phase9_snapshot",
    "financebench_issuer",
    "pr81_issuer",
    "financial_sic",
    "no_annual_usd_xbrl",
    "sic_unavailable",
    "fact_eligibility_unverified",
    "pool_blocks_full",
)


def load_universe(root: Path, path: str | None = None) -> list[dict[str, Any]]:
    """The SEC issuer universe from `company_tickers.json`, or a metadata file.

    This is the prospective recruitment population.  The snapshot discovery in
    `discover_issuers` is the pilot path; it cannot fill the pools.
    """
    target = Path(path) if path else root / "company_tickers.json"
    if not target.is_absolute():
        target = root / target
    if not target.exists():
        return []
    doc = json.loads(target.read_text())
    if isinstance(doc, dict):
        entries = [
            {"cik": str(row.get("cik_str") or row.get("cik") or "").zfill(10),
             "ticker": row.get("ticker", ""), "name": row.get("title") or row.get("name") or ""}
            for row in doc.values()
        ]
    else:
        entries = [
            {"cik": str(row.get("cik") or "").zfill(10),
             "ticker": row.get("ticker", ""), "name": row.get("name") or row.get("title") or ""}
            for row in doc
        ]
    return sorted({entry["cik"]: entry for entry in entries if entry["cik"]}.values(), key=lambda row: row["cik"])


def _same_day_previous_year(value: date) -> date:
    """The same calendar date one year earlier.  Feb 29 maps to Feb 28."""
    try:
        return value.replace(year=value.year - 1)
    except ValueError:
        return value.replace(year=value.year - 1, day=28)


def period_eligible(period_end: str | None, freeze: str, *, has_prior_year: bool) -> bool:
    """The period rule: closed at least twelve months before the freeze.

    A period end is eligible when it is on or before the same calendar date one
    year before the freeze.  The comparison is on dates, so month lengths and
    leap days cannot make it wrong; Feb 29 compares with Feb 28.  A prior year
    in the same accession is required (GT-R4-B4).
    """
    if not period_end or not has_prior_year:
        return False
    end = date.fromisoformat(period_end)
    frozen = date.fromisoformat(freeze)
    return end <= _same_day_previous_year(frozen)


def prospective_exclusions(
    issuer: dict[str, Any],
    *,
    used: set[str],
    phase9: set[str],
    financebench: set[str],
    pr81: set[str],
    annual_usd_facts: bool | None,
) -> list[str]:
    """Every documented eligibility rule, with an explicit unknown state.

    `annual_usd_facts` is `None` when the fact check cannot run offline.  Such
    an issuer is not silently eligible: it is marked unverified.
    """
    reasons: list[str] = []
    if issuer["cik"] in used:
        reasons.append("used_prior_cohort")
    if issuer["cik"] in phase9:
        reasons.append("phase9_snapshot")
    if issuer["cik"] in financebench:
        reasons.append("financebench_issuer")
    if issuer["cik"] in pr81:
        reasons.append("pr81_issuer")
    sic = issuer.get("sic")
    if sic is None:
        reasons.append("sic_unavailable")
    elif FINANCIAL_SIC_MIN <= sic <= FINANCIAL_SIC_MAX:
        reasons.append("financial_sic")
    if annual_usd_facts is None:
        reasons.append("fact_eligibility_unverified")
    elif not annual_usd_facts:
        reasons.append("no_annual_usd_xbrl")
    return reasons


def prospective_plan(
    root: Path,
    *,
    path: str | None = None,
    used: set[str] | None = None,
    phase9: set[str] | None = None,
    financebench: set[str] | None = None,
    pr81: set[str] | None = None,
    sic: dict[str, int | None] | None = None,
    annual_usd_facts: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Allocate candidates for future recruitment, not for the pilot.

    Every mandatory exclusion set is rebuilt from the repository evidence when
    the caller does not supply it: the prior-cohort CIKs, the `phase9/sec` CIKs
    and the FinanceBench filers.  `provenance` records the input path for each
    set, `repository` or `caller` or `unavailable`, and it never depends on the
    size of the set.  The PR #81 set is empty because PR #81 never merged;
    `status` records that as `not_merged` separately from which path supplied
    the set.  SIC codes and annual-fact eligibility need a source lookup and
    stay caller supplied, and an absent value is unverified rather than
    eligible (GT-R4-B4, GT-R4-B4.1).

    Every candidate is placed in one pool, in the reserve, or excluded with at
    least one code.  The result is a candidate allocation.  It contains no
    certified slot, because certification is disabled and no fact check has run
    for a real filing (GT-R3-B6).
    """
    issuers = load_universe(root, path)
    # Provenance follows the input path, never the size of the resulting set:
    # a caller-supplied set stays `caller` even when it is empty or non-empty
    # (GT-R4-B4.1).
    used_from_repository = used is None
    phase9_from_repository = phase9 is None
    financebench_from_repository = financebench is None
    used = used_issuers(root) if used_from_repository else used
    phase9 = phase9_ciks(root) if phase9_from_repository else phase9
    financebench = financebench_ciks(root) if financebench_from_repository else financebench
    pr81_supplied = pr81 is not None
    sic_supplied = sic is not None
    annual_supplied = annual_usd_facts is not None
    pr81 = set() if pr81 is None else pr81
    sic = sic or {}
    annual_usd_facts = annual_usd_facts or {}
    provenance = {
        "used": "repository" if used_from_repository else "caller",
        "phase9": "repository" if phase9_from_repository else "caller",
        "financebench": "repository" if financebench_from_repository else "caller",
        "pr81": "caller" if pr81_supplied else "unavailable",
        "sic": "caller" if sic_supplied else "unavailable",
        "annual_usd_facts": "caller" if annual_supplied else "unavailable",
    }
    status = {"pr81": "caller_supplied" if pr81_supplied else "not_merged"}

    for issuer in issuers:
        issuer["sic"] = sic.get(issuer["cik"])
        issuer["rank"] = sha256_bytes(f"{SEED}|{issuer['cik']}".encode())
        issuer["exclusions"] = prospective_exclusions(
            issuer,
            used=used,
            phase9=phase9,
            financebench=financebench,
            pr81=pr81,
            annual_usd_facts=annual_usd_facts.get(issuer["cik"]),
        )
        issuer["pool"] = "excluded" if issuer["exclusions"] else "reserve"
    issuers.sort(key=lambda row: row["rank"])

    eligible = [issuer for issuer in issuers if issuer["pool"] == "reserve"]
    cursor = 0
    pools: dict[str, list[str]] = {name: [] for name in POOL_ORDER}
    for name in POOL_ORDER:
        for issuer in eligible[cursor: cursor + POOL_SIZES[name]]:
            issuer["pool"] = name
            pools[name].append(issuer["cik"])
        cursor += POOL_SIZES[name]
    reserve = [issuer["cik"] for issuer in eligible[cursor:]]
    exclusions = {
        issuer["cik"]: list(issuer["exclusions"])
        for issuer in issuers if issuer["pool"] == "excluded"
    }
    accounted = sum(len(ciks) for ciks in pools.values()) + len(reserve) + len(exclusions)
    return {
        "issuers": issuers,
        "pools": pools,
        "reserve": reserve,
        "exclusions": exclusions,
        "universe_size": len(issuers),
        "provenance": provenance,
        "status": status,
        "counts": {
            "universe": len(issuers),
            "eligible": len(eligible),
            "excluded": len(exclusions),
            "accounted": accounted,
            "accounted_complete": accounted == len(issuers),
            "unverified_fact_eligibility": sum(
                1 for issuer in issuers if "fact_eligibility_unverified" in issuer["exclusions"]
            ),
            "certified_slots": 0,
            "provisional_slots": 0,
            "shortfall": {name: max(0, POOL_SIZES[name] - len(pools[name])) for name in POOL_ORDER},
        },
    }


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
