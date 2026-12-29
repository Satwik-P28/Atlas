# Changelog

All notable changes to Atlas. This project is a research system; entries describe behaviour and
research records, not marketing milestones. Versions before 0.2.0 are engineering phases of the
research programme and are documented under `docs/`.

## [0.3.0b2] — v0.3.0-beta.2 — 2026-12-27 (preparation)

Metadata and release-document preparation for the next experimental beta. **Not built, certified,
tagged or published yet.** Correctness work on pull requests #88 and #110 lands before the final
candidate is built and the new artifact hashes are recorded in `docs/RELEASE_GATES.json`.

### Changed

- Version `0.3.0b2` (label `v0.3.0-beta.2`) in the package attribute, web package, citation
  metadata and version-consistency test.
- `pyproject.toml` declares `readme = "README.md"` so package metadata carries a long description.
  Also added beta classifiers, keywords and a Python 3.12 classifier, and pointed the Changelog
  project URL at `CHANGELOG.md`. No dependency was added.
- README rewritten for the PyPI long description with absolute links and image URL. It states the
  experimental-beta limits, synthetic demo data and pending publication status.
- Release notes, readiness, known limitations, quickstarts, landing page and user-facing version
  references updated for beta.2. Existing limitations are kept in full.

### Not included

- No new artifact hashes, tag, GitHub release, PyPI upload or workflow dispatch. Historical beta.1
  hashes in `docs/RELEASE_GATES.json` and `artifacts/release/` are unchanged.

## [0.3.0b1] — v0.3.0-beta.1 — 2026-11-30

Stable institutional infrastructure from Phases 11 through 11.7, released without the
experimental natural-language financial query compiler. The release keeps as-reported and restated
facts distinct, states the policy a point-in-time answer used, and ships the dataset rights
registry inside the wheel so an installed Atlas can still make a licence decision.

### Added

- **Open-data engine.** Acquisition, derived observation tables and a reproducible benchmark for the
  registry's public dataset families, with errors recorded per dataset instead of skipped.
- **Rights-aware dataset registry.** Every dataset family carries a rights class, redistribution
  decision and review date; a missing registry raises instead of being read as an empty catalogue.
- **DuckDB and Parquet integration.** A columnar projection of point-in-time facts for analytical
  queries, with the same `evidence_id` as the transactional store.
- **Standalone MCP installation.** The stdio server runs from a base install with no extras and
  exposes seventeen tools, read-only by default; certified by a handshake and tool invocation.
- **Point-in-time and certificate demonstrations.** A generated point-in-time walkthrough and a
  four-case certificate walkthrough, both reproducible offline.
- **Wells Fargo XBRL instance-selection repair.** Filing documents are classified as cover, exhibit
  or usable instance; a cover page with no contexts is no longer treated as the whole filing.
- **Financial fact consistency checks.** Duplicate facts, contradicting values and dimensional scope
  are classified and reported before a value is accepted.
- **Canonical taxonomy equivalence classifications.** Concept families are grouped with explicit
  equivalence classes rather than inferred from label similarity.
- **Optional Arelle validation adapter.** Cross-checks an instance against a reference processor when
  Arelle is installed; Atlas does not depend on it.
- **Historical filing and amendment resolver.** `atlas.finance.filings` separates fiscal period,
  period end, filing date, acceptance time and acquisition time, applies `as_reported`,
  `latest_known` or `as_of`, and refuses ambiguous fiscal labels.
- **External application integration example.** A runnable stock-research example over the local API
  and MCP server.
- **Documentation.** Open-data, columnar, XBRL, model-validation, packaging and point-in-time
  documentation, plus updated known limitations.

### Fixed

- **The installed wheel shipped no dataset registry.** `Registry.load()` and every `atlas data`
  command failed outside a source checkout. The release build now stages a byte-identical copy into
  the package, verifies it inside both the wheel and sdist, and a test fails if the copy is absent.
- **The open-data benchmark imported the POSIX-only `resource` module at module scope.** Windows
  could not run any open-data command. The import is optional and peak RSS is reported as
  unavailable instead of crashing.
- **Tests imported an undeclared PyYAML.** It was satisfied only by an unrelated extra; it is now a
  declared `dev` dependency.
- **`py.typed` was declared but did not exist.** The claim was removed rather than invented.
- **DCF mid-year discounting was applied one period too far back.** `npv`/`discount` paid mid-year
  flows at `t + 0.5`; they now use `t - 0.5`, matching the stated convention and the independent
  reference model. The previously mirrored reference was corrected to state the convention.
- **Positive-definiteness diagnostics were platform-dependent.** `covariance_diagnostics` classified
  a singular sample covariance by `lambda_min > 0`, which macOS/Accelerate can satisfy with a
  round-off eigenvalue of order `1e-18`. The predicate now uses a documented relative floor.

### Changed

- Version `0.3.0b1` (label `v0.3.0-beta.1`) in the package attribute, web package, citation metadata
  and version-consistency test. Historical beta.2 release manifests, hashes and gate records are
  preserved unchanged.
- The README leads with as-reported versus restated data, financial provenance, reproducibility and
  the local MCP server.

### Not included

- The experimental natural-language financial query compiler and compositional query execution.
- The experimental semantic registry and unvalidated concept-recognition variants.
- The unfinished source-anchored receipt implementation.
- CDG integration and model-based query planning.
- FinanceBench questions, gold answers, derived case artefacts and any accuracy claim from that
  evaluation. Those remain in the private research archive and are not part of this release.

## [0.2.0b2] — v0.2.0-beta.2 — 2026-11-26

Corrective release. The `0.2.0b1` files were uploaded to PyPI and then deleted, and PyPI never
allows a deleted distribution filename to be uploaded again, so the release needs a new version
number. No research, data, schema or feature change is included.

### Fixed

- **Quickstart commands that did not run against the shipped CLI.** `atlas init --db var/atlas.db`
  fails with `unrecognized arguments: --db`, and `atlas --version` fails because no such flag exists.
  Every install instruction now uses the form the parser accepts — `atlas --db PATH init|doctor|migrate`
  (global option before the subcommand) and `atlas demo|serve|mcp --db-path PATH` — in README,
  RELEASE_NOTES, both quickstarts, the user guide, the installation, troubleshooting and verification
  pages, the landing page and the release runbook. `atlas doctor --json` is documented as the way to
  read the release version.
- **Python requirement stated inconsistently.** `docs/QUICKSTART.md` said 3.11 or 3.12 while the
  package requires 3.12+; it now says 3.12 or newer and marks 3.11 unsupported.

### Changed

- Version `0.2.0b2` (label `v0.2.0-beta.2`) in the package attribute, the web package and the
  version-consistency test. `pyproject.toml` still reads the version dynamically.
- Installation instructions lead with the published PyPI package, `pip install "atlas-quant[terminal]==0.2.0b2"`,
  with the release wheel kept as the verified alternative.
- `scripts/build_sbom.py` derives the component purl from `atlas.__version__` instead of a hard-coded
  version string, so an SBOM can no longer name the wrong release.

## [0.2.0b1] — v0.2.0-beta.1 — 2026-11-23

First integrated release candidate. It combines the FOCUS certificate stack, the financial-answer
semantics and geometry work, the prospective holdout, the price-movement intelligence stack, certified
revision impact and the ALFRED vintage study into one tree, and adds the release engineering needed to
install and audit it.

### Added

- **Release integration branch** `release/v0.2.0-beta.1` with a non-destructive history: the FOCUS and
  financial-answer stack, the v3.2 price-intelligence stack, certified revision impact (CRI) and the
  real-time vintage study (ALFRED) are merged rather than replayed, so each workstream keeps its
  provenance.
- **Self-contained installation.** The wheel now bundles the demonstration fixture subset and the
  built terminal. `atlas demo` and `atlas serve` work from an installed artifact with no source tree,
  no Node toolchain and no network.
- **Release build and manifest tooling.** `scripts/build_release_artifacts.py` stages fixtures and
  frontend assets, builds the wheel and sdist, writes `SHA256SUMS` and an artifact manifest with a
  dependency inventory. Hashing is explicitly not presented as signing.
- **Distribution audit.** `scripts/audit_distribution.py` scans the tracked tree and reachable history
  for restricted vendor data and credential shapes, and writes a machine-readable report.
- **Source-rights inventory.** `docs/DATA_RIGHTS_INVENTORY.json` records a rights basis for every
  tracked data class; a test fails if a data path has no entry.
- **Local API host guard.** Foreign `Host` headers are refused (`421`) and cross-origin state-changing
  requests are refused (`403`), which closes DNS rebinding against the unauthenticated local service.
- **Release gates.** `docs/RELEASE_GATES.json` and `docs/RELEASE_READINESS.md` record gate-by-gate
  state with evidence and commands.
- **Public documentation set**: README, quickstart, user guide, troubleshooting, known limitations,
  security policy, contribution guidelines, code of conduct, citation metadata, licensing status and
  data-provider notes.

### Fixed

- **Stale schema pin in the reproduction script.** `scripts/reproduce_phase9_2.py` asserted
  `fresh_schema == 13` while the migration chain had reached 14, so hosted CI failed on a
  deterministic-reproduction step that looked like a serialisation defect. It now compares against
  `LATEST_VERSION`; a regression test executes the script and asserts the committed reproduction
  artifact is regenerated byte-for-byte.
- **Availability-model conflict between two evidence stacks.** The price-evidence resolver treated
  every document whose availability was modelled (precision `unknown`) as uncitable, which would have
  made every ingested filing unusable in a price investigation after the Phase 9.6.1 correction. A
  modelled bound now resolves as `modeled_bound` with `availability_is_upper_bound: true`, keeps the
  stored `unknown` precision, and raises a disclosure warning; genuinely unknown timing still refuses.
- **Version drift.** `pyproject.toml` said 0.2.0, `atlas.__version__` said 0.1.0 and the web package
  said a third thing. The package attribute is now the single source, `pyproject.toml` reads it
  dynamically, and `/api/health` reports the release separately from the pinned HTTP contract version.
- **Undeclared test-time solvers.** The decision tests compare against OSQP and Clarabel, which were
  not declared anywhere, so a clean install silently lost the cross-check. They are declared in the
  `optimization` extra and installed by CI, with a test pinning both facts.

### Preserved

- Frozen answer-semantics artifacts: the first-run holdout results (baseline 23/47, geometry 33/47),
  the original gold labels, the preregistration and the append-only adjudications are unchanged and
  hash-verified by the archive audit.
- The historical research record is not reinterpreted as a new independent evaluation: the 47-question
  cohort remains post-holdout development data.

### Release status at v0.2.0-beta.1

- **Licensed:** Apache-2.0 applied with `Copyright 2026 Satwik Peddireddi`; the artifacts built after
  the grant carry the licence metadata and notices, and every pre-licence hash is superseded.
- **Data:** no restricted vendor material exists in the tree or in any artifact; nine Nasdaq/Alpha
  Vantage files remain reachable only in the development repository's earlier history, which is to be
  renamed `Atlas-development` and made private. Restricting visibility does not recall copies already
  downloaded.
- **Publication:** every engineering and licensing gate passes; the GitHub administrative steps
  (rename, visibility, repository creation, release, Pages) and the PyPI upload were not executed
  because this environment holds no administrative credentials. See
  `docs/PUBLIC_RELEASE_HANDOVER.md`.
- **Not run:** no independent human usability evaluation exists.

## Earlier phases

Phase-level engineering records live in `docs/PHASE*_RELEASE*.md`, `docs/FINANCIAL_ANSWER_HARDENING.md`,
`docs/ANSWER_SEMANTICS_HOLDOUT_REPORT.md`, `docs/research/` and the repository's commit history. They
are research records and are not rewritten by releases.
