"""Process pinned SEC snapshots or explicitly selected real Atlas fixtures.
Outputs are local candidate data, not public gold labels.
"""
import argparse
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from sec_candidates import build

NAME = re.compile(r"(?:companyfacts_)?CIK[0-9]{10}\.json\Z")
FIXTURES = ("sec", "sec_msft", "sec_wmt", "sec_googl")

def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def archived(root):
    for name in FIXTURES:
        paths = sorted((root / name).glob("companyfacts_CIK*.json"))
        if len(paths) != 1:
            raise ValueError(f"missing or ambiguous real fixture: {name}")
        yield paths[0].name, paths[0].read_bytes()

def zipped(path, expected, max_files, max_member, max_total):
    if digest_file(path) != expected.lower():
        raise ValueError("archive SHA-256 mismatch")
    with zipfile.ZipFile(path) as z:
        selected = sorted((i for i in z.infolist() if NAME.fullmatch(i.filename)), key=lambda i:(hashlib.sha256(b'atlasbench-sample-v1:' + i.filename.encode()).hexdigest(),i.filename))
        if len({i.filename for i in selected}) != len(selected):
            raise ValueError("duplicate ZIP members")
        total = 0
        for i in selected[:max_files]:
            total += i.file_size
            if i.file_size > max_member or total > max_total:
                raise ValueError("uncompressed size limit exceeded")
            with z.open(i) as f:
                raw = f.read(max_member + 1)
            if len(raw) != i.file_size:
                raise ValueError("archive member size mismatch")
            yield i.filename, raw

def main():
    p = argparse.ArgumentParser()
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--fixtures", type=Path)
    modes.add_argument("--zip", type=Path)
    p.add_argument("--sha256")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--max-files", type=int, default=100)
    p.add_argument("--max-member", type=int, default=100_000_000)
    p.add_argument("--max-total", type=int, default=2_000_000_000)
    a = p.parse_args()
    if min(a.max_files,a.max_member,a.max_total) < 1:
        p.error("positive bounds required")
    if a.zip and not re.fullmatch("[a-fA-F0-9]{64}", a.sha256 or ""):
        p.error("pinned SHA-256 required")
    inputs = archived(a.fixtures) if a.fixtures else zipped(a.zip,a.sha256,a.max_files,a.max_member,a.max_total)
    a.output.mkdir(parents=True,exist_ok=False)
    counts = Counter()
    issuers = set()
    ids = set()
    files = []
    with (a.output/"candidates.jsonl").open("x") as out:
        for name,raw in inputs:
            doc = json.loads(raw)
            if not doc.get("cik") or not doc.get("facts"):
                continue
            cik = str(int(doc["cik"])).zfill(10)
            if cik in issuers or not name.endswith(f"CIK{cik}.json"):
                raise ValueError("duplicate or mismatched issuer")
            issuers.add(cik)
            files.append({"name":name,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"issuer":cik})
            for row in build(raw):
                if row["id"] in ids:
                    raise ValueError("duplicate task ID")
                ids.add(row["id"])
                counts[row["tag"]] += 1
                out.write(json.dumps(row,sort_keys=True)+"\n")
    if not ids:
        raise ValueError("no candidates")
    summary = {"status":"candidate_not_filing_verified","issuers":len(issuers),"candidate_tasks":len(ids),"source_bytes":sum(f["bytes"] for f in files),"tags":dict(counts),"source_files":files,"archive_sha256":a.sha256 if a.zip else None,"selection":"sha256-ranked member names v1" if a.zip else "four archived fixtures","output_sha256":digest_file(a.output/"candidates.jsonl")}
    (a.output/"manifest.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k!="source_files"},sort_keys=True))

if __name__ == "__main__":
    main()
