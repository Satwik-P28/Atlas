# ATL-GT-001 pilot refusals, revision 0.2

32 refusals from 120 attempted slots. Every refusal is recorded with a code and a detail, never repaired.

Codes: `no_common_year` (no single fiscal year where revenue, net income and assets all pass in one frozen accession; the detail lists each candidate year and the failure it hit), `no_gross_profit_or_operating_income` (neither tag has a fact in that accession), `tag_ambiguity` (two revenue concepts carry different values), `no_fact`, `conflicting_values`, `non_annual_duration`, `instant_duration_mismatch`, `prior_period_gap`, `zero_denominator`, `negative_denominator`, `non_usd`, `non_integral_value`, `used_issuer`.

| CIK | Issuer | Slots | Reason | Detail |
| --- | --- | --- | --- | --- |
| 0000018230 | Caterpillar | S1-S6 | no_common_year | every candidate year fails at net income in the chosen accession (2025-12-31:no_fact ... 2020-12-31:no_fact) |
| 0000886982 | Goldman Sachs | S1-S6 | no_common_year | no revenue concept in any candidate accession (2025-12-31:no_fact ... 2020-12-31:no_fact) |
| 0000093410 | Chevron | S1-S6 | no_common_year | two revenue concepts disagree in every year (2025-12-31:tag_ambiguity ... 2021-12-31:tag_ambiguity) |
| 0000104169 | Walmart | S1-S6 | no_common_year | two revenue concepts disagree in every year (2026-01-31:tag_ambiguity ... 2022-01-31:tag_ambiguity) |
| 0000019617 | JPMorgan Chase | S4, S5 | no_gross_profit_or_operating_income | 2025-12-31 |
| 0000034088 | Exxon Mobil | S4, S5 | no_gross_profit_or_operating_income | 2025-12-31 |
| 0000078003 | Pfizer | S4, S5 | no_gross_profit_or_operating_income | 2025-12-31 |
| 0000315189 | Deere | S4, S5 | no_gross_profit_or_operating_income | 2025-11-02 |

Total: 4 x 6 = 24 `no_common_year`, 4 x 2 = 8 `no_gross_profit_or_operating_income`.

## Why these are refusals, not gaps

- Caterpillar's chosen 10-K accession carries revenue and assets but not net income for the year. The rule needs all three in one filing; it does not borrow net income from another accession.
- Goldman Sachs reports no `Revenues`, `RevenueFromContractWithCustomer...` or `SalesRevenueNet` in the snapshot. A different concept is not substituted.
- Chevron and Walmart each carry two revenue concepts with different values, for example total revenues against revenue from contracts with customers. Both are defensible answers to "revenue", so the rule refuses rather than picking one and calling it gold.
- JPMorgan, Exxon, Pfizer and Deere report neither gross profit nor operating income for the chosen year in that accession. The margin slot has no operands, so S4 and S5 are refused together.

Each refusal leaves a visible hole in the cohort. That is the intended behaviour: a refusal with a reason is safer than a repaired value.
