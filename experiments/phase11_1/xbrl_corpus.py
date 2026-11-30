#!/usr/bin/env python
"""Evaluate Atlas's canonical mapping assumptions against real filings with Arelle.

Arelle is used as an independent reference implementation: it is not part of Atlas and shares no
code with it. Every filing is an SEC public record (U.S. federal government work, no
redistribution restriction), retrieved from `www.sec.gov` with an identifying User-Agent and a
polite delay between requests. Nothing is re-published here; the corpus is downloaded into a
temporary directory and only derived measurements are recorded.

Ten checks per filing, in the order the phase plan lists them:

1. context identification          — contexts, and whether every fact's context resolves
2. entity and period alignment     — facts whose context entity is not the filing's entity
3. currency and scale handling     — units in use, ``decimals`` and inline ``scale`` values
4. consolidated vs dimensional     — facts with and without a dimension member
5. calculation relationships       — calculation linkbase inconsistencies Arelle reports
6. custom taxonomy extensions      — namespaces outside us-gaap/dei/srt
7. duplicate/contradictory facts   — same (concept, context, unit), different value
8. restatement detection           — a 10-K/A for the same period as the 10-K
9. cross-filer comparability       — concept coverage shared across issuers
10. original taxonomy identifiers  — the element QNames are kept verbatim, never renamed

    python experiments/phase11_1/xbrl_corpus.py --limit 3 --out artifacts/phase11_1/xbrl_corpus.json
    python experiments/phase11_1/xbrl_corpus.py --only AAPL JPM --cache /tmp/xbrl
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

USER_AGENT = "AtlasResearchBot institutional-research@example.invalid"
SCHEMA = "atlas.experiment.xbrl_corpus.v1"

#: Thirty issuers across eight sectors. CIKs are the SEC's own identifiers.
CORPUS: tuple[tuple[str, str, str], ...] = (
    ("AAPL", "technology", "0000320193"),
    ("MSFT", "technology", "0000789019"),
    ("NVDA", "technology", "0001045810"),
    ("ORCL", "technology", "0001341439"),
    ("JPM", "banking", "0000019617"),
    ("BAC", "banking", "0000070858"),
    ("WFC", "banking", "0000072971"),
    ("C", "banking", "0000831001"),
    ("AIG", "insurance", "0000005272"),
    ("MET", "insurance", "0001099219"),
    ("PRU", "insurance", "0001137774"),
    ("ALL", "insurance", "0000899051"),
    ("CAT", "manufacturing", "0000018230"),
    ("GE", "manufacturing", "0000040545"),
    ("DE", "manufacturing", "0000315189"),
    ("MMM", "manufacturing", "0000066740"),
    ("WMT", "retail", "0000104169"),
    ("TGT", "retail", "0000027419"),
    ("HD", "retail", "0000354950"),
    ("COST", "retail", "0000909832"),
    ("XOM", "energy", "0000034088"),
    ("CVX", "energy", "0000093410"),
    ("COP", "energy", "0001163165"),
    ("SLB", "energy", "0000087347"),
    ("DUK", "utilities", "0001326160"),
    ("SO", "utilities", "0000092122"),
    ("D", "utilities", "0000715957"),
    ("AEP", "utilities", "0000004904"),
    ("SPG", "reit", "0001063761"),
    ("O", "reit", "0000726728"),
)

CORE_NAMESPACES = ("us-gaap", "dei", "srt", "country", "us-gaap-", "xbrli", "xbrldi", "link",
                   "xlink", "iso4217")


def _get(url: str, *, cache: Path, name: str, pause: float = 0.25) -> bytes:
    target = cache / name
    if target.is_file() and target.stat().st_size > 0:
        return target.read_bytes()
    # No Accept-Encoding: urllib does not transparently decode gzip, and decoding it by hand
    # here would be a second place to get wrong.
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 - sec.gov
        payload = response.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    time.sleep(pause)
    return payload


def latest_filings(cik: str, *, cache: Path) -> dict[str, Any]:
    raw = _get(f"https://data.sec.gov/submissions/CIK{cik}.json", cache=cache,
               name=f"submissions/{cik}.json")
    payload = json.loads(raw)
    recent = payload["filings"]["recent"]
    found: dict[str, Any] = {}
    for index, form in enumerate(recent["form"]):
        if form not in {"10-K", "10-K/A", "10-Q", "10-Q/A"}:
            continue
        period = recent["reportDate"][index]
        entry = {
            "form": form,
            "accession": recent["accessionNumber"][index],
            "document": recent["primaryDocument"][index],
            "filing_date": recent["filingDate"][index],
            "period": period,
        }
        # Keep the newest of each (form, period) pair; a 10-K/A later than the 10-K is the
        # restatement signal this corpus is meant to catch.
        key = f"{form}:{period}"
        found.setdefault(key, entry)
    return {"cik": cik, "entity_name": payload.get("name"), "filings": found}


def document_url(cik: str, accession: str, document: str) -> str:
    return (f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
            f"{accession.replace('-', '')}/{document}")


def resolve_instance(cik: str, accession: str, *, cache: Path,
                     ticker: str) -> tuple[Path | None, dict[str, Any]]:
    """Find the document inside a filing that actually carries the XBRL instance.

    The submissions feed names a *primary document*, which for some filers is a cover page with
    ``dei`` facts and no ``xbrli:context`` — Wells Fargo's 10-K is one. Selecting on content is
    the only rule that works across filing agents, so the index is read and scored.
    """
    from atlas.ingestion.xbrl_instance import index_names, select_instance  # noqa: PLC0415

    index_url = (f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                 f"{accession.replace('-', '')}/index.json")
    names = index_names(_get(index_url, cache=cache, name=f"index/{accession}.json"))
    candidates: list[tuple[str, bytes]] = []
    for name in names:
        if not name.lower().endswith((".htm", ".html", ".xml")):
            continue
        try:
            payload = _get(document_url(cik, accession, name), cache=cache,
                           name=f"documents/{ticker}-{accession}-{name}")
        except (urllib.error.URLError, OSError):
            continue
        if len(payload) > 25_000_000:
            continue
        candidates.append((name, payload))
    selection = select_instance(candidates)
    if not selection.usable or not selection.name:
        return None, selection.as_dict()
    return cache / f"documents/{ticker}-{accession}-{selection.name}", selection.as_dict()


def analyse(model: Any) -> dict[str, Any]:
    """Reduce one Arelle modelXbrl to the measurements the phase plan asks for."""
    from arelle import XbrlConst  # noqa: PLC0415 - imported once Arelle is in use

    facts = list(model.facts)
    contexts = model.contexts
    # Every context in one filing names the same entity; the most common identifier is the
    # filing entity, and a fact under a different one is an alignment defect worth counting.
    filing_entity = Counter(str(getattr(context, "entityIdentifier", "") or "")
                            for context in contexts.values()).most_common(1)
    filing_entity = filing_entity[0][0] if filing_entity else ""
    entity_of_context: dict[str, str] = {}
    dimensional: dict[str, bool] = {}
    for context_id, context in contexts.items():
        entity_of_context[context_id] = str(getattr(context, "entityIdentifier", "") or "")
        dimensional[context_id] = bool(getattr(context, "qnameDims", {}))

    units = Counter()
    decimals = Counter()
    scale_values = Counter()
    by_fact: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    concept_counter: Counter = Counter()
    namespaces: Counter = Counter()
    mismatched_entity = 0
    dimensional_facts = 0
    consolidated_facts = 0
    nil_facts = 0
    for fact in facts:
        concept = fact.qname
        namespaces[concept.namespaceURI or ""] += 1
        concept_counter[str(concept)] += 1
        unit = getattr(fact, "unit", None)
        if unit is not None:
            units[str(getattr(unit, "id", "") or "")] += 1
        if getattr(fact, "decimals", None) is not None:
            decimals[str(fact.decimals)] += 1
        if getattr(fact, "scale", None) is not None:
            scale_values[str(fact.scale)] += 1
        if getattr(fact, "xsiNil", None) in ("true", True):
            nil_facts += 1
        context = fact.context
        if context is not None:
            if dimensional.get(context.id, False):
                dimensional_facts += 1
            else:
                consolidated_facts += 1
            entity = entity_of_context.get(context.id, "")
            if entity and entity != filing_entity:
                mismatched_entity += 1
        key = (str(concept), str(getattr(fact.context, "id", "")),
               str(getattr(getattr(fact, "unit", None), "id", "")))
        value = getattr(fact, "value", None)
        if value is not None:
            by_fact[key].add(str(value))

    contradictory = {key: sorted(values) for key, values in by_fact.items() if len(values) > 1}
    extensions = sorted({namespace for namespace in namespaces
                         if namespace and not any(token in namespace
                                                  for token in CORE_NAMESPACES)})
    calc_inconsistencies = [error for error in (model.errors or [])
                            if "calc" in str(getattr(error, "code", "")).lower()
                            or "summation" in str(getattr(error, "message", "")).lower()]
    return {
        "contexts": len(contexts),
        "dimensional_contexts": sum(1 for value in dimensional.values() if value),
        "facts": len(facts),
        "nil_facts": nil_facts,
        "consolidated_facts": consolidated_facts,
        "dimensional_facts": dimensional_facts,
        "entity_identifier": filing_entity,
        "facts_with_foreign_entity": mismatched_entity,
        "units": dict(sorted(units.items())),
        "decimals": dict(sorted(decimals.items())),
        "inline_scale_values": dict(sorted(scale_values.items())),
        "contradictory_fact_groups": len(contradictory),
        "contradictory_examples": [
            {"concept": key[0], "context": key[1], "unit": key[2], "values": values[:4]}
            for key, values in list(contradictory.items())[:5]],
        "extension_namespaces": extensions,
        "extension_fact_count": sum(count for namespace, count in namespaces.items()
                                    if namespace in set(extensions)),
        "calculation_inconsistencies": len(calc_inconsistencies),
        # Arelle's loader records an entry with no code and an empty message for every
        # informational event, so counting raw ``model.errors`` reports 1,272 "errors" for a
        # filing with none. Only entries that actually say something are counted here.
        "load_messages_total": len(model.errors or []),
        "validation_messages": [{"code": getattr(error, "code", None),
                                 "message": str(getattr(error, "message", ""))[:200]}
                                for error in (model.errors or [])
                                if str(getattr(error, "message", "")).strip()],
        "validation_error_codes": dict(Counter(
            str(getattr(error, "code", "unknown"))
            for error in (model.errors or [])
            if str(getattr(error, "message", "")).strip())),
        "concepts": concept_counter.most_common(),
    }


def load_and_analyse(path: Path) -> dict[str, Any]:
    from arelle import Cntlr  # noqa: PLC0415

    controller = Cntlr.Cntlr(logFileName="logToBuffer")
    try:
        model = controller.modelManager.load(str(path))
        if model is None:
            raise RuntimeError("Arelle could not load the document")
        try:
            return analyse(model)
        finally:
            model.close()
    finally:
        controller.close()


def evaluate(selection: Sequence[tuple[str, str, str]], *, cache: Path) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for ticker, sector, cik in selection:
        entry: dict[str, Any] = {"ticker": ticker, "sector": sector, "cik": cik}
        try:
            filings = latest_filings(cik, cache=cache)
            entry["entity_name"] = filings["entity_name"]
            annual = {key: value for key, value in filings["filings"].items()
                      if key.startswith("10-K")}
            if not annual:
                entry["error"] = "no 10-K in the recent filings window"
                results.append(entry)
                continue
            # Newest 10-K by filing date, and any amendment of the same period.
            ten_k = max((value for key, value in annual.items() if key.startswith("10-K:")),
                        key=lambda item: item["filing_date"], default=None)
            if ten_k is None:
                entry["error"] = "no unamended 10-K"
                results.append(entry)
                continue
            entry["10-k"] = ten_k
            amendment = annual.get(f"10-K/A:{ten_k['period']}")
            entry["amendment_for_same_period"] = amendment
            entry["restatement_detected"] = amendment is not None
            url = document_url(cik, ten_k["accession"], ten_k["document"])
            entry["document_url"] = url
            payload = _get(url, cache=cache, name=f"documents/{ticker}-{ten_k['accession']}.htm")
            local = cache / f"documents/{ticker}-{ten_k['accession']}.htm"
            entry["document_bytes"] = len(payload)
            started = time.perf_counter()
            entry["analysis"] = load_and_analyse(local)
            if entry["analysis"]["contexts"] == 0:
                # The primary document is not the instance. Repair once, by content, and keep the
                # measurement of both documents so the difference is auditable.
                repaired, resolution = resolve_instance(cik, ten_k["accession"], cache=cache,
                                                        ticker=ticker)
                entry["instance_resolution"] = resolution
                entry["primary_document_facts"] = entry["analysis"]["facts"]
                if repaired is not None:
                    entry["document"] = repaired.name
                    entry["analysis"] = load_and_analyse(repaired)
            entry["arelle_seconds"] = round(time.perf_counter() - started, 2)
        except (urllib.error.URLError, OSError, RuntimeError, ValueError) as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
        results.append(entry)
        print(f"{ticker:5s} {entry.get('error') or 'ok'} "
              f"facts={(entry.get('analysis') or {}).get('facts')} "
              f"messages={len((entry.get('analysis') or {}).get('validation_messages') or [])}",
              flush=True)
    return {"issuers": results}


def cross_filer(results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    concept_sets = {entry["ticker"]: {name for name, _count in
                                      (entry.get("analysis") or {}).get("concepts", [])}
                    for entry in results if entry.get("analysis")}
    if not concept_sets:
        return {"issuers": 0}
    shared = set.intersection(*concept_sets.values()) if concept_sets else set()
    unions = set().union(*concept_sets.values())
    extension_only = {}
    for entry in results:
        analysis = entry.get("analysis") or {}
        extension_only[entry["ticker"]] = analysis.get("extension_namespaces", [])
    return {
        "issuers": len(concept_sets),
        "shared_concept_count": len(shared),
        "union_concept_count": len(unions),
        "issuer_specific_concept_count": len(unions) - len(shared),
        "shared_examples": sorted(shared)[:25],
        "extension_namespaces_by_issuer": extension_only,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", default=None, help="tickers to include")
    parser.add_argument("--sectors", nargs="*", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--cache", type=Path, default=Path("/tmp/atlas-xbrl-corpus"))
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_1/xbrl_corpus.json"))
    args = parser.parse_args(argv)

    selection = [entry for entry in CORPUS
                 if (not args.only or entry[0] in args.only)
                 and (not args.sectors or entry[1] in args.sectors)]
    if args.limit:
        selection = selection[: args.limit]
    args.cache.mkdir(parents=True, exist_ok=True)
    payload = evaluate(selection, cache=args.cache)
    payload.update({
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "corpus_target": len(CORPUS),
        "corpus_evaluated": len(selection),
        "rights": "SEC EDGAR filings are U.S. federal government works; documents are fetched "
                  "to a temporary cache and only derived measurements are recorded here.",
        "reference_implementation": "Arelle",
        "cross_filer": cross_filer(payload["issuers"]),
    })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({len(selection)} issuers)")
    return 0


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
