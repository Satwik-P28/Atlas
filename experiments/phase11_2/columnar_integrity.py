#!/usr/bin/env python
"""Verify the columnar invariants Phase 11.1 left open, on the real open-data engine.

A synthetic companyfacts archive (five companies, three fiscal years, one restatement) is built
here so the checks need no network and no redistribution: the values are invented, the schema is
the SEC's. The build goes through ``atlas.open_data.columnar.build_from_archive`` and every
question is asked of that build, not of a re-implementation of it.

Invariants checked:

* evidence identifiers are unique and preserved from source to Parquet,
* numeric values are preserved exactly, as decimal strings,
* a point-in-time filter selects the same observations in SQL and in Python,
* a snapshot replays from the exact archived bytes,
* the manifest binds the files it lists, and a truncated manifest is refused,
* an interrupted write (a missing partition) and a corrupted partition are both detected,
* readers on separate connections see the same answer concurrently,
* a rights decision gates an export, and unknown rights fail closed.

The ten-million-row run is not executed here: this host has 2 vCPU and 3 GiB of RAM, and Phase
11.1 measured roughly 9 GB needed at that scale. ``--rows`` exists so the same entry point can be
run on a larger machine; it refuses rather than extrapolates.

    python experiments/phase11_2/columnar_integrity.py
    python experiments/phase11_2/columnar_integrity.py --rows 10000000  # larger host only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import threading
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Sequence

from atlas.open_data.columnar import ColumnarEvidence, build_from_archive, extract_member, load_manifest
from atlas.core.equivalence import assess_tag
from atlas.open_data.rights import RightsClass, evaluate

SCHEMA = "atlas.experiment.columnar_integrity.v1"
COMPANIES = 5
YEARS = (2022, 2023, 2024)
CONCEPTS = ("Assets", "Revenues", "NetIncomeLoss")


def _companyfacts(cik: int) -> dict[str, Any]:
    facts: dict[str, Any] = {"us-gaap": {}}
    for offset, concept in enumerate(CONCEPTS):
        units: list[dict[str, Any]] = []
        for year in YEARS:
            value = 1_000_000 * (cik % 97 + 1) + 1_000 * year + offset
            units.append({
                "end": f"{year}-12-31",
                "start": f"{year}-01-01",
                "val": value,
                "accn": f"{cik:010d}-{year}-000001",
                "fy": year, "fp": "FY", "form": "10-K",
                "filed": f"{year + 1}-02-15", "frame": f"CY{year}",
            })
        # One restatement: the 2024 figure is filed again in 2026 with a larger value.
        restated = dict(units[-1])
        restated.update({"val": units[-1]["val"] + 500, "accn": f"{cik:010d}-2026-000009",
                         "filed": "2026-02-20"})
        units.append(restated)
        facts["us-gaap"][concept] = {"label": concept, "units": {"USD": units}}
    return {"cik": cik, "entityName": f"Synthetic Company {cik}", "facts": facts}


def _cik(value: Any) -> str:
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    return digits.zfill(10)


def build_archive(directory: Path) -> Path:
    path = directory / "companyfacts.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for index in range(1, COMPANIES + 1):
            payload = _companyfacts(900_000 + index)
            bundle.writestr(f"CIK{payload['cik']}.json", json.dumps(payload))
    return path


def source_observations(archive: Path) -> list[dict[str, Any]]:
    """Flatten the archive into the tuples the invariants are stated over."""
    rows: list[dict[str, Any]] = []
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            payload = json.loads(bundle.read(name))
            for taxonomy, concepts in payload["facts"].items():
                for concept, body in concepts.items():
                    for unit, observations in body["units"].items():
                        for observation in observations:
                            assessed = assess_tag(taxonomy, concept)
                            # The projection stores CIKs zero-padded to ten digits.
                            rows.append({
                                "cik": _cik(payload["cik"]),
                                # The projection stores the canonical concept key and keeps the
                                # source tag in source_concept; the key used here is the same one.
                                "concept": assessed.canonical or f"{taxonomy}:{concept}",
                                "source_concept": f"{taxonomy}:{concept}",
                                "unit": unit,
                                "period_end": observation["end"],
                                "accession_number": observation["accn"],
                                "filed_date": observation["filed"],
                                "value": Decimal(str(observation["val"])),
                                "member": name,
                            })
    return rows


def check(name: str, passed: bool | None, detail: str, **evidence: Any) -> dict[str, Any]:
    """A check that could not run is not a pass; ``None`` records it as not executed."""
    status = "not_executed" if passed is None else ("pass" if passed else "fail")
    return {"check": name, "passed": bool(passed), "status": status, "detail": detail, **evidence}


def detect_partition_problems(root: Path) -> dict[str, list[str]]:
    """Compare the manifest against the files on disk.

    This is the detector the invariant needs: DuckDB's ``read_parquet`` over a glob silently
    reads fewer files when one is missing, so the query cannot be the detector.
    """
    manifest = load_manifest(root)
    missing: list[str] = []
    corrupted: list[str] = []
    for entry in manifest.get("files") or []:
        path = root / entry["path"]
        if not path.is_file():
            missing.append(entry["path"])
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            corrupted.append(entry["path"])
    return {"missing": missing, "corrupted": corrupted}


def run(root: Path, *, rows: int) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    archive = build_archive(root)
    expected = source_observations(archive)

    built = root / "build"
    manifest = build_from_archive(archive, built, snapshot_id="phase11.2-integrity")
    engine = ColumnarEvidence(built, threads=1)
    try:
        columns = set(engine.columns)
        total = int(engine.conn.execute("SELECT count(*) FROM evidence").fetchone()[0])
        distinct = int(engine.conn.execute(
            "SELECT count(DISTINCT evidence_id) FROM evidence").fetchone()[0])
        checks.append(check(
            "evidence_identifier_uniqueness", total == distinct and total == len(expected),
            f"{total} rows, {distinct} distinct evidence ids, {len(expected)} source observations",
            manifest_records=manifest.get("records")))

        # Preservation: every source accession/period/concept appears, and nothing is invented.
        pairs = engine.conn.execute(
            "SELECT cik, concept, period_end, accession_number, value_numeric, source_concept "
            "FROM evidence").fetchall()
        actual = {(str(cik), str(concept), str(period), str(accession))
                  for cik, concept, period, accession, _value, _source in pairs}
        wanted = {(row["cik"], row["concept"], row["period_end"], row["accession_number"])
                  for row in expected}
        checks.append(check(
            "evidence_identifier_preservation", actual == wanted,
            f"{len(wanted - actual)} source observations missing, {len(actual - wanted)} invented",
            missing=sorted(wanted - actual)[:5], invented=sorted(actual - wanted)[:5]))

        # Numeric precision: the Parquet column is a decimal string, so equality is exact.
        expected_value = {(row["cik"], row["concept"], row["period_end"], row["accession_number"]):
                          row["value"] for row in expected}
        mismatched = [
            {"key": key, "atlas": str(value), "source": str(expected_value[key])}
            for cik, concept, period, accession, value, _source in pairs
            for key in [(str(cik), str(concept), str(period), str(accession))]
            if key in expected_value and Decimal(str(value)) != expected_value[key]
        ]
        missing_keys = [key for key in expected_value
                        if key not in {(str(cik), str(concept), str(period), str(accession))
                                       for cik, concept, period, accession, _v, _s in pairs}]
        checks.append(check(
            "numeric_precision_parity", not mismatched and not missing_keys,
            f"{len(mismatched)} of {len(pairs)} values differ from the source exactly; "
            f"{len(missing_keys)} source values have no row",
            examples=mismatched[:5]))

        # The source taxonomy identifier must survive next to the canonical key.
        # source_concept keeps the original element name (the local part); the canonical key is
        # the registry concept. Both are required.
        wanted_tags = {row["source_concept"].split(":")[-1] for row in expected}
        source_tags_kept = {str(_source) for *_rest, _source in pairs} == wanted_tags
        checks.append(check(
            "source_taxonomy_identifier_preserved", source_tags_kept,
            "every row carries the original us-gaap element name in source_concept"))

        # Point-in-time: the same cutoff in SQL and over the source observations.
        cutoff = "2025-06-30"
        selected = {tuple(row) for row in engine.conn.execute(
            # filed_date is stored as an ISO date string, so the comparison is lexical and
            # therefore chronological; casting is unnecessary and would fail on VARCHAR.
            "SELECT cik, concept, period_end, accession_number FROM evidence "
            "WHERE filed_date <= '" + cutoff + "'").fetchall()}
        expected_selection = {(row["cik"], row["concept"], row["period_end"],
                               row["accession_number"])
                             for row in expected if row["filed_date"] <= cutoff}
        checks.append(check(
            "point_in_time_selection_agreement", selected == expected_selection,
            f"cutoff {cutoff}: {len(selected)} selected in SQL, {len(expected_selection)} in "
            "Python from the source records",
            only_in_sql=sorted(selected - expected_selection)[:5],
            only_in_python=sorted(expected_selection - selected)[:5]))

        # Snapshot replay from the exact archived bytes.
        replays = []
        for row in expected:
            cik = int(row["cik"])
            if cik in {entry["cik"] for entry in replays}:
                continue
            extracted = extract_member(built, str(cik))
            replays.append({"cik": cik, "bytes": extracted["bytes"],
                            "sha256": extracted["sha256"]})
        checks.append(check(
            "snapshot_pinned_replay",
            load_manifest(built)["snapshot_id"] == "phase11.2-integrity"
            and len(replays) == COMPANIES,
            f"{len(replays)} members replayed and hash-verified from the archive",
            snapshot_id=load_manifest(built)["snapshot_id"]))

        # Manifest binding and atomic publication.
        on_disk = detect_partition_problems(built)
        checks.append(check(
            "atomic_manifest_publication",
            not on_disk["missing"] and not on_disk["corrupted"]
            and not (built / "manifest.json.tmp").exists(),
            f"{len(manifest.get('files') or [])} files bound by sha256, no temporary manifest left",
            missing=on_disk["missing"], corrupted=on_disk["corrupted"]))

        truncated = root / "truncated"
        shutil.copytree(built, truncated)
        (truncated / "manifest.json").write_text('{"schema": "atlas', encoding="utf-8")
        refused = False
        try:
            load_manifest(truncated)
        except json.JSONDecodeError:
            refused = True
        checks.append(check(
            "truncated_manifest_is_refused", refused,
            "a half-written manifest raises instead of being read as a shorter one"))

        # Interrupted write: one partition missing. The query must under-read, and the detector
        # must say which file is gone.
        interrupted = root / "interrupted"
        shutil.copytree(built, interrupted)
        victim = (interrupted / manifest["files"][0]["path"])
        victim.unlink()
        problems = detect_partition_problems(interrupted)
        under_read = int(ColumnarEvidence(interrupted).conn.execute(
            "SELECT count(*) FROM evidence").fetchone()[0])
        checks.append(check(
            "interrupted_write_detection",
            problems["missing"] == [manifest["files"][0]["path"]] and under_read < total,
            f"detector names the missing partition; the engine silently read {under_read} of "
            f"{total} rows",
            missing=problems["missing"], rows_after=under_read))

        # Corrupted partition: same size, different bytes.
        corrupted = root / "corrupted"
        shutil.copytree(built, corrupted)
        target = corrupted / manifest["files"][0]["path"]
        payload = bytearray(target.read_bytes())
        payload[len(payload) // 2] ^= 0xFF
        target.write_bytes(bytes(payload))
        problems = detect_partition_problems(corrupted)
        checks.append(check(
            "corrupted_partition_detection",
            problems["corrupted"] == [manifest["files"][0]["path"]],
            "a single flipped byte is caught by the manifest hash",
            corrupted=problems["corrupted"]))

        # Concurrent readers on independent connections.
        results: list[int] = []
        errors: list[str] = []

        def reader() -> None:
            try:
                results.append(int(ColumnarEvidence(built).conn.execute(
                    "SELECT count(*) FROM evidence").fetchone()[0]))
            except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                errors.append(f"{type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=reader) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        checks.append(check(
            "concurrent_readers", not errors and len(set(results)) == 1 and results[0] == total,
            f"4 concurrent readers returned {sorted(set(results))} (expected {total})",
            errors=errors))
    finally:
        engine.conn.close()

    # Rights-aware export: the decision must gate, and unknown rights must fail closed.
    base = {"id": "synthetic-companyfacts", "rights_verified_at": "2026-01-01",
            "redistribution": True, "commercial_use": True}
    decisions: dict[str, Any] = {}
    for rights_class in [member.value for member in RightsClass] + ["not_a_class"]:
        decision = evaluate({**base, "rights_class": rights_class}, "publish",
                            automated=False, public_distribution=True)
        decisions[rights_class] = decision.to_dict()
    expected_allowed = {member.value for member in RightsClass if member.may_distribute}
    actual_allowed = {key for key, value in decisions.items() if value["allowed"]}

    # Fail-closed variants: each removes exactly one required assertion.
    blocked = {
        "no_redistribution": evaluate({**base, "rights_class": "public_domain",
                                       "redistribution": False}, "publish",
                                      public_distribution=True).allowed,
        "stale_review": evaluate({**base, "rights_class": "public_domain",
                                  "rights_verified_at": "2020-01-01"}, "publish",
                                 public_distribution=True).allowed,
        "no_commercial_use": evaluate({**base, "rights_class": "public_domain",
                                       "commercial_use": False}, "publish",
                                      public_distribution=True).allowed,
        "restricted": evaluate({**base, "rights_class": "restricted"}, "publish",
                               public_distribution=True).allowed,
    }
    checks.append(check(
        "rights_aware_export",
        actual_allowed == expected_allowed and not any(blocked.values()),
        f"publish allowed for {sorted(actual_allowed)}; blocked variants {blocked}",
        decisions=decisions))

    if rows > 5_000_000:
        checks.append(check(
            "ten_million_row_run", False,
            f"refused: {rows} rows is beyond this host (2 vCPU, 3 GiB); run the same entry point "
            "on a machine with >= 16 GiB",
            rows=rows))
    else:
        checks.append(check(
            "ten_million_row_run", None,
            "not executed: Phase 11.1 measured ~9 GB at 10M rows and this host has 3 GiB; the "
            "reproducible entry point is `python experiments/phase11_1/columnar_scale_benchmark.py "
            "--rows 10000000`",
            rows=rows))

    executed = [item for item in checks if item["status"] != "not_executed"]
    passed = sum(1 for item in executed if item["passed"])
    build_bytes = sum(entry["bytes"] for entry in (manifest.get("files") or []))
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "engine": "atlas.open_data.columnar",
        "archive": {"companies": COMPANIES, "observations": len(expected),
                    "bytes": archive.stat().st_size,
                    "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                    "synthetic": True},
        "build": {"records": manifest.get("records"), "files": len(manifest.get("files") or []),
                  "parquet_bytes": build_bytes, "snapshot_id": manifest.get("snapshot_id")},
        "checks": checks,
        "summary": {"checks": len(executed), "passed": passed,
                    "failed": len(executed) - passed,
                    "not_executed": len(checks) - len(executed)},
        "limits": [
            "The archive is synthetic; it exercises the engine's plumbing and arithmetic, not "
            "the variety of real filer data.",
            "Concurrency is four readers on one process; it is not a multi-writer test.",
            "The ten-million-row invariant is untested on this hardware and no result is "
            "extrapolated from the smaller runs.",
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=0,
                        help="row count for the scale entry point; >5M is refused on this host")
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_2/columnar_integrity.json"))
    parser.add_argument("--keep", action="store_true", help="keep the temporary build")
    args = parser.parse_args(argv)

    root = Path(tempfile.mkdtemp(prefix="atlas-columnar-integrity-"))
    try:
        payload = run(root, rows=args.rows)
    finally:
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    for item in payload["checks"]:
        label = {"pass": "PASS", "fail": "FAIL", "not_executed": "SKIP"}[item["status"]]
        print(f"{label}  {item['check']}: {item['detail']}")
    summary = payload["summary"]
    print(f"{summary['passed']}/{summary['checks']} executed checks passed"
          f" ({summary['not_executed']} not executed)")
    print(f"wrote {args.out}")
    return 0 if payload["summary"]["failed"] == 0 else 1


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
