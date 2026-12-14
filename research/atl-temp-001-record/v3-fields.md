# ATL-TEMP-001 — V3 fields: where they are, and why they are absent from the set

V3 requires three fields per question: `evidence_proxy_rank`, `cutoff` and `availability_time`.
The sealed dataset `research/atl-order-002/out/questions.jsonl` at
`d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a` has none of them. It carries only document-level
candidates. The run's `checks.v3_fields: true` was computed on records the runner built from the
dataset. It is not a schema check of the dataset, and as a schema check V3 is **not met**.

| Field | Where it exists | How it was supplied | Why it is absent from `questions.jsonl` |
| --- | --- | --- | --- |
| `evidence_proxy_rank` | Not in the dataset. Derived by `run-sealed-m1.py` | Position of the candidate whose `document_url` equals `support.document_url`, 1-based, in the recorded candidate order; `null` when no candidate matches | The set stores document-level candidates only. The generator has no slot model, so there is no slot identity to record. The proxy is document-level, not the exposed set's slot-identity proxy. |
| `cutoff` | `asked_fiscal_period_end` on each question row | Copied per question by the runner | The field is present under another name. It is not a retrieval cutoff, only the asked period end. |
| `availability_time` | `filing_date` on each candidate document | Copied per candidate by the runner | The field is present per document, not per question, so a per-question scalar does not exist. |

`evidence_slot_missing: 7` means 7 of 180 questions had no candidate whose `document_url` matched
`support.document_url`. Those rows have no evidence slot and are left out of the `@1` and `@5`
flips. The cause of the 7 misses was not established, and this addendum does not guess it.

Consequence for the record: the `ev@1` and `ev@5` numbers in the sealed run use a document-level
proxy that is not the exposed convention. They are reported as such. They cannot be compared
directly with the exposed `ev@1` and `ev@5`.

Status: **REVIEWED** (schema read at the sealed commit; no field of the three is present).
