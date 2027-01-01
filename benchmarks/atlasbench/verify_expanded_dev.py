"""Reconcile expanded public dev labels against archived Company Facts bytes.
Candidate-level validation, not original filing validation.
"""
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
DIR=Path(__file__).resolve().parent
MAX_SAFE=2**53-1

def expected_rows(raw, tags, instant):
    doc=json.loads(raw)
    groups=defaultdict(list)
    for tag in tags:
        for x in doc.get("facts",{}).get("us-gaap",{}).get(tag,{}).get("units",{}).get("USD",[]):
            if x.get("form") not in ("10-K","10-K/A") or x.get("fp")!="FY":
                continue
            if not all(x.get(k) for k in ("end","filed","accn")) or type(x.get("val")) is not int or abs(x["val"])>MAX_SAFE:
                continue
            try:
                end, filed=date.fromisoformat(x["end"]),date.fromisoformat(x["filed"])
                if filed<end:
                    continue
                if tag in instant:
                    if x.get("start"): continue
                elif not 350<=(end-date.fromisoformat(x["start"])).days<=380:
                    continue
            except (TypeError,ValueError,KeyError):
                continue
            groups[(tag,x.get("start"),x["end"],x["filed"])].append(x)
    timelines=defaultdict(list)
    for (tag,start,end,filed), group in groups.items():
        values={x["val"] for x in group}
        if len(values)!=1: continue
        timelines[(tag,start,end)].append({"filed":filed,"value":values.pop(),"accessions":sorted({x["accn"] for x in group})})
    for key, values in timelines.items():
        values.sort(key=lambda e:e["filed"])
        for e in values:
            yield key+("reported_value",e["filed"]), (e["value"],[e])
        for a,b in zip(values,values[1:]):
            delta=b["value"]-a["value"]
            if delta and abs(delta)<=MAX_SAFE:
                yield key+("reported_value_change",a["filed"],b["filed"]), (delta,[a,b])

def main():
    m=json.loads((DIR/"expanded_dev_manifest.json").read_text())
    expected={}
    for cik,source in m["sources"].items():
        raw=(ROOT/source["path"]).read_bytes()
        if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=source["git_blob"]:
            raise ValueError("source blob mismatch")
        if str(int(json.loads(raw)["cik"])).zfill(10)!=cik:
            raise ValueError("issuer mismatch")
        for key,value in expected_rows(raw,m["tags"],set(m["instant_tags"])):
            expected[(cik,)+key]=value
    seen=set()
    counts=Counter()
    for shard in m["shards"]:
        for line in (DIR/shard).read_text().splitlines():
            r=json.loads(line)
            key=(r["issuer_cik"],r["tag"],r["period_start"],r["period_end"],r["kind"],*(e["filed"] for e in r["evidence"]))
            source=m["sources"][r["issuer_cik"]]
            if key in seen or expected.get(key)!=(r["answer"],r["evidence"]):
                raise ValueError("duplicate, incorrect, or unexpected task")
            if r["source_path"]!=source["path"] or r["source_git_blob"]!=source["git_blob"] or r["unit"]!="USD" or r["split"]!="public_dev" or r["synthetic"] is not False or r["status"]!="candidate_not_filing_verified":
                raise ValueError("invalid task metadata")
            seen.add(key)
            counts[r["kind"]]+=1
    if seen!=set(expected) or len(seen)!=m["task_count"] or dict(counts)!=m["counts"]:
        raise ValueError("coverage mismatch")
    print(json.dumps({"status":"source_reconciled_not_filing_verified","issuers":len(m["sources"]),"counts":dict(counts),"tasks":len(seen)},sort_keys=True))

if __name__=="__main__":
    main()
