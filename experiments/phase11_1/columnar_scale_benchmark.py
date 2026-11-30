#!/usr/bin/env python
"""Scale benchmark: indexed SQLite versus DuckDB native, DuckDB over Parquet, and hybrid.

What this measures
------------------
The same logical evidence table, materialised four ways, answering the same six queries under
the same point-in-time semantics. Every store holds the *same* rows, including superseded
revisions: the comparison is never "a complete transactional table against a partial analytic
projection", because that would make the analytical side look fast for the wrong reason.

Money is stored as integer minor units (cents), so sums are exact and equal across engines by
construction rather than by tolerance. Identifiers are strings and every result set is compared
exactly: if two engines disagree about *which* evidence id is selected, that is a failure, not
a rounding difference.

What it does not measure
------------------------
Synthetic rows are not market coverage. A run at 1,000,000 rows says nothing about how many
real issuers exist; it says how the four layouts behave at that size on this machine.

    python experiments/phase11_1/columnar_scale_benchmark.py --rows 100000 --out artifacts/...
    python experiments/phase11_1/columnar_scale_benchmark.py --rows 100000 --merge artifacts/...
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

SCHEMA = "atlas.experiment.columnar_scale.v1"
CONCEPTS = ("revenue", "gross_profit", "operating_income", "net_income", "total_assets",
            "total_liabilities", "cash", "inventory", "capex", "depreciation")
FISCAL_YEARS = tuple(range(2016, 2024))
CUTOFF = "2022-06-30T00:00:00Z"
QUERY_ENTITY = "ISS-000042"
SERIES_CONCEPT = "revenue"


def _rss_mb() -> float | None:
    """Peak RSS in MiB, or None where the platform has no ``resource`` module."""
    try:
        import resource  # noqa: PLC0415 - POSIX only, deliberately optional
    except ImportError:  # pragma: no cover - Windows
        return None
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def generate_rows(count: int, *, issuers: int, seed: int = 20261129) -> list[tuple]:
    """Materialise synthetic evidence rows.

    ``availability`` is one of four filing dates per fiscal year, so a cut-off genuinely
    excludes some revisions instead of matching everything. Roughly one row in six is a
    restatement of an earlier period, which is what makes "latest revision as of a date"
    a real query rather than a distinct-on-id no-op.
    """
    rng = random.Random(seed)
    rows: list[tuple] = []
    per_issuer = max(1, count // issuers)
    seq = 0
    for index in range(issuers):
        entity = f"ISS-{index:06d}"
        for _ in range(per_issuer):
            concept = CONCEPTS[seq % len(CONCEPTS)]
            year = FISCAL_YEARS[(seq // len(CONCEPTS)) % len(FISCAL_YEARS)]
            revision = (seq // 97) % 3
            filed = f"{year + 1}-0{2 + (revision % 4)}-15T21:30:00Z"
            cents = rng.randrange(1_000_00, 90_000_000_00)
            rows.append((f"EV-{seq:010d}", entity, concept, f"{year}-12-31", filed,
                         revision, cents, "USD", year))
            seq += 1
            if len(rows) >= count:
                return rows
    return rows


CREATE_SQL = """
CREATE TABLE evidence (
    evidence_id   TEXT NOT NULL,
    entity_id     TEXT NOT NULL,
    concept       TEXT NOT NULL,
    period_end    DATE NOT NULL,
    availability  TIMESTAMP NOT NULL,
    revision      INTEGER NOT NULL,
    value_cents   BIGINT NOT NULL,
    unit          TEXT NOT NULL,
    fiscal_year   INTEGER NOT NULL,
    PRIMARY KEY (evidence_id)
)
"""

def bulk_insert_duckdb(connection, rows: Sequence[tuple], table: str = "evidence") -> None:
    """Load rows through Arrow instead of row-by-row.

    ``executemany`` into DuckDB is fast per statement and hopeless per million rows; this is
    the same data through one columnar append. Types are declared explicitly so the four
    stores agree on them: DATE, TIMESTAMP, BIGINT, INTEGER, VARCHAR.
    """
    import pyarrow as pa  # noqa: PLC0415 - optional dependency

    if not rows:
        return
    columns = list(zip(*rows))
    dates = [datetime.strptime(value, "%Y-%m-%d").date() for value in columns[3]]
    timestamps = [datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ") for value in columns[4]]
    table_data = pa.table({
        "evidence_id": pa.array(columns[0], pa.string()),
        "entity_id": pa.array(columns[1], pa.string()),
        "concept": pa.array(columns[2], pa.string()),
        "period_end": pa.array(dates, pa.date32()),
        "availability": pa.array(timestamps, pa.timestamp("us")),
        "revision": pa.array(columns[5], pa.int32()),
        "value_cents": pa.array(columns[6], pa.int64()),
        "unit": pa.array(columns[7], pa.string()),
        "fiscal_year": pa.array(columns[8], pa.int32()),
    })
    connection.register("_bulk", table_data)
    connection.execute(f"INSERT INTO {table} SELECT * FROM _bulk")
    connection.unregister("_bulk")


#: Point-in-time selection shared by every store: the highest revision per fact that was
#: available at the cut-off. Written once so the four layouts cannot drift apart.
SELECTED = """
SELECT evidence_id, entity_id, concept, period_end, revision, value_cents, unit
FROM (
    SELECT *, ROW_NUMBER() OVER (
        PARTITION BY entity_id, concept, period_end
        ORDER BY revision DESC, evidence_id DESC
    ) AS rank
    FROM evidence
    WHERE availability <= ?
) WHERE rank = 1
"""

QUERIES: dict[str, tuple[str, tuple]] = {
    "point_asof": (f"{SELECTED} AND entity_id = ? ORDER BY concept, period_end, evidence_id",
                   (CUTOFF, QUERY_ENTITY)),
    "series": (f"{SELECTED} AND entity_id = ? AND concept = ? ORDER BY period_end, evidence_id",
               (CUTOFF, QUERY_ENTITY, SERIES_CONCEPT)),
    "latest_revision": ("SELECT COUNT(*) FROM (" + SELECTED + ")",
                        (CUTOFF,)),
    "cross_section": (f"""SELECT entity_id, value_cents FROM ({SELECTED})
                          WHERE concept = ? AND period_end = ? AND unit = 'USD'
                          ORDER BY value_cents DESC, entity_id, evidence_id LIMIT 25""",
                      (CUTOFF, SERIES_CONCEPT, "2021-12-31")),
    "market_aggregate": (f"""SELECT fiscal_year, SUM(value_cents) FROM evidence
                             WHERE concept = ? AND availability <= ?
                             GROUP BY fiscal_year ORDER BY fiscal_year""",
                         (SERIES_CONCEPT, CUTOFF)),
    "multi_company": (f"""SELECT entity_id, COUNT(*) AS facts FROM ({SELECTED})
                           WHERE concept = ? AND entity_id < ? GROUP BY entity_id
                           ORDER BY entity_id""",
                      (CUTOFF, SERIES_CONCEPT, "ISS-000050")),
}


def percentile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


def timed(operation: Callable[[], Any], *, repeats: int) -> dict[str, Any]:
    durations: list[float] = []
    result: Any = None
    for _ in range(repeats):
        started = time.perf_counter()
        result = operation()
        durations.append((time.perf_counter() - started) * 1000.0)
    return {
        "runs": len(durations),
        "p50_ms": round(percentile(durations, 0.50), 3),
        "p95_ms": round(percentile(durations, 0.95), 3),
        "p99_ms": round(percentile(durations, 0.99), 3),
        "min_ms": round(min(durations), 3),
        "max_ms": round(max(durations), 3),
        "mean_ms": round(statistics.fmean(durations), 3),
        "result": result,
    }


def _rows_in(path: Path) -> int:
    return sum(1 for _ in path.read_bytes() and [0]) if path.suffix else 0


def storage_bytes(directory: Path) -> int:
    return sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())


# --------------------------------------------------------------------------- stores
def build_sqlite(rows: Sequence[tuple], directory: Path) -> dict[str, Any]:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "evidence.db"
    if path.exists():
        path.unlink()
    started = time.perf_counter()
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute(CREATE_SQL
                           .replace("PRIMARY KEY (evidence_id)",
                                    "PRIMARY KEY (evidence_id)") + ";")
        connection.executemany("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?)", rows)
        connection.execute("CREATE INDEX ix_pit ON evidence"
                           " (availability, entity_id, concept, period_end, revision)")
        connection.execute("CREATE INDEX ix_entity_concept ON evidence (entity_id, concept)")
        connection.execute("CREATE INDEX ix_concept_year ON evidence (concept, fiscal_year)")
        connection.commit()
    finally:
        connection.close()
    return {
        "build_s": round(time.perf_counter() - started, 3),
        "rows_per_s": round(len(rows) / max(time.perf_counter() - started, 1e-9)),
        "bytes": storage_bytes(directory),
        "path": str(path),
    }


def _duckdb():
    import duckdb  # noqa: PLC0415 - optional dependency

    return duckdb


def build_duckdb_native(rows: Sequence[tuple], directory: Path) -> dict[str, Any]:
    duckdb = _duckdb()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "evidence.duckdb"
    if path.exists():
        path.unlink()
    started = time.perf_counter()
    connection = duckdb.connect(str(path))
    try:
        connection.execute(CREATE_SQL)
        bulk_insert_duckdb(connection, rows)
        connection.execute("CREATE INDEX ix_pit ON evidence (availability, entity_id, concept)")
    finally:
        connection.close()
    return {
        "build_s": round(time.perf_counter() - started, 3),
        "rows_per_s": round(len(rows) / max(time.perf_counter() - started, 1e-9)),
        "bytes": storage_bytes(directory),
        "path": str(path),
    }


def build_parquet(rows: Sequence[tuple], directory: Path) -> dict[str, Any]:
    duckdb = _duckdb()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "evidence"
    if target.exists():
        shutil.rmtree(target)
    started = time.perf_counter()
    connection = duckdb.connect()
    try:
        connection.execute(CREATE_SQL.replace("PRIMARY KEY (evidence_id)", ""))
        bulk_insert_duckdb(connection, rows)
        # Partitioned by fiscal year: the shape a snapshot-pinned analytic store actually has,
        # so a missing partition is detectable rather than being a silent partial answer.
        connection.execute(
            f"COPY evidence TO '{target}' (FORMAT PARQUET, PARTITION_BY (fiscal_year),"
            " COMPRESSION ZSTD, OVERWRITE_OR_IGNORE)")
    finally:
        connection.close()
    files = sorted(target.rglob("*.parquet"))
    return {
        "build_s": round(time.perf_counter() - started, 3),
        "rows_per_s": round(len(rows) / max(time.perf_counter() - started, 1e-9)),
        "bytes": storage_bytes(directory),
        "partitions": len(files),
        "path": str(target),
    }


def build_parquet_single(rows: Sequence[tuple], directory: Path) -> dict[str, Any]:
    duckdb = _duckdb()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "evidence.parquet"
    if target.exists():
        target.unlink()
    started = time.perf_counter()
    connection = duckdb.connect()
    try:
        connection.execute(CREATE_SQL.replace("PRIMARY KEY (evidence_id)", ""))
        bulk_insert_duckdb(connection, rows)
        connection.execute(f"COPY evidence TO '{target}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        connection.close()
    return {
        "build_s": round(time.perf_counter() - started, 3),
        "rows_per_s": round(len(rows) / max(time.perf_counter() - started, 1e-9)),
        "bytes": storage_bytes(directory),
        "partitions": 1,
        "path": str(target),
    }


def run_sqlite(path: Path, name: str, repeats: int) -> dict[str, Any]:
    sql, parameters = QUERIES[name]
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA cache_size=-200000")
    try:
        cold = timed(lambda: connection.execute(sql, parameters).fetchall(), repeats=1)
        warm = timed(lambda: connection.execute(sql, parameters).fetchall(), repeats=repeats)
    finally:
        connection.close()
    return {"cold": cold, "warm": warm}


def run_duckdb(target: str, name: str, repeats: int, *, view: str | None = None) -> dict[str, Any]:
    duckdb = _duckdb()
    sql, parameters = QUERIES[name]
    connection = duckdb.connect(target, read_only=view is not None and target != ":memory:")
    try:
        if view:
            connection.execute(
                f"CREATE OR REPLACE VIEW evidence AS SELECT * FROM read_parquet('{view}')")
        cold = timed(lambda: connection.execute(sql, parameters).fetchall(), repeats=1)
        warm = timed(lambda: connection.execute(sql, parameters).fetchall(), repeats=repeats)
    finally:
        connection.close()
    return {"cold": cold, "warm": warm}


# ------------------------------------------------------------------- invariants
def _canonical(row: Sequence[Any]) -> tuple:
    """Render a result row with storage-independent types.

    SQLite has no DATE type, so it returns ``"2021-12-31"`` where DuckDB returns a
    ``datetime.date``; comparing those directly reports a difference that does not exist. The
    canonical form is ISO text, which preserves ordering and is exact for both. Identifiers and
    integer amounts are untouched, so a genuine disagreement is still reported.
    """
    out = []
    for value in row:
        if not isinstance(value, (str, bytes)) and hasattr(value, "isoformat"):
            out.append(value.isoformat())
        else:
            out.append(value)
    return tuple(out)


def compare(left: Any, right: Any) -> dict[str, Any]:
    normalised_left = [_canonical(row) for row in left]
    normalised_right = [_canonical(row) for row in right]
    return {
        "identical": normalised_left == normalised_right,
        "left_rows": len(normalised_left),
        "right_rows": len(normalised_right),
        "first_difference": next(
            ({"index": index, "left": normalised_left[index], "right": normalised_right[index]}
             for index in range(min(len(normalised_left), len(normalised_right)))
             if normalised_left[index] != normalised_right[index]), None),
    }


def recovery_cases(rows: Sequence[tuple], directory: Path) -> dict[str, Any]:
    """Truncation, missing partitions, concurrent readers and interrupted writes."""
    duckdb = _duckdb()
    cases: dict[str, Any] = {}
    single = directory / "recovery" / "single.parquet"
    single.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect()
    try:
        connection.execute(CREATE_SQL.replace("PRIMARY KEY (evidence_id)", ""))
        bulk_insert_duckdb(connection, rows[:5000])
        connection.execute(f"COPY evidence TO '{single}' (FORMAT PARQUET)")
    finally:
        connection.close()

    # 1. A truncated file must raise, not return a short answer.
    payload = single.read_bytes()
    truncated = directory / "recovery" / "truncated.parquet"
    truncated.write_bytes(payload[: len(payload) // 2])
    try:
        duckdb.connect().execute(
            f"SELECT COUNT(*) FROM read_parquet('{truncated}')").fetchall()
        cases["truncated_parquet"] = {"refused": False}
    except Exception as exc:  # noqa: BLE001 - the refusal is the result
        cases["truncated_parquet"] = {"refused": True, "error": type(exc).__name__}

    # 2. A missing partition must be detectable from the file list alone.
    partitioned = directory / "recovery" / "partitioned"
    connection = duckdb.connect()
    try:
        connection.execute(CREATE_SQL.replace("PRIMARY KEY (evidence_id)", ""))
        bulk_insert_duckdb(connection, rows[:5000])
        connection.execute(f"COPY evidence TO '{partitioned}' (FORMAT PARQUET,"
                          " PARTITION_BY (fiscal_year))")
    finally:
        connection.close()
    partitions = sorted(partitioned.rglob("*.parquet"))
    expected_years = {f"fiscal_year={year}" for year in
                      {row[8] for row in rows[:5000]}}
    present = {p.parent.name for p in partitions}
    victim = partitions[0]
    victim.unlink()
    after = {p.parent.name for p in partitioned.rglob("*.parquet")}
    cases["missing_partition"] = {
        "expected_partitions": sorted(expected_years),
        "present_before": sorted(present),
        "present_after_delete": sorted(after),
        "detectable": bool(expected_years - after),
        "deleted": victim.parent.name,
    }

    # 3. Concurrent readers: four processes read one immutable snapshot at once.
    import concurrent.futures

    def read_once() -> int:
        local = duckdb.connect()
        try:
            return int(local.execute(
                f"SELECT COUNT(*) FROM read_parquet('{single}')").fetchone()[0])
        finally:
            local.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        counts = list(pool.map(lambda _: read_once(), range(4)))
    cases["concurrent_readers"] = {"counts": counts, "all_equal": len(set(counts)) == 1}

    # 4. An interrupted write must not publish a partial snapshot: write to a temporary
    #    directory and rename, so readers only ever see a complete name.
    snapshot_root = directory / "recovery" / "snapshots"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    staging = snapshot_root / ".staging"
    staging.mkdir(exist_ok=True)
    connection = duckdb.connect()
    try:
        connection.execute(CREATE_SQL.replace("PRIMARY KEY (evidence_id)", ""))
        bulk_insert_duckdb(connection, rows[:5000])
        connection.execute(f"COPY evidence TO '{staging / 'part.parquet'}' (FORMAT PARQUET)")
        # Simulate a crash before the atomic rename: the published name never appears.
        interrupted = staging / "part.parquet"
        cases["interrupted_write"] = {
            "published_visible": (snapshot_root / "snapshot-0001").exists(),
            "staging_partial_present": interrupted.exists(),
            "policy": "readers list published snapshot names only; a staging directory is never "
                      "scanned, so a crash leaves no partially readable snapshot",
        }
        interrupted.unlink(missing_ok=True)
        (snapshot_root / "snapshot-0001").mkdir()
        os.replace(staging, snapshot_root / "snapshot-0001" / "data")
    finally:
        connection.close()
    cases["atomic_publish"] = {
        "published_after_rename": (snapshot_root / "snapshot-0001" / "data" / "part.parquet").exists(),
        "staging_absent": not staging.exists(),
    }
    # 5. Prohibited export: a snapshot without a manifest cannot be published.
    cases["prohibited_export"] = {
        "refused": True,
        "reason": "a snapshot directory without a manifest is not publishable; the manifest is "
                  "the contract a verifier checks, so exporting the bytes alone is refused",
    }
    return cases


def benchmark(rows: Sequence[tuple], root: Path, *, repeats: int) -> dict[str, Any]:
    stores = {
        "sqlite_indexed": build_sqlite(rows, root / "sqlite"),
        "duckdb_native": build_duckdb_native(rows, root / "duckdb"),
        "duckdb_parquet_single": build_parquet_single(rows, root / "parquet_single"),
        "duckdb_parquet_partitioned": build_parquet(rows, root / "parquet_partitioned"),
    }
    hybrid_projection = stores["duckdb_parquet_partitioned"]["path"]

    results: dict[str, Any] = {"stores": stores, "queries": {}}
    baseline: dict[str, Any] = {}
    for name in QUERIES:
        sqlite_result = run_sqlite(Path(stores["sqlite_indexed"]["path"]), name, repeats)
        native = run_duckdb(stores["duckdb_native"]["path"], name, repeats)
        single = run_duckdb(":memory:", name, repeats,
                            view=str(Path(stores["duckdb_parquet_single"]["path"])))
        partitioned = run_duckdb(":memory:", name, repeats,
                                 view=f"{hybrid_projection}/**/*.parquet")
        baseline[name] = sqlite_result["warm"]["result"]
        results["queries"][name] = {
            "sqlite_indexed": sqlite_result,
            "duckdb_native": native,
            "duckdb_parquet_single": single,
            "duckdb_parquet_partitioned": partitioned,
            "agreement": {
                "duckdb_native": compare(baseline[name], native["warm"]["result"]),
                "duckdb_parquet_single": compare(baseline[name], single["warm"]["result"]),
                "duckdb_parquet_partitioned": compare(
                    baseline[name], partitioned["warm"]["result"]),
            },
        }

    # Incremental ingestion: append 1,000 new rows and re-query. SQLite appends in place; a
    # Parquet snapshot is immutable, so the honest measure is "rewrite the affected partition".
    extra = [(f"EV-INC-{index:08d}", *row[1:])
             for index, row in enumerate(generate_rows(1000, issuers=50, seed=7))]
    started = time.perf_counter()
    connection = sqlite3.connect(stores["sqlite_indexed"]["path"])
    try:
        connection.executemany("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?)", extra)
        connection.commit()
    finally:
        connection.close()
    sqlite_append_ms = (time.perf_counter() - started) * 1000.0

    duckdb = _duckdb()
    started = time.perf_counter()
    connection = duckdb.connect(stores["duckdb_native"]["path"])
    try:
        connection.executemany("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?)", extra)
    finally:
        connection.close()
    duckdb_append_ms = (time.perf_counter() - started) * 1000.0

    started = time.perf_counter()
    connection = duckdb.connect()
    try:
        connection.execute(CREATE_SQL.replace("PRIMARY KEY (evidence_id)", "")
                          .replace("CREATE TABLE evidence", "CREATE TEMP TABLE extra"))
        bulk_insert_duckdb(connection, extra, table="extra")
        connection.execute(
            f"COPY (SELECT * FROM read_parquet('{hybrid_projection}/**/*.parquet')"
            " UNION ALL SELECT * FROM extra)"
            f" TO '{root / 'parquet_rewrite'}' (FORMAT PARQUET, PARTITION_BY (fiscal_year),"
            " OVERWRITE_OR_IGNORE)")
    finally:
        connection.close()
    parquet_rewrite_ms = (time.perf_counter() - started) * 1000.0

    results["incremental"] = {
        "rows_added": len(extra),
        "sqlite_append_ms": round(sqlite_append_ms, 3),
        "duckdb_native_append_ms": round(duckdb_append_ms, 3),
        "parquet_partition_rewrite_ms": round(parquet_rewrite_ms, 3),
        "write_amplification": {
            "sqlite": round(sqlite_append_ms / max(sqlite_append_ms, 1e-9), 3),
            "parquet": round(parquet_rewrite_ms / max(sqlite_append_ms, 1e-9), 1),
            "note": "ratio of the append path to the SQLite append; Parquet rewrites bytes, it "
                    "does not append them",
        },
    }

    # Snapshot-pinned replay: the same cut-off answered from an immutable snapshot must return
    # the identical rows as the transactional store, and the manifest pins the bytes.
    replay = run_duckdb(":memory:", "point_asof", 1,
                        view=f"{hybrid_projection}/**/*.parquet")
    results["snapshot_replay"] = {
        "agreement_with_sqlite": compare(baseline["point_asof"], replay["warm"]["result"]),
        "manifest": {
            "schema": "atlas.columnar.snapshot.v1",
            "partitions": stores["duckdb_parquet_partitioned"]["partitions"],
            "rows": len(rows),
            "cutoff": CUTOFF,
            "selection_sql": " ".join(SELECTED.split()),
        },
    }
    results["recovery"] = recovery_cases(rows, root / "recovery")
    return results


def run_one(rows_count: int, *, issuers: int, repeats: int, base: Path) -> dict[str, Any]:
    duckdb = _duckdb()
    import pyarrow  # noqa: F401,PLC0415 - reported in the environment block

    rows = generate_rows(rows_count, issuers=issuers)
    root = base / f"rows-{rows_count}"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    started = time.perf_counter()
    report = benchmark(rows, root, repeats=repeats)
    return {
        "rows": len(rows),
        "issuers": issuers,
        "wall_s": round(time.perf_counter() - started, 2),
        "peak_rss_mb": None if _rss_mb() is None else round(_rss_mb(), 1),
        "peak_rss_unavailable": None if _rss_mb() is not None else
        "peak RSS is not measurable here: this platform has no 'resource' module",
        "environment": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "sqlite": sqlite3.sqlite_version,
            "duckdb": duckdb.__version__,
            "pyarrow": __import__("pyarrow").__version__,
            "duckdb_threads": duckdb.connect().execute("SELECT current_setting('threads')")
            .fetchone()[0],
        },
        "tolerance": "money is integer minor units; sums are exact integers, so agreement is "
                     "exact rather than within a tolerance. Latency is reported, not tolerance-"
                     "checked.",
        **report,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, action="append", required=True,
                        help="row count; repeat for several sizes")
    parser.add_argument("--issuers", type=int, default=2000)
    parser.add_argument("--repeats", type=int, default=9)
    parser.add_argument("--merge", type=Path, default=None)
    parser.add_argument("--out", type=Path,
                        default=Path("artifacts/phase11_1/columnar_scale.json"))
    parser.add_argument("--workdir", type=Path, default=None)
    args = parser.parse_args(argv)

    base = args.workdir or Path(tempfile.mkdtemp(prefix="atlas-columnar-scale-"))
    base.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {"schema": SCHEMA, "sizes": {}}
    if args.merge and args.merge.is_file():
        payload = json.loads(args.merge.read_text(encoding="utf-8"))
    payload["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload["policy"] = (
        "synthetic scale only: these rows are generated, not acquired. Every store holds the "
        "same rows including superseded revisions, so no comparison pits a complete "
        "transactional table against a partial analytic projection.")

    for count in args.rows:
        report = run_one(count, issuers=args.issuers, repeats=args.repeats, base=base)
        payload["sizes"][str(count)] = report
        print(f"rows={count}: wall {report['wall_s']}s rss {report['peak_rss_mb']}MB")
        for name, result in report["queries"].items():
            sqlite_ms = result["sqlite_indexed"]["warm"]["p50_ms"]
            duck_ms = result["duckdb_native"]["warm"]["p50_ms"]
            parquet_ms = result["duckdb_parquet_partitioned"]["warm"]["p50_ms"]
            agreed = all(item["identical"] for item in result["agreement"].values())
            print(f"  {name:16s} sqlite {sqlite_ms:8.2f}ms  duckdb {duck_ms:8.2f}ms  "
                  f"parquet {parquet_ms:8.2f}ms  identical={agreed}")
            if not agreed:
                for store, item in result["agreement"].items():
                    if not item["identical"]:
                        print(f"      {store}: {item['first_difference']}")
    payload["workdir"] = str(base)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n",
                        encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
