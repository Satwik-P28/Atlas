#!/usr/bin/env python
"""Resolve the Wells Fargo 54-fact defect against the filing itself.

Phase 11.1 loaded the accession's *primary document*, ``wfc-20251231_d2.htm``, and recorded 54
facts, no contexts and no units for the whole 10-K. That is a cover page. This script fetches the
filing index, scores every candidate document with
:func:`atlas.ingestion.xbrl_instance.select_instance`, and measures the selected document with the
same Arelle call the corpus used, so the before and after numbers come from one implementation.

    python experiments/phase11_2/wfc_instance_defect.py
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from atlas.ingestion.xbrl_instance import index_names, score_document, select_instance

USER_AGENT = "AtlasResearchBot institutional-research@example.invalid"
CIK = "0000072971"
SCHEMA = "atlas.experiment.wfc_instance_resolution.v1"
#: Documents larger than this are skipped: an inline instance for a bank 10-K is far below it, and
#: a multi-hundred-megabyte exhibit is not a candidate.
MAX_DOCUMENT_BYTES = 25_000_000


def fetch(url: str, *, cache: Path, name: str, pause: float = 0.2) -> bytes:
    target = cache / name
    if target.is_file() and target.stat().st_size:
        return target.read_bytes()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 - sec.gov
        payload = response.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    time.sleep(pause)
    return payload


def measure(path: Path) -> dict[str, Any]:
    """The same reduction the 30-issuer corpus applies."""
    from arelle import Cntlr  # noqa: PLC0415

    controller = Cntlr.Cntlr(logFileName="logToBuffer")
    try:
        model = controller.modelManager.load(str(path))
        if model is None:
            return {"error": "Arelle could not load the document"}
        try:
            facts = list(model.facts)
            units = {str(getattr(getattr(fact, "unit", None), "id", "") or "")
                     for fact in facts} - {""}
            messages = [str(getattr(error, "message", "")) for error in (model.errors or [])
                        if str(getattr(error, "message", "")).strip()]
            return {
                "facts": len(facts),
                "contexts": len(model.contexts or {}),
                "units": len(units),
                "messages_with_text": len(messages),
                "message_codes": sorted({str(getattr(error, "code", "unknown"))
                                         for error in (model.errors or [])
                                         if str(getattr(error, "message", "")).strip()}),
            }
        finally:
            model.close()
    finally:
        controller.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("/tmp/atlas-xbrl-corpus"))
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_2/wfc_instance_resolution.json"))
    args = parser.parse_args(argv)

    submissions = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{CIK}.json",
                                   cache=args.cache, name=f"submissions/{CIK}.json"))
    recent = submissions["filings"]["recent"]
    filing = None
    for index, form in enumerate(recent["form"]):
        if form == "10-K":
            filing = {
                "form": form,
                "accession": recent["accessionNumber"][index],
                "document": recent["primaryDocument"][index],
                "filing_date": recent["filingDate"][index],
                "period": recent["reportDate"][index],
            }
            break
    if filing is None:
        raise SystemExit("no 10-K in the recent filings window")

    accession_path = filing["accession"].replace("-", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{accession_path}"
    index_payload = fetch(f"{base}/index.json", cache=args.cache,
                         name=f"index/{filing['accession']}.json")
    names = index_names(index_payload)

    candidates: list[tuple[str, bytes]] = []
    skipped: list[dict[str, Any]] = []
    for name in names:
        if not name.lower().endswith((".htm", ".html", ".xml")):
            skipped.append({"name": name, "reason": "not an HTML or XML document"})
            continue
        payload = fetch(f"{base}/{name}", cache=args.cache,
                        name=f"documents/{CIK}-{accession_path}-{name}")
        if len(payload) > MAX_DOCUMENT_BYTES:
            skipped.append({"name": name, "reason": f"{len(payload)} bytes exceeds the cap"})
            continue
        candidates.append((name, payload))

    selection = select_instance(candidates)
    scores = [score_document(name, payload) for name, payload in candidates]
    primary = next((item for item in scores if item.name == filing["document"]), None)

    before = measure(args.cache / "documents" / f"WFC-{filing['accession']}.htm") \
        if (args.cache / "documents" / f"WFC-{filing['accession']}.htm").is_file() \
        else {"error": "the Phase 11.1 document is not in the cache"}
    after: dict[str, Any] = {"error": "no usable instance document was found"}
    if selection.usable and selection.name:
        selected_path = args.cache / "documents" / f"{CIK}-{accession_path}-{selection.name}"
        after = measure(selected_path)
        after["document"] = selection.name

    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "issuer": {"ticker": "WFC", "cik": CIK, "name": submissions.get("name")},
        "filing": filing,
        "rights": ("SEC EDGAR filing retrieved from www.sec.gov for measurement; the document is "
                   "not redistributed and only derived counts are recorded."),
        "phase11_1_measurement": before,
        "selection": selection.as_dict(),
        "candidates": [
            {"name": item.name, "bytes": item.bytes, "inline_facts": item.inline_facts,
             "contexts": item.contexts, "usable": item.usable,
             "is_primary_document": item.name == filing["document"]}
            for item in scores
        ],
        "skipped": skipped,
        "phase11_2_measurement": after,
        "verdict": (
            "resolved: the primary document is a cover page and the selected document carries the "
            "instance" if selection.usable else
            "unresolved: no candidate document carries an xbrli:context"),
        "expected_behaviour": ("selection must reject a document with no xbrli:context and choose "
                               "the document with the most inline facts among the usable ones"),
        "regression_fixture": "fixtures/xbrl_instance_selection/",
        "regression_test": "tests/test_xbrl_instance_selection.py",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")

    print(f"primary document {filing['document']}: "
          f"{primary.inline_facts if primary else '?'} fact tags, "
          f"{primary.contexts if primary else '?'} contexts")
    print(f"selected {selection.name}: {selection.reason}")
    print(f"before {before}")
    print(f"after  {after}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
