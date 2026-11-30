# Platform compatibility matrix

What was executed, on which platform, from which artifact. A blank cell is not a support claim; it
means the configuration was not run. Artifacts are the `v0.3.0-beta.1` build from commit
`f27baf5fc958f05ace0d963f37068b83fe031a18`: wheel
`atlas_quant-0.3.0b1-py3-none-any.whl` (sha256 `d2c9a3bb…`, 1,598,747 bytes) and sdist
`atlas_quant-0.3.0b1.tar.gz` (sha256 `fba3f73c…`, 1,730,093 bytes). Schema version is 17 and the
MCP server exposes 17 tools.

## Python runtime and packaging

| Platform | Python | Artifact | Checks | Result |
| --- | --- | --- | --- | --- |
| macOS 15.7.2 arm64 (author host) | 3.12.16 | wheel `atlas_quant-0.3.0b1` | install into clean venv, `init`, `doctor`, `demo`, `serve` health, MCP handshake (`scripts/verify_packaged_install.py`) | **PASS** (`artifacts/release/packaged_install.json`) |
| Ubuntu (GitHub runner) | 3.12 | wheel built in CI | packaged-wheel job in hosted CI | **PASS** (runs `46507214192`, `46508809489`) |
| Windows (GitHub runner) | 3.12 | wheel built in CI | packaged-wheel job in hosted CI | **PASS** (runs `46507214192`, `46508809489`) |
| macOS (GitHub runner) | 3.12 | wheel built in CI | packaged-wheel job in hosted CI | **PASS** (runs `46507214192`, `46508809489`) |
| macOS 15.7.2 arm64 | 3.12.16 | sdist `atlas_quant-0.3.0b1.tar.gz` | built, hashed, reproduced, and installed from the sdist in a fresh venv | **PASS** for build/reproduction and standalone macOS install; not installed standalone on every platform |
| Linux x86-64 | 3.12.3 | source checkout at `36c7ee8` | full real-SEC journey, 45/45 steps (`artifacts/release/acceptance_real_filing.json`) | **PASS** recorded on the unchanged code path; re-run by this release's suite and hosted CI, not re-recorded on macOS or Windows |
| Any | 3.11 | — | — | **NOT SUPPORTED**: `numpy` publishes no 3.11 wheel for this range |

The platform matrix covers installation and the offline demonstration. The real SEC journey was
executed on Linux only; the hosted matrix certifies installation, not the network journey.

## Browsers

| Engine | Where | Viewports tested | Result |
| --- | --- | --- | --- |
| Chromium (headless shell 156) | local (macOS) | 1440×900, 390×844 | **21 of 21 checks PASS** (`artifacts/browser/phase10_5_chromium.json`) |
| Chromium | hosted CI | 1440×900 | **PASS** (runs `46507214192`, `46508809489`, certification job) |
| Firefox | hosted CI | 1440×900 | **PASS** (runs `46507214192`, `46508809489`, certification job) |
| WebKit | hosted CI | 1440×900 | **PASS** (runs `46507214192`, `46508809489`, certification job) |
| Firefox / WebKit | local | — | **NOT RUN** — no GTK/Pango stack and no root in the build container |
| Safari, Edge, mobile browsers | — | — | **NOT TESTED** |

No support claim is made beyond the 21-step journey. The responsive layout was checked at 390×844 in
Chromium only.

## Interfaces

| Surface | Verified |
| --- | --- |
| Browser UI | 21-step certification journey on Chromium, Firefox and WebKit (hosted) |
| HTTP API | Real-filing acceptance (45 steps) and offline acceptance (30 steps) |
| CLI | `atlas init`, `doctor`, `demo`, `sec sync`, `serve`, `verify-certificate`, `mcp --db-path` |
| MCP (stdio) | Official `mcp` Python SDK: 17 tools, structured content, typed refusals, read-only enforcement; certified from a base install with no extras |
| Exports | PDF (text and vector tables, text extracted and reconciled) and JSON claims export |
| Python imports | `atlas` and its base dependencies in the wheel; `fastapi`/`uvicorn` in the `terminal` extra; `duckdb`, `pyarrow` and `zstandard` in the `open-data` extra; `pyarrow` alone in `columnar` — each installed in a fresh virtualenv during release verification |

## What is not covered

- Load testing beyond the bounded resource audit (200 invalid requests, 20 dropped connections, 4
  concurrent MCP sessions).
- Any multi-user deployment: the service is unauthenticated and loopback-only by design.
- Windows and macOS real-SEC journeys.
- Byte identity of artifacts across different interpreters, setuptools or zlib versions.
