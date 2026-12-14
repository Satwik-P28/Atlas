| How I checked identity | recomputed the git blob id from the bytes I read with `git hash-object`: `d30710bf…`, matching the owner's blob |

Note on method: my clone's `origin` is `Atlas-development`, whose `research/atl-order-001` is still at `dc17b73`
and does not contain the file, and `Satwik-P28/Atlas` needs no auth for a raw read but rejects a git fetch
without one. I therefore read the file over the raw URL and pinned it by recomputing its blob sha rather than
by `git cat-file`. The blob matches, so the bytes I read are the bytes in `6f845b8`.

### 1.2.6 What that record says, and what I add to it

Its own claims, checked against those bytes:

| Their line | My finding | Agreement |
| --- | --- | --- |
| §0: P1 was read from “the Korean and English abstracts and the bibliographic record. **Not the full text**, which is Korean and gated” | **The full text is not gated.** I read the complete published PDF, Korean body included | **I read more; their limit is superseded** (§1.2.1) |
| §1.2: HR@1 0.7157, MRR@10 0.8463, +12.11 pp over BM25, 809 cases | Confirmed from the full text | agree, and I add BM25 0.5946 / 0.7789, the CI [0.0788, 0.1496] and p = 8.409e-10 |
| §1.3: no evidence- or passage-level metric; the cost side “is not measured there” | Confirmed, and they say it themselves: wrong-period rank-1 excludes in-filing evidence error, and evidence measurement is future work | agree, now **sourced from the article**, not from its abstract |
| §1.3: no loss decomposition, no oracle ceiling, no single-instrument audit, nothing on an always-newest corpus | All four confirmed | agree |
| §1.4: three claims closed (finding the failure, adding the period to ranking, period complements content) | Confirmed and kept closed | agree; §1.2.4 keeps them closed |
| §2: P2 read in full (arXiv v3, Tables 1–11) | I read the ACL camera-ready PDF instead; same text, different table numbering | agree; their §2.3 “no fiscal-year metric” matches my §1.2.2 |
| §3: A1 27/27/0; A2 +24.1071 / +15.7642 / −7.1429; A3 −3.5714 / −18.75 / −23.2143 | Re-derived independently in §2 of this record from the same committed JSON | agree to the digit |
| §3.1: N1–N4 not yet supported | My §6 agrees; §5 confirms N1 is still open (recency and asked year are the same document 112/112) | agree; neither record closes N1 |

**What this record has that theirs does not, all read from the article body and therefore unavailable to an
abstract-only reading:**

1. **Their 809 cases are selected on an explicit question year** (982 of 1,193 test questions carry one, then
   filtered to 809). This is the single most important addition: it means “the year is stated in the question”
   is not a finding, and §1.2.4 removes it from the contribution.
2. **Their rerank is supervised** — a logistic regression over 10 engineered temporal features, trained on the
   train split — which is what makes an unfitted rule (M1) a distinct object of study.
3. **They report the damage**: 230 of 809 still fail after Temporal, 177 fixed and 79 broken. So “fixes some,
   breaks others” is theirs, not ours.
4. **They report a subset where it loses**: 1,132 different-company same-year questions, Temporal 0.7385 vs
   BM25 0.7580 (−1.94 pp).

**One design fact from their §4.2 Q4 that matters for M1:** the sealed set is planned to carry the asked year as
“a structured field, **not parsed from question text**”. M1 reads the text. If the sealed questions carry a
structured year but no year in their wording, M1 abstains and the run is a legitimate negative. That is
protocol void condition V2 (§7.1), and it is the first thing the run must evaluate.

**Where I read less than they did:** nowhere. **Where I read more:** P1's full text, which is the whole of
§1.2.1 and items 1–4 above. I keep that reading.

## 2. Step 1 — reproduction: all pass

I recovered the two git objects with `git cat-file -p`, checked both SHA-256 digests against the ATL-ORDER-001
header, and re-ran the committed scripts unchanged. Then I compared the fresh output to the committed JSON.

| Claim | Committed value | Reproduced | Verdict |
| --- | --- | --- | --- |
| Input digests | `9a87b08f…a91f9`, `ecdf938c…cf2b56` | identical | **pass** |
| Baseline metrics recomputed from `records[]` | 8 published values | all 8 within 5e-5 | **pass** |
| `repro_oracle.json` re-run output | committed file | new output `== ` committed, field for field | **pass** |
| `failure_kinds.json` re-run output | committed file | new output `== ` committed, field for field | **pass** |
| Questions whose target is not in slot 1 | 27 of 112 | 27 | **pass** |
| All failures the same kind | K1 `label_older` × 27 | `{"K1_label_older": 27}` | **pass** |
| Document recall@10 | 1.0 | `target_absent_from_list = 0` | **pass** |
| Oracle reorder Δ | `document@1` +24.1071, `mrr` +15.7642 | +24.1071, +15.7642 | **pass** |
| Oracle reorder Δ evidence | `ev@1` −7.1429, `ev@5` −3.5714 | −7.1429, −3.5714 | **pass** |
| Oracle filter Δ | `document@1` +24.1071, `mrr` +15.7642, `ev@1` −7.1429, `ev@5` −18.75 | identical | **pass** |
| Evidence convention | slot identity, `ev@1` 0.5357 | 0.5357; accession matching gives 0.8393, which contradicts the published value | **pass** |

Nothing in the committed record failed to reproduce. That is a stronger result than the brief asked for: the
new output is not merely close to the committed artifacts, it is byte-equal to them.

### 2.1 One fact the brief's wording does not state

"the BM25 and current-Atlas baselines" are, in this artifact, **the same lists**. The 9.6.1 record has two
methods, `bm25` and `lexical_improved`; their recorded `returned_accessions` are identical on 112 of 112
questions and their published metrics are identical to the digit. So there is one baseline here, not two
(`mechanisms.json: method_lists_identical_bm25_vs_lexical_improved = 112`). I report a single baseline column
and do not invent a second one.

`records[]` keys, for the audit trail (23 fields, no text):
`abstained, abstention_reason, answer_rank, citation_resolves, cross_issuer_returned, cutoff, doc_type,
evidence_proxy_rank, failure, future_document_returned, issuer_match, latency_ms, method, period, policy,
question_class, question_type, question_id, returned_accessions, returned_count, target_accession, target_rank`.

## 3. Step 2 — the split: 20 / 6 / 1

### 3.1 The frozen grammar

The whole of what any mechanism in this record may read from a question is one function,
`temporal_common.year_expression`, version `atl-temp-001.parse.v1`. It has four readings, in fixed precedence:

| Precedence | Reading | Trigger | Stated year |
| --- | --- | --- | --- |
| 1 | `fy_full` | `FY 2022`, `FY2022`, `fiscal 2022`, `fiscal year 2022` | the newest anchored year |
| 2 | `full_year` | any bare four-digit year in 1990–2099 | the newest one mentioned |
| 3 | `fy_short` | `FY22`, `FY 22` and no four-digit form | two digits only; the century needs the candidate list |
| 4 | `none` | no year language | none |

"The newest one mentioned" is a choice, and it is frozen: it turns a range question ("FY2019 - FY2021") and a
comparison question ("between FY2023 and FY2022") into one stated year. It picks the period in all 26 cases
where any stated year exists; see §3.4 for the one case where it does not.

### 3.2 The three buckets

| Bucket | Definition | Needs |
| --- | --- | --- |
| **Q** `Q_text_alone` | the stated four-digit year exists, needs no corpus to decode, and equals the question's period | question text |
| **C** `C_question_plus_candidates` | only a two-digit `FY` form is stated, **and** exactly one label in this candidate list has the matching last two digits, **and** that label is the period | question text + candidate list |
| **O** `O_outside_knowledge` | the stated year names no document in the list, or no year is stated | neither source suffices |

The gold period is used **only to label each case with its bucket**. No mechanism reads it. The classifier is
`temporal_split.py::classify`, deterministic, and it prints the matched tokens and a one-line reason per case;
`results/temporal_split.json` keeps the verbatim question text beside each verdict so the verdict can be
re-checked by hand.

### 3.3 Counts

| Population | Q | C | O | total |
| --- | --- | --- | --- | --- |
| **The 27 failures** | **20** | **6** | **1** | 27 |
| All 112 questions (context) | 97 | 8 | 7 | 112 |

The 6 **C** cases are the AMD/`FY22` questions: `00222`, `00563`, `00757`, `00917`, `00995`, `01198`. In each,
the candidate list holds exactly two labels, `2015` and `2022`, and only one of them ends in `22`. The century
is not outside knowledge here; two documents above the target are.

The single **O** case is `financebench_id_00494` (Boeing): *"What production rate changes is Boeing forecasting
for FY2023?"* The question states 2023; the candidate list holds `2018` and `2022`; the period is 2022. The
question asks about the period **after** the one it scores against, so the link "the FY2023 outlook is in the
FY2022 10-K" is knowledge about what a 10-K discloses. Nothing in the text or the candidates supplies it. The
rule abstains on this case, correctly, and it stays wrong.

### 3.4 The six already-correct questions with a disagreeing stated year

For completeness, because a rule that trusts the text can also destroy a right answer: of the 85 already-correct
