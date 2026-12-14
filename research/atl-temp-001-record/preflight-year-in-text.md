# Non-scoring preflight — does the sealed question text state the asked year?

Committed before the single M1 run. Source: `research/atl-order-002/` at sealing commit
`d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a`, file `out/questions.jsonl`, 180 rows.

## Result

| Measure | Count |
| --- | --- |
| Sealed questions | 180 |
| Text states the asked fiscal year, digits or words | **180** |
| ... by the frozen grammar's digits or `FY` two-digit form | 180 |
| ... by a spelled-out year only | 0 |
| Text states some year language | 180 |
| Asked-older questions (`asked_year_relation = "older"`) | 120 |
| ... of those, text states the asked year | **120** |
| Asked-latest questions (`asked_year_relation = "latest"`) | 60 |

Verdict for V2 (§7.1): **pass**. The text states the asked year, so M1 can read it. No abstention on V2 grounds.

## Method

Three fields read only: `question`, `asked_fiscal_year`, `asked_year_relation`. Not read: `candidate_documents`,
`gold_*`, `support`, `asked_year_filing`. No candidate list, no retrieval, no metric, no gold answer, no spend.

A question counts as naming the asked year if either reading matches:

1. **digits** — the frozen grammar `atl-temp-001.parse.v1` (`temporal_common.year_expression`) finds the asked
year as a four-digit year in the text, or a two-digit `FY` form whose digits equal the asked year's last two;
2. **words** — the text contains a spelled-out form of the asked year (“twenty twenty-two”, “two thousand and
twenty-two”), matched case-insensitive, hyphen or space.

Script: `research/atl-temp-001/preflight_year_in_text.py` (local commit, standard library only). It writes counts
and this method, never a question and never a per-question row.

## What this does not establish

It does not say the stated year is the document the run should promote, and it says nothing about evidence.
It is a presence check on the text only. Whether the stated year is the asked year of the *right* filing is
what the run measures.
