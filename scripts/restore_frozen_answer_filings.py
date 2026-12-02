#!/usr/bin/env python3
"""Restore only the frozen filing bytes. Never rewrite gold, corpus or manifests."""
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlparse
from answer_semantics_holdout_corpus import ROOT, MANIFEST, SNAPSHOTS, MAX_BYTES, _get, _user_agent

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
        if destination.exists():
            data = destination.read_bytes()
        else:
            # Fetch at the original archive safety cap, not the expected length.
            # The strict identity check below still rejects every changed byte.
            data = _get(url, agent, MAX_BYTES)
            time.sleep(1.0)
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
        print(f"verified {accession}: {size} bytes")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
