# Atlas

**Building the open-source standard for financial research for humans and AI agents.**

Atlas traces financial numbers to their source filings, checks calculations independently, and tells you when the evidence is insufficient. Use it through a local web interface, CLI, or an MCP-compatible AI assistant.

[![PyPI](https://img.shields.io/pypi/v/atlas-quant?include_prereleases)](https://pypi.org/project/atlas-quant/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](https://github.com/Satwik-P28/Atlas/blob/main/LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/Satwik-P28/Atlas)](https://github.com/Satwik-P28/Atlas/stargazers)

[Quickstart](https://github.com/Satwik-P28/Atlas/blob/main/docs/QUICKSTART.md) · [MCP guide](https://github.com/Satwik-P28/Atlas/blob/main/docs/MCP_GUIDE.md) · [Website](https://satwik-p28.github.io/Atlas/) · [Contribute](https://github.com/Satwik-P28/Atlas/blob/main/CONTRIBUTING.md)

![Atlas answer certificate showing source evidence and verification](https://raw.githubusercontent.com/Satwik-P28/Atlas/main/docs/launch/screenshots/chromium_answer_certificate.png)

## Why Atlas?

- **Trace every accepted answer:** inspect the source cell, filing, period, units and calculation.
- **Research as of a date:** distinguish original reports from subsequent amendments.
- **Verify independently:** check certificates and arithmetic instead of trusting a generated number.
- **Connect AI agents:** local, read-only-by-default MCP server with 17 tools.
- **Run locally:** no paid data provider, AI API key or database server for the offline demo.

## Try it

Requires Python 3.12+ on Linux, macOS or Windows. In a virtual environment:

```bash
python -m pip install "atlas-quant[terminal]==0.3.0b2"
atlas demo --db-path var/demo.db
atlas serve --db-path var/demo.db
```

These commands are for the installed package; the wheel bundles the built frontend and demo
fixtures, so it needs no Node.js. In a source checkout, add `--fixtures <repo>/fixtures` to
`atlas demo`, build the frontend once with `npm --prefix web ci && npm --prefix web run build`,
then pass `--web-dist web/dist` to `atlas serve`.

Open **http://127.0.0.1:8000**. Select **Answers**, choose **Atlas Demonstration Industries, Inc. (synthetic)**, **gross profit**, **2023**, then build and verify the certificate.

The demo includes archived SEC data and clearly labeled synthetic data; synthetic figures are not real company results. See the [step-by-step setup](https://github.com/Satwik-P28/Atlas/blob/main/docs/QUICKSTART.md) for virtual environment commands, real filings and troubleshooting.

**Release status:** this README describes the target `v0.3.0-beta.2` metadata (`0.3.0b2`). The
beta.2 wheel, sdist and PyPI upload are **not published yet**; they are built and certified after
the correctness pull requests merge. Until then, `0.3.0b1` is the latest published package.

## What makes it different?

A company may amend a previously reported figure. Atlas preserves the original and amended records, selecting only evidence available at the requested cutoff. An earlier citation still resolves after a later amendment.

[See the point-in-time example](https://github.com/Satwik-P28/Atlas/blob/main/docs/examples/POINT_IN_TIME.md) · [Certificate walkthrough](https://github.com/Satwik-P28/Atlas/blob/main/docs/examples/CERTIFICATE_WALKTHROUGH.md)

## Verification and limits

Atlas is an **experimental beta** and a research system, not an investment product. Verification
proves internal consistency and source identity. It does **not** prove that the economic
interpretation is correct, and it does **not** establish financial accuracy. Development tests and
committed evaluation results are not an independent human financial-QA evaluation.

- The demo database and market fixtures are **synthetic** or derived demonstration data. Do not
  treat them as real company results or market prices.
- No licensed vendor market data is bundled. Price features need data you supply under your own
  licence.
- Availability for filings is often modelled as a bound, not observed. Coverage is narrow, and
  some questions are refused with a reason.
- The terminal is unauthenticated and local-only by default. Do not expose it publicly.
- Known limitations remain documented in full at
  [Known limitations](https://github.com/Satwik-P28/Atlas/blob/main/docs/KNOWN_LIMITATIONS.md).

## Contribute

First-time contributors, developers, researchers and designers are welcome. You do not need finance expertise or programming experience to help.

- [Good first issues](https://github.com/Satwik-P28/Atlas/labels/good%20first%20issue): small, scoped tasks.
- [Help wanted](https://github.com/Satwik-P28/Atlas/labels/help%20wanted): testing, integrations and research.
- [Report a bug or suggest an improvement](https://github.com/Satwik-P28/Atlas/issues/new/choose).
- [Contributor quickstart](https://github.com/Satwik-P28/Atlas/blob/main/CONTRIBUTING.md): setup, tests and your first pull request.

If Atlas is useful to you, consider starring the repository.

## Learn more

| Topic | Link |
| --- | --- |
| User documentation | [User guide](https://github.com/Satwik-P28/Atlas/blob/main/docs/USER_GUIDE.md) · [Troubleshooting](https://github.com/Satwik-P28/Atlas/blob/main/docs/TROUBLESHOOTING.md) |
| Research and verification | [Research results](https://github.com/Satwik-P28/Atlas/blob/main/docs/FINANCIAL_ANSWER_HARDENING.md) · [Evaluation report](https://github.com/Satwik-P28/Atlas/blob/main/docs/ANSWER_SEMANTICS_HOLDOUT_REPORT.md) |
| Engineering | [Architecture](https://github.com/Satwik-P28/Atlas/blob/main/docs/ARCHITECTURE.md) · [Full project reference](https://github.com/Satwik-P28/Atlas/blob/main/PROJECT_REFERENCE.md) |
| Release | [Release notes](https://github.com/Satwik-P28/Atlas/blob/main/RELEASE_NOTES.md) · [Release readiness](https://github.com/Satwik-P28/Atlas/blob/main/docs/RELEASE_READINESS.md) |
| Safety and rights | [Security](https://github.com/Satwik-P28/Atlas/blob/main/SECURITY.md) · [Data rights](https://github.com/Satwik-P28/Atlas/blob/main/docs/DATA_RIGHTS_AUDIT.md) · [Known limitations](https://github.com/Satwik-P28/Atlas/blob/main/docs/KNOWN_LIMITATIONS.md) |
| Concepts | [Canonical concepts](https://github.com/Satwik-P28/Atlas/blob/main/docs/CONCEPTS.md) · [Glossary](https://github.com/Satwik-P28/Atlas/blob/main/docs/GLOSSARY.md) |

**Status:** experimental beta (target v0.3.0-beta.2 / 0.3.0b2; latest published v0.3.0-beta.1 / 0.3.0b1), not an investment product. Certificates verify internal consistency and source identity, not economic truth. No independent human financial-QA evaluation has been performed. The terminal is unauthenticated and local-only by default; do not expose it publicly.

Apache-2.0 for Atlas-authored code, documentation and synthetic fixtures. Third-party data rights are separate. See [LICENSE](https://github.com/Satwik-P28/Atlas/blob/main/LICENSE), [NOTICE](https://github.com/Satwik-P28/Atlas/blob/main/NOTICE), [third-party notices](https://github.com/Satwik-P28/Atlas/blob/main/THIRD_PARTY_NOTICES.md) and [citation metadata](https://github.com/Satwik-P28/Atlas/blob/main/CITATION.cff).
