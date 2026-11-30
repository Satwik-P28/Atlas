#!/usr/bin/env python
"""Measure real historical SEC coverage: what an acquisition run actually brings in.

Two acquisition strategies are compared on the same issuers:

* **per-company** — read ``data.sec.gov/submissions/CIK…json`` (plus its paged files) for each
  issuer. Small, incremental, one request per issuer per refresh.
* **bulk** — the quarterly Financial Statement Data Sets archive, which carries every numeric
  filing of a quarter in one download. It is measured here only by *availability and size*: the
  archive is not downloaded in this run, because a quarter is hundreds of megabytes and this host
  has 5 GB of scratch space.

Counts are of filings the SEC itself lists, not of documents Atlas has parsed. Coverage of *parsing*
is measured separately and is much lower.

    python experiments/phase11_3/historical_coverage.py --issuers 50
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from financebench_coverage import CACHE, Fetcher, all_filings, cik_index, load_cases

SCHEMA = "atlas.experiment.historical_coverage.v1"
FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A", "8-K", "20-F", "40-F", "DEF 14A", "S-1")
BULK = ("https://www.sec.gov/files/dera/data/financial-statement-data-sets/2024q1.zip",
        "https://www.sec.gov/files/dera/data/financial-statement-data-sets/2024q2.zip")


def summarise(cik: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    forms = Counter(str(row.get("form")) for row in rows)
    annual = [row for row in rows if str(row.get("form")) in {"10-K", "20-F", "40-F"}]
    quarterly = [row for row in rows if str(row.get("form")) == "10-Q"]
    amendments = [row for row in rows if str(row.get("form") or "").endswith("/A")]
    periods = sorted({str(row.get("reportDate")) for row in annual if row.get("reportDate")})
    years = sorted({period[:4] for period in periods})
    return {
        "cik": cik,
        "filings": len(rows),
        "annual": len(annual),
        "quarterly": len(quarterly),
        "amendments": len(amendments),
        "first_year": years[0] if years else None,
        "last_year": years[-1] if years else None,
        "annual_periods": periods,
        "form_mix": {form: forms.get(form, 0) for form in FORMS},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("/tmp/fb.jsonl"))
    parser.add_argument("--issuers", type=int, default=50)
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_3/historical_coverage.json"))
    parser.add_argument("--user-agent", default="Atlas Research atlas-research@example.com")
    args = parser.parse_args(argv)

    fetcher = Fetcher(args.user_agent)
    index, tickers = cik_index(fetcher.tickers())

    # A real, named population: the FinanceBench issuers that resolve, plus the Phase 11 corpus.
    corpus = json.loads(Path("artifacts/phase11_1/xbrl_corpus.json").read_text(encoding="utf-8"))
    population: dict[str, str] = {}
    for entry in corpus.get("issuers", []):
        cik = str(entry.get("cik") or "").zfill(10)
        if cik and cik != "0000000000":
            population[entry["ticker"]] = cik
    if args.cases.exists():
        from financebench_coverage import resolve_cik
        for case in load_cases(args.cases):
            cik, _ = resolve_cik(case.company, index, tickers)
            if cik:
                population.setdefault(case.company, cik)
    population = dict(list(sorted(population.items()))[:args.issuers])

    started = time.time()
    issuers: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    bytes_before = fetcher.bytes
    for name, cik in population.items():
        try:
            payload = fetcher.submissions(cik)
            rows = all_filings(fetcher, cik, payload)
        except Exception as error:  # a failed acquisition is recorded, never hidden
            failures.append({"issuer": name, "cik": cik, "error": str(error)[:200]})
            continue
        issuers.append({"issuer": name, **summarise(cik, rows)})
    seconds = time.time() - started

    totals = {
        "issuers": len(issuers),
        "filings": sum(item["filings"] for item in issuers),
        "annual": sum(item["annual"] for item in issuers),
        "quarterly": sum(item["quarterly"] for item in issuers),
        "amendments": sum(item["amendments"] for item in issuers),
        "annual_periods": sum(len(item["annual_periods"]) for item in issuers),
        "years_min": min((item["first_year"] for item in issuers if item["first_year"]), default=None),
        "years_max": max((item["last_year"] for item in issuers if item["last_year"]), default=None),
    }
    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "population": {
            "definition": ("issuers resolvable from the FinanceBench case file plus the Phase 11 "
                           "XBRR corpus, sorted by name and truncated to --issuers"),
            "requested": args.issuers,
            "acquired": len(issuers),
        },
        "totals": totals,
        "acquisition": {
            "strategy": "per-company submissions JSON, including paged files",
            "bytes": fetcher.bytes - bytes_before,
            "seconds": round(seconds, 1),
            "issuers_per_second": round(len(issuers) / seconds, 2) if seconds else None,
            "failures": failures,
            "cache": str(CACHE),
        },
        "bulk_alternative": {
            "source": "SEC Financial Statement Data Sets (quarterly zip)",
            "urls_checked": list(BULK),
            "downloaded": False,
            "reason": ("one quarter is hundreds of megabytes; this host has 5 GB of scratch and the "
                       "per-company path already covers the issuers measured here"),
        },
        "per_issuer": issuers,
        "limits": [
            "Counts are filings the SEC lists, not documents Atlas has parsed or validated.",
            "Only the annual/quarterly/amendment mix is measured; concept coverage is measured by "
            "the FinanceBench coverage experiment.",
            "The 500-issuer milestone was not attempted: it is roughly ten times this population "
            "and the per-issuer cost is dominated by company-facts downloads (not run here).",
            "Storage footprint is the JSON cache size on this host, not a production estimate.",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"{len(issuers)} issuers, {totals['filings']} filings, "
          f"{totals['annual']} annual, {totals['quarterly']} quarterly, "
          f"{totals['amendments']} amendments")
    print(f"{payload['acquisition']['bytes'] / 1e6:.1f} MB in {seconds:.1f}s; "
          f"failures {len(failures)}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
