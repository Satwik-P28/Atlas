import json
import unittest
from snapshot_candidates import expanded

class BulkExpansion(unittest.TestCase):
    def test_revision_and_instant(self):
        base=dict(form="10-K",fp="FY",end="2024-12-31",filed="2025-02-01",accn="a",val=100)
        data={"cik":1,"facts":{"us-gaap":{"Assets":{"units":{"USD":[base,dict(base,filed="2026-02-01",accn="b",val=90)]}},"NetIncomeLoss":{"units":{"USD":[dict(base,start="2024-01-01",val=20)]}}}}}
        rows=list(expanded(json.dumps(data).encode()))
        self.assertEqual(len(rows),4)
        changes=[r for r in rows if r["kind"]=="reported_value_change"]
        self.assertEqual(changes[0]["answer"],-10)
        self.assertEqual(len({r["id"] for r in rows}),4)
        self.assertTrue(all(r["split"]=="public_dev" and r["synthetic"] is False for r in rows))
