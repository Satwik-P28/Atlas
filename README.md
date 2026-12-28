# Atlas

**Atlas is an evidence-first financial research engine and MCP server that traces numbers to SEC
filing cells and independently verifies source-pinned answer certificates offline. It checks
arithmetic with a separate exact-fraction implementation.**

[![PyPI](https://img.shields.io/pypi/v/atlas-quant?include_prereleases)](https://pypi.org/project/atlas-quant/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[Documentation](docs/USER_GUIDE.md) · [MCP guide](docs/MCP_GUIDE.md) · [Website](https://satwik-p28.github.io/Atlas/)

**Why check the number?** An AI assistant can return a financial figure copied from the wrong
row, period or scale, and sound confident. A hash alone cannot catch that: it shows a file is
unchanged, not that the number is right. Atlas pairs a source-pinned answer certificate with an
independent verifier. The verifier returns `SOURCE_VERIFIED` only when the pinned filing bytes,
table hash, printed cell, period, scale and arithmetic all pass the verifier's consistency checks. A missing required check makes the result `INVALID`. When source evidence is absent, the report can be `ARITHMETIC_VERIFIED` instead. When pinned source bytes are unavailable, or only legacy trusted sources exist, the report can be `SOURCE_UNVERIFIED` (`no_source_bytes`, `legacy_trusted_sources_insufficient`). `--strict` makes the CLI exit nonzero unless the level is `SOURCE_VERIFIED`, while the report level can still read `SOURCE_UNVERIFIED`.
The certificate fingerprint is an unsigned SHA-256, **not a signature**.

**Try it** with the published package (Python 3.12+, no AI API key, no paid data provider):

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "atlas-quant[terminal]==0.3.0b1"
atlas demo --db-path var/demo.db
```

The demo writes its evidence to **`var/demo.db`** (SQLite) and prints the answer, source
accession, table, cell coordinates and certificate fingerprint. In the same run it reported
`21690.00 USD` for gross profit, source accession `0000000000-24-000900`, and verification level
`ARITHMETIC_VERIFIED`. Add the local terminal UI with:

```bash
atlas --db var/demo.db serve --port 8000
```

Open <http://127.0.0.1:8000/answers>. Choose **Atlas Demonstration Industries, Inc.
(synthetic)**, concept **gross profit**, period **2023**, then **Resolve answer**, **Build
certificate** and **Verify independently**.

> In `0.3.0b1`, pass the database with the global `--db` option for `serve` and `mcp`.
> `demo --db-path` works, and unreleased `main` also accepts `--db-path` for `serve` and `mcp`.
> In `0.3.0b1`, `serve --db-path` serves the default database instead.

![Atlas Answer certificates page showing a verified cell, certificate and independent check](docs/growth/answer-certificate-verify.webp)

*Captured from a run of `atlas-quant 0.3.0b1` on the demo database. The page run checks internal
consistency (`ARITHMETIC_VERIFIED`). Pinned-source verification (`SOURCE_VERIFIED`) is the CLI
example below.*

## Quickstart

### Published package (current release: `0.3.0b1`)

```bash
python3 -m venv .venv
. .venv/bin/activate                 # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install "atlas-quant[terminal]==0.3.0b1"
atlas demo --db-path var/demo.db
atlas --db var/demo.db serve --port 8000
```

Open <http://127.0.0.1:8000/answers>. The wheel ships the built terminal, the demo fixtures and
the MCP server; no Node.js is needed. Stop the server with Ctrl+C. For Windows commands,
troubleshooting and the full install reference, see [docs/QUICKSTART.md](docs/QUICKSTART.md) and
[docs/PUBLIC_BETA_INSTALLATION.md](docs/PUBLIC_BETA_INSTALLATION.md).

### Source checkout (CLI and independent verifier)

```bash
git clone https://github.com/Satwik-P28/Atlas.git
cd Atlas
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
atlas verify-certificate fixtures/certificate_walkthrough/certificate.json \
  --manifest fixtures/certificate_walkthrough/manifest.json \
  --snapshots fixtures/certificate_walkthrough/snapshots --strict
atlas demo --db-path var/demo.db
```

The base install provides the CLI and verifier. The web UI in a source checkout needs the
`terminal` extra and a built `web/dist`; see [docs/PUBLIC_BETA_INSTALLATION.md](docs/PUBLIC_BETA_INSTALLATION.md).
The command above exited 0 with `status: valid`, `level: SOURCE_VERIFIED` and 74 of 74 checks
passed.

## MCP server for AI agents

Atlas ships a Model Context Protocol server over stdio. It exposes **17 tools** and is read-only
by default; `save_research_object` is refused unless the server is started with
`--allow-mutations`. There is no remote (HTTP) transport.

```bash
atlas --db /absolute/path/to/var/demo.db mcp
```

Example client entry:

```json
{
  "mcpServers": {
    "atlas": {
      "command": "/absolute/path/to/.venv/bin/atlas",
      "args": ["--db", "/absolute/path/to/var/demo.db", "mcp"]
    }
  }
}
```

A stdio probe against the published `0.3.0b1` package negotiated protocol `2024-11-05`, listed 17
tools, and returned Apple Inc. for `search_companies` with `q: "Apple"`. The client entries above
were not executed against Claude Desktop, Claude Code or Cursor. See
[docs/MCP_GUIDE.md](docs/MCP_GUIDE.md) for the tool list, response contract, security model and
those limits.

## Worked example: one certificate, three results

The fixture in `fixtures/certificate_walkthrough/` is a synthetic 10-K for Synthetic Fixture Co.
The manifest pins the document digest, table hash and the printed cell `34,229` (net sales, 2022, in millions; the fixture declares no currency). All commands below were run from the repository root after the source install.

**1. Pinned source verifies.**

```bash
atlas verify-certificate fixtures/certificate_walkthrough/certificate.json \
  --manifest fixtures/certificate_walkthrough/manifest.json \
  --snapshots fixtures/certificate_walkthrough/snapshots --strict > verified.json
python -c "import json; d=json.load(open('verified.json')); print(json.dumps({k:d[k] for k in ('status','level','recomputed_value','source_route','certificate_fingerprint')}, indent=2))"
```

```json
{
  "status": "valid",
  "level": "SOURCE_VERIFIED",
  "recomputed_value": "34229.00",
  "source_route": "snapshot",
  "certificate_fingerprint": "8190ebff771f2e69d59c116b0fe5e6d75a9904bffdbe96241388cdf30e4c7d69"
}
```

Exit code: `0`. The full JSON report lists 74 checks, all passed.

**2. A tampered value with a valid fingerprint is refused.**

```bash
atlas verify-certificate fixtures/certificate_walkthrough/certificate.tampered.json \
  --manifest fixtures/certificate_walkthrough/manifest.json \
  --snapshots fixtures/certificate_walkthrough/snapshots > tampered.json
python -c "import json; d=json.load(open('tampered.json')); print(json.dumps({k:d[k] for k in ('status','level','recomputed_value','reasons')}, indent=2))"
```

```json
{
  "status": "invalid",
  "level": "INVALID",
  "recomputed_value": "34229.00",
  "reasons": [
    "independent_arithmetic:claimed '34,999' recomputed 34229.00"
  ]
}
```

Exit code: `1`. The certificate fingerprint was recomputed for the forged value, so the
fingerprint check passes; the separate arithmetic check still catches it.

**3. Altered source bytes are refused.**

```bash
atlas verify-certificate fixtures/certificate_walkthrough/certificate.json \
  --manifest fixtures/certificate_walkthrough/manifest.json \
  --snapshots fixtures/certificate_walkthrough/snapshots_altered > altered.json
python -c "import json; d=json.load(open('altered.json')); print(json.dumps({k:d[k] for k in ('status','level','reasons')}, indent=2))"
```

```json
{
  "status": "invalid",
  "level": "INVALID",
  "reasons": [
    "source_bytes_sha256:bytes hash to 1964f27b24fd700ec0ddf5d5e74c7802b1c96225b118ede8c4d82639963046a5"
  ]
}
```

Exit code: `1`. The arithmetic still matches the certificate; the bytes on disk no longer match
the digest pinned in the manifest.

Full walkthrough: [docs/examples/CERTIFICATE_WALKTHROUGH.md](docs/examples/CERTIFICATE_WALKTHROUGH.md).

## What is verified and what is not

`src/atlas/research/certificate_verify.py` has its own printed-number parser and computes with
`fractions.Fraction`, so the certificate arithmetic is recomputed independently of the answer
engine. It reuses the repository's table, unit, knowledge and statement helpers.

| Level | Meaning |
| --- | --- |
| `ARITHMETIC_VERIFIED` | The certificate is internally consistent and its inputs recompute to its result. No source evidence was checked. |
| `SOURCE_VERIFIED` | The manifest, pinned document bytes, table hash, printed cell, metadata and arithmetic all agree. |
| `SOURCE_UNVERIFIED` | Arithmetic holds, but trusted source evidence was unavailable. This is reported explicitly, not as an error. |
| `INVALID` | A required check failed; `reasons` names the failures. |

`SOURCE_VERIFIED` requires independent confirmation of source period and entity scope for every binding. When the source period or the entity scope cannot be reconstructed, the verification report records a binding limitation and the reason `source_period_indeterminate` or `source_entity_scope_indeterminate`, and the level does not rise above `SOURCE_UNVERIFIED` when all other checks pass.

**Verified:** certificate schema and canonical fingerprint; binding count and operator; exact
arithmetic from raw printed text and display rounding; agreement of issuer, CIK, accession,
period, labels, scale, currency and statement family with the pinned manifest; document SHA-256
against the manifest digest; table hash; cell coordinates and printed text; arithmetic recomputed
from the pinned snapshot.

**Not verified:** that the filing was publicly available at the information cutoff (availability
is a modelled timestamp); that the resolved concept is the economically intended reading of the
statement; that an unsigned manifest was authored honestly; that a certificate came from Atlas
at all (the fingerprint is unsigned); or economic truth and investment merit. A verified
certificate is a statement about source identity and arithmetic, not investment advice.

## Limitations

- **Experimental public preview** (`0.3.0b1`), not an investment product. No independent human
  financial-QA evaluation and no external usability evaluation have been run.
- **Unsigned by design.** Certificates and manifests use SHA-256 fingerprints. No signature
  algorithm or key management is implemented; a fingerprint is not a signature.
- **Demo data is labelled.** The demonstration answer comes from a clearly marked synthetic
  filing. Archived SEC filings are real public-domain data. Atlas bundles no licensed market
  prices; price fixtures are synthetic unless you import your own.
- **Narrow coverage.** Coverage is the filings in your local database. Broad market coverage and
  population accuracy are not claimed. Answer-semantics results are development results and the
  47-question cohort is not an independent holdout.
- **MCP is local and stdio-only.** 17 tools, read-only by default, no network transport, no
  resources or prompts. Client-side configuration was not tested against commercial MCP clients.
- **The terminal has no authentication.** It is single-user and binds loopback by default. Do not
  expose it to a network.

The full list is in [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) and
[docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md).

## Contribute

New contributors are welcome. No finance expertise is required for documentation, installation
or accessibility work.

- [Good first issues](https://github.com/Satwik-P28/Atlas/labels/good%20first%20issue): small,
  scoped tasks.
- [Help wanted](https://github.com/Satwik-P28/Atlas/labels/help%20wanted): testing, integrations
  and research.
- [Report a bug or suggest an improvement](https://github.com/Satwik-P28/Atlas/issues/new/choose).
- [CONTRIBUTING.md](CONTRIBUTING.md): setup, tests and your first pull request.
- [SECURITY.md](SECURITY.md): report vulnerabilities privately.

## Learn more

| Topic | Link |
| --- | --- |
| User guide | [User guide](docs/USER_GUIDE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Verification | [Certificate walkthrough](docs/examples/CERTIFICATE_WALKTHROUGH.md) · [FOCUS architecture](docs/FOCUS_ARCHITECTURE.md) · [Research hardening](docs/FINANCIAL_ANSWER_HARDENING.md) |
| Research results | [Holdout report](docs/ANSWER_SEMANTICS_HOLDOUT_REPORT.md) · [Glossary](docs/GLOSSARY.md) |
| Engineering | [Architecture](docs/ARCHITECTURE.md) · [MCP guide](docs/MCP_GUIDE.md) |
| Release and rights | [Release readiness](docs/RELEASE_READINESS.md) · [Data rights audit](docs/DATA_RIGHTS_AUDIT.md) · [Release notes](RELEASE_NOTES.md) |
| Website | <https://satwik-p28.github.io/Atlas/> |

Apache-2.0 for Atlas-authored code, documentation and project-authored synthetic fixtures. Data
and dependencies keep their own terms; see [LICENSE](LICENSE), [NOTICE](NOTICE),
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [CITATION.cff](CITATION.cff).
