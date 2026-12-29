# External integration guide

This guide is for someone building a *different* application — a stock-research tool, a notebook, an
agent — that wants financial facts with provenance rather than a screenshot of a dashboard. It covers
the four integration surfaces (Python API, CLI, MCP, certificate verification) and states plainly what
each one does not give you.

The reference implementation is `examples/stock_research_integration/demo.py`; every command and
output below was produced by running it.

## What you get

- Financial statement facts keyed by issuer, concept, period and unit, each carrying an
  `evidence_id`, an accession number, a form type, an availability instant and a source concept.
- **Point-in-time** queries: what was knowable on a date, not what the latest filing says.
- **Restatement awareness**: the same fact carries a revision chain, so "as reported" and "as
  restated" are two answers to two questions rather than one overwritten number.
- Certificates: an arithmetic chain over pinned source bytes that you can re-verify yourself.

## What you do not get

- No price, volume or fundamentals *vendor* data. The open-data path reads SEC filings; anything
  market-priced must come from a source you license.
- No narrative search across 10-K prose (backlog P4-5).
- No DCF, no earnings model, no estimates. `MODEL_VALIDATION_REPORT.md` lists exactly which models
  exist.
- No hosted service. Everything runs in your process, against your database file.

## 1. Install

```bash
git clone https://github.com/Satwik-P28/Atlas.git && cd Atlas
python -m venv .venv && . .venv/bin/activate
pip install -e ".[open-data]"        # add ",columnar" for Parquet, ",terminal" for the REPL
atlas --help
```

Requires Python 3.12 or later (the distribution is named `atlas-quant`; the import and command are
`atlas`). Optional extras: `optimization` (CVXPY), `learning`, `terminal`, `open-data`, `columnar`.
Arelle is installed separately (`pip install arelle`) and is only needed for conformance validation.

## 2. A financial statement fact

```python
from atlas.evidence.kernel import EvidenceKernel
from atlas.storage.db import Database

database = Database("research.db")      # migrate() once, then reuse
kernel = EvidenceKernel(database)
selection = kernel.as_of("ISS-CIK0000320193", "2025-06-30T00:00:00Z")
for fact in selection.facts:
    if fact.concept == "revenue":
        print(fact.value, fact.unit, fact.accession_number, fact.evidence_id)
database.close()
```

`as_of` returns facts whose `availability_time` is at or before the instant you ask for, and reports
how many were excluded because they were not yet public (`excluded_not_yet_available`). That count is
the point of the API: a query that silently returned everything would destroy the distinction.

## 3. As reported and as restated

The reference demo records one fact twice — an original 10-Q and a later 10-Q/A — and asks on two
dates. Real output:

```
as reported  (2024-06-03T00:00:00Z): 100,000,000 USD from 0009999901-24-000004
after restating (2024-09-03T00:00:00Z): 92,000,000 USD from 0009999901-24-000031
```

Both are correct answers to different questions. If your application shows one number without the
date it was asked for, it will show the wrong one half the time.

## 4. Historical cutoffs from the CLI

```bash
atlas --db research.db --json asof --cik 0009999901 --date 2024-06-03 --concept revenue
```

```json
{"facts": [{"value": "100000000", "unit": "USD", "accession_number": "0009999901-24-000004",
            "availability_time": "2024-05-01T16:05:12Z", "revision_kind": "original"}],
 "excluded_not_yet_available": 0}
```

`--date` is the cutoff, not the period end. The two are different, and confusing them is the most
common way a "point-in-time" backtest leaks.

## 5. Evidence provenance

`kernel.provenance(evidence_id)` returns the record, the source (including its licence and
redistribution class), the raw document metadata, the transformation chain and the revision chain.
From the reference run:

```json
{"evidence_id": "EV-fe5ae56918bc572c901f67f9",
 "source": {"source_id": "sec-edgar", "name": "U.S. SEC EDGAR",
            "licence": "U.S. federal government work - public domain",
            "redistribution": "public_domain"},
 "revision_chain": [{"evidence_id": "EV-fe5ae56918bc572c901f67f9", "value": "100000000",
                     "accession_number": "0009999901-24-000004"},
                    {"evidence_id": "EV-ed9f0edc6d7f58189589d332", "value": "92000000",
                     "accession_number": "0009999901-24-000031"}]}
```

`filing` is `null` in this synthetic run because the demo ingests evidence records directly rather
than a filing document; on the ingestion path it is populated.

## 6. Certificates

```bash
atlas --json verify-certificate certificate.json \
      --manifest manifest.json --snapshots ./snapshots --strict
```

From the repository's walkthrough fixture:

```json
{"status": "valid", "level": "SOURCE_VERIFIED", "source_route": "snapshot",
 "checks_passed": 67, "checks_total": 67,
 "recomputed_value": "34229.00",
 "certificate_fingerprint": "8190ebff..."}
```

`SOURCE_VERIFIED` means the value was recomputed from bytes whose hash matches a pinned manifest, not
that the issuer's figure is economically right. `--strict` refuses to downgrade to arithmetic-only
verification when the source cannot be established.

## 7. A local MCP session

Atlas speaks MCP over stdio, so any MCP-capable client can use it without an adapter:

```json
{"mcpServers": {"atlas": {"command": "python", "args":
  ["-m", "atlas.cli", "--db", "/abs/path/research.db", "mcp"]}}}
```

The reference demo performs `initialize` then `tools/list` and receives:

```
server: {"name": "atlas", "version": "0.3.0b2"}
tool_count: 17
```

Mutating tools are refused unless the server is started with `--allow-mutations`; tool calls have a
per-call deadline (`--call-timeout`, default 20 s).

## 8. Rights: what you may redistribute

Every source carries a rights class, and the gates are real: a `restricted` source cannot be
packaged, a registry without an asserted redistribution permission cannot be published, and a rights
review older than 365 days blocks automated acquisition. The integrity harness tests each of these
fail-closed paths (`COLUMNAR_INTEGRITY_REPORT.md`).

For your own integration this means: SEC-derived facts and identifiers are the redistributable part;
issuer narrative text is not a U.S. Government work; any vendor market data you join in is governed
by your own licence and must not be committed to this repository.

## 9. Run the reference integration

```bash
python examples/stock_research_integration/demo.py
```

```
as reported  (2024-06-03T00:00:00Z): 100,000,000 USD from 0009999901-24-000004
after restating (2024-09-03T00:00:00Z): 92,000,000 USD from 0009999901-24-000031
CLI cutoff   : 100000000
certificate  : valid
MCP tools    : 17
wrote artifacts/phase11_2/integration_demo.json
```

The demo is synthetic: the issuer `ATLS-DEMO` (CIK 0009999901, invented), invented figures, invented
accession numbers. It writes to a temporary directory and leaves the repository clean. It is a
reference, not a supported product, and **no external application is claimed to have adopted Atlas**.

## Support boundaries

- The supported Python surface is `atlas.evidence.kernel` (evidence, as-of queries, provenance,
  history) and `atlas.storage.db`. Everything else is internal and may change between releases.
- `0.3.0b2` is an experimental beta (target release). The CLI flags used above are covered by tests; anything else is not.
- Issues and pull requests go to the public repository; please include the artifact that shows the
  discrepancy.
