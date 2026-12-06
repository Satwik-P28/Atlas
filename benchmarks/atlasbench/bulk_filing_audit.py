"""Issuer-uniform audit of one candidate per sampled issuer.
All sampled tasks remain in denominator; no substitution after retrieval failure.
Original inline and standalone XBRL instances; unsupported formats remain unresolved.
"""
import argparse, hashlib, json, os, random, re, time, urllib.request
from collections import defaultdict, Counter
from pathlib import Path
from filing_pilot import values, resolve_precision, IBM_EXHIBITS
from lxml import etree

PIN="7ceffe20b39636d4a32338108702a7dc7eb505ee3deafbdcb4721c57bd95cf74"
SEED=2026120601
def sha(raw): return hashlib.sha256(raw).hexdigest()

def get(url,agent,max_bytes):
    if not re.fullmatch(r"https://(?:www\.sec\.gov/Archives/edgar/data/[0-9]+/[0-9]{18}/[A-Za-z0-9_.-]+|data\.sec\.gov/submissions/CIK[0-9]{10}(?:-submissions-[0-9]+)?\.json)",url):
        raise ValueError("unapproved URL")
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":agent,"Accept-Encoding":"identity"}),timeout=60) as r:
            if r.geturl()!=url: raise ValueError("unexpected redirect")
            raw=r.read(max_bytes+1)
        if len(raw)>max_bytes: raise ValueError("byte limit")
        return raw
    finally:
        time.sleep(0.5)

def sample(path,n,fresh=False):
    raw=path.read_bytes()
    if sha(raw)!=PIN: raise ValueError("candidate hash mismatch")
    groups=defaultdict(list); seen=set()
    for line in raw.splitlines():
        r=json.loads(line)
        if r["id"] in seen: raise ValueError("duplicate candidate")
        seen.add(r["id"]); groups[r["issuer_cik"]].append(r)
    rng=random.Random(SEED)
    eligible=sorted(groups)
    if fresh:
        excluded=set(rng.sample(eligible,60))
        eligible=[c for c in eligible if c not in excluded]
        rng=random.Random(SEED+1)
    return len(seen),len(groups),[rng.choice(sorted(groups[c],key=lambda x:x["id"])) for c in rng.sample(eligible,n)]

def locate(meta,accession,filed):
    recent=meta.get("filings",{}).get("recent",meta)
    hits=[i for i,a in enumerate(recent.get("accessionNumber",[])) if a==accession]
    if not hits: return None
    if len(hits)!=1: raise ValueError("ambiguous accession")
    i=hits[0]
    if recent["filingDate"][i]!=filed or recent["form"][i] not in ("10-K","10-K/A"): raise ValueError("filing metadata conflict")
    inline=bool(recent.get("isInlineXBRL",[0]*len(recent["accessionNumber"]))[i])
    name=recent["primaryDocument"][i]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:htm|html)",name,re.I): raise ValueError("unexpected filename")
    return {"document":name,"inline":inline}

def legacy_instance(cik,acc,agent):
    """Exact EX-101.INS link from accession's official index, not answer-based search."""
    base=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/"
    index=get(base+acc+"-index.htm",agent,5_000_000)
    root=etree.HTML(index)
    names=set()
    for tr in root.xpath("//tr"):
        cells=tr.xpath("./td")
        if not any(" ".join(c.itertext()).strip().upper()=="EX-101.INS" for c in cells): continue
        for a in tr.xpath(".//a[@href]"):
            href=a.get("href")
            prefix=f"/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/"
            if href.startswith(prefix): name=href[len(prefix):]
            elif "/" not in href: name=href
            else: continue
            if re.fullmatch(r"[A-Za-z0-9_.-]+\.xml",name,re.I): names.add(name)
    if len(names)!=1: raise ValueError("missing_or_ambiguous_instance_link")
    url=base+next(iter(names))
    return url,get(url,agent,45*1024*1024),sha(index)

def audit(row,agent):
    cik=row["issuer_cik"]
    if not re.fullmatch(r"\d{10}",cik): raise ValueError("invalid issuer")
    meta_raw=get(f"https://data.sec.gov/submissions/CIK{cik}.json",agent,20_000_000)
    meta=json.loads(meta_raw)
    if str(int(meta["cik"])).zfill(10)!=cik: raise ValueError("issuer mismatch")
    cache={}; out=[]
    for e in row["evidence"]:
        # Fixed accession, not chosen by expected numeric result.
        acc=sorted(e["accessions"])[0]
        result={"accession":acc,"filed":e["filed"],"expected":e["value"],"status":"unresolved"}
        try:
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}",acc): raise ValueError("invalid accession")
            located=locate(meta,acc,e["filed"])
            if located is None:
                files=[x for x in meta["filings"].get("files",[]) if x["filingFrom"]<=e["filed"]<=x["filingTo"]]
                for x in sorted(files,key=lambda x:x["name"])[:3]:
                    name=x["name"]
                    if not re.fullmatch(r"CIK"+cik+r"-submissions-\d+\.json",name): raise ValueError("invalid history path")
                    if name not in cache:
                        history=get("https://data.sec.gov/submissions/"+name,agent,20_000_000)
                        cache[name]=json.loads(history)
                    located=locate(cache[name],acc,e["filed"])
                    if located is not None: break
            if located is None:
                result["reason"]="metadata_missing";out.append(result);continue
            name=IBM_EXHIBITS.get(acc,located["document"]) if cik=="0000051143" else located["document"]
            url=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{name}"
            if not located["inline"]:
                url,raw,index_sha=legacy_instance(cik,acc,agent)
                result.update(index_sha256=index_sha,format="standalone")
                found=values(raw,cik,precision=True,standalone=True)
            else:
                raw=get(url,agent,45*1024*1024)
                result["format"]="inline"
                found=values(raw,cik,precision=True)
                if not found.get((row["tag"],row["period_start"],row["period_end"])):
                    try:
                        alt_url,alt_raw,index_sha=legacy_instance(cik,acc,agent)
                        alternative=values(alt_raw,cik,precision=True,standalone=True)
                        found=alternative;url=alt_url;raw=alt_raw
                        result.update(index_sha256=index_sha,format="standalone_fallback")
                    except (OSError,ValueError,etree.XMLSyntaxError): pass
            result.update(url=url,sha256=sha(raw),bytes=len(raw))
            records=found.get((row["tag"],row["period_start"],row["period_end"]),set())
            chosen=resolve_precision(records)
            result.update(observed=chosen,precision_records=sorted(records,key=str))
            result["status"]="unresolved" if not records else "ambiguous" if chosen is None else "match" if chosen==e["value"] else "mismatch"
        except (OSError,ValueError,KeyError,TypeError,etree.XMLSyntaxError) as ex:
            result["reason"]=type(ex).__name__+":"+str(ex)[:120]
        out.append(result)
    statuses={e["status"] for e in out}
    status="mismatch" if "mismatch" in statuses else "match" if statuses=={"match"} else "unresolved"
    if status=="match":
        answer=out[0]["observed"] if len(out)==1 else out[1]["observed"]-out[0]["observed"]
        if answer!=row["answer"]: status="mismatch"
    return {"id":row["id"],"issuer_cik":cik,"kind":row["kind"],"tag":row["tag"],"status":status,"metadata_sha256":sha(meta_raw),"evidence":out}

def main():
    p=argparse.ArgumentParser();p.add_argument("input",type=Path);p.add_argument("out",type=Path);p.add_argument("--issuers",type=int,default=60);p.add_argument("--fresh",action="store_true");a=p.parse_args()
    if not 1<=a.issuers<=100: p.error("issuer bound")
    agent=os.environ.get("ATLAS_SEC_USER_AGENT","")
    if not re.search(r"[^@\s]+@[^@\s]+\.[^@\s]+",agent): raise ValueError("SEC contact required")
    rows,issuers,selected=sample(a.input,a.issuers,a.fresh)
    plan=[r["id"] for r in selected]
    print(json.dumps({"population_rows":rows,"population_issuers":issuers,"sample_ids":plan,"seed":SEED+int(a.fresh),"excludes_initial_60":a.fresh}),flush=True)
    results=[]
    for row in selected:
        try: result=audit(row,agent)
        except (OSError,ValueError,KeyError,TypeError) as ex:
            result={"id":row["id"],"issuer_cik":row["issuer_cik"],"kind":row["kind"],"status":"unresolved","reason":type(ex).__name__}
        results.append(result)
        print(json.dumps({"id":result["id"],"status":result["status"]}),flush=True)
    counts=Counter(r["status"] for r in results)
    report={"scope":"issuer-uniform sample, one uniformly sampled candidate per issuer; not task-weighted, not human verification","seed":SEED+int(a.fresh),"excludes_initial_60":a.fresh,"population_rows":rows,"population_issuers":issuers,"source_sha256":PIN,"sample_ids":plan,"results":results,"counts":dict(counts),"conservative_match_fraction":counts["match"]/len(selected)}
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("results","sample_ids")}),flush=True)
if __name__=="__main__": main()
