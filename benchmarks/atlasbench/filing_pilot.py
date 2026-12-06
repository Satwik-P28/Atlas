"""Pilot original filing corroboration; strict, local-only filing bytes.
Metadata match is not numeric verification. Missing/unsupported facts are unresolved.
"""
import argparse
import hashlib
import json
import os
import re
import time
import urllib.request
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from lxml import etree

ROOT=Path(__file__).resolve().parents[2]
DIR=Path(__file__).resolve().parent
X="http://www.xbrl.org/2003/instance"
IX={"http://www.xbrl.org/2013/inlineXBRL","http://www.xbrl.org/2008/inlineXBRL"}
# Historic standard namespaces; do not accept arbitrary issuer extensions.
# Reference: https://xbrl.us/xbrl-taxonomy/2009-us-gaap/
# Reference: https://xbrl.us/xbrl-taxonomy/2011-us-gaap/
GAAP=re.compile(r"(?:https?://(?:xbrl\.)?fasb\.org/us-gaap/\d{4}(?:-\d{2}-\d{2})?|http://taxonomies\.xbrl\.us/us-gaap/2009-01-31|http://xbrl\.us/us-gaap/2008-03-31)$")
TICKERS=("CAT","JPM","KO","XOM")
EXPANSION=("AAPL","MSFT","WMT","GOOGL","AMZN","COST","CVX","DE","GS","IBM","JNJ","META","NVDA","PEP","PFE","UNH")
def sha(b): return hashlib.sha256(b).hexdigest()
def qname(node,s):
    if not s or s.count(":")!=1: return None,None
    p,n=s.split(":")
    return node.nsmap.get(p),n
def values(raw,cik, *, precision=False, diagnostics=None, companion=None, standalone=False, anchors=None):
    root=etree.fromstring(raw,parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,huge_tree=False))
    if root.getroottree().docinfo.doctype: raise ValueError("DTD not permitted")
    if companion is not None:
        other=etree.fromstring(companion,parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,huge_tree=False))
        if other.getroottree().docinfo.doctype: raise ValueError("companion DTD not permitted")
        # Same-accession document set; globally unique context/unit IDs required below.
        root.append(other)
    contexts={}
    if diagnostics is None: diagnostics=Counter()
    seen_contexts=set()
    for c in root.iter("{"+X+"}context"):
        cid=c.get("id")
        if not cid or cid in seen_contexts: raise ValueError("missing or duplicate context id")
        seen_contexts.add(cid)
        diagnostics["contexts_total"]+=1
        entity=c.find("{"+X+"}entity")
        if entity is None or entity.find("{"+X+"}segment") is not None or c.find("{"+X+"}scenario") is not None:
            diagnostics["contexts_dimensional_or_missing"]+=1
            continue
        ident=entity.find("{"+X+"}identifier")
        if ident is None or ident.get("scheme") not in ("http://www.sec.gov/CIK","https://www.sec.gov/CIK") or not (ident.text or "").strip().isdigit() or int(ident.text.strip())!=int(cik):
            diagnostics["contexts_identifier_rejected"]+=1
            if ident is not None: diagnostics["identifier_scheme:"+str(ident.get("scheme"))[:150]]+=1
            continue
        period=c.find("{"+X+"}period")
        if period is None: continue
        start=period.findtext("{"+X+"}startDate")
        end=period.findtext("{"+X+"}endDate")
        instant=period.findtext("{"+X+"}instant")
        if not ((start and end and not instant) or (instant and not start and not end)): continue
        if c.get("id") in contexts: raise ValueError("duplicate context id")
        contexts[c.get("id")]=(start,end or instant)
        diagnostics["contexts_accepted"]+=1
    units=set()
    seen_units=set()
    for u in root.iter("{"+X+"}unit"):
        uid=u.get("id")
        if not uid or uid in seen_units: raise ValueError("missing or duplicate unit id")
        seen_units.add(uid)
        ch=list(u)
        if len(ch)==1 and ch[0].tag=="{"+X+"}measure" and qname(ch[0],(ch[0].text or "").strip())==("http://www.xbrl.org/2003/iso4217","USD"):
            units.add(u.get("id"))
    out=defaultdict(set)
    for el in root.iter():
        if not isinstance(el.tag,str): continue
        tag=etree.QName(el)
        if standalone:
            if not el.get("contextRef") or not el.get("unitRef"): continue
            namespace,concept=tag.namespace,tag.localname
        else:
            if tag.namespace not in IX or tag.localname!="nonFraction": continue
            namespace,concept=qname(el,el.get("name"))
        diagnostics["numeric_total"]+=1
        if not namespace or not GAAP.fullmatch(namespace):
            diagnostics["concept_namespace_rejected"]+=1
            continue
        if el.get("contextRef") not in contexts:
            diagnostics["numeric_context_rejected"]+=1
            continue
        if el.get("unitRef") not in units:
            diagnostics["numeric_unit_rejected"]+=1
            continue
        if el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") in ("true","1") or len(el): continue
        if standalone:
            text=(el.text or "").strip()
            if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?",text): continue
            try: val=Decimal(text)
            except InvalidOperation: continue
            if val!=val.to_integral_value(): continue
            diagnostics["numeric_accepted"]+=1
            out[(concept,*contexts[el.get("contextRef")])].add((int(val),el.get("decimals")) if precision else int(val))
            continue
        fmt=qname(el,el.get("format"))
        if el.get("format") and not all(fmt): continue
        # Only audited numeric forms. No dash-to-zero or unknown transform guessing.
        if fmt[1] not in (None,"numdotdecimal","num-dot-decimal") or (fmt[1] and not (fmt[0] or "").startswith("http://www.xbrl.org/inlineXBRL/transformation/")): continue
        text=(el.text or "").strip()
        if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",text): continue
        if fmt[1] is None and "," in text: continue
        scale=el.get("scale","0"); sign=el.get("sign","")
        if not re.fullmatch(r"-?\d{1,2}",scale) or abs(int(scale))>18 or sign not in ("","-"): continue
        try: val=Decimal(text.replace(",","")).scaleb(int(scale))*(-1 if sign=="-" else 1)
        except InvalidOperation: continue
        if val!=val.to_integral_value(): continue
        diagnostics["numeric_accepted"]+=1
        key=(concept,*contexts[el.get("contextRef")])
        out[key].add((int(val),el.get("decimals")) if precision else int(val))
        if anchors is not None:
            anchors[key].append((int(val),el.getroottree().getpath(el)))
    return out

def resolve_precision(records):
    """Select a unique most precise value only if all reported rounding intervals overlap it.
    Never use the expected answer to choose the observed value. Missing precision fails closed.
    """
    if not records: return None
    if len({v for v,d in records})==1: return next(iter(records))[0]
    parsed=[]
    for v,d in records:
        if d=="INF": radius=Decimal(0)
        elif isinstance(d,str) and re.fullmatch(r"-?\d{1,2}",d) and abs(int(d))<=18:
            radius=Decimal(10)**(-int(d))/2
        else: return None
        parsed.append((v,radius))
    best_radius=min(r for v,r in parsed)
    best={v for v,r in parsed if r==best_radius}
    if len(best)!=1: return None
    chosen=next(iter(best))
    lower=max(Decimal(v)-r for v,r in parsed)
    upper=min(Decimal(v)+r for v,r in parsed)
    if lower>upper or not lower<=Decimal(chosen)<=upper: return None
    return chosen

# Exact Exhibit 13 mappings from the SEC accession indexes. Not selected by answer value.
IBM_EXHIBITS={
    "0001558370-22-001584":"ibm-20211231xex13.htm",
    "0000051143-24-000012":"ibm-20231231_d2.htm",
    "0000051143-25-000015":"ibm-20241231_d2.htm",
}
def plan(tickers=TICKERS, max_per_issuer=2):
    rows=[json.loads(l) for l in (DIR/"real_dev_candidates.jsonl").read_text().splitlines()]
    for name in json.loads((DIR/"expanded_dev_manifest.json").read_text())["shards"]:
        rows.extend(json.loads(l) for l in (DIR/name).read_text().splitlines())
    result=[]; stats={}
    for ticker in tickers:
        p=ROOT/"fixtures/phase9/sec"/ticker/"submissions.json"
        raw=p.read_bytes(); d=json.loads(raw); cik=str(int(d["cik"])).zfill(10); recent=d["filings"]["recent"]
        meta={acc:{k:recent[k][i] for k in ("filingDate","form","isInlineXBRL","primaryDocument")} for i,acc in enumerate(recent["accessionNumber"])}
        candidates=defaultdict(dict); count=Counter()
        for row in rows:
            if row["issuer_cik"]!=cik: continue
            for e in row["evidence"]:
                count["groups"]+=1
                hits=[(a,meta[a]) for a in e["accessions"] if a in meta]
                if not hits: count["missing"]+=1; continue
                if any(m["filingDate"]!=e["filed"] or m["form"] not in ("10-K","10-K/A") for a,m in hits): count["conflict"]+=1; continue
                count["matched"]+=1
                for acc,m in hits:
                    if not m["isInlineXBRL"] or not re.fullmatch(r"[A-Za-z0-9_.-]+",m["primaryDocument"]) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}",acc): continue
                    k=(row["tag"],row["period_start"],row["period_end"])
                    entry={"tag":k[0],"start":k[1],"end":k[2],"expected":e["value"]}
                    if k in candidates[(acc,m["primaryDocument"])] and candidates[(acc,m["primaryDocument"])][k]!=entry: raise ValueError("conflicting candidate")
                    candidates[(acc,m["primaryDocument"])][k]=entry
        stats[ticker]={"submission_sha256":sha(raw),**count}
        # two distinct accession documents per issuer, deterministic hash ranking, not random population sample
        for (acc,doc),entries in sorted(candidates.items(),key=lambda x:sha(("filing-pilot-v1:"+x[0][0]).encode()))[:max_per_issuer]:
            result.append({"ticker":ticker,"cik":cik,"accession":acc,"filed":meta[acc]["filingDate"],"url":f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{doc}","entries":list(entries.values())})
    return stats,result

def main():
    p=argparse.ArgumentParser();p.add_argument("--live",action="store_true");p.add_argument("--out",type=Path,required=True);p.add_argument("--expanded",action="store_true");p.add_argument("--diagnose",action="store_true");p.add_argument("--max-per-issuer",type=int,default=2);a=p.parse_args()
    if not 1<=a.max_per_issuer<=3: p.error("bounded filing count required")
    stats,docs=plan(("IBM","PFE") if a.diagnose else EXPANSION if a.expanded else TICKERS,a.max_per_issuer); report={"scope":"strict original inline numeric matching, not human review; format-selected development cohort","cohort":"diagnostic_revisit" if a.diagnose else "disjoint_expansion" if a.expanded else "initial_pilot","metadata":stats,"documents":[]}
    agent=os.environ.get("ATLAS_SEC_USER_AGENT","")
    if a.live and not re.search(r"[^@\s]+@[^@\s]+\.[^@\s]+",agent): raise ValueError("SEC contact required")
    for doc in docs:
        if not a.live: continue
        base={k:doc[k] for k in ("ticker","cik","accession","url")}; outcomes=[]
        if doc["cik"]=="0000051143" and doc["accession"] in IBM_EXHIBITS:
            base["primary_url"]=doc["url"]
            base["url"]=doc["url"].rsplit("/",1)[0]+"/"+IBM_EXHIBITS[doc["accession"]]
            base["document_role"]="SEC accession Exhibit 13 annual financial statements"
        try:
            request=urllib.request.Request(base["url"],headers={"User-Agent":agent,"Accept-Encoding":"identity"})
            with urllib.request.urlopen(request,timeout=90) as response:
                if response.geturl()!=base["url"]: raise ValueError("unexpected final URL")
                raw=response.read(45*1024*1024+1)
            if len(raw)>45*1024*1024: raise ValueError("filing size bound exceeded")
            base.update({"bytes":len(raw),"sha256":sha(raw)})
            diagnostics=Counter()
            companion=None
            if base.get("primary_url"):
                with urllib.request.urlopen(urllib.request.Request(base["primary_url"],headers={"User-Agent":agent,"Accept-Encoding":"identity"}),timeout=90) as response:
                    if response.geturl()!=base["primary_url"]: raise ValueError("unexpected primary URL")
                    companion=response.read(45*1024*1024+1)
                if len(companion)>45*1024*1024: raise ValueError("primary size bound exceeded")
                base["primary_sha256"]=sha(companion)
                base["primary_bytes"]=len(companion)
            found=values(raw,doc["cik"],precision=True,diagnostics=diagnostics,companion=companion)
            base["diagnostics"]=dict(diagnostics)
            for e in doc["entries"]:
                actual=found.get((e["tag"],e["start"],e["end"]),set())
                observed={v for v,d in actual}
                selected=resolve_precision(actual)
                outcome="unresolved" if not actual else "ambiguous" if selected is None else "match" if len(observed)==1 and selected==e["expected"] else "precision_resolved_match" if selected==e["expected"] else "mismatch"
                outcomes.append({**e,"observed":sorted(observed),"precision_records":sorted(actual,key=str),"selected":selected,"status":outcome})
            base["status"]="parsed"
        except (OSError,ValueError,etree.XMLSyntaxError) as ex:
            base["status"]="unavailable_or_unsupported";base["error_type"]=type(ex).__name__
            outcomes=[{**e,"status":"unresolved"} for e in doc["entries"]]
        base["outcomes"]=outcomes; report["documents"].append(base);time.sleep(1)
    report["outcomes"]=dict(Counter(e["status"] for d in report["documents"] for e in d["outcomes"]))
    report["documents_parsed"]=sum(d["status"]=="parsed" for d in report["documents"])
    report["issuer_count"]=len({d["cik"] for d in report["documents"] if d["status"]=="parsed"})
    report["downloaded_bytes"]=sum(d.get("bytes",0)+d.get("primary_bytes",0) for d in report["documents"])
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"metadata":stats,"planned_documents":len(docs),"documents_processed":len(report["documents"]),"outcomes":report["outcomes"],"documents_parsed":report["documents_parsed"],"issuers_parsed":report["issuer_count"],"downloaded_bytes":report["downloaded_bytes"]}))
if __name__=="__main__": main()
