# Installing a release build

This page covers the release artifacts. For a source checkout see [QUICKSTART.md](QUICKSTART.md).

> **Target release `v0.3.0-beta.2` (`0.3.0b2`) is not published yet.** `v0.3.0-beta.1` /
> `0.3.0b1` is the latest published release until the next artifacts are built and certified.

## From the release page

Download the wheel, the source distribution and `SHA256SUMS`, then verify before installing:

```bash
pip install "atlas-quant[terminal]==0.3.0b2"     # PyPI (target release; use 0.3.0b1 for the latest published)

atlas demo --db-path var/demo.db
atlas --db var/demo.db doctor
atlas serve --db-path var/demo.db
```

From the release page instead, download the wheel, the source distribution and `SHA256SUMS`, verify
with `sha256sum -c SHA256SUMS` (macOS: `shasum -a 256 -c SHA256SUMS`), then
`pip install "atlas_quant-0.3.0b2-py3-none-any.whl[terminal]"` and run the same commands.

The `terminal` extra installs the local HTTP API and static hosting. The `open-data` extra adds
DuckDB, PyArrow and Zstandard for the dataset engine and columnar projection; `columnar` adds only
PyArrow. The base install includes the local MCP server and its seventeen tools. The wheel already
contains the built terminal, the demonstration fixtures and the dataset rights registry, so no
checkout and no Node.js are needed.

Expected: `doctor` reports schema 18, integrity ok and zero foreign-key violations; `demo` exits 0
offline with an evidenced answer; `http://127.0.0.1:8000` serves the terminal and `/api/health`
returns 200 with `release_version`.

## From source

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,terminal]"
npm --prefix web ci
npm --prefix web run build
.venv/bin/atlas demo --db-path var/demo.db --fixtures fixtures
.venv/bin/atlas --db var/demo.db doctor
.venv/bin/atlas serve --db-path var/demo.db --web-dist web/dist
```

A source checkout needs Node.js once for the frontend build. The wheel includes the built
frontend and demonstration fixtures, so the installed-package commands above need neither a
checkout nor Node.js.

Frontend development:

```bash
npm --prefix web ci
npm --prefix web run dev          # Vite dev server
npm --prefix web run build        # production bundle served by the API and packaged into the wheel
```

## Verify the installation

```bash
.venv/bin/python -m pytest -o addopts='' -q -p no:warnings   # full offline suite
.venv/bin/python scripts/verify_packaged_install.py          # install the built wheel into a clean venv
```

Release-level verification (hashes, licence metadata, real-filing reproduction, certificate
integrity) is in [RELEASE_VERIFICATION.md](RELEASE_VERIFICATION.md).

## Security boundary

The service is unauthenticated and binds to loopback. It rejects foreign `Host` headers and
cross-origin writes, but it is single-user software: do not expose it to a network. See
[SECURITY.md](../SECURITY.md).

## External beta walkthrough

The eleven-step acceptance path (install → issuer → model → assumptions → provenance → save/reopen →
export → second-install reproduction) and the evaluation protocol are in
[ATLAS_BETA_USER_TEST_PLAN.md](ATLAS_BETA_USER_TEST_PLAN.md). Nothing there has been executed by an
external participant yet; see [the beta program](launch/BETA_PROGRAM.md) for how results are recorded
without editing history.
