# ATL-PROV-001: bounded record provenance report

**Status: UNREVIEWED DRAFT — record only. Not reviewed. Do not merge.**

| Field | Value |
| --- | --- |
| Report | ATL-PROV-001 |
| Date | 2026-12-19 |
| Authority | Consultant ruling ATL-AUDIT-001-R1 (2026-12-19) under the "Atlas: Product, Research and Open-Source Adoption Directive" |
| Scope | One bounded provenance search for records ATL-ORDER-002 and ATL-EVIDENCE-001 |
| Spend | Zero |
| Outcome | Both records located in the private repository; neither located record's data is in the public repository |

## 1. Results

| Record | Result | Location | Sealed status |
| --- | --- | --- | --- |
| ATL-ORDER-002 | LOCATED (private repository) | `Satwik-P28/Atlas-development`, branch `research/atl-order-002-confirmation-data`, commit `d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a` | Sealed. The record states it is sealed and not scored. |
| ATL-EVIDENCE-001 | LOCATED (private repository) | `Satwik-P28/Atlas-development`, branches `research/atl-evidence-001-formulation` and `research/atl-evidence-001-dev` | Not marked sealed. Described as formulation records and a frozen development probe. |

No sealed data was copied. No dataset was unsealed. No outcome or interpretation is added beyond the statements in the records.

## 2. Record details

### 2.1 ATL-ORDER-002

- Repository: `Satwik-P28/Atlas-development` (private).
- Ref: `research/atl-order-002-confirmation-data`.
- Commit: `d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a` (tip of the branch; commit date 2026-12-14T01:16:04Z).
- Key paths (not exhaustive): `research/atl-order-002/README.md`, `research/atl-order-002/manifest.json`, `research/atl-order-002/out/questions.jsonl`.
- Description: a confirmation set for the fiscal-year ordering question, with a hash manifest. The record states it was sealed on 2026-12-14T01:15:37Z, is frozen with a hash manifest, and is not scored here.
- Sealed: yes. Only the record summary and identifiers are reported here.
- Public repository cross-reference: `Satwik-P28/Atlas` has no `research/atl-order-002/` file or path on any branch. Branch `research/atl-order-001` has `research/atl-order-001/prior-art-temporal.md` at commit `6f845b87c0326b250e553db73cdd7084f84c4976` (commit date 2026-12-14T01:37:23Z); section 4 is a design record for ATL-ORDER-002, not the sealed set. Branch `research/atl-temp-001` also cites the sealed set in its research record, without holding its files.
- A dedicated pull request for the ATL-ORDER-002 set was not located by the issue and pull request text search. The branch and commit above were reviewed through the GitHub API.

### 2.2 ATL-EVIDENCE-001

- Repository: `Satwik-P28/Atlas-development` (private).
- Formulation record:
  - Ref: `research/atl-evidence-001-formulation`.
  - Commit: `8e334c4429a7310e1d37d1affd51e5a0cac032d4` (tip; commit date 2026-12-15T06:16:38Z).
  - Key paths (not exhaustive): `research/atl-evidence-001/RECORD.md`, `research/atl-evidence-001/prior-art/PRIOR-ART.md`.
  - Draft pull request: #33, opened 2026-12-15T06:16:52Z, open and unmerged.
  - Description: problem formulation and prior-art screen. The PR record states that no dataset was built, no benchmark was frozen and no retrieval, scoring or evaluation was run; spend is zero.
- Development record:
  - Ref: `research/atl-evidence-001-dev`.
  - Commit: `39e11662697ef1d803968213d592429f3ffff4e1` (tip; commit date 2026-12-15T07:57:53Z).
  - Key paths (not exhaustive): `research/atl-evidence-001-dev-execution/AUTHORIZATION.md`, `research/atl-evidence-001-dev-execution/RUN-RECORD.md`, and the committed result files under `research/atl-evidence-001-dev-execution/results/`.
  - Draft pull request: #34, opened 2026-12-15T06:40:28Z, open and unmerged.
  - Description: a development probe and its execution record. The PR record states that the probe was frozen and executed once, spend is zero, and no new dataset or sealed Atlas set was touched.
- Sealed: not marked sealed. The development probe is described as frozen with a protocol digest; the records do not describe a sealed dataset.
- Public repository: no branch, file or commit in `Satwik-P28/Atlas` holds an ATL-EVIDENCE-001 record.

## 3. Search record

Search date: 2026-12-19 (UTC).

### 3.1 Public repository: `Satwik-P28/Atlas`

- Cloned the full repository and fetched all heads and tags present at search time: all remote branches plus tags.
- `git grep -n -I -E 'ATL-ORDER-002|ATL-EVIDENCE-001'` on the worktree and on every remote branch ref.
- `git log --all -S 'ATL-ORDER-002'`, `git log --all -S 'ATL-EVIDENCE-001'`, `git log --all -i -G'ATL-ORDER-002|ATL-EVIDENCE-001'`, and `git log --all --grep` for both IDs.
- Checked all file paths on all remote branches for names containing `order-002` or `evidence-001`.
- GitHub API: code search, issue and pull request search, commit lookup, and pull request listing.
- Findings: ATL-ORDER-002 appears only as a design record and as a reference in public research records. ATL-EVIDENCE-001 has no branch, file or history match. Neither record's data is in the public repository.

### 3.2 Private repository: `Satwik-P28/Atlas-development`

- Terminal access: a local checkout of `main` at `6f1870cf58f90819ef6eb87dca4dea0a420d0bbc` (140 commits) was searched with `git log --all -i -G'ATL-ORDER-002|ATL-EVIDENCE-001|ATL-EVIDENCE'` and per-commit `git grep`.
- `git fetch` to refresh private refs failed in the terminal with `fatal: could not read Username for 'https://github.com': No such device or address`. No terminal credential was available for the private repository.
- The remaining private-repository searches used the connected GitHub API: branch listing, GraphQL ref-name queries for `order` and `evidence`, default-branch code search, issue and pull request search, pull request metadata, branch metadata, and commit lookup by SHA.
- Findings: both records were located on non-default branches as listed in section 2.

### 3.3 Access limits

- The private repository could not be cloned or fetched from the terminal without credentials. Therefore `git log --all` and `git grep` were not run over the full private git history.
- GitHub code search for the private repository covers the default branch only. Non-default branches were found through ref-name queries, branch metadata, and issue and pull request search.
- No private file contents beyond metadata and the record statements summarised above were copied into this report.

## 4. Boundaries

- Record only. No merges, no issue or label changes, no spend.
- No sealed evidence was modified, copied, or unsealed.
- The outcome is limited to whether the records were located. No statement is made that either record is complete, successful, failed or nonexistent.
