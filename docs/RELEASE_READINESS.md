# Release readiness — v0.3.0-beta.1

Registry decision: **READY FOR EXPERIMENTAL PUBLIC PREVIEW**.
Publication verdict: **PUBLIC RELEASE PUBLISHED — PRERELEASE, EXPERIMENTAL**.

| Item | Value |
|---|---|
| Release | <https://github.com/Satwik-P28/Atlas/releases/tag/v0.3.0-beta.1> |
| PyPI | <https://pypi.org/project/atlas-quant/0.3.0b1/> (trusted-publishing run `46509249667`) |
| Landing page | <https://satwik-p28.github.io/Atlas/> |
| Certification commit | `1dd88f93940147c0ee715263fce5b0d2e0e25aad` (hosted CI `46508809489`, 14/14) |
| Artifact build commit | `f27baf5fc958f05ace0d963f37068b83fe031a18` (hosted CI `46507214192`, 14/14) |
| Published `main` | `f54716842aa7d0474bd87f728d63abc19e6056da` (hosted CI `46509494405`, 14/14) |
| Previous release (preserved) | <https://github.com/Satwik-P28/Atlas/releases/tag/v0.2.0-beta.2> |

The machine-readable registry is [RELEASE_GATES.json](RELEASE_GATES.json); this page is its
human-readable form. No readiness percentage is computed: a passing gate never compensates for a
blocking one.

This release promotes the stable institutional infrastructure from Phases 11 through 11.3 and the
Phase 11.6 filing resolver. It deliberately excludes the experimental natural-language financial
query compiler, compositional query execution, semantic registry, source-anchored receipts, CDG
integration, model-based query planning and every FinanceBench-derived artefact and accuracy claim.

The artifacts are built from the release candidate commit
`f27baf5fc958f05ace0d963f37068b83fe031a18` (the merged public main). The certification commit that
follows is metadata only: it changes `docs/` and `artifacts/release/`, neither of which is inside the
wheel or the sdist. The historical beta.2 records are preserved as
[RELEASE_GATES_v0.2.0-beta.2.json](RELEASE_GATES_v0.2.0-beta.2.json),
[RELEASE_READINESS_v0.2.0-beta.2.md](RELEASE_READINESS_v0.2.0-beta.2.md) and
[RELEASE_NOTES_v0.2.0-beta.2.md](RELEASE_NOTES_v0.2.0-beta.2.md).

## Gate-by-gate

| Gate | State | Evidence |
|---|---|---|
| Financial correctness | **PASS** | Real filing journey (Apple FY2026 10-K, accession 0000320193-26-000026): 45/45 acceptance steps; certificates independently re-verified. Unchanged code path, re-run in the suite and hosted CI. |
| Historical integrity | **PASS** | Availability precision is reported (unknown/date/exact), modelled bounds are labelled, and cutoffs exclude rather than back-fill. |
| Security | **PASS** | SQL interpolation inventory complete; bounded resource audit; dependency scan; no secrets in the tree. Public-clone audit found no secret-like path or content. |
| Packaged installation | **PASS** | `scripts/verify_packaged_install.py` installed the released wheel into a fresh virtualenv with `PYTHONPATH` removed and ran init, doctor, demo, serve `/api/health` and the MCP handshake: all six steps exited 0. Hosted CI ran the packaged wheel on ubuntu, macOS and Windows. |
| Flagship workflow | **PASS** | Real-filing journey including memo, PDF, structured export and MCP agreement. |
| Research reproducibility | **PASS** | The DCF reference model and the FEC operators state the same mid-year convention, pinned by `tests/test_dcf_convention.py`. Committed Phase 11 artefacts state their measurement conditions; the unrun 10M benchmark is not reported. |
| Artifact integrity | **PASS** | Two independent builds of the wheel and sdist from `f27baf5` are byte-identical. The packaged registry is byte-identical to the reviewed registry and verified inside both archives. |
| Documentation accuracy | **PASS** | Version `0.3.0b1` is consistent everywhere; limitations name the unrun and unpublished work; no benchmark accuracy claim is made. A post-publication audit on 2026-11-30 corrected the CI job count (14, not 15), the MCP tool count in the quickstart, the schema version and wheel names in the verification guide, and the platform matrix; links in the audited documents resolve. |
| MCP interoperability | **PASS** | 17 tools discovered over stdio from a base install with no extras; protocol `2024-11-05`; a tool call returned structured JSON; read-only by default. |
| Browser certification | **PASS** | Certification journey passed on Chromium, Firefox and WebKit in hosted CI run `46507214192`. |
| Performance | **PASS** | Phase 10.4 baselines unchanged; bounded resource audit unchanged. The open-data columnar benchmark reports 100k and 1M rows only. |
| Data redistribution rights | **PASS** | Clean clone of the public repository (1,294 files): no restricted vendor paths, no secret-like paths or content. Wheel, sdist and sanitized source archive contain no restricted vendor data. |
| Historical exposure remediation | **PASS** | Public history at `f27baf5` has zero restricted vendor paths reachable and `history_exposed: false`. The development history remains private; nothing was rewritten. |
| Software licensing | **PASS** | Apache-2.0, `Copyright 2026 Satwik Peddireddi`; LICENSE, NOTICE and THIRD_PARTY_NOTICES ship in the wheel and sdist. |
| Third-party notices | **PASS** | Python and bundled npm obligations reproduced in THIRD_PARTY_NOTICES.md and docs/DEPENDENCY_LICENSES.json. |
| Authorised publication destination | **PASS** | `Satwik-P28/Atlas` public with Pages; `Satwik-P28/Atlas-development` private archive; PyPI trusted publishing for `atlas-quant`. |
| Independent human evaluation | **NOT RUN** | No external evaluators; no claim depends on it. |
| External usability | **NOT RUN** | Package prepared; zero participants; no fabricated results. |
| Adoption | **NOT RUN** | No adoption measurement exists. |
| External contributions | **NOT APPLICABLE** | No third-party contributor commits. |

## Artifacts

| Artifact | Bytes | SHA-256 |
|---|---|---|
| `atlas_quant-0.3.0b1-py3-none-any.whl` | 1,598,747 | `d2c9a3bbf71a0cf22557b3e8aa6d856a76751320db191034531bc4aed1bf0ba7` |
| `atlas_quant-0.3.0b1.tar.gz` | 1,730,093 | `fba3f73cdbff5d1d05c4191258dfc7727d00f5e42a7253dd03bc838814a88d69` |
| `atlas-source-HEAD-sanitized.tar.gz` | 34,835,997 | `986cea3bac292d2a70e98722c48dc9b04d316e75dac2a6f42ac7b060f77532d8` |
| `sbom.cdx.json` | 8,087 | `942bdd7090d59cfe8749b0c31264895b531405326d78415abba4e6aa29f7867a` |

`SHA256SUMS` covers all four checksummed assets and is attached to the release. Hashes are not
signatures or attestations.

## Post-publication verification (2026-11-30)

- **PyPI serves the certified bytes.** The files listed by
  <https://pypi.org/pypi/atlas-quant/0.3.0b1/json> report wheel
  `d2c9a3bbf71a0cf22557b3e8aa6d856a76751320db191034531bc4aed1bf0ba7` (1,598,747 bytes) and sdist
  `fba3f73cdbff5d1d05c4191258dfc7727d00f5e42a7253dd03bc838814a88d69` (1,730,093 bytes) — identical to
  the GitHub release assets and to the table above.
- **Release assets match the registry.** All five attachments are present, and GitHub's own
  per-asset digests equal the certified SHA-256 values.
- **Pages is live.** `https://satwik-p28.github.io/Atlas/` returns HTTP 200 and names
  `v0.3.0-beta.1`; deploy `46509492165` succeeded at `f547168`.
- **Main CI is green after publication.** Run `46509494405` at `f547168` passed 14/14 jobs, including
  the packaged wheel on Ubuntu, macOS and Windows.
- **Quickstart re-run from PyPI.** `atlas-quant[terminal]==0.3.0b1` installs into a fresh Python
  3.12 virtualenv; `init` reports schema 17, `doctor` reports `integrity ok`, `demo` exits 0, and
  `/api/health` reports `release_version 0.3.0b1`.

### PyPI publishing warnings — no remediation required for this release

The upload log records two metadata warnings for each distribution: `long_description` and
`long_description_content_type` missing (`PASSED with warnings`). `pyproject.toml` declares no
`readme`, so the PyPI project page shows the one-line summary but no README body. The upload was not
rejected and the published bytes are the certified ones.

Remediation would mean adding `readme = "README.md"` to `pyproject.toml`, which changes the wheel
metadata and therefore requires new artifacts. It is deferred to the next release instead of being
retro-fitted, because re-uploading is impossible for an existing version and rebuilding would break
the hash identity recorded here. The separate "Node.js 20 is deprecated" build-log warning concerns
`actions/checkout` on GitHub's runners and has no effect on the package.

## Verification at the candidate

- Hosted CI `46507214192` at `f27baf5`, `46508809489` at `1dd88f9` and `46509494405` at `f547168`:
  14/14 jobs passed in each, including the packaged wheel on
  ubuntu-latest, macos-latest and windows-latest, the open-data clean installation, and the
  Chromium/Firefox/WebKit certification journeys.
- Open-data validation `46507214048` and acquisition `46507214169` passed at the same commit.
- Local backend suite: 1,548 passed, 15 skipped, 0 failed. Frontend: 64 tests, typecheck and
  production build passed.
- The 15 skips are optional-extra or network gates declared in the suite, not suppressed failures.

## What is deliberately not claimed

- Institutional accuracy, broad market coverage, or independent financial-QA validation.
- Independent human evaluation, external usability or adoption.
- XBRL US DQC rule execution (not run) and a 10M-row columnar measurement (not run).
- A published or restored bulk open-data release.
- Byte identity across different interpreters, setuptools or zlib versions.
- Signing or attestation of the artifacts.
