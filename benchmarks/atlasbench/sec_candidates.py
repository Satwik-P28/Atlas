"""Build candidate AtlasBench tasks from locally acquired SEC Company Facts JSON.
No network, no raw filing redistribution, no human-verification claim.
"""
import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "Assets")

def build(raw):
    source_hash = hashlib.sha256(raw).hexdigest()
    doc = json.loads(raw)
    cik = str(int(doc["cik"])).zfill(10)
    rows = defaultdict(list)
    for tag in TAGS:
        for f in doc.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", []):
            if f.get("form") not in ("10-K", "10-K/A") or f.get("fp") != "FY":
                continue
            if not all(f.get(k) for k in ("end", "filed", "accn")) or type(f.get("val")) is not int:
                continue
            try:
                end, filed = date.fromisoformat(f["end"]), date.fromisoformat(f["filed"])
                if filed < end:
                    continue
                if tag != "Assets":
                    start = date.fromisoformat(f["start"])
                    if not 350 <= (end-start).days <= 380:
                        continue
                elif f.get("start"):
                    continue
            except (ValueError, KeyError, TypeError):
                continue
            rows[(tag, f.get("start"), f["end"])].append(f)
    for (tag, start, end), facts in sorted(rows.items(), key=lambda x: str(x[0])):
        dates = defaultdict(list)
        for f in facts:
            dates[f["filed"]].append(f)
        for cutoff, same_day in sorted(dates.items()):
            # No accession ordering is inferred within a day. Conflicting values are quarantined.
            if len({f["val"] for f in same_day}) != 1:
                continue
            accession = sorted({f["accn"] for f in same_day})
            identity = [cik, tag, start, end, cutoff]
            yield {"id": hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
                   "issuer_cik": cik, "tag": tag, "period_start": start, "period_end": end,
                   "cutoff_date": cutoff, "question": f"For SEC issuer CIK {cik}, what USD value was reported for us-gaap:{tag} for period {start or 'instant'} to {end}, in filings dated {cutoff}?",
                   "answer": same_day[0]["val"], "unit": "USD", "accessions": accession,
                   "source_sha256": source_hash,
                   "source_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                   "status": "candidate_not_filing_verified", "synthetic": False}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path, help="Directory of pinned Company Facts JSON files")
    p.add_argument("output", type=Path)
    p.add_argument("--max-files", type=int, default=100)
    p.add_argument("--max-bytes-per-file", type=int, default=100_000_000)
    a = p.parse_args()
    if a.max_files < 1 or a.max_bytes_per_file < 1:
        p.error("positive limits required")
    inputs = sorted(a.input.glob("CIK*.json"))[:a.max_files]
    if not inputs:
        p.error("no Company Facts input files")
    seen = set()
    count = 0
    # Exclusive output creation prevents accidental overwrite.
    with a.output.open("x", encoding="utf-8") as out:
        for f in inputs:
            if f.stat().st_size > a.max_bytes_per_file:
                raise ValueError(f"file exceeds size bound: {f}")
            for row in build(f.read_bytes()):
                if row["id"] in seen:
                    raise ValueError("duplicate fact identity")
                seen.add(row["id"])
                out.write(json.dumps(row, sort_keys=True) + "\n")
                count += 1
    print(json.dumps({"input_files": len(inputs), "candidate_tasks": count}))

if __name__ == "__main__":
    main()
