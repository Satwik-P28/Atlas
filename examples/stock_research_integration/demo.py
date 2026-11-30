#!/usr/bin/env python
"""A stock-research application consuming Atlas as a library, a CLI and an MCP server.

This is a reference integration, not a product: it shows the four things an external research tool
actually needs from Atlas, using only the public interface.

1. **A financial statement fact, as reported and as restated.** The same economic fact is recorded
   twice, from an original 10-Q and a later 10-Q/A, and asked for on two dates. Both answers are
   facts about what was knowable at the time, and the difference is the restatement.
2. **A historical cutoff through the packaged CLI.** The same question as a command an analyst can
   paste into a notebook.
3. **Provenance.** For the value it received, the application can print the accession number, the
   form type, the availability instant, the source concept and the evidence identity.
4. **A certificate and an MCP session.** The certificate proves an arithmetic chain over source
   bytes; the MCP session lists the tools the application may call.

The numbers are invented. The fixture issuer `ATLS-DEMO` does not exist, and the filing accession
numbers are not real accessions. Nothing here is redistributed market data, and no claim is made
that any external application has adopted Atlas.

    python examples/stock_research_integration/demo.py
    python examples/stock_research_integration/demo.py --out artifacts/phase11_2/integration_demo.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence

from atlas.core.temporal import ReportingPeriod, availability_from_instant
from atlas.entities.master import SecurityMaster
from atlas.evidence.kernel import EvidenceKernel
from atlas.evidence.model import EvidenceRecord
from atlas.storage.db import Database
from atlas.storage.sources import ensure_default_sources

ENTITY = "ISS-CIK0009999901"
CIK = "0009999901"
CONCEPT = "revenue"
PERIOD = ReportingPeriod(end=date(2024, 3, 31), start=date(2024, 1, 1),
                         fiscal_year=2024, fiscal_period="Q1")
BEFORE = "2024-06-03T00:00:00Z"
AFTER = "2024-09-03T00:00:00Z"

ORIGINAL = {
    "value": Decimal("100000000"),
    "accession_number": "0009999901-24-000004",
    "form_type": "10-Q",
    "filed_date": "2024-05-01",
    "availability": "2024-05-01T16:05:12Z",
    "source_concept": "RevenueFromContractWithCustomerExcludingAssessedTax",
}
RESTATED = {
    "value": Decimal("92000000"),
    "accession_number": "0009999901-24-000031",
    "form_type": "10-Q/A",
    "filed_date": "2024-08-14",
    "availability": "2024-08-14T16:02:00Z",
    "source_concept": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "revision_kind": "restatement",
}

ROOT = Path(__file__).resolve().parents[2]


def record(spec: dict[str, Any]) -> EvidenceRecord:
    return EvidenceRecord.build(
        entity_id=ENTITY,
        entity_kind="issuer",
        concept=CONCEPT,
        source_id="sec-edgar",
        unit="USD",
        availability=availability_from_instant(spec["availability"], "synthetic.demo"),
        period=PERIOD,
        value=spec["value"],
        revision_kind=spec.get("revision_kind", "original"),
        quality="verified",
        verification="source_primary",
        source_dataset="synthetic_stock_research_demo",
        taxonomy="us-gaap",
        source_concept=spec["source_concept"],
        accession_number=spec["accession_number"],
        form_type=spec["form_type"],
        filed_date=spec["filed_date"],
        observed_at=spec["availability"],
        source_url=f"https://example.invalid/atlas-demo/{spec['accession_number']}",
    )


def build_store(database_path: Path) -> Database:
    database = Database(database_path)
    database.migrate()
    ensure_default_sources(database)
    SecurityMaster(database).register_issuer(
        legal_name="Atlas Synthetic Stock Research Demo Corp.", cik=CIK,
        entity_type="corporation", sic="9999", fiscal_year_end="1231", source_id="sec-edgar")
    kernel = EvidenceKernel(database)
    kernel.ingest(record(ORIGINAL))
    kernel.ingest(record(RESTATED))
    return database


def ask(kernel: EvidenceKernel, as_of: str) -> dict[str, Any]:
    selection = kernel.as_of(ENTITY, as_of)
    facts = [fact for fact in selection.facts if fact.concept == CONCEPT]
    if not facts:
        return {"as_of": as_of, "value": None, "excluded_not_yet_available":
                selection.excluded_not_yet_available}
    fact = facts[0]
    return {
        "as_of": as_of,
        "value": str(Decimal(str(fact.value))),
        "value_display": f"{Decimal(str(fact.value)):,.0f} {fact.unit}",
        "evidence_id": fact.evidence_id,
        "accession_number": fact.accession_number,
        "form_type": fact.form_type,
        "source_concept": fact.source_concept,
        "availability_time": fact.availability_time,
        "revision_kind": fact.revision_kind,
        "revision_count": fact.revision_count,
        "superseded": list(fact.superseded_versions),
        "excluded_not_yet_available": selection.excluded_not_yet_available,
    }


def cli_json(database: Path, *arguments: str) -> dict[str, Any]:
    command = [sys.executable, "-m", "atlas.cli", "--db", str(database), "--json", *arguments]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        raise RuntimeError(f"CLI failed ({completed.returncode}): {completed.stderr[-400:]}")
    return json.loads(completed.stdout)


def certificate_check() -> dict[str, Any]:
    """Verify the synthetic certificate that ships with the repository."""
    fixture = ROOT / "fixtures" / "certificate_walkthrough"
    command = [sys.executable, "-m", "atlas.cli", "--json", "verify-certificate",
               str(fixture / "certificate.json"),
               "--manifest", str(fixture / "manifest.json"),
               "--snapshots", str(fixture / "snapshots"), "--strict"]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        return {"exit": completed.returncode, "error": completed.stderr[-400:]}
    payload = json.loads(completed.stdout)
    checks = payload.get("checks") or []
    return {
        "exit": completed.returncode,
        "status": payload.get("status"),
        "level": payload.get("level"),
        "source_route": payload.get("source_route"),
        "recomputed_value": payload.get("recomputed_value"),
        "certificate_fingerprint": payload.get("certificate_fingerprint"),
        "checks_passed": sum(1 for check in checks if check.get("passed")),
        "checks_total": len(checks),
        "problems": payload.get("problems"),
        "fixture": "fixtures/certificate_walkthrough (synthetic)",
    }


def mcp_session(database: Path) -> dict[str, Any]:
    """One stdio session: initialize, then list tools."""
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "stock-research-demo", "version": "1.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    payload = "".join(json.dumps(message) + "\n" for message in messages)
    completed = subprocess.run(
        [sys.executable, "-m", "atlas.cli", "--db", str(database), "mcp"],
        input=payload, capture_output=True, text=True, timeout=180)
    answers = {}
    for line in completed.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" in message:
            answers[message["id"]] = message
    tools = ((answers.get(2) or {}).get("result") or {}).get("tools") or []
    server = ((answers.get(1) or {}).get("result") or {}).get("serverInfo") or {}
    return {
        "exit": completed.returncode,
        "server": server,
        "tool_count": len(tools),
        "tools": [tool.get("name") for tool in tools],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_2/integration_demo.json"))
    args = parser.parse_args(argv)

    workdir = Path(tempfile.mkdtemp(prefix="atlas-stock-research-"))
    database_path = workdir / "research.db"
    database = build_store(database_path)
    try:
        kernel = EvidenceKernel(database)
        before = ask(kernel, BEFORE)
        after = ask(kernel, AFTER)
        provenance = kernel.provenance(before["evidence_id"])
        cutoff = cli_json(database_path, "asof", "--cik", CIK, "--date", BEFORE[:10],
                          "--concept", CONCEPT)
        cutoff_fact = (cutoff.get("facts") or [{}])[0]
        history = kernel.history(ENTITY, CONCEPT, period_end="2024-03-31", unit="USD")
    finally:
        database.close()

    report = {
        "schema": "atlas.examples.stock_research_integration.v1",
        "fixture": {
            "issuer": "ATLS-DEMO (synthetic, CIK 0009999901)",
            "concept": CONCEPT,
            "period": "2024-01-01..2024-03-31",
            "numbers": "invented",
            "rights": ("synthetic; published under the repository licence. No market data, no "
                       "real filing and no licensed dataset is redistributed by this demo."),
        },
        "as_reported_and_restated": {"before": before, "after": after},
        "historical_cutoff_cli": {
            "command": (f"atlas --db research.db --json asof --cik {CIK} "
                        f"--date {BEFORE[:10]} --concept {CONCEPT}"),
            "value": cutoff_fact.get("value"),
            "evidence_id": cutoff_fact.get("evidence_id"),
            "accession_number": cutoff_fact.get("accession_number"),
            "excluded_not_yet_available": cutoff.get("excluded_not_yet_available"),
        },
        "provenance": {
            "evidence_id": provenance.evidence_id,
            "filing": provenance.filing,
            "source": provenance.source,
            "transformation": provenance.transformation,
            "revision_chain": provenance.revision_chain,
            "limitations": list(provenance.limitations),
        },
        "revision_history": [
            {"evidence_id": item.evidence_id, "value": item.value_numeric,
             "accession_number": item.accession_number, "revision_kind": item.revision_kind,
             "availability_time": item.availability_time}
            for item in history
        ],
        "certificate": certificate_check(),
        "mcp": mcp_session(database_path),
        "claim": ("the reference integration runs against the repository; no external "
                  "application is claimed to have adopted Atlas"),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")

    print(f"as reported  ({BEFORE}): {before.get('value_display')} "
          f"from {before.get('accession_number')}")
    print(f"after restating ({AFTER}): {after.get('value_display')} "
          f"from {after.get('accession_number')}")
    print(f"CLI cutoff   : {report['historical_cutoff_cli']['value']}")
    print(f"certificate  : {report['certificate'].get('status')}")
    print(f"MCP tools    : {report['mcp']['tool_count']}")
    print(f"wrote {args.out}")
    return 0 if report["mcp"]["exit"] == 0 and report["certificate"].get("exit") == 0 else 1


if __name__ == "__main__":  # pragma: no cover - example entry point
    raise SystemExit(main())
