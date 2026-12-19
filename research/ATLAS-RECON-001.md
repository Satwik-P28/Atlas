# ATL-RECON-001 — Repository Reconciliation Audit

> **UNREVIEWED DRAFT.** This record has not been independently reviewed.
> It is a read-only reconciliation audit, published record-only as a draft pull request.
> It authorises no merge, sync, rebase, overwrite or content transfer.

| Field | Value |
| --- | --- |
| Work order | ATL-RECON-001 |
| Date | 2026-12-19 |
| Governing ruling | ATL-AUDIT-001-R1 (2026-12-19), "Atlas: Product, Research and Open-Source Adoption Directive" |
| Canonical public repository | `Satwik-P28/Atlas` (public) |
| Private experimental workspace | `Satwik-P28/Atlas-development` (private) |
| Public main audited | `435d6acfbd9c092fcaff394dcb964b43e378c3b6`, tree `8f51e31f041dd5065eb69c19647a9328c2039fe9` |
| Development main audited | `6f1870cf58f90819ef6eb87dca4dea0a420d0bbc`, tree `7d998dd1196db66ec19dfed739a5756394458a2c` |
| Spend | 0 (zero spend) |
| Side effects | None on either repository, except the record-only draft pull request that carries this file |

## 1. Scope and method

This audit answers tasks 1 to 7 of ATL-RECON-001. It is read-only on both histories.

- Public history: fresh clone of `Satwik-P28/Atlas` (all branches and pull refs available for the audit).
- Private history: the existing private checkout at `6f1870c`, fetched into the audit clone for comparison.
- Pull request #91: read through the public GitHub API, including its files, comments, reviews and timeline.
- No repository was merged, rebased, rebased-onto, or overwritten.
- No test suite was run. This audit compares trees, patches, metadata and published review records.
- No private source text, private record text, private research result or secret value is published here. Private material is represented only by aggregate repository metadata: counts, sizes, commit ids and neutral categories.

## 2. Task 1 — ancestry and unique commits

### 2.1 Common ancestor

**There is no common ancestor.** `git merge-base` exits with status 1 for public main `435d6ac` and development main `6f1870c`.

The two main histories are unrelated in Git. They share no commit object and no root commit.

| Item | Public `Atlas` main | Private `Atlas-development` main |
| --- | --- | --- |
| Root commit | `807a96206177bb6ec07d3d5547d045a0c101150c` (2026-11-26) | `44a12dcb5f472aa5b1e1cfc3b4ebcc37d50d5889` (2026-11-02) |
| Total commits | 112 | 139 |
| Merge commits | 24 | 10 |
| Head commit | `435d6acfbd9c092fcaff394dcb964b43e378c3b6` | `6f1870cf58f90819ef6eb87dca4dea0a420d0bbc` |
| Head date | 2026-12-16 06:04:53 -0500 | 2026-12-15 01:09:18 -0500 |

### 2.2 Unique commits and exact counts

Because no common ancestor exists, every commit on each side is unique to that side.

- Unique to public main since the would-be merge base: **112 commits** (`435d6ac` included; root `807a962` included).
- Unique to development main since the would-be merge base: **139 commits** (`6f1870c` included; root `44a12dc` included).
- Commits in both histories: **0**.

Full commit ids are in Appendix A (public) and Appendix B (private, ids with neutral category tags).

### 2.3 Effective content relationship

Git ancestry is empty, but the public root is a **fresh-history sanitised snapshot** of development-side content.

- Public root `807a962` message: "Atlas v0.2.0-beta.1 distribution source. Sanitized snapshot of `770f1eb47790c7c5b0129fae43960c616c96f331` with restricted vendor data excluded. Provenance: `docs/PROVENANCE_MAPPING.json`."
- `docs/PROVENANCE_MAPPING.json` records `original_commit` `36c7ee8e09862dd9bcea6d1927a72650a7308937` (2026-11-26T19:17:08+00:00) and `sanitized_commit` `8e3da8fe6492c7fc672c695ccc66d8c5a9e3b163`, with 1089 tracked files in that snapshot.
- None of `770f1eb`, `36c7ee8e` or `8e3da8f` is reachable in the fetched histories of either main.
- Closest reachable development commit by tree content is `f7e90ab9cf5fe19a363279f16b2ca8c7bd7e3a4b` (2026-11-13, the 54th development commit): 741 paths in common with public root `807a962`, **686 identical**, 55 different, and 353 public-root-only paths. Public root has 1094 files.
- The snapshot adds release packaging, CI, docs and tests. It also keeps Phase 9.6 content that development later removed in commit `644448d4fbb3414c9c8045f5a86030ef34bfe2df`.

This content relation is not Git ancestry. A future integration must not assume a fast-forward, merge-base or three-way merge.

## 3. Task 2 — side-by-side comparison at head

Tree delta from public main to development main: **985 paths** (655 public-only, 248 private-only, 82 modified in both), +267,039 / -699,199 lines. Of 692 shared paths, 610 blobs are identical.

| Area | Public main | Private main | Comparison |
| --- | ---: | ---: | --- |
| Root files | 20 | 7 | Public has LICENSE, NOTICE, THIRD_PARTY_NOTICES, CITATION, SECURITY, CONTRIBUTING, CHANGELOG, release notes |
| `.agents` | 1 | 0 | Public only (research lead skill) |
| `.github` | 28 | 1 | Public has 21 extra workflows, issue templates and PR template; private has an older `ci.yml` only |
| `src` | 191 | 125 | Public has 66 public-only modules; 23 shared modules differ; no shared private change is ahead of public (the shared delta is duplicate or behind; private tree lacks ~33k lines relative to public) |
| `tests` | 112 | 52 | Public has 62 public-only tests; 18 shared tests differ; private has 2 private-only tests |
| `web` | 82 | 70 | Public has 12 public-only files; 20 shared files differ |
| `docs` | 374 | 211 | Public has 163 public-only docs; private has private-only docs only inside `research/` |
| `research` | 5 | 245 | Public has claims/formal/provenance; private has private-only research records (63.82 MB) |
| `research-governance` | 5 | 0 | Public only |
| `scripts` | 113 | 35 | Public has 78 public-only scripts |
| `data` | 51 | 0 | Public only (open-data manifests) |
| `fixtures` | 115 | 82 | Public has 33 public-only fixtures |
| `artifacts` | 230 | 106 | Public has 124 public-only artifacts |
| `experiments` | 12 | 0 | Public only |
| `licenses` | 2 | 0 | Public only |
| `benchmarks` | 5 | 5 | Identical count; no diff reported |
| `examples` | 1 | 1 | Different files: public has stock research demo; private has an MCP client example |

The rows account for all 1,347 public files and 940 private files.

### 3.1 Code and product surface

- Public main is ahead of private main in every shared product area. Public-only modules include `src/atlas/open_data/` (19 modules), `src/atlas/decision/`, certificate and verifier modules, financial answer modules, table geometry/cells, answer semantics, PDF, investigations and price-movement modules. Private main has none of these directories.
- Public has the ATL-FIX-001 database-path fixes (`a69c177` to `76300f0`) and the ATL-FIX-002 footnote-evidence fixes (`f4645a0` to `435d6ac`). Private main has neither set; private `src/atlas/cli.py` retains the older `--db-path` handling, and footnote handling in private is limited to older `knowledge.py` and `migrations.py` code.
- No shared private `src` change is ahead of public main. The shared delta is duplicate (MCP) or behind public. There is no evidence of a private product fix that is ahead of public main.
- Public has a complete `src/atlas/mcp/` implementation (classes `MCPServerConfig` and `AtlasMCPServer`). Private has a separate, different MCP implementation (class `McpServer`) added in `dfc7d0ed` on 2026-12-01. This is duplicate work, not the same patch.

### 3.2 Tests

- Public has 112 test files. Private has 52.
- Private-only tests: 2 files (one MCP test and one private research-harness test).
- Public-only tests cover the public product and its review gates, including footnote evidence, open-data release and columnar tests, MCP protocol and SDK interop, certificate and decision tests, answer semantics, packaging and distribution rights.
- No test suite was executed in this audit.

### 3.3 Documentation and research records

- Public docs total 374 files, including licensing and rights documents (`LICENSING.md`, `DATA_LICENSING.md`, `DATA_RIGHTS_INVENTORY.json`, `DEPENDENCY_LICENSES.*`), `SECURITY.md`, `CONTRIBUTING.md`, `QUICKSTART.md`, release and governance records.
- Private docs total 211 files. Shared private docs are not ahead of public. Private-only documentation sits inside private-only directories under `research/` and is not part of the public documentation set.
- Public research record: 5 files under `research/` (claim registry, Lean formal claim, provenance snapshot) plus 5 files under `research-governance/`.
- Private research record: 245 files under `research/`. This is the main private-only substance; see Task 4.

### 3.4 Dependency and build configuration

`pyproject.toml` differs substantially:

| Item | Public main | Private main |
| --- | --- | --- |
| Build backend | `setuptools>=77` | `setuptools>=68` |
| Version | dynamic from `atlas.__version__` | static `0.2.0` |
| Python | `>=3.12` | `>=3.11` |
| Licence metadata | SPDX `Apache-2.0`, licence files declared | none |
| Core dependencies | `numpy>=2.5,<3`, `tzdata>=2024.1` | `numpy>=2.5,<3` |
| Extras | `dev`, `optimization`, `open-data`, `learning`, `terminal` | `dev`, `columnar`, `learning`, `terminal` |
| Project URLs | public repository links | none |

`requirements-learning.lock` is identical on both sides. `Makefile` and `.gitignore` are older and smaller in private (3 insertions / 105 deletions from public to private across those two files). Private `ci.yml` is older and smaller than public `ci.yml` (203 lines removed from public to private).

## 4. Task 3 — equivalent patches that differ only by commit hash

### 4.1 Exact patch equivalence

**No pair of commits is equivalent by patch only.** Check method: stable `git patch-id` over every non-merge commit in each complete history.

- Public unique patch ids: 88 (from 112 commits, including 24 merges).
- Private unique patch ids: 129 (from 139 commits, including 10 merges).
- Shared patch ids: **0**.
- Post-snapshot blob-introduction pairs (same path and same new blob introduced by a public commit and a private commit after the snapshot point): **0**.

No public commit is a cherry-pick or rebase of a private commit, or the reverse.

### 4.2 Content-equivalent or duplicate work

| Work | Public side | Private side | Finding |
| --- | --- | --- | --- |
| v0.2.0-beta.1 base content | Root `807a962` (sanitised snapshot) | Snapshot source at `f7e90ab` (plus unreachable `770f1eb` / `36c7ee8e`) | 686 of 741 shared paths identical; not a commit-level equivalent |
| MCP server | Root `807a962` and later edits (`21c9946`, `f4645a0`) | `dfc7d0ed` (2026-12-01) | Two different implementations on the same paths; duplicate work; private implementation has no later maintenance |
| Phase 9.2 reproduction | `scripts/reproduce_phase9_2.py` (public newer) | `54f1a4c` and merge `07c2641` | Duplicate older work |
| Phase 9.6 material | Present in public root and later public docs/artifacts | Added `2692d03`, `f7e90ab`, then reverted by `644448d` | Public keeps work that private main reverted |
| ATL-FIX-001 / ATL-FIX-002 | Public commits listed in Appendix A | None found on private main | Public only |

## 5. Task 4 — private-only change summary

Private-only delta is measured from public main to private main: 248 private-only files (63,852,490 bytes, 63.85 MB) plus 82 modified shared files.

| Area type | Count | Detail |
| --- | ---: | --- |
| Product fixes | 0 | No private-only product fix ahead of public main. No shared private change is ahead of public; the shared delta is duplicate (MCP) or behind public. Private has no new product module. |
| Private research records | 245 files | All under `research/`: 82 `.py`, 74 `.json`, 36 `.jsonl`, 40 `.md`, 13 checksum/text/log files. 63.82 MB total. |
| Experimental code | 82 `.py` files inside `research/` + 1 test | Harness and tool code inside private-only research directories; one private-only research-harness test. |
| Infrastructure | 0 | No private-only CI, packaging or tooling ahead of public. Private CI, Makefile and pyproject are older. |
| Superseded private files | 19 files + 1 revert commit | 19 private-only research files duplicate later private-only files. Commit `644448d` reverts Phase 9.6 content on private main. |
| Duplicate work | 6 shared MCP files + docs/example + 2 tests; 2 phase 9.2 commits | See Section 4.2. |

### 5.1 Private-only research material (aggregate)

The 245 private-only research files total 63,823,815 bytes (63.82 MB) and sit in 11 directories under `research/`. They include research records, checksum/text/log files, data ledgers and research-harness code. With the 2 private-only tests and 1 private-only example (28,675 bytes), the full private-only delta is 248 files and 63,852,490 bytes. No private record text, result, score or metric is reproduced.

### 5.2 Duplicate and superseded work

1. **Duplicate private research files.** Some private-only research files are earlier duplicates of later private-only files inside private history. Only final non-duplicate files are candidates for any later use. No private research result is published or relied on here.
2. **Private research outcomes.** This report publishes and relies on no private research outcome, score, decision, status or classification. No private research record has been independently verified in public.
3. **Development revert `644448d`.** Private main restored an earlier tree and removed the Phase 9.6 files. Public main still contains Phase 9.6 content from the snapshot. This is a divergence in product content, not a fix to port.
4. **MCP server duplicate.** Both sides implement MCP on the same paths with different classes and APIs. Private `dfc7d0ed` is not an ancestor or descendant of public MCP commits. Public has more tests and later fixes.
5. **Phase 9.2 reproduction duplicate.** Public `scripts/reproduce_phase9_2.py` is newer than the private script commits.
6. **Private shared-file delta.** No shared private change is ahead of public; the shared delta is duplicate (MCP) or behind public. Only 11 of the 82 private blobs match a blob found in public history. The other 71 are content and age judgments made by comparison, because the histories are unrelated. No shared private file should be copied over public main.

## 6. Task 5 — closed PR #91 (ATL-FIX-003)

### 6.1 Verified state from the public API

| Item | Value |
| --- | --- |
| Title | ATL-FIX-003: correct total debt aggregation and evidence coverage |
| Number | 91 |
| State | Closed, not merged (`merged: false`), draft |
| Created | 2026-12-16T12:18:11Z |
| Closed | 2026-12-16T20:01:06Z |
| Base | `main` at `435d6acfbd9c092fcaff394dcb964b43e378c3b6` |
| Head branch | `atl-fix-003-total-debt` at `9f8541041208d9fa1768753bbbc2a8ac33189e84` (tree `36aa3cd1325ab0c4aeb0d611114282443558d2ef`, parent `2751e766022cb68e164632d97737186a63c4df72`) |
| Commits | 8: `d26fad5`, `d4b1b11`, `6deebb5`, `2ff6d12`, `25bc29c`, `4c04f9a`, `2751e76`, `9f85410` |
| Diff size | 37 files, +7173 / -174 |
| Branch status | Branch still exists at `9f85410`; PR comments preserved |

### 6.2 Review and decision record

- Independent exact-head reviews returned **NEEDS_WORK** at every reviewed head: `6deebb5`, `2ff6d12`, `25bc29c`, `4c04f9a`, `2751e76` and `9f85410`.
- At the final head `9f854104`, the exact-head review (Round BR) reported three remaining verifier gaps: (1) exact Decimal sums round at the default 28-digit context, (2) included-only certificates bypass paired metadata compatibility, and (3) finance and capital lease components are not bounded by their lease-inclusive aggregate.
- Full debt reconciliation was superseded. The Round BV consultant ruling in comment `7783941262` states: `ATL-FIX-003 FULL DEBT RECONCILIATION: CLOSED_UNMERGED_PROVENANCE_BLOCKED`. Pass 7 was rejected. The ruling disables automated total-debt calculation, source-verified total-debt certificates, debt-dependent enterprise value and debt-dependent DCF/valuation scenarios in the preview.
- A replacement reduced-scope removal plan (ATL-FIX-003-RS) was opened as design-only. The Round BU design re-review of the narrowed full total-debt certificate specification returned `DESIGN_NEEDS_WORK` (comment `7783822697`). The first reduced-scope plan review is comment `7785158194` (`REDUCED_SCOPE_NEEDS_WORK`), followed by comments `7786307168` and `7787362477` (`REDUCED_SCOPE_NEEDS_WORK`). The final plan (comment `7786630140`) stayed design-only. Comment `7787424988` then closed ATL-FIX-003-RS as `CLOSED_UNIMPLEMENTED_SCOPE_NOT_ESTABLISHED`: the removal boundary was not established within the authorised design budget, Release blocker 3 remains unresolved, the Atlas release is deferred, and further design revisions and implementation are not authorised. PR #91 must not be reused.

### 6.3 Technical validity against current public main

**Mechanical validity:** the branch still applies cleanly to current public main. Current `main` is still `435d6ac`, the exact base of PR #91. There are 0 commits on main after that base, and `git merge-tree --write-tree origin/main origin/atl-fix-003-total-debt` succeeds with tree `36aa3cd`.

**Technical validity:** **not valid and not mergeable as a fix.** The branch carries unresolved correctness gaps at its exact head, the full-reconciliation approach is superseded by the consultant ruling, and the replacement design path closed as `CLOSED_UNIMPLEMENTED_SCOPE_NOT_ESTABLISHED` with no established removal boundary (comment `7787424988`). The PR must stay closed and unmerged. The branch must not be reused for future removal work.

## 7. Task 6 — selective integration proposal (no transfer now)

### 7.1 Recommendation

**No content should move now.** The private repository should not be merged, rebased or copied into public main.

- **Product code:** nothing to move. Public main is ahead in every shared product area, and private shared files are older. Private MCP and phase 9.2 work is duplicate and superseded by public work.
- **Debt capability:** no removal work is authorised now. Comment `7787424988` closed the ATL-FIX-003-RS design path as `CLOSED_UNIMPLEMENTED_SCOPE_NOT_ESTABLISHED` because the removal boundary was not established. Any future removal of unsupported debt-dependent functionality needs a new work order, a fresh branch from public main, and fresh authorisation. It must not reuse PR #91 or its branch.
- **Research records:** these are the only meaningful private-only asset. They need rights, licence and personal-data review before any public placement.

### 7.2 Ordered candidate list if later authorised

| Order | Candidate | Source files | Dependencies | Main risks | Review required |
| ---: | --- | ---: | --- | --- | --- |
| 0 | Future debt reduced-scope removal (product; not authorised now) | Public main only, fresh branch | New work order; fresh authorisation; complete boundary list; earlier design path closed without an established boundary | Incomplete removal could leave silent zero debt or unsupported valuations | Separate independent correctness reviewer; design acceptance then implementation review |
| 1 | Private research records package A | 44 files | Rights and licence check of third-party derived text; personal-data check; provenance binding | Third-party or filing-derived text; dataset integrity if published | Rights reviewer + independent technical reviewer + consultant approval |
| 2 | Private research records package B | 52 files (~16.7 MB) | Licence check; size and repository-budget review | Large ledger files; private harness code | Independent technical and research-governance review |
| 3 | Private research records package C | 67 files (~33.8 MB) | Licence check; size and repository-budget review | Large ledgers; multiple internal revisions | Independent technical and research-governance review |
| 4 | Private research records package D | 37 files | Licence check for dataset-derived records; provenance check | Third-party dataset-derived records; mixed file types | Independent research review |
| — | Excluded: superseded private research files | 19 files | — | Duplicate or older within private history | Do not transfer |
| — | Excluded: private MCP implementation, MCP example/test, phase 9.2 script, `644448d` | 10 files + revert | — | Duplicate or older than public | Do not transfer |

Order rationale: no product work is authorised now. The earlier reduced-scope design path closed without an established removal boundary (comment `7787424988`), and any future removal needs a new work order and fresh authorisation. For research, publish the smallest package first (package A, 44 files) to prove the rights and review pipeline before the larger evidence sets.

Every research transfer needs at least: (a) written rights and licence clearance for every included dataset and record type, (b) personal-data check and removal, (c) provenance record tied to exact commit ids and digests, (d) independent review by a reviewer who did not produce the work, (e) consultant approval with zero spend, and (f) fit within the public research-governance policy. Transfer files only, never private Git history.

## 8. Task 7 — secrets, restricted data and licensing screening

Scope: all 248 private-only files and all 82 modified shared files in private main (330 files), plus the private commit history for sensitive file names. Secret values are never printed. The counts below come from a regular-expression scan over tracked text files at private main. Token-like hits come from variable names that contain `SECRET`, `TOKEN`, `PASSWORD`, `API_KEY`, `APIKEY` or `PRIVATE_KEY`; keyword counts are literal word matches. Counts are scanner-specific.

| Check | Finding | Count |
| --- | --- | ---: |
| Private keys (`BEGIN ... PRIVATE KEY`) | None | 0 |
| Cloud, GitHub, model-provider, Slack or Google API keys | None | 0 |
| Literal bearer tokens | None | 0 |
| Credential or environment files in private history | None | 0 |
| Secret-like variable names flagged by pattern scan | All are code identifiers (for example token lists, tokeniser names, token regexes), not credentials | 24 matches in 11 files (21 in 9 private-only files, 3 in 2 shared files) |
| Email addresses in private-only files | Personal-data candidates; review or remove before any transfer | 11 occurrences in 11 files |
| Classification-marking words in private-only files | None | 0 |
| Word "restricted" in private-only files | Method or scope wording, not classification markings | 18 occurrences in 13 files |
| Top-level licence, notice or security files in private tree | Missing: no LICENSE, NOTICE, THIRD_PARTY_NOTICES, CITATION.cff, SECURITY.md | 0 of 5 |
| Licence-related words in private-only files | Mostly dataset inventory and provenance notes; terms still need verification | 211 occurrences (54 "license", 157 "licence") |
| Third-party dataset-derived records | Benchmark-derived records and filing-derived text inside private-only research files; licence status not confirmed | 245 research files, 63,823,815 bytes (63.82 MB) |
| Binary archives or databases in private-only delta | None | 0 |

### 8.1 Secret conclusion

No secret value was found. The 24 scanner token-pattern hits are ordinary text-processing identifiers. No history-scrubbing action is needed for secrets in the private-only delta based on this scan.

### 8.2 Restricted and personal data conclusion

- Personal-data candidates, including an email-address pattern, occur in 11 private-only files. They must be reviewed or removed before any public transfer.
- Private-only research material includes third-party benchmark-derived records and filing-derived text. These are restricted or licence-bound candidates until rights are confirmed in writing.
- The public provenance record notes that restricted vendor data was excluded from the sanitised snapshot and that the original repository history still contains excluded blobs. The message of private commit `6863024` also states that the original licensed benchmark text blobs remain reachable in private history at commit `d8ae4f1`; those old blobs must never be transferred. Therefore private Git history must never be pushed, fetched into the public repository, or used as the source of a public branch.

### 8.3 Licensing conclusion

The private repository has no top-level licence or third-party notice files. Its research records cite licence terms for some datasets, but there is no public-facing licence grant covering the private-only research corpus and no complete third-party notice for the private MCP example, harness code or data ledgers. Private commit `6863024` removed licensed benchmark text from committed artifacts, and its commit message states that the old blobs remain reachable in private history. Those old blobs must never be transferred. **Public transfer of private-only research material is blocked until a rights and licence review is completed.**

## 9. Limitations and things not verified

- The private repository API returns 404 without authentication, so its main history was read from the supplied private checkout at `6f1870c`; private branches other than main were not audited.
- Public PR #91 was inspected through the public API and the branch names fetched from the public repository. Review comments were read as published; no reviewer chat was contacted.
- The referenced commits `770f1eb`, `36c7ee8e` and `8e3da8f` are not present in the fetched object set, so their exact trees could not be checked.
- No tests, builds, installs or end-to-end checks were run. Findings about code are from tree, diff and history inspection.
- Byte and line totals are exact for the audited trees unless marked as rounded.
- This report is an **UNREVIEWED DRAFT**. It requires independent review before any decision that depends on it.

## 10. Record-only statement

This audit made no merge, rebase, synchronisation, overwrite, issue, label, branch or repository-setting change. The only write to a remote is the new branch `atlas-recon-001-report` and the draft pull request that contains this file alone. No private source code, private record text, secret value or restricted data is included in this report.

## Appendix A — public main commits (112)

### A.1 Public main commits (112)

```text
807a96206177bb6ec07d3d5547d045a0c101150c 2026-11-26 Atlas v0.2.0-beta.1 distribution source
d09e6116d60bc2614bbec512f5537d3038ba9d8c 2026-11-26 Republish the 0.2.0 preview as v0.2.0-beta.2
dca25effddc63fea2711441cddf1c0277af76c30 2026-11-27 Certify the v0.2.0-beta.2 artifacts
58010f8898381b060342003e9cf210f09a302e90 2026-11-27 Record the verified PyPI publication of 0.2.0b2
21c9946e8121050d3126dd0ab8c8d6262b1e8c00 2026-11-27 Port reviewed open-data engine and columnar research interfaces into clean public history
4ec87958f51ab52af32fab5a8126216f51b26ca1 2026-11-27 Run open-data tests against declared extras and retain manual software release dispatch
ddb11a99d53646760702d4f860a26abf5702745d 2026-11-28 Expand contributor onboarding and evidence integrity guidelines
06142be7a757f2d94bb20f0bd056464317be280e 2026-11-30 Merge remote-tracking branch 'origin/main' into release/v0.3.0-stable
659de2a2c9ea3be7a8917ac8047a95486e4fda51 2026-11-30 Release the reviewed Phase 11 institutional infrastructure as v0.3.0-beta.1
f27baf5fc958f05ace0d963f37068b83fe031a18 2026-11-30 Merge pull request #1 from Satwik-P28/data/open-data-engine
1dd88f93940147c0ee715263fce5b0d2e0e25aad 2026-11-30 Certify the v0.3.0-beta.1 release artifacts
f54716842aa7d0474bd87f728d63abc19e6056da 2026-11-30 Record the published v0.3.0-beta.1 release and update the landing page
74299cccba769f7c4e23b09433ecc5afb7d1eb93 2026-11-30 Correct v0.3.0-beta.1 documentation after the publication audit
8bd3ba55cf34fb00ab23e4505b489c469ca9c30a 2026-12-01 Simplify Atlas landing docs, quickstart and contributor onboarding (#9)
59ad1ee40025e205a7b112cbdbef4c09389761d0 2026-12-01 Clarify Atlas mission for human researchers and AI agents
785c48ffbe86cee8802e125902c749930866e9d4 2026-12-01 docs: add visual glossary of financial evidence concepts (#56)
475fa66529eea9a8690df9b583f7905b7e759ff9 2026-12-01 Add scheduled clean-checkout verification and evidence artifacts
227d18301555969351dd44f196e6779390e39486 2026-12-01 Add nightly contributor label maintenance and triage report
b52aeeac0188c0f4b7549efc761fad45ab9ff2cc 2026-12-01 ci: isolate research-reproduction.yml as a dedicated research workflow
c57ac927c082b023513141a8b2edaac206d995e2 2026-12-01 ci: isolate research-fixture-integrity.yml as a dedicated research workflow
b64582276e42604c90ac49ed40ce7175554abc90 2026-12-01 ci: isolate hourly correctness workflow from reproduction and other checks
08b62237994e1f936b0cc7d0a8dd768578d51c15 2026-12-01 ci: dedicated atlas-certificates scientific gate
7784adbaf5bf6dd3289c91487f5827b8dcd168ea 2026-12-01 ci: improve failure fidelity and bound redundant verification work
425931617b05fe16ebb1c09f5a93e4d42a587376 2026-12-01 fix(e2e): verify migrated schema against installed migration contract, not stale literal
34c93c7c13bca00d005f0bdd2e61e1e0a797671f 2026-12-01 fix(e2e): verify migrated schema against installed migration contract, not stale literal
67462da22aa2f38b93466d9f7ca30bb696ff5526 2026-12-01 fix(ui): wrap mobile standard-shell controls without clipping navigation or theme switch
90835421be9b8cb96b83576c8f5be8916708cee7 2026-12-01 research: issuer-cluster paired analysis and failure transitions on exposed development data
abbec32b328b3c0bd2d9509e608ea845e68ff702 2026-12-01 ci: collect raw paired answer results on explicitly exposed development cohort
b2c6ff00342e78c9b489beadc0987792d9a8e8bc 2026-12-01 ci: independent paired issuer-level analysis with archive control
c9b59af128814ae828fe3503d74c23f8b92c6a90 2026-12-01 fix(research): restore frozen SEC snapshots by exact digest without rewriting archived inputs
cfe7796ad3804dc6b4bdbaa0b3be7d9163b11a27 2026-12-01 fix(ci): restore exact snapshot inputs before evaluation; require configured SEC contact
49ac5492b9dd22e03be9496c0d35678a544d0c8c 2026-12-01 test: offline frozen source integrity and configuration negative controls
7dc512d81eca1fa2d0ef0f3c4001826e300b56ff 2026-12-01 ci: distinguish offline input-contract checks from credential-dependent SEC collection
a55b98ff1fbfef5913e1dba1a5fbb35981e8921a 2026-12-01 Merge pull request #59 from Satwik-P28/research/scheduled-verification-20261201
5e530371bd9b0dd3b3cf72ea1f3b6f3d546b80e8 2026-12-01 fix: report blocked SEC collection independently of successful archive analysis
5acff17f942854b3dc7a514739054bcf0618aaca 2026-12-01 Merge pull request #58 from attilayener/docs/glossary-financial-evidence-concepts
2eaa976eca4e4dac35d7ebd52274cb974b9b2ea1 2026-12-02 Merge pull request #60 from Satwik-P28/fix/answer-statistics-readiness-20261201
fcf23f239d935886888f81bb5bbba57f7e1f3411 2026-12-02 ci: prefer masked SEC contact secret, retain variable compatibility, and isolate offline PR tests
7a372e5c7f699bca9ecdb14a7e47392c2aeeec05 2026-12-02 ci: analyze exact successful collection events, verify sealed inputs, and preserve blocked archive-only status
1fec0bf6a82d4ca5f6bb856896974dd93b9c1daa 2026-12-02 Merge pull request #61 from Satwik-P28/fix/sec-contact-event-driven-analysis-20261202
a1f7c56ba002cba9f3d973fc1a27af15e254d1a1 2026-12-02 research: define project-specific originality queries and evidence-monitoring policy
d8f405664797b712718b573205c3b982bf54546f 2026-12-02 research: add bounded Crossref prior-art retrieval with explicit novelty limitations
dfc37e121aaa0d2e44d06396c147f065748d2832 2026-12-02 ci: dedicated originality literature discovery workflow
4d45a26644d6b7817804cbed1667c3425afa366d 2026-12-02 research: audit production-only workflow status, skips, elapsed runner time and evidence gaps
01775de155bbdd53e61f0f5b492accbb2be6fe13 2026-12-02 ci: dedicated daily research infrastructure audit and negative controls
4c2e1e71f3376d1c112c6563ad7a48463f22b8c4 2026-12-02 research: independent standard-library arithmetic reanalysis and fail-closed evidence accounting
2ff8414ec9fa5d35e1db657105325f4c065ec8ec 2026-12-02 ci: independently recompute recorded research claims with strict input identity and explicit limits
7ef2478ee745b4d25e3811cf5e1da9918696778c 2026-12-02 docs: scientific claim levels, prospective protocol, originality and adaptive research governance
378b2d255264349cc2ca787361914b965d7c6eaa 2026-12-02 fix: diagnose changed SEC response bytes without modifying frozen evidence identity
5e2ae2e7e0c69e5c042a1d31789036fb29159868 2026-12-02 test: larger remote response reports identity mismatch without changing frozen data
1e16b04a804f2c86f0cdcc927058332c3755b3d9 2026-12-02 Merge pull request #62 from Satwik-P28/research/scientific-evidence-governance-20261202
f5fdd00047246c5ea2cd5ffb57e0fc9e65fe1fcc 2026-12-02 Merge pull request #63 from Satwik-P28/fix/frozen-sec-response-diagnostics-20261202
98ff0c9978762c1ab4eb4b300fe618af2f6d063d 2026-12-02 fix: recover immutable SEC snapshots from exact-hash framing and full-submission representations
ba41be34e8d97bffebbe3798083562f5e7c0e54b 2026-12-02 test: require exact digest for bounded framing recovery and unique SEC submission document
e349f3813c4c32861919ecef948c2cf136253a5a 2026-12-02 Merge pull request #64 from Satwik-P28/fix/exact-sec-snapshot-recovery-20261202
224d8d2c505088a1e8065d7c8a2b8bc7470d690b 2026-12-02 research: fresh seeded numerical regret certificate falsification against two independent solvers
991f60981895f73ca1c6e8c2271b43c20f762ea9 2026-12-02 ci: double mathematical falsification cadence and require new dual-solver trial evidence
408317480eb3ef66d8ca0f61d441334f58478b81 2026-12-02 Merge pull request #65 from Satwik-P28/research/throughput-20261202
30df3536bcf5cfa028c06186a6e148b5e61f485e 2026-12-02 ci: run certificate research on relevant main changes as cron fallback
60e41e8dd3bbcada098de51a3c2a4d673cc16b95 2026-12-02 Merge pull request #66 from Satwik-P28/fix/certificate-main-push-fallback-20261202
3c1e39c4236a800b3198c8b0810f404a75c044b3 2026-12-03 Audit certificate trials with independent scalar objectives, feasibility and metamorphic checks
a03ea052c7ea117d3ea26a4663f85a92c25ba5b5 2026-12-03 Merge pull request #68 from Satwik-P28/research/offline-certificate-oracle-20261203
d59bf7c7d08cf59d2e1f4eab92f0b245a3783e47 2026-12-03 Pause automatic external collection; preserve manual and offline validation
3aeb3d72c4ae29eb2c4291c97d128acc6a1d942d 2026-12-03 Merge pull request #69 from Satwik-P28/fix/offline-first-research-20261203
2af29e00d7c1c0b9a55878a93312681d7a5cfafe 2026-12-03 Add manual research lead skill with scientific acceptance and integration runbook
ed3d4aa607aa73b0f8dea7755fbad63757e41d50 2026-12-03 Independent exact-rational diagonal QP oracle and condition-number falsification
c3b69839fd6daf37a677df2b2a209681da44bebb 2026-12-03 Run fresh exact rational condition sweeps and increase bounded stateless research cadence
d8757d423d8e044ee6782a096aa5377ae03b4ad9 2026-12-03 Merge pull request #70 from Satwik-P28/docs/atlas-research-lead-20261203
2c4ee40c4b3119d1baf9c1a80c86d731390d8f1c 2026-12-03 Merge pull request #71 from Satwik-P28/research/exact-rational-certificate-oracle-20261203
d8408887df459662530dec0bf4c15c3657de77cf 2026-12-03 Record independently checked bounded mathematical counterexample
3ce96f1b480d8d1d68e786f054af9cb60d991519 2026-12-03 Run exact counterexample as independent reproducible CI evidence
a6b0f12e03da12361dd877494f7c8465041751be 2026-12-03 Merge pull request #72 from Satwik-P28/research/independent-regret-locality-20261203
a6a8a61892da335c354154ed9313debc7f56bdff 2026-12-03 Validate frozen append-only research receipts and negative controls
f54232ab1f418ffd06b37735aba8b1b774a0b19e 2026-12-03 Seed assigned task with frozen protocol and continuation locator
850602bcfaed0b20e93f793ba1c473b30c695769 2026-12-03 Document durable queue, independent evidence and scientific limits
f4df440b917d152b177f17bd45ef3d58e8f332c5 2026-12-03 Check receipt transitions and immutable history in hosted CI
9f80b245b79b9905094dba25bc8b47d814542e24 2026-12-03 Merge pull request #74 from Satwik-P28/research/durable-receipt-gate-20261203
1932ab1f0f2efe158b193996f4bc06f0ddc290a3 2026-12-03 Reconcile offline exact-byte boundary restoration without enabling acquisition
33c34b8cdfee3ce0aa49baadd6685d0c7ab2d864 2026-12-03 Reconcile offline exact-byte boundary restoration without enabling acquisition
5aa6aea8f0d9051b9e0b49bd464017df957b786b 2026-12-03 Reconcile offline exact-byte boundary restoration without enabling acquisition
dbc059259358294430cfbead6e8bb994593739fe 2026-12-03 Merge pull request #75 from Satwik-P28/fix/offline-boundary-recovery-20261203
fc3d5aea03325b9db386aa3ae1ce3ae42359450c 2026-12-03 Document provisional synthetic regret locality claim
28bf2c086f38662a90e4cc6dd06d8efd06d465d2 2026-12-03 Formalize scoped existing mathematical claim with explicit assumptions
6bb41f6279e80265c3d5500178bae68ab9ccbb0d 2026-12-03 Pin Lean proof checker version
8ced96435ae86656d0cf4c9004b52d496778d478 2026-12-03 Run Lean kernel checks and reject false theorem control
5c6d3a062fa3f97c953714fd74fc29db52802ebd 2026-12-03 Implement experimental Merkle snapshots with real ML-DSA and Ed25519 verification
357713cf2ea525bd3cc76db8b68307efd5eafbe1 2026-12-03 Run independent root oracle and tamper controls on synthetic data
1161ca5a85de9078a9b9668d5b77314cd81d9100 2026-12-03 Merge pull request #77 from Satwik-P28/research/lean-formal-foundations-20261203
30ca1cb6e53bd8c336c7e76115b2a4f33462bdc2 2026-12-03 Explicitly trigger experimental provenance test on scoped research branch
b18ce4f700e868c0b4bb89e115e7fe6768314762 2026-12-03 Fix YAML colon parsing in pinned binary dependency install
8b70e2a27d6f2eda67e5a90b97f8961c0ecc70e9 2026-12-03 Pin OpenSSL-capable ML-DSA release and require real sign-verify preflight
fbd6a4fdfa768e486df23f03d41c8b8ec8ade258 2026-12-03 Merge pull request #78 from Satwik-P28/research/authenticated-snapshot-pilot-20261203
3760f50c8cd6c55d5fc787c337d5adced0e1d194 2026-12-03 Attach verified artifact and exact independent epigraph dual certificate to provisional claim
75e2e3f171ecb03b2a091105633933de962ffc1d 2026-12-03 Merge pull request #76 from Satwik-P28/research/regret-evidence-card-20261203
b366b098ccd9fe1301d7660706116bbbe2a2c683 2026-12-05 Add bounded lossless dictionary transfer pilot with exactness and cost accounting
23fabebdc83b42f87d5c5fa1eb69e1c3226c56f7 2026-12-05 Run transfer pilot on changed inputs and manual dispatch with sealed evidence
f136642f83fec805cd59db31bb28fbfe3d519f12 2026-12-05 Research: charge dictionary break-even and compare fixed size/level arms
0f7d0739663535c9027cd85a0f9d7089ceb963eb 2026-12-05 Research: group-disjoint calibration and frozen codec selection; print all ablation endpoints
c617a1576d77a8f035e5a3da60735064ae46c446 2026-12-05 Research: native weighted FTS5 rank equivalence across issuer and historical cutoffs
41ba77c5a04b353a0e5e7b027ab7bd046a5be7bf 2026-12-05 Research: matched FTS5 SQL timing, query plans and temporal evidence equality
02567c587614917c475f35dd014ac1176755ca6e 2026-12-05 CI: emit exact temporal retrieval benchmark measurements
3469525f49ad660493fd9c289dc0d02ff9535d95 2026-12-05 Merge pull request #80 from Satwik-P28/research/cross-project-efficiency-20261205
a69c17731ad7f90ffb51212b64e6a0d2321daa07 2026-12-12 Honour --db-path in serve and mcp, and correct stale docs
d2bd536492ab6ee244d38ecb2b37464d70e91c87 2026-12-12 Correct database validation and the MCP regression test after review
8261ae32600f50ad8ac538cda0431a36727719a0 2026-12-12 Reject malformed databases harder: WAL contract, schema shape, integer versions
3ba4d2ec74f478d12f81046c9b0f8834319b409b 2026-12-16 Refuse conflicting and empty database options
76300f0816e1a158def6ee34882984f8d728bbbf 2026-12-16 ATL-FIX-001: honor explicit database paths in serve and MCP
f4645aa0f0dfe2dac55ad01dc4f87c164011bc58 2026-12-16 ATL-FIX-002: interpret footnoted values with evidential qualification
4505ddc152e83a2da89cf12dc7101b53eec9676e 2026-12-16 ATL-FIX-002: repair footnote qualification and source verification
f5b4a4f11b78e08377bc91ddc1aca57d81bafc73 2026-12-16 ATL-FIX-002: associate row/header footnotes and refuse conflicting notes
59e0b59c0f2cb9ae42b16b00b1a997791ab9dbcc 2026-12-16 ATL-FIX-002: validate footnote metadata and scope from source
435d6acfbd9c092fcaff394dcb964b43e378c3b6 2026-12-16 ATL-FIX-002: preserve and verify footnoted numerical evidence
```

## Appendix B — private main commits (139)

### B.1 Pre-snapshot development commits (54)

These commits are earlier development history. Their content is mirrored in the content snapshot at the root of public main (see Section 3). They have no shared Git commit ancestry with the public history. Ids only, oldest first:

```text
44a12dcb5f472aa5b1e1cfc3b4ebcc37d50d5889
d0e454056c71b26bc4aebd8921b284db0ff2f742
d094904a2a45cda8992a7a14695e6b528998750f
9b893ba3d36208061dc508c220d764589e2684b9
ceddb1b70872258826d9b05bfb914fe161271600
a6ea943196346986fbe833f919ac027dcf64fe62
efd80253df6a59b954e02fca9637ffc1bf8fe618
76e8a9554686db000fc749900c31fac9ad929070
703b82d2aaddf10c8b67648e7ae6ce92e22cbe0e
3a33e97bbaaf46516643ca6b8992fa8421c5ead8
84c335007a5c2f0d6d48fc2cc9fd5c7519627da9
32b5bb92de1b61eec3fcf202426b3963722c41b0
341c2882e4f17399e1d75d4ce6093401862020d0
6920d0a5c3c50ed5e428b89b0e50d47a1d2a9074
81137831493244d85de2c8af12d89ee8a1fe4510
c9f1625b567b3edc3c25becb2b3c65c3a69d8ab0
5955f8239229bd252419ff1f71329afccc323acd
ed327d10695dc9981b97ae6c30e1fd070f894e93
96a398bbd2c68d8a7363efb4323958bb67afa7ec
62331e7c430c26ae4fed82184cead543bd053ba0
6e0c5f6f9903e724f0834a54b1164f3c90a2ef47
481cd58dd0d6254e9016131786393def663f9770
af4e184a1696889c5e811ef2cf67832983dbb2f7
699f3ca051f2b43186ed3671a1ac272465a1710b
924f2483eb5991a2190c771c0d5abdb041423f20
9e436b7629a1c19cd705021b96a7a9bded507527
902bad44fe5a1dac34e258aeb7e931aad5e9d58b
cf67cdf6a1bcc2f29b29dc71967d84263eaa6590
37142b54fb4113cc1d929f2835cd4776d38eab61
1826926f4726bf9b63061187be510c3e36a60925
b453956a0c25611174bb2fb1d6dbd7690a553e3c
e0b3119fca3a97c7fe5e9acc215a8975738ce576
8b094eb7434b75d461bf32543290fdfb47c21639
d75292ea6d201996d6dd6f756ad8098c2bc1a44d
14cfc64c9ac24117a4d4a4ecdc4be7d230fc3b90
92bb41ad6213814b6ff4b5ea80d815b15f37a44a
d1a889d907e0296e51eb9231de7c47ae8b2d2eef
b0d575796049156b3f2c1bdab7979b936f3d26d6
41fb5d85cfdb42c2ff8f1567d5c4bf9bd27514a3
26e904d0ee2af88c2adbaf371f32f01f0e4c993f
3cd90f22b35207bcb320e0e388c7ec976a3fce6e
9a68f79daecda662033c3f85ba9595614f034f60
6516b2775f00ca01a2effb42f890fd4c58c72109
890144f5d62102b953a881abab50db6079945cdd
32941daaccde22451446e9455129270ee73f7ee0
ff71f4436874a158e04dd72327c1d6a51c9e6625
0f9d6861c57d44925c3f0f3a3f32fe4899edeb3e
486e7d0fd4b01e7c402dff1d54b463c00aefa614
d8ae4f142c69683e61dde0fa11aa54ae604b7a54
efb79c9da3a30608447906f138f3575331e98aad
686302421206eef17876510fdd4604fb69c1d774
79fda10cfca883c935500713baeca6842a73741c
2692d0376aee33372e3adb547fb995ba7b4aff6f
f7e90ab9cf5fe19a363279f16b2ca8c7bd7e3a4b
```

### B.2 Private-only commits after the effective content snapshot (85)

Neutral tags only. Ids are exact; no private record text or result is reproduced.

```text
# obsolete work: restore main to earlier tree (Phase 9.6 content reverted) (1)
644448d4fbb3414c9c8045f5a86030ef34bfe2df

# duplicate product work: MCP server (public has separate evolving MCP implementation) (1)
dfc7d0ed26fd01b75a28036e461431d56c2bd18e

# duplicate infrastructure: phase 9.2 reproduction script (public version newer) (1)
54f1a4c01f82891a8253c570a24c8a7db6f9cba3

# merge commit (no first-parent file delta) (1)
07c26419fa612e8d286a3ba4084518908207815e

# private research commit (1)
099ec7035997382a8532405f5b4574c1ef88f509

# private research commit (1)
e0578e911296cf9e845905ff96ced6ca3c243de4

# private research commit (1)
bfb7b93e6d2102cb456ec7a6916b0001ecdd62a5

# private research commit (1)
379bd2ef045a7bc8ffc6e6abd715ddf4e538f3a1

# private research commit (3)
35f985810d7509e6013a3957836a46851a9be1bb
bcf22f8934fe6bf81f9a7f51a1fcae80da83b46a
19c94c8fb0d36dcbb94f46684c6668bf9900654a

# merge commit (no first-parent file delta) (1)
bdfa3cfea3e658d080771c780758d0121de98ad9

# private research commit (15)
1d9ef99caff3a94d4297d72d5172bcca5ca598f4
6cb47054689f67a5ec4a77c8abb953f285b5c9bb
a61a76d721b69875ada75ca4c83eab9f071d3206
b203e6e47495195463e54ba21ede8634b8f800ce
82364899eff695ca3c18508950e58d6a9783a2f1
e7b2fcdc45b5a878c1cee58c7da0cf19412840a7
b1fd54dcb26a28756ee8d4b984402e07d89329dd
f40ea6674b0d7fc83563460e64a93f6ebf89aef6
e13c7a5a9e384aa61ace5b7ab119fd9ed795adfb
e2a77090a474384744a581a7362116c7e0affe4e
cc46f5a63f0e7c9d9efba9067419ab909e3e842d
bcc151000ac02c32cc3dc44b3e7485504d9549d4
6a6a73453e3daddafecdfdd2ff790dd236a40550
33a4664622a769fc7fb2c888f598b50d0c4cbc21
9c1667200e6ca97752b3b70b0edb7aaeef2fc5ad

# merge commit (no first-parent file delta) (1)
895106737a90257c77a720b31f762d72869589e5

# private research commit (25)
c0b16ecede058a947c34949866ad551795442379
58ee0b5544be1fba758123e00bef8987401c713f
568b0f514b3321c8e8bf611833d33c013ce05ce3
36d29b72a9ab90379efbd59b1a18cf1f70d57db7
58e514ef27cc4acef41f66b709a116e132389ced
c1810ab89de4ba00b621c695ce3c985e1994021f
068104fac4064a5142e1ff77e0f4bce33447ab88
63588d491c1fb75dc523455de2f012c18c028631
21a6d113d235502072d6bce8f6dcaa5169f96c04
a7492c00786a094ba0d78bec3165b2ed7fba874b
6a0964e80287a957cfa0a987e569899f54950e98
3472e89c59d2835167bd09a73c0d6c5e8840860a
c9260d2d4b12d088b697e174534b42145b5e573d
60497222c5224d52a7b98e7c0e6229711a474a5b
8082233a4ee10cf332f6b2e99ef568a514046319
ae746296aa8240a2f32b78536e5be637e78c707a
c042a2f86bdb9ba29b888b0e655800e890516969
e8f8f78be4bfa5b4ece39e3bbb99243e32bb6ff8
69ef870acd337e562aae73af6539789635b18389
04b9565c1cf04953f2440cc095277a1a034f2d1e
11fe66c4c947013cd807ed928fbde8eb465392fc
8f9840e95258dd996cd541990065651805b5382d
0e838a29fe7da47f1030e545129c85f5863f522b
085f91943e64d980bb49146c39dd5300b7ca2b89
03afd00e6f2aa790d43c1972c00a2b74c6b2dce3

# merge commit (no first-parent file delta) (1)
f624326de86206ac1cd7dc394fd8dcab5d268881

# private research commit (2)
969101870863dc116fd364f471545a1757e50890
1bf58e767b961d1d8de8f8787132d0cb8079a178

# private research commit (1)
bc35685f4fd0d9e52b5945c105e8e55c4c2cd26b

# private research commit (5)
d0759fdbaf4d226c18d7771d0412b54d64c59f26
2d9d74a444c6102b48125b3008859bc8d546b8cc
d6e7008ea5025f8d704fbdb521076ce11479b2ba
ca8dab87cd0bfd5f786f997ffe091f1283784b6d
942294b98c2943c42fea7915b037a352f677e7be

# merge commit (no first-parent file delta) (1)
f98afce25c3de61fc4496a2ec0f3cf3db039d08a

# private research commit (3)
a7ec5f4fb9a011e57135e11648504a76fc4966f9
3c634d623ba73bfbddf595e829b596681edc1dba
b6d2b5be08ebf446fd40dba83f426e46ea92181a

# private research commit (7)
4f6839990d7c9f9ddc6ac029d8cf5f5eb0aec192
2e06410c9612f70e4614a37490dac569b39b7e3f
6338655e703ea39b0e3ae11ed777ad3211151477
9254297eb90418d449f57cbe9acce73b71262df0
28fd26f64610a7f7fb29f323cc7881906aa5b640
3c06d649e174877c8e5d45d1f98a7b29cfb2ea36
ede14a123fa7b019487e3d622da1dad825dae2b7

# merge commit (no first-parent file delta) (2)
1d957fcc42f72a13f7ed6164d3fc5e50b1d9f85d
54e11cd29c9c9048c5c697e52c98f3d1244a8fc7

# private research commit (6)
58ccd73b2356b00286357e5c048fd171af57af4c
471dd782a77b3f73f393c214c1485a6b0cec4024
c00d027b75f616d645548de682669591eac0e513
38452a03b57ea1d1942379d96742187c8a8a1b48
7b563033b712f52d28b49589cd621d6039c2f3fa
0fbb57138e1da6f698a8cc9753f6bf4cde2b03ee

# merge commit (no first-parent file delta) (1)
0ebf4cb180735de538567e8c80f1e500c12fa633

# private research commit (2)
fda059f45959793f5ed52bf466efd151930989c2
3cbd105936c183231db974816b096ed48fb6f699

# merge commit (no first-parent file delta) (1)
6f1870cf58f90819ef6eb87dca4dea0a420d0bbc

```
