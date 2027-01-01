# ATL-PROD-001 — Atlas product audit

**Repo:** `Satwik-P28/Atlas` (public). **Base:** `main` @ `3469525f49ad660493fd9c289dc0d02ff9535d95`. **Release:** `0.3.0b1`. **Date:** 2026-12-12.
**No code was changed.** PRs #83 and #84 were read, not modified and not duplicated.
Linux, 2 vCPU, Python 3.12, fresh clone at `/tmp/atlas-clean` with its own `.venv`. Some
defects reproduce only with a derived document because no committed fixture has that shape;
each such case says so.

## 0. Verdict

The evidence kernel, supersession lineage, X-Ray provenance and certificate model are strong.
The defects are at the edges: the documented first run is broken, a real filing shape aborts
the answer path, and the metric layer can show a wrong number as verified.

1. `atlas serve --db-path …` is ignored, so the documented first run serves an empty database.
2. A footnote marker on a printed value aborts the answer path (`VerificationError`); the demo
   fails with it.
3. `total_debt` double counts the current portion: GOOGL FY2020 gives 16,318,000,000 where the
   filing says 15,319,000,000 (+6.5%), and `ev` inherits it.
4. Conflicting XBRL facts become silent supersessions: IBM cash at 2013-06-30 has five values
   in six filings; the answer shows one with `contradictions: []`.
5. A note-only or untitled reconciliation table inherits the last statement heading, so non-GAAP
   and note rows are labelled consolidated statements.

## 1. Clean install

```bash
git clone https://github.com/Satwik-P28/Atlas.git   # no credentials, 2.3 s
cd Atlas && python3 -m venv .venv
.venv/bin/pip install -e ".[dev,terminal,learning]" # source install, CONTRIBUTING.md:31
```

`README.md:27-31` documents the **wheel**, not the clone: `pip install "atlas-quant[terminal]==0.3.0b1"`,
then `atlas demo --db-path var/demo.db`, then `atlas serve --db-path var/demo.db`. Both install
paths were tried; both succeeded.

| Step | Result |
|---|---|
| `git clone` | OK, `HEAD = 3469525` |
| `pip install -e ".[dev,terminal,learning]"` | OK, `atlas-quant 0.3.0b1` |
| `pip install "atlas-quant[terminal]==0.3.0b1"` | OK, wheel ships the built UI |
| `atlas --help` (cold) | exit 0, **0.78 s** |
| `atlas demo` | exit 0, **23.76 s**, schema v17 |
| `atlas serve --db-path /tmp/wv/demo.db` | **wrong database**, see 1.1 |
| `atlas --db /tmp/wv/demo.db serve` | OK: `issuers: 5, evidence: 6524` |
| `atlas mcp --db-path …` | **ignored**, see 1.1 |
| `make terminal-data` | **fails**, exit 127, see 1.2 |
| `pytest --collect-only` | 1,567 collected (suite not run in full) |

New user view:

```
Atlas Phase 1 demonstration - database /tmp/wv/demo.db (schema v17)
A. Company research: Apple Inc. (real SEC data, archived payload)
   issuer : ISS-CIK0000320193 (Apple Inc.)   facts used: 6513  deduplicated: 216
G. Evidence-first answer: a certificate over a synthetic filing
   question   : what was gross profit in fiscal 2023?
   answer     : 21690.00 USD (Gross profit, 2023, CONSOLIDATED STATEMENTS OF INCOME)
   certificate: cfc5bd6ad6e0b929...  level=ARITHMETIC_VERIFIED
H. Dataset integrity and statistics
   validation: 0 error(s), 0 warning(s)
```

Good first impression. It is also the only part of the first run that works.

### 1.1 First-run failures

**(a) `serve --db-path` is accepted and silently ignored — blocker.** `README.md:31`,
`QUICKSTART.md:31,54` and `QUICKSTART_REFERENCE.md:68,71` use it, and `:71` says it "overrides
the global `--db`". The path is resolved once at `src/atlas/cli.py:1253`:
`db_arg = args.db or DEFAULT_DB`. `args.db_path` is never read; only `cmd_demo` re-reads the
flag (`cli.py:666`).

```
$ atlas serve --db-path /tmp/wv/demo.db --port 8197
Atlas terminal on http://127.0.0.1:8197 (database: var/atlas.db)
GET /api/health -> {"database":"var/atlas.db","issuers":0,"evidence":0,...}
$ atlas --db /tmp/wv/demo.db serve --port 8196
GET /api/health -> {"database":"/tmp/wv/demo.db","issuers":5,"evidence":6524,...}
```

The user follows the README and finds an empty terminal; the only clue is one startup line. The
wrong run also creates `var/atlas.db`, so later runs look set up.

**(b) `mcp --db-path` is ignored — same cause, worse result.** `docs/MCP_GUIDE.md:15-17,94,103,
112,122,129` tell every client to use it:

```
atlas mcp --db-path /tmp/wv/demo.db -> search_companies "Apple" -> count: 0, items: []
atlas --db /tmp/wv/demo.db mcp      -> search_companies "Apple" -> count: 1, Apple Inc.
```

An assistant configured exactly as documented asserts something false about the user's data. It
does not error.

**(c) No frontend in a source checkout.** `serve` prints `no built frontend found`. Documented,
but `CONTRIBUTING.md:31-38` runs `demo` and `serve` with Python extras only, so a contributor's
first run has no interface.

### 1.2 Other failures

`Makefile:157` uses `$(PY)`, which is never defined:

```
$ make terminal-data
scripts/build_terminal_db.py --db var/atlas.db --force
make: scripts/build_terminal_db.py: Permission denied
make: *** [Makefile:157: terminal-data] Error 127
```

`QUICKSTART_REFERENCE.md:82` puts the global `--json` after the subcommand:
`atlas: error: unrecognized arguments: --json`. The rule is stated at `:44-45`.
`QUICKSTART_REFERENCE.md:95-96` gives `error: snapshot directory does not exist
(path='var/focus/snapshots')`; the corpus needs `make focus-corpus`, described only in §7.

No failure came from the package: dependencies resolve and both installs finish clean.

## 2. Documentation truth

| # | Claim | Contradiction | Severity |
|---|---|---|---|
| D1 | `README.md:31`, `QUICKSTART.md:31`, `QUICKSTART_REFERENCE.md:68,71`: `serve --db-path` selects the database | `cli.py:1253` ignores it; `/api/health` shows `var/atlas.db`, `issuers: 0` | blocker |
| D2 | `MCP_GUIDE.md:15-17,103,122,129`: clients use `mcp --db-path` | same line; `search_companies` returns 0 instead of 1 | blocker |
| D3 | `QUICKSTART_REFERENCE.md:82`: `--json` after the subcommand | `unrecognized arguments: --json` | high |
| D4 | `QUICKSTART_REFERENCE.md:95-96`: verify-certificate needs only manifest and snapshots | `snapshot directory does not exist` | high |
| D5 | `ARCHITECTURE.md:108`: "Schema (v2, 22 tables)" | measured **schema 17, 73 tables**; Phase 1 record (`:3`, `:345`) linked as current at `README.md:55` | high |
| D6 | `ARCHITECTURE.md:98`: "32 canonical concepts" | `len(CONCEPTS) == 33` | low |
| D7 | `ARCHITECTURE.md:79`: "Four distinct times" | the table has five rows | low |
| D8 | `Makefile:42` advertises `terminal-data`; `:157` uses `$(PY)` | `Permission denied`, exit 127 | medium |
| D9 | `TERMINAL_CONTRACT.md:1-4`: "No terminal, HTTP server or UI is implemented" | `terminal/api.py` (1,989 lines) and `web/src/` serve the documented flows | low |

Correct, do not change: `README.md:21` 17 tools (`tools/list` returns 17); protocol versions
`2024-11-05` and `2025-06-18`; `-32601` on unknown methods; Python 3.12+; the PyPI pin; the
statement that certificates prove consistency and source identity, not economic truth; every
relative link in the six main documents resolves.

## 3. Issue triage

All 56 open issues were read. PRs #83 and #84 were read as diffs only.

| # | Claim | Reproduced on main? | State |
|---|---|---|---|
| 16 | No preregistered financial-QA protocol | No; `ANSWER_SEMANTICS_COHORT_V2_PROTOCOL.md` is marked "design only" | delivered; stale |
| 17 | Untitled managed-basis tables cause bad answers | Partly; now a **refusal** (`FINANCIAL_ANSWER_HARDENING.md` §6), no fixture | open: add fixture |
| 18 | Note-only evidence unresolvable | No; `test_financial_answer_hardening.py:136` accepts unanimous notes | mechanism fixed |
| 19 | `Total assets(a)` citation mismatch | **Yes**; `_citation_matches` compares labels literally, faithful citation scores `False` | live; **PR #83 fixes it** |
| 20 | No certificate tampering matrix | Partly; `CERTIFICATE_WALKTHROUGH.md` has three tamper cases | open |
| 21 | Refusal precision and coverage not separated | No; `ANSWER_SEMANTICS_HOLDOUT_REPORT.md` reports both | delivered; stale |
| 22 | No fiscal-year boundary fixtures | Partly; `WMT-FY2023` (January) exists, no February 52/53-week case | half done |
| 23 | Duplicate and conflicting facts untested | Duplicates tested; cross-filing disagreement is **not** (E7) | keep open, restated |
| 24 | No XBRL DQC rules | By design `dqc_rules: not_run` (`arelle_adapter.py`) | open |

Other open issues, one line each:

- **2** Clean-machine quickstart: install OK, `serve --db-path` not (D1) - open, answered here.
- **3** No minimal Python example - only `examples/stock_research_integration/` - open.
- **4** Certificate screen not keyboard-usable - no browser run - open.
- **5** MCP untested with a real client - false, `test_mcp_sdk_interop.py` - stale.
- **6** No independent SEC answer verification - no third-party record - open.
- **7** No original-vs-restated tutorial - false, `docs/examples/POINT_IN_TIME.md` - stale.
- **8** Package lacks README metadata - `readme` key missing - open, one line.
- **10** DCF discounting unaudited - conventions only - open.
- **11** Bond pricing unaudited by finite differences - no test - open.
- **12** Optimizer certificates unchecked - partly - open.
- **13** Units and dimensions untested - no dimensional test; see E9 - open, higher priority.
- **14** Ratios unstable near zero - no test - open.
- **15** Scenario sensitivity unverified - no test - open.
- **25** Columnar 10M-row benchmark - not checked (hardware) - open.
- **26** Open-data release/restore test - partly - open.
- **27** Parquet onboarding design - `pyarrow` extra only - open.
- **28** Amendments with unchanged values - no such pair - open.
- **29** CSV import edge-case fixture - partly - open.
- **30** Evidence ids across SQLite/columnar - partly verified - open.
- **31** SEC publication-time uncertainty undocumented - false, `HISTORICAL_AVAILABILITY.md` - stale.
- **32** Cold large-filing memory unprofiled - no artifact - open.
- **33** Property tests for malformed tables - work is **in PR #84** - open, do not duplicate.
- **34** Empty states undesigned - UI task - open.
- **35** Certificate unreadable at 390 px - no browser run - open.
- **36** Visual language for verification status - design task - open.
- **37** Demo storyboard - design task - open.
- **38** Landing page hierarchy - needs Pages site - open.
- **39** Contrast and chart labels - no artifact - open.
- **40** Cash-flow reconciliation unvalidated - no tie-out test - open.
- **41** DCF assumption pitfalls undocumented - partly - open.
- **42** Comparable normalization edge cases - partly - open.
- **43** Multi-period comparison undesigned - single-period only - open.
- **44** Bank ratio definitions unreviewed - partly - open.
- **45** Evidence-first memo example - `memo.py` exists, no example - open.
- **46** Read-only sandbox - no code - open.
- **47** Startup/demo timing unmeasured - measured here (1.2 s help, 23.8 s demo) - open.
- **48** Backup/restore with certificates - no certificate case - open.
- **49** Scheduling contract - no code - open.
- **50** Jupyter walkthrough - no notebook - open.
- **51** MCP input validation untested - false, `test_mcp_protocol.py:253-283` - stale.
- **52** JSON evidence export example - partly `/api/answers/certificate` - open.
- **53** macOS/Windows report - Linux only - open.
- **54** PDF memo export unaudited - `research/pdf.py` exists - open.
- **55** Missing-period comparison imputes values - false, `test_company_comparison.py:136,163` - fixed.
- **57** Guide for negative results - documented per phase - open.
- **73** Research dossier RQ-ATLAS-001 - process ticket - open.
- **79** Blinded filing QA priority note - priority statement - open.

Overlaps: #17/#18/#19/#23 are one subsystem and only #19 is live (PR #83); #22 overlaps #43 and
`test_filing_identity.py`; #2/#47/#53 are one clean-machine measurement; #18, #23, #51, #55 are
done and should be closed. **PR #83** (`047c621`) canonicalises row labels in
`answer_semantics.py`, bumps `EVALUATION_VERSION` to 10.0.3 and adds 97 lines of tests. **PR #84**
(`ace2686`) contains #83 plus three malformed-table property tests in `tests/test_properties.py`;
it is stacked on #83, so merging out of order conflicts.

Reproduction for #19 (committed `fixtures/answer_semantics/holdout_questions.json`, `H-9617-04`):
a citation of `Total assets(a)` for JPM `0000019617-23-000231` scores `False` against the
reviewed label `Total assets`. Expected `True`, with the printed label preserved.

## 4. Evidence semantics

Path: filing HTML -> `knowledge.py`/`table_cells.py` -> `financial_concepts.py`/
`statement_scope.py` -> `financial_answers.py` -> `certificate.py` -> `answers_api.py`; and XBRL
-> `sec_companyfacts.py`/`kernel.py` -> `read_models.py` -> `atlas facts` / `/metrics`.
**C** confirmed, **H** handled, **R** risk (code shows it, no committed reproduction).

**E1 Footnotes - C.** `knowledge.py:1118` builds the note string; `table_cells.py:147` keeps a
value marker; `financial_answers.py:247` drops footnotes; `:232` re-parses `binding.raw`. Demo
fixture with `21,690` changed to `21,690 (a)`:

```
resolution: resolved  value 21690  raw '21,690 (a)'  footnotes ['a']
ANSWER PATH RAISED: VerificationError unparseable value: '21,690 (a)'
  at financial_answers.py:255 in lookup_bound
```

The whole demo aborts in section G. Row-label markers are not detected; note text never reaches
the answer or certificate; `_footnotes` stores year labels (`'2026 | 2024 | 2025'`) as notes.
Correct: keep the marker as provenance, attach note text to answer and certificate, detect label
markers, never treat a year row as a footnote.

**E2 Untitled reconciliation - C.** `financial_answers.py:638-706` takes the nearest preceding
statement-shaped text. Derived document, untitled table with `Total assets 44,000` and
`Total assets, as adjusted 41,260` after the balance sheet: both rows get
`title='CONSOLIDATED BALANCE SHEETS'`, and the query resolves 41,260 with no conflict. Correct:
use the table's own caption or nearest short title; a reconciliation or note context is never a
consolidated statement; competing values are a conflict.

**E3 Note-only evidence - C.** Same cause. `Total assets 5000` under `Note 11. Pledged assets`
resolves as `title='CONSOLIDATED STATEMENTS OF CASH FLOWS' family='cash_flow'`; the answer never
mentions the note. Correct: store the heading, classify `note`, state it, refuse a consolidated
answer supported only by a note.

**E4 Fiscal period - R.** `table_cells.py:156` takes the printed 4-digit year; `period_of_report`
is loaded and never used. Derived 52/53-week document (year ends 2024-02-03, labelled fiscal
2023): asked 2023 returns 611,289 from the column ending 2023-01-28; asked 2024 returns 648,125.
Silent and issuer-dependent; no committed fixture has a February year end, which is #22. Correct:
map through `period_of_report`, report start and end, refuse an untieable column.

**E5 Segment vs consolidated - H.** Segment notes are classified and dropped for consolidated
requests; the committed `SEGMENT_BANNER` returns `not_found / no_candidate_row`.

**E6 Missing periods - H, wrong reason.** `gross_profit 2019` returns `no_candidate_row`;
`period_not_found` is declared (`financial_answers.py:41`) and never emitted. Correct: use it and
list the periods present.

**E7 Conflicting facts - C.** `selection_sql.py:89-99` fills `contradictions` only for equal
availability instants; a later disagreeing filing becomes `later_filing_same_period`
(`kernel.py:402-403`). Committed `fixtures/sec_ibm`, cash at 2013-06-30, six filings, five values
(9,558 / 10,072 / 9,409 / 9,715 / 9,561 million):

```
as_of 2013-08-15 -> 9,558,000,000  accession 0001104659-13-058041  contradictions: []
as_of 2015-11-01 -> 9,561,000,000  accession 0000051143-15-000009  contradictions: []
```

878 groups in the demo database hold two or more distinct values. Correct: report a contradiction
naming every value and accession; reserve supersession for an amendment.

**E8 Duplicate facts - H.** One-accession repeats collapse; identical later values make no edge
(0 of 2,820); the earliest evidence is chosen. Only `StatementTable.tsx:70-72` shows `v3` for
three identical observations.

**E9 Currency and units - C in metrics.** Guards exist (`core/units.py:52-70`) and are never
called there (`read_models.py:715`). With one EUR net-income record: `net_margin ->
0.2691506412181824` (EUR/USD shown as a margin). Additive metrics hard-code `"unit": "USD"`;
`"USD millions"` is compatible with `"USD"`, and `Quantity.add` returns 105 "USD millions" for
100 million + 5. Correct: require compatible units, emit `unit_mismatch`, inherit the input unit.

**E10 Amendments - H.** 10-K/A sets `revision_kind=amendment`, writes a supersession edge, keeps
the original. Apple FY2009 revenue answers 42,905,000,000; `atlas explain` still shows the
superseded 36,537,000,000. Minor: `evidence.supersedes` is always NULL; a retrospective change
gets `later_filing_same_period`; a Part III-only 10-K/A marks every fact `amendment`.

**E11 Unsupported calculations - C.** Committed `fixtures/sec_googl` FY2020: `LongTermDebt
15,319,000,000` + `LongTermDebtCurrent 999,000,000` = `total_debt 16,318,000,000`. `LongTermDebt`
is the total including current maturities (14,320 + 999), so the metric is overstated by $999m
(+6.5%) and `ev` inherits it. `read_models.py:740-758` also treats a missing component as zero,
against "Missing is not zero". Latent: `_fact_for` ignores `period_start`. Correct: sum non-current
+ current or use the total tag, record which, and return `missing` when a part is absent.

**E12 Attribution - H in X-Ray, C in the CLI.** `atlas explain` shows everything. `atlas facts`
(`cli.py:304-307`) omits period start, duration and evidence id:

```
revenue 2009-09-26 42,905,000,000 USD 0001193125-10-012091 10-K/A  (363-day year)
revenue 2009-09-26 12,207,000,000 USD 0001193125-10-238044 10-K    (90-day quarter)
```

`/statements` copies one accession onto the whole column (`read_models.py:482-492`) while a cell
may come from another filing (MSFT FY2024 column `0000950170-24-087843`, `operating_expenses`
`0000950170-25-100235`). Correct: print the period and evidence id; attribute per cell.

**E13 Rounding - H in storage, weaker at the API.** Values are canonical decimal strings and
floats are refused, but every metric `value` is `float(...)` (`read_models.py:636-887`), so "No
float money" is untrue of the JSON; no wrong number was observed. Display precision varies
(0/2/4/6 places) inside one table.

**Gap.** No committed fixture holds footnote text, an untitled reconciliation, a note-only table
or a 52/53-week year, and no test asserts footnote survival. The evidence layer is well tested;
the answer and metric layers are not.

## 5. Certificate semantics

**Can a valid certificate be read as evidence that an answer is financially true? No.**
`ARITHMETIC_VERIFIED` proves internal consistency and that the recorded inputs recompute to the
result; "nothing about the source is claimed". `SOURCE_VERIFIED` adds that the cell exists at
those coordinates in bytes whose digest is pinned and that the printed text matches. Neither
establishes availability at the cutoff, economic intent, honest authorship of an unsigned
manifest, or origin. The project states this correctly in several places.

Where scope is unclear or overstated:

| Place | Text | Problem |
|---|---|---|
| `demo.py:534-536` | `level=ARITHMETIC_VERIFIED` then "the cell is verified against its source table" | at that level the source is **not** verified |
| `certificate_verify.py:303` | `SOURCE_VERIFIED -> status: "valid"` | reads as "the answer is valid" |
| `cli.py:1222-1226` | exit 0 for ARITHMETIC/SOURCE_UNVERIFIED without `--strict` | scripts treat 0 as verified |
| `Answers.tsx:235` | button "Verify independently" | implies the answer was validated |
| `Answers.tsx:401-430` | level and status above green "pass" rows | no scope sentence in the card; the disclaimer sits in the answer card (`:348`) |
| `/api/certificates/verify` | `status: "valid"` plus a correct note | clients branch on `status` |
| README status, `QUICKSTART.md:35`, `CERTIFICATE_WALKTHROUGH.md` | "not economic truth" | correct; keep |

Minimum fix: status `source_authentic_arithmetic_ok` (or `economic_truth_verified: false`), the
disclaimer inside the verification card, a truthful demo sentence, no exit 0 for arithmetic-only
unless asked.

## 6. Roadmap

Ordered by user value; cost excludes review.

| # | Task | Problem solved | Acceptance test | Cost |
|---|---|---|---|---|
| 1 | Honour `--db-path` for `serve` and `mcp`; refuse a missing path | First run is empty; AI clients see no companies | `serve --db-path X` -> health database X and issuers > 0; `mcp --db-path X` -> demo issuer; missing path exits non-zero | 2-3 h |
| 2 | Keep footnote markers as provenance; carry note text into answer and certificate | Real 10-K values crash the answer path | Demo fixture plus one marker: demo exits 0, answer and certificate expose marker and text | 1-1.5 d |
| 3 | Correct `total_debt`; no zero for a missing part | A verified metric overstates debt by 6.5% and feeds `ev` | GOOGL FY2020 = 15,319,000,000 with both tags in `inputs`; missing rows give `missing` | 4-6 h |
| 4 | Report cross-filing disagreement as a contradiction | Two filings, one silent number | IBM 2013-06-30 cash reported inconsistent with all values named | 1-2 d |
| 5 | Identify tables by nearest heading; refuse note-only and reconciliation answers | Non-GAAP and note rows are quoted as consolidated statements | Untitled fixture resolves `not_found` or `note`; note-only answer states the note | 2-3 d |
| 6 | Unit guards in derived metrics; no hard-coded USD | EUR/USD shown as a margin | EUR input -> `missing` with `unit_mismatch`; unit inherited | 1 d |
| 7 | Put period start, end, fiscal year and type on every answer | "2023" cannot distinguish a quarter from a 52/53-week year | 52/53-week fixture returns 648,125 with dates; `atlas facts` prints duration and evidence id | 2-3 d |
| 8 | Fix D3-D8 | Three commands fail verbatim; architecture says schema v2 | Every documented command block runs in CI; page relabelled; `$(BIN)/python` | 4-6 h |
| 9 | Per-cell filing attribution | A column cites the wrong accession | Each cell's accession is in the column's accession set | 4-6 h |
| 10 | Close stale issues; merge clean-machine reports | Four issues are done; three ask one question | Issues closed with test references | 1 h |

Files: 1 `cli.py:1253,607,643`; 2 `table_cells.py`, `financial_answers.py`, `certificate.py`,
`fixtures/demo/`; 3 `read_models.py:740-758`, `core/concepts.py`; 4 `selection_sql.py`,
`kernel.py`; 5 `financial_answers.py:638-706`, `statement_scope.py`; 6 `read_models.py:700-810`,
`core/units.py`; 7 `table_cells.py`, `financial_answers.py`, `certificate.py`, `cli.py:304`;
8 docs and `Makefile:157`; 9 `read_models.py:482-492`, `StatementTable.tsx`; 10 GitHub only.

**Start with #1.** Two to three hours, it unblocks every new user's first ten minutes, and it
makes the product look broken while every number underneath is fine. Do not start #5 or #7
before #2.

**Limits of this audit.** No code change, no merge, no spend. No browser (Chromium unavailable),
so UI findings come from `web/src` and API payloads; issues #4, #35, #36, #39 stay unverified.
No full suite: collection plus 64 targeted tests. Windows and macOS were not run. E2-E4 and E9
use derived documents because committed fixtures lack those shapes.
