"""Original filing text retrieval pilot; visible DOM text, no rendered gold facts.
Gold passages contain a verified numeric tag, not necessarily all context required to answer.
Only aggregate metrics, identifiers and hashes may leave the runner.
"""
import argparse, hashlib, json, os, re, sqlite3, time
from collections import defaultdict, Counter
from pathlib import Path
from lxml import etree
from filing_pilot import plan, TICKERS, EXPANSION, values, resolve_precision, IX
from bulk_filing_audit import get

ALIASES={"Assets":"total assets","Liabilities":"total liabilities","StockholdersEquity":"stockholders equity","NetIncomeLoss":"net income or loss","GrossProfit":"gross profit","OperatingIncomeLoss":"operating income or loss","NetCashProvidedByUsedInOperatingActivities":"net cash from operating activities","PaymentsToAcquirePropertyPlantAndEquipment":"capital expenditures property plant and equipment","CashAndCashEquivalentsAtCarryingValue":"cash and cash equivalents","RevenueFromContractWithCustomerExcludingAssessedTax":"revenue from customer contracts","Revenues":"total revenue"}
def sha(raw): return hashlib.sha256(raw).hexdigest()
def visible_tokens(raw, paths):
    root=etree.fromstring(raw,parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,huge_tree=False))
    if root.getroottree().docinfo.doctype: raise ValueError("DTD not permitted")
    words=[]; spans={}
    def add(s):
        if s: words.extend(s.split())
    def walk(el):
        if not isinstance(el.tag,str): return
        tag=etree.QName(el)
        style=re.sub(r"\s+","",el.get("style","").lower())
        if tag.localname.lower() in {"head","script","style","noscript"} or (tag.namespace in IX and tag.localname in {"header","hidden","resources","references"}) or "display:none" in style or "visibility:hidden" in style or el.get("hidden") is not None: return
        anchor=el.getroottree().getpath(el) if tag.namespace in IX and tag.localname=="nonFraction" else None
        start=len(words)
        add(el.text)
        for child in el:
            walk(child);add(child.tail)
        if anchor in paths and len(words)>start: spans[anchor]=(start,len(words))
    walk(root)
    return words,spans

def chunks(words,n=180,stride=90):
    for start in range(0,len(words),stride):
        end=min(start+n,len(words))
        yield start,end," ".join(words[start:end])
        if end==len(words): break

def query_expr(q):
    tokens=list(dict.fromkeys(re.findall(r"[A-Za-z0-9]+",q.lower())))
    return " OR ".join('"'+t+'"' for t in tokens)

def run(out,agent,compression_root=None):
    _,docs=plan(tuple(t for t in TICKERS+EXPANSION if t!="IBM"),2)
    db=sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE content USING fts5(pid UNINDEXED, accession UNINDEXED, body, metadata)")
    questions=[]; manifest=[]; counts=Counter(); corpus_hash=hashlib.sha256()
    source_docs={}; passage_map={}; ranked_queries=[]; ranking_workload=[]
    for d in docs:
        counts["planned_documents"]+=1
        try:
            raw=get(d["url"],agent,45*1024*1024)
            anchors=defaultdict(list)
            facts=values(raw,d["cik"],precision=True,anchors=anchors)
            paths={p for pairs in anchors.values() for _,p in pairs}
            words,spans=visible_tokens(raw,paths)
            if not words: raise ValueError("empty visible document")
            local=list(chunks(words))
            prefix=d["accession"]+":"
            if compression_root is not None:
                offsets=[0]
                for word in words: offsets.append(offsets[-1]+len(word.encode("utf-8"))+1)
                source_docs[d["accession"]]=" ".join(words).encode("utf-8")
                for start,end,body in local:
                    a,b=offsets[start],offsets[end]-1
                    if source_docs[d["accession"]][a:b]!=body.encode("utf-8"): raise ValueError("passage byte offset mismatch")
                    passage_map[prefix+str(start)]=(d["accession"],a,b)
            db.executemany("INSERT INTO content VALUES (?,?,?,?)",((prefix+str(start),d["accession"],body,d["ticker"]+" CIK "+d["cik"]+" filing date "+d["filed"]) for start,end,body in local))
            for start,end,body in local:
                corpus_hash.update((prefix+str(start)+" "+body+"\n").encode())
            manifest.append({"accession":d["accession"],"cik":d["cik"],"sha256":sha(raw),"bytes":len(raw),"filed":d["filed"],"words":len(words),"chunks":len(local),"url":d["url"]})
            counts["documents_indexed"]+=1;counts["chunks"]+=len(local);counts["raw_bytes"]+=len(raw)
            for e in d["entries"]:
                counts["candidate_observations"]+=1
                key=(e["tag"],e["start"],e["end"])
                if resolve_precision(facts.get(key,set()))!=e["expected"]:
                    counts["not_corroborated"]+=1;continue
                intervals=[spans[p] for v,p in anchors.get(key,[]) if v==e["expected"] and p in spans]
                if not intervals: counts["no_visible_anchor"]+=1;continue
                relevant={prefix+str(s) for s,t,_ in local if any(s<=a and b<=t for a,b in intervals)}
                if not relevant: counts["no_covering_chunk"]+=1;continue
                period=f"period {e['start']} to {e['end']}" if e["start"] else f"as of {e['end']}"
                question=f"{d['ticker']} {ALIASES[e['tag']]} {period}, in annual filing dated {d['filed']}"
                questions.append({"id":sha(json.dumps([d["accession"],*key]).encode()),"issuer":d["cik"],"accession":d["accession"],"query":question,"qrels":sorted(relevant),"tag":e["tag"]})
        except (OSError,ValueError,KeyError,etree.XMLSyntaxError) as e:
            counts["documents_unavailable"]+=1
            manifest.append({"accession":d["accession"],"status":"unavailable","reason":type(e).__name__})
    if not questions: raise ValueError("no grounded passage questions")
    metrics={}
    for name,constrained,meta in [("global_body",False,False),("global_metadata",False,True),("oracle_accession_body",True,False)]:
        agg=Counter(); per_issuer=defaultdict(lambda:[0,0]); t0=time.perf_counter()
        for q in questions:
            expr=query_expr(q["query"])
            if not meta: expr="body : ("+expr+")"
            args=[expr]
            sql="SELECT pid FROM content WHERE content MATCH ?"
            if constrained: sql+=" AND accession=?";args.append(q["accession"])
            sql+=" ORDER BY bm25(content),pid LIMIT 20"
            got=[r[0] for r in db.execute(sql,args)]
            if compression_root is not None:
                ranking_workload.append((name,expr,q["accession"] if constrained else None,got))
                if name=="global_metadata": ranked_queries.append((q["id"],got))
            ranks=[i+1 for i,p in enumerate(got) if p in q["qrels"]]
            first=min(ranks,default=100)
            for k in [1,5,10,20]: agg[f"hit_at_{k}"]+=first<=k
            agg["mrr_at_20"]+=1/first if first<=20 else 0
            per_issuer[q["issuer"]][0]+=first<=10;per_issuer[q["issuer"]][1]+=1
        metrics[name]={**{k:v/len(questions) for k,v in agg.items()},"issuer_macro_hit_at_10":sum(a/b for a,b in per_issuer.values())/len(per_issuer),"seconds":time.perf_counter()-t0}
    report={"scope":"format-selected original inline filing text; visible numeric-anchor passage retrieval, not complete answer evidence; public development","counts":dict(counts),"queries":len(questions),"issuers":len({q["issuer"] for q in questions}),"corpus_sha256":corpus_hash.hexdigest(),"qrels_sha256":sha(json.dumps(questions,sort_keys=True).encode()),"metrics":metrics,"documents":manifest,"qrels":[{"id":q["id"],"accession":q["accession"],"tag":q["tag"],"passage_ids":q["qrels"]} for q in questions],"limitations":["DOM text extraction is not visual rendering; CSS visibility handling incomplete.","Passages containing a correct numeric tag may lack table headers, scale or date context.","Issuer names are supplied as ticker metadata in one arm, and oracle-accession arm is a diagnostic, not a deployable baseline.","No raw filing text exported."]}
    if compression_root is not None:
        from cdg_source_comparison import compare
        db.commit()
        with sqlite3.connect(str(compression_root.parent/"shared-fts.sqlite")) as persisted:
            db.backup(persisted)
        report["cdg_source_comparison"]=compare(compression_root,source_docs,passage_map,ranked_queries,(compression_root.parent/"shared-fts.sqlite").stat().st_size)
        from compact_index import compare as compare_index
        index_report=compare_index(db,compression_root.parent/"index-comparison",ranking_workload)
        report["compact_index_comparison"]=index_report
        for arm in report["cdg_source_comparison"]["arms"].values():
            arm["optimized_ordinary_total_bytes"]=arm["source_store_bytes"]+arm["shared_mapping_bytes"]+index_report["original_index_bytes"]
            arm["compact_total_bytes"]=arm["source_store_bytes"]+arm["shared_mapping_bytes"]+index_report["compact_index_bytes"]
    out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("documents","qrels")}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--compression-root",type=Path);a=p.parse_args()
    agent=os.environ.get("ATLAS_SEC_USER_AGENT","")
    if not re.search(r"[^@\s]+@[^@\s]+\.[^@\s]+",agent): raise ValueError("SEC contact required")
    run(a.out,agent,a.compression_root)
