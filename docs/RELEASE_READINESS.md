# Release readiness — v0.3.0-beta.2 (target)

**Current status: PENDING.** This branch prepares `v0.3.0-beta.2` / `0.3.0b2` metadata and release
documents only. The beta.2 wheel and sdist are **not built, certified, tagged or published yet**.
They are built after correctness PRs #88 and #110 merge and the final candidate commit is fixed.

Registry decision (recorded for the published beta.1 artifacts in
[RELEASE_GATES.json](RELEASE_GATES.json)): **READY FOR EXPERIMENTAL PUBLIC PREVIEW**.
Beta.1 publication verdict: **PUBLIC RELEASE PUBLISHED — PRERELEASE, EXPERIMENTAL**.

| Item | Value |
|---|---|
| Target release | `v0.3.0-beta.2` / package `0.3.0b2` — not published |
| Latest published release | <https://github.com/Satwik-P28/Atlas/releases/tag/v0.3.0-beta.1> |
| Latest published PyPI | <https://pypi.org/project/atlas-quant/0.3.0b1/> |
| Landing page | <https://satwik-p28.github.io/Atlas/> (published deploy still names beta.1) |
| Beta.1 certification commit | `1dd88f93940147c0ee715263fce5b0d2e0e25aad` (hosted CI `46508809489`, 14/14) |
| Beta.1 artifact build commit | `f27baf5fc958f05ace0d963f37068b83fe031a18` (hosted CI `46507214192`, 14/14) |
| Beta.1 published `main` | `f54716842aa7d0474bd87f728d63abc19e6056da` (hosted CI `46509494405`, 14/14) |

The machine-readable registry is [RELEASE_GATES.json](RELEASE_GATES.json); this page is its
human-readable form. No readiness percentage is computed: a passing gate never compensates for a
blocking one.

## What this beta is

This is an **experimental beta** and a research system, not an investment product. It carries
forward the stable institutional infrastructure and filing resolver from beta.1. This preparation
adds the package `readme` metadata, beta classifiers and project URL fix, and updates version
references and release documents to `0.3.0b2` / `v0.3.0-beta.2`. No runtime dependency was added.

What verification does **not** guarantee:

- Certificates prove internal arithmetic consistency and source identity, not economic truth or
  financial accuracy. Development tests are not an independent human financial-QA evaluation.
- The demo database and market fixtures include **synthetic** data. Synthetic figures are not real
  company results or market prices.
- Independent human evaluation, external usability, adoption, a bulk open-data release, the 10M-row
  columnar benchmark and XBRL US DQC rule execution are **NOT RUN** or **NOT APPLICABLE**.
- The terminal is unauthenticated and local-only by default.

All existing limitations remain in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Beta.1 gate record (published; kept unchanged)

The following gates were certified for the published beta.1 artifacts. They are **not** claimed for
beta.2 until the final candidate is rebuilt and certified.

| Gate | Beta.1 state | Evidence |
|---|---|---|
| Financial correctness | **PASS** | Real filing journey (Apple FY2026 10-K, accession 0000320193-26-000026): 45/45 acceptance steps; certificates independently re-verified. |
| Historical integrity | **PASS** | Availability precision is reported (unknown/date/exact), modelled bounds are labelled, cutoffs exclude rather than back-fill. |
| Security | **PASS** | SQL interpolation inventory complete; bounded resource audit; dependency scan; no secrets in the tree. |
| Packaged installation | **PASS** | `scripts/verify_packaged_install.py` installed the released beta.1 wheel into a fresh virtualenv with `PYTHONPATH` removed and ran init, doctor, demo, serve `/api/health` and the MCP handshake: all six steps exited 0. |
| Flagship workflow | **PASS** | Real-filing journey including memo, PDF, structured export and MCP agreement. |
| Research reproducibility | **PASS** | The DCF reference model and FEC operators share one mid-year convention, pinned by `tests/test_dcf_convention.py`. |
| Artifact integrity | **PASS** | Two independent beta.1 builds were byte-identical; the packaged registry is byte-identical to the reviewed registry. |
| Documentation accuracy | **PASS** for beta.1 | Beta.1 version `0.3.0b1` was consistent. This branch updates the source to beta.2 and records beta.2 documentation as pending. |
| MCP interoperability | **PASS** | 17 tools over stdio from a base install with no extras. |
| Browser certification | **PASS** | 21-step journey passed on Chromium, Firefox and WebKit in hosted CI. |
| Performance | **PASS** | Phase 10.4 baselines unchanged; bounded resource audit unchanged. |
| Data redistribution rights | **PASS** | Public repository audit found no restricted vendor paths or secret-like content. |
| Historical exposure remediation | **PASS** | Public history has zero restricted vendor paths reachable. |
| Software licensing | **PASS** | Apache-2.0; LICENSE, NOTICE and THIRD_PARTY_NOTICES ship in the wheel and sdist. |
| Third-party notices | **PASS** | Python and bundled npm obligations reproduced in THIRD_PARTY_NOTICES.md and docs/DEPENDENCY_LICENSES.json. |
| Authorised publication destination | **PASS** | `Satwik-P28/Atlas` public; PyPI trusted publishing for `atlas-quant`. |
| Independent human evaluation | **NOT RUN** | No external evaluators; no claim depends on it. |
| External usability | **NOT RUN** | Package prepared; zero participants; no fabricated results. |
| Adoption | **NOT RUN** | No adoption measurement exists. |
| External contributions | **NOT APPLICABLE** | No third-party contributor commits. |

## Beta.1 artifacts (published; preserved)

| Artifact | Bytes | SHA-256 |
|---|---|---|
| `atlas_quant-0.3.0b1-py3-none-any.whl` | 1,598,747 | `d2c9a3bbf71a0cf22557b3e8aa6d856a76751320db191034531bc4aed1bf0ba7` |
| `atlas_quant-0.3.0b1.tar.gz` | 1,730,093 | `fba3f73cdbff5d1d05c4191258dfc7727d00f5e42a7253dd03bc838814a88d69` |
| `atlas-source-HEAD-sanitized.tar.gz` | 34,835,997 | `986cea3bac292d2a70e98722c48dc9b04d316e75dac2a6f42ac7b060f77532d8` |
| `sbom.cdx.json` | 8,087 | `942bdd7090d59cfe8749b0c31264895b531405326d78415abba4e6aa29f7867a` |

`SHA256SUMS` covers all four checksummed assets and is attached to the beta.1 release. Hashes are
not signatures or attestations.

## Pending steps for beta.2

1. Merge correctness PRs #88 and #110 (and this metadata PR) into `main`.
2. Fix the final candidate commit and run hosted CI on it.
3. Rebuild the wheel, sdist, sanitized source archive and SBOM from that commit.
4. Verify the packaged wheel install and record the new SHA-256 hashes in
   `docs/RELEASE_GATES.json` and the release notes.
5. Create the `v0.3.0-beta.2` GitHub prerelease with assets, then dispatch the trusted-publishing
   workflow when the owner approves publication.

## Post-publication verification of beta.1 (2026-11-30)

- PyPI served the certified beta.1 bytes; the wheel and sdist hashes matched the GitHub release
  assets and the table above.
- `https://satwik-p28.github.io/Atlas/` returned HTTP 200 and named `v0.3.0-beta.1`.
- Hosted CI `46509494405` at `f547168` passed 14/14 jobs.
- Quickstart re-run from PyPI: `atlas-quant[terminal]==0.3.0b1` installed into a fresh Python 3.12
  virtualenv; `init` reported schema 17, `doctor` reported `integrity ok`, `demo` exited 0, and
  `/api/health` reported `release_version 0.3.0b1`.

### PyPI metadata warning

The beta.1 upload logs recorded `long_description` and `long_description_content_type` missing.
`pyproject.toml` now declares `readme = "README.md"` and the README uses absolute links for PyPI.
The warning is resolved in the next built wheel; beta.1 artifacts are not rebuilt or re-uploaded.

## What is deliberately not claimed

- Institutional accuracy, broad market coverage, or independent financial-QA validation.
- Independent human evaluation, external usability or adoption.
- XBRL US DQC rule execution, a 10M-row columnar measurement or a restored bulk open-data release.
- Byte identity across different interpreters, setuptools or zlib versions.
- Signing or attestation of the artifacts.
