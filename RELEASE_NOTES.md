# Atlas v0.3.0-beta.1 — stable institutional infrastructure

**Atlas: The Evidence-First Financial Research Operating System.**

Release label `v0.3.0-beta.1`, package version `0.3.0b1`, Apache-2.0. This is an **experimental
public preview** and a prerelease. It is a research system, not an investment product. Read
[known limitations](docs/KNOWN_LIMITATIONS.md) before using it for anything that matters.

This release publishes the stable institutional infrastructure from Phases 11 through 11.3 and the
Phase 11.6 filing resolver. It does **not** promote the experimental natural-language financial
query compiler. The v0.2.0-beta.2 notes are preserved verbatim in
[`docs/RELEASE_NOTES_v0.2.0-beta.2.md`](docs/RELEASE_NOTES_v0.2.0-beta.2.md), and the earlier
v0.2.0-beta.1 release remains untouched and published.

## Highlights

- **Open-data engine and rights-aware registry.** Acquisition, derived observation tables and a
  reproducible benchmark. Every dataset family carries a rights class, a redistribution decision and
  a review date; a missing registry raises instead of being read as “nothing is prohibited”. The
  registry ships inside the wheel and is verified byte-identically in the wheel and sdist.
- **DuckDB and Parquet.** A columnar projection of point-in-time facts for analytical queries, with
  the same `evidence_id` as the transactional store, so a fast answer remains traceable.
- **Standalone MCP.** The stdio server runs from a base install with no extras and exposes
  seventeen tools, read-only by default. Certified by handshake and tool invocation from a fresh
  virtualenv.
- **Historical filing and amendment resolver.** Fiscal period, calendar period end, filing date,
  acceptance time and acquisition time are kept distinct. Policies are explicit
  (`as_reported`, `latest_known`, `as_of`); an ambiguous fiscal label is refused, not guessed.
- **XBRL correctness.** Wells Fargo-style cover pages are no longer mistaken for the whole filing;
  duplicate and contradicting facts are classified; concept families have canonical equivalence
  classes; an optional Arelle adapter cross-checks an instance when Arelle is installed.
- **DCF convention corrected.** Mid-year cash flows were discounted at `t + 0.5`; they now use
  `t - 0.5`, matching the stated convention and the independent reference model.
- **Demonstrations and documentation.** Point-in-time retrieval, a four-case certificate
  walkthrough, an external stock-research integration example, and updated known limitations.

## Fixed

- An installed wheel shipped no dataset registry, so `Registry.load()` and every `atlas data`
  command failed outside a source checkout.
- The open-data benchmark imported the POSIX-only `resource` module at module scope, breaking the
  CLI on Windows. It is now optional and reports peak RSS as unavailable.
- A test imported an undeclared PyYAML; it is now a declared `dev` dependency.
- `py.typed` was declared but absent; the claim was removed rather than invented.
- `covariance_diagnostics` classified a singular sample covariance by `lambda_min > 0`, which macOS
  and LAPACK can disagree on at round-off scale. It now uses a documented relative floor.

## Not included

The experimental natural-language query compiler, compositional query execution, semantic registry,
unvalidated recognition variants, unfinished source-anchored receipts, CDG integration, model-based
query planning, and all FinanceBench questions, gold answers, derived case artefacts and accuracy
claims. Those remain in the private research archive and are not supported functionality.

## Install

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install "atlas-quant[terminal]==0.3.0b1"
atlas --db var/atlas.db init
atlas demo --db-path var/demo.db
```

The base install includes the MCP server. `open-data` adds DuckDB, PyArrow and Zstandard; `columnar`
adds PyArrow only. To install from the release assets, verify `SHA256SUMS` first
(`sha256sum -c SHA256SUMS`; macOS: `shasum -a 256 -c SHA256SUMS`).

## Verification

The wheel and sdist are byte-identical across two independent builds from the release candidate
commit, and the packaged registry hash matches the reviewed file. Fresh virtualenvs were used to
verify the base, terminal, open-data and columnar installs, the MCP handshake and tool call, the
terminal health endpoint, historical filing selection, and the four certificate verification
outcomes. Hosted CI passed 15/15 jobs, including the packaged wheel on Ubuntu, macOS and Windows.

The certified hashes, CI run identifiers and gate-by-gate evidence are in
[`docs/RELEASE_GATES.json`](docs/RELEASE_GATES.json) and
[`docs/RELEASE_READINESS.md`](docs/RELEASE_READINESS.md).

- Release: <https://github.com/Satwik-P28/Atlas/releases/tag/v0.3.0-beta.1>
- PyPI: <https://pypi.org/project/atlas-quant/0.3.0b1/>
- Hosted CI on the certification commit: <https://github.com/Satwik-P28/Atlas/actions/runs/46508809489>
- PyPI trusted-publishing run: <https://github.com/Satwik-P28/Atlas/actions/runs/46509249667>

## Known limitations

No bulk open-data release has been published or restored. The 10M-row columnar benchmark and the
XBRL US DQC rules were not run. Coverage is narrow, availability is frequently modelled, and no
institutional-accuracy, broad-market or independent financial-QA claim is made. See
[known limitations](docs/KNOWN_LIMITATIONS.md).
