"""Archive-relative temporal retrieval stress test, not independent filing verification."""
import argparse, collections, datetime as dt, hashlib, json, random, sqlite3, zipfile
from pathlib import Path

def canon(x): return json.dumps(x,sort_keys=True,separators=(',',':'))
def sha(x): return hashlib.sha256(x).hexdigest()
def key(f): return (f['issuer_cik'],f['tag'],f['period_start'],f['period_end'])
def load(path):
    with zipfile.ZipFile(path) as z:
        m=json.loads(z.read('manifest.json')); raw=z.read('fact_records.jsonl')
        if sha(raw)!=m['outputs']['fact_records.jsonl']: raise ValueError('source hash mismatch')
    facts=[json.loads(l) for l in raw.splitlines()]
    if len({f['id'] for f in facts})!=len(facts): raise ValueError('duplicate fact IDs')
    return facts

def generate(facts, stable=False):
    groups=collections.defaultdict(list)
    for f in facts: groups[key(f)].append(f)
    tasks=[]
    for k,fs in sorted(groups.items(),key=lambda x:canon(x[0])):
        fs.sort(key=lambda x:x['filed']); cik,tag,start,end=k
        for a,b in zip(fs,fs[1:]):
            if (a['value']==b['value']) != stable or a['filed']>=b['filed']: continue
            first,last=map(dt.date.fromisoformat,[a['filed'],b['filed']]); cutoff=(first+(last-first)//2).isoformat()
            assert a['filed']<=cutoff<b['filed']
            tasks.append({'id':sha(canon(['archive_asof_v1',k,cutoff]).encode()),'issuer_cik':cik,'tag':tag,'period_start':start,'period_end':end,'cutoff':cutoff,'answer':a['value'],'evidence_id':a['id'],'future_observation_id':b['id'],'value_changed':not stable,'question':f'Within this supplied archive, as of {cutoff} inclusive, what was the latest recorded USD value of {tag} for issuer CIK {cik}, period {start or "instant"} to {end}?','split':'public_dev','status':'archive_relative_not_filing_verified'})
    assert len({t['id'] for t in tasks})==len(tasks)
    return groups,tasks

def evaluate(facts,groups,tasks,n):
    db=sqlite3.connect(':memory:'); db.execute('CREATE VIRTUAL TABLE facts USING fts5(fid UNINDEXED, filed UNINDEXED, text)')
    db.executemany('INSERT INTO facts VALUES (?,?,?)',((f['id'],f['filed'],f"issuer {f['issuer_cik']} concept {f['tag']} start {f['period_start'] or 'instant'} end {f['period_end']} filing {f['filed']} USD {f['value']}") for f in facts))
    byid={f['id']:f for f in facts}; chosen=sorted(tasks,key=lambda t:sha(('asof-audit-v1:'+t['id']).encode()))[:n]
    cluster=collections.defaultdict(lambda:[0,0]); counters=collections.defaultdict(collections.Counter)
    for t in chosen:
        fs=groups[key(t)]; query='"'+t['issuer_cik']+'" AND "'+t['tag']+'" AND "'+t['period_end']+'"'; joint={}
        def score(name,pred):
            c=counters[name]; c['answer_exact']+=bool(pred and pred['value']==t['answer']); c['joint_exact']+=bool(pred and pred['id']==t['evidence_id']); c['future_selected']+=bool(pred and pred['filed']>t['cutoff']); c['answered']+=pred is not None
            joint[name]=int(bool(pred and pred['id']==t['evidence_id']))
        for name,where,args in [('bm25_unfiltered','',(query,)),('bm25_cutoff',' AND filed <= ?',(query,t['cutoff']))]:
            got=[r[0] for r in db.execute('SELECT fid FROM facts WHERE facts MATCH ?'+where+' ORDER BY bm25(facts),fid LIMIT 10',args)]
            matching=[byid[x] for x in got if key(byid[x])==key(t)]
            c=counters[name]; c['retrieval_hit']+=t['evidence_id'] in got; c['future_in_top10']+=any(byid[x]['filed']>t['cutoff'] for x in got)
            score(name,max(matching,key=lambda f:f['filed']) if matching else None)
            if name=='bm25_unfiltered':
                eligible=[f for f in matching if f['filed']<=t['cutoff']]
                score('bm25_postfilter',max(eligible,key=lambda f:f['filed']) if eligible else None)
        score('structured_latest',fs[-1]); score('structured_asof',max((f for f in fs if f['filed']<=t['cutoff']),key=lambda f:f['filed']))
        cluster[t['issuer_cik']][0]+=joint['bm25_cutoff']-joint['bm25_unfiltered']; cluster[t['issuer_cik']][1]+=1
    rng=random.Random(20261206); keys=sorted(cluster); draws=[]
    for _ in range(2000):
        sample=rng.choices(keys,k=len(keys)); draws.append(sum(cluster[k][0] for k in sample)/sum(cluster[k][1] for k in sample))
    draws.sort(); n=len(chosen)
    return {'sample':n,'issuers':len(keys),'metrics':{name:{k:v/n for k,v in sorted(c.items())} for name,c in counters.items()},'paired_joint_delta_cluster_bootstrap_95':[draws[50],draws[1949]],'bootstrap_reps':2000,'seed':20261206,'scope':'structured fact rendering; adjacent-value cohort selected intentionally, not general task accuracy; full-index BM25 statistics retained in both arms'}

def main():
    p=argparse.ArgumentParser();p.add_argument('zip',type=Path);p.add_argument('out',type=Path);p.add_argument('--sample',type=int,default=1000);p.add_argument('--stable',action='store_true');a=p.parse_args();a.out.mkdir(exist_ok=False)
    facts=load(a.zip);groups,tasks=generate(facts,a.stable);raw=('\n'.join(canon(t) for t in tasks)+'\n').encode();(a.out/'asof_tasks.jsonl').write_bytes(raw)
    report={'status':'public_dev_archive_relative_not_filing_verified','source_zip_sha256':sha(a.zip.read_bytes()),'cohort':'unchanged_adjacent' if a.stable else 'changed_adjacent','facts':len(facts),'tasks':len(tasks),'issuers':len({t['issuer_cik'] for t in tasks}),'task_sha256':sha(raw),'baseline':evaluate(facts,groups,tasks,a.sample)}
    (a.out/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__': main()
