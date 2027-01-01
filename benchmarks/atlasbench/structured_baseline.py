"""Exact structured retrieval and date-blind negative control on public dev.
Predictions derive from source facts and question text, never answer labels.
This is a structured-data diagnostic, not a full-text RAG or model leaderboard.
"""
import json
import re
from collections import defaultdict
from pathlib import Path
from evaluate import rows, public_input, evaluate

ROOT=Path(__file__).resolve().parents[2]
DIR=Path(__file__).resolve().parent
QUERY=re.compile(r"For issuer CIK (\d{10}), what USD value for us-gaap:(\w+), period (instant|\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}), appears in annual filings dated (\d{4}-\d{2}-\d{2})\?")
CHANGE=re.compile(r"For issuer CIK (\d{10}), what is the signed USD difference \(later minus earlier\) between values of us-gaap:(\w+), period (instant|\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}), in annual filings dated (\d{4}-\d{2}-\d{2}) and (\d{4}-\d{2}-\d{2})\?")

def index():
    paths=list((ROOT/"fixtures").glob("sec*/companyfacts_CIK*.json"))
    # Explicit allowlist of the four full archived issuers.
    paths=[p for p in paths if p.parent.name in {"sec","sec_msft","sec_wmt","sec_googl"}]
    paths.extend(p for p in (ROOT/"fixtures/phase9/sec").glob("*/companyfacts.json") if p.parent.name not in {"AAPL","MSFT","WMT","GOOGL"})
    out=defaultdict(lambda:defaultdict(set))
    for path in paths:
        d=json.loads(path.read_bytes())
        cik=str(int(d["cik"])).zfill(10)
        for tag,group in d.get("facts",{}).get("us-gaap",{}).items():
            for x in group.get("units",{}).get("USD",[]):
                if x.get("form") in ("10-K","10-K/A") and x.get("fp")=="FY" and type(x.get("val")) is int and x.get("filed") and x.get("end") and x.get("accn"):
                    out[(cik,tag,x.get("start") or "instant",x["end"])][x["filed"]].add((x["val"],x["accn"]))
    return out

def predict(q,idx,blind=False):
    match=QUERY.fullmatch(q["question"]) or CHANGE.fullmatch(q["question"])
    if not match: return None
    cik,tag,start,end,*dates=match.groups()
    values=idx.get((cik,tag,start,end),{})
    if not values: return None
    if blind: dates=[max(values)]*len(dates)
    resolved=[]
    for day in dates:
        obs=values.get(day,set())
        if len({v for v,a in obs})!=1: return None
        resolved.append((next(iter(obs))[0],sorted(a for v,a in obs)[0]))
    answer=resolved[0][0] if len(resolved)==1 else resolved[0][0]-resolved[1][0]
    return {"answer":answer,"accessions":sorted({a for v,a in resolved})}

def main():
    items=list(rows())
    idx=index()
    results={}
    for name,blind in (("structured_exact_date",False),("structured_date_blind",True)):
        pred={}
        for k,r in items:
            p=predict(public_input(k,r),idx,blind)
            if p is not None: pred[k]=p
        results[name]=evaluate(items,pred)
    print(json.dumps({"scope":"public development, structured facts only; no independent filing verification","results":results},indent=2))

if __name__=="__main__":
    main()
