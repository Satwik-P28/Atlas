import json
import unittest
from sec_candidates import build

class Candidates(unittest.TestCase):
    def test_reject_conflicts_and_wrong_period(self):
        base = dict(form="10-K", fp="FY", start="2024-01-01", end="2024-12-31", filed="2025-02-01", accn="a", val=100)
        doc = {"cik": 1, "facts": {"us-gaap": {"Revenues": {"units": {"USD": [base, dict(base, filed="2025-03-01", accn="b", val=101), dict(base, filed="2025-03-01", accn="c", val=102), dict(base, start="2024-10-01", filed="2025-04-01")]}}}}}
        rows = list(build(json.dumps(doc).encode()))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["answer"], 100)
        self.assertEqual(rows[0]["accessions"], ["a"])
        self.assertEqual(rows[0]["status"], "candidate_not_filing_verified")

if __name__ == "__main__":
    unittest.main()
