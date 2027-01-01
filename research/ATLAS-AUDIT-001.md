# ATL-AUDIT-001 — Repository and research audit

**Status:** UNREVIEWED DRAFT

**Date:** 2026-12-19
**Scope:** `Satwik-P28/Atlas` (public) and a separate private development repository (read during the audit).
**Mode:** read-only. No tracked file was edited. No commit, push, PR or merge.
**Deliverable location:** `research/ATLAS-AUDIT-001.md` in the working copy used for this audit
(untracked before publication).

## Verdict

**Not ready for a product specification or work order without fixing the blockers first.**
The evidence kernel and temporal model are substantive. But the two repositories have
diverged substantially, the live public `main` still contains the ATL-PROD-001 blockers,
the private development checkout is older and missing files the public product uses, and several
frozen/sealed research records constrain what can be claimed or reused. The full test suite
passes on the private development checkout (748 passed) only after installing the optional
`learning` extra; `requirements-dev.txt` does not exist.

---

## 1. Exact repository revisions (live checks, 2026-12-19)

Tools available: `git`, `curl`, `cloud_git`. `gh` is not installed; unauthenticated GitHub
REST works for the public repo and returns 404 for the private repository. For the private
development repository I used an authenticated workspace fetch and the checked-out worktree.
Private commit IDs, tree IDs, paths, and branch names are omitted from this public report.

### 1.1 Default branch heads and trees

| Repo | Default branch | Live head commit | Tree | How verified |
|---|---|---|---:|---|
| `Satwik-P28/Atlas` (public) | `main` | `435d6acfbd9c092fcaff394dcb964b43e378c3b6` | `8f51e31f041dd5065eb69c19647a9328c2039fe9` | `git ls-remote https://github.com/Satwik-P28/Atlas.git refs/heads/main`; GitHub API `/repos/Satwik-P28/Atlas/commits/main`; fresh `git clone` in a temporary directory |
| Private development repository | `main` | Withheld (private) | Withheld (private) | Authenticated workspace fetch; local worktree verified; unauthenticated API returns 404/credential prompt |

Public `main` commit date: 2026-12-16T11:04:53Z, subject
`ATL-FIX-002: preserve and verify footnoted numerical evidence` (merge of PR #90, per the API
pull data).

**Repo divergence is a finding.** Public `main` has 1,347 tracked files. Public `main` contains the
Phase 9.6/10 financial-answer files (`src/atlas/research/financial_answers.py`,
`table_cells.py`, `statement_scope.py`, `geometry_resolution.py`,
`src/atlas/terminal/answers_api.py`, etc.) that are absent from the private development
checkout. Public `main` also has `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`, `SECURITY.md`,
`CONTRIBUTING.md`, `CITATION.cff`; the private development checkout has none of those files.
The private development checkout is older than public `main` and carries separate research
directories that are not in public `main`; their details, paths, and revision IDs remain private.

Known older values re-checked:
- Public `main` `435d6ac` — **unchanged** (still head).
- PR #36 — it is an **open issue** (`[Design] Design a clear visual language for
  verification status`), not a PR.
- PR #85 — open, draft, unmerged, head `audit/atl-prod-001` `429e509` base `main` `3469525`.
- PR #86 — open, draft, unmerged, head `research/atl-gt-001` `38feae5` base `main` `3469525`.
- PR #91 — **closed, draft=True, merged=False**, head `atl-fix-003-total-debt` `9f85410` base
  `main` `435d6ac`.
- Issue #92 — open, body: "Atlas remains an experimental project. Known unresolved financial
  correctness and verification defects prevent release approval. This notice is not a
  substitute for fixing those defects."

### 1.2 Active branches (public repo, 36 from GitHub API `/branches?per_page=100`)

`atl-fix-001-db-path`, `atl-fix-003-total-debt`, `audit/atl-prod-001`,
`data/open-data-engine`, `docs/atlas-research-lead-20261203`,
`docs/contributor-onboarding`, `fix/answer-statistics-readiness-20261201`,
`fix/certificate-main-push-fallback-20261202`, `fix/exact-sec-snapshot-recovery-20261202`,
`fix/frozen-filing-boundary-recovery-20261203`, `fix/frozen-sec-response-diagnostics-20261202`,
`fix/offline-boundary-recovery-20261203`, `fix/offline-first-research-20261203`,
`fix/sec-contact-event-driven-analysis-20261202`, `main`, `release/v0.2.0-beta.2`,
`research/atl-adv-001-certificate-and-refusal-attacks`, `research/atl-gt-001`,
`research/atl-order-001`, `research/atl-temp-001`, `research/atlasbench-bootstrap`,
`research/authenticated-snapshot-pilot-20261203`, `research/cross-project-efficiency-20261205`,
`research/durable-receipt-gate-20261203`, `research/exact-rational-certificate-oracle-20261203`,
`research/independent-regret-locality-20261203`, `research/lean-formal-foundations-20261203`,
`research/mcp-response-folding-benchmark`, `research/offline-certificate-oracle-20261203`,
`research/regret-evidence-card-20261203`, `research/regret-literature-audit-20261203`,
`research/scheduled-verification-20261201`, `research/scientific-evidence-governance-20261202`,
`research/throughput-20261202`, `review/atl-gt-001-final`, `review/atl-temp-001`.

The private development repository's branch list and PR list could not be read
unauthenticated and `gh` is unavailable. Only the fetched checkout was inspected.

### 1.3 Open PRs in public repo (8)

| # | Draft | Head ref | Head sha | Base ref | Base sha | Title |
|---|---|---|---|---|---|---|
| 89 | yes | `review/atl-gt-001-final` | `13c0ca0` | `main` | `3469525` | docs(review): record independent final review of ATL-GT-001 |
| 88 | yes | `research/atl-adv-001-certificate-and-refusal-attacks` | `a6fd47e` | `main` | `3469525` | ATL-ADV-001: failing tests for seven certificate and refusal defects |
| 86 | yes | `research/atl-gt-001` | `38feae5` | `main` | `3469525` | Plan independent financial ground truth without spend |
| 85 | yes | `audit/atl-prod-001` | `429e509` | `main` | `3469525` | docs(audit): ATL-PROD-001 product audit - install, docs, issues, evidence semantics, certificates, roadmap |
| 84 | no | `test/malformed-html-table-properties` | `ace2686` | `main` | `3469525` | Pin the malformed-HTML table parser invariants |
| 83 | no | `fix/issue-19-footnote-citation-label` | `047c621` | `main` | `3469525` | Score a footnoted row label against the reviewed one |
| 82 | yes | `research/mcp-response-folding-benchmark` | `ee9364a` | `main` | `3469525` | Research: reversible MCP response folding and native codec controls |
| 81 | yes | `research/atlasbench-bootstrap` | `9117f85` | `main` | `3469525` | AtlasBench: synthetic development corpus and SEC candidate ingestion |

All 8 open PRs target the older base `3469525`, not current `main` `435d6ac`.
Source: `/repos/Satwik-P28/Atlas/pulls?state=all&per_page=100` (34 PRs total).

### 1.4 Open issues in public repo (57 open, 1 closed)

`open_issues_count` is 65 because GitHub counts open PRs too. The open non-PR issues are:

- #92 Atlas remains experimental: unresolved financial correctness and verification defects prevent release approval
- #79 Research priority: blinded filing QA and exact revision-impact coverage
- #73 [RQ-ATLAS-001] Publication Evidence Researcher: regret-locality evidence dossier
- #57 Create a guide for reproducing negative research results
- #55 Test comparison behavior with missing financial periods
- #54 Audit PDF memo export for pagination and disclosures
- #53 Add an independent macOS or Windows usability report
- #52 Design a JSON evidence export example for other tools
- #51 Test MCP tool input validation and error messages
- #50 Create a reproducible Jupyter notebook walkthrough
- #49 Design a safe local scheduling contract
- #48 Test database backup and restore with certificates
- #47 Measure startup and demo installation performance
- #46 Prototype a safe local read-only sandbox for Atlas
- #45 Write an evidence-first equity research memo example
- #44 Review bank-specific financial ratio definitions
- #43 Design multi-period financial comparison support
- #42 Test comparable-company normalization edge cases
- #41 Document DCF assumptions and terminal-value pitfalls
- #40 Validate a cash-flow statement reconciliation independently
- #39 Audit color contrast and chart labels
- #38 Improve GitHub Pages landing page information hierarchy
- #37 Create a concise Atlas product demo storyboard
- #36 Design a clear visual language for verification status
- #35 Improve financial certificate readability on mobile
- #34 Redesign empty states for first-time users
- #33 Add property tests for malformed HTML tables
- #32 Profile memory use of cold large-filing parsing
- #31 Document SEC publication-time uncertainty
- #30 Check evidence identifiers across SQLite and columnar projections
- #29 Create a synthetic CSV import edge-case fixture
- #28 Test amendments that do not change reported values
- #27 Add a Parquet market-data onboarding design
- #26 Design a redistributable open-data release and restore test
- #25 Benchmark columnar retrieval at 10 million rows
- #24 Evaluate optional XBRL DQC rule integration
- #23 Test duplicate and conflicting XBRL facts
- #22 Add synthetic fiscal-year boundary fixtures
- #21 Measure refusal precision and coverage separately
- #20 Create a certificate tampering threat matrix
- #19 Investigate Total assets footnote citation mismatch
- #18 Investigate note-only financial evidence resolution
- #17 Investigate untitled managed-basis reconciliation tables
- #16 Design a prospective independent financial QA evaluation
- #15 Derive independent checks for scenario sensitivity
- #14 Study numerical stability of financial ratios near zero
- #13 Test financial units and dimensional consistency
- #12 Check portfolio optimization certificates on tiny problems
- #11 Verify bond pricing and duration with finite differences
- #10 Audit DCF discounting against exact arithmetic
- #8 Add package README metadata for the next release
- #7 Publish a short tutorial on original versus restated financial facts
- #6 Independently verify one real SEC filing answer
- #5 Test Atlas MCP with a real client and document setup
- #4 Improve the answer certificate screen for keyboard users
- #3 Add a minimal Python example for evidence-backed financial answers
- #2 Test the offline quickstart on a clean machine

PR #91 (`ATL-FIX-003: correct total debt aggregation and evidence coverage`) is closed and
unmerged. The base `435d6ac` in PR #91 matches current public `main`.

---

## 2. Existing product functionality versus planned functionality

I read both READMEs, `docs/ARCHITECTURE.md`, `docs/QUICKSTART.md`,
`docs/KNOWN_LIMITATIONS.md`, `docs/MCP_GUIDE.md` (public), the CLI parser in
`src/atlas/cli.py`, the FastAPI app (`src/atlas/terminal/api.py`, `answers_api.py`), and the
React app (`web/src`).

### What a user can do today (public `main` @ `435d6ac`, v0.3.0-beta.1)

- Install the wheel `atlas-quant[terminal]==0.3.0b1` (`README.md:27-31`, verified by
  `pyproject.toml` dynamic version `__version__ = "0.3.0b1"` in `src/atlas/__init__.py:17`).
- Run the offline demo: `atlas demo --db-path var/demo.db` and `atlas serve --db-path
  var/demo.db` (`docs/QUICKSTART.md:26-32`). The demo uses archived SEC data and explicitly
  labelled synthetic figures (`docs/QUICKSTART.md:38-42`).
- Use a local web interface (`web/src/App.tsx`, `web/src/pages/`, React 19 + Vite) for company
  research, statements, metrics, charts, screeners, workspaces, and — in public `main` — an
  **Answer certificates** screen that builds and independently verifies a certificate on the
  demo data (`README.md:29-31`; `src/atlas/terminal/answers_api.py`).
- Use the CLI (`src/atlas/cli.py`, subcommands registered around lines 989-1181): `sec sync`,
  `sec history`, `sec filings`, `entity show`, `facts`, `asof`, `explain`, `bars import/show/
  validate`, `actions`, `reconcile`, `deps`, `validate`, `stats`, `demo`, `serve`, `mcp`,
  `verify-certificate`, `certificate verify`, plus `app` and `pack` commands for the
  application-package system.
- Use the MCP server (`src/atlas/mcp/`, `docs/MCP_GUIDE.md`) with 17 tools, read-only by
  default. On public `main`, `ATL-FIX-001` (`76300f0`) fixed `--db-path` for `serve` and `mcp`;
  the private development checkout predates that fix.
- Ingest real SEC filings with `atlas sec sync --cik ...` when
  `ATLAS_SEC_USER_AGENT` contains a contact address (`src/atlas/ingestion/sec_client.py:103-117`).
  Offline fixtures are committed under `fixtures/sec*`.
- Run research workflows in the library/CLI: point-in-time reconstruction, provenance,
  filed-claim/memo generation, quantitative backtests, institutional/bank models, learning
  experiments, economic lab, and application packages. These are exposed mainly through the
  API/UI and tests rather than one polished end-user workflow.
- In the private development checkout, the Phase 9.6/10 financial-answer engine and
  certificate-builder files are absent.

### Honest limits on "works"

- The certificate proves internal consistency and source identity, not economic truth
  (`README.md:66` public; `docs/KNOWN_LIMITATIONS.md`).
- No independent human financial-QA evaluation exists; the public README says so
  (`README.md:66`), and `docs/KNOWN_LIMITATIONS.md` records "No external human usability
  evaluation" and "No human annotators".
- The terminal is unauthenticated and local-only by default; `SECURITY.md` says not to deploy
  it on a public network.
- Several advertised tasks remain open as issues: untitled/note table handling (#17, #18),
  conflicting XBRL (#23), fiscal-year boundary fixtures (#22), DQC rules (#24), and the
  general release blocker #92.
- The private development checkout is older than public `main` and does not match the public
  0.3.0-beta.1 product described on GitHub.

---

## 3. Current architecture and technical debt

### Modules

- **Storage:** SQLite with WAL, migrations and schema (`src/atlas/storage/db.py`,
  `migrations.py`, `safety.py`, `sources.py`, `quality.py`). The ATL-PROD-001 audit
  measured schema 17 and 73 tables on public `main`. `docs/PLATFORM_MATRIX.md:7-8` states
  schema version 17; I did not find the 73-table count visibly stated there or in
  `docs/KNOWN_LIMITATIONS.md`. FTS5 is used for
  document/knowledge retrieval
  (`docs/PHASE9_5_DOCUMENT_INGESTION.md`, `src/atlas/research/knowledge.py`).
- **Core/evidence:** immutable evidence records, availability semantics, supersession lineage,
  point-in-time selection policy `atlas.select.point_in_time.v2` (`src/atlas/evidence/kernel.py`,
  `selection_sql.py`, `model.py`; `docs/ARCHITECTURE.md` §4). Two implementations exist —
  Python kernel (default) and SQL window functions — verified by differential tests.
- **Ingestion:** SEC client/facts/submissions/history/sync (`src/atlas/ingestion/sec_*`),
  market CSV and Alpha Vantage adapters (`market_csv.py`, `market_alphavantage.py`).
- **Entities/market:** issuer/security/listing master (`src/atlas/entities/master.py`);
  bars, calendars, corporate actions, split/total-return adjustment (`src/atlas/market/`).
- **Financial model / valuation:** compiler-backed financial runtime (`src/atlas/fec/`),
  valuation, finance math (curves, options, statistics).
- **Research/answer engines:** equity research, memo, claims, eligibility, institutions,
  regulatory, prices, knowledge retrieval (`src/atlas/research/`). Public `main` adds the
  filing-answer stack: `knowledge.py` + `table_cells.py` + `statement_scope.py` +
  `financial_concepts.py` + `financial_answers.py` + `geometry_resolution.py` +
  `certificate.py` / `certificate_verify.py` + `answers_api.py`.
- **Terminal/UI:** FastAPI read models and routes (`src/atlas/terminal/api.py`,
  `routes/`, `answers_api.py`, `read_models.py`) plus React/Vite frontend (`web/src/`).
- **MCP:** JSON-RPC-style local server and 17 tools (`src/atlas/mcp/`).
- **Other labs:** `quant/`, `institutional/`, `learning/`, `economic/`, `applications/`.
- **Packaging/scripts:** `pyproject.toml`, `Makefile`, `scripts/`, `benchmarks/`, fixtures.

### Data flow

1. Raw filing/market payloads are stored as source documents with SHA-256 and metadata
   (`storage/sources.py`, ingestion client).
2. SEC XBRL facts become evidence records with availability time, accession, period, unit,
   revision kind and supersession links (`evidence/kernel.py`).
3. Point-in-time selection groups by concept/period/unit, filters by cutoff mode, ranks by
   availability/quality/ingestion order, reports contradictions and completeness.
4. Terminal read models and the research answer engine read facts or knowledge tables.
5. The filing-answer path (public `main`) flattens HTML tables into cells, classifies table
   identity/scope, resolves a concept to one verified cell, runs typed arithmetic in the FEC
   runtime, independently recomputes it, and packages a certificate.
6. UI/API/CLI/MCP present the result and evidence.

### Technical debt found

- **Severe: repository split and stale development branch.** The private development
  checkout is older than public `main` (`435d6ac`) and lacks the files that public fixes/tests
  target. Any work order that names one repository can be invalid in the other. The private
  checkout also lacks `LICENSE`, `NOTICE`, `SECURITY.md`, `CONTRIBUTING.md`.
- **High: duplicate selection implementations.** Python `EvidenceKernel` and
  `selection_sql.py` mirror each other; correctness depends on differential tests, and
  changes must be made twice. `docs/ARCHITECTURE.md` says Python is faster and is the
  default. `docs/BENCHMARKS.md` and `docs/REPORT.md` say the SQL engine was not adopted.
- **Medium: stale architecture documentation in the private development checkout.** It
  reports older concept and schema counts than the figures ATL-PROD-001 measured on public
  `main` (schema 17, 73 tables, 33 concepts).
- **Medium: broken Makefile target in both checkouts.** `Makefile:157` (public) and the
  private checkout use undefined `$(PY)` for `terminal-data`.
- **Medium: `total_debt` derivation contract is inconsistent with its implementation.** The
  concept registry says both components must be present (`src/atlas/core/concepts.py:486-497`),
  but `read_models.py:740-758` treats a missing component as zero. A branch fix exists
  (PR #91) but is closed unmerged.
- **Medium: table identity classification is split between paths.** Production answer
  resolution uses the flattened `Cell` path and nearest-title heuristic; a newer geometry
  resolver (`geometry_resolution.py`) has stronger refusal logic but is used by the evaluation
  harness, not by `ConceptResolver`/`answers_api.py`.
- **Low/Medium: large READMEs and phase docs describe historical states**, with phase-numbered
  contracts and acceptance files that do not always match current behavior (ATL-PROD-001
  documents nine such contradictions).
- **Low: optional dependency matrix is large** (`dev`, `terminal`, `columnar`, `learning`,
  `optimization`, `open-data`), and the full test suite needs more than the documented
  contributor minimum.

---

## 4. Outstanding defects and the ATL-PROD-001 blockers (live `main`)

I re-read `docs/audits/ATL-PROD-001-product-audit.md` on branch `audit/atl-prod-001`
(PR #85, base `main` `3469525`, head `429e509`) and re-checked the code on **live public
`main` `435d6ac`** and in the private development checkout where the file exists.

### Blocker (a): `total_debt` double-count / missing component treated as zero

**Still present on live public `main`.** In `src/atlas/terminal/read_models.py:740-758`:

- line 741-743: `Decimal(str(metrics.get("long_term_debt", {}).get("value") or 0))` plus the
  same `or 0` for `short_term_debt`;
- line 758 note explicitly says "a missing component is treated as zero only when the other
  is present".

This contradicts `src/atlas/core/concepts.py:486-497` ("Both components must be present at the
same instant; a partial sum is reported as such rather than as total debt"). The same code
exists in the private development checkout. Downstream `ev` inherits the value
(`read_models.py:863-864`). ATL-PROD-001 recorded GOOGL FY2020 as `16,318,000,000` vs the
filing's `15,319,000,000` (+6.5%).

**Fix exists only on the closed, unmerged PR #91 branch** (`atl-fix-003-total-debt` `9f85410`):
it adds `src/atlas/core/debt.py` with `resolve_total_debt`, rewrites
`read_models.py` (`"resolved gross borrowings (current maturities counted once; lease
liabilities excluded)"`), and adds `tests/test_total_debt.py`. It is **not** on `main`.

### Blocker (b): cross-filing contradictions empty + non-amendment supersession edge

**Still present on live public `main`.** In `src/atlas/evidence/kernel.py`:

- `_candidate_supersedes` (lines 404-423) returns `not new.same_value(old)` whenever the new
  record has later availability, with **no check of revision kind, form type, or accession**.
  A later non-amendment filing with a different value for the same concept/period therefore
  supersedes the earlier filing.
- `_supersession_reason` (lines 394-402) even names this case `later_filing_same_period` for a
  non-amendment when accessions differ.
- `_groups_from_records` (lines 684-720) computes `conflicting` only from records with
  **identical latest availability timestamp** (`same_moment`) and more than one value. Values
  from different filings on different dates are not "same moment", so they do not populate
  `contradictions`. The latest filing's value is chosen silently.

Thus a cross-filing disagreement can yield `contradictions: []` while one value is selected,
and non-amendment filings create supersession edges. This matches the ATL-PROD-001 IBM
2013-06-30 cash finding (five values in six filings, one shown, `contradictions: []`). Issue
#23 ("Test duplicate and conflicting XBRL facts") is still open. Neither the private
development checkout nor public `main` shows a fix for this logic; PR #91 only adds
`candidate_facts` and `raw_doc_id` to the kernel, not the conflict rule.

### Blocker (c): untitled/note tables resolving as consolidated or classified unknown

**Still present in the production answer path on live public `main`.** The product path is
`ConceptResolver` → `FinancialAnswerEngine` (`answers_api.py:136-160`,
`financial_concepts.py:374-520`) over flattened cells created by
`FinancialAnswerEngine.cells()`.

- `cells()` calls `_statement_context()` (`financial_answers.py:146-179`), which
  (`financial_answers.py:805-832`) scans current and up to four previous blocks for the first
  line whose `classify_statement()` returns a truthy family. Untitled tables with no title
  line receive family `None`/`unknown`; note titles are accepted because
  `classify_statement` returns `("note", scope)` and line 827-830 checks only truthiness.
  A nearby earlier statement title can therefore be inherited.
- `ConceptResolver.resolve()` (`financial_concepts.py:399-433`) only excludes explicit
  non-consolidated scopes; unknown scope is not refused. It penalizes `note` family by 2
  points (line 410-411) and prefers a non-note when one exists, but if only a note or an
  unknown-scope table matches, it can still resolve and the answer carries `entity_scope:
  "unknown"` or a note family.
- Arithmetic `_require()` (`financial_answers.py:557-561`) refuses only explicit
  `{"segment", "parent", "subsidiary", "consolidating_member"}` scopes; both `unknown` and
  `note` pass that check.
- A newer `GeometryResolver` (`geometry_resolution.py`) has conditional refusals. It can
  refuse `statement_scope_unresolved` when the concept is printed only in notes or schedules,
  and `scope_mismatch` for non-consolidated columns. However, lines 286-303 explicitly accept
  unanimous note-only evidence when the table has schedule shape, and return `ambiguous` on
  conflicting notes. Its tests include note-only cases
  (`tests/test_financial_answer_hardening.py:128-158`). `GeometryResolver` is used by the
  `answer_semantics` evaluation/holdout code, not by the HTTP answer path /
  `ConceptResolver`.
- Issues #17 ("untitled managed-basis reconciliation tables") and #18 ("note-only financial
  evidence resolution") remain open.

So the bug is not removed on live `main`; it is only partially mitigated in the separate
geometry path.

### Other defects found on public `main` (with severity)

1. **High — ATL-ADV-001 adversarial tests remain unmerged (PR #88).** The public branch
   `research/atl-adv-001-certificate-and-refusal-attacks` records failing adversarial tests
   for certificate and refusal defects in claim, memo, and valuation verification. The PR
   title says seven defects. The branch report lists eight defect entries, including two
   provisional ones. The branch records no fix. PR #88 is open draft and unmerged.
2. **High — public issues #19, #23, #22, #24 remain open.** Footnote citation label mismatch
   (#19) has an unmerged fix PR #83; conflicting XBRL (#23) is blocker (b); no February
   52/53-week fixture (#22); XBRL DQC rules not run (#24).
3. **Medium — the private development checkout lacks public fixes.** It predates the
   `ATL-FIX-001` `--db-path` fix and the merged `ATL-FIX-002` footnote fix, both on public
   `main` (`76300f0`, `435d6ac`). It shows the old first-run `serve --db-path` / `mcp --db-path`
   behavior documented in ATL-PROD-001.
4. **Medium — footnote handling on public `main` is new and only recently merged.** The
   ATL-FIX-002 commits (5 commits ending `435d6ac`) add footnote refusal and scope checks.
   Prior to that, ATL-PROD-001 E1 recorded a footnote marker on a printed value aborting the
   answer path with `VerificationError`. The current code now fails closed with
   `footnote_*` refusal reasons, but there is no independent human review of the new
   qualification rules and issue #19 is still open.
5. **Medium — temporal period correctness (ATL-PROD-001 E4).** The flattened table path
   derives the period from the printed 4-digit year (`table_cells.py`), not from the filing's
   `period_of_report`; 52/53-week issuers can be shifted by one year. Geometry path has
   period checks, but issue #22 and the holdout report's fiscal-calendar caveat show this
   remains a known limitation.
6. **Low/Medium — duplicate/conflicting fact handling is only partly covered.** Duplicate
   tests exist, but cross-filing disagreement is not tested (issue #23, blocker b).
7. **Low — values can be shown with unknown scope without an explicit warning** because
   `entity_scope == "unknown"` is serialized as-is (`financial_answers.py:667, 763`) and not
   refused for single-value lookups.

---

## 5. Installation complexity and onboarding friction

**There is no `requirements-dev.txt` in either tree.** Dependencies are declared in
`pyproject.toml`.

- **Python version:** the private development checkout requires `>=3.11`; public `main`
  requires `>=3.12` and the README badge says Python 3.12+.
- **Core dependency:** `numpy>=2.5,<3`; public `main` also requires `tzdata>=2024.1`.
- **Optional extras:**
  - dev: `pytest>=8`, `hypothesis>=6`, `httpx>=0.27` (public adds `build`, `zstandard`,
    `PyYAML`);
  - terminal: `fastapi>=0.115`, `uvicorn[standard]>=0.30`;
  - columnar: `pyarrow>=15`;
  - learning: `scipy>=1.18,<2`, `scikit-learn>=1.9,<2`, `pyarrow>=15`;
  - public main also has `optimization` (`scipy`, `osqp`, `clarabel`) and `open-data`
    (`zstandard`, `pyarrow`, `duckdb`).
- **What I ran (private development checkout, Python 3.12.3, venv):**
  - `python3 -m pip install -r requirements-dev.txt` — not possible: file does not exist.
  - `python3 -m venv .venv`; `.venv/bin/python -m pip install -e ".[dev]"` — the system
    Python first refused globally managed install; inside the venv it installed. With
    `.[dev,terminal,columnar]`, the first full `pytest` run gave **4 failed, 744 passed**
    because `scikit-learn` was missing (`tests/test_phase6_learning.py`, 4 tests).
  - Then installed `.[dev,terminal,columnar,learning]` and ran full `pytest`:
    **748 passed, 8 warnings in 164.43 s** (exit 0). No failures.
- **Clone to first answer (documented path, public wheel):**
  1. `python3 -m venv .venv && source .venv/bin/activate`
  2. `python -m pip install "atlas-quant[terminal]==0.3.0b1"`
  3. `atlas demo --db-path var/demo.db` (about 24 s per ATL-PROD-001)
  4. `atlas serve --db-path var/demo.db` and open `http://127.0.0.1:8000`
  5. Select Answer certificates → demo company → gross profit → 2023 → build and verify.
- **Source checkout path (public `CONTRIBUTING.md:24-38`):**
  `pip install -e ".[dev,terminal]"`, `atlas demo --db-path var/demo.db`, `pytest`; for
  frontend `cd web && npm ci && npm run build` (Node.js 22). A source checkout without the
  built frontend prints "no built frontend found" unless installed from the wheel.
- **Missing data/secrets:** no paid data or API key is required for the offline demo. Real
  SEC ingestion requires `ATLAS_SEC_USER_AGENT` with a contact email
  (`src/atlas/ingestion/sec_client.py:103-117`, `cli.py:166-167,738-739`). Filing bytes for private
  research sets are not committed in public; those records and their details remain private.
- **Blockers/friction:**
  - `requirements-dev.txt` absent; the documented contributor install `.[dev,terminal]`
    does not run the full suite because `learning` tests need scikit-learn (as observed).
  - The private development checkout lacks the public `--db-path` fix and frontend/licence files.
  - `Makefile` `terminal-data` target is broken in both trees (`$(PY)` undefined).
  - Public repo's current `main` CI extras are broader than the contributor doc.
  - Windows/macOS standalone installs are not verified here (Linux only; the public platform
    matrix claims some macOS checks).
  - The public README now correctly uses the wheel install; the private development README is
    older and is not a clean public quickstart.

---

## 6. Existing benchmark and evaluation coverage

### Engineering/performance benchmarks present

- `benchmarks/bench.py`, `benchmarks/terminal_bench.py`, `benchmarks/phase5_bench.py`,
  `benchmarks/phase6_bench.py`; `benchmarks/out/bench.json` in development tree.
- `docs/BENCHMARKS.md` (Phase 1 environment: Linux 2 vCPU, Python 3.12.3, SQLite 3.45.1;
  ingestion ~4.4–4.5 s for 5,737 facts; point-in-time all concepts ~153–179 ms; provenance
  0.15 ms; terminal endpoint medians; run-to-run variance noted).
- `docs/PHASE4_BENCHMARKS.md` … `docs/PHASE9_2_BENCHMARKS.md`, `docs/EXECUTION_BENCHMARKS.md`,
  `docs/WORKFLOW_BENCHMARKS.md`.
- Scripts: `scripts/bench_*.py`, `scripts/benchmark_*.py`, `scripts/phase9_5_benchmark.py`.

### Retrieval/answer evaluations present

- **Phase 9.5 retrieval smoke benchmark** (`docs/PHASE9_5_RETRIEVAL_BENCHMARK.md`): 13
  questions, 6 real SEC documents (Apple/JPM), 6,551 passages; pre-registered gates hit@5
  ≥0.70, citation support ≥0.90, future leak =0, abstention recall ≥0.80. Recorded results:
  hit@5 0.9091, citation support 1.0000, leak 0.0000, abstention recall 1.0000, false
  abstention 0.0909. The doc itself says this is a smoke benchmark authored by one engineer,
  not an independent financial-QA evaluation, with no human-reviewed reference answers and
  no dense/hybrid baseline.
- **Answer-syntax prospective holdout** (public `docs/ANSWER_SEMANTICS_HOLDOUT_REPORT.md`):
  twelve FY2022-period-end filings, 54 questions (35 lookups, 12 arithmetic, 7 abstention
  probes), frozen before execution; baseline vs geometry resolver. Recorded: geometry
  combined exact-answer rate 70.21% vs baseline 48.94%; numerical accuracy 72.34% vs 53.19%;
  citation accuracy 86.84% vs 71.88%; period-header confirmation 100% vs 12.50%. The report
  states it is one prospective run and not a population estimate.
- **Research evaluation sets in the private development repository:** several private
  research records exist there (see §8). Their contents, metrics, counts, and dispositions
  beyond public-safe status statements remain private.
- **Other docs:** `docs/ANSWER_SEMANTICS_EVALUATION.md`,
  `docs/ANSWER_SEMANTICS_COHORT_V2_PROTOCOL.md` (design), `docs/RESEARCH_INTEGRITY_EVALUATION.md`,
  `docs/FOCUS_*`, `docs/BETA_EVALUATION_PACKAGE.md`.

### Missing or incomplete

- No independent human financial-QA evaluation and no human-annotated holdout on public
  `main`; `docs/KNOWN_LIMITATIONS.md` marks the external human usability evaluation NOT RUN
  and says no human annotators have validated labels.
- No blinded filing QA benchmark (issue #79), no independent verification of one real SEC
  filing answer (issue #6).
- No dense/hybrid/reranker comparison; Phase 9.5 had no such baseline.
- Columnar 10M-row benchmark not done (issue #25); no 52/53-week February fixture benchmark
  (issue #22); no cross-filing conflicting-XBRL evaluation (issue #23).
- No macOS/Windows independent usability report (issue #53); no public open-data restore
  test (issue #26).
- The private research records are not public evidence. See §8 for public-safe status
  statements; detailed execution records, results, and methodological assessments remain
  private.

---

## 7. Security, dependencies and licensing

### Licensing

- **Public `main`:** Apache-2.0 (`LICENSE` verbatim Apache 2.0; `pyproject.toml` sets
  `license = "Apache-2.0"` and ships `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`; public
  README badges and `docs/LICENSING.md`). `CITATION.cff` exists. `docs/LICENSING.md` lists
  two maintainer confirmations still open: employer/sponsor claim and future third-party
  contributor process.
- **Private development checkout:** no `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`,
  `CITATION.cff`, `SECURITY.md`, or `CONTRIBUTING.md` in the tree. Code in that checkout
  therefore has no licence file in its own checkout; the public repo is the licensed
  distribution.
- **Data rights are separate.** `docs/LICENSING.md` and `docs/KNOWN_LIMITATIONS.md` record
  that Nasdaq and Alpha Vantage files were committed before Phase 9.2, are not
  redistributable, are absent from artifacts, but **remain recoverable from the private
  development repository's earlier history** until administrative remediation. Prior clones
  could still contain those blobs. This is a material rights risk if that history is exposed.
- SEC-derived financial facts are not U.S. Government works in narrative form; reuse follows
  SEC terms. U.S. Government data (Treasury, EIA, NOAA, FFIEC, FDIC) is treated as public
  domain with attribution.
- Dependency licences (`docs/DEPENDENCY_LICENSES.md`, generated 2026-11-27): Python runtime
  dependencies listed (clarabel Apache-2.0, FastAPI MIT, httpx BSD-3, hypothesis MPL-2.0,
  numpy BSD-3/0BSD/MIT/Zlib/CC0, osqp Apache-2.0, pyarrow Apache-2.0, scikit-learn BSD-3,
  scipy BSD-style, tzdata Apache-2.0, uvicorn BSD-3); frontend bundled dependencies MIT /
  Apache-2.0. The inventory says no dependency is missing a declared licence and none is
  copyleft in a shipped artifact. This is an inventory, not a legal opinion; no hash-pinned
  dependency resolution is present in the private development checkout.

### SEC User-Agent and API limits/terms

- `src/atlas/ingestion/sec_client.py:3-18` implements fair-access policy: a descriptive
  `User-Agent` with a contact email is **required**; missing or no-`@` agent raises
  `SecPolicyError` before any request (`validate_user_agent`, lines 103-117). The CLI reads
  `--user-agent` or `ATLAS_SEC_USER_AGENT` (`cli.py:166-167,738-739`). `Makefile` even requires
  `ATLAS_SEC_USER_AGENT` for `sync-live`.
- Rate limit: configurable default **5 requests/s**, below the SEC's 10/s guidance
  (`sec_client.py:8-9`); 429/5xx are retried with bounded exponential backoff, honouring
  `Retry-After`; 403 raises a policy error; only documented `data.sec.gov` / `www.sec.gov`
  endpoints are queried. Requests store raw bytes with SHA-256, ETag and retrieval time.
- Alpha Vantage adapter (`src/atlas/ingestion/market_alphavantage.py:1-50`): public `demo` key
  is limited to IBM; production users must use their own key; terms of service apply. No
  paid provider is needed for the demo.
- Secrets handling: no API keys are needed for local workflows; credentials come from
  environment only; `.env` and `var/` are gitignored; public `SECURITY.md` says no credential
  files are tracked and a distribution audit scans for restricted data/secret shapes. The
  private development checkout could not be checked with that script (absent there); I found
  no tracked `.env` or key there during `git ls-tree`.
- Exposure: the terminal/API has no authentication, TLS, multi-user isolation or encryption;
  both public docs and `SECURITY.md` say to keep it local and not expose it publicly. This is
  acceptable for a local tool but a blocker for any hosted deployment.

---

## 8. Historical research records — status and constraints

I read the research record files available in the private development checkout and on public
branches. Where a record was not present, I say so. I did not alter or unseal anything. This
public report gives public-safe status statements only. It omits private results, metrics,
counts, classification labels, deviation and exclusion details, execution receipts, and
unpublished outcomes. For ATL-CONFIRM-002-v3 the exact public-safe statement is below.

| Record | Public source / visibility | Public-safe status | Effect on new directive |
|---|---|---|---|
| **ATL-ORDER-001** | Public branch `research/atl-order-001`; `research/atl-order-001/prior-art-temporal.md` | Documents only. No code, experiment, scoring, or confirmation data. | Not a negative result. No confirmation data exists here. It constrains novelty claims (prior art on year confusion and temporal reranking) and cannot be reused as a label source. |
| **ATL-ORDER-002** | Not present in public repo or verified records. | Could not verify the record live. It remains private or unavailable. | Treat any associated corpus as unavailable and do not reuse it as a fresh holdout until the record can be read under authorization. |
| **ATL-CONFIRM-002 / ATL-CONFIRM-002-v3** | Private development repository (sealed research records; details withheld) | Sealed research record. ATL-CONFIRM-002-v3 has been executed and is spent. It is not eligible for further confirmatory execution under the existing protocol. Merge authorization has not been granted. Detailed execution records, results, and methodological assessments remain private pending explicit disclosure authorization. | The set is spent; it must never be reused as a holdout or tuned against. It supports no clean prospective confirmation claim and no general retrieval or superiority claim. Do not overwrite sealed files or merge without owner authorization. |
| **ATL-R005** | Private development repository (sealed research records; details withheld) | Closed; permanently negative; frozen; spent. | R005 is permanently a negative result; its frozen rule cannot be retuned or replaced; no post-hoc rule may be substituted. Its sealed artifacts are consumed and cannot be promoted as a success or reused as a holdout. |
| **ATL-R006** | Private development repository (sealed research records; details withheld) | Closed; executed once; permanently negative; blocked for re-execution. | A negative result constrains the directive. No mechanism claim is allowed; no re-execution; R007 remains blocked; the frozen thresholds and tie-break stay frozen. |
| **ATL-COVERAGE-001** | Private development repository (sealed research records; details withheld) | Sealed dataset; executed once; spent; closed; not eligible for a fresh holdout. | The set is spent and must never be reused as a fresh holdout; no tuning against it. The proposed candidate comparison was not evaluated and must not be reported as a candidate result. Detailed results remain private. |
| **ATL-EVIDENCE-001** | Not found in public refs or verified private records. | Could not verify; record not found. | Do not cite or rely on it until the record is produced; do not assume a disposition. |
| **ATL-GT-001** | Public branches `research/atl-gt-001` (PR #86) and `review/atl-gt-001-final` (PR #89), both open draft; `docs/evaluation/ATL-GT-001-*.md` | Draft plan and review. No labels produced; no evaluation run; design not frozen in practice; not usable as a holdout. | Not a negative experiment result; it is an unfinished design. No gold exists yet, the confirmation design must not be changed retroactively, and no labels may be reused or tuned. |
| **ATL-FIX-003** | Public branch `atl-fix-003-total-debt`, PR #91 closed draft unmerged; body + `tests/test_total_debt.py` on branch | Not merged; fixes `total_debt` aggregation/coverage, adds debt certificate and audit checks, but is closed unmerged. It includes the fix for blocker (a). | Not a negative research result, but it constrains no merge/claim: the fix is **not in `main`**, so blocker (a) remains live. A new directive must not assume the fix shipped. |
| **ATL-PROD-001** | Public branch `audit/atl-prod-001`, `docs/audits/ATL-PROD-001-product-audit.md`, PR #85 open draft | Documentation-only audit at base `3469525`, release `0.3.0b1`, 2026-12-12. Three blockers and other defects listed; roadmap of 10 bounded tasks. No code changed. | It is the direct input to this audit. Its repair roadmap is not implemented on live `main` (except `--db-path` via ATL-FIX-001 and footnote handling via ATL-FIX-002). Blockers (a), (b), (c) remain as re-verified above. |
| **ATL-TEMP-001** (later) | Public branch `research/atl-temp-001` / `review/atl-temp-001` | Reviewed; not accepted; not independent confirmation; not usable as a holdout. | Cannot be reported as an improvement over retrieval or as a trial confirmation. The design is rejected; do not tune against it or reuse its corpus as a fresh holdout. |
| **ATL-ADV-001** (later) | Public branch `research/atl-adv-001-certificate-and-refusal-attacks`, PR #88 open draft | Open draft; unmerged; failing adversarial tests recorded for certificate and refusal defects. The PR title says seven defects; the branch report lists eight defect entries, including two provisional ones. No fix merged. | Any new directive that assumes certificates and claims are fully sound must account for these unrepaired defects. No merge authorization exists. |

**Additional later record not in the requested list:** `ATL-FIX-002` (public `main`, merged
2026-12-16 via PR #90) changes footnote evidence handling; it is not a research result but it
moves cross-filing/display behavior and should be treated as current product state.

---

## 9. Installation/test log (exact)

Working directory: private development checkout. Commands and results:

1. `python3 --version` → `Python 3.12.3`; `pip --version` → pip 24.0.
2. `python3 -m pip install -r requirements-dev.txt` → no such file. **No
   `requirements-dev.txt` exists in either checkout.**
3. `python3 -m pip install -e ".[dev]"` at system level → refused with
   `error: externally-managed-environment` (PEP 668). Not a repo defect; use a venv.
4. `python3 -m venv .venv`; `.venv/bin/python -m pip install -e ".[dev,terminal,columnar]"`
   → succeeded (installed numpy 2.5.5, fastapi, uvicorn, pyarrow, pytest 9.2.0, hypothesis
   6.177.1, httpx 0.29.0, etc.).
5. Full `.venv/bin/python -m pytest` with those extras → **4 failed, 744 passed, 1 warning
   in 146.21 s**. All 4 failures are in `tests/test_phase6_learning.py` and report
   `No module named 'sklearn'` (the `learning` extra was not installed).
6. Installed `.[dev,terminal,columnar,learning]` (adds scipy 1.18.1, scikit-learn 1.9.1),
   then full `.venv/bin/python -m pytest` → **748 passed, 8 warnings in 164.43 s** (exit 0).
   Warnings: `StarletteDeprecationWarning` for httpx TestClient, and sklearn `C` deprecation
   FutureWarnings. No failures.
7. I did not run the public `main` test suite (which has more tests and different extras).
   Public-branch test counts in other records were not re-run here and are not part of this
   audit's own results.

## 10. What I could not verify

- Private development repository branch list, open PRs, open issues, and commit history
  beyond the fetched checkout: unavailable; unauthenticated API returns 404 and `gh` is
  unavailable. I could not read `ATL-ORDER-002` or `ATL-EVIDENCE-001`.
- Live behavior of the public `main` answer path on real filings: I verified code and
  branches, not a browser/end-to-end run of the new public UI (no public checkout environment
  was installed for that; the private development test suite was run in the workspace). The
  ATL-PROD-001 and ATL-ADV-001 reproductions remain record evidence unless re-run.
- Public repo hosted CI status for `435d6ac`: not queried beyond commit data; the local
  workspace suite run is this chat's environment only.
- Web/UI correctness and accessibility: not viewed in a browser.
- Exact contents of third-party vendor blobs in private development history: not inspected
  or redistributed.

## 11. Required next actions (for Satwik)

1. Decide which repository is authoritative for the new directive. Public `main` has the
   newer product and fixes; the private development repository has the frozen research
   records. Do not keep two divergent mainlines without a stated reconciliation rule.
2. Before any product specification, resolve the three blockers on live `main`:
   (a) merge/port the PR #91 debt fix or implement it; (b) make cross-filing disagreement a
   contradiction and stop non-amendment supersession; (c) route the production answer path
   through the geometry/scope refusal logic (or fix `_statement_context`/`ConceptResolver`).
3. Decide the status of PR #85, #86, #88, #89, #91 and issue #92; do not auto-merge.
4. Provide/point to ATL-ORDER-002 and ATL-EVIDENCE-001 records if they are needed for the
   directive; otherwise treat them as unverified and do not reuse any associated data.
5. Confirm that ATL-CONFIRM-002-v3 remains spent and not eligible for further confirmatory
   execution, and that no new work reuses any private sealed set as a holdout or tunes
   against it.
