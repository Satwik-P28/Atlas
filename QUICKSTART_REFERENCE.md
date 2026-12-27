# Quickstart

Atlas v0.3.0-beta.2 (`0.3.0b2`), an experimental beta. Python 3.12+ on Linux, macOS or Windows. The
installed package needs no Node, no database server, no paid data provider and no API key for the
local workflows. The beta.2 package is not published yet; `0.3.0b1` is the latest published package. The
demo includes synthetic data, and verification proves internal consistency and source identity, not
economic correctness.

## 1. Install

From PyPI (recommended):

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
pip install "atlas-quant[terminal]==0.3.0b2"
```

Or install the wheel attached to the release, after verifying `SHA256SUMS`:

```bash
pip install "atlas_quant-0.3.0b2-py3-none-any.whl[terminal]"
```

From a source checkout:

```bash
make install            # creates .venv and installs .[dev]
# optional: the terminal extra, the numerical stack, columnar import
.venv/bin/python -m pip install -e ".[dev,terminal,learning,columnar,optimization,open-data]"
```

The open-data engine is its own extra (`open-data`: Zstandard, PyArrow and DuckDB). The base
install has no DuckDB requirement, and the MCP server runs from the base install with no extras.

A source checkout needs Node.js once for the frontend build: run `npm --prefix web ci && npm --prefix web run build`,
add `--fixtures fixtures` to `atlas demo`, and pass `--web-dist web/dist` to `atlas serve`. The wheel
bundles the built terminal and the demonstration fixture subset, so `atlas serve` and `atlas demo`
work without a source tree or a Node toolchain. `atlas doctor` prints what is missing if something
is absent.

## 2. Create a database

```bash
atlas --db var/demo.db init        # create and migrate
atlas --db var/demo.db doctor      # schema, integrity and foreign keys
atlas --db var/demo.db migrate     # backup, migrate and verify (use after an upgrade)
```

The quickstart uses `var/demo.db` throughout. `atlas demo` recreates that file by default; pass
`--keep` to reuse it.

`--db` is a **global** option: it must precede the subcommand. `atlas init --db PATH` exits with
`unrecognized arguments`, because `init` and `doctor` take no options of their own.

`atlas doctor` exits `0` only when the schema is current, SQLite integrity is `ok` and there are no
foreign-key violations. The CLI has no `--version` flag: read the release version from `/api/health`
(`release_version`), from `pip show atlas-quant`, or with
`python -c "import atlas; print(atlas.__release_label__)"`. The HTTP API contract version is reported
separately from the release version.

## 3. Run the offline demonstration

```bash
atlas demo --db-path var/demo.db
```

Everything in the demonstration runs offline against archived SEC payloads and clearly labelled
synthetic market series. It prints the evidence each section relied on; `--keep` reuses the database
instead of rebuilding it.

## 4. Start the terminal

```bash
atlas serve --db-path var/demo.db --port 8000
```

`serve` (like `demo` and `mcp`) takes `--db-path` as an alternative to the global `--db`. Passing both
flags with different paths, repeating either flag with different values, or giving an empty path
is refused with exit status `2` and a message naming the values. The command-level `--db-path`
must name an existing Atlas database: it does not create one. Initialize the file first
(section 2), then serve it:

```bash
atlas --db var/demo.db init
atlas serve --db-path var/demo.db
```

A path that does not exist, is not SQLite, or is a SQLite database that Atlas never migrated is
refused with exit status `2` and a message, so a typo cannot start a server on an empty database.
The global `--db` keeps its older behaviour: `atlas --db var/new.db serve` creates the database
when it is absent. The two flags therefore differ for a missing file, and `--db-path` is the
strict one.

Open <http://127.0.0.1:8000>. The service is unauthenticated and loopback-only. A non-loopback bind
requires the explicit `--allow-non-loopback` acknowledgement and must sit behind an authenticating
proxy; Atlas provides no authentication.

## 5. Ingest real filings (network, optional)

```bash
export ATLAS_SEC_USER_AGENT='YourApp/1.0 you@example.com'
atlas --db var/demo.db sec sync --cik 0000320193
atlas --db var/demo.db sec filings --cik 0000320193
atlas --db var/demo.db facts --cik 0000320193 --concept revenue --as-of 2026-11-01 --json
```

SEC access requires an identifying user agent and stays within SEC fair-access limits. Point-in-time
retrieval is explicit: pass `--as-of` and, for historical claims, the historical mode, so Atlas
filters by what was available at that instant rather than by what exists today.

## 6. Verify an answer instead of trusting it

Accepted answers carry an evidence certificate. Verification is a separate command that re-checks the
arithmetic and compares bound evidence against pinned bytes:

```bash
atlas verify-certificate --manifest artifacts/focus_source_manifest.json \
  --snapshots var/focus/snapshots --strict certificate.json
```

The result is one of `SOURCE_VERIFIED`, `ARITHMETIC_VERIFIED`, `SOURCE_UNVERIFIED` or `INVALID`.
`ARITHMETIC_VERIFIED` means the arithmetic is consistent but the inputs themselves are unproven — a
distinction Atlas keeps visible everywhere.

## 7. Reproduce the offline filing demonstration

```bash
export ATLAS_SEC_USER_AGENT='AtlasQuant/0.1 you@example.com'
make focus-corpus       # network: fetch and archive exact SEC bytes
make focus-manifest     # explicit trust anchor over those bytes
make focus-demo         # offline: 13 cases, certificates, 29 tamper attempts, refusals
```

`make focus-demo` exits `0` only when every required check passes, `1` when a check fails or a tamper
is accepted, and `2` when the corpus, manifest or snapshots are missing (it never manufactures a trust
anchor).

## Common problems

| Symptom | Cause and fix |
|---|---|
| `no built frontend found` on `atlas serve` | A source install without `web/dist`. Build it with `npm --prefix web ci && npm --prefix web run build`, pass `--web-dist web/dist` to `atlas serve`, or install the release wheel. |
| `atlas doctor` exits 1 with `attention_required` | Schema behind the release, integrity failure or foreign-key violation. Run `atlas --db <path> migrate`. |
| `atlas demo` reports missing fixtures | In a source checkout, pass `--fixtures <repo>/fixtures`. For an installed wheel, the fixtures are bundled; if they are missing, reinstall the release artifact. |
| SEC ingestion refuses or returns 403 | Missing or unhelpful `ATLAS_SEC_USER_AGENT`, or rate limiting. Set an identifying agent and retry later. |
| Serve refuses to bind an address | Loopback-only policy. Use `--allow-non-loopback` only behind an authenticating proxy. |

More in [troubleshooting](docs/TROUBLESHOOTING.md) and [known limitations](docs/KNOWN_LIMITATIONS.md).
