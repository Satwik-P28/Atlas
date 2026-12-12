# ATL-GT-001 -- part 5: human review without money

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). The mechanical route leaves a small
residue that needs judgement.

Revision 0.9 answers the GT-M8 review. The packet now has two explicit views, so the first-view context cannot be a crop built around the mechanically selected cell, and the first-pass record keeps the concept, period, scope and unit of the answer and of both operands of a derived answer. The diagnostic frame now separates a candidate absence from an established one, and keeps within-accession conflicts, cross-accession disagreements and vintage differences apart, with candidate-level accession and value evidence required before a disagreement counts as verified. The primary agreement statistic, the 0.90 threshold and the fixed 24-item denominator are unchanged, and nothing was acquired or reviewed.

Revision 0.8 answers the GT-M7 review. The label-agreement gate is now one defined three-way
statistic with a fixed denominator. The first pass withholds machine-selected hints as well as the
mechanical value, and the change rate between passes is named the post-exposure revision rate.
The diagnostic frame now has its own candidate population, rank order and substitution rule.
Nothing was acquired or reviewed, no historical record changed, and no item is certified.

## 5.1 The packet: two views

The packet shows the same item twice, and the first view must not contain the answer.

**First view, before exposure.** The reviewer sees:

- item id and question text;
- accession, period end, form, acceptance time;
- unmarked original filing context, as text: enough of the filed table to find the cell
  independently, with its row labels, column headers and scale banner intact (the filing body
  stays local and uncommitted);
- for a derived question, the same unmarked context for both operands.

The context is taken from the filing, not from the authoring path's selection. It carries no
highlighting, no crop around a machine-selected cell, no preselected row or column and no
ranking of candidate cells. The assembly records which page range and table were sent.

**Second view, after the first-pass record is committed.** It adds: the mechanically selected
cell, the same-accession XBRL facts for the concept including dimensional members, the proposed
gold, and whether the two paths agreed.

Neither view shows an Atlas answer, score, ranking, error list, or the other reviewer's labels.
The first view shows no mechanical value, no XBRL fact value and no proposed gold.

### 5.1.1 Extraction before exposure

The reviewer first records the answer from the filing text alone: the value, the unit, the scope, the concept, the period start and end, and the cell. For a derived question the reviewer records both operands, each with its own concept, period, scope, unit and cell, before any mechanical operand is shown. The first view withholds the mechanical value, the XBRL fact values, the mechanically selected cell, the proposed gold and every other machine-selected hint, including a preselected row or column and the fact that a mechanical answer even exists. Only after the reviewer's own extraction is committed does the second view open. The second pass may then record a reconciliation with a reason code.

This order is fixed. A reviewer who sees 1,234,567, a highlighted row, or a crop centred on the selected cell before reading the table can anchor on it, and an anchored review measures agreement with the machine, not a reading of the filing.

The first-pass record keeps every field separately: `value_first_pass`, `concept_first_pass`, `period_start_first_pass`, `period_end_first_pass`, `scope_first_pass`, `unit_first_pass` and `cell_first_pass`, plus `operands_first_pass` for a derived item, holding the same fields for each operand. The second pass writes `value_final` and its reconciliation in its own fields, and never overwrites a first-pass field. The three-way agreement statistic of section 5.5 is computed from the first-pass fields, so the value and each part of the semantic identity are compared before exposure; preserving only the value would not reconstruct that statistic. The difference between the passes is reported as the **post-exposure revision rate**: a change after exposure is a revision, and anchoring is only one possible cause. Causation is not claimed unless a separate design establishes it.

## 5.2 What the reviewer decides

| Field | Values |
| --- | --- |
| `answerable` | `yes`, `no_structurally_absent`, `no_ambiguous`, `no_conflicting_vintage` |
| `authoritative_cell` | row label + column + scale, or `none` |
| `value` | exact printed amount, or `none` |
| `period_end` | ISO date |
| `scope` | `consolidated`, `segment:<axis>=<member>`, `parent_only` |
| `unit` | `USD`, `USD_per_share`, `shares`, `pure` |
| `reason_code` | `definitional_ambiguity`, `segment_scope`, `restated`, `footnote_label`, `scale_banner`, `absent`, `other:<text>` |
| `confidence` | `high`, `medium`, `low` |

Two reviewers work independently. Disagreements go to a third pass that sees both labels and
reasons, not identities, and records a decision with a reason. An item the adjudicator cannot
decide is **dropped and counted** in the review record, never silently replaced. That drop belongs
to the review packet's own accounting: it does not change the frozen validation population. An
unresolved adjudication cannot reduce the 168-item validation cohort or any of its denominators.
The item stays in every denominator, is scored under the frozen rule, and is reported as
`unresolved` with the affected quantities, so the reader sees how many items rest on an undecided
label.

## 5.3 Recording that a human did it

Each reviewer commits a `reviewer_attestation.json`:

```json
{
  "reviewer_id": "owner",
  "role": "repository owner",
  "human": true,
  "not_a_model": true,
  "statement": "I read each filing cell myself and recorded the figure I read. No model produced or suggested these labels.",
  "items_reviewed": 40,
  "date": "YYYY-MM-DD",
  "commit": "<sha of this file>"
}
```

Commit it under the reviewer's own GitHub account where possible, or with a signed commit.
The adjudication log is append-only. The report states reviewer count, roles, date, agreement
rate and drop count.

## 5.4 The hard rule

**Until that review happens, no asset may be described as independently human-verified.** The
two existing adjudication records are single-author and do not satisfy this. Cohort v1's own
report already says so; this plan keeps that statement in force.

## 5.5 Minimum viable review

Forty items from two frames that are sampled and reported apart, before any Atlas run.

**Scored frame, 24 items.** Drawn from the binding validation cohort: slots that can enter a
denominator, 16 level facts including 4 with a second legitimate row, and 8 ratio or growth
items. The draw uses the same seed rule: order the eligible validation items by
`sha256(seed || cik || slot)` and take the first items of each kind. Agreement on this frame is the label-agreement input to the validation gate
in protocol section 4.1.3.

**The gate statistic is three-way agreement with the proposed reference.** The primary statistic
is the share of **all 24 scored items** on which both reviewers, working independently, agree
with the proposed gold on both the value and the semantic identity: concept, period, scope and
unit, each read from that reviewer's first-pass fields. At the 0.90 floor that is at least 22 of 24. The denominator is always 24: a missing
review, an unfinished review and an undecided adjudication each count as not agreeing and never
leave the denominator. Ordinary inter-reviewer agreement is a separate descriptive statistic, as
are one reviewer against the proposed gold and post-reconciliation agreement against the
proposed gold. Two reviewers can agree perfectly with each other and both disagree with the
proposed gold; that is reliability, not agreement with the reference, and it cannot pass the
gate.

**Diagnostic frame, 16 items, drawn from its own candidate population.** These cases cannot come
from the scored population: absence and zero-denominator cases are outside the six answerable
slots per issuer, and a vintage case needs a recorded disagreement. The frame is therefore drawn
from a separate candidate population, recorded during validation recruitment:

1. **Candidate absence and zero denominator.** Refusal-log entries with code `no_fact` or
   `no_common_year` for a checked slot, and `zero_denominator` entries for S5 or S6. The
   committed refusal vocabulary has no `absent` code, and `no_fact` means that the fact was not
   available through the implemented selection procedure. It does not establish that the
   printed cell is absent. Every such record enters the frame as a **candidate absence
   requiring verification**, never as established absence. Verification needs both searches
   that the mechanical rule requires (part 3, section 3.1, item 6): an exhaustive printed-cell
   search and an exhaustive same-accession fact search. Until both are recorded the candidate
   stays `candidate_absent_unverified` in the packet and in the report, and it never enters a
   scored denominator.
2. **Vintage cases, three conditions kept apart.**
   - *Within-accession conflict*: two distinct values for one concept, period and accession.
   - *Cross-accession disagreement*: distinct compatible values in different accessions.
   - *Vintage difference*: a later verified filing whose value differs from the chosen
     accession. That is evidence of a vintage difference, and not by itself a restatement.

   The committed `vintage` record aggregates the values and the accessions, and it does not say
   which accession supplied which value. A candidate is therefore called a verified
   cross-accession disagreement only when its accession and value evidence is recorded at
   candidate level: one accession and one value per side, each with concept, period, scope and
   unit. Until then it stays `candidate_vintage_unverified`. A within-accession conflict may
   enter the frame as a diagnostic case when it is identified separately, because it needs no
   cross-accession claim.

Each candidate is ranked by `sha256(seed || cik || slot || reason_code)` ascending. The frame
takes the first 8 candidates from category 1 and the first 8 from category 2. If a category
cannot fill its quota, the other category fills the remaining places up to 16, the substitution
is recorded, and the shortfall is reported. A frame of fewer than 16 items is reported as short
and is never completed by acquiring another issuer: the diagnostic frame never adds an issuer, an
item or an acquisition request.

The frames are drawn and reported apart, so a packet weighted toward structural absence can
neither lift nor lower the scored agreement rate. Diagnostic items never enter a denominator and
never enter the gate statistic.

Two reviewers (the owner and one invited finance-literate expert) on all 40, one adjudicator.
This measures agreement and tests the packet. It does not certify accuracy, and the report
says so.
