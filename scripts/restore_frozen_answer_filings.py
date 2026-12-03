#!/usr/bin/env python3
"""Restore only the frozen filing bytes. Never rewrite gold, corpus or manifests."""
import hashlib
import itertools
import os
import json
from pathlib import Path
import re
import time
from urllib.parse import urlparse, urlunsplit
from answer_semantics_holdout_corpus import ROOT, MANIFEST, SNAPSHOTS, MAX_BYTES, _get, _user_agent

# Recovery is byte-exact, not semantic equivalence. The manifest is never edited.
MAX_SUBMISSION_BYTES = 120 * 1024 * 1024
MAX_BOUNDARY_BYTES = 32
MAX_MISSING_BOUNDARY_BYTES = 2

def exact_match(data, row):
    return len(data) == row["bytes"] and hashlib.sha256(data).hexdigest() == row["document_sha256"]

def boundary_candidates(data, expected_size):
    """Try bounded outer whitespace framing; never alter body bytes."""
    if len(data) == expected_size:
        yield data
        return
    excess = len(data) - expected_size
    if -MAX_MISSING_BOUNDARY_BYTES <= excess < 0:
        # A served document may have lost outer whitespace. Enumerate at most
        # 48 candidates (two bytes, four symbols, three boundary splits).
        # Every candidate still requires the frozen length AND SHA-256.
        missing = -excess
        for symbols in itertools.product(b" \t\r\n", repeat=missing):
            framing = bytes(symbols)
            for left in range(missing + 1):
                yield framing[:left] + data + framing[left:]
        return
    if not 0 < excess <= MAX_BOUNDARY_BYTES:
        return
    for left in range(excess + 1):
        right = excess - left
        if data[:left].strip(b" \t\r\n") or (right and data[-right:].strip(b" \t\r\n")):
            continue
        yield data[left:len(data)-right if right else len(data)]

def recover_candidate(data, row):
    for candidate in boundary_candidates(data, row["bytes"]):
        if exact_match(candidate, row):
            return candidate
    return None

def submission_url(url, accession):
    parsed = urlparse(url)
    parent = parsed.path.rsplit("/", 1)[0]
    if parent.rsplit("/", 1)[-1] != accession.replace("-", ""):
        raise ValueError("primary document accession directory mismatch")
    return urlunsplit(("https", "www.sec.gov", parent + "/" + accession + ".txt", "", ""))

def extract_primary(submission, filename):
    """Read the one named SEC SGML document; reject ambiguous framing."""
    if not filename or not re.fullmatch(r"[A-Za-z0-9_.-]+", filename):
        raise ValueError("invalid primary document filename")
    matches=[]
    for doc in re.finditer(rb"(?ms)^<DOCUMENT>\r?\n(.*?)^</DOCUMENT>\r?$", submission):
        block=doc.group(1)
        header, marker, body=block.partition(b"<TEXT>")
        if not marker:
            continue
        names=re.findall(rb"(?m)^<FILENAME>([^\r\n]+)\r?$",header)
        if names != [filename.encode("ascii")]:
            continue
        ends=list(re.finditer(rb"(?m)^</TEXT>\r?$",body))
        if len(ends)!=1 or body[ends[0].end():].strip(b" \t\r\n"):
            raise ValueError("ambiguous SEC primary text framing")
        matches.append(body[:ends[0].start()])
    if len(matches)!=1:
        raise ValueError("primary filename absent or ambiguous in full SEC submission")
    return matches[0]

def recover_exact(url, row, agent, observed):
    # Prefer exact original bytes recovered from a user-supplied local archive.
    # A path is optional and never inferred from an untrusted manifest.
    restored=recover_candidate(observed,row)
    if restored is not None:
        return restored, "primary_boundary_exact_hash"
    # Full-submission SGML is an independently served representation of the
    # same accession. Accept only the already committed original digest.
    filename=urlparse(url).path.rsplit("/",1)[-1]
    try:
        full=_get(submission_url(url,row["accession"]),agent,MAX_SUBMISSION_BYTES)
        time.sleep(1.0)
        body=extract_primary(full,filename)
        restored=recover_candidate(body,row)
        if restored is not None:
            return restored, "full_submission_exact_hash"
        print(json.dumps({"accession":row["accession"],"status":"submission_candidate_mismatch",
                          "candidate_bytes":len(body),"candidate_sha256":hashlib.sha256(body).hexdigest()},sort_keys=True),flush=True)
    except (OSError,ValueError,SystemExit) as error:
        print(json.dumps({"accession":row["accession"],"status":"full_submission_recovery_unavailable",
                          "error_type":type(error).__name__},sort_keys=True),flush=True)
    return None,None

def main():
    agent = _user_agent()
    manifest = json.loads(MANIFEST.read_text())
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    for row in manifest["filings"]:
        accession = row["accession"]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise ValueError("invalid frozen accession")
        destination = SNAPSHOTS / (accession + ".html")
        if ROOT / row["snapshot"] != destination:
            raise ValueError("unexpected frozen snapshot path")
        size = row["bytes"]
        if type(size) is not int or not 0 < size <= MAX_BYTES:
            raise ValueError("invalid frozen byte count")
        url = row["primary_document_url"]
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "www.sec.gov" or not parsed.path.startswith("/Archives/edgar/data/"):
            raise ValueError("unexpected filing origin")
        recovery="local_snapshot"
        if destination.exists():
            data = destination.read_bytes()
        else:
            archive=os.environ.get("ATLAS_FROZEN_SNAPSHOT_DIR")
            archived=Path(archive)/(accession+".html") if archive else None
            if archived is not None and archived.is_file():
                if archived.stat().st_size != size:
                    raise ValueError(f"local recovery archive length mismatch: {accession}")
                data=archived.read_bytes()
                recovery="local_recovery_archive"
            else:
                data=None
            if data is None:
                data = _get(url, agent, MAX_BYTES)
                time.sleep(1.0)
                recovery="primary_url"
                if not exact_match(data,row):
                    original,method=recover_exact(url,row,agent,data)
                    if original is not None:
                        data,recovery=original,method
        observed_sha = hashlib.sha256(data).hexdigest()
        if len(data) != size or observed_sha != row["document_sha256"]:
            detail = {"accession": accession, "expected_bytes": size, "observed_bytes": len(data),
                      "expected_sha256": row["document_sha256"], "observed_sha256": observed_sha,
                      "status": "frozen_source_mismatch", "scope": "no replacement or new evaluation permitted"}
            print(json.dumps(detail, sort_keys=True), flush=True)
            raise ValueError(f"frozen filing bytes unavailable or changed: {accession}")
        if not destination.exists():
            temporary = destination.with_suffix(".tmp")
            temporary.write_bytes(data)
            temporary.replace(destination)
        print(f"verified {accession}: {size} bytes ({recovery})")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
