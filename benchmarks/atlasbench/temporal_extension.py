"""AtlasBench derived temporal development extension; standard library only.
No raw filing verification. Corpus consists of candidate-derived fact records.
"""
import argparse, collections, datetime as dt, hashlib, json, random, sqlite3, statistics, zipfile
from pathlib import Path

def stable(obj): return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def sha(b): return hashlib.sha256(b).hexdigest()
def write_rows(path,rows):
    with path.open('x',encoding='utf-8') as f:
        for r in rows: f.write(stable(r)+'\n')
def fact_key(r,e): return (r['issuer_cik'],r['tag'],r['period_start'],r['period_end'],e['filed'])
def load(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        m=json.loads(z.read('manifest.json')); raw=z.read('candidates.jsonl')
    assert sha(raw)==m['output_sha256']
    rows=[json.loads(x) for x in raw.splitlines()]; assert len(rows)==m['candidate_tasks']
    facts={}; ids=set(); source={x['issuer']:x['sha256'] for x in m['source_files']}
    for r in rows:
        key=[r['issuer_cik'],r['tag'],r['period_start'],r['period_end'],r['kind'],[e['filed'] for e in r['evidence']]]
        assert sha(json.dumps(key,separators=(',',':')).encode())==r['id'] and r['id'] not in ids
        ids.add(r['id']); assert r['source_sha256']==source[r['issuer_cik']]
        es=r['evidence']; assert len(es)==(1 if r['kind']=='reported_value' else 2)
        assert all(type(e['value']) is int and e['filed']>=r['period_end'] and e['accessions'] for e in es)
        assert r['answer']==(es[0]['value'] if len(es)==1 else es[1]['value']-es[0]['value'])
        for e in es:
            k=fact_key(r,e); item={'id':sha(stable(k).encode()),'issuer_cik':k[0],'tag':k[1],'period_start':k[2],'period_end':k[3],'filed':k[4],'value':e['value'],'accessions':e['accessions'],'source_sha256':r['source_sha256']}
            assert k not in facts or facts[k]==item
            facts[k]=item
    return m,rows,facts

def generate(facts):
    groups=collections.defaultdict(lambda:collections.defaultdict(list))
    for k,f in facts.items(): groups[k[:2]][k[2:4]].append(f)
    tasks=[]
    for (cik,tag),periods in sorted(groups.items()):
        ordered=sorted(periods,key=lambda p:(p[1],p[0] or ''))
        for p0,p1 in zip(ordered,ordered[1:]):
            d0,d1=map(dt.date.fromisoformat,[p0[1],p1[1]])
            if not 350<=(d1-d0).days<=380: continue
            if p1[0] and p1[0]<=p0[1]: continue
            a=min(periods[p0],key=lambda f:f['filed']); b=min(periods[p1],key=lambda f:f['filed'])
            if a['filed']>=b['filed'] or set(a['accessions'])&set(b['accessions']): continue
            key=['cross_period_delta',a['id'],b['id']]
            q=(f'For SEC issuer CIK {cik}, using us-gaap {tag}, compare the period ending {p1[1]} '
               f'({p1[0] or "instant"}) reported on {b["filed"]} with the period ending {p0[1]} '
               f'({p0[0] or "instant"}) reported on {a["filed"]}. What is the later minus earlier amount in USD?')
            tasks.append({'id':sha(stable(key).encode()),'kind':'cross_period_delta','issuer_cik':cik,'tag':tag,'question':q,'answer':b['value']-a['value'],'evidence_ids':[a['id'],b['id']],'cutoff_date':b['filed'],'split':'public_dev','status':'derived_candidate_not_filing_verified'})
    return tasks

def cluster_ci(groups, reps=2000):
    rng=random.Random(20261206); keys=sorted(groups); n=len(keys); results=[]
    for _ in range(reps):
        sample=rng.choices(keys,k=n); results.append(sum(groups[k][0] for k in sample)/sum(groups[k][1] for k in sample))
    results.sort(); return [results[int(.025*reps)],results[int(.975*reps)-1]]

def retrieval(facts,tasks,limit):
    db=sqlite3.connect(':memory:'); db.execute('CREATE VIRTUAL TABLE f USING fts5(fid UNINDEXED, text)')
    def tokens(s): return ''.join(c.lower() if c.isalnum() else ' ' for c in s)
    def render(f): return f"issuer CIK {f['issuer_cik']} us-gaap {f['tag']} period {f['period_start'] or 'instant'} ending {f['period_end']} filing date {f['filed']} USD {f['value']}"
    db.executemany('INSERT INTO f VALUES (?,?)',((f['id'],render(f)) for f in facts.values()))
    chosen=sorted(tasks,key=lambda x:sha(('atlasbench-bm25-v1:'+x['id']).encode()))[:limit]
    agg=collections.Counter(); cluster=collections.defaultdict(lambda:[0,0]); k=10
    for t in chosen:
        terms=list(dict.fromkeys(tokens(t['question']).split())); terms=[x for x in terms if x not in {'for','sec','issuer','cik','using','us','gaap','compare','the','period','ending','reported','on','with','what','is','later','minus','earlier','amount','in','usd'}]
        expr='"'+t['issuer_cik']+'" AND ('+' OR '.join('"'+x+'"' for x in terms if x!=t['issuer_cik'])+')'
        got=[x[0] for x in db.execute('SELECT fid FROM f WHERE f MATCH ? ORDER BY bm25(f),fid LIMIT 10',(expr,))]
        wanted=set(t['evidence_ids']); hits=[i+1 for i,x in enumerate(got) if x in wanted]
        full=int(len(hits)==len(wanted)); agg['both_at_10']+=full; agg['any_at_10']+=bool(hits); agg['recall_sum']+=len(hits)/len(wanted); agg['both_at_5']+=int(len(hits)==len(wanted) and max(hits)<=5); cluster[t['issuer_cik']][0]+=full; cluster[t['issuer_cik']][1]+=1
    n=len(chosen)
    return {'scope':'fact-rendered text diagnostic, not original filings or external model','sample':n,'issuers':len(cluster),'corpus_facts':len(facts),'both_at_10':agg['both_at_10']/n,'both_at_5':agg['both_at_5']/n,'any_at_10':agg['any_at_10']/n,'mean_recall_at_10':agg['recall_sum']/n,'both_at_10_issuer_cluster_bootstrap_95':cluster_ci(cluster),'bootstrap_reps':2000,'seed':20261206}

def main():
    p=argparse.ArgumentParser(); p.add_argument('zip',type=Path); p.add_argument('out',type=Path); p.add_argument('--sample',type=int,default=1000); a=p.parse_args(); a.out.mkdir(exist_ok=False)
    m,rows,facts=load(a.zip); tasks=generate(facts); assert len({t['id'] for t in tasks})==len(tasks)
    write_rows(a.out/'cross_period_tasks.jsonl',tasks); write_rows(a.out/'fact_records.jsonl',sorted(facts.values(),key=lambda f:f['id']))
    report={'status':'derived_public_dev_not_filing_verified','input_zip_sha256':sha(a.zip.read_bytes()),'input_rows':len(rows),'unique_facts':len(facts),'new_cross_period_tasks':len(tasks),'new_task_issuers':len({t['issuer_cik'] for t in tasks}),'tags':dict(collections.Counter(t['tag'] for t in tasks)),'baseline':retrieval(facts,tasks,a.sample),'outputs':{p.name:sha(p.read_bytes()) for p in a.out.glob('*.jsonl')}}
    (a.out/'manifest.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2))
if __name__=='__main__': main()
