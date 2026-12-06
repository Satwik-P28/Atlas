"""Contentless FTS5 vs ordinary FTS5 on identical indexed passages.
No raw text export. Ranking equivalence is tested for every supplied query/arm.
"""
import sqlite3
import time
from pathlib import Path

def build_compact(source, path):
    db=sqlite3.connect(str(path))
    db.execute("CREATE VIRTUAL TABLE compact USING fts5(body, metadata, content='')")
    db.execute("CREATE TABLE passage_ids(rowid INTEGER PRIMARY KEY, pid TEXT NOT NULL UNIQUE, accession TEXT NOT NULL)")
    for rid,pid,acc,body,meta in source.execute("SELECT rowid,pid,accession,body,metadata FROM content ORDER BY rowid"):
        db.execute("INSERT INTO compact(rowid,body,metadata) VALUES(?,?,?)",(rid,body,meta))
        db.execute("INSERT INTO passage_ids VALUES(?,?,?)",(rid,pid,acc))
    db.commit()
    db.execute("INSERT INTO compact(compact) VALUES('optimize')")
    db.commit()
    db.execute("VACUUM")
    return db

def search(db, expr, accession=None):
    sql="SELECT p.pid FROM compact JOIN passage_ids AS p ON p.rowid=compact.rowid WHERE compact MATCH ?"
    args=[expr]
    if accession is not None:
        sql+=" AND p.accession=?";args.append(accession)
    sql+=" ORDER BY bm25(compact),p.pid LIMIT 20"
    return [r[0] for r in db.execute(sql,args)]

def compare(source, root, workload):
    if not workload: raise ValueError("empty workload")
    root.mkdir(exist_ok=False)
    t=time.perf_counter()
    path=root/"compact.sqlite"
    db=build_compact(source,path)
    build=time.perf_counter()-t
    source.commit()
    original=root/"original.sqlite"
    with sqlite3.connect(str(original)) as ref:
        source.backup(ref)
        ref.execute("INSERT INTO content(content) VALUES('optimize')")
        ref.commit()
        ref.execute("VACUUM")
    by_arm={}
    for arm,expr,accession,expected in workload:
        stat=by_arm.setdefault(arm,{"queries":0,"equal_rankings":0,"seconds":0.0})
        t=time.perf_counter()
        got=search(db,expr,accession)
        stat["seconds"]+=time.perf_counter()-t
        stat["queries"]+=1
        if got!=expected: raise ValueError("contentless ranking mismatch in "+arm)
        stat["equal_rankings"]+=1
    db.close()
    return {"scope":"same FTS5 indexed terms and ranking, contentless storage with explicit rowid/passage mapping; separate source required for text retrieval","original_index_bytes":original.stat().st_size,"compact_index_bytes":path.stat().st_size,"build_seconds":build,"rankings_checked":len(workload),"by_arm":by_arm,"sqlite_version":sqlite3.sqlite_version}
