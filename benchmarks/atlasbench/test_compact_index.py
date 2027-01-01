import sqlite3
import tempfile
import unittest
from pathlib import Path
from compact_index import build_compact, search

class CompactIndexTest(unittest.TestCase):
    def test_exact_rankings_with_ties_and_metadata(self):
        source=sqlite3.connect(":memory:")
        source.execute("CREATE VIRTUAL TABLE content USING fts5(pid UNINDEXED, accession UNINDEXED, body, metadata)")
        source.executemany("INSERT INTO content VALUES (?,?,?,?)",[
            ("p2","a","cash assets","AAPL 2024"),
            ("p1","a","cash assets","AAPL 2024"),
            ("p3","b","cash flow","IBM 2023"),
            ("p4","b","liabilities","IBM 2023")])
        with tempfile.TemporaryDirectory() as td:
            db=build_compact(source,Path(td)/"compact.sqlite")
            try:
                for expr in ['"cash" OR "assets"','body : ("assets")','"2023"','metadata : ("IBM")','"missing"']:
                    for acc in [None,"a","b","missing"]:
                        sql="SELECT pid FROM content WHERE content MATCH ?"
                        args=[expr]
                        if acc is not None: sql+=" AND accession=?";args.append(acc)
                        sql+=" ORDER BY bm25(content),pid LIMIT 20"
                        expected=[r[0] for r in source.execute(sql,args)]
                        self.assertEqual(search(db,expr,acc),expected)
            finally: db.close()
