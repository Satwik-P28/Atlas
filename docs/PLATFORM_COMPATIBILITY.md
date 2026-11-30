# Platform compatibility

Verified 2026-11-29 against public CI and local execution. The distinction that matters: a job
passing on a hosted runner is evidence about the *shipped wheel*; running on the author's Linux
container is not evidence about any other platform.

## Verified

| Environment | Status | Evidence |
| --- | --- | --- |
| Ubuntu (hosted runner), Python 3.12 | verified | `Packaged wheel (ubuntu-latest, Python 3.12)` job success in run `46065122358` at `4ec8795`: the same wheel artifact installed into a fresh venv and exercised |
| macOS (hosted runner), Python 3.12 | verified | same run, `Packaged wheel (macos-latest, Python 3.12)` job success |
| Windows (hosted runner), Python 3.12 | **failed at `4ec8795`, fix pending re-run** | `Packaged wheel (windows-latest, Python 3.12)` job failure: `atlas/open_data/benchmark.py` imported the POSIX-only `resource` module at module scope. Optional import added on `research/phase11-institutional`; simulated-absence test passes, hosted re-run not yet executed |
| Linux x86_64 (author container) | verified | backend suite, audits, package round-trip, frontend build |
| Python 3.12 virtualenv | verified | project test runner; wheel install with `[open-data,dev]` |
| SQLite schema v14 | verified | migration tests (`tests/test_phase9_2_migrations.py`) |
| DuckDB / Parquet mirror (open-data extra) | verified on Linux | `experiments/phase11_columnar_probe.py`; DuckDB 1.5.6, PyArrow 26.0.1 |
| Chromium via Playwright (hosted) | verified | `Certification journey (chromium)` job success at `4ec8795` |
| Firefox and WebKit via Playwright (hosted) | passed at `4ec8795`, non-blocking | `Certification journey (firefox)` and `(webkit)` job successes; the workflow treats them as reports, so a future failure would not block a release |
| Node + Vite production build | verified | frontend job at `4ec8795` |

## Not verified

- **Author-side execution on macOS or Windows.** No such runner was available in this environment.
- Native ARM or musl environments.
- Any hosted or multi-tenant deployment: the terminal is a local, single-user application with
  no authentication layer, and `serve` refuses a non-loopback bind unless acknowledged.
- Windows behaviour of the benchmark scripts (`scripts/bench_open_data_*`, packaged separately
  from the application) — they still use `resource` directly and are developer tools, not part of
  the installed application path.

## Runtime characteristics

- Python standard library plus the pinned dependencies in `pyproject.toml`. Atlas compiles no
  native extension of its own.
- SQLite is the system of record. The optional `open-data` extra adds DuckDB, PyArrow and
  Zstandard for the columnar layer; installing without the extra leaves the application working.
- SEC network access is required only to download new payloads; tests and demonstrations run
  offline from committed fixtures.
- The research package is declarative and requires the installed Atlas runtime; it is not a
  standalone executable.
- Windows note: the benchmark module reports `peak_rss_mb: null` with an explicit reason where
  no `resource` module exists. A missing measurement is stated, never reported as zero.
