# ATL-GT-001 -- part 5: human review without money

Part of [the plan](ATL-GT-001-EVALUATION-DATA-PLAN.md). The mechanical route leaves a small
residue that needs judgement.

## 5.1 The packet

The reviewer sees only:

- item id and question text;
- accession, period end, form, acceptance time;
- the printed page region as text: row label, column headers, scale banner, raw cell (the
  filing body stays local and uncommitted);
- same-accession XBRL facts for the concept, including dimensional members, so a scope
  choice is visible;
- the mechanical value and the agreement flag, in the second pass only (section 5.1.1).

The reviewer sees no Atlas answer, score, ranking, error list, or the other reviewer's labels.

### 5.1.1 Extraction before exposure

The reviewer first records the value, unit, scope and cell from the filing text alone. The mechanical value is withheld in that pass. Only after the reviewer's own extraction is committed does the packet show the mechanical value, whether the two paths agreed, and any disagreement. The second pass may then record a reconciliation with a reason code.

This order is fixed. A reviewer who sees 1,234,567 before reading the table can anchor on it, and an anchored review measures agreement with the machine, not a reading of the filing.

The record has two fields: `value_first_pass`, written before the mechanical value is shown, and `value_final`, written after it. Both are kept. The agreement rate in the report is computed on `value_first_pass`. The difference between the fields is reported as the anchoring rate.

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
decide is **dropped and counted**, never silently replaced.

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

Forty items drawn by the same seed rule from validation, before any Atlas run, in two frames
that are sampled and reported apart.

**Scored frame, 24 items.** Slots that can enter a denominator: 16 level facts, including 4
with a second legitimate row, and 8 ratio or growth items. Agreement on this frame is the
label-agreement input to the validation gate in protocol section 4.1.3.

**Diagnostic frame, 16 items.** Cases that test the packet rather than the scored population:
8 restatement or vintage items and 8 structural-absence items. A zero-denominator ratio item
is a diagnostic case; when validation holds one it is drawn inside this frame and the
substitution is recorded.

The frames are drawn and reported apart, so a packet weighted toward structural absence can
neither lift nor lower the scored agreement rate. Diagnostic items never enter a denominator.

Two reviewers (the owner and one invited finance-literate expert) on all 40, one adjudicator.
This measures agreement and tests the packet. It does not certify accuracy, and the report
says so.
