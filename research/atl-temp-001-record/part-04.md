questions, 6 fall in **O**, so a text-only resolver cannot pick them out. Five state no year at all
(`01148`, `00685`, `00464`, `00206`, `02416` — e.g. *"What industry does AMCOR primarily operate in?"*). One,
`00702`, states 2019 while the period and the only label are 2021 (*"…substantially increased net income in
2019?"*). In all six, 2019 or no year is absent from the candidate labels, so every mechanism here abstains and
none of them breaks these lists. That is arithmetic on these six cases, not a guarantee: a question that states
a year which **is** a label in the list, but not the period, would be promoted and break a correct answer. No
such case exists in the 112. The sealed set is where that risk gets tested.

## 4. Step 3 — four mechanisms, all frozen before scoring

Each is a pure function of the question text, the recorded slot list, and the two document fields the ranker
already selects (`period` label, `availability_time`). Each permutes slots and deletes nothing, so recall@10
stays 1.0 by construction. None reads `period` (the question's gold year), `target_accession`, `target_rank`,
or the evidence slot. Code: `mechanisms.py`, frozen at SHA-256 `53d64132e38f069f0e90420bfdd6e0dc3b7dcc4984e7b8be1669e082e3c702f3`
with the grammar at `1ad7dfc5cd3a92b8d54ea20fce4da43f720c634b9b7b728d687016a390ecb062`.

**M1 `candidate_vote`.** Vote over the candidate list's own year labels: +3 for the label equal to the stated
four-digit year, +1 for another year the question states, +2 for the label ending in the stated two-digit `FY`
digits, +1 for the newest label in the list. The unique maximum wins, a tie goes to the newest label, and the
vote must reach 2 without the recency point or the list is left alone. Action: move that document's block to
slot 1 and keep every other block in recorded order. In practice the recency point never changes the winner on
this set, because the stated year is itself the newest mention in every multi-year question; it is there so
that a tie is broken by the list, not by the alphabet.

**M2 `text_gate_then_recency`.** Full block sort by label, newest first, applied only when the question states a
four-digit year that is also a label in this list; otherwise the recorded order stands. Gate = question date
language. Action = label recency.

**M3 `period_consistency`.** Score each block 2 for the stated four-digit year, 1 for another year the question
states, 2 for a two-digit match, 0 otherwise. Stable sort by score. Blocks the question does not mention keep
their recorded relative order, so an old vintage is not demoted for being old.

**M4 `cutoff_recency_control`.** Block sort by `availability_time`, newest first. Reads no text and no year. This
is the control for the question itself: it shows a ceiling-reaching fix that assumes nothing about the asked
year already exists, and it shows that this fact is a property of the set (every target is the newest vintage,
112 of 112), not a property of the mechanism.

**Null control `M1_text_rotated`.** M1 with the question text of the next question id in sorted order. If this
also helps, the gain is not coming from the text.

## 5. Step 4 — evaluation on the exposed set only

All 112 questions, in-sample. `document@1` is `document_recall@1`; `mrr` is mean reciprocal rank of the target
document; `ev@1` and `ev@5` are `evidence_proxy@1/@5` under the slot-identity convention that reproduces the
published values. Δ is in points against the recorded baseline.

| Variant | `document@1` | Δ pp | `mrr` | Δ pp | `ev@1` | Δ pp | `ev@5` | Δ pp | fixed | broken | still wrong |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (recorded, = current Atlas lists) | 0.7589 | — | 0.8424 | — | 0.5357 | — | 0.8839 | — | — | — | 27 |
| Oracle ceiling (gold year) | 1.0000 | +24.11 | 1.0000 | +15.76 | 0.4643 | −7.14 | 0.8482 | −3.57 | 27 | 0 | 0 |
| **M1 candidate vote** | **0.9911** | **+23.21** | **0.9955** | **+15.32** | 0.4732 | **−6.25** | 0.8482 | **−3.57** | **26** | **0** | 1 |
| M2 text gate + recency | 0.9375 | +17.86 | 0.9582 | +11.58 | 0.5089 | −2.68 | 0.8393 | −4.46 | 20 | 0 | 7 |
| M3 period consistency | 0.9911 | +23.21 | 0.9926 | +15.02 | 0.4732 | −6.25 | 0.8393 | −4.46 | 26 | 0 | 1 |
| M4 cutoff recency (control) | 1.0000 | +24.11 | 1.0000 | +15.76 | 0.4643 | −7.14 | 0.8214 | **−6.25** | 27 | 0 | 0 |
| Null control (rotated text) | 0.8304 | +7.14 | 0.8815 | +3.91 | 0.4911 | −4.46 | 0.8571 | −2.68 | 10 | **2** | 17 |

### 5.1 What each mechanism did, including what it got wrong

**M1** fixes 26 of 27 and breaks none of the 85. Its one miss is `00494`, the outside-knowledge case, where it
correctly abstains instead of guessing. Its `document@1` is one question short of the ceiling (−0.90 pp). Its
`ev@5` is **equal to the oracle's** −3.57 pp, and its `ev@1` is **0.89 pp better than the oracle**. That is the
record's main positive: on this set a rule that reads only the question and the candidate list buys 96 % of the
document gain at less evidence cost than knowing the gold year.

**M2** is the safest mechanism on `ev@1` (−2.68 pp) and the weakest on documents (+17.86 pp). It leaves all 6
two-digit cases and `00494` wrong, because its gate demands a four-digit year that is also a label. It opens on
50 lists (20 failures, 30 already-correct) and breaks none of them, but it re-sorts 30 lists that were already
right below slot 1, and that costs `ev@5` on 4 of them. M2 is the honest demonstration that a narrow gate buys
evidence safety by giving up 5.35 pp of document gain.

**M3** matches M1 on `document@1` and differs on 5 of 112 lists, all multi-year questions. It is worse on every
metric except `mrr`, where it is 0.30 pp lower than M1, and it costs `ev@5` −4.46 against M1's −3.57. The
per-block score demotes the extra stated years that M1 leaves in recorded order, and that moves evidence slots
down. **M3 moves the error rather than removing it**: same documents at rank 1, worse evidence at 5.

**M4** reaches the ceiling exactly on `document@1`, `mrr` and `ev@1`, and pays the highest evidence price of any
variant at `ev@5` −6.25. It is also the honest answer to the brief's question: **yes, the failure can be fixed
without knowing the gold year — a plain newest-available-first sort does it, at the oracle's document bound.**
It is not a contribution, because a period-aware rerank is what Shon & Chang report (fitted on train; M1 and M4
are not) and what ATL-ORDER-001's R1 already measured (+24.11, `ev@1` −7.14, `ev@5` −6.25). The reason it works is the limit ATL-ORDER-001 §2.3
measured: every target in the exposed set is the newest vintage, so "newest" and "asked" are the same document
112 times out of 112. M4 cannot tell the two apart, and neither can any number in this table.

**The null control is the most uncomfortable row, and it stays.** With the wrong question's text, M1 still
fixes 10 and breaks 2, for +7.14 pp. The cause is that the asked years in this corpus are concentrated in
2020–2023 while `FY2022` appears in most questions, so a random other question's text often names a label in
the list. Read plainly: about 30 % of M1's gain is reproducible with a text that has nothing to do with the
question, and any claim that M1 "understands" the question would be wrong. What survives is the narrower claim:
when the question states a year that is in its own list, M1 uses it, and 26 of 27 failures state such a year.

### 5.2 Per-bucket view

| Bucket | Questions | Failures | M1 fixed | M2 fixed | M3 fixed | M4 fixed |
| --- | --- | --- | --- | --- | --- | --- |
| Q text alone | 97 | 20 | 20 | 20 | 20 | 20 |
| C text + candidates | 8 | 6 | 6 | 0 | 6 | 6 |
| O outside knowledge | 7 | 1 | 0 | 0 | 0 | 1 |
| all | 112 | 27 | 26 | 20 | 26 | 27 |

No mechanism broke a list in any bucket (`document@1_broken = 0` everywhere).

### 5.3 Evidence, question by question

| Variant | `ev@1` gained / lost | `ev@5` gained / lost |
| --- | --- | --- |
| M1 | 4 / 11 | 3 / 7 |
| M2 | 4 / 7 | 3 / 8 |
| M3 | 4 / 11 | 3 / 8 |
| M4 | 4 / 12 | 3 / 10 |
| null control | 2 / 7 | 1 / 4 |

The 11 `ev@1` losses under M1 are the failures whose recorded evidence slot sat on the older document that had
been ranked first: `00070, 00552, 00563, 00917, 00995, 01079, 01198, 02981, 03849, 06272, 06741`. All 11 are
questions where the document fix is bought by moving that document down. On this set that is not an accident to
be tuned away: the defect and the evidence sit on opposite documents. Ids for every flip are in
`results/mechanisms.json`.

## 6. What this record does not establish

1. **It cannot show that "asked" is being read rather than "newest".** No mechanism here, and no number in the
   table, distinguishes them: the exposed set says they are the same document 112 of 112 times.
2. **In-sample.** All 27 ids, all 112 questions and the corpus were used to define the defect, and the four
   mechanisms were written after reading those cases. The numbers in §5 are hypotheses, not measurements.
3. **Two-digit cases ride on a two-label list.** In 6 of 6, the century is fixed because the list holds 2015 and
   2022 and nothing else. A list with 2022 and 1922, or 2022 and 2222, would break `resolve_century`; the rule
   abstains when the match is not unique, which is safe but untested here.
