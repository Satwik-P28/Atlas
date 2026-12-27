#!/usr/bin/env python
"""Reproduce the as-reported / restated demonstration and emit the README block.

Nothing in the published example is written by hand. This script builds a synthetic issuer,
records one original disclosure and one later restatement of the *same* economic fact, asks
the evidence kernel what a researcher could have known on two different dates, and prints the
resulting transcript as (a) JSON evidence and (b) a Markdown block that the README embeds
verbatim.

The fixture is synthetic and is published under the repository licence. It intentionally
reuses the revenue element name of a real filing convention while carrying invented numbers,
so it cannot be mistaken for a real issuer's figures.

Run:

    python experiments/phase11_1/point_in_time_demo.py --out artifacts/phase11_1
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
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
TICKER = "ATLS-DEMO"
CONCEPT = "revenue"
PERIOD = ReportingPeriod(end=date(2024, 3, 31), start=date(2024, 1, 1),
                         fiscal_year=2024, fiscal_period="Q1")

#: The two filings. The restatement is available four months after the original.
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
    #: ATL-WO-2: a /A form alone is filing-level evidence only. The later record must carry
    #: an explicit target link to the original assertion it supersedes.
    "supersedes": "ORIGINAL",
}

#: "Before" is after the original was public and before the amendment was filed. "After" is
#: after both. Both dates are chosen to sit either side of the availability instant, not of
#: the period end, which is the whole point of the example.
BEFORE = "2024-06-03T00:00:00Z"
AFTER = "2024-09-03T00:00:00Z"


def _record(spec: dict[str, Any], *, revision_kind: str = "original") -> EvidenceRecord:
    return EvidenceRecord.build(
        entity_id=ENTITY,
        entity_kind="issuer",
        concept=CONCEPT,
        source_id="sec-edgar",
        unit="USD",
        availability=availability_from_instant(spec["availability"], "synthetic.demo"),
        period=PERIOD,
        value=spec["value"],
        revision_kind=spec.get("revision_kind", revision_kind),
        quality="verified",
        verification="source_primary",
        source_dataset="synthetic_point_in_time",
        taxonomy="us-gaap",
        source_concept=spec["source_concept"],
        accession_number=spec["accession_number"],
        form_type=spec["form_type"],
        filed_date=spec["filed_date"],
        observed_at=spec["availability"],
        source_url=f"https://example.invalid/atlas-demo/{spec['accession_number']}",
    )


def _fact(selection) -> dict[str, Any]:
    facts = [fact for fact in selection.facts if fact.concept == CONCEPT]
    if not facts:
        return {"value": None, "evidence_id": None}
    fact = facts[0]
    return {
        "value": fact.value,
        "value_display": f"{Decimal(str(fact.value)):,.0f}",
        "evidence_id": fact.evidence_id,
        "accession_number": fact.accession_number,
        "form_type": fact.form_type,
        "availability_time": fact.availability_time,
        "availability_basis": fact.availability_basis,
        "availability_precision": fact.availability_precision,
        "unit": fact.unit,
        "period": f"{fact.period_start}..{fact.period_end}",
        "revision_count": fact.revision_count,
        "revision_kind": fact.revision_kind,
        "superseded": list(fact.superseded_versions),
        "flags": list(fact.quality_flags),
        "quality": fact.quality,
        "verification": fact.verification,
    }


def build(database_path: Path) -> dict[str, Any]:
    database = Database(database_path)
    database.migrate()
    ensure_default_sources(database)
    # Evidence rows carry a foreign key to the issuer, so the synthetic issuer is registered
    # through the same entity master a real one goes through rather than inserted directly.
    SecurityMaster(database).register_issuer(
        legal_name="Atlas Synthetic Point-in-Time Demo Corp.", cik="0009999901",
        entity_type="corporation", sic="9999", fiscal_year_end="1231",
        source_id="sec-edgar",
    )
    kernel = EvidenceKernel(database)
    try:
        original = _record(ORIGINAL)
        restated = _record(RESTATED)
        restated.supersedes = original.evidence_id
        first = kernel.ingest(original)
        second = kernel.ingest(restated)

        before = kernel.as_of(ENTITY, BEFORE)
        after = kernel.as_of(ENTITY, AFTER)
        # The same two questions answered under the other supported time semantics: what Atlas
        # had ingested by that date, regardless of when the source became public. It exists to
        # show that the two readings are different and that neither is the default.
        before_ingested = kernel.as_of(ENTITY, BEFORE, mode="atlas_ingested")
        after_ingested = kernel.as_of(ENTITY, AFTER, mode="atlas_ingested")

        chain = kernel.revision_chain(restated.evidence_id)
        history = kernel.history(ENTITY, CONCEPT, period_end="2024-03-31", unit="USD")

        report = {
            "schema": "atlas.experiment.point_in_time.v1",
            "fixture": {
                "entity_id": ENTITY,
                "ticker_label": TICKER,
                "concept": CONCEPT,
                "unit": "USD",
                "period": {"start": "2024-01-01", "end": "2024-03-31", "fiscal_period": "Q1"},
                "synthetic": True,
                "licence": "Apache-2.0 (repository licence); numbers are invented",
                "filings": {
                    "original": {
                        "accession_number": ORIGINAL["accession_number"],
                        "form_type": ORIGINAL["form_type"],
                        "availability_time": ORIGINAL["availability"],
                        "accession_url": f"https://example.invalid/atlas-demo/{ORIGINAL['accession_number']}",
                    },
                    "restatement": {
                        "accession_number": RESTATED["accession_number"],
                        "form_type": RESTATED["form_type"],
                        "availability_time": RESTATED["availability"],
                        "target_link": ORIGINAL["accession_number"],
                        "accession_url": f"https://example.invalid/atlas-demo/{RESTATED['accession_number']}",
                    },
                },
            },
            "ingest": {
                "original": {"status": first.status, "evidence_id": first.evidence_id,
                             "superseded": list(first.superseded), "notes": list(first.notes)},
                "restatement": {"status": second.status, "evidence_id": second.evidence_id,
                                "superseded": list(second.superseded),
                                "notes": list(second.notes)},
            },
            "queries": {
                "before": {"as_of": BEFORE, "mode": "public_available", **_fact(before)},
                "after": {"as_of": AFTER, "mode": "public_available", **_fact(after)},
                "before_ingested": {"as_of": BEFORE, "mode": "atlas_ingested",
                                    **_fact(before_ingested)},
                "after_ingested": {"as_of": AFTER, "mode": "atlas_ingested",
                                   **_fact(after_ingested)},
            },
            "counts": {
                "before": {"facts": len(before.facts), "not_yet_available": before.excluded_not_yet_available},
                "after": {"facts": len(after.facts), "not_yet_available": after.excluded_not_yet_available},
            },
            "supersessions": [
                {"reason": edge["reason"], "evidence_kind": edge["evidence_kind"],
                 "predecessor": edge["predecessor"]["evidence_id"],
                 "successor": edge["successor"]["evidence_id"]}
                for edge in after.supersessions
            ],
            "revision_chain": chain,
            "history": [
                {"evidence_id": record.evidence_id, "value": record.value_numeric,
                 "accession_number": record.accession_number,
                 "revision_kind": record.revision_kind,
                 "availability_time": record.availability_time}
                for record in history
            ],
        }
        return report
    finally:
        database.close()


def run_cli(database: Path, at: str) -> dict[str, Any]:
    """Ask the packaged CLI the same question, so the README shows a command that exists.

    The transcript in the published example is this function's real stdout, not a sketch.
    """
    command = [sys.executable, "-m", "atlas.cli", "--db", str(database), "--json", "asof",
               "--cik", "0009999901", "--date", at[:10], "--concept", CONCEPT]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=120)
    payload = json.loads(completed.stdout) if completed.returncode == 0 else {}
    fact = (payload.get("facts") or [{}])[0]
    return {
        "command": f"atlas --db demo.db --json asof --cik 0009999901 --date {at[:10]} "
                   f"--concept {CONCEPT}",
        "exit": completed.returncode,
        "presented": {
            "value": fact.get("value"),
            "unit": fact.get("unit"),
            "evidence_id": fact.get("evidence_id"),
            "accession_number": fact.get("accession_number"),
            "form_type": fact.get("form_type"),
            "availability_time": fact.get("availability_time"),
            "revision_kind": fact.get("revision_kind"),
            "revision_count": fact.get("revision_count"),
            "excluded_not_yet_available": payload.get("excluded_not_yet_available"),
            "completeness": payload.get("completeness"),
            "notes": payload.get("notes"),
        },
    }


def markdown(report: dict[str, Any]) -> str:
    before = report["queries"]["before"]
    after = report["queries"]["after"]
    filings = report["fixture"]["filings"]
    cli = report["cli"]
    return f"""<!-- generated by experiments/phase11_1/point_in_time_demo.py; do not edit by hand -->

Two filings report the same quarter. Atlas answers the question **as of the date you ask**,
not as of the newest filing on disk.

```console
$ {cli['before']['command']}
value={cli['before']['presented']['value']} unit={cli['before']['presented']['unit']}
  evidence_id={cli['before']['presented']['evidence_id']}
  accession_number={cli['before']['presented']['accession_number']} ({cli['before']['presented']['form_type']})
  availability_time={cli['before']['presented']['availability_time']}
  excluded_not_yet_available={cli['before']['presented']['excluded_not_yet_available']}

$ {cli['after']['command']}
value={cli['after']['presented']['value']} unit={cli['after']['presented']['unit']}
  evidence_id={cli['after']['presented']['evidence_id']}
  accession_number={cli['after']['presented']['accession_number']} ({cli['after']['presented']['form_type']})
  availability_time={cli['after']['presented']['availability_time']}
  revision_kind={cli['after']['presented']['revision_kind']} revision_count={cli['after']['presented']['revision_count']}
```

| Query date | Value reported | Evidence | Filing |
| --- | --- | --- | --- |
| `{BEFORE}` (before the amendment) | {before['value_display']} {before['unit']} | `{before['evidence_id']}` | {before['form_type']} `{before['accession_number']}` |
| `{AFTER}` (after the amendment) | {after['value_display']} {after['unit']} | `{after['evidence_id']}` | {after['form_type']} `{after['accession_number']}` |

The original filing (`{filings['original']['form_type']}` accession
`{filings['original']['accession_number']}`) became publicly available at
`{filings['original']['availability_time']}`. The amendment
(`{filings['restatement']['form_type']}` accession `{filings['restatement']['accession_number']}`)
became publicly available at `{filings['restatement']['availability_time']}`; the fact it
superseded is reported by the kernel as revision `{after['revision_count']}` of the same
lineage. Asking for `{BEFORE}` returns the original evidence id
`{before['evidence_id']}`; asking for `{AFTER}` returns `{after['evidence_id']}`. Neither row
is overwritten: the restatement is a second record, and the original remains addressable by
its own identifier.

Availability is explicit and separate from the reporting period: both rows describe
`{before['period']}`, and what differs is when each one became knowable
(`{before['availability_basis']}`). A query dated `{BEFORE}` does not silently use the later
number, and no row is labelled "current".
"""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("artifacts/phase11_1"))
    parser.add_argument("--db", type=Path, default=None)
    args = parser.parse_args(argv)

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    database = args.db or (out / "point_in_time.db")
    if Path(database).exists():
        Path(database).unlink()

    report = build(Path(database))
    # The published example is the packaged CLI's own output on this database.
    report["cli"] = {"before": run_cli(Path(database), BEFORE),
                     "after": run_cli(Path(database), AFTER)}
    (out / "point_in_time.json").write_text(json.dumps(report, indent=2) + "\n",
                                            encoding="utf-8")
    (out / "point_in_time_readme_snippet.md").write_text(markdown(report), encoding="utf-8")

    before, after = report["queries"]["before"], report["queries"]["after"]
    print(f"before {before['as_of']}: {before['value']} ({before['evidence_id']}, "
          f"{before['accession_number']})")
    print(f"after  {after['as_of']}: {after['value']} ({after['evidence_id']}, "
          f"{after['accession_number']})")
    print(f"revision chain: {[step.get('evidence_id') for step in report['revision_chain']]}")
    print(f"wrote {out / 'point_in_time.json'}")
    return 0 if before["value"] == "100000000" and after["value"] == "92000000" else 1


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
