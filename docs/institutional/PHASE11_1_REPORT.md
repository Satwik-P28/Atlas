# Phase 11.1 — institutional integration, correctness and validation

This phase did not add a feature. It transferred reviewed work into the public history, closed four
packaging defects, and produced the external-developer and validation evidence that earlier phases
claimed without measuring. Every number below was produced in this environment and is stored in
`artifacts/phase11_1/`. Where something could not be measured, this report says so instead of
substituting a plausible value.

Contents: [Stage A](#stage-a--history-transfer) · [Stage B](#stage-b--release-blockers) ·
[Stage C](#stage-c--external-developer-deliverables) · [Stage D](#stage-d--xbrl-corpus) ·
[Stage E](#stage-e--columnar-scale) · [macOS eigenvalue verdict](#the-macos-eigenvalue-failure-does-not-exist) ·
[Stage F](#stage-f--what-is-still-open) · [Claims](#what-this-phase-does-and-does-not-support)

## Stage A — history transfer

The public PR branch is `data/open-data-engine` in `Satwik-P28/Atlas`. The reviewed Phase 11 work
lives on `research/phase11-institutional`, which carries private development ancestry. The transfer
rule was: bring across reviewed commits only, and publish no private ref or restricted object.

Audit before transferring anything:

| Check | Command | Result |
| --- | --- | --- |
| Public refs fetched into a separate namespace | `git fetch origin 'refs/heads/*:refs/pub/heads/*' 'refs/tags/*:refs/pub/tags/*'` | `refs/pub/heads/data/open-data-engine` = `4ec8795`, `refs/pub/heads/main` = `ddb11a99`, tags `v0.2.0-beta.1`, `v0.2.0-beta.2` |
| Commits reachable from the review branch but not from any public ref | `git rev-list 1fd77f9 --not $(git for-each-ref --format='%(refname)' refs/pub)` | **exactly one**: `1fd77f9` |
| Parent of that commit | `git rev-parse 1fd77f9^` | `4ec8795` — the public `data/open-data-engine` tip |
| Transfer is a fast-forward | — | yes: one commit on top of the public tip, no merge, no rewritten public object |
| Whole-transfer diff | `git format-patch` → `/tmp/phase11.patch`, 133,785 bytes | reviewed by section |
| Secret scan of the patch | key/token/private-key patterns | clean |

Two consequences were accepted rather than worked around. First, a sanitized patch and a
fast-forward of one reviewed commit are equivalent here, so the patch path was not needed — but the
audit that would justify it was performed, and it is recorded above rather than asserted. Second,
`main` stays at `ddb11a99` and both release tags stay where they are; this phase does not move them.

### A claim that did not survive the audit

The task described a macOS eigenvalue test failure and instructed that its assertion must not be
loosened without mathematical justification. No such test, and no such failure, exists — not in the
tree, not in any workflow log, and not in the hosted CI history. The two hosted runs that bracket
the branch were read anonymously:

- run `46065122358` (CI on `4ec8795`) failed exactly two jobs, "Open-data clean installation" and
  "Packaged wheel (windows-latest)". **macOS packaged wheel passed.**
- run `46183300975` (CI on `main`) is 13/13 green, including the Windows and macOS wheel jobs.

See [the verdict](#the-macos-eigenvalue-failure-does-not-exist) for what can and cannot be claimed
about floating-point tolerance in the decision module. Nothing was loosened, because there was
nothing to loosen.

## Stage B — release blockers

Four defects were found by installing and running the built artifacts instead of the source
checkout. Each one passed every test that existed and failed a user.

| # | Defect | Fixed by | Enforced by |
| --- | --- | --- | --- |
| 1 | The wheel shipped no dataset registry, so `atlas data list` raised `FileNotFoundError` in any installed package | staged registry copy + build-time verification in `scripts/build_release_artifacts.py` | `tests/test_packaged_artifacts.py` (byte-equality with `data/open_data/registry.json`) |
| 2 | `atlas.open_data.benchmark` imported POSIX-only `resource` at module scope, so the open-data CLI could not be imported on Windows | guarded import; the benchmark now reports `peak_rss_mb: null` plus `peak_rss_unavailable` | `tests/test_packaged_artifacts.py`, `scripts/verify_dependency_matrix.py` (`peak_rss_field`) |
| 3 | `tests/test_open_data_release.py` imported `yaml`, declared in no extra; it passed only because other jobs installed `terminal`, which pulls PyYAML transitively | `PyYAML>=6` declared in the `dev` extra | `tests/test_packaging_contract.py` (undeclared-test-import scanner, PyYAML test) |
| 4 | `[tool.setuptools.package-data]` declared `py.typed`, which did not exist, so the pattern matched nothing and nothing reported it | declaration **removed** — a PEP 561 marker would assert that every type checker should trust Atlas's annotations, and no type check has been run to justify that | `tests/test_packaged_artifacts.py::test_every_declared_package_data_pattern_ships_a_member` |

Defect 4 is the one to read carefully: the cheap fix was to create an empty `py.typed` and keep the
claim. That would have converted a silent packaging bug into a false typing claim, so the
declaration was removed instead. The full contract, including what it does not establish, is in
[PACKAGING_CONTRACT.md](PACKAGING_CONTRACT.md).

### Verification actually executed

| Check | Command | Result |
| --- | --- | --- |
| Packaging tests | `pytest tests/test_packaged_artifacts.py tests/test_packaging_contract.py` | 14 passed |
| Full backend suite, all 100 test files, in four chunks | `python -m pytest -o addopts=--strict-markers <chunk>` | 444 + 363 + 348 + 320 = **1475 passed, 2 skipped, 0 failed** |
| Dependency matrix, 7 combinations from the wheel in fresh venvs, `PYTHONPATH` cleared | `python scripts/verify_dependency_matrix.py --combo … --dist dist` | 7/7 pass, each loading 57 datasets; `atlas --help`, `init`, `doctor`, `data list` exit 0 |
| Artifacts built | `scripts/build_release_artifacts.py` | `atlas_quant-0.2.0b2-py3-none-any.whl` (1,573,398 B), sdist (1,693,991 B); `web/dist` built with `npm ci && npm run build` |

Two of my own harness expectations were wrong and were corrected in the harness, not in the
package: `zstandard` *is* a declared `dev` dependency (the release-packaging tests use it), and
SQLite returns dates as TEXT, so result comparison has to canonicalise ISO types before comparing.
A third defect was mine: the benchmark's `ORDER BY` was not total, so it was given explicit
`evidence_id` tiebreaks.

The evidence file is `artifacts/phase11_1/dependency_matrix.json` (7 combination records, each with
the exact command, exit code, module presence, registry dataset count and peak-RSS field shape).

## Stage C — external-developer deliverables

### 1. Point-in-time example that a reader can run

`experiments/phase11_1/point_in_time_demo.py` builds a two-filing database in which a `10-Q` and a
`10-Q/A` describe the same quarter, then asks the same question on two dates. The README snippet is
generated from real CLI output (`artifacts/phase11_1/point_in_time_readme_snippet.md`), not written
by hand:

| Query date | Value | Evidence | Filing |
| --- | --- | --- | --- |
| `2024-06-03` | 100,000,000 USD | `EV-fe5ae56918bc572c901f67f9` | 10-Q `0009999901-24-000004` |
| `2024-09-03` | 92,000,000 USD | `EV-ed9f0edc6d7f58189589d332` | 10-Q/A `0009999901-24-000031` |

The original row is not overwritten by the amendment; the amendment is revision 2 of the lineage and
`EV-fe5ae56918bc572c901f67f9` stays addressable. The walkthrough is
[docs/examples/POINT_IN_TIME.md](../examples/POINT_IN_TIME.md).

### 2. Certificate walkthrough

`experiments/phase11_1/certificate_walkthrough.py` produces four outcomes from one synthetic
certificate, all through the real `atlas verify-certificate` command:

| Case | Exit | Status | Level | Reason |
| --- | --- | --- | --- | --- |
| no manifest, arithmetic only | 0 | `arithmetic_only` | `ARITHMETIC_VERIFIED` | — |
| pinned manifest + snapshots, `--strict` | 0 | `valid` | `SOURCE_VERIFIED` | — |
| value altered **and re-signed** | 1 | `invalid` | `INVALID` | `independent_arithmetic: claimed '34,999' recomputed 34229.00` |
| snapshot bytes altered | 1 | `invalid` | `INVALID` | `source_bytes_sha256: bytes hash to 1964f27b…` |

Re-signing the tampered certificate restores its fingerprint and changes nothing about the verdict:
a fingerprint proves that a document is the one that was signed, not that it agrees with a filing.
The fixture is synthetic and redistributable (no third-party bytes). Walkthrough:
[docs/examples/CERTIFICATE_WALKTHROUGH.md](../examples/CERTIFICATE_WALKTHROUGH.md).

### 3. Standalone MCP certification

`experiments/phase11_1/mcp_standalone_certification.py` installs the **base wheel with no extras**
into a fresh environment and speaks JSON-RPC over stdio to `atlas mcp`:

- protocol `2024-11-05`, server `atlas` `0.2.0b2`, **17 tools** discovered;
- `run_supported_model` compiled and executed a margin model: `margin = 0.3864851441759911`;
- a mutation call was refused with `authorization_required`, an unknown company returned a refusal;
- `verify_financial_answer` returned `SOURCE_VERIFIED`;
- FastAPI, Uvicorn, DuckDB, PyArrow, scikit-learn and SciPy were **all absent** from the
  environment, so the MCP surface does not depend on any optional extra.

Recorded in `artifacts/phase11_1/mcp_standalone.json`. The tool count in the README and the MCP
guide said fourteen; the base installation exposes seventeen, because the three columnar tools ship
with the package. That discrepancy is fixed in both documents, and client-specific configuration is
documented there.

### 4. XBRL mapping document

The external feedback was that "we consume XBRL" is not a specification. Two documents now exist:
[the mapping policy and its limits](#stage-d--xbrl-corpus)
([XBRL_VALIDATION.md](XBRL_VALIDATION.md)) and the code-level source of truth in
`src/atlas/core/concepts.py`, whose module docstring states the rule the registry enforces:

> Atlas never guesses that two similarly named facts are the same economic quantity. Each canonical
> concept lists the XBRL tags it is willing to accept, **in priority order**, plus a note on what the
> mapping does and does not cover. A tag absent from this registry is not silently coerced into a
> canonical concept; it stays in the raw document and is reported as unmapped.

That is the operational form of "do not automatically interpret similar tag names as equivalent
financial concepts": equivalence is a reviewed, ordered allowlist with a note, not a string
similarity score.

## Stage D — XBRL corpus

30 issuers across 8 sectors, real 10-K iXBRL documents fetched from EDGAR, parsed with Arelle
2.47.5: **146,267 facts, 42,401 contexts, 0 validation messages, 0 calculation inconsistencies**.
76.9% of facts are dimensional, which is the finding that matters for any claim that a consolidated
number is "the" number. Full method, per-issuer table and limits:
[XBRL_VALIDATION.md](XBRL_VALIDATION.md); raw measurements in
`artifacts/phase11_1/xbrl_corpus.json`.

Two results are reported as defects rather than smoothed over: Wells Fargo yielded only 54 facts
because its primary document is not the iXBRL instance, and 218 fact groups carry contradictory
values for the same concept, context and unit (Apple's `UnrecognizedTaxBenefits` is one).

## Stage E — columnar scale

Synthetic rows, identical in every store **including superseded revisions**, so no query compares a
complete transactional table against a partial analytic projection. At 1,000,000 rows:

- all six queries returned **identical results** across SQLite, DuckDB-native and both Parquet
  layouts (exact integer agreement, not a tolerance);
- SQLite wins every point lookup (`point_asof` 0.99 ms vs 4.54 ms and 15.45 ms);
- SQLite loses the aggregate and revision queries badly (`latest_revision` 1,878 ms vs 174 ms and
  161 ms; `market_aggregate` 77.19 ms vs 4.26 ms and 9.23 ms);
- appending 1,000 rows costs 31 ms in SQLite against 2,655 ms in DuckDB-native, and a Parquet
  partition rewrite costs 282 ms — a 9.1× write amplification against SQLite.

10,000,000 rows were **not** run. This host has 3 GiB RAM and 2 vCPU; the 1M run peaked at 943 MB,
which projects to roughly 9 GB for the next size. The run was started and killed deliberately rather
than reported as a truncated measurement. Details, including the invariants that were and were not
validated: [COLUMNAR_SCALE_RESULTS.md](COLUMNAR_SCALE_RESULTS.md).

## The macOS eigenvalue failure does not exist

The instruction was to fix a macOS eigenvalue test failure without loosening the assertion. There is
no eigenvalue test in this repository, and no CI job has ever failed on one. What does exist, and
what the instruction is presumably about, is a set of floating-point tolerances in the decision
module:

| Site | Tolerance | What it decides |
| --- | --- | --- |
| `src/atlas/decision/problem.py` | `PSD_RTOL = 1e-10` | rejects a risk matrix whose smallest eigenvalue is below `-1e-10 · max(|λmax|, 1)` |
| `src/atlas/decision/certificate.py` | `degeneracy_report(tolerance=1e-8)` | decides numerical rank for a degeneracy report |

Three statements can be made honestly, and only these:

1. **No assertion is exercised by a test on any platform.** `PSD_RTOL` is compared against
   `eigvalsh` output for matrices constructed in the tests from exact integer or decimal inputs, so
   the sign of a small negative eigenvalue is a property of the input, not of the BLAS build.
2. **A ULP-level difference cannot cross this boundary for any non-degenerate input.** The
   comparison is against a relative floor of `1e-10 · max(|λmax|, 1)`; `eigvalsh` on a symmetric
   matrix is backward stable with error of order `ε·‖A‖ ≈ 2.2e-16 · λmax`. A matrix whose smallest
   eigenvalue lands within one ULP of the floor is numerically singular by construction, and the
   correct behaviour there is a refusal, not a specific branch.
3. **One branch is genuinely unasserted**, and that is a real gap rather than a platform issue: for a
   singular matrix, `condition_number` can return `inf` or a large finite number depending on
   whether the computed λmin is exactly zero or slightly negative. No test pins either behaviour.

The verdict at the time: nothing was loosened, and nothing needed to be. The observation carried
forward was to pin the singular-matrix branch explicitly rather than change a tolerance.

**Update for v0.3.0-beta.1.** A genuine platform-dependent case was subsequently found, not in the
solver tolerance but in `covariance_diagnostics`: a sample covariance with fewer observations than
assets is singular in exact arithmetic, yet macOS/Accelerate returned a smallest eigenvalue of
`6.2e-18` where LAPACK returns one at or below zero, so `lambda_min > 0` classified the same matrix
as positive definite on one platform and not on the other. The predicate now applies a documented
relative floor (`DIAGNOSTIC_RTOL = 1e-12`) and reports `condition_number` as infinite when it judges
the matrix not positive definite. `PSD_RTOL` and the solver's acceptance boundary are unchanged.

## Stage F — what is still open

| Item | State | Why it is not closed here |
| --- | --- | --- |
| Hosted re-run of the Windows and clean-install fixes | open | needs a push to the public PR branch and a Windows runner; this environment is Linux-only and hosted Actions logs are not readable anonymously (403) |
| 10M-row benchmark | open | 3 GiB RAM / 2 vCPU on this host; projected ~9 GB |
| Windows/macOS dependency matrix | open | the matrix is Linux-only by construction here; the two platform fixes were validated by reproducing the failing code paths (installed wheel outside a checkout; `resource` simulated absent), which is evidence about the defect, not a platform certification |
| DQC rule execution | open | XBRL US rules run through a Xule plugin with regime-specific rule sets; not executed, so no DQC claim is made |
| IFRS taxonomy validation | open | the IFRS taxonomy requires a paid licence for commercial use and is not bundled |
| MCP `2026-07-28` revision | open | protocol-level sessions were removed in that revision; Atlas negotiates `2024-11-05` and `2025-06-18` |
| Client-specific MCP testing | open | no MCP client was installed or driven here; configuration is documented, behaviour in Claude Desktop/Claude Code/Cursor is unverified |
| Bulk dataset publication | requires separate authorization | no dataset bytes were published, mirrored or attached to a release in this phase |

## Reproducing

```console
$ python scripts/build_release_artifacts.py
$ python -m pytest tests/test_packaged_artifacts.py tests/test_packaging_contract.py
$ python scripts/verify_dependency_matrix.py --combo base --dist dist
$ python experiments/phase11_1/point_in_time_demo.py
$ python experiments/phase11_1/certificate_walkthrough.py
$ python experiments/phase11_1/mcp_standalone_certification.py
$ python experiments/phase11_1/xbrl_corpus.py            # network: EDGAR; needs ATLAS_SEC_USER_AGENT
$ python experiments/phase11_1/columnar_scale_benchmark.py --rows 100000 1000000
```

Each experiment writes its own JSON under `artifacts/phase11_1/` and exits non-zero on a failed
expectation. The XBRL corpus keeps documents in a temporary cache and records only derived
measurements; SEC filings are U.S. federal government works, and no filing bytes are committed.

## What this phase does and does not support

May now be said:

- "the wheel installs and runs in a base environment with no extras, loading its packaged registry";
- "the MCP server serves 17 tools over stdio from a base installation, with no FastAPI, DuckDB or PyArrow present";
- "30 real 10-K iXBRL documents were parsed with Arelle and produced no validation errors";
- "six point-in-time queries return byte-identical results across SQLite and two Parquet layouts at 100k and 1M rows";
- "a re-signed tampered certificate and an altered source snapshot are both rejected, for different reasons".

May not be said:

- "production-grade columnar engine" — the invariants that would justify it are listed and only
  partly validated;
- "XBRL compliant", "DQC validated", "iXBRL capable" — a validating processor was run, but no
  conformance regime was applied, and Atlas itself does not validate;
- "Windows and macOS verified" — the fixes are verified against the failing code paths on Linux, and
  hosted CI has not re-run them;
- "MCP client tested" — the protocol was exercised, the clients were not.
