import unittest
from collections import defaultdict
from fulltext_pilot import visible_tokens, chunks, query_expr
from filing_pilot import values
from test_filing_pilot import DOC

class FulltextPilot(unittest.TestCase):
    def test_original_anchor_and_visibility(self):
        anchors=defaultdict(list)
        facts=values(DOC,"1",precision=True,anchors=anchors)
        pairs=anchors[("Assets",None,"2024-12-31")]
        self.assertEqual(pairs[0][0],1234000)
        words,spans=visible_tokens(DOC,{p for _,p in pairs})
        a,b=spans[pairs[0][1]]
        self.assertEqual(words[a:b],["1,234"])
        raw=DOC.replace(b'<ix:nonFraction name="us-gaap:Assets" contextRef="a"',b'<ix:nonFraction style="display:none" name="us-gaap:Assets" contextRef="a"')
        self.assertFalse(visible_tokens(raw,{p for _,p in pairs})[1])
    def test_chunk_coverage(self):
        rows=list(chunks(["a"]*210))
        self.assertEqual([(s,e) for s,e,_ in rows],[(0,180),(90,210)])
        self.assertEqual(query_expr("AAPL assets 2024-12-31"),'"aapl" OR "assets" OR "2024" OR "12" OR "31"')
