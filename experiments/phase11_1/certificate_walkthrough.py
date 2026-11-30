#!/usr/bin/env python
"""Build the redistributable synthetic certificate used by the five-minute walkthrough.

Everything this script writes is invented: the issuer, the filing, the HTML and the numbers.
No third-party document is copied, so the fixture can be redistributed under the repository's
Apache-2.0 licence. The certificate is *real* in the sense that matters: the packaged verifier
reads it, and it reaches ``SOURCE_VERIFIED`` only because the HTML it names hashes to the
digest the pinned manifest records.

The script also runs the negative cases and records their real output, so the tutorial shows
what rejection looks like instead of describing it.

    python experiments/phase11_1/certificate_walkthrough.py --out fixtures/certificate_walkthrough
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from atlas.core.temporal import iso, utcnow
from atlas.research.certificate import build_certificate, fingerprint
from atlas.research.certificate_verify import (
    TrustedEvidence, build_source_manifest, verify_payload,
)
from atlas.research.financial_answers import FinancialAnswerEngine
from atlas.research.financial_concepts import ConceptResolver, bind
from atlas.research.knowledge import KnowledgeEngine
from atlas.storage.db import Database

ISSUER = "ISS-FOCUS-CERT"
ISSUER_NAME = "Synthetic Fixture Co"
ACCESSION = "0000000031-24-000099"
CUTOFF = "2024-01-01T00:00:00Z"

#: Synthetic filing. The shape mirrors a real income statement; every figure is invented and
#: deliberately not a real company's.
HTML = """<html><body>
<p>Item 8. Financial Statements</p>
<p>CONSOLIDATED STATEMENTS OF INCOME</p>
<p>(In millions)</p>
<table>
<tr><td>Year</td><td>2022</td><td>2021</td></tr>
<tr><td>Net sales</td><td>34,229</td><td>35,355</td></tr>
<tr><td>Cost of sales</td><td>21,000</td><td>21,500</td></tr>
<tr><td>Gross profit</td><td>13,229</td><td>13,855</td></tr>
</table></body></html>"""
HTML_BYTES = HTML.encode("utf-8")


def database() -> Database:
    db = Database(":memory:")
    db.migrate()
    now = iso(utcnow())
    db.execute(
        "INSERT INTO source (source_id, name, kind, redistribution, created_at) "
        "VALUES ('sec-edgar','SEC EDGAR','sec_edgar','public_domain',?)", (now,))
    db.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,'company',1,'synthetic',?,?)",
        (ISSUER, "0000000031", ISSUER_NAME, now, now))
    KnowledgeEngine(db).ingest_document(
        issuer_id=ISSUER, accession=ACCESSION, form_type="10-K", html=HTML,
        filed_date="2023-02-10", acceptance_time="2023-02-10T12:00:00Z",
        period_of_report="2022-12-31", rights="public_domain",
        primary_document_url=f"https://www.sec.gov/Archives/{ACCESSION}.htm")
    return db


def build() -> dict[str, Any]:
    db = database()
    try:
        knowledge = KnowledgeEngine(db)
        answers = FinancialAnswerEngine(knowledge)
        resolution = ConceptResolver(knowledge).resolve(ISSUER, "revenue", "2022", CUTOFF)
        binding = bind(resolution, ISSUER, "revenue")
        if binding is None:
            raise SystemExit(f"the synthetic filing did not resolve: {resolution.as_dict()}")
        answer = answers.lookup_bound(binding, CUTOFF)
        document = db.query_one(
            "SELECT sha256, primary_document_url, form_type FROM knowledge_document "
            "WHERE document_id = ?", (binding.document_id,))
        certificate = build_certificate(
            research_question="What were net sales in 2022?",
            answer=answer,
            bindings=[binding],
            cutoff=CUTOFF,
            source_documents={binding.document_id: dict(document)},
            issuer_identity={"cik": "0000000031", "issuer_name": ISSUER_NAME},
        )
        manifest = build_source_manifest(db, [binding], generated_at="2024-01-01T00:00:00Z")
        return {"certificate": certificate, "manifest": manifest, "binding": binding,
                "answer": answer, "document": dict(document)}
    finally:
        db.close()


def _run(arguments: list[str]) -> dict[str, Any]:
    completed = subprocess.run([sys.executable, "-m", "atlas.cli", *arguments],
                               capture_output=True, text=True, timeout=180)
    try:
        payload = json.loads(completed.stdout)
    except ValueError:
        payload = {"stdout": completed.stdout[-800:], "stderr": completed.stderr[-800:]}
    return {"command": "atlas " + " ".join(arguments), "exit": completed.returncode,
            "payload": payload}


def _resign(payload: dict[str, Any]) -> dict[str, Any]:
    body = {key: value for key, value in payload.items() if key != "certificate_fingerprint"}
    payload["certificate_fingerprint"] = fingerprint(body)
    return payload


def _tampered(certificate: dict[str, Any]) -> dict[str, Any]:
    """Change the reported number and re-sign, so only source evidence can catch it."""
    copy = json.loads(json.dumps(certificate))
    result = copy["result"]
    result["value"] = "34,999"
    result["value_exact"] = "34999"
    return _resign(copy)


def run(out: Path) -> dict[str, Any]:
    built = build()
    out.mkdir(parents=True, exist_ok=True)
    snapshots = out / "snapshots"
    snapshots.mkdir(exist_ok=True)
    (snapshots / f"{ACCESSION}.html").write_bytes(HTML_BYTES)
    (out / "manifest.json").write_text(json.dumps(built["manifest"], indent=2) + "\n")
    (out / "certificate.json").write_text(json.dumps(built["certificate"], indent=2) + "\n")
    tampered = out / "certificate.tampered.json"
    tampered.write_text(json.dumps(_tampered(built["certificate"]), indent=2) + "\n")

    # A second snapshot whose bytes are not the authenticated document.
    altered_dir = out / "snapshots_altered"
    altered_dir.mkdir(exist_ok=True)
    (altered_dir / f"{ACCESSION}.html").write_bytes(HTML_BYTES.replace(b"34,229", b"34,999"))

    cases = {
        "arithmetic_only": _run(["--json", "verify-certificate", str(out / "certificate.json")]),
        "source_verified": _run(["verify-certificate", str(out / "certificate.json"),
                                 "--manifest", str(out / "manifest.json"),
                                 "--snapshots", str(snapshots), "--strict"]),
        "tampered_resigned": _run(["verify-certificate", str(tampered),
                                   "--manifest", str(out / "manifest.json"),
                                   "--snapshots", str(snapshots)]),
        "altered_snapshot": _run(["verify-certificate", str(out / "certificate.json"),
                                  "--manifest", str(out / "manifest.json"),
                                  "--snapshots", str(altered_dir)]),
    }
    for name, result in cases.items():
        (out / f"verify.{name}.json").write_text(json.dumps(result, indent=2) + "\n")

    # In-process cross-check that the CLI result and the library agree.
    library = verify_payload(
        built["certificate"],
        evidence=TrustedEvidence(manifest=built["manifest"], snapshots={ACCESSION: HTML_BYTES}))
    return {"built": {key: built[key] for key in ("certificate", "manifest", "binding", "answer")},
            "cases": cases, "library_level": library["level"],
            "library_checks": library["checks"]}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=Path("fixtures/certificate_walkthrough"))
    args = parser.parse_args(argv)
    report = run(args.out)
    (args.out / "walkthrough_report.json").write_text(json.dumps(report, indent=2,
                                                                default=str) + "\n")
    for name, case in report["cases"].items():
        print(f"{name:22s} exit={case['exit']} level={case['payload'].get('level')}")
    print(f"library cross-check: {report['library_level']}")
    ok = (report["cases"]["source_verified"]["payload"].get("level") == "SOURCE_VERIFIED"
          and report["cases"]["source_verified"]["exit"] == 0
          and report["cases"]["arithmetic_only"]["payload"].get("level") == "ARITHMETIC_VERIFIED"
          and report["cases"]["tampered_resigned"]["payload"].get("level") != "SOURCE_VERIFIED"
          and report["cases"]["altered_snapshot"]["payload"].get("level") != "SOURCE_VERIFIED"
          and report["library_level"] == "SOURCE_VERIFIED")
    print("all certificate expectations held" if ok else "CERTIFICATE EXPECTATIONS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
