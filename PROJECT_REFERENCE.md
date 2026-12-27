# Atlas

**The Evidence-First Financial Research Operating System.**

Atlas connects a financial question to the exact
source cell or passage that answers it, to the computation that produced the number, and to an
independent check of that computation — or it refuses with a reason you can act on.

Most financial tools give you a number. Atlas gives you a number you can challenge.

> Release: **v0.3.0-beta.2** (`0.3.0b2`), an experimental beta and a prerelease **in preparation —
> not built, tagged or published yet**. Apache-2.0. `v0.3.0-beta.1` (`0.3.0b1`) is the latest
> published release. This is a research system, not an investment product. It does not claim
> institutional accuracy, broad market coverage, terminal parity with commercial vendors, or
> hallucination-free answers, and no independent human evaluation or financial QA validation has
> been performed. The demo includes synthetic data. Read
> [known limitations](docs/KNOWN_LIMITATIONS.md) before using it for anything that matters.

[![licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue.svg)](LICENSE)
[![python: 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![status: experimental preview](https://img.shields.io/badge/status-experimental%20preview-orange.svg)](docs/KNOWN_LIMITATIONS.md)

## Why Atlas exists

A printed financial figure is not an answer. The same label appears in consolidated and segment
statements, in original and amended filings, in thousands or millions, at different dates, and with
different meanings ("net income" versus "net income attributable to the parent"). Revision, scope and
timing silently change the number.

Atlas treats those as first-class problems:

- **Statement identity and scope.** Every fact carries issuer, statement family, period, unit, scale,
  and consolidated-versus-segment scope. Ambiguity is refused, not guessed.
- **Availability, not just date.** A filing's SEC acceptance instant is not its public-release
  instant. Where availability is modelled rather than observed, Atlas says so and labels the value as
  a bound.
- **Closed-vocabulary concepts.** A row label must match a concept's every word; "Total revenues"
  does not become "operating revenue" and a segment total does not become a consolidated total.
- **Independent arithmetic.** Accepted computations are recomputed by a separate exact-fraction
  verifier, and evidence certificates are re-checked against pinned bytes.
- **Typed refusals.** Abstention is a result with a code, an explanation and the evidence that was
  considered — including the cases where the correct answer is "this cannot be distinguished".

Verification status is reported honestly. A certificate proves internal consistency and source
identity; it does **not** prove an interpretation is economically correct. Atlas keeps that
distinction in the result itself (`verified_but_not_proven_correct`).

## What works today

Verified in this release (see [release readiness](docs/RELEASE_READINESS.md) for the gate-by-gate
evidence):

| Capability | State |
|---|---|
| Offline demonstration from a packaged wheel (`atlas demo`) | Working, no network, no credentials |
| Local terminal API + bundled web UI (`atlas serve`) | Working, loopback-only by default |
| Database lifecycle: `init`, `migrate`, `doctor`, backup/restore helpers | Working |
| SEC EDGAR ingestion (submissions, company facts, filing documents) | Working; needs a `User-Agent` and network |
| Point-in-time retrieval (`facts --as-of`, `asof`, historical mode) | Working, with explicit availability semantics |
| Evidence certificates and `verify-certificate` | Working; four verification levels |
| Financial-Economic Compiler with an independent verifier | Working |
| Declarative application packages (`.atlas`), export/import/replay | Working; no executable package code |
| Financial answer resolution with typed abstentions | Working; measured results below |
| Price-movement investigation with publication-time integrity | Working; synthetic and user-imported price data |
| Banking/institutional models, economic scenario models, decision certificates | Working, each with stated eligibility and limits |
| Research memos | Export as Markdown, HTML, JSON and a paginated PDF |
| External MCP interface | **Working**: local stdio server, 17 tools, read-only by default; certified from a base install with no extras |
| Open-data engine and rights-aware dataset registry | **Working**: acquisition, DuckDB/Parquet projection, and a registry that refuses a missing licence decision; shipped inside the wheel |
| Historical filing and amendment resolver | **Working**: as-reported, latest-known and as-of policies; ambiguous fiscal labels are refused, not guessed |
| XBRL instance selection and fact consistency checks | **Working**: cover/exhibit/instance selection, duplicate-fact classification, optional Arelle validation adapter |
| DCF mid-year discounting | **Corrected**: the reference model and the operators now share one stated convention |
| Answers page | Working: resolve, cite, export, verify independently |
| Command palette | Working: ten entity classes over the live database |
| Cross-company comparison | Working: 2–6 companies, one period, evidence per cell, blocking findings for incompatible currency/scale/scope |
| Market-data onboarding | Working for CSV; licence declared and recorded per import |

## Open data, provenance and repetition

Atlas is built so that a published number can be traced and reproduced, not merely quoted.

- **As reported is not as restated.** An amendment is a separate filing with its own accession and
  acceptance time. Atlas keeps the original and the amendment in one lineage, answers as of a date
  with the facts that were knowable then, and reports `revision_kind` and `revision_count` instead of
  overwriting the record. The filing resolver distinguishes fiscal period, calendar period end,
  filing date, acceptance time and acquisition time, and applies an explicit policy
  (`as_reported`, `latest_known`, `as_of`). It refuses a label the archive cannot disambiguate.
- **Rights are decided before acquisition.** `data/open_data/registry.json` gives every dataset
  family a rights class, a redistribution decision and a review date. The registry is packaged into
  the wheel and a missing registry raises an error; it is never read as "nothing is prohibited".
- **Columnar storage keeps the evidence identifier.** The DuckDB and Parquet projections retain the
  same `evidence_id` as the transactional store, so a fast analytical answer can still be traced to
  the cell that produced it.
- **Measurements state their conditions.** The columnar benchmark reports 100k and 1M rows on this
  host and explicitly does not report the 10M run, which was not executed. Peak RSS is reported as
  unavailable where the platform omits the `resource` module. Synthetic fixtures are labelled as
  synthetic, and SEC-derived fixtures are derived measurements, not redistributed filing archives.
- **Everything is local by default.** The terminal, the database and the MCP server run on the
  machine; the MCP server is stdio-only, read-only by default and certified from a base install.

## Screenshots

Captured from the released build on Chromium at 1440×900; the same pages at 390×844 are in
[`docs/launch/screenshots/`](docs/launch/screenshots/).

| Answers with evidence | Refusal with a reason |
| --- | --- |
| ![The answer page with its cited cell, computation and verification](docs/launch/screenshots/chromium_answer_certificate.png) | ![A refusal that states what was missing](docs/launch/screenshots/chromium_answer_refusal.png) |

| Cross-company comparison | Market-data onboarding |
| --- | --- |
| ![Two companies compared cell by cell](docs/launch/screenshots/chromium_comparison.png) | ![Importing a CSV with a declared licence](docs/launch/screenshots/chromium_data_onboarding.png) |

## Release status and launch materials

- **Target release in preparation.** v0.3.0-beta.2 (`0.3.0b2`) is prepared on a branch only and
  is **not built, certified, tagged or published yet**. The final artifacts are built after
  correctness PRs #88 and #110 merge.
- **Latest published.** v0.3.0-beta.1 is a GitHub prerelease and `atlas-quant` `0.3.0b1` is
  published on PyPI through trusted publishing. The wheel and sdist attached to that release are
  the certified bytes: the published wheel is
  `d2c9a3bbf71a0cf22557b3e8aa6d856a76751320db191034531bc4aed1bf0ba7` (1,598,747 bytes) and the
  sdist is `fba3f73cdbff5d1d05c4191258dfc7727d00f5e42a7253dd03bc838814a88d69` (1,730,093 bytes);
  PyPI serves those same two hashes. Gate-by-gate evidence is in
  [`docs/RELEASE_GATES.json`](docs/RELEASE_GATES.json) and
  [`docs/RELEASE_READINESS.md`](docs/RELEASE_READINESS.md).
- **Install guide:** [`docs/QUICKSTART.md`](docs/QUICKSTART.md) · **verify a release**:
  [`docs/RELEASE_VERIFICATION.md`](docs/RELEASE_VERIFICATION.md) · **landing page** (static, no
  server, published through GitHub Pages by `.github/workflows/pages.yml`):
  [`docs/launch/index.html`](docs/launch/index.html) · **architecture**:
  [`docs/launch/ARCHITECTURE.svg`](docs/launch/ARCHITECTURE.svg) · **compatibility**:
  [`docs/PLATFORM_MATRIX.md`](docs/PLATFORM_MATRIX.md).
- **Verified against real data:** Apple's FY2026 10-K (45/45 acceptance steps, every citation
  carrying the period it prints), official `mcp` SDK interoperability, and a 21-step browser
  certification of the certificate flow that passes on Chromium locally and on Chromium, Firefox
  and WebKit in hosted CI.
- **Contributing:** [`CONTRIBUTING.md`](CONTRIBUTING.md). **Beta evaluations:**
  [`docs/launch/BETA_PROGRAM.md`](docs/launch/BETA_PROGRAM.md).

## Install and run in five minutes

Requires Python 3.12+. The installed wheel needs no Node, database server, paid data provider or API key.

Target package: `atlas-quant` `0.3.0b2` (not published yet). Latest published package:
[`atlas-quant` 0.3.0b1](https://pypi.org/project/atlas-quant/0.3.0b1/).

```bash
python -m pip install "atlas-quant[terminal]==0.3.0b2"
atlas demo --db-path var/demo.db
atlas serve --db-path var/demo.db
```

These commands are for the installed package; the wheel bundles the built frontend and demo
fixtures, so it needs no Node.js. In a source checkout, add `--fixtures <repo>/fixtures` to
`atlas demo`, build the frontend once with `npm --prefix web ci && npm --prefix web run build`,
then pass `--web-dist web/dist` to `atlas serve`.

Run these inside a Python 3.12+ virtual environment. For a database lifecycle check,
`atlas --db var/demo.db init` and `atlas --db var/demo.db doctor` are available.

`--db` is a global option and must come **before** the subcommand (`atlas --db PATH init`);
`atlas init --db PATH` is rejected. `demo` and `serve` also accept `--db-path`, which overrides the
global value. To install from the release assets instead of PyPI, download the wheel and
`SHA256SUMS` from the release page and verify them first
(`sha256sum -c SHA256SUMS`; macOS: `shasum -a 256 -c SHA256SUMS`), then
`pip install "atlas_quant-0.3.0b2-py3-none-any.whl[terminal]"` (after the beta.2 assets are built
and attached).

The open-data and columnar commands need their own extras:
`pip install "atlas-quant[open-data]==0.3.0b2"` (DuckDB, PyArrow and Zstandard) or
`pip install "atlas-quant[columnar]==0.3.0b2"` (PyArrow only). The MCP server is part of the base
install and needs no extra.

Then open <http://127.0.0.1:8000>. The wheel bundles the built terminal and the small demonstration
fixture set, so nothing else has to be installed. The API binds to loopback and refuses a
non-loopback bind unless you explicitly acknowledge it; it has no authentication and must not be
exposed to a network.

From a source checkout, use `make install`, then `make demo`, `make focus-demo`, `make test`.

## A first research workflow

```bash
# 1. Ingest a registrant's filings (network; requires an SEC-compliant user agent)
export ATLAS_SEC_USER_AGENT='YourApp/1.0 you@example.com'
atlas sec sync --cik 0000320193

# 2. Ask for a fact as of a point in time
atlas facts --cik 0000320193 --concept revenue --as-of 2026-11-01 --json

# 3. Explain how a stored fact was selected
atlas entity show --cik 0000320193

# 4. Verify a certificate against pinned bytes
atlas verify-certificate --manifest artifacts/focus_source_manifest.json \
  --snapshots var/focus/snapshots --strict <certificate.json>
```

The offline FOCUS demonstration pins a manifest over archived SEC bytes and replays thirteen real
filing cases, then applies 29 self-consistent retampered certificates and expects every one to be
rejected. It exits non-zero if a tamper is accepted or an expected refusal is missing:

```bash
make focus-corpus      # network: archive 4 filings
make focus-manifest    # explicit trust anchor
make focus-demo        # offline: cases, certificates, mutations, refusals
```

Thirteen cases across Coca-Cola, JPMorgan and 3M: **10 answered, 3 refused**, each for a different
reason (one unanswerable from the available statement, one historical-availability refusal, one
known resolver gap). A refusal that happens to be correct is never counted as an answered question.

## Point-in-time, concretely

Two filings report the same quarter. Atlas answers as of the date you ask:

```console
$ atlas --db demo.db --json asof --cik 0009999901 --date 2024-06-03 --concept revenue
value=100000000 unit=USD
  evidence_id=EV-fe5ae56918bc572c901f67f9
  accession_number=0009999901-24-000004 (10-Q)
  excluded_not_yet_available=1

$ atlas --db demo.db --json asof --cik 0009999901 --date 2024-09-03 --concept revenue
value=92000000 unit=USD
  evidence_id=EV-ed9f0edc6d7f58189589d332
  accession_number=0009999901-24-000031 (10-Q/A)
  revision_kind=restatement revision_count=2
```

Neither row overwrites the other: the amendment is revision 2 of the lineage, and the original stays
addressable by its own evidence id, so a citation made in June still resolves in September. The
first query reports `excluded_not_yet_available=1` — a fact existed but was not knowable yet, which is
different from "no such fact". Generated from real CLI output by
`experiments/phase11_1/point_in_time_demo.py`; walkthrough:
[point-in-time retrieval](docs/examples/POINT_IN_TIME.md).

## What the evidence looks like

Every accepted answer carries: concept definition, issuer, statement family, period, as-of instant,
accession number, exact cell or span, scale and currency, the computation, its operands, the
independent verification result, limitations, conflicting evidence and any refusal reason. The same
structure is available as JSON (`/api/...` endpoints and exported research objects), so a third party
can re-verify an answer without trusting the interface that produced it.

## Measured research results

These are development results on frozen corpora, reported with the caveat that they are not an
independent human evaluation:

| Corpus | Baseline resolver | Geometry-aware resolver | False confident answers |
|---|---|---|---|
| Development corpus (22 questions) | 20/22 fully correct | 22/22 fully correct | 0 in both arms |
| Post-holdout development cohort (47 questions) | 36/47 | 41/47 | 0 in both arms |

The 47-question cohort was used for a first scoring run and is therefore **post-holdout development**,
not a fresh independent holdout. Original gold labels and the first-run results are frozen and
byte-verified; corrections are recorded as append-only adjudications with a sensitivity table, never
by editing the historical record. See [the hardening report](docs/FINANCIAL_ANSWER_HARDENING.md) and
[the holdout report](docs/ANSWER_SEMANTICS_HOLDOUT_REPORT.md).

## Data, rights and security

- Atlas ships **synthetic market fixtures** and derived public-source financial facts. It does not
  ship licensed market data. Every committed data class has a stated rights basis in the
  [source-rights inventory](docs/DATA_RIGHTS_INVENTORY.json) and is re-checked by
  `scripts/audit_distribution.py`.
- The **development repository's earlier history** still contains nine Nasdaq and Alpha Vantage
  series that were removed from the tree. They are absent from this release, from the wheel, the
  sdist and the sanitized source snapshot, and from the single-commit public distribution candidate.
  Restricting that development repository does not recall copies already downloaded, and this README
  does not claim it does. See [data rights](docs/DATA_RIGHTS_AUDIT.md) and
  [repository migration](docs/REPOSITORY_MIGRATION.md).
- The local service is unauthenticated by design. It binds to loopback, rejects foreign `Host`
  headers (DNS rebinding) and refuses cross-origin writes. See [SECURITY.md](SECURITY.md).
- Retrieved documents are untrusted content. Atlas never executes package code, never runs arbitrary
  SQL from a request and never treats retrieved text as instructions.

## Repository map

```text
src/atlas/core          identifiers, units, temporal semantics, concepts
src/atlas/storage       SQLite schema, migrations, backup and integrity
src/atlas/evidence      temporal evidence kernel, point-in-time selection
src/atlas/ingestion     SEC EDGAR and market-data adapters
src/atlas/research      answer resolution, filings, price intelligence, memos
src/atlas/fec           Financial-Economic Compiler and independent verifier
src/atlas/applications  declarative package SDK and runtime
src/atlas/finance       valuation, banking, fixed income, derivatives
src/atlas/institutional risk, validation, portfolio models
src/atlas/decision      convex decision certificates and revision impact
src/atlas/terminal      local HTTP API and static terminal hosting
web                     React terminal (built assets are bundled into the wheel)
scripts                 ingestion, evaluation, audit and release tooling
docs                    user, research, rights, security and release documentation
```

## Documentation

Start with [QUICKSTART.md](QUICKSTART.md). Then:

- [User guide](docs/USER_GUIDE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)
- [Architecture](docs/ARCHITECTURE.md) · [Financial answer hardening](docs/FINANCIAL_ANSWER_HARDENING.md) · [Research intelligence](docs/RESEARCH_INTELLIGENCE.md)
- [Data rights audit](docs/DATA_RIGHTS_AUDIT.md) · [Source-rights inventory](docs/DATA_RIGHTS_INVENTORY.json) · [Security model](docs/APPLICATION_SECURITY_MODEL.md)
- [Release readiness](docs/RELEASE_READINESS.md) · [Release gates](docs/RELEASE_GATES.json) · [Release notes](RELEASE_NOTES.md)
- [Cohort v2 evaluation protocol](docs/ANSWER_SEMANTICS_COHORT_V2_PROTOCOL.md) · [Engineering history](docs/FINANCIAL_ANSWER_HARDENING.md)
- Runnable examples: [point-in-time retrieval](docs/examples/POINT_IN_TIME.md) · [certificate walkthrough](docs/examples/CERTIFICATE_WALKTHROUGH.md)
- Validation and integration evidence: [Phase 11.1 report](docs/institutional/PHASE11_1_REPORT.md) · [XBRL validation](docs/institutional/XBRL_VALIDATION.md) · [XBRL conformance](docs/institutional/XBRL_CONFORMANCE_REPORT.md) · [columnar scale](docs/institutional/COLUMNAR_SCALE_RESULTS.md) · [columnar integrity](docs/institutional/COLUMNAR_INTEGRITY_REPORT.md) · [packaging contract](docs/institutional/PACKAGING_CONTRACT.md) · [model validation](docs/institutional/MODEL_VALIDATION_REPORT.md)
- Data model and integration: [data architecture](docs/institutional/DATA_ARCHITECTURE.md) · [standards matrix](docs/institutional/STANDARDS_MATRIX.md) · [taxonomy equivalence classes](docs/institutional/STANDARDS_MATRIX.md) · [point-in-time resolver](docs/institutional/POINT_IN_TIME_RESOLVER_SPEC.md) · [external integration guide](docs/institutional/EXTERNAL_INTEGRATION_GUIDE.md) · [stock-research example](examples/stock_research_integration/demo.py)

## Contributing, licence and citation

Contributions are welcome; read [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md)
first.

Atlas-authored software is licensed under the **Apache License, Version 2.0** —
`Copyright 2026 Satwik Peddireddi`. See [LICENSE](LICENSE), [NOTICE](NOTICE) and
[third-party notices](THIRD_PARTY_NOTICES.md); the decision and ownership verification are recorded
in [licensing](docs/LICENSING.md) and
[the authorization record](licenses/AUTHORIZATION-RECORD.md). The licence covers Atlas's code,
documentation and project-authored synthetic fixtures only. **Data rights are separate and
inventoried per source**; no third-party dataset is relicensed, and no licensed vendor market data
ships in any artifact. Citation metadata is in [CITATION.cff](CITATION.cff).

External MCP clients: see [MCP_GUIDE.md](docs/MCP_GUIDE.md). Beta feedback: see
[the beta program](docs/launch/BETA_PROGRAM.md) and the issue templates in `.github/ISSUE_TEMPLATE/`.
