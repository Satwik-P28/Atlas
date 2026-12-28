# Repository and package metadata proposals

Status: **proposal only.** Repository settings, social preview and PyPI metadata require owner
authorization. No repository setting or release metadata file was changed in this pull request.

Observed current state on 2026-12-28 from the GitHub API and PyPI JSON API:

- Repository description: `Atlas: The Evidence-First Financial Research Operating System.`
- Homepage: `https://satwik-p28.github.io/Atlas/`
- Topics: `citations`, `financial-research`, `mcp`, `provenance`, `python`, `research-tooling`,
  `sec-filings`
- PyPI version: `0.3.0b1`; PyPI summary: `Atlas: The Evidence-First Financial Research Operating
  System`; no keywords declared. The PyPI page shows no README body because `pyproject.toml`
  declares no `readme` and the upload reported `long_description` missing
  (`docs/RELEASE_READINESS.md`).

## 1. GitHub repository description

Proposed exact value:

```text
Local-first financial research terminal and MCP server that traces numbers to SEC filing cells and verifies source-pinned answer certificates offline. Apache-2.0.
```

Why: it names the primary audience (developers checking an AI-produced financial number) and the
defensible differentiator (offline verification of source-pinned answer certificates). It does
not claim a signature, a forecast edge or production readiness. Character count: 190 (GitHub
allows 350).

## 2. Homepage

Proposed exact value (unchanged):

```text
https://satwik-p28.github.io/Atlas/
```

The site returned HTTP 200 on 2026-12-28.

## 3. GitHub topics

GitHub allows 20 topics. Keep the 7 existing topics and add 12. Total: 19.

Existing topics retained:

`citations`, `financial-research`, `mcp`, `provenance`, `python`, `research-tooling`,
`sec-filings`

Additions:

| Topic | Justification |
| --- | --- |
| `mcp-server` | The package ships an MCP server (`src/atlas/mcp/server.py`; 17 tools listed by `tools/list` in this PR's probe). |
| `ai-agents` | The MCP server exists for AI agent clients (`docs/MCP_GUIDE.md`). |
| `sec-edgar` | Ingestion reads SEC EDGAR submissions, XBRL facts and filing documents (`src/atlas/ingestion/`). |
| `financial-data` | The database stores point-in-time financial facts and market observations (`src/atlas/evidence/`, `src/atlas/market/`). |
| `fundamental-analysis` | Statements, concepts, ratios and valuations are built from filing facts (`docs/USER_GUIDE.md`). |
| `quantitative-finance` | The repository includes Quant Lab, pricing, risk and portfolio modules (`src/atlas/quant/`, `src/atlas/finance/`). |
| `financial-analysis` | The core workflow is analysing reported financial figures with cited evidence. |
| `finance` | Broad discoverability for a finance-domain project. |
| `reproducible-research` | Certificates, pinned manifests and deterministic packages support replay (`docs/examples/CERTIFICATE_WALKTHROUGH.md`). |
| `data-provenance` | Every value carries accession, document, table and cell provenance (`src/atlas/evidence/`). |
| `explainable-ai` | The verifier and provenance chain show why an AI-served number is accepted or refused; no black-box answer is returned. |
| `fintech` | The project is open-source financial research software. |

Proposed exact topic list (order for GitHub entry):

```text
citations, financial-research, mcp, provenance, python, research-tooling, sec-filings, mcp-server, ai-agents, sec-edgar, financial-data, fundamental-analysis, quantitative-finance, financial-analysis, finance, reproducible-research, data-provenance, explainable-ai, fintech
```

## 4. Social preview

GitHub's social preview card is set in repository settings. Proposal:

- **Image:** use the existing committed `docs/launch/og.png` (not modified in this PR; PR #130
  owns `docs/launch/`). It already has a 1200×630 Open Graph layout referenced by the landing
  page.
- **Title text:** `Atlas: check the financial number, not just the answer`
- **Description text:** `Local-first SEC filing evidence, exact-fraction arithmetic and an offline
  verifier for source-pinned answer certificates.`

If the owner wants a new card image instead, make it separately; this PR does not invent or
replace visual assets beyond the real product capture in `docs/growth/`.

## 5. PyPI description and keywords

Platform: `atlas-quant` on PyPI. Current published version `0.3.0b1` cannot be edited; these
changes apply to the next release. `pyproject.toml` is a release metadata file owned by PR #130,
so the exact proposed edit is recorded here and not applied.

Proposed `pyproject.toml` changes:

```toml
[project]
name = "atlas-quant"
description = "Local-first SEC filing research terminal and MCP server with an offline verifier for source-pinned answer certificates"
readme = "README.md"
keywords = [
  "finance",
  "financial-data",
  "sec-edgar",
  "provenance",
  "mcp",
  "mcp-server",
  "ai-agents",
  "reproducible-research",
  "quantitative-finance",
  "fundamental-analysis",
  "python",
]
```

Suggested PyPI classifiers (optional, owner review):

```toml
classifiers = [
  "Development Status :: 4 - Beta",
  "Intended Audience :: Developers",
  "Intended Audience :: Financial and Insurance Industry",
  "License :: OSI Approved :: Apache Software License",
  "Programming Language :: Python :: 3.12",
  "Topic :: Office/Business :: Financial :: Investment",
  "Topic :: Scientific/Engineering :: Information Analysis",
]
```

Notes for the owner:

- `readme = "README.md"` would fix the empty PyPI project page at the next release. It changes
  wheel metadata, so it must ship with new artifacts rather than be retrofitted to `0.3.0b1`.
- Keep the PyPI description factual. Do not add claims of signatures, accuracy guarantees,
  institutional adoption or investment suitability; the code and `docs/KNOWN_LIMITATIONS.md`
  do not support them.
- No GitHub repository setting, social preview or PyPI metadata was changed by this PR.
