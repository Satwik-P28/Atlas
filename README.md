# Atlas

**Building the open-source standard for financial research for humans and AI agents.**

Atlas traces financial numbers to their source filings, checks calculations independently, and tells you when the evidence is insufficient. Use it through a local web interface, CLI, or an MCP-compatible AI assistant.

[![PyPI](https://img.shields.io/pypi/v/atlas-quant?include_prereleases)](https://pypi.org/project/atlas-quant/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/Satwik-P28/Atlas)](https://github.com/Satwik-P28/Atlas/stargazers)

[Quickstart](docs/QUICKSTART.md) · [MCP guide](docs/MCP_GUIDE.md) · [Website](https://satwik-p28.github.io/Atlas/) · [Contribute](CONTRIBUTING.md)

![Atlas answer certificate showing source evidence and verification](docs/launch/screenshots/chromium_answer_certificate.png)

## Why Atlas?

- **Trace every accepted answer:** inspect the source cell, filing, period, units and calculation.
- **Research as of a date:** distinguish original reports from subsequent amendments.
- **Verify independently:** check certificates and arithmetic instead of trusting a generated number.
- **Connect AI agents:** local, read-only-by-default MCP server with 17 tools.
- **Run locally:** no paid data provider, AI API key or database server for the offline demo.

## Try it

Requires Python 3.12+ on Linux, macOS or Windows. In a virtual environment:

```bash
python -m pip install "atlas-quant[terminal]==0.3.0b1"
atlas demo --db-path var/demo.db
atlas serve --db-path var/demo.db
```

Open **http://127.0.0.1:8000**. Select **Answer certificates**, choose **Atlas Demonstration Industries**, **gross profit**, **2023**, then build and verify the certificate.

The demo includes archived SEC data and clearly labeled synthetic data; synthetic figures are not real company results. See the [step-by-step setup](docs/QUICKSTART.md) for virtual environment commands, real filings and troubleshooting.

## What makes it different?

A company may amend a previously reported figure. Atlas preserves the original and amended records, selecting only evidence available at the requested cutoff. An earlier citation still resolves after a later amendment.

[See the point-in-time example](docs/examples/POINT_IN_TIME.md) · [Certificate walkthrough](docs/examples/CERTIFICATE_WALKTHROUGH.md)

## Contribute

First-time contributors, developers, researchers and designers are welcome. You do not need finance expertise or programming experience to help.

- [Good first issues](https://github.com/Satwik-P28/Atlas/labels/good%20first%20issue): small, scoped tasks.
- [Help wanted](https://github.com/Satwik-P28/Atlas/labels/help%20wanted): testing, integrations and research.
- [Report a bug or suggest an improvement](https://github.com/Satwik-P28/Atlas/issues/new/choose).
- [Contributor quickstart](CONTRIBUTING.md): setup, tests and your first pull request.

If Atlas is useful to you, consider starring the repository.

## Learn more

| Topic | Link |
| --- | --- |
| User documentation | [User guide](docs/USER_GUIDE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Research and verification | [Research results](docs/FINANCIAL_ANSWER_HARDENING.md) · [Evaluation report](docs/ANSWER_SEMANTICS_HOLDOUT_REPORT.md) |
| Engineering | [Architecture](docs/ARCHITECTURE.md) · [Full project reference](PROJECT_REFERENCE.md) |
| Release | [v0.3.0-beta.1](https://github.com/Satwik-P28/Atlas/releases/tag/v0.3.0-beta.1) · [Release readiness](docs/RELEASE_READINESS.md) |
| Safety and rights | [Security](SECURITY.md) · [Data rights](docs/DATA_RIGHTS_AUDIT.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) |
| Concepts | [Canonical concepts](docs/CONCEPTS.md) · [Glossary](docs/GLOSSARY.md) |

**Status:** experimental public preview (v0.3.0-beta.1 / 0.3.0b1), not an investment product. Certificates verify internal consistency and source identity, not economic truth. No independent human financial-QA evaluation has been performed. The terminal is unauthenticated and local-only by default; do not expose it publicly.

Apache-2.0 for Atlas-authored code, documentation and synthetic fixtures. Third-party data rights are separate. See [LICENSE](LICENSE), [NOTICE](NOTICE), [third-party notices](THIRD_PARTY_NOTICES.md) and [citation metadata](CITATION.cff).
