"""Verify public development labels against pinned source blobs.
This is source reconciliation, not independent filing-level or human validation.
"""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from sec_candidates import build

ROOT = Path(__file__).resolve().parents[2]
DIR = Path(__file__).resolve().parent
SOURCES = {
    "fixtures/sec/companyfacts_CIK0000320193.json": "e357c3852176b49fe6958ea2db96e52968a25d2c",
    "fixtures/sec_msft/companyfacts_CIK0000789019.json": "694af714a8733fddce2e8e76ad3adacdca34cee9",
    "fixtures/sec_wmt/companyfacts_CIK0000104169.json": "34a20308af6d702a43b78663c372a0fa2cb9256f",
    "fixtures/sec_googl/companyfacts_CIK0001652044.json": "959e1d3214d3f82f6e780e5e79bd14fa67a0d7e3",
}

def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()

def check():
    expected = {}
    for path, sha in SOURCES.items():
        raw = (ROOT / path).read_bytes()
        if git_blob(raw) != sha:
            raise ValueError(f"pinned source mismatch: {path}")
        groups = defaultdict(list)
        for row in build(raw):
            key = (path, row["issuer_cik"], row["tag"], row["period_start"], row["period_end"])
            evidence = {"filed": row["cutoff_date"], "value": row["answer"], "accessions": row["accessions"]}
            groups[key].append(evidence)
        for key, observations in groups.items():
            observations.sort(key=lambda e:e["filed"])
            for e in observations:
                expected[key + ("reported_value", e["filed"])] = (e["value"], [e])
            for a,b in zip(observations, observations[1:]):
                if a["value"] != b["value"]:
                    expected[key + ("reported_value_change", a["filed"], b["filed"])] = (b["value"]-a["value"], [a,b])
    seen=set()
    counts=defaultdict(int)
    for line in (DIR/"real_dev_candidates.jsonl").read_text().splitlines():
        r=json.loads(line)
        key=(r["source_path"],r["issuer_cik"],r["tag"],r["period_start"],r["period_end"],r["kind"],*(e["filed"] for e in r["evidence"]))
        if key in seen or key not in expected:
            raise ValueError("duplicate or unexpected task")
        if expected[key] != (r["answer"],r["evidence"]):
            raise ValueError("answer or evidence mismatch")
        if r["source_git_blob"] != SOURCES[r["source_path"]] or r["split"]!="public_dev" or r["synthetic"] is not False or r["status"]!="candidate_not_filing_verified" or r["unit"]!="USD":
            raise ValueError("metadata mismatch")
        seen.add(key)
        counts[r["kind"]]+=1
    if seen != set(expected):
        raise ValueError("incomplete expected coverage")
    print(json.dumps({"status":"source_reconciled_not_filing_verified","counts":dict(counts),"total":len(seen)},sort_keys=True))

if __name__ == "__main__":
    check()
