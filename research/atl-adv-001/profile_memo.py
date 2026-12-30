"""ATL-ADV-001: where one realistic local memo build spends its time.

No optimisation is applied. The phases of ``ResearchMemoService.build`` are measured *inside
one build call* by wrapping the four functions that ``build`` calls, so the phase times and
the total come from the same run and the remainder is attributable: it is the assembly work
(building sections, the manifest and the content hash) plus any call the four wrappers do not
see. ``render_markdown`` and ``save`` are not part of ``build``; they are timed separately and
are labelled as such.

Usage:

    .venv/bin/python scripts/build_terminal_db.py --db var/atlas.db --force
    .venv/bin/python research/atl-adv-001/profile_memo.py --db var/atlas.db --identifier AAPL
"""

from __future__ import annotations

import argparse
import cProfile
import io
import json
import os
import platform
import pstats
import statistics
import sys
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from atlas.research import claims as claim_contract  # noqa: E402
from atlas.research import memo as memo_module  # noqa: E402
from atlas.research.memo import (  # noqa: E402
    ResearchMemoService,
    integrity_report,
    render_markdown,
)
from atlas.storage.db import Database  # noqa: E402

PHASES = ("analyse", "build_claims", "verify_claims", "integrity_report")
EXTERNAL = ("render_markdown", "save")


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


class _Timers:
    """Accumulate milliseconds per wrapped call inside one measured build."""

    def __init__(self) -> None:
        self.total: dict[str, float] = {}

    def wrap(self, name: str, function):
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                elapsed = (time.perf_counter() - start) * 1000
                self.total[name] = self.total.get(name, 0.0) + elapsed

        return wrapper


def measure(service: ResearchMemoService, identifier: str, runs: int) -> dict:
    samples: dict[str, list[float]] = {name: [] for name in (*PHASES, "build_total", *EXTERNAL)}
    remainders: list[float] = []
    equity_class = type(service.equity)
    for index in range(runs):
        timers = _Timers()
        with mock.patch.object(
            equity_class, "analyse", timers.wrap("analyse", equity_class.analyse)
        ), mock.patch.object(
            claim_contract, "build_claims", timers.wrap("build_claims", claim_contract.build_claims)
        ), mock.patch.object(
            claim_contract, "verify_claims", timers.wrap("verify_claims", claim_contract.verify_claims)
        ), mock.patch.object(
            memo_module, "integrity_report",
            timers.wrap("integrity_report", memo_module.integrity_report),
        ):
            start = time.perf_counter()
            memo = service.build(identifier)
            total = (time.perf_counter() - start) * 1000

        for name in PHASES:
            samples[name].append(timers.total.get(name, 0.0))
        samples["build_total"].append(total)
        remainders.append(total - sum(samples[name][-1] for name in PHASES))

        start = time.perf_counter()
        render_markdown(memo)
        samples["render_markdown"].append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        service.save(memo, version=f"0.0.{index + 1}")
        samples["save"].append((time.perf_counter() - start) * 1000)

    medians = {name: _median(values) for name, values in samples.items()}
    medians["assembly_remainder"] = _median(remainders)
    return {
        "median_ms": medians,
        "runs_ms": samples,
        "remainder_ms": remainders,
    }


def profile(service: ResearchMemoService, identifier: str, top: int) -> tuple[str, dict]:
    profiler = cProfile.Profile()
    profiler.enable()
    service.build(identifier)
    profiler.disable()
    buffer = io.StringIO()
    stats = pstats.Stats(profiler, stream=buffer).sort_stats("cumulative")
    stats.print_stats(top)
    buffer.write("\n--- by internal time ---\n")
    stats.sort_stats("tottime").print_stats(10)
    selected: dict[str, dict] = {}
    wanted = ("workspace", "as_of", "issuer_metrics", "peers", "validation.run",
              "from_row", "execute", "fetchall")
    for (filename, line, name), (cc, nc, tt, ct, _callers) in stats.stats.items():
        for key in wanted:
            if key in name or (key == "validation.run" and filename.endswith("validation.py")):
                entry = selected.setdefault(key, {"cumulative_s": 0.0, "calls": 0})
                entry["cumulative_s"] += ct
                entry["calls"] += nc
                break
    return buffer.getvalue(), selected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="var/atlas.db")
    parser.add_argument("--identifier", default="AAPL")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--json", default=None, help="write the measured split here")
    args = parser.parse_args()

    db = Database(args.db, create=False)
    service = ResearchMemoService(db)
    service.build(args.identifier)  # warm-up: page cache, compiled model, source rows

    measured = measure(service, args.identifier, args.runs)
    medians = measured["median_ms"]
    print(f"memo build split for {args.identifier} on {args.db} "
          f"({args.runs} runs, median ms, phases measured inside one build call)")
    for name in (*PHASES, "assembly_remainder", "build_total", *EXTERNAL):
        print(f"  {name:<24} {medians[name]:9.2f}")
    print(f"  {'sum of phases':<24} "
          f"{sum(medians[name] for name in PHASES):9.2f}")
    print("\nper-run remainders (ms): "
          + ", ".join(f"{value:.2f}" for value in measured["remainder_ms"]))

    report, selected = profile(service, args.identifier, args.top)
    print("\ncProfile of one build (cumulative)")
    print(report)

    if args.json:
        document = {
            "script": "research/atl-adv-001/profile_memo.py",
            "identifier": args.identifier,
            "db": args.db,
            "runs": args.runs,
            "method": "phases wrapped with unittest.mock inside one build() call; "
                      "remainder = build_total - sum(phases) of the same run",
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "median_ms": medians,
            "runs_ms": measured["runs_ms"],
            "remainder_ms": measured["remainder_ms"],
            "cprofile_selected": selected,
        }
        Path(args.json).write_text(json.dumps(document, indent=2) + "\n")
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
