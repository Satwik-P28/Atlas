# Atlas v0.3.0-beta.2 — release metadata and packaging preparation

**Atlas: The Evidence-First Financial Research Operating System.**

Release label `v0.3.0-beta.2`, package version `0.3.0b2`, Apache-2.0. This is an **experimental
beta** and a prerelease. It is a research system, not an investment product. Read
[known limitations](docs/KNOWN_LIMITATIONS.md) before using it for anything that matters.

**Status: preparation branch only. Not built, not certified, not tagged, not published.**
This branch prepares the `v0.3.0-beta.2` metadata and release documents. The final wheel and sdist
are built and certified only after correctness pull requests #88 and #110 merge and the final
candidate commit is fixed. Until then, `v0.3.0-beta.1` / `atlas-quant` `0.3.0b1` remains the latest
published release, and `docs/RELEASE_GATES.json` still records the certified beta.1 artifacts.

## What changed in this preparation

- Package version `0.3.0b2` and release label `v0.3.0-beta.2` in the package attribute, web
  package, citation metadata and version-consistency test.
- `pyproject.toml` now declares `readme = "README.md"`, so the built package metadata carries a
  long description and the PyPI `long_description` warning is addressed on the next build. The
  changelog project URL now points at `CHANGELOG.md`; beta classifiers, keywords and supported
  Python classifier were added. No runtime dependency was added.
- README rewritten for the PyPI long description with absolute links and an absolute image URL,
  and states the experimental-beta limits, synthetic demo data and pending status plainly.
- Release documents, quickstarts, landing page and user-facing version references updated to
  `0.3.0b2` / `v0.3.0-beta.2`. Historical beta.1 release artifacts and records are preserved.

## What this release does and does not guarantee

- Verification proves internal arithmetic consistency and source identity. It does **not** prove
  economic interpretation or financial accuracy. Development tests are not an independent human
  financial-QA evaluation.
- The demonstration database and market fixtures include **synthetic** data. Synthetic figures are
  not real company results or market prices.
- No independent human usability evaluation, adoption measurement, bulk open-data release, 10M-row
  columnar benchmark or XBRL US DQC rule execution exists for this release.
- The `open-data` extra, MCP server, DuckDB/Parquet projection and historical filing resolver from
  beta.1 are carried forward; they are not recertified in this metadata-only branch.

## Not included

The experimental natural-language query compiler, compositional query execution, semantic registry,
unvalidated recognition variants, unfinished source-anchored receipts, CDG integration, model-based
query planning, and all FinanceBench questions, gold answers, derived case artefacts and accuracy
claims.

## Install (target release)

```bash
python -m pip install "atlas-quant[terminal]==0.3.0b2"
atlas demo --db-path var/demo.db
atlas serve --db-path var/demo.db
```

These commands apply once the beta.2 artifacts are published. To use the latest published beta
today, install `atlas-quant[terminal]==0.3.0b1`.

The base install includes the MCP server. `open-data` adds DuckDB, PyArrow and Zstandard; `columnar`
adds PyArrow only. To install from release assets, verify `SHA256SUMS` first
(`sha256sum -c SHA256SUMS`; macOS: `shasum -a 256 -c SHA256SUMS`).

## Verification record

The beta.1 hashes, CI run identifiers and gate-by-gate evidence are in
[`docs/RELEASE_GATES.json`](docs/RELEASE_GATES.json) and
[`docs/RELEASE_READINESS.md`](docs/RELEASE_READINESS.md). The beta.2 entries there are pending:
hashes are recorded only after the final candidate is rebuilt and certified.

- Latest published release: <https://github.com/Satwik-P28/Atlas/releases/tag/v0.3.0-beta.1>
- Latest published PyPI package: <https://pypi.org/project/atlas-quant/0.3.0b1/>

## Known limitations

No bulk open-data release has been published or restored. The 10M-row columnar benchmark and the
XBRL US DQC rules were not run. Coverage is narrow, availability is frequently modelled, and no
institutional-accuracy, broad-market or independent financial-QA claim is made. See
[known limitations](docs/KNOWN_LIMITATIONS.md).
