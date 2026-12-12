# ATL-GT-001 -- part 5: human review without money

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). The mechanical route leaves a small
residue that needs judgement.

Revision 0.8 answers the GT-M7 review. The label-agreement gate is now one defined three-way
statistic with a fixed denominator. The first pass withholds machine-selected hints as well as the
mechanical value, and the change rate between passes is named the post-exposure revision rate.
The diagnostic frame now has its own candidate population, rank order and substitution rule.
Nothing was acquired or reviewed, no historical record changed, and no item is certified.

## 5.1 The packet

The reviewer sees only:

- item id and question text;
- accession, period end, form, acceptance time;
- the printed page region as text: row label, column headers, scale banner, raw cell (the
  filing body stays local and uncommitted);
- in the second pass only: same-accession XBRL facts for the concept, including dimensional
  members, so a scope choice is visible;
- in the second pass only: the mechanical value and the agreement flag (section 5.1.1).

The reviewer sees no Atlas answer, score, ranking, error list, or the other reviewer's labels.

### 5.1.1 Extraction before exposure

The reviewer first records the value, unit, scope and cell from the filing text alone. The first pass withholds the mechanical value, the XBRL fact values for the scored concept, and every other machine-selected hint, including a preselected row or column and the fact that a mechanical answer even exists. Only after the reviewer's own extraction is committed does the packet show the mechanical value, the XBRL facts, whether the two paths agreed, and any disagreement. The second pass may then record a reconciliation with a reason code.

This order is fixed. A reviewer who sees 1,234,567 or a preselected row before reading the table can anchor on it, and an anchored review measures agreement with the machine, not a reading of the filing.

The record has two fields: `value_first_pass`, written before the mechanical value is shown, and `value_final`, written after it. Both are kept. The agreement rate in the report is computed on `value_first_pass`. The difference between the fields is reported as the **post-exposure revision rate**: a change after exposure is a revision, and anchoring is only one possible cause. Causation is not claimed unless a separate design establishes it.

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
unit. At the 0.90 floor that is at least 22 of 24. The denominator is always 24: a missing
review, an unfinished review and an undecided adjudication each count as not agreeing and never
leave the denominator. Ordinary inter-reviewer agreement is a separate descriptive statistic, as
are one reviewer against the proposed gold and post-reconciliation agreement against the
proposed gold. Two reviewers can agree perfectly with each other and both disagree with the
proposed gold; that is reliability, not agreement with the reference, and it cannot pass the
gate.

**Diagnostic frame, 16 items, drawn from its own candidate population.** These cases cannot come
from the scored population: structural absence and zero-denominator cases are outside the six
answerable slots per issuer, and a vintage case needs a recorded disagreement. The frame is
therefore drawn from a separate candidate population, recorded during validation recruitment:

1. **Structural absence and zero denominator.** Refusal-log entries with code `absent` or
   `no_fact` for a checked slot, and `zero_denominator` entries for S5 or S6.
2. **Vintage disagreement.** Items whose `vintage` record holds two distinct same-accession
   values, and cases where a later verified vintage disagrees with the chosen accession.

Each candidate is ranked by `sha256(seed || cik || slot || reason_code)` ascending. The frame
takes the first 8 absence or zero-denominator candidates and the first 8 vintage candidates. If
a category cannot fill its quota, the other category fills the remaining places up to 16, the
substitution is recorded, and the shortfall is reported. A frame of fewer than 16 items is
reported as short and is never completed by acquiring another issuer: the diagnostic frame never
adds an issuer, an item or an acquisition request.

The frames are drawn and reported apart, so a packet weighted toward structural absence can
neither lift nor lower the scored agreement rate. Diagnostic items never enter a denominator and
never enter the gate statistic.

Two reviewers (the owner and one invited finance-literate expert) on all 40, one adjudicator.
This measures agreement and tests the packet. It does not certify accuracy, and the report
says so.
