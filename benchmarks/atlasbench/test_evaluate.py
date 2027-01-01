import unittest
from evaluate import judge, public_input, evaluate

class EvaluationTest(unittest.TestCase):
    def setUp(self):
        self.r={"answer":10,"evidence":[{"accessions":["a","b"]},{"accessions":["c"]}],"question":"example","unit":"USD","issuer_cik":"1","kind":"change"}
    def test_alternate_citation(self):
        self.assertEqual(judge(self.r,{"answer":10,"accessions":["b","c"]})["joint_exact"],1)
    def test_missing_evidence(self):
        self.assertEqual(judge(self.r,{"answer":10,"accessions":["b"]})["joint_exact"],0)
    def test_extra_evidence(self):
        self.assertEqual(judge(self.r,{"answer":10,"accessions":["b","c","d"]})["joint_exact"],0)
    def test_type(self):
        self.assertEqual(judge(self.r,{"answer":"10","accessions":["b","c"]})["answer_exact"],0)
    def test_missing_prediction(self):
        self.assertEqual(evaluate([("id",self.r)],{})["micro"]["joint_exact"],0)
    def test_export(self):
        self.assertEqual(set(public_input("id",self.r)),{"id","question","unit"})
    def test_unknown_id(self):
        with self.assertRaises(ValueError): evaluate([("id",self.r)],{"other":{}})
