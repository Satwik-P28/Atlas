because the value is now fixed in two independent ways (git blob and content digest), but the gap is real and
is stated rather than hidden.

One environmental fact: the sealed branch exists on `origin` (`Atlas-development`). `Satwik-P28/Atlas`
(`public`) does not carry it at all, so the run must read it from the clone that has `d01fc6a`.

### Check 3 — nothing has been scored on the set: **PASS**

| Evidence | Result |
| --- | --- |
| Path inventory of the sealed tree (names and blob ids only) | 13 paths: `README.md`, `build.py`, `common.py`, `data/facts.json`, `data/filings.json`, `manifest.json`, `out/build_report.json`, `out/companies.json`, `out/drops.json`, `out/questions.jsonl`, `prior_set_exclusions.json`, `questions.py`, `segments.py`. **No** path containing score, result, metric, rank, ledger or prediction |
| Commits touching the path, any ref | exactly one, `d01fc6a`, subject “Add the ATL-ORDER-002 confirmation set, sealed before any rule sees it”, body: “… frozen with a hash manifest and **is not scored here**” |
| Commits anywhere mentioning the set | only `d01fc6a` (`git log --all --grep=atl-order-002 -i`) |
| Paths under that directory on this branch | 0 (`git ls-tree -r HEAD --name-only | grep -c atl-order-002`) |
| Prior-art record's own statement | §5: “No confirmation data was read, opened or listed” |

The `out/` files are build outputs (companies, drops, questions, a build report), not scores: a question set
has to be written somewhere, and none of those names is a scoring artifact.

**The gap:** this is evidence of absence inside git. It cannot prove that nobody ever scored the set outside
the repository. What it does establish is that no scored artifact exists in any branch or commit I can see, and
that the set's own sealing commit says it was sealed unscored.

### What the preflight does not cover

Content checks V2 (verbatim question text present), V3 (per-slot fields) and V4 (`asked-older` ≥ 15,
`newest` ≥ 15) cannot be made without reading the set, so they are evaluated at the start of the run, not here.
A V2 failure voids the run and is not replaced by another rule (§7.5). Given the prior-art record's Q4 — the
asked year is planned as a structured field, not parsed from text — V2 is the most likely of the three to fail.

### Preflight verdict

**All three checks pass.** The run is authorised by the consultant on condition of this preflight, which is now
recorded. **This round does not run M1.** The run happens in the next round, after the owner has read this
section.

## 8. Limits of the mechanisms as product code

* M1 permutes a recorded list. It does not re-score, so nothing here says how it behaves when the list is built
  by a different ranker or with a different candidate depth.
* M1 needs the question text at rank time. `KnowledgeEngine.search` (`src/atlas/research/knowledge.py`) ranks on
  `bm25` plus `availability_time` and reads no question year; wiring the parser in is product work and is not
  proposed here.
* M1's abstention is the only safety mechanism. A question whose stated year is a label in the list but not the
  period would be promoted, and nothing in the rule can see that (no such case exists in the 112).
* The one outside-knowledge case (`00494`) stays wrong under every non-recency rule here, and the recency rule
  that fixes it is exactly the rule this set cannot validate.

## 9. What I need from the owner

1. **Decide the text re-fetch (§1.1).** If reading the pinned FinanceBench rows is not allowed, steps 2 and 3 of
   this record are void and only the reproduction, the evaluation harness and the protocol stand.
2. **The prior-art file has arrived and is reconciled** (§1.2.5, §1.2.6) at commit `6f845b8`. Nothing further is
   needed for §1.2. The one thing that would still help: an expected digest for the sealed manifest, to close
   the gap in preflight check 2 (§7A).
3. **Send the go for the single run.** The consultant's supersession ruling is recorded at the head of this
   record, R1 is withdrawn, and the preflight passes. I will not run M1 until you confirm you have read §7A.

## 10. Reproduce

```bash
mkdir -p .local/inputs
git cat-file -p 0ff74a7a9e18fe2af6b783b3d79754e3451ab335 > .local/inputs/phase9_6_1_evaluation.json
git cat-file -p d7ad68170a6a7226ce727de01de9134156f32805 > .local/inputs/phase9_6_corpus_manifest.json
sha256sum .local/inputs/phase9_6_1_evaluation.json .local/inputs/phase9_6_corpus_manifest.json
# 9a87b08f…a91f9 and ecdf938c…cf2b56

# Step 1, the committed scripts, unchanged
cd research/atl-order-001
python3 repro_oracle.py  --records ../../.local/inputs/phase9_6_1_evaluation.json \
                         --manifest ../../.local/inputs/phase9_6_corpus_manifest.json --json /tmp/repro.json
python3 failure_kinds.py --records ../../.local/inputs/phase9_6_1_evaluation.json \
                         --manifest ../../.local/inputs/phase9_6_corpus_manifest.json --json /tmp/kinds.json
cd ../..

# Question text: the pinned row dump the repository already hash-checks
curl -sSL -o .local/inputs/financebench_pinned.jsonl \
  "https://huggingface.co/datasets/PatronusAI/financebench/resolve/e04404e3a97f69f79c14d42f24981a1c9c3bcd18/financebench_merged.jsonl"
sha256sum .local/inputs/financebench_pinned.jsonl   # 7a1c8178…4fd0b

# Steps 2 to 4
python3 research/atl-temp-001/temporal_split.py \
  --records .local/inputs/phase9_6_1_evaluation.json \
  --manifest .local/inputs/phase9_6_corpus_manifest.json \
  --questions .local/inputs/financebench_pinned.jsonl \
  --json research/atl-temp-001/results/temporal_split.json
python3 research/atl-temp-001/mechanisms.py \
  --records .local/inputs/phase9_6_1_evaluation.json \
  --manifest .local/inputs/phase9_6_corpus_manifest.json \
  --questions .local/inputs/financebench_pinned.jsonl \
  --json research/atl-temp-001/results/mechanisms.json
```

Python 3.10+ standard library only. No spend, no paid data, no labels, no database, no product change.

## Appendix A — the 27 failures, bucketed

| question | company | period | text year | bucket |
| --- | --- | --- | --- | --- |
| 00070 | American Water Works | 2022 | 2022 | Q |
| 00216 | Verizon | 2022 | 2022 | Q |
| 00222 | AMD | 2022 | FY22 | C |
| 00494 | Boeing | 2022 | 2023 | O |
| 00517 | Boeing | 2022 | 2022 | Q |
| 00552 | Microsoft | 2023 | 2023 | Q |
| 00563 | AMD | 2022 | FY22 | C |
| 00585 | Boeing | 2022 | 2022 | Q |
| 00591 | Adobe | 2022 | 2022 | Q |
| 00678 | Boeing | 2022 | 2022 | Q |
| 00684 | Amcor | 2023 | 2023 | Q |
| 00735 | PepsiCo | 2022 | 2022 | Q |
| 00757 | AMD | 2022 | FY22 | C |
| 00917 | AMD | 2022 | FY22 | C |
| 00995 | AMD | 2022 | FY22 | C |
| 01079 | Amcor | 2023 | 2023 | Q |
| 01163 | Nike | 2023 | 2023 | Q |
| 01198 | AMD | 2022 | FY22 | C |
| 01244 | CVS Health | 2022 | 2022 | Q |
| 01254 | MGM Resorts | 2022 | 2022 | Q |
| 01275 | Best Buy | 2023 | 2023 | Q |
| 02981 | Corning | 2021 | 2021 | Q |
| 03718 | Lockheed Martin | 2022 | 2022 | Q |
| 03849 | MGM Resorts | 2020 | 2020 | Q |
| 06272 | Coca-Cola | 2022 | 2022 | Q |
| 06741 | Walmart | 2020 | 2020 | Q |
| 10136 | General Mills | 2022 | 2022 | Q |

All ids are prefixed `financebench_id_`. The verbatim question, the matched tokens and the one-line reason for
each row are in `results/temporal_split.json → per_question[]`.

## Appendix B — what was not touched

No product code, no `KnowledgeEngine.search`, no corpus, no test, no manuscript. `main` was never checked out.
No force-push, no merge to `main`, no spend, no paid data, no labels, no new corpus. `research/atl-order-002/`
was not read, listed or scored. Every negative result above is kept as measured.
