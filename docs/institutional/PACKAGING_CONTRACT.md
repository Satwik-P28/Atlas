# Packaging contract

What an Atlas artifact must contain, what it must not contain, and how each rule is checked.
Every statement below is enforced by a test or a script in this repository; where a platform
could not be exercised in this environment, it says so instead of implying certification.

The contract exists because of four defects that all passed the source checkout and failed a
user:

| # | Defect | Why the source tree could not see it | Now enforced by |
| --- | --- | --- | --- |
| 1 | The wheel shipped no dataset registry | `Registry.load()` fell back to `data/open_data/registry.json`, which exists only in a checkout | `tests/test_packaged_artifacts.py::test_the_wheel_ships_the_reviewed_registry_byte_for_byte`, `scripts/verify_dependency_matrix.py` |
| 2 | `atlas.open_data.benchmark` imported the POSIX-only `resource` module at module scope | Linux always has it | `tests/test_open_data_engine.py` (availability), `scripts/verify_dependency_matrix.py` (`peak_rss_field`) |
| 3 | `tests/test_open_data_release.py` imported `yaml`, declared in no extra | every job that ran it also installed `terminal`, which pulls `uvicorn[standard]` → PyYAML | `tests/test_packaging_contract.py::test_pyyaml_is_declared_for_the_tests_that_parse_workflows`, `::test_every_third_party_test_import_is_declared` |
| 4 | `package-data` declared `py.typed`, which did not exist | a pattern that matches nothing fails silently | `tests/test_packaged_artifacts.py::test_every_declared_package_data_pattern_ships_a_member` |

## 1. Distribution contents

The wheel (`atlas_quant-0.2.0b2-py3-none-any.whl`) must contain:

- `atlas/open_data/_data/registry.json`, **byte-identical** (SHA-256) to `data/open_data/registry.json`.
  The reviewed file is the licence source of truth; a second copy that drifts is worse than no copy.
- `atlas/_demo_fixtures/**` — `atlas demo` must run from an installed wheel with no checkout.
- `atlas/_web/**` — the built frontend, so `atlas serve` serves the terminal without Node.
- `*.dist-info/licenses/{LICENSE,NOTICE,THIRD_PARTY_NOTICES.md}` — the Apache-2.0 grant and the
  third-party boundary travel with the bytes.

The wheel must **not** contain:

- bytecode (`.pyc`/`.pyo`), a `tests/` tree, or anything under `data/`.

The sdist must contain `src/atlas/open_data/_data/registry.json`. This is not cosmetic: setuptools
copies `package_data` verbatim into a wheel built from an sdist and never runs
`scripts/build_release_artifacts.py`, so an sdist without the staged registry rebuilds exactly
defect 1 for anyone who installs from source.

### Registry staging

`scripts/build_release_artifacts.py` copies the reviewed registry into the package
(`stage_registry()`), verifies the copy (`verify_staged_registry()`), builds, then removes the
staging directory, which `.gitignore` also excludes. There is one reviewed file; the staged copy
is a build product, never a source of truth.

## 2. Dependency combinations

Seven combinations are installed from the wheel into fresh virtual environments, with
`PYTHONPATH` removed, and exercised with commands that a user would run. The harness is
`scripts/verify_dependency_matrix.py`; the recorded evidence is
`artifacts/phase11_1/dependency_matrix.json`.

| Combination | Must provide | Must not provide | Result |
| --- | --- | --- | --- |
| `base` (no extras) | numpy, tzdata only | fastapi, uvicorn, duckdb, pyarrow, zstandard, pytest, scipy | pass |
| `dev` | pytest, PyYAML | fastapi, uvicorn, duckdb, pyarrow, scipy | pass |
| `terminal` | fastapi, uvicorn, PyYAML | duckdb, pyarrow, zstandard, pytest | pass |
| `open-data` | duckdb, pyarrow, zstandard | fastapi, uvicorn, pytest, scipy | pass |
| `dev+terminal` | pytest, fastapi, uvicorn | duckdb, pyarrow | pass |
| `dev+open-data` | pytest, duckdb, pyarrow | fastapi, uvicorn | pass |
| `sdist` (install from `*.tar.gz`, no extras) | — | fastapi, uvicorn, duckdb, pyarrow, pytest | pass |

Every one of the seven loads the packaged registry (`atlas data list --json` → 57 datasets),
runs `atlas init` and `atlas doctor`, and imports `atlas.open_data.benchmark` without the
optional columnar stack.

`zstandard` is intentionally absent from the `dev+terminal` "must not provide" list: it is a
declared `dev` dependency because the release-packaging tests use it. The first draft of the
matrix asserted otherwise and failed; the expectation was wrong, not the package.

## 3. Optional dependencies must not block unrelated commands

The rule is that an absent optional dependency degrades a capability and never prevents the CLI
from starting. Two consequences are tested:

1. `atlas --help`, `atlas init`, `atlas doctor` and `atlas data list` succeed in a `base`
   installation that has no FastAPI, no DuckDB, no PyArrow and no Zstandard.
2. A benchmark measurement that a platform cannot make is reported as unavailable, not invented:

```json
{"peak_rss_mb": null,
 "peak_rss_unavailable": "peak RSS is not measurable here: this platform has no 'resource' module"}
```

That shape is asserted in every combination (`peak_rss_field` in the matrix report). On Windows
the field is present with a null value and a reason; on POSIX it carries a number. No consumer
of the field has to guess whether a missing key means zero, unknown or broken.

## 4. Package data

`[tool.setuptools.package-data]` may only list patterns that match something. A pattern is a
claim about what ships; `atlas = ["py.typed", ...]` shipped nothing because no
`src/atlas/py.typed` existed, and nothing reported it. The declaration was removed rather than
satisfied by inventing a marker: a PEP 561 marker tells every type checker to trust Atlas's
annotations, and no type check has been run to justify that claim.

## 5. Reproducing

```console
$ python scripts/build_release_artifacts.py            # builds dist/*.whl and *.tar.gz
$ python -m pytest tests/test_packaged_artifacts.py tests/test_packaging_contract.py
$ python scripts/verify_dependency_matrix.py --combo base --dist dist
$ python scripts/verify_dependency_matrix.py --combo dev --dist dist --merge artifacts/phase11_1/dependency_matrix.json
$ python scripts/verify_packaged_install.py --dist dist
```

## 6. What this contract does not establish

- **Windows and macOS execution.** Both were exercised only by hosted CI. This environment has
  a Linux runner, so the matrix above is Linux. The two fixes were validated here by
  reproducing the failing code paths (an installed wheel outside a checkout; `resource`
  simulated as absent), which is evidence about the defect, not a substitute for a Windows run.
- **A published release.** Nothing here uploads anything. Publication requires the reviewed
  `release.yml` path and its SHA-256 gate. A local rebuild rewrites
  `artifacts/release/artifact_manifest.json`, which is the record of the *published* artifacts;
  that file was restored rather than committed over, and the local build's manifest is not committed
  because it describes a dirty tree and changes on every rebuild. The wheel built then was
  1,573,398 bytes against 1,436,904 bytes published, because the bundled frontend was rebuilt, so
  the two are not interchangeable and are not presented as such.
- **PEP 561 typing support.** Not claimed, and no longer declared.
