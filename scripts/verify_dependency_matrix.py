#!/usr/bin/env python
"""Prove that every declared installation combination works, on the packaged wheel.

Three defects motivated this harness:

1. The wheel shipped no dataset registry, so ``atlas data`` failed for every installed user
   while the source tree passed.
2. ``atlas.open_data.benchmark`` imported the POSIX-only ``resource`` module at module scope,
   so the Windows wheel installed and then could not run open-data benchmarks.
3. ``PyYAML`` was imported by a test but declared nowhere; it worked only where the
   ``terminal`` extra happened to pull it in.

Each combination below is a fresh virtual environment that installs the *built wheel* with
exactly one set of extras and then runs commands with ``PYTHONPATH`` removed. Nothing from the
source checkout can satisfy an import, and an absent optional dependency must not stop a
command that does not need it.

Usage (one combination at a time keeps each run inside a five-minute shell):

    python scripts/verify_dependency_matrix.py --dist dist --combo base --out matrix.json
    python scripts/verify_dependency_matrix.py --dist dist --combo terminal --merge matrix.json

Exit code is 0 only if every expectation held. The JSON report is the evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "atlas.release.dependency_matrix.v2"

#: Optional distributions that each combination must and must not provide.
PRESENT = {
    "base": set(),
    "dev": {"pytest", "yaml"},
    "terminal": {"fastapi", "uvicorn", "yaml"},
    "open-data": {"duckdb", "pyarrow", "zstandard"},
    "dev+terminal": {"pytest", "fastapi", "uvicorn"},
    "dev+open-data": {"pytest", "duckdb", "pyarrow"},
    # Built from the sdist rather than the wheel: setuptools copies package data verbatim, so
    # this is the only combination that proves `pip install atlas_quant-*.tar.gz` ships a
    # registry at all. An sdist install gets no extras.
    "sdist": set(),
}
ABSENT = {
    "base": {"fastapi", "uvicorn", "duckdb", "pyarrow", "zstandard", "pytest", "scipy"},
    "dev": {"fastapi", "uvicorn", "duckdb", "pyarrow", "scipy"},
    "terminal": {"duckdb", "pyarrow", "zstandard", "pytest"},
    "open-data": {"fastapi", "uvicorn", "pytest", "scipy"},
    # zstandard is a declared dev dependency (release-package tests use it), so it is
    # expected here; the open-data extra is the only source of duckdb and pyarrow.
    "dev+terminal": {"duckdb", "pyarrow"},
    "dev+open-data": {"fastapi", "uvicorn"},
    "sdist": {"fastapi", "uvicorn", "duckdb", "pyarrow", "pytest"},
}

PROBE_MODULES = ("fastapi", "uvicorn", "duckdb", "pyarrow", "zstandard", "pytest", "yaml",
                 "scipy", "numpy", "resource")


def venv_bin(environment: Path, name: str) -> Path:
    if os.name == "nt":
        suffix = ".exe" if name in {"python", "atlas"} else ""
        return environment / "Scripts" / f"{name}{suffix}"
    return environment / "bin" / name


def clean_env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if key not in {"PYTHONPATH", "PYTHONHOME", "ATLAS_DB", "ATLAS_OPEN_DATA_ROOT"}}
    env["PYTHONUNBUFFERED"] = "1"
    return env


#: The report is a public artifact and must not record where the build happened. Absolute
#: interpreter paths and the build directory are replaced by placeholders; the interesting part
#: (which distribution and which extras were installed) survives.
_VENV_INTERPRETER = re.compile(r"[^\s\"']*[/\\](?:bin|Scripts)[/\\](python|atlas|pip)(\.exe)?")
_DISTRIBUTION = re.compile(r"[^\s\"']*[/\\]([^/\\\s\"']+\.(?:whl|tar\.gz))")


def public_command(command: Sequence[str]) -> list[str]:
    public: list[str] = []
    for part in command:
        text = _VENV_INTERPRETER.sub(r"<venv>/\1\2", str(part))
        text = _DISTRIBUTION.sub(r"\1", text)
        public.append(text)
    return public


def run(command: Sequence[str], *, cwd: Path, timeout: float = 300.0,
        full: bool = False) -> dict[str, Any]:
    started = time.monotonic()
    completed = subprocess.run(list(command), cwd=cwd, capture_output=True, text=True,
                               env=clean_env(), timeout=timeout)
    step = {
        "command": public_command(command),
        "exit": completed.returncode,
        "duration_s": round(time.monotonic() - started, 2),
        "stdout_tail": completed.stdout[-900:],
        "stderr_tail": completed.stderr[-900:],
        "ok": completed.returncode == 0,
    }
    if full:
        # `atlas data list --json` pretty-prints a payload larger than the tail budget, so the
        # registry check must read the whole stream instead of the last 900 characters.
        step["stdout"] = completed.stdout
    return step


def certify(wheel: Path, combo: str, workdir: Path,
            sdist: Path | None = None) -> dict[str, Any]:
    environment = workdir / "venv"
    venv.EnvBuilder(with_pip=True, clear=True).create(environment)
    python = venv_bin(environment, "python")
    atlas = venv_bin(environment, "atlas")
    if combo == "sdist":
        if sdist is None:
            raise SystemExit("--combo sdist needs an sdist next to the wheel")
        specifier = str(sdist)
    else:
        # pip spells a multi-extra requirement with commas: `wheel[dev,terminal]`.
        specifier = f"{wheel}[{combo.replace('+', ',')}]" if combo != "base" else str(wheel)

    steps: list[dict[str, Any]] = []
    install = run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                   "--quiet", specifier], cwd=workdir, timeout=900)
    install["step"] = f"pip install {(sdist if combo == 'sdist' else Path(wheel)).name}"
    steps.append(install)
    if not install["ok"]:
        return _report(wheel, combo, steps, failed="installation failed")

    probe = run([str(python), "-c",
                 "import importlib.util as u, json;"
                 f"print(json.dumps({{n: bool(u.find_spec(n)) for n in {list(PROBE_MODULES)!r}}}))"],
                cwd=workdir)
    probe["step"] = "module availability"
    available = json.loads(probe["stdout_tail"]) if probe["ok"] else {}
    steps.append(probe)

    # Commands that must work in every combination. `data list` is the packaged-registry
    # check: it loads the registry that used to be missing from the wheel.
    database = workdir / "atlas.db"
    commands = [
        ("atlas --help", [str(atlas), "--help"], False),
        ("atlas init", [str(atlas), "--db", str(database), "init"], False),
        ("atlas doctor", [str(atlas), "--db", str(database), "--json", "doctor"], False),
        ("atlas data list", [str(atlas), "data", "list", "--json"], True),
    ]
    named: dict[str, dict[str, Any]] = {}
    for label, command, full in commands:
        step = run(command, cwd=workdir, full=full)
        step["step"] = label
        steps.append(step)
        named[label] = step

    # An optional dependency that is absent must be reported as unavailable, never raise at
    # import time. This is the Windows `resource` defect expressed as a portable assertion.
    availability = run([str(python), "-c",
                        "import json, atlas.open_data.benchmark as b;"
                        "print(json.dumps({'peak_rss_field': b._peak_rss_field()}))"],
                       cwd=workdir)
    availability["step"] = "benchmark RSS availability"
    availability["policy"] = ("an unavailable measurement is reported as null with a reason, "
                              "never as a number")
    steps.append(availability)

    dataset_count = None
    listing = named.get("atlas data list") or {}
    if listing.get("ok"):
        try:
            dataset_count = json.loads(listing.get("stdout") or listing["stdout_tail"])["count"]
        except (ValueError, KeyError):
            dataset_count = None

    failures: list[str] = []
    for required in PRESENT.get(combo, set()):
        if not available.get(required):
            failures.append(f"{required} should be installed by the {combo} extra but is absent")
    for forbidden in ABSENT.get(combo, set()):
        if available.get(forbidden):
            failures.append(f"{forbidden} should not be installed by {combo} but is present")
    if not probe["ok"]:
        failures.append("the module-availability probe did not run")
    for step in named.values():
        if not step.get("ok"):
            failures.append(f"{step.get('step')} exited {step.get('exit')} outside a checkout")
    if dataset_count is None or dataset_count < 50:
        failures.append(f"the packaged registry did not load ({dataset_count} datasets)")
    field = None
    if availability.get("ok"):
        try:
            field = json.loads(availability["stdout_tail"])["peak_rss_field"]
        except (ValueError, KeyError):
            field = None
    if not isinstance(field, dict) or "peak_rss_mb" not in field:
        failures.append("the benchmark RSS field is not a structured availability record")

    report = _report(wheel, combo, steps, failed=failures[0] if failures else None)
    report["modules"] = available
    report["registry_datasets"] = dataset_count
    report["peak_rss_field"] = field
    report["failures"] = failures
    report["ok"] = not failures
    report["exit_code"] = 0 if report["ok"] else 1
    return report


def _report(wheel: Path, combo: str, steps: list[dict[str, Any]], *,
            failed: str | None) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "wheel": wheel.name,
        "combination": combo,
        "steps": steps,
        "failed_step": failed,
        "ok": failed is None,
        "failures": [],
        "exit_code": 0 if failed is None else 1,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--combo", required=True, choices=sorted(PRESENT))
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--merge", type=Path, default=None,
                        help="existing report whose combinations are preserved")
    parser.add_argument("--keep-workdir", action="store_true")
    args = parser.parse_args(argv)

    dist = args.dist.resolve()
    wheels = sorted(dist.glob("*.whl")) or sorted(dist.rglob("*.whl"))
    sdists = sorted(dist.glob("*.tar.gz")) or sorted(dist.rglob("*.tar.gz"))
    if not wheels or (args.combo == "sdist" and not sdists):
        print(f"no wheel (or sdist) under {dist}", file=sys.stderr)
        return 2

    workdir = Path(tempfile.mkdtemp(prefix=f"atlas-{args.combo}-"))
    try:
        report = certify(wheels[0], args.combo, workdir,
                         sdist=sdists[0] if sdists else None)
    finally:
        if not args.keep_workdir:
            shutil.rmtree(workdir, ignore_errors=True)

    combined: dict[str, Any] = {"schema": SCHEMA, "platform": report["platform"],
                                "python": report["python"], "wheel": report["wheel"],
                                "combinations": {}}
    if args.merge and args.merge.is_file():
        existing = json.loads(args.merge.read_text(encoding="utf-8"))
        combined["combinations"] = existing.get("combinations", {})
    combined["combinations"][args.combo] = report
    combined["generated_at"] = report["generated_at"]
    combined["ok"] = all(item["ok"] for item in combined["combinations"].values())
    ordered = {name: combined["combinations"][name] for name in sorted(combined["combinations"])}
    combined["combinations"] = ordered

    out = args.out or (args.merge or ROOT / "artifacts" / "phase11_1" / "dependency_matrix.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")

    print(f"{args.combo}: {'ok' if report['ok'] else 'FAILED'} "
          f"({report.get('registry_datasets')} datasets)")
    for failure in report["failures"]:
        print(f"  - {failure}")
    for step in report["steps"]:
        print(f"  {'ok  ' if step.get('ok') else 'fail'} {step.get('step')} "
              f"({step.get('duration_s', 0)}s)")
    return int(report["exit_code"])


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    sys.exit(main())
