"""Offline negative controls for immutable SEC input restoration."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import restore_frozen_answer_filings as restore

class RestoreTests(unittest.TestCase):
    def test_exact_bytes_and_changed_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            snapshots=root/"snapshots"
            manifest=root/"manifest.json"
            data=b"frozen"
            acc="0000000001-22-000001"
            row={"accession":acc,"snapshot":f"snapshots/{acc}.html","bytes":len(data),
                 "document_sha256":hashlib.sha256(data).hexdigest(),
                 "primary_document_url":"https://www.sec.gov/Archives/edgar/data/1/000000000122000001/test.htm"}
            manifest.write_text(json.dumps({"filings":[row]}))
            original=manifest.read_bytes()
            with patch.multiple(restore, ROOT=root, MANIFEST=manifest, SNAPSHOTS=snapshots), patch.object(restore,"_user_agent",return_value="fixture"), patch.object(restore,"_get",return_value=data), patch.object(restore.time,"sleep"):
                self.assertEqual(restore.main(),0)
                dest=snapshots/(acc+".html")
                self.assertEqual(dest.read_bytes(),data)
                dest.write_bytes(b"tamper")
                with self.assertRaises(ValueError): restore.main()
                self.assertEqual(manifest.read_bytes(),original)
    def test_larger_remote_response_is_diagnosed_but_never_installed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            snapshots=root/"snapshots"
            manifest=root/"manifest.json"
            data=b"frozen"
            acc="0000000001-22-000001"
            row={"accession":acc,"snapshot":f"snapshots/{acc}.html","bytes":len(data),
                 "document_sha256":hashlib.sha256(data).hexdigest(),
                 "primary_document_url":"https://www.sec.gov/Archives/edgar/data/1/000000000122000001/test.htm"}
            manifest.write_text(json.dumps({"filings":[row]}))
            original=manifest.read_bytes()
            with patch.multiple(restore, ROOT=root, MANIFEST=manifest, SNAPSHOTS=snapshots), patch.object(restore,"_user_agent",return_value="fixture"), patch.object(restore,"_get",return_value=data+b"changed") as fetch, patch.object(restore.time,"sleep"), patch("builtins.print") as output:
                with self.assertRaisesRegex(ValueError,"frozen filing bytes unavailable or changed"): restore.main()
                self.assertEqual(fetch.call_args_list[0].args[2],restore.MAX_BYTES)
                self.assertEqual(fetch.call_args_list[1].args[2],restore.MAX_SUBMISSION_BYTES)
                diagnostic=json.loads(output.call_args.args[0])
                self.assertEqual(diagnostic["observed_bytes"],len(data+b"changed"))
                self.assertEqual(diagnostic["status"],"frozen_source_mismatch")
                self.assertFalse((snapshots/(acc+".html")).exists())
                self.assertEqual(manifest.read_bytes(),original)
    def test_boundary_recovery_requires_original_digest(self):
        data=b"original\nbody"
        row={"bytes":len(data),"document_sha256":hashlib.sha256(data).hexdigest()}
        self.assertEqual(restore.recover_candidate(b"\r\n"+data+b"\n",row),data)
        self.assertIsNone(restore.recover_candidate(b"\r\n"+b"changed!\nbody"+b"\n",row))
        self.assertIsNone(restore.recover_candidate(b"X"+data,row))
    def test_missing_boundary_recovery_is_bounded_and_hash_exact(self):
        body=b"<html>original</html>"
        for data in (b"\r\n"+body, body+b"\r\n", b"\n"+body+b"\t", body+b" "):
            row={"bytes":len(data),"document_sha256":hashlib.sha256(data).hexdigest()}
            self.assertEqual(restore.recover_candidate(body,row),data)
            self.assertIsNone(restore.recover_candidate(body.replace(b"original",b"modified"),row))
        data=b"\n\n\n"+body
        row={"bytes":len(data),"document_sha256":hashlib.sha256(data).hexdigest()}
        self.assertIsNone(restore.recover_candidate(body,row))
        self.assertEqual(len(list(restore.boundary_candidates(body,len(body)+2))),48)
    def test_full_submission_recovery(self):
        data=b"<html>original</html>"
        acc="0000000001-22-000001"
        url="https://www.sec.gov/Archives/edgar/data/1/000000000122000001/test.htm"
        row={"accession":acc,"bytes":len(data),"document_sha256":hashlib.sha256(data).hexdigest()}
        sgml=b"<DOCUMENT>\n<TYPE>10-K\n<FILENAME>test.htm\n<TEXT>\n"+data+b"\n</TEXT>\n</DOCUMENT>\n"
        with patch.object(restore,"_get",return_value=sgml) as fetch, patch.object(restore.time,"sleep"):
            self.assertEqual(restore.recover_exact(url,row,"fixture",b"wrong"),(data,"full_submission_exact_hash"))
            self.assertEqual(fetch.call_args.args[0],"https://www.sec.gov/Archives/edgar/data/1/000000000122000001/0000000001-22-000001.txt")
        with self.assertRaisesRegex(ValueError,"ambiguous"):
            restore.extract_primary(sgml+sgml,"test.htm")
    def test_missing_contact(self):
        with patch.dict("os.environ",{"ATLAS_SEC_USER_AGENT":""}):
            with self.assertRaises(SystemExit): restore._user_agent()
