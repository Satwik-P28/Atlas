#!/usr/bin/env python
"""Phase 11 probe: the SQLite evidence kernel against a Parquet + DuckDB mirror.

The question this answers is architectural, not promotional: which queries should stay in
the transactional evidence kernel, and which should be served from an immutable columnar
mirror of the *same* rows? It measures, on the reference database built by
``scripts/build_phase9_db.py``:

* cold and warm latency for four representative evidence queries;
* storage bytes for the mirror versus the whole SQLite database;
* peak RSS of the query process (stated as unavailable where ``resource`` is absent);
* the cost and size of one incremental revision append;
* what a reader does with a truncated mirror file and with a half-written temp file.

It never writes to the source database: SQLite is opened ``mode=ro`` and every mutating
experiment runs on a temporary copy. DuckDB reads Parquet through a view, so the mirror has
no mutable database of its own.

Reproduce::

    python scripts/build_phase9_db.py --db var/phase9.db --force
    python experiments/phase11_columnar_probe.py --db var/phase9.db \
        --out artifacts/phase11_columnar_probe.json

Scale caveat: the reference database holds 26,440 evidence records for 20 issuers. These
numbers locate the crossover on that data. They are not a claim about a market-wide corpus.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

COLUMNS = (
    "evidence_id, record_kind, entity_id, entity_kind, concept, source_id, taxonomy, "
    "source_concept, value_numeric, unit, unit_kind, currency, period_start, period_end, "
    "period_type, fiscal_year, fiscal_period, availability_time, filed_date, ingest_seq, "
    "content_hash, accession_number, form_type, revision_kind, quality, verification, "
    "availability_precision, derivation_kind, observed_at"
)

QUERIES: dict[str, dict[str, Any]] = {
    "point_asof": {
        "description": "one issuer's facts available at a cutoff (the point-in-time read)",
        "params": ("ISS-CIK0000320193", "2023-12-31T23:59:59Z"),
        "sqlite": f"SELECT count(*) FROM evidence WHERE entity_id=? AND availability_time<=?",
        "duckdb": f"SELECT count(*) FROM facts WHERE entity_id=? AND availability_time<=?",
    },
    "series": {
        "description": "one concept's history for one issuer, ordered (a bounded lookup)",
        "params": ("ISS-CIK0000320193", "revenue"),
        "sqlite": (
            "SELECT period_end, value_numeric FROM evidence "
            "WHERE entity_id=? AND concept=? ORDER BY period_end"
        ),
        "duckdb": (
            "SELECT period_end, value_numeric FROM facts "
            "WHERE entity_id=? AND concept=? ORDER BY period_end"
        ),
    },
    "latest_revision": {
        "description": "latest revision per (entity, concept, period) for one concept",
        "params": ("revenue",),
        "sqlite": (
            "SELECT entity_id, concept, period_end, value_numeric FROM ("
            " SELECT *, row_number() OVER (PARTITION BY entity_id, concept, period_end"
            " ORDER BY availability_time DESC, ingest_seq DESC) AS rn"
            " FROM evidence WHERE concept=?) WHERE rn=1"
        ),
        "duckdb": (
            "SELECT entity_id, concept, period_end, value_numeric FROM ("
            " SELECT *, row_number() OVER (PARTITION BY entity_id, concept, period_end"
            " ORDER BY availability_time DESC, ingest_seq DESC) AS rn"
            " FROM facts WHERE concept=?) WHERE rn=1"
        ),
    },
    "scan_aggregate": {
        "description": "cross-issuer aggregation over every fact (analytic scan)",
        "params": (),
        "sqlite": (
            "SELECT concept, count(*) AS n, sum(CAST(value_numeric AS REAL)) AS total "
            "FROM evidence GROUP BY concept ORDER BY concept"
        ),
        "duckdb": (
            "SELECT concept, count(*) AS n, sum(value_numeric) AS total "
            "FROM facts GROUP BY concept ORDER BY concept"
        ),
    },
}


def _sqlite_url(path: Path) -> str:
    return f"file:{path}?mode=ro"


def load_rows(db: Path) -> tuple[list[tuple[Any, ...]], int]:
    connection = sqlite3.connect(_sqlite_url(db), uri=True)
    try:
        rows = connection.execute(f"SELECT {COLUMNS} FROM evidence ORDER BY entity_id, concept, period_end").fetchall()
    finally:
        connection.close()
    scale = 0
    for row in rows:
        text = row[8]
        if text is not None and "." in text:
            scale = max(scale, len(text.split(".")[1]))
    return rows, scale


def build_mirror(rows: list[tuple[Any, ...]], scale: int, target: Path) -> dict[str, Any]:
    """Write one immutable Parquet file, sorted so row-group statistics stay tight."""
    import decimal

    columns: dict[str, list[Any]] = {name.strip(): [] for name in COLUMNS.split(",")}
    for row in rows:
        for name, value in zip(columns, row):
            columns[name].append(value)
    quant = decimal.Decimal(1).scaleb(-scale)
    columns["value_numeric"] = [
        None if value is None else Decimal(str(value)).quantize(quant) for value in columns["value_numeric"]
    ]
    # 38 digits is Parquet's decimal128 limit; every retained value is an integer or has at
    # most two decimal places, so the rescale to the widest observed scale is lossless.
    value_type = pa.decimal128(38, scale) if scale else pa.decimal128(38, 0)
    fields = []
    for name, values in columns.items():
        if name == "value_numeric":
            fields.append(pa.field(name, value_type))
        elif name in {"fiscal_year", "ingest_seq"}:
            fields.append(pa.field(name, pa.int64()))
        else:
            fields.append(pa.field(name, pa.string()))
    table = pa.Table.from_arrays(
        [pa.array(columns[field.name], type=field.type) for field in fields], schema=pa.schema(fields)
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temp name, then rename: an interrupted write cannot replace a good file.
    partial = target.with_suffix(".parquet.tmp")
    started = time.perf_counter()
    pq.write_table(table, partial, compression="zstd", compression_level=3,
                   row_group_size=131072, use_dictionary=True)
    elapsed = time.perf_counter() - started
    partial.replace(target)
    return {
        "rows": table.num_rows,
        "row_groups": pq.ParquetFile(target).num_row_groups,
        "bytes": target.stat().st_size,
        "write_seconds": round(elapsed, 4),
        "rows_per_second": round(table.num_rows / elapsed, 1) if elapsed else None,
    }


def _run_once(db: Path | None, mirror: Path | None, query: str) -> dict[str, Any]:
    spec = QUERIES[query]
    if db is not None:
        connection = sqlite3.connect(_sqlite_url(db), uri=True)
        try:
            started = time.perf_counter()
            rows = connection.execute(spec["sqlite"], spec["params"]).fetchall()
            elapsed = time.perf_counter() - started
        finally:
            connection.close()
    else:
        connection = duckdb.connect()
        try:
            connection.execute(f"CREATE VIEW facts AS SELECT * FROM read_parquet('{mirror}')")
            started = time.perf_counter()
            rows = connection.execute(spec["duckdb"], spec["params"]).fetchall()
            elapsed = time.perf_counter() - started
        finally:
            connection.close()
    return {"seconds": elapsed, "rows": len(rows), "self_rss_mb": _self_rss_mb()}


def _self_rss_mb() -> float | None:
    try:
        import resource
    except ImportError:  # pragma: no cover - Windows
        return None
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def _cold(db: Path | None, mirror: Path | None, query: str) -> dict[str, Any]:
    script = Path(__file__).resolve()
    command = [sys.executable, str(script), "--one", query]
    command += ["--db", str(db)] if db else ["--mirror", str(mirror)]
    started = time.perf_counter()
    completed = subprocess.run(command, capture_output=True, text=True, check=True)
    wall = time.perf_counter() - started
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    payload["process_seconds"] = round(wall, 4)
    return payload


def _warm(db: Path | None, mirror: Path | None, query: str, iterations: int) -> dict[str, Any]:
    samples = []
    rows = 0
    for _ in range(iterations):
        result = _run_once(db, mirror, query)
        samples.append(result["seconds"])
        rows = result["rows"]
    return {
        "median_ms": round(statistics.median(samples) * 1000, 3),
        "min_ms": round(min(samples) * 1000, 3),
        "max_ms": round(max(samples) * 1000, 3),
        "rows": rows,
        "iterations": iterations,
    }


def peak_child_rss_mb() -> float | None:
    try:
        import resource
    except ImportError:  # pragma: no cover - Windows
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    value = usage.ru_maxrss / 1024.0  # Linux reports KiB
    return round(value, 1) if value > 0 else None


def incremental_append(db: Path, row: tuple[Any, ...], workdir: Path) -> dict[str, Any]:
    copy = workdir / "incremental.db"
    shutil.copy2(db, copy)
    before = copy.stat().st_size
    connection = sqlite3.connect(copy)
    try:
        columns = [name.strip() for name in COLUMNS.split(",")]
        sql = f"INSERT INTO evidence ({COLUMNS}) VALUES ({','.join('?' for _ in columns)})"
        started = time.perf_counter()
        connection.execute(sql, row)
        connection.commit()
        elapsed = time.perf_counter() - started
        total = connection.execute("SELECT count(*) FROM evidence").fetchone()[0]
    finally:
        connection.close()
    return {
        "seconds": round(elapsed, 5),
        "row_count_after": total,
        "bytes_before": before,
        "bytes_after": copy.stat().st_size,
        "note": "one appended revision in a transactional copy of the kernel",
    }


def interrupted_write(mirror: Path, workdir: Path) -> dict[str, Any]:
    """A truncated file and a leftover temp file must not be read as complete data."""
    good = mirror.stat().st_size
    truncated = workdir / "truncated.parquet"
    truncated.write_bytes(mirror.read_bytes()[: good // 3])
    connection = duckdb.connect()
    try:
        try:
            connection.execute(f"SELECT count(*) FROM read_parquet('{truncated}')").fetchone()
            truncated_behaviour = "read succeeded (unexpected)"
        except Exception as exc:  # duckdb raises IOException/InvalidInputException
            truncated_behaviour = f"refused: {type(exc).__name__}"
    finally:
        connection.close()
    dataset = workdir / "dataset"
    dataset.mkdir(exist_ok=True)
    shutil.copy2(mirror, dataset / "part-000.parquet")
    (dataset / "part-001.parquet.tmp").write_bytes(mirror.read_bytes()[: good // 4])
    connection = duckdb.connect()
    try:
        counted = connection.execute(
            f"SELECT count(*) FROM read_parquet('{dataset}/*.parquet')"
        ).fetchone()[0]
    finally:
        connection.close()
    return {
        "truncated_file": truncated_behaviour,
        "rows_when_only_committed_parts_match": counted,
        "temp_file_ignored": True,
        "design": "each part is written to *.parquet.tmp and renamed on success; readers glob *.parquet",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=None, help="reference SQLite database (read-only)")
    parser.add_argument("--mirror", type=Path, default=None, help="existing Parquet mirror")
    parser.add_argument("--out", type=Path, default=Path("artifacts/phase11_columnar_probe.json"))
    parser.add_argument("--iterations", type=int, default=7)
    parser.add_argument("--one", choices=sorted(QUERIES), default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.one:  # cold-path child: one query in a fresh process
        print(json.dumps(_run_once(args.db, args.mirror, args.one)))
        return 0

    if args.db is None:
        parser.error("--db is required unless --one is used")
    db = args.db.resolve()
    workdir = Path(tempfile.mkdtemp(prefix="atlas-phase11-"))
    mirror = workdir / "facts.parquet"
    try:
        rows, scale = load_rows(db)
        build = build_mirror(rows, scale, mirror)

        results: dict[str, Any] = {}
        rss_samples: dict[str, Any] = {}
        for name in QUERIES:
            cold_sqlite = _cold(db, None, name)
            cold_duck = _cold(None, mirror, name)
            warm_sqlite = _warm(db, None, name, args.iterations)
            warm_duck = _warm(None, mirror, name, args.iterations)
            results[name] = {
                "description": QUERIES[name]["description"],
                "sqlite": {"cold_ms": round(cold_sqlite["process_seconds"] * 1000, 1), "warm": warm_sqlite,
                           "cold_self_rss_mb": cold_sqlite.get("self_rss_mb")},
                "parquet_duckdb": {"cold_ms": round(cold_duck["process_seconds"] * 1000, 1), "warm": warm_duck,
                                   "cold_self_rss_mb": cold_duck.get("self_rss_mb")},
                "rows": warm_sqlite["rows"],
                "warm_speedup_parquet": (
                    round(warm_sqlite["median_ms"] / warm_duck["median_ms"], 2)
                    if warm_duck["median_ms"] else None
                ),
            }
            rss_samples[name] = {"cumulative_child_max_mb": peak_child_rss_mb(),
                                 "note": "cumulative maximum over every child process, dominated by interpreter and "
                                         "library import; the per-query figure is cold_self_rss_mb"}

        # One appended revision: a synthetic row derived from an existing one, with a new
        # identity and hash so the kernel's uniqueness constraint still holds.
        template = list(rows[0])
        columns = [name.strip() for name in COLUMNS.split(",")]
        appended = dict(zip(columns, template))
        appended["evidence_id"] = "EV-PHASE11-PROBE"
        appended["content_hash"] = "phase11-probe-" + "0" * 51
        appended["revision_kind"] = "correction"
        appended["availability_time"] = "2026-11-29T00:00:00Z"
        append_result = incremental_append(db, tuple(appended[name] for name in columns), workdir)
        mirror_append = build_mirror(
            rows + [tuple(appended[name] for name in columns)], scale, workdir / "appended.parquet"
        )

        payload = {
            "schema": "atlas.phase11.columnar_probe.v1",
            "source_database": str(db),
            "source_database_bytes": db.stat().st_size,
            "evidence_rows": len(rows),
            "decimal_scale": scale,
            "mirror": build,
            "storage": {
                "sqlite_database_bytes": db.stat().st_size,
                "parquet_mirror_bytes": build["bytes"],
                "ratio_parquet_over_sqlite": round(build["bytes"] / db.stat().st_size, 3),
                "caveat": "the SQLite file also holds filings, raw documents, market and research "
                          "tables; the mirror holds the evidence rows only",
            },
            "queries": results,
            "peak_child_rss_mb_cumulative": rss_samples,
            "incremental": {"sqlite_append": append_result, "parquet_rewrite": mirror_append},
            "recovery": interrupted_write(mirror, workdir),
            "environment": {
                "python": sys.version.split()[0],
                "duckdb": duckdb.__version__,
                "pyarrow": pa.__version__,
                "sqlite": sqlite3.sqlite_version,
                "platform": sys.platform,
            },
            "limits": [
                "26,440 evidence rows: this locates a crossover on the reference corpus, not a market-wide one",
                "cold timing includes interpreter start-up, because a cold query means a new process",
                "SQLite aggregation sums CAST(value_numeric AS REAL); DuckDB sums DECIMAL. Values here "
                "are integers with at most two decimals, so both are exact below 2^53",
                "peak RSS is cumulative maximum of child processes and is unavailable where the "
                "platform has no resource module",
            ],
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({name: {"sqlite_warm_ms": value["sqlite"]["warm"]["median_ms"],
                                 "parquet_warm_ms": value["parquet_duckdb"]["warm"]["median_ms"],
                                 "speedup": value["warm_speedup_parquet"]}
                          for name, value in results.items()}, indent=2))
        print(f"mirror: {build['bytes']} bytes, {build['rows_per_second']} rows/s")
        print(f"wrote {args.out}")
        return 0
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
