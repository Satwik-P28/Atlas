"""ATL-ADV-001: where one realistic local memo build spends its time.

No optimisation is applied. The script measures the phases of ``ResearchMemoService.build``
against a database the project builds from committed fixtures, then prints a cProfile split.
The phase timings use the same public functions ``build`` calls; the remainder between the
sum of the phases and the total build is the memo assembly (sections, manifest, hashing).

Usage:

    .venv/bin/python scripts/build_terminal_db.py --db var/atlas.db --force
    .venv/bin/python research/atl-adv-001/profile_memo.py --db var/atlas.db --identifier AAPL
"""

from __future__ import annotations

import argparse
import cProfile
import io
import json
import pstats
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from atlas.research import claims as claim_contract  # noqa: E402
from atlas.research.memo import ResearchMemoService, integrity_report  # noqa: E402
from atlas.storage.db import Database  # noqa: E402

PHASES = ("analyse", "build_claims", "verify_claims", "integrity_report")


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


def measure(service: ResearchMemoService, identifier: str, runs: int) -> dict:
    db = service.db
    samples: dict[str, list[float]] = {name: [] for name in PHASES}
    samples["build_total"] = []
    samples["render_markdown"] = []
    samples["save"] = []
    remainders: list[float] = []
    for _ in range(runs):
        start = time.perf_counter()
        analysis = service.equity.analyse(identifier)
        samples["analyse"].append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        issued = claim_contract.build_claims(analysis, cutoff=analysis["workspace"]["as_of"])
        samples["build_claims"].append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        verified = claim_contract.verify_claims(db, issued)
        samples["verify_claims"].append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        integrity_report(analysis, verified)
        samples["integrity_report"].append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        memo = service.build(identifier)
        samples["build_total"].append((time.perf_counter() - start) * 1000)

        from atlas.research.memo import render_markdown

        start = time.perf_counter()
        render_markdown(memo)
        samples["render_markdown"].append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        service.save(memo, version=f"0.0.{_ + 1}")
        samples["save"].append((time.perf_counter() - start) * 1000)
        remainders.append(max(0.0, samples["build_total"][-1]
                              - sum(samples[name][-1] for name in PHASES)))
    phases = {name: _median(values) for name, values in samples.items()}
    # The phases and build_total are separate timed calls, so the difference of their medians
    # can be negative by noise. Take the median of each run's own remainder instead.
    phases["assembly_remainder"] = _median(remainders)
    return phases


def profile(service: ResearchMemoService, identifier: str, top: int) -> str:
    profiler = cProfile.Profile()
    profiler.enable()
    service.build(identifier)
    profiler.disable()
    buffer = io.StringIO()
    stats = pstats.Stats(profiler, stream=buffer).sort_stats("cumulative")
    stats.print_stats(top)
    buffer.write("\n--- by internal time ---\n")
    stats.sort_stats("tottime").print_stats(10)
    return buffer.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="var/atlas.db")
    parser.add_argument("--identifier", default="AAPL")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--json", default=None, help="write the measured split here")
    args = parser.parse_args()

    db = Database(args.db, create=False)
    service = ResearchMemoService(db)
    service.build(args.identifier)  # warm-up: page cache, compiled model, source rows

    split = measure(service, args.identifier, args.runs)
    print(f"memo build split for {args.identifier} on {args.db} "
          f"({args.runs} runs, median ms)")
    for name, value in split.items():
        print(f"  {name:<24} {value:9.2f}")

    total = split["build_total"] or 1.0
    print("\nshare of build_total (separate timed calls; shares can exceed 100% by noise)")
    for name in (*PHASES, "assembly_remainder"):
        print(f"  {name:<24} {100.0 * split[name] / total:8.1f}%")

    print("\ncProfile of one build (cumulative)")
    print(profile(service, args.identifier, args.top))

    if args.json:
        Path(args.json).write_text(json.dumps({"identifier": args.identifier,
                                               "db": args.db,
                                               "runs": args.runs,
                                               "split_ms": split}, indent=2) + "\n")
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
