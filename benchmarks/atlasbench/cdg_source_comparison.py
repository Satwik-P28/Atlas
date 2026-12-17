"""Pinned CDG source-store experiment. Shared FTS index, identical passage bytes.
No raw filing contents exported. Warm filesystem-cache timings, not device I/O.
"""
import hashlib, json, random, statistics, time
from pathlib import Path
from cdg.compressed_store import FrameSourceStore

def sha(b): return hashlib.sha256(b).hexdigest()

def compare(root, docs, passages, queries, shared_index_bytes):
    root.mkdir(exist_ok=False)
    rng=random.Random(20261206)
    # Same passage map and retrieval ranking in every arm. Charge mapping bytes.
    mapping={pid:[acc,start,end] for pid,(acc,start,end) in passages.items()}
    manifest=json.dumps(mapping,sort_keys=True,separators=(",",":")).encode()
    (root/"passages.json").write_bytes(manifest)
    rawdir=root/"raw";rawdir.mkdir()
    for acc,b in docs.items(): (rawdir/acc).write_bytes(b)
    ids={acc:sha(b) for acc,b in docs.items()}
    common_manifest=json.dumps(ids,sort_keys=True,separators=(",",":")).encode()
    (root/"sources.json").write_bytes(common_manifest)
    common=len(manifest)+len(common_manifest)
    stores={}
    build={}
    for mode,size in [("whole",4096),("fixed",4096),("cdc",4096)]:
        t=time.perf_counter()
        store=FrameSourceStore(root/mode,mode=mode,frame_size=size,level=3,writable=True)
        for acc,b in docs.items():
            if store.put(b)!=ids[acc]: raise ValueError("source digest mismatch")
        store=FrameSourceStore(root/mode,mode=mode,frame_size=size,level=3,writable=False)
        if store.verify_all()!=len(set(ids.values())): raise ValueError("source verification incomplete")
        stores[mode]=store
        build[mode]=time.perf_counter()-t
    def read(mode,pid):
        acc,a,b=passages[pid]
        if mode=="raw":
            with (rawdir/acc).open("rb") as f:
                f.seek(a); return f.read(b-a)
        return stores[mode].get_span(ids[acc],a,b)
    # Exact reconstruction of every passage, not only relevant passages.
    for pid,(acc,a,b) in passages.items():
        expected=docs[acc][a:b]
        for mode in ("raw",*stores):
            if read(mode,pid)!=expected: raise ValueError("passage mismatch "+mode)
    # Pair identical ordered top-k results; timing includes actual source reads.
    selected=sorted(queries,key=lambda q:sha(q[0].encode()))[:200]
    if not selected: raise ValueError("empty query workload")
    modes=["raw",*stores]
    elapsed={m:[] for m in modes}; physical={m:0 for m in modes}; inflated={m:0 for m in modes}
    for _ in range(5):
        order=modes[:];rng.shuffle(order)
        for mode in order:
            t=time.perf_counter_ns()
            for qid,pids in selected:
                for pid in pids:
                    got=read(mode,pid)
                    if mode=="raw": physical[mode]+=len(got);inflated[mode]+=len(got)
            elapsed[mode].append((time.perf_counter_ns()-t)/1e6)
    nreads=5*sum(len(pids) for _,pids in selected)
    result={}
    for mode in modes:
        payload=sum(len(b) for b in docs.values()) if mode=="raw" else stores[mode].bytes
        result[mode]={"source_store_bytes":payload,"shared_mapping_bytes":common,"shared_fts_bytes":shared_index_bytes,"total_bytes":payload+common+shared_index_bytes,"build_and_verify_seconds":build.get(mode),"median_batch_ms":statistics.median(elapsed[mode]),"batch_ms":elapsed[mode]}
        if mode!="raw": result[mode]["store_stats"]=stores[mode].stats()
    return {"scope":"normalized visible document text source storage only; same FTS rankings for every mode; no raw HTML preservation claim","cdg_commit":"b402ef909731afef3e6f93c619592aba59e0e33b","documents":len(docs),"all_passages_byte_verified":len(passages),"timed_queries":len(selected),"timed_passage_reads_per_arm":nreads,"repetitions":5,"arms":result,"limitations":["Warm-cache wall-clock timings include span reconstruction, not full query search time.","Raw arm uses plain files and lacks per-read cryptographic checks; CDG verifies frames.","The shared SQLite FTS index stores text and metadata; total accounting includes its size.","Mapping is shared, stored as JSON, and not an optimized production format."]}
