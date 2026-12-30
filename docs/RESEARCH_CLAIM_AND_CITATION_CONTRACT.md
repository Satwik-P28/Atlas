# Research claim and citation contract

Contract: `atlas.research_claim.v1` (`src/atlas/research/claims.py`).

A memo statement is not text with a number in it. It is a claim with an identity, a type, and
either resolvable evidence or a reproducible transformation. If neither can be established,
the claim is published as unsupported rather than softened into a fact.

## Claim record

| Field | Meaning |
| --- | --- |
| `claim_id` | `CLM-` + SHA-256 of issuer, type and key. Stable across rebuilds. |
| `research_object_id` | The memo that publishes the claim. Excluded from the memo hash. |
| `claim_type` | One of the seven types below. |
| `statement` | The exact sentence the memo renders. |
| `value`, `unit`, `currency` | Canonical decimal string and unit; never a formatted string. |
| `period` | Start, end, type and fiscal period the claim speaks about. |
| `cutoff` | Information cutoff the claim was built under. |
| `evidence_ids` | Every SEC record the claim rests on. |
| `observation_ids` | Market observations, when a price is cited. |
| `model` | Name, version, compiler version, fingerprint, audit verdict. |
| `assumption_ids` | Analyst assumptions the number depends on. |
| `transformation` | Human-readable formula or method. |
| `computation` | Machine-checkable inputs, formula key, operator version, tolerance. |
| `verification` | Outcome, checks and diagnostics. |
| `limitations` | What the claim does not establish. |

## Types

`observed_fact`, `derived_financial_metric`, `model_output`, `analyst_assumption`,
`analyst_hypothesis`, `methodology_disclosure`, `unsupported_claim`.

Only the first three are factual. An analyst hypothesis is never rendered as an observation,
and an assumption keeps its authored value and carries no evidence that would imply it was
reported.

## Verification outcomes

`verified`, `partially_verified`, `unsupported`, `missing_evidence`, `incompatible_model`,
`restricted_source`, `unverifiable_historical_availability`.

Non-factual claims carry the explicit marker `not_applicable` instead of borrowing a factual
outcome. There is no numeric confidence score: a reviewer reads the outcome and the
diagnostics.

## What each type is checked against

**Observed fact.** The claim must carry an explicit period label; without it the verifier
adds `missing_period_label`. The cited record must exist, belong to the claimed issuer, cover the
claimed period, carry the claimed unit and currency, hold exactly the claimed value, and have
become available at or before the cutoff. A matching record sets `verified`; a missing record
sets `missing_evidence`; any other mismatch sets `unsupported` with a named diagnostic.

**Derived metric.** Every input must resolve to stored evidence with the stated value, the
value must reproduce from the recorded formula with a relative tolerance of `1e-9`, and the
operator version is recorded (`atlas.claim.arithmetic.v1`). The recomputation is written in
the verifier, not called from the read model that produced the number.

**Model output.** The execution manifest must name the model and version, the compiler version
must match the current implementation, the independent component audit must have passed, and
at least one assumption must be declared. An audit failure sets `unsupported`; a different
compiler sets `incompatible_model`.

## Diagnostic codes

`evidence_missing`, `issuer_mismatch`, `period_mismatch`, `missing_period_label`,
`value_mismatch`, `unit_mismatch`, `currency_mismatch`, `availability_after_cutoff`,
`model_incompatible`, `model_audit_failed`, `observation_revision_unresolved`,
`citation_span_unavailable`, `export_rights_prohibited`.

## Temporal scope

Every factual numeric claim (`observed_fact`, `derived_financial_metric`, `model_output`),
including reported, derived, point-in-time, time-series and model-output claims, must carry
an explicit temporal scope in its structured `period` object. The object must contain at
least one real ISO calendar date (`YYYY-MM-DD`) in `end`, `as_of`, or `valuation_date`.
All three keys are accepted for every factual type. If more than one is present, they must
carry the same date; conflicting accepted keys produce `missing_period_label`. The resolved
date is bound to the claim's evidence period and statement date: observed and derived claims
are checked against the stored evidence period and the statement's ISO date, while model
outputs are checked against any ISO date in the statement (model statements need not repeat
the date). Thus `period.end`, `period.as_of`, and `period.valuation_date` cannot satisfy
temporal scope with a date that contradicts the evidence or statement. If `start` is present
it must also be a valid ISO date (a forecast start, when applicable). An absent or
non-object `period`, a non-date value, a placeholder value (for example `unknown`, `TBD`,
`N/A`, or the sentinel dates `0000-00-00`, `1900-01-01`, `9999-12-31`), or conflicting
accepted keys produces the `missing_period_label` diagnostic and prevents `verified`. Only
genuinely atemporal mathematical constants and structural metadata are exempt.

A structured period field is not enough when the published statement conflicts with it or
names an unknown or unspecified period. For every factual type, statements such as
`unspecified period`, `period not specified`, `date unknown`, `as-of date TBD`, `period: N/A`,
`no explicit period label`, `forecast period unspecified`, `timeframe unknown`, `undated` or
`TBD` produce `missing_period_label` even when the structured period holds a valid date.
The same applies to punctuated forms after `as of` or `as-of`, such as `as of: unknown`,
`as of - unspecified`, `as-of; TBD` and `as-of, N/A`. In addition, a non-empty statement for
an observed or derived claim must contain an explicit valid ISO date; model-output statements
do not have to repeat the date, but they must not name an unknown or unspecified period.

Diagnostics are never dropped. A claim that fails verification stays in the memo, appears in
the unresolved-contradictions section, and is counted by the evidence-integrity dimension.

## Citations

Every citation resolves to a stored object:

* SEC evidence — CIK, accession number, form type, filed date, acceptance timestamp,
  reporting period, XBRL concept, value, unit, evidence id, source document id, content hash,
  and an inspector path.
* Market observation — security, MIC, provider, session, revision, observation id, content
  hash, rights class and adjustment convention.
* Model output — model, version, compiler version, operator versions, fingerprint, inputs,
  assumptions and audit verdict.

**What is never invented:** a page number, a quotation, or a passage offset. Atlas stores the
structured fact and the source document id; if exact passage localisation is unavailable the
citation says so (`passage: null` with a stated reason) instead of fabricating one.

## Rights

A citation carries the rights class of its source. `claim_contract.rights_decision()` treats
`public_domain`, `project_authored` and `permitted` as redistributable and everything else —
including an unknown class — as restricted. Export refuses when a cited source is restricted,
and the refusal names the source. Rights are a decision, not a warning.
