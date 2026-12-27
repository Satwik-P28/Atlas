#!/usr/bin/env python
"""Generate the landing page's workspace data from Atlas itself.

The interactive demo in ``docs/launch`` shows only what ``atlas asof`` returns for the archived
SEC facts in ``fixtures/phase9``. This script builds that database, runs the CLI once per company
and information cutoff, and keeps the annual figures. Each figure ends up in one of three states:

* one selected assertion: the page shows it as verified;
* a contradiction Atlas reported: the page lists every candidate and selects none;
* neither: the page says there is no supported record.

No value is computed, filled in or corrected here.

Usage:
    python scripts/build_site_workspace.py            # rewrite docs/launch/data/workspace.json
    python scripts/build_site_workspace.py --check    # fail if the committed file differs
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "launch" / "data" / "workspace.json"

COMPANIES = (
    ("AAPL", "0000320193", "Apple"),
    ("MSFT", "0000789019", "Microsoft"),
    ("NVDA", "0001045810", "NVIDIA"),
    ("IBM", "0000051143", "IBM"),
    ("PEP", "0000077476", "PepsiCo"),
    ("JPM", "0000019617", "JPMorgan"),
)
CONCEPTS = (
    "revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income",
    "operating_cash_flow", "cash_and_equivalents", "assets", "liabilities", "equity",
)
CUTOFFS = ("2026-12-27", "2025-12-31", "2024-12-31", "2023-12-31", "2022-12-31", "2021-12-31")
MAX_YEARS = 8


def _run(args: list[str], cwd: str) -> str:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    done = subprocess.run([sys.executable, *args], cwd=cwd, env=env, text=True,
                          capture_output=True, check=False)
    if done.returncode:
        raise SystemExit(f"{' '.join(args)} exited {done.returncode}\n{done.stderr[-2000:]}")
    return done.stdout


def _annual(item: dict[str, Any]) -> bool:
    if not item.get("period_start"):
        return False
    span = date.fromisoformat(item["period_end"]) - date.fromisoformat(item["period_start"])
    return 350 <= span.days <= 380


def _assertion(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "value": item["value"],
        "unit": item["unit"],
        "tag": item["source_concept"],
        "start": item["period_start"],
        "end": item["period_end"],
        "accession": item["accession_number"],
        "form": item["form_type"],
        "available": item["availability_time"],
        "precision": item["availability_precision"],
        "quality": item.get("quality"),
    }


def build() -> dict[str, Any]:
    evidence: dict[str, dict[str, Any]] = {}
    companies = []
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "site.db")
        # A subset build must not replace the tracked coverage report, so it gets its own path.
        _run([str(ROOT / "scripts" / "build_phase9_db.py"), "--db", db,
              "--report", str(Path(tmp) / "coverage.json"),
              "--tickers", ",".join(ticker for ticker, _, _ in COMPANIES)], tmp)
        for ticker, cik, name in COMPANIES:
            views: dict[str, Any] = {}
            for cutoff in CUTOFFS:
                answer = json.loads(_run(["-m", "atlas.cli", "--db", db, "--json", "asof",
                                          "--cik", cik, "--date", cutoff], tmp))
                if answer["truncated"]:
                    raise SystemExit(f"{ticker} {cutoff}: truncated result")
                # Contradicted years count too, so a conflict can never hide a year.
                seen = [*answer["facts"], *(item for clash in answer["contradictions"]
                                            for item in clash["candidates"])]
                ends = sorted({item["period_end"] for item in seen
                               if item["concept"] == "net_income" and _annual(item)
                               and item["form_type"].startswith("10-K")})[-MAX_YEARS:]
                rows: dict[str, dict[str, Any]] = {concept: {} for concept in CONCEPTS}

                def wanted(item: dict[str, Any], ends: list[str] = ends) -> bool:
                    return (item["concept"] in CONCEPTS and item["period_end"] in ends
                            and (item["period_start"] is None or _annual(item)))

                for fact in filter(wanted, answer["facts"]):
                    slot = rows[fact["concept"]]
                    if fact["period_end"] in slot:
                        raise SystemExit(f"{ticker} {fact['concept']} {fact['period_end']}: "
                                         "two selected annual facts")
                    record = _assertion(fact)
                    previous = evidence.setdefault(fact["evidence_id"], record)
                    if previous != record:
                        raise SystemExit(f"{fact['evidence_id']} changed between queries")
                    slot[fact["period_end"]] = fact["evidence_id"]
                for clash in filter(wanted, answer["contradictions"]):
                    slot = rows[clash["concept"]]
                    if clash["selected"] is not None or clash["period_end"] in slot:
                        raise SystemExit(f"{ticker} {clash['concept']}: unexpected contradiction")
                    for candidate in clash["candidates"]:
                        evidence.setdefault(candidate["evidence_id"], _assertion(candidate))
                    slot[clash["period_end"]] = {
                        "kind": clash["conflict_kind"],
                        "candidates": [item["evidence_id"] for item in clash["candidates"]],
                    }
                views[cutoff] = {"periods": ends, "rows": rows}
            companies.append({"ticker": ticker, "cik": cik, "name": name, "views": views})
    return {
        "schema": "atlas.site.workspace.v1",
        "source": "fixtures/phase9 (archived SEC company facts)",
        "generator": "scripts/build_site_workspace.py",
        "cutoffs": list(CUTOFFS),
        "companies": companies,
        "evidence": dict(sorted(evidence.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = json.dumps(build(), separators=(",", ":")) + "\n"
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print(f"{OUT.relative_to(ROOT)} does not match what Atlas returns", file=sys.stderr)
            return 1
        print("workspace data matches Atlas output")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
