"""The columnar projection must carry the evidence identity the kernel assigns.

Phase 11.1 left this open: the Parquet projection had no ``evidence_id`` column, so a row could not
be traced back to the evidence record it came from, and the columnar store could not be joined to
the transactional one at all. These tests pin the column and its equality with the kernel's id.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from atlas.ingestion.sec_companyfacts import parse_companyfacts
from atlas.open_data.columnar import COLUMNS, build_from_archive, load_manifest

duckdb = pytest.importorskip("duckdb")


def _companyfacts(cik: int) -> dict:
    return {
        "cik": cik,
        "entityName": f"Identity Test {cik}",
        "facts": {"us-gaap": {"Assets": {"label": "Assets", "units": {"USD": [
            {"end": "2024-12-31", "start": "2024-01-01", "val": 1_000 + cik,
             "accn": f"{cik:010d}-24-000001", "fy": 2024, "fp": "FY", "form": "10-K",
             "filed": "2025-02-15"},
            {"end": "2023-12-31", "start": "2023-01-01", "val": 900 + cik,
             "accn": f"{cik:010d}-23-000001", "fy": 2023, "fp": "FY", "form": "10-K",
             "filed": "2024-02-15"},
        ]}}}},
    }


def _archive(directory: Path) -> Path:
    path = directory / "companyfacts.zip"
    with zipfile.ZipFile(path, "w") as bundle:
        for cik in (900001, 900002):
            bundle.writestr(f"CIK{cik}.json", json.dumps(_companyfacts(cik)))
    return path


@pytest.fixture()
def built(tmp_path: Path) -> Path:
    root = tmp_path / "columnar"
    build_from_archive(_archive(tmp_path), root, snapshot_id="identity", bucket_count=2)
    return root


def test_evidence_id_is_a_declared_column(built: Path) -> None:
    assert COLUMNS[0] == "evidence_id"
    assert "evidence_id" in load_manifest(built)["columns"]


def test_every_row_carries_a_unique_evidence_id(built: Path) -> None:
    connection = duckdb.connect()
    rows = connection.execute(
        "SELECT evidence_id FROM read_parquet(?)", [str(built / "evidence" / "**" / "*.parquet")]
    ).fetchall()
    ids = [row[0] for row in rows]
    assert len(ids) == 4
    assert all(str(value).startswith("EV-") for value in ids)
    assert len(set(ids)) == len(ids)


def test_the_columnar_id_equals_the_kernel_id(built: Path, tmp_path: Path) -> None:
    expected = set()
    with zipfile.ZipFile(_archive(tmp_path)) as bundle:
        for name in bundle.namelist():
            payload = json.loads(bundle.read(name))
            # The build normalises the CIK to ten digits before deriving the issuer id, and the
            # issuer id is part of the identity hash.
            cik = "".join(ch for ch in str(payload["cik"]) if ch.isdigit()).zfill(10)
            parsed = parse_companyfacts(payload, issuer_id=f"CIK{cik}",
                                        source_id="sec_edgar", source_url="fixture://companyfacts")
            expected.update(record.evidence_id for record in parsed.records)
    connection = duckdb.connect()
    actual = {row[0] for row in connection.execute(
        "SELECT evidence_id FROM read_parquet(?)",
        [str(built / "evidence" / "**" / "*.parquet")]).fetchall()}
    assert actual == expected


def test_the_source_tag_survives_next_to_the_canonical_key(built: Path) -> None:
    connection = duckdb.connect()
    pairs = connection.execute(
        "SELECT concept, source_concept FROM read_parquet(?)",
        [str(built / "evidence" / "**" / "*.parquet")]).fetchall()
    assert pairs
    for concept, source in pairs:
        assert concept == "assets"
        assert source == "Assets"
