# Contributing to Atlas

New contributors are welcome. Start with a small issue, a reproducible bug report, or a usability improvement. No finance expertise is required for documentation, installation or accessibility tasks.

## 1. Choose a task

- [Good first issues](https://github.com/Satwik-P28/Atlas/labels/good%20first%20issue)
- [Help wanted](https://github.com/Satwik-P28/Atlas/labels/help%20wanted)
- [Report a bug or suggest an idea](https://github.com/Satwik-P28/Atlas/issues/new/choose)

Comment on an issue before starting a larger task so work is not duplicated. Small documentation fixes can go straight to a PR. No code is needed to test the [offline demo](docs/QUICKSTART.md) and report feedback.

## 2. Set up your fork

Install Git and Python 3.12+. Fork [Atlas](https://github.com/Satwik-P28/Atlas), then replace YOUR_USERNAME below.

```bash
git clone https://github.com/YOUR_USERNAME/Atlas.git
cd Atlas
git switch -c fix/short-description
python -m venv .venv
```

Activate the environment:

- macOS/Linux: `source .venv/bin/activate`
- Windows PowerShell: `.venv\Scripts\Activate.ps1`

```bash
python -m pip install -e ".[dev,terminal]"
atlas demo --db-path var/demo.db
python -m pytest
```

Some optional research tests may skip with this minimal installation. A source checkout has no
terminal UI until `web` is built; `atlas serve` then prints `no built frontend found` and serves the
API only. For frontend work, install Node.js 22 and run:

```bash
cd web
npm ci
npm run build
cd ..
atlas serve --db-path var/demo.db
```

Open http://127.0.0.1:8000. For the full CI dependency set, research tests and browser setup, see the [detailed contributor reference](CONTRIBUTOR_REFERENCE.md).

## 3. Make your change

| Location | What to change |
| --- | --- |
| `docs/` | Guides and tutorials |
| `web/src/` | User interface |
| `src/atlas/cli.py` | Command-line experience |
| `src/atlas/mcp/` | AI client integration |
| `src/atlas/research/`, `src/atlas/evidence/` | Financial answers and evidence |
| `tests/` | Regression tests |

Keep changes focused. For code, add or update a relevant test and run it. For UI changes, include screenshots and keyboard checks. For documentation, try the commands you change.

## 4. Open a pull request

```bash
git status
git add path/to/changed-file
git commit -m "Describe your change"
git push -u origin HEAD
```

Open a PR against Atlas's `main`. Link the issue, describe the change and report what you actually tested, including failures or skipped checks. CI and maintainer review determine whether it is ready to merge.

## Important project rules

- Preserve evidence, units, periods, revision history and refusal behavior. Never invent a financial answer or weaken verification to pass tests.
- Use permitted or synthetic fixtures; do not commit credentials, private records or restricted vendor data.
- Keep the MCP server read-only by default and the unauthenticated terminal local.
- Review and test AI-generated contributions yourself. Follow [Apache-2.0](LICENSE) and the [Code of Conduct](CODE_OF_CONDUCT.md).
- Report security vulnerabilities privately according to [SECURITY.md](SECURITY.md).

For detailed engineering standards, data rights, testing commands and research rules, read [CONTRIBUTOR_REFERENCE.md](CONTRIBUTOR_REFERENCE.md).
