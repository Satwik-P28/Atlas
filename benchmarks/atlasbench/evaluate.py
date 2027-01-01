"""AtlasBench public-dev evaluator. No network, no model calls, no secret holdout.
Use export to create question-only JSONL; score accepts exact integer USD answers and
accession citations. Alternate accessions for the same observation are acceptable.
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

DIR=Path(__file__).resolve().parent

def task_id(row):
    key=[row["issuer_cik"],row["tag"],row["period_start"],row["period_end"],row["kind"],[e["filed"] for e in row["evidence"]]]
    return hashlib.sha256(json.dumps(key,separators=(",",":")).encode()).hexdigest()

def rows():
    manifest=json.loads((DIR/"expanded_dev_manifest.json").read_text())
    seen=set()
    for name in ["real_dev_candidates.jsonl",*manifest["shards"]]:
        for line in (DIR/name).read_text().splitlines():
            r=json.loads(line)
            k=task_id(r)
            if k in seen: raise ValueError("duplicate identity")
            seen.add(k)
            yield k,r

def public_input(k,r):
    return {"id":k,"question":r["question"],"unit":r["unit"]}

def judge(r,p):
    if p is None:
        return {"submitted":0,"answer_exact":0,"evidence_complete":0,"evidence_precise":0,"joint_exact":0}
    answer_ok=type(p.get("answer")) is int and p["answer"]==r["answer"]
    groups=[set(e["accessions"]) for e in r["evidence"]]
    cites=p.get("accessions")
    if not isinstance(cites,list) or any(not isinstance(x,str) for x in cites):
        raise ValueError("accessions must be a list of strings")
    cited=set(cites)
    permitted=set().union(*groups)
    complete=all(cited & g for g in groups)
    precise=bool(cited) and cited<=permitted
    return {"submitted":1,"answer_exact":int(answer_ok),"evidence_complete":int(complete),"evidence_precise":int(precise),"joint_exact":int(answer_ok and complete and precise)}

def evaluate(items,predictions):
    ids={k for k,r in items}
    if set(predictions)-ids: raise ValueError("unknown prediction IDs")
    overall=Counter()
    by_kind=defaultdict(Counter)
    by_issuer=defaultdict(Counter)
    for k,r in items:
        scores=judge(r,predictions.get(k))
        for target in (overall,by_kind[r["kind"]],by_issuer[r["issuer_cik"]]):
            target["n"]+=1
            target.update(scores)
    def rates(c):
        return {"n":c["n"],**{k:v/c["n"] for k,v in c.items() if k!="n"}}
    return {"scope":"public_dev_not_independent_gold","micro":rates(overall),
            "by_kind":{k:rates(v) for k,v in sorted(by_kind.items())},
            "issuer_macro_joint_exact":sum(v["joint_exact"]/v["n"] for v in by_issuer.values())/len(by_issuer),
            "issuers":len(by_issuer)}

def read_predictions(path):
    out={}
    for line in path.read_text().splitlines():
        r=json.loads(line)
        if r["id"] in out: raise ValueError("duplicate prediction ID")
        out[r["id"]]=r
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["export","score","self-test"])
    p.add_argument("--file",type=Path)
    a=p.parse_args()
    items=list(rows())
    if a.mode=="export":
        if a.file is None: p.error("--file required")
        with a.file.open("x") as f:
            for k,r in items: f.write(json.dumps(public_input(k,r))+"\n")
    elif a.mode=="score":
        if a.file is None: p.error("--file required")
        print(json.dumps(evaluate(items,read_predictions(a.file)),indent=2))
    else:
        # Label-derived sanity controls only. These are not system benchmark scores.
        oracle={k:{"answer":r["answer"],"accessions":[e["accessions"][0] for e in r["evidence"]]} for k,r in items}
        good=evaluate(items,oracle)
        bad=evaluate(items,{})
        assert good["micro"]["joint_exact"]==1 and bad["micro"]["joint_exact"]==0
        print(json.dumps({"sanity_controls":"passed","tasks":len(items),"issuers":good["issuers"]}))

if __name__=="__main__":
    main()
