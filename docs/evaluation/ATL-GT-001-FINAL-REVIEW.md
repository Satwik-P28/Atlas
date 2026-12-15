# ATL-GT-001 final review, PR #86

| item | value |
| --- | --- |
| Review | Independent final review of ATL-GT-001 |
| Repository | `Satwik-P28/Atlas` |
| PR | #86, open draft, base `main` |
| Reviewed head | `88343a7b6f72b6b139d4e2628920776a34fa4905` |
| Previous revision head | `e7d9fe9b03482d9a95824caa92eb063e45bf927c` |
| Base `main` | `3469525f49ad660493fd9c289dc0d02ff9535d95` |
| Date | 2026-12-15 |
| Scope | The last revision only: commits `e7d9fe9..88343a7` |
| Spend | $0. No acquisition, no paid source or API key, no filing retrieval, no labels bought |
| Author files | Read-only. No author file edited, no merge, no ready mark, no force-push, no history rewrite |

This review checks the seven requested points. All checks were run from a clean detached worktree at `88343a7` and from git plumbing and the public GitHub API. No author branch was modified.

## Results by point

| Point | Check | Result |
| --- | --- | --- |
| 1 | Diff scope and frozen values at `e7d9fe9..88343a7` | **PASS** |
| 2 | Truthfulness of the three corrections | **PASS** |
| 3 | Gate coherence and reading-only claim | **PASS** |
| 4 | Agreement of new plan section 2 with validation-cohort section 2 and protocol section 4.2 | **FAIL** |
| 5 | Measurements and the timing claim | **PASS** |
| 6 | Reproduction of the author's checks | **PASS** |
| 7 | Branch and PR history | **PASS** |

## 1. Diff scope and frozen values — PASS

The range `e7d9fe9..88343a7` is 4 commits, 4 files, 23 insertions and 8 deletions, and nothing else changed. The chain is linear and each commit touches one file:

- `1d40452` `docs(plan): state the corpus requirement and correct two cost and terms claims` — `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md`, 8 insertions, 2 deletions.
- `032498b` `docs(first-step): correct the zero cost label on the cohort authoring step` — `docs/evaluation/ATL-GT-001-FIRST-STEP.md`, 5 insertions, 1 deletion.
- `ee0b634` `docs(sources): correct the no licence doubt claim for SEC EDGAR` — `docs/evaluation/ATL-GT-001-SOURCES.md`, 4 insertions, 1 deletion.
- `88343a7` `docs(cohort): fix two gate step references` — `docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md`, 6 insertions, 4 deletions.

`git diff --stat e7d9fe9 88343a7` reports `4 files changed, 23 insertions(+), 8 deletions(-)`. `git diff --name-status e7d9fe9 88343a7` lists only those four files as modified. The parent chain is `88343a7 -> ee0b634 -> 032498b -> 1d40452 -> e7d9fe9`; `e7d9fe9` is an ancestor of `88343a7`. No merge commit is in the range.

The frozen values did not move. Compared at both `e7d9fe9` and `88343a7`:

| Frozen value | Location at `88343a7` | Change |
| --- | --- | --- |
| Spend row `zero: no paid data, API, compute or annotation` | `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md:8` | None |
| Mechanical-check `Cost: zero. Standard library only. No network, model or annotation.` | `docs/evaluation/ATL-GT-001-FIRST-STEP.md:14` | None |
| Human-review `No payment.` | `docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md:132` (was line 130 at `e7d9fe9`) | None in text |
| SEC `Public access, no payment, mechanically` | `docs/evaluation/ATL-GT-001-SOURCES.md:21` | None |
| FinanceBench `full set private, 150 public rows` | `docs/evaluation/ATL-GT-001-SOURCES.md:12` | None |
| ConvFinQA `Test labels withheld` | `docs/evaluation/ATL-GT-001-SOURCES.md:9` | None |

The diff changes no estimator, threshold, split count, confirmation size, sample count, slot count or historical result. It adds the revision 0.3 and 0.9.2 notes, the new plan section 2, the three corrections, and the version label `0.9.1` to `0.9.2` in the legacy-planner sentence. The new section 2 itself is the defect recorded under point 4; it does not move an existing value.

## 2. Truthfulness of the three corrections — PASS

- **Cohort authoring cost.** `docs/evaluation/ATL-GT-001-FIRST-STEP.md:25-29` now reads `(no payment, but not zero cost: it fetches 28 issuers' filings and needs owner authorisation, network and storage. Corrected 2026-12-14 ... section 5 of [the validation cohort specification] lists that fetch as an approval the owner has not given)`. It does not approve money or acquisition. It says `no payment`, names fetch, network, storage and owner authorisation as costs or requirements, and records that the owner has not given the approval. The referenced section 5 at `ATL-GT-001-VALIDATION-COHORT.md:130` says `No money; network, storage, SEC User-Agent, ten requests per second` and `That capacity is proposed, not authorised.` The plan at line 16 and protocol section 4.8 at lines 176-184 still authorise nothing.
- **SEC EDGAR licence statement.** `docs/evaluation/ATL-GT-001-SOURCES.md:21-25` now reads `the only option with no licence conflict. It is not free of licence doubt: corrected 2026-12-14, because part 6 records that whether the SEC sentence is a licence or an access policy stays unsure, and the SEC row above says no licence instrument exists.` The same paragraph explicitly denies freedom from licence doubt and repeats that no licence instrument exists, so it does not read as a licence guarantee. It is consistent with the SEC row at line 14 and with part 6 (`ATL-GT-001-RIGHTS-AND-FIRST-STEP.md:16-18`).
- **Gate cross-references.** `ATL-GT-001-VALIDATION-COHORT.md:9` describes the two reference repairs. Line 43 now says `item 7 of this policy` for the floor inside the computation, and line 48 now says the recalculation runs `after steps 3 and 4 of protocol section 4.1.3, which compute s_hat and rho_hat and check them against the grid, and not after steps 1 and 2, which check integrity and agreement`. Protocol section 4.1.3 has step 1 integrity (line 92), step 2 agreement/yield (line 93), step 3 estimates (line 94), and step 4 statistical validity and grid check (line 95), so the corrected references are truthful.

## 3. Gate coherence and reading-only claim — PASS

`ATL-GT-001-PROTOCOL.md:90-98` gives the ordered gate:

1. Validate frozen evidence and identities (line 92). Integrity only, no statistical stop.
2. Check label agreement and authoring yield (line 93). Stops below 0.90 agreement or 0.60 yield.
3. Estimate `s_hat` and `rho_hat` (line 94).
4. Check statistical validity and grid feasibility (line 95). Records `too_few_clusters`, `nuisance_estimate_undefined` and `zero_sandwich_variance`; `No confirmation size is computed in any of these cases.`
5. Compute `R` and apply the floor (line 96).
6. Compare with capacity (line 97). `This is the only step that decides whether the gate passes`, and it reads a `C` already computed from steps 3 and 5.
7. Report the validation difference descriptively whenever validly computable (line 98), even when step 2, 4 or 6 stopped the gate.

The mandatory zero-variance stop is stated in two places. Protocol line 95 records `zero_sandwich_variance` when the observed issuer-cluster sandwich variance is exactly zero and forbids computing a size in that case. `ATL-GT-001-VALIDATION-COHORT.md:46` says `The gate stops when the observed sandwich variance is exactly zero, and that stop is recorded as zero_sandwich_variance: a decision rule, not a statement that the ICC is undefined.` Line 52 lists an observed sandwich variance of zero among the statistical stops.

No cross-reference points at the wrong step. Line 43 points to item 7 of the size policy, which is computation at line 49. Line 48 points to gate steps 3 and 4, not 1 and 2. Protocol step 6 (line 97) cites steps 3 and 5, and protocol step 7 (line 98) cites stops at 2, 4 and 6. A search for `step 7` and `steps 1 and 2` in the protocol and validation specification finds no remaining wrong use.

The record says this was a reading check only and does not claim a gate run. No ATL-GT-001 gate script exists in the tree; the only `gate script` entry is protocol section 4.8 condition 3 at `ATL-GT-001-PROTOCOL.md:180`, listed as an open pre-acquisition condition. The PR #86 description says: `No gate script exists yet; building it is open condition 3 of protocol section 4.8, so the gate was checked by reading, not by execution.` No changed document claims that the gate was executed or passed.

## 4. Agreement of new plan section 2 — FAIL

The new section 2 is at `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md:46-48`. It states three conditions for a corpus usable by the period-ordering work. Conditions 1 and 2 are consistent with the record: items carry structured `period_start` and `period_end` fields, and the confirmation design requires a printed cell and the same-accession XBRL fact (`ATL-GT-001-VALIDATION-COHORT.md` section 1; protocol section 4.2 items 4 and 5 at lines 109-110).

Condition 3 fails. Plan line 48 says:

> `about two thirds of the questions ask about an older year rather than the latest year, because the older year is the case that fails, since the period rule, the accession choice and the prior-year operand all break there first and the committed snapshot holds only 2024 and 2025.`

That contradicts the fixed design with which section 2 says it does not diverge:

- `ATL-GT-001-VALIDATION-COHORT.md:56` (`**Period.**`): `One fiscal year per issuer: the latest year that has printed and XBRL agreement, closed at least 12 months before the freeze, and a prior year in the same accession for S6. The same rule applies to all three splits. There is no split-specific year.`
- `ATL-GT-001-PROTOCOL.md:108` (section 4.2 item 3): `One period rule for all splits: the latest year with printed and XBRL agreement, closed 12 months before the freeze, with a prior year in the same accession.`
- `ATL-GT-001-PROTOCOL.md:109-110` (section 4.2 items 4 and 5): six fixed slots per issuer, and questions templated from the concept and period end.
- Only slot S6 uses a prior year, as the second operand of a revenue-change question. The other five slots are latest-year level or margin items. The fixed design has no two-thirds older-year quota and does not select older years as the asked fiscal year.

The plan section also says the acquisition rules in protocol section 4.2 and in the validation specification `must not diverge from that design`. A requirement that about two thirds of questions ask about an older year therefore creates a second, different design and cannot agree with section 2 of the validation specification or with protocol section 4.2. No other corpus and no acquisition path is identified for these three conditions, so the conflict is not removed by the sentence saying the confirmation dataset has its own fixed design. The committed snapshot does hold only 2024 and 2025 (verified from the cohort items: `period_end` years are `2024` and `2025`), but that supports only the snapshot remark, not an older-year question quota.

**Blocking defect:** `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md:48` requires `about two thirds of the questions ask about an older year rather than the latest year`, which contradicts the fixed latest-year period rule at `docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md:56` and `docs/evaluation/ATL-GT-001-PROTOCOL.md:108`.

## 5. Measurements and timing — PASS

The one timing claim is `Latency and storage on one runner` in the plan inventory table at `ATL-GT-001-EVALUATION-DATA-PLAN.md:34`. Committed `artifacts/answer_semantics/*.json` files record `results[].elapsed_ms` as numeric values:

| File | Numeric `elapsed_ms` values | Min | Max | `runner` labels |
| --- | --- | --- | --- | --- |
| `development_hardening.json` | 48 | 1.983 | 570.859 | baseline 24, geometry 24 |
| `evaluation.json` | 48 | 1.219 | 545.664 | baseline 24, geometry 24 |
| `holdout_development_iter1.json` | 108 | 5.187 | 1004.404 | baseline 54, geometry 54 |
| `holdout_development_iter2.json` | 108 | 5.024 | 969.385 | baseline 54, geometry 54 |
| `holdout_development_iter3.json` | 108 | 4.822 | 1241.655 | baseline 54, geometry 54 |
| `holdout_development_iter4.json` | 108 | 5.151 | 1231.606 | baseline 54, geometry 54 |
| `holdout_development_iter5.json` | 108 | 4.767 | 1222.561 | baseline 54, geometry 54 |
| `holdout_evaluation.json` | 108 | 2.82 | 947.627 | baseline 54, geometry 54 |

That is 744 numeric timing values in 8 committed files. Other answer-semantics JSON files contain no numeric `elapsed_ms` (none of them is needed for this claim). No statement in the document set says timing was not measured; the phrase appears only in the plan's revision note at line 16, which says the pass checked for such statements.

No claim in the changed record rests on a measurement that was not made. The counts and measurements the revision relies on reproduce: 136 tests passed, 88 items, 32 refusals, the unchanged cohort hash, 0 oracle problems, 0 certified items, 20 relative links resolved with 0 missing, 4 changed-file blobs matching the head commit, and committed snapshot years 2024 and 2025. The section 2 older-year quota is a design statement, not a measurement; it fails point 4 for conflicting with the fixed design.

## 6. Reproduction of the author's checks — PASS

All commands were run at detached head `88343a7` in a clean worktree. Results:

- `pytest docs/evaluation -o addopts="" -q` -> `136 passed in 7.07s`, exit 0. Collection also reports `136 tests collected`. The system Python had no `pytest`, so the review used a temporary virtual environment with `pytest 9.2.0`.
- `python3 docs/evaluation/cohort/cohort_author.py --out /tmp/review_pilot.json` -> `items=88 refusals=32`, `sha256=03a51dad74005cfade32e9fee0f7811753e3fff1df73334ab03a9e1bb02273c5`, exit 0. The hash is unchanged.
- `python3 docs/evaluation/cohort/cohort_oracle.py --cohort /tmp/review_pilot.json` -> `items_total: 88`, `problem_count: 0`, `problems: []`, `certified: 0`, `certification_status: "disabled"`, `source_integrity: "declared"`, exit 0.
- Relative links under `docs/evaluation`: 19 links in `docs/evaluation/*.md` and 20 links recursively under `docs/evaluation/**/*.md`; missing 0.
- `git hash-object` for the four changed files equals `git rev-parse 88343a7:<path>` for all four:
  - `ATL-GT-001-EVALUATION-DATA-PLAN.md` `d6d73edf1dc59941aefbbc23c850b9c952312d50`
  - `ATL-GT-001-FIRST-STEP.md` `f4332d1a8f6c5d9c9c9b13ca8848883eadb29430`
  - `ATL-GT-001-SOURCES.md` `325ed5dee06af08a3da54ef8deaffce723bc99a6`
  - `ATL-GT-001-VALIDATION-COHORT.md` `93bcbf203ec0eac9d5af9f12edb33809c12f89d6`

## 7. Branch and PR history — PASS

- PR #86 API: `number: 86`, `state: open`, `draft: true`, `base: main` at `3469525f49ad660493fd9c289dc0d02ff9535d95`, `head: research/atl-gt-001` at `88343a7b6f72b6b139d4e2628920776a34fa4905`, `commits: 106`, `changed_files: 28`, `additions: 6048`, `deletions: 0`, `merged: false`.
- Compare `main...88343a7`: status `ahead`, `ahead_by: 106`, `behind_by: 0`, `total_commits: 106`; 28 added files.
- PR commits API over both pages: 106 commits, identical order to `git rev-list --reverse public/main..88343a7`, no duplicates. The last four are `1d40452`, `032498b`, `ee0b634`, `88343a7`.
- Timeline API over 3 pages: 107 events, `committed: 106`, `commented: 1` (a CodeRabbit draft comment). There is no `head_ref_force_pushed`, `base_ref_changed`, `closed`, `reopened`, `ready_for_review`, `convert_to_draft` or `merged` event. No force-push or history rewrite is recorded.
- `git ls-remote public`: `main` = `3469525...`, `research/atl-gt-001` = `88343a7...`, `refs/pull/86/head` = `88343a7...`.
- `main` took no commit from this work. Its tip is `3469525...` (2026-12-05, PR #80 merge); 0 commits between `3469525` and `public/main`; 0 files under `docs/evaluation` in the `main` tree; `88343a7` is not an ancestor of `main`; only `public/research/atl-gt-001` contains `88343a7`.

## Commands run and exact results

Git and history:

```text
$ git rev-parse --is-shallow-repository
true
$ git fetch --deepen=30 public research/atl-gt-001
exit=0
$ git fetch --deepen=200 public main research/atl-gt-001
exit=0
$ git rev-list --count e7d9fe9..88343a7
4
$ git rev-list --count public/main..88343a7
106
$ git rev-list --merges --count public/main..88343a7
0
$ git merge-base public/main 88343a7
3469525f49ad660493fd9c289dc0d02ff9535d95
$ git merge-base --is-ancestor e7d9fe9 88343a7
exit=0
$ git merge-base --is-ancestor 88343a7 public/main
exit=1
$ git rev-list --parents -n 5 88343a7
88343a7... ee0b634...
ee0b634... 032498b...
032498b... 1d40452...
1d40452... e7d9fe9...
e7d9fe9... 26f4a63...
$ git diff --stat e7d9fe9 88343a7
 docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md | 10 ++++++++--
 docs/evaluation/ATL-GT-001-FIRST-STEP.md           |  6 +++++-
 docs/evaluation/ATL-GT-001-SOURCES.md              |  5 ++++-
 docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md    | 10 ++++++----
 4 files changed, 23 insertions(+), 8 deletions(-)
$ git diff --numstat e7d9fe9 88343a7
8	2	docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md
5	1	docs/evaluation/ATL-GT-001-FIRST-STEP.md
4	1	docs/evaluation/ATL-GT-001-SOURCES.md
6	4	docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md
$ git diff --name-status e7d9fe9 88343a7
M	docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md
M	docs/evaluation/ATL-GT-001-FIRST-STEP.md
M	docs/evaluation/ATL-GT-001-SOURCES.md
M	docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md
$ git log --reverse --format='COMMIT %H%n%s' --stat e7d9fe9..88343a7
1d40452 docs(plan): state the corpus requirement and correct two cost and terms claims
  ATL-GT-001-EVALUATION-DATA-PLAN.md | 8 ++++++-- (1 file)
032498b docs(first-step): correct the zero cost label on the cohort authoring step
  ATL-GT-001-FIRST-STEP.md | 5 +++++- (1 file)
ee0b634 docs(sources): correct the no licence doubt claim for SEC EDGAR
  ATL-GT-001-SOURCES.md | 4 ++++- (1 file)
88343a7 docs(cohort): fix two gate step references
  ATL-GT-001-VALIDATION-COHORT.md | 6 ++++---- (1 file)
$ git ls-remote public refs/heads/main refs/heads/research/atl-gt-001 refs/pull/86/head
3469525f49ad660493fd9c289dc0d02ff9535d95	refs/heads/main
88343a7b6f72b6b139d4e2628920776a34fa4905	refs/heads/research/atl-gt-001
88343a7b6f72b6b139d4e2628920776a34fa4905	refs/pull/86/head
$ git log -1 --format='%H %cI %s' public/main
3469525f49ad660493fd9c289dc0d02ff9535d95 2026-12-05T01:28:19-05:00 Merge pull request #80 from Satwik-P28/research/cross-project-efficiency-20261205
$ git ls-tree -r --name-only public/main | grep -c 'docs/evaluation'
0
$ git branch -r --contains 88343a7
  public/research/atl-gt-001
$ git rev-list --count 3469525..public/main
0
```

Frozen values and changed-file hashes (run at `e7d9fe9` and `88343a7`):

```text
plan line 8:   | Spend | zero: no paid data, API, compute or annotation |   (same at both)
first-step 14: Cost: zero. Standard library only. No network, model or annotation.  (same at both)
validation:    No payment.  (line 130 at e7d9fe9, line 132 at 88343a7, same text)
sources 9:     Test labels withheld  (same at both)
sources 12:    full set private, 150 public rows  (same at both)
sources 21:    Public access, no payment, mechanically  (same at both)
worktree hash = head blob hash for all four changed files
```

GitHub API (public endpoints, no paid access):

```text
GET /repos/Satwik-P28/Atlas/pulls/86
{number: 86, state: open, draft: True, base: main 3469525..., head: research/atl-gt-001 88343a7..., commits: 106, additions: 6048, deletions: 0, changed_files: 28, merged: False}

GET /repos/Satwik-P28/Atlas/compare/main...88343a7
ahead 106 0 106
base 3469525f49ad660493fd9c289dc0d02ff9535d95
28 changed files, all added

GET /repos/Satwik-P28/Atlas/issues/86/timeline (3 pages)
total events 107  Counter({'committed': 106, 'commented': 1})
force push/other special: []

GET /repos/Satwik-P28/Atlas/pulls/86/commits (2 pages)
api commits 106 local commits 106
identical order: True
api has duplicates: False
```

Tests, cohort scripts, links and measurements (detached worktree at `88343a7`):

```text
$ python3 -m pytest docs/evaluation -q
/usr/bin/python3: No module named pytest
pytest_exit=1
$ python3 -m venv /tmp/review-venv && /tmp/review-venv/bin/pip install -q pytest
pytest 9.2.0
$ /tmp/review-venv/bin/python -m pytest docs/evaluation -o addopts="" -q
136 passed in 7.07s
pytest_exit=0
$ /tmp/review-venv/bin/python -m pytest docs/evaluation --collect-only -o addopts="" -q
136 tests collected in 0.08s
$ python3 docs/evaluation/cohort/cohort_author.py --out /tmp/review_pilot.json
items=88 refusals=32
sha256=03a51dad74005cfade32e9fee0f7811753e3fff1df73334ab03a9e1bb02273c5
author_exit=0
$ python3 docs/evaluation/cohort/cohort_oracle.py --cohort /tmp/review_pilot.json
{"certified": 0, "certification_status": "disabled", "evidence_manifest": "missing", "items_total": 88, "problem_count": 0, "problems": [], "source_integrity": "declared", "uncertified_by_reason": {"certification_disabled": 88}, ...}
oracle_exit=0
relative links checked in docs/evaluation/*.md: 19, missing 0
relative links checked recursively under docs/evaluation: 20, missing 0
cohort item period_end years: ['2024', '2025']
```

Gate and timing searches:

```text
$ find . -iname '*gate*' -not -path './.git/*'
(no ATL-GT-001 gate script; repository gates are unrelated)
$ grep -rn -i "gate script" docs/evaluation/*.md
docs/evaluation/ATL-GT-001-PROTOCOL.md:180:3. **Gate script.** One script must evaluate the ordered sequence of section 4.1.3 and emit the recorded gate record...
$ grep -rn -i -E "latency|elapsed_ms|timing|one runner|runner|measured" docs/evaluation/*.md
ATL-GT-001-EVALUATION-DATA-PLAN.md:16 (revision note), :34 (benchmark latency on one runner)
ATL-GT-001-SOURCES.md:29 (FinanceBench measured 100x unit defect)
ATL-GT-001-VALIDATION-COHORT.md:123 (speed, cost or latency not detectable)
$ python3 (count results[].elapsed_ms in artifacts/answer_semantics/*.json)
development_hardening.json 48; evaluation.json 48; holdout_development_iter1..5.json 108 each; holdout_evaluation.json 108
total 744 numeric values in 8 files
```

## What I could not check, and why

- **Gate execution.** No ATL-GT-001 gate script exists; protocol section 4.8 condition 3 lists it as an open condition. The gate was checked by reading only, as the author states. No run is claimed.
- **Live source terms and filings.** The zero-spend rule forbids filing retrieval, paid APIs and acquisitions. SEC, FinQA, FinanceBench and ConvFinQA terms were checked only against the committed document set and its quoted primary text; they were not re-fetched or re-verified live.
- **GitHub server-side audit log and branch protection.** The public PR timeline, commit list, compare endpoint and `git ls-remote` were checked. The timeline records no force-push or base change. Repository audit logs, rulesets and settings were not accessed.
- **Tests outside `docs/evaluation`.** Only `pytest docs/evaluation` was run, as requested.

## Delivery

This review is committed on branch `review/atl-gt-001-final` off `main` (`3469525f49ad660493fd9c289dc0d02ff9535d95`) and opened as a draft PR against `main`. The author branch `research/atl-gt-001` stays at `88343a7b6f72b6b139d4e2628920776a34fa4905`; PR #86 stays open and draft.

**FAIL** — blocking defect: `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md:48` requires `about two thirds of the questions ask about an older year rather than the latest year`, which contradicts the fixed latest-year period rule at `docs/evaluation/ATL-GT-001-VALIDATION-COHORT.md:56` and `docs/evaluation/ATL-GT-001-PROTOCOL.md:108`.

---

## Re-check at `38feae5` — PASS

Re-check of the blocking defect only, requested on 2026-12-15. Points 1, 2, 3, 5, 6 and 7 stand from the review above at `88343a7`. No author file was edited, no merge, no ready mark, no force-push, no history rewrite, and $0 was spent.

New owner head: `38feae544385ded94db97a3c4b042d6a8a447eba`, one commit on top of `88343a7`, subject `docs(plan): scope the period-ordering corpus requirement to development`.

### 1. One-file diff and frozen blobs — PASS

`git diff --stat 88343a7 38feae5` reports one file changed: `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md`, 8 insertions and 4 deletions. `git diff --name-status` lists only that file as modified. `git rev-list --count 88343a7..38feae5` is 1, and the commit parent is `88343a7`.

Blob IDs at `88343a7` and `38feae5`:

| File | Blob at `88343a7` | Blob at `38feae5` | Result |
| --- | --- | --- | --- |
| `ATL-GT-001-EVALUATION-DATA-PLAN.md` | `d6d73edf1dc59941aefbbc23c850b9c952312d50` | `1afc5b5652798ed78489b12d0e90b090437aaeff` | changed, matches reported `1afc5b56` |
| `ATL-GT-001-FIRST-STEP.md` | `f4332d1a8f6c5d9c9c9b13ca8848883eadb29430` | `f4332d1a8f6c5d9c9c9b13ca8848883eadb29430` | byte-identical |
| `ATL-GT-001-SOURCES.md` | `325ed5dee06af08a3da54ef8deaffce723bc99a6` | `325ed5dee06af08a3da54ef8deaffce723bc99a6` | byte-identical |
| `ATL-GT-001-VALIDATION-COHORT.md` | `93bcbf203ec0eac9d5af9f12edb33809c12f89d6` | `93bcbf203ec0eac9d5af9f12edb33809c12f89d6` | byte-identical |
| `ATL-GT-001-PROTOCOL.md` | `096d056fd53b18a67740c79e7f359040988c1d87` | `096d056fd53b18a67740c79e7f359040988c1d87` | byte-identical |

### 2. The blocking defect is resolved — PASS

At `38feae5`, plan section 2 starts at `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md:48` with the heading `## 2. What the development corpus must satisfy for the period-ordering work`. Line 50 says `This section describes the development corpus only: the development and exploratory work on the committed 2024/2025 snapshot` and states the three conditions for a `development corpus`. Line 52 says the older-year share `applies to the development corpus`, that `The confirmation dataset keeps its own fixed design, in [the validation cohort specification] section 2: one fiscal year per issuer, the latest year with printed and XBRL agreement, closed at least 12 months before the freeze, as section 4.2 item 3 of [the protocol] states. This section does not change that period rule.` Line 52 also says the acquisition rules in protocol section 4.2 and in the validation cohort specification `follow that fixed design and must not diverge from it.`

A reader can no longer take section 2 as a second, conflicting design for the confirmation dataset. It is explicitly scoped to the development corpus, and both the internal reference to cohort specification section 2 and the acquisition-rules sentence now point to the same fixed latest-year design. The protocol reference to section 4.2 item 3 matches `ATL-GT-001-PROTOCOL.md:108`, and cohort specification `ATL-GT-001-VALIDATION-COHORT.md:56` still has the same fixed latest-year period rule. The revision 0.3.1 note at plan line 18 records the correction and states that no frozen design, period rule, estimator, threshold, split or acquisition decision changed.

### 3. No frozen value moved — PASS

The plan diff changes only the title and status line to revision 0.3.1, adds the revision 0.3.1 note at line 18, changes the section 2 heading at line 48, and rewrites section 2 at lines 50 and 52. The spend row at plan line 8 is unchanged. The other three files of revision 0.3, including the cohort specification with the confirmation period rule, are byte-identical by blob ID. The protocol, seed ranking, split sizes, thresholds, estimators, fixtures, manifests and seals are outside the one-file diff and unchanged. PR #86 remains open and draft on base `main` at `3469525f49ad660493fd9c289dc0d02ff9535d95`, head `38feae544385ded94db97a3c4b042d6a8a447eba`; `main` is still `3469525`.

### 4. Development-corpus scope is accepted — PASS

Scoping the requirement to the development corpus leaves the confirmation design frozen. Not opening an unauthorised-change question record is the correct choice and is not a defect.

### Re-check commands and exact results

```text
$ git fetch --deepen=50 public research/atl-gt-001
 * branch research/atl-gt-001 -> FETCH_HEAD
 + 88343a7...38feae5 research/atl-gt-001 -> public/research/atl-gt-001 (forced update)
$ git rev-list --count 88343a7..38feae5
1
$ git diff --stat 88343a7 38feae5
 docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md | 12 ++++++++----
 1 file changed, 8 insertions(+), 4 deletions(-)
$ git diff --numstat 88343a7 38feae5
8	4	docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md
$ git diff --name-status 88343a7 38feae5
M	docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md
$ for f in ...; do git rev-parse 88343a7:$f; git rev-parse 38feae5:$f; done
ATL-GT-001-EVALUATION-DATA-PLAN.md d6d73edf... 1afc5b5652798ed78489b12d0e90b090437aaeff
ATL-GT-001-FIRST-STEP.md f4332d1a... f4332d1a...
ATL-GT-001-SOURCES.md 325ed5de... 325ed5de...
ATL-GT-001-VALIDATION-COHORT.md 93bcbf20... 93bcbf20...
ATL-GT-001-PROTOCOL.md 096d056f... 096d056f...
$ /tmp/review-venv/bin/python -m pytest docs/evaluation -o addopts="" -q
136 passed in 9.99s
GET /repos/Satwik-P28/Atlas/pulls/86
{number: 86, state: open, draft: True, merged: False, commits: 107, changed_files: 28, additions: 6052, deletions: 0}
base main 3469525f49ad660493fd9c289dc0d02ff9535d95
head research/atl-gt-001 38feae544385ded94db97a3c4b042d6a8a447eba
$ git ls-remote public refs/heads/main refs/heads/research/atl-gt-001 refs/pull/86/head
3469525... refs/heads/main
38feae5... refs/heads/research/atl-gt-001
38feae5... refs/pull/86/head
```

**PASS** — the blocking defect at `docs/evaluation/ATL-GT-001-EVALUATION-DATA-PLAN.md:48` is resolved at `38feae544385ded94db97a3c4b042d6a8a447eba`: section 2 is scoped to the development corpus and leaves the confirmation dataset's fixed latest-year period rule unchanged.
