# ATL-GT-001 pilot refusals

Every slot the authoring rule refused, with the reason. 34 refusals from 120 attempted slots. Refusals are recorded, never repaired.

Reason codes:

- `no_common_year` -- no fiscal year where revenue, net income and total assets all pass the check. The detail names the latest candidate and the failure it hit.
- `no_gross_profit_or_operating_income` -- neither tag has a two-accession fact for the chosen year, so S4 and S5 are refused together.
- `multi_authority_disagreement` -- two 10-K accessions report different values for the same tag and period end. This is a restatement conflict; the rule will not pick one.
- `no_fact`, `single_authority`, `tag_ambiguity`, `prior_period_unavailable`, `zero_denominator`, `used_issuer`, `gold_inconsistent` -- defined in `cohort/cohort_rules.py`.

| CIK | Slot | Reason | Detail |
| --- | --- | --- | --- |
| 0000018230 | S1 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000018230 | S2 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000018230 | S3 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000018230 | S4 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000018230 | S5 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000018230 | S6 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000019617 | S4 | no_gross_profit_or_operating_income | 2024-12-31 |
| 0000019617 | S5 | no_gross_profit_or_operating_income | 2024-12-31 |
| 0000034088 | S4 | no_gross_profit_or_operating_income | 2024-12-31 |
| 0000034088 | S5 | no_gross_profit_or_operating_income | 2024-12-31 |
| 0000078003 | S4 | no_gross_profit_or_operating_income | 2024-12-31 |
| 0000078003 | S5 | no_gross_profit_or_operating_income | 2024-12-31 |
| 0000078003 | S6 | multi_authority_disagreement | RevenueFromContract... 2023-12-31, values 58,496,000,000 and 59,553,000,000 |
| 0000093410 | S1 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000093410 | S2 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000093410 | S3 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000093410 | S4 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000093410 | S5 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000093410 | S6 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000104169 | S1 | no_common_year | latest candidate 2026-01-31 no_fact: revenue 2026-01-31 |
| 0000104169 | S2 | no_common_year | latest candidate 2026-01-31 no_fact: revenue 2026-01-31 |
| 0000104169 | S3 | no_common_year | latest candidate 2026-01-31 no_fact: revenue 2026-01-31 |
| 0000104169 | S4 | no_common_year | latest candidate 2026-01-31 no_fact: revenue 2026-01-31 |
| 0000104169 | S5 | no_common_year | latest candidate 2026-01-31 no_fact: revenue 2026-01-31 |
| 0000104169 | S6 | no_common_year | latest candidate 2026-01-31 no_fact: revenue 2026-01-31 |
| 0000200406 | S6 | multi_authority_disagreement | RevenueFromContract... 2023-12-31, values 21,395,000,000 and 85,159,000,000 |
| 0000315189 | S4 | no_gross_profit_or_operating_income | 2024-10-27 |
| 0000315189 | S5 | no_gross_profit_or_operating_income | 2024-10-27 |
| 0000886982 | S1 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000886982 | S2 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000886982 | S3 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000886982 | S4 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000886982 | S5 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |
| 0000886982 | S6 | no_common_year | latest candidate 2025-12-31 no_fact: revenue 2025-12-31 |

## Reading the two restatement conflicts

- Pfizer's 2023 revenue appears in two accessions as 58,496,000,000 and 59,553,000,000, a gap of about 1.06 billion. The rule does not decide which accession is right, so the prior-period operand is refused and S6 is lost.
- Johnson & Johnson's 2023 revenue appears as 21,395,000,000 and 85,159,000,000. That gap is close to a factor of four, so it may be a period-length or segment fact filed under the same tag, not a restatement. The snapshot alone cannot tell the two apart, so the rule refuses.

Both cases show why the rule requires two agreeing accessions before an item exists.
