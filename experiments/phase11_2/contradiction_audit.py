#!/usr/bin/env python
"""Classify every intra-document duplicate-fact group in the 30-issuer corpus.

Phase 11.1 reported "218 contradictory fact groups" from a key of
``(concept, context, unit)``. That count is a *candidate* list, not a finding. This script rebuilds
the groups with the full fact payload and puts each one through
:func:`atlas.institutional.fact_consistency.classify_group`, which explains the difference before
calling it an error. It also measures the opposite mistake: grouping by concept alone, which is how
a context-blind normaliser manufactures contradictions out of facts that legitimately differ by
period or dimension member.

    python experiments/phase11_2/contradiction_audit.py
    python experiments/phase11_2/contradiction_audit.py --cache /tmp/atlas-xbrl-corpus \\
        --out artifacts/phase11_2/contradiction_audit.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from atlas.institutional.fact_consistency import (
    CATEGORIES,
    FactGroup,
    Observation,
    classify_group,
)

SCHEMA = "atlas.experiment.contradiction_audit.v1"
CORPUS_ARTIFACT = Path("artifacts/phase11_1/xbrl_corpus.json")


def _context_signature(context: Any) -> str:
    """Entity, period and dimension members: the content, not the context identifier."""
    if context is None:
        return "<no context>"
    entity = str(getattr(context, "entityIdentifier", "") or "")
    if getattr(context, "isInstantPeriod", False):
        period = f"instant {getattr(context, 'instantDatetime', '')}"
    else:
        period = (f"duration {getattr(context, 'startDatetime', '')}"
                  f"..{getattr(context, 'endDatetime', '')}")
    dims = []
    for dimension, member in sorted((getattr(context, "qnameDims", {}) or {}).items()):
        rendered = getattr(member, "memberQname", None) or getattr(member, "typedMember", "")
        dims.append(f"{dimension}={rendered}")
    return f"{entity}|{period}|{','.join(dims)}"


def _unit_signature(unit: Any) -> str:
    if unit is None:
        return "<no unit>"
    measures = getattr(unit, "measures", None)
    if isinstance(measures, tuple) and len(measures) == 2:
        numerator = " ".join(str(item) for item in measures[0])
        denominator = " ".join(str(item) for item in measures[1])
        return f"{numerator} / {denominator}" if denominator else numerator
    if isinstance(measures, list) and measures:
        return " ".join(str(item) for item in measures)
    return str(getattr(unit, "id", "") or "<anonymous unit>")


def audit_document(model: Any) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], FactGroup] = {}
    concept_only: dict[tuple[str, str], set[str]] = defaultdict(set)
    facts = list(model.facts)
    for fact in facts:
        concept = fact.qname
        name = str(concept)
        context_key = _context_signature(getattr(fact, "context", None))
        unit_key = _unit_signature(getattr(fact, "unit", None))
        observation = Observation(
            concept=name,
            value=getattr(fact, "value", None),
            decimals=getattr(fact, "decimals", None),
            scale=getattr(fact, "scale", None),
            nil=str(getattr(fact, "xsiNil", "")) in {"true", "True"},
            hidden=bool(getattr(fact, "isHidden", False)),
            namespace=concept.namespaceURI or "",
            fact_id=str(getattr(fact, "id", "") or ""),
        )
        key = (name, context_key, unit_key)
        group = groups.setdefault(key, FactGroup(name, context_key, unit_key,
                                                 observation.namespace))
        group.observations.append(observation)
        if observation.value is not None:
            concept_only[(name, unit_key)].add(observation.value)

    candidates = [group for group in groups.values() if len(group.distinct_values) > 1]
    categorised: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for group in candidates:
        key = classify_group(group)
        categorised[key].append({
            "concept": group.concept,
            "context": group.context,
            "unit": group.unit,
            "values": group.distinct_values,
            "decimals": sorted({str(item.decimals) for item in group.observations}),
            "scales": sorted({str(item.scale) for item in group.observations
                              if item.scale is not None}),
            "nil": any(item.nil for item in group.observations),
            "hidden": any(item.hidden for item in group.observations),
            "fact_count": len(group.observations),
        })

    apparent = {key: values for key, values in concept_only.items() if len(values) > 1}
    return {
        "facts": len(facts),
        "contexts": len(model.contexts or {}),
        "distinct_fact_groups": len(groups),
        "candidate_groups": len(candidates),
        "candidates_by_category": {key: len(value) for key, value in categorised.items()},
        "categories": categorised,
        "context_blind": {
            "concept_unit_pairs_with_multiple_values": len(apparent),
            "note": ("Grouping by concept and unit alone reports many more 'conflicts'; almost "
                     "all are facts for different periods or different dimension members."),
        },
    }


def load(path: Path) -> Any:
    from arelle import Cntlr  # noqa: PLC0415 - optional dependency, imported on use

    controller = Cntlr.Cntlr(logFileName="logToBuffer")
    try:
        model = controller.modelManager.load(str(path))
        if model is None:
            raise RuntimeError("Arelle could not load the document")
        try:
            return audit_document(model)
        finally:
            model.close()
    finally:
        controller.close()


def build(corpus: dict[str, Any], cache: Path) -> dict[str, Any]:
    per_issuer: list[dict[str, Any]] = []
    totals: Counter = Counter()
    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    excluded: list[dict[str, Any]] = []
    for entry in corpus["issuers"]:
        ticker = entry["ticker"]
        filing = entry.get("10-k") or {}
        accession = filing.get("accession")
        document = cache / "documents" / f"{ticker}-{accession}.htm"
        if not document.is_file():
            excluded.append({"ticker": ticker, "reason": "filing not in the local cache"})
            continue
        record: dict[str, Any] = {"ticker": ticker, "sector": entry["sector"],
                                  "accession": accession, "document": document.name}
        try:
            measured = load(document)
        except (RuntimeError, ValueError) as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
            excluded.append({"ticker": ticker, "reason": record["error"]})
            per_issuer.append(record)
            continue
        # A document with facts but no contexts is not a filing instance. Wells Fargo's entry is
        # exactly this: the SEC "primary document" is the cover page.
        if measured["contexts"] == 0:
            record["excluded"] = ("no xbrli:context: the selected document is not the XBRL "
                                  "instance for this filing")
            excluded.append({"ticker": ticker, "reason": record["excluded"],
                             "facts": measured["facts"]})
            per_issuer.append(record)
            continue
        record.update({key: measured[key] for key in
                       ("facts", "contexts", "distinct_fact_groups", "candidate_groups",
                        "candidates_by_category", "context_blind")})
        per_issuer.append(record)
        totals["facts"] += measured["facts"]
        totals["candidate_groups"] += measured["candidate_groups"]
        for category, items in measured["categories"].items():
            by_category[category].extend({**item, "ticker": ticker} for item in items)
            totals[category] += len(items)

    category_report = []
    for key, definition, determination in CATEGORIES:
        items = by_category.get(key, [])
        category_report.append({
            "key": key,
            "count": len(items),
            "definition": definition,
            "determination": determination,
            "issuers": sorted({item["ticker"] for item in items}),
            "examples": items[:8],
        })

    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "corpus_artifact": str(CORPUS_ARTIFACT),
            "cache": "local copy of SEC EDGAR filings (not redistributed)",
            "issuers_in_corpus": corpus.get("corpus_evaluated"),
        },
        "method": {
            "grouping": ("facts sharing concept, context content (entity, period, dimension "
                         "members) and unit signature"),
            "precision_rule": ("consistent when |a-b| <= 0.5*10^-decimals_a + "
                               "0.5*10^-decimals_b; decimals=INF is exact"),
            "order": [key for key, _definition, _determination in CATEGORIES],
            "no_silent_exclusion": ("every candidate group is classified into exactly one "
                                    "category and every issuer is listed, including the ones "
                                    "excluded with a reason"),
        },
        "totals": {
            "issuers_evaluated": sum(1 for item in per_issuer if "candidate_groups" in item),
            "issuers_excluded": len(excluded),
            "facts": totals["facts"],
            "candidate_groups": totals["candidate_groups"],
            "by_category": {key: totals[key] for key, _definition, _determination in CATEGORIES},
        },
        "categories": category_report,
        "genuine_contradictions": by_category.get("genuine_contradiction", []),
        "excluded_issuers": excluded,
        "per_issuer": per_issuer,
        "limits": [
            "The 30 filings are the most recent annual reports of a fixed issuer list, not a "
            "random sample of filers.",
            "A reconciled group is consistent with its own stated precision; it is not proof that "
            "the number is economically right.",
            "Arelle's fact model supplies the observations; a parser defect shared by Arelle and "
            "Atlas would be invisible here.",
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=CORPUS_ARTIFACT)
    parser.add_argument("--cache", type=Path, default=Path("/tmp/atlas-xbrl-corpus"))
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_2/contradiction_audit.json"))
    args = parser.parse_args(argv)

    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))
    payload = build(corpus, args.cache)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    totals = payload["totals"]
    print(f"{totals['issuers_evaluated']} issuers, {totals['facts']} facts, "
          f"{totals['candidate_groups']} candidate groups")
    for key, count in totals["by_category"].items():
        print(f"  {key:34s} {count}")
    print(f"excluded: {[item['ticker'] for item in payload['excluded_issuers']]}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
