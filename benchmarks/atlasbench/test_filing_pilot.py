import unittest
from filing_pilot import values, resolve_precision

DOC=b'''<html xmlns="http://www.w3.org/1999/xhtml" xmlns:x="http://www.xbrl.org/2003/instance" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:us-gaap="http://fasb.org/us-gaap/2024" xmlns:iso="http://www.xbrl.org/2003/iso4217" xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12">
<x:context id="a"><x:entity><x:identifier scheme="http://www.sec.gov/CIK">1</x:identifier></x:entity><x:period><x:instant>2024-12-31</x:instant></x:period></x:context>
<x:context id="b"><x:entity><x:identifier scheme="http://www.sec.gov/CIK">1</x:identifier><x:segment/></x:entity><x:period><x:instant>2024-12-31</x:instant></x:period></x:context>
<x:unit id="u"><x:measure>iso:USD</x:measure></x:unit>
<ix:nonFraction name="us-gaap:Assets" contextRef="a" unitRef="u" scale="3" format="ixt:num-dot-decimal">1,234</ix:nonFraction>
<ix:nonFraction name="us-gaap:Assets" contextRef="b" unitRef="u">777</ix:nonFraction>
<ix:nonFraction name="us-gaap:Liabilities" contextRef="a" unitRef="u" sign="-">9</ix:nonFraction>
<ix:nonFraction name="us-gaap:GrossProfit" contextRef="a" unitRef="u" format="ixt:unknown">99</ix:nonFraction>
</html>'''
class FilingPilot(unittest.TestCase):
    def test_consolidated_scale_sign_and_unsupported(self):
        v=values(DOC,"1")
        self.assertEqual(v["Assets",None,"2024-12-31"],{1234000})
        self.assertEqual(v["Liabilities",None,"2024-12-31"],{-9})
        self.assertNotIn(("GrossProfit",None,"2024-12-31"),v)
        self.assertFalse(values(DOC,"2"))

    def test_unknown_prefix_is_not_unformatted_number(self):
        raw=DOC.replace(b'format="ixt:unknown"',b'format="missing:unknown"')
        self.assertNotIn(("GrossProfit",None,"2024-12-31"),values(raw,"1"))

    def test_duplicate_unit(self):
        raw=DOC.replace(b'<x:unit id="u">',b'<x:unit id="u"><x:measure>iso:USD</x:measure></x:unit><x:unit id="u">')
        with self.assertRaises(ValueError):
            values(raw,"1")

    def test_duplicate_context_even_if_excluded(self):
        raw=DOC.replace(b'<x:context id="b">',b'<x:context id="a">')
        with self.assertRaises(ValueError):
            values(raw,"1")

    def test_dtd_rejected(self):
        with self.assertRaises(ValueError):
            values(b'<!DOCTYPE html []>'+DOC,"1")

    def test_precision_consistent(self):
        self.assertEqual(resolve_precision({(213000000000,"-9"),(213396000000,"-6")}),213396000000)

    def test_precision_conflict(self):
        self.assertIsNone(resolve_precision({(213000000000,"-9"),(214396000000,"-6")}))
        self.assertIsNone(resolve_precision({(100,"-1"),(101,"-1")}))
        self.assertIsNone(resolve_precision({(100,None),(101,"0")}))

    def test_secure_cik_scheme(self):
        self.assertEqual(values(DOC.replace(b'http://www.sec.gov/CIK',b'https://www.sec.gov/CIK'),"1")["Assets",None,"2024-12-31"],{1234000})

    def test_standalone_instance(self):
        raw=DOC[:DOC.index(b'<ix:nonFraction')]+b'<us-gaap:Assets contextRef="a" unitRef="u" decimals="-3">1234000</us-gaap:Assets><us-gaap:Assets contextRef="b" unitRef="u">777</us-gaap:Assets><us-gaap:Liabilities contextRef="a" unitRef="u">-9</us-gaap:Liabilities></html>'
        v=values(raw,"1",standalone=True,precision=True)
        self.assertEqual(v["Assets",None,"2024-12-31"],{(1234000,"-3")})
        self.assertEqual(v["Liabilities",None,"2024-12-31"],{(-9,None)})
        self.assertFalse(values(raw,"2",standalone=True))

    def test_historic_standard_namespaces(self):
        for uri in (b"http://xbrl.fasb.org/us-gaap/2011-01-31",b"http://taxonomies.xbrl.us/us-gaap/2009-01-31"):
            raw=DOC.replace(b"http://fasb.org/us-gaap/2024",uri)
            self.assertEqual(values(raw,"1")["Assets",None,"2024-12-31"],{1234000})
        raw=DOC.replace(b"http://fasb.org/us-gaap/2024",b"http://issuer.example/us-gaap/2011-01-31")
        self.assertFalse(values(raw,"1"))
