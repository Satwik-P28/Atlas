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
- the mechanical value, if derived, and whether the two paths agreed.

The reviewer sees no Atlas answer, score, ranking, error list, or the other reviewer's labels.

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

Forty items drawn by the same seed rule from validation, before any Atlas run:

- 16 level facts, including 4 with a second legitimate row;
- 8 ratio or growth items, including 1 zero denominator;
- 8 restatement or vintage items;
- 8 structural-absence items.

Two reviewers (the owner and one invited finance-literate expert) on all 40, one adjudicator.
This measures agreement and tests the packet. It does not certify accuracy, and the report
says so.
