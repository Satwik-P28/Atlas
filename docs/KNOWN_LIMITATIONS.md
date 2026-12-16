# Known limitations — v0.3.0-beta.1

Every item here is a statement about this release, not about what Atlas is trying to become. Where a
capability is absent it is named as absent, because a misleading "supported" label is worse than a
missing feature.

## Release status

| Limitation | Impact | Status |
|---|---|---|
| Nine Nasdaq and Alpha Vantage files remain reachable in the **development repository's** earlier history | Vendor terms do not permit redistribution; a clone of that repository taken before remediation can recover the blobs | **Not in any artifact** — the wheel, sdist, source snapshot and public candidate contain none. The migration is complete: development pushes now go to `Atlas-development`, which is not publicly readable (unauthenticated API returns 404). Restricting visibility does not recall existing copies. See [REPOSITORY_MIGRATION.md](REPOSITORY_MIGRATION.md) |
| One open-data bulk release has never been published or restored | The open-data engine's committed artefacts describe historical measurements of bytes that are not in the tree, so nobody has downloaded a published dataset and rebuilt from it | **Open.** Release pages, assets and the PyPI package for the published betas and this release exist (see below); what is missing is a bulk open-data release and an independent restore |
| No external human usability evaluation | Claimed usability is author-tested only | **NOT RUN**; package prepared, results absent, and no release claim depends on it |

## Publication state (verified 2026-11-30)

| Surface | Verified state |
| --- | --- |
| GitHub releases | `v0.2.0-beta.1` (2026-11-26), `v0.2.0-beta.2` (2026-11-27) and `v0.3.0-beta.1` (2026-11-30), all prereleases; the current one ships wheel, sdist, sanitized source snapshot, SBOM and `SHA256SUMS` |
| PyPI | `atlas-quant` 0.3.0b1 published on 2026-11-30 by trusted publishing (run `46509249667`). The wheel and sdist SHA-256 served by the PyPI JSON API equal the GitHub release assets. `0.2.0b2` remains published |
| Pages site | `https://satwik-p28.github.io/Atlas/` returns HTTP 200 and names `v0.3.0-beta.1` (deploy `46509492165`) |
| Hosted CI | `46507214192` (candidate `f27baf5`), `46508809489` (certification `1dd88f9`) and `46509494405` (published `main` `f547168`): **14/14 jobs each**. The PyPI run and the Pages deploy also succeeded; no failing workflow remains on `main` |
| Pull requests | PR #1 (`data/open-data-engine`) is merged as `f27baf5`; no pull request is open |
| PyPI metadata warning | The upload logs `long_description` / `long_description_content_type` missing, so the PyPI project page has no README body. The upload succeeded and the hashes match; correcting the metadata changes the wheel, so it is deferred to the next release rather than retro-fitted here |

## Product gaps

- **MCP is local, stdio-only and read-only by default.** Seventeen tools exist over the same
  services as the browser; there is no network transport, no resources/prompts, and the single
  mutating tool refuses unless the server was started with `--allow-mutations`. See
  [MCP_GUIDE.md](MCP_GUIDE.md).
- **PDF export is text and vector tables, not charts of the whole memo.** A memo exports as a
  paginated PDF (title page, sections, claim register, disclosures) as well as Markdown, HTML and
  JSON. The PDF carries the scenario bar chart only; there are no embedded page images.
- **Comparison is limited to companies already in the database, and to one period at a time.**
  `/compare` resolves two to six companies through the same concept resolver over a single
  period and reports currency, scale, consolidation-scope, statement-family and coverage
  differences as findings. A blocking finding marks the comparison invalid instead of producing
  a normalised table; there is no peer-set averaging, no cross-period trend comparison and no
  industry index.
- **Command palette covers ten entity classes, not every page action.** Companies, concepts,
  filings, questions, models, strategies, saved research, experiments, workspaces and packages are
  searchable and navigate to real routes; page-local actions (for example "save layout") remain
  keyboard shortcuts rather than palette commands.
- **Market-data onboarding is CSV only, and SEC/FRED ingestion stays on the CLI.**
  `/data` previews and imports CSV bars with a declared licence; Parquet, SEC sync and the FRED /
  ALFRED offline scripts are not reachable from the terminal.
- **No scheduler.** Monitoring is manual: nothing runs when Atlas is not running, and no background
  job claims to.
- **No authentication of any kind.** Single-user local by design. Any multi-user or network
  deployment requires a separate security design that this release does not contain.

## Data and research limits

- **Synthetic price data is the default.** Committed market fixtures are explicitly synthetic. Real
  prices require a user-supplied dataset; Atlas does not bundle licensed market data.
- **Coverage is narrow.** Financial facts are demonstrated on a small set of U.S. issuers (Apple,
  Microsoft, Walmart, Alphabet, IBM, Coca-Cola, 3M, JPMorgan, Goldman Sachs). Broad market coverage is
  not claimed and not measured.
- **Availability is frequently modelled.** For ingested filings the public-release instant is not
  observed; Atlas stores a conservative upper bound derived from EDGAR acceptance plus a publication
  lag, reports precision as `unknown`/`modeled_bound`, and refuses intraday claims built on it.
- **Answer-semantics results are development results.** The 47-question cohort was scored once and is
  now post-holdout development data, not an independent holdout. No human annotators have validated
  the new cohort.
- **Refusals remain.** Two unjustified abstentions (untitled managed-basis reconciliation tables) and
  two resolution failures (note-only evidence, a definitional ambiguity) are documented in
  [FINANCIAL_ANSWER_HARDENING.md](FINANCIAL_ANSWER_HARDENING.md). One citation mismatch remains
  (`Total assets(a)` versus `Total assets`).
- **Certificate semantics are bounded.** `SOURCE_VERIFIED` proves arithmetic consistency and source
  identity. It does not prove the economic interpretation is correct, and Atlas says so in every
  result.
- **Point-in-time reconstruction is bounded by stored data.** Vendor publication vintages are not
  available; price reconstructions are filtered by session date and reported as `unverified` at the
  cutoff rather than claimed as historically published values.

## Total-debt limits (ATL-FIX-003)

- **Multi-accession debt refuses on the latest complete contradictory vintage.** When several
  filing vintages report the same period, the latest applicable complete vintage decides. If
  that vintage reports an aggregate that conflicts with its complete component split, total
  debt refuses with `incompatible_operands` and discloses the contradiction. An older consistent
  filing is used only when explicitly selected by accession or when it is the latest applicable
  vintage at a historical cutoff.
- **Scale validation applies to mapping inputs only.** `SelectedFact` has no scale field. Real
  SEC `companyfacts` evidence reaches the resolver in normalized whole USD units: ingestion
  parses exact decimal values from the source unit (`USD`), rejects unit-kind mismatches, stores
  `unit=USD` and `currency=USD`, and preserves `accession_number`, `raw_doc_id` and
  `evidence_id` provenance. Evidence in scaled presentation units such as `USD millions` is
  refused as a unit mismatch rather than rescaled implicitly. Mapping inputs can carry an
  explicit `scale` field and any non-zero scale is refused.
- **Pre-ATL-FIX-003 SQLite databases fail closed on total debt.** Older databases can carry
  stale materialized metric snapshots (`atlas.materialized_metrics.v2` or earlier) or debt
  evidence without the accession-vintage coverage that the current resolver requires. Atlas
  does not return a mixed-vintage or automatically zero-filled debt value from those
  databases. Total debt resolves as a typed refusal, and valuation defaults return `debt:
  null` with a machine-readable unresolved status and reason. This is an intentional
  fail-closed compatibility limit; no in-place SQL migration rewrites stored evidence or
  snapshots. Supported recovery is to rebuild the database with the current code, for example
  `python scripts/build_terminal_db.py --db <path> --force`, or to re-ingest the issuer's SEC
  evidence and re-materialize its metrics (the model-version bump invalidates old metric
  snapshots). After recovery, unresolved issuers still require an explicit user debt
  assumption for DCF execution.

## Open-data and financial-normalisation limits (v0.3.0-beta.1)

- **No open-data bulk release has been published or restored.** The committed artefacts describe
  measurements of bytes that are not in the tree; nobody has yet downloaded a published dataset and
  rebuilt from it. The registry's rights decisions are recorded, not exercised end to end.
- **The columnar benchmark stops at 1M rows.** 100k and 1M rows were measured on one host. The 10M
  run was **not executed** (the host projected roughly 9 GB), and no result is reported for it.
  Peak RSS is reported as unavailable on platforms without the `resource` module.
- **Arelle is optional and DQC rules were not executed.** The adapter cross-checks an instance when
  Arelle is installed. XBRL US DQC rules were not run, so no DQC conformance claim is made.
- **The filing resolver needs an unambiguous label.** It refuses when the archive makes two fiscal
  readings defensible, and it reports the convention it used rather than guessing. Issuers with
  January/February year-ends and changed year-ends are the common refusal cases.
- **As-reported versus restated is modelled from filings, not from a vendor revision ledger.**
  Restatement is established by comparing facts across accession lineages; an amendment's existence
  alone is not treated as a restatement.
- **Coverage remains narrow.** The demonstrated corpus spans a small set of U.S. issuers. Broad market
  coverage is neither claimed nor measured, and no institutional-accuracy or independent financial-QA
  validation is claimed.
- **The FinanceBench evaluation is not part of this release.** No questions, gold answers, derived
  case artefacts or accuracy claims from it are included.
- **The experimental research stack is absent by design.** The natural-language financial query
  compiler, compositional query execution, semantic registry, source-anchored receipts, CDG
  integration and model-based query planning are not supported functionality in this release.

## Engineering limits

- **Windows and macOS are certified by hosted CI, not by the author's environment.** The release
  wheel installs and runs `init`, `doctor`, `demo`, the health endpoint and the MCP handshake on
  ubuntu-latest, macos-latest and windows-latest in hosted CI runs `46507214192` and `46508809489`
  (14/14 jobs each). The earlier Windows failure — `atlas.open_data.benchmark` importing the
  POSIX-only `resource` module at module scope, which broke every `atlas data …` command — was fixed
  before this release by making the import optional, and the hosted Windows job now passes.
  Author-side execution is macOS arm64 (Python 3.12.16); the real-SEC network journey was recorded
  on Linux only.
- **Chromium is the required browser; Firefox and WebKit are reported, not required.** Hosted CI
  runs `46507214192` and `46508809489` passed the certification journey on all three engines
  (Chromium blocking, Firefox and WebKit non-blocking by workflow design); locally only Chromium was
  executed (21/21). Responsive checks are limited to the viewports the acceptance scripts exercise,
  and no engine is claimed for a journey that did not run at the reported commit.
- **Builds are reproducible for one toolchain, and no more.** Wheel and sdist members are stamped at
  the commit time, so two builds of the same commit with the same interpreter, setuptools and zlib
  produce identical bytes. A different toolchain may not. Artifacts are hashed, not signed and not
  attested; verify by installing and running the acceptance commands.
- **The API contract version and package version are independent.** `/api/health` reports both; a
  contract change is a separate decision from a release bump.
- **Large filings are not streamed.** Parsed geometry is cached by document digest; a cold parse of a
  large filing is seconds per document and peak traced memory during profiling reached roughly 700 MB
  for the profiled batch. See [FINANCIAL_ANSWER_HARDENING.md](FINANCIAL_ANSWER_HARDENING.md) for the
  measurement conditions; consumer hardware with little memory should be tested before heavy batch use.

## Phase 10.6 additions

- **Column labels now come from the printed header, and disagreement is refused.** Filers that place
  currency symbols in their own columns or print Change columns between periods used to shift the
  flattened header one column left of the values, so a 2026 amount could carry a "2025" label.
  Periods and labels are read from the printed header slot sequence; a column the header cannot cover
  is reported as `period_column_ambiguous` and no certificate is issued for it, and the answer API
  refuses a citation whose label contradicts its period with 422 `citation_period_conflict`.
- **Chromium certification is 21 of 21.** Both earlier failures were real product defects, not
  selector noise: the frozen row-label column covered every statement value in a narrow panel, and
  saving an unchanged memo returned 422 so the export controls never appeared. Both are fixed. The
  report is `artifacts/browser/phase10_5_chromium.json`.
- **Firefox and WebKit have not passed locally.** The container can install their system libraries but
  has not been certified on them; hosted CI runs both and both pass in the release runs recorded
  above. Local execution remains Chromium-only, and no support claim is made beyond the hosted job.
- **Resource behaviour is audited in bounded cases, not fuzzed.** `scripts/audit_resource_limits.py`
  covers malformed HTML, a 4,000-row table, a 31 MB filing (refused at the 24 MiB ingestion limit),
  a 200,000-row CSV, a ZIP bomb and a 200-entry package (both refused), 200 concurrent invalid API
  requests, dropped connections and four concurrent MCP sessions. Peak RSS stayed at 129 MB.
  Expensive model requests were **not** run: no provider is configured.
- **One real filing is certified, not a corpus.** Apple's FY2026 10-K is the live acceptance case;
  filers with very different table shapes are not covered by that evidence.
- **Restricted market data remains reachable in this repository's published history.** See
  [REPOSITORY_EXPOSURE_AUDIT_PHASE10_6.md](REPOSITORY_EXPOSURE_AUDIT_PHASE10_6.md); the clean-history
  candidate and every built artifact contain none of it.
