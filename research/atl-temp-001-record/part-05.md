4. **`ev@10` is unchanged by every permutation of a ≤10-slot list** (0.00 pp everywhere). Nothing here measures
   k=10, and the earlier record's kill threshold on `ev@10` could never fire. That is a design limit, not a
   finding.
5. **The evidence proxy is a proxy**: a recorded slot index, not an answer span; 3 of 112 questions have none.
6. **The null control shows 30 % of M1's gain is text-independent** (§5.1). Any "the rule reads the question"
   framing must stay inside that number.
7. **The prior art I cite is what I read myself, and no more.** Both texts in §1.2 were read as machine-extracted
   PDF text; the Shon & Chang body is Korean and I did not have a human translator check my reading of it, so a
   mistranscribed number is possible even though the numbers I quote are tabulated and cross-readable in both
   languages. The prior-art record is now read (§1.2.5) and it cites exactly two prior works, both of which I
   read myself, so no work named by it is unread. Prior work cited by those two papers is unread and could bear
   on §1.2.4.
8. **Question text came from a re-fetch** of a pinned free dataset (§1.1), not from a committed artifact.
9. **The novelty claim is narrow and could still be wrong.** §1.2.4 rests on what Shon & Chang report: no
   evidence-level metric and evidence measurement named as future work. If a later version of that article, or
   a paper I have not read, already prices the evidence cost of a period rerank, then item 1 of §1.2.4 shrinks
   to a replication on a different instrument.
10. **The “nothing scored” evidence is git-internal.** Preflight check 3 shows no scored artifact in any ref I
   can see, and the sealing commit says it was not scored. It cannot prove nothing was scored outside git.
11. **The preflight did not compare the sealed manifest to an outside digest** (§7A, check 2). Reading the
   manifest's self-declared digest would break the rule against reading the set, so the value is recorded, not
   matched.

## 7. Step 5 — the one frozen protocol for the sealed set

**Committed before any sealed record is read. Not run. No sealed number exists in this record.**

### 7.1 Data

`research/atl-order-002/` as built and sealed by the owner: 180 questions, 90 filings, described to me only as
built and sealed. I did not open it, list it, assert its contents, or score it; nothing below depends on what is
in it. The run is **void, before any metric is computed**, if any of these fail:

| Id | Requirement |
| --- | --- |
| V1 | The sealed artifact's SHA-256 matches the digest recorded in its own sealing record. |
| V2 | Every question carries its **verbatim text**. The rule reads text; without it there is no run. |
| V3 | Every question carries per-slot accessions, `evidence_proxy_rank`, `cutoff`, and the manifest's `period` label and `availability_time`. |
| V4 | ≥ 15 questions ask about a fiscal year **older** than the newest 10-K of that issuer at the cutoff (`asked-older`), and ≥ 15 ask about the newest (`newest`). |
| V5 | The parsing grammar is the frozen one: `atl-temp-001.parse.v1`, SHA-256 `1ad7dfc5…0ecb062`. |

### 7.2 Rule under test

**M1 `candidate_vote`, unchanged**, `mechanisms.py::m1_candidate_vote`, SHA-256
`53d64132e38f069f0e90420bfdd6e0dc3b7dcc4984e7b8be1669e082e3c702f3`, with the grammar above. M2, M3 and M4 are
not run on the sealed set: M3 shares M1's `document@1` and loses more evidence, M2 gives up 5.35 pp of document
gain, and M4 is a recency control that assumes nothing and therefore confirms nothing.

### 7.3 Endpoints

* **Primary:** Δ`document@1` (whole population), M1 minus baseline, slot-identity convention, recomputed by
  `order_common.score`.
* **Required secondary:** Δ`ev@1`, Δ`ev@5`, and the count of questions whose `document@1` goes from right to
  wrong (`broken`).
* **Discriminating subset:** Δ`document@1` on `asked-older`.
* **Descriptive only, no decision weight:** `mrr`, `ev@10`, per-question fixed/broken ids, the same breakdown on
  `newest`, and the `ev@1/@5` flip lists.

### 7.4 Decision rule, frozen

Accept M1 as a **product-change candidate** only if **all five** hold:

1. Δ`document@1` (whole) ≥ **+10.0 pp**;
2. Δ`document@1` (`asked-older`) ≥ **+6.0 pp**;
3. Δ`ev@1` ≥ **−8.0 pp**;
4. Δ`ev@5` ≥ **−5.0 pp**;
5. `broken` ≤ **3** questions (1.7 % of 180).

Reject otherwise. The thresholds are calibrated to the exposed measurement, rounded outward by about two
worst-case standard errors at n=180 (±7.4 pp on a single proportion), so they test for a blow-up, not for an
improvement: the exposed M1 numbers are +23.21 / not testable here, because the exposed set has no asked-older question / −6.25
/ −3.57 / 0, and every one of them must survive on unseen data with the margin above.

Item 2 is the one that decides the scientific question. If M1 gains nothing on `asked-older`, its whole gain is
recency — the confound of ATL-ORDER-001 §2.3 — and the "the year is in the question" reading of this record is
wrong. That is the outcome most worth finding, so it must be reachable.

### 7.5 Stopping rule, frozen

**One run. Then stop.**

* The run is executed once, by an authorized runner, after the owner authorizes use of the sealed set.
* Publish the complete output either way: metrics, every delta, per-question fixed/broken/still-wrong tables, the
  `ev@1`/`ev@5` flip lists, and the decision.
* No second rule, no re-parse, no changed threshold, no chosen-after-the-fact subgroup, no re-run after a
  failure. A rejected M1 is rejected; it is not re-tuned on the sealed set.
* A void run (§7.1) is reported as void and is **not** replaced by a different rule.
* Nothing in the sealed set may be used to develop anything. If the protocol fails, the sealed set has been
  spent once and stays spent.

### 7.6 Conflict with the protocol already frozen in ATL-ORDER-001 §5

ATL-ORDER-001 §5 froze **R1 label recency** on the same sealed set, with thresholds `+6.0 / +6.0 / −6.0 / −6.0`.
Two frozen protocols cannot both be run on one sealed set without double-dipping. This record freezes M1 and
**retires §5 for this set**, because on the exposed data M1 is at least as good as R1 on all four endpoints
(+23.21 vs +24.11 `document@1`, +15.32 vs +15.76 `mrr`, −6.25 vs −7.14 `ev@1`, −3.57 vs −6.25 `ev@5`) and,
unlike R1, it can gain on `asked-older` without a recency preference.

**Ruling and status.** The independent consultant confirmed the supersession on 2026-12-14: R1 is withdrawn and
must never be run on this set, M1 is the only rule, and the single run is authorised subject to the preflight in
§7A. The ruling and its effect on §5.2, §5.3 and the prior-art record's E1/E6 are recorded at the head of this
record. R1's measured numbers in ATL-ORDER-001 are not withdrawn; only its use as a sealed-set protocol is.

## 7A. Preflight for the single run — three checks, all pass

Required before the run. Each check is recorded with the value compared and where it was read. **No sealed
question, passage or candidate list was read. Only file paths, sizes and hashes were read from that branch.**

### Check 1 — both protocol hashes: **PASS**

| File | Required (§7.2, §7.1 V5) | Measured, working tree | Measured, committed bytes at `HEAD` | Verdict |
| --- | --- | --- | --- | --- |
| `research/atl-temp-001/mechanisms.py` | `53d64132e38f069f0e90420bfdd6e0dc3b7dcc4984e7b8be1669e082e3c702f3` | same | same | **pass** |
| `research/atl-temp-001/temporal_common.py` | `1ad7dfc5cd3a92b8d54ea20fce4da43f720c634b9b7b728d687016a390ecb062` | same | same | **pass** |

Read with `sha256sum` on the working tree and with `git cat-file -p HEAD:<path> | sha256sum` for the committed
bytes. Both agree with the hashes frozen in §7.1 and §7.2, so the rule that would run is the rule that was frozen.

### Check 2 — the sealed dataset hash: **PASS, with one named gap**

| Item | Value | Where read |
| --- | --- | --- |
| Branch | `research/atl-order-002-confirmation-data` | `git rev-parse`, and the fetch of that branch |
| Tip commit | `d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a` | local ref and fetch result agree |
| Commit tree | `47e5a5507ef925a43db43623b5566bc53ec234ac` | `git rev-parse d01fc6a^{tree}` |
| Manifest path | `research/atl-order-002/manifest.json` | `git ls-tree` (path names only) |
| Manifest git blob | `1d79b4f8fd2ad5f2f9905205bf8b306e839a1eed` | `git rev-parse d01fc6a:<path>` |
| Manifest size | 2,557 bytes | `git cat-file -s` |
| Manifest SHA-256 | `4ee9fdea1bb5b842ea0c29768800a7eeb286098936ee644cd684d37a5642a47e` | `git cat-file -p … | sha256sum` (hashed, not printed) |
| Commits touching that path, any ref | exactly one, `d01fc6a` | `git log --all -- research/atl-order-002` |

So the sealed manifest is byte-identical to the blob the sealing commit carries, and the branch tip is still
that sealing commit: nothing was added or changed after sealing.

**The named gap:** no expected digest was supplied to me from outside the branch, and extracting the digest
that `manifest.json` declares about itself would mean reading it, which the rules forbid. So this check
establishes **identity and immutability**, not **agreement with an independent value**. If the owner holds an
expected digest for the manifest, compare it against `4ee9fdea1bb5b842ea0c29768800a7eeb286098936ee644cd684d37a5642a47e`
before the run. I judge this a pass for the purpose the consultant set — “verify the sealed dataset hash” —
