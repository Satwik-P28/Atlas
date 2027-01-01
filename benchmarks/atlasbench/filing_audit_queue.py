"""Create a blinded, deterministic, task-kind-stratified filing review queue.
Run against the public bulk ZIP. Do not use this as a private model holdout.
"""
import argparse
import hashlib
import json
import zipfile
from collections import defaultdict
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("archive",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    groups=defaultdict(list)
    with zipfile.ZipFile(a.archive) as z:
        for line in z.open("candidates.jsonl"):
            r=json.loads(line)
            groups[r["kind"]].append(r)
    with a.out.open("x") as f:
        for kind,rows in sorted(groups.items()):
            for r in sorted(rows,key=lambda x:hashlib.sha256(("atlasbench-filing-audit-v1:"+x["id"]).encode()).digest())[:300]:
                item={"id":r["id"],"issuer_cik":r["issuer_cik"],"question":r["question"],"kind":kind,"tag":r["tag"],"period_start":r["period_start"],"period_end":r["period_end"],"filing_dates":[x["filed"] for x in r["evidence"]],"accession_groups":[x["accessions"] for x in r["evidence"]],"review_status":"pending_independent_filing_review"}
                f.write(json.dumps(item,sort_keys=True)+"\n")
    print(hashlib.sha256(a.out.read_bytes()).hexdigest())

if __name__=="__main__":
    main()
