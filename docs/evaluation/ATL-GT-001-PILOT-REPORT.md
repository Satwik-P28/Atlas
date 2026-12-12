# ATL-GT-001 pilot cohort report

Status: pipeline proof only. No new data, no spend, no human review, no claim.

## What ran

`docs/evaluation/cohort/cohort_author.py author` read the committed snapshot only:

- 25 `companyfacts` files: 5 full SEC snapshots (`sec`, `sec_googl`, `sec_ibm`, `sec_msft`, `sec_wmt`) and 20 filtered `phase9/sec/*` snapshots;
- 25 `submissions` files, for the issuer name and fiscal year end;
- seed `atl-gt-001-2026-12`.

Five CIKs appear in both snapshot sets (AAPL, GOOGL, IBM, MSFT, WMT). The full snapshot wins. That leaves **20 unique issuers**, not 24. The commit history counts four full snapshots; `fixtures/sec_ibm` is the fifth.

## Result

| Field | Value |
| --- | --- |
| Items | 86 |
| Refusals | 34 |
| Slots attempted | 120 (20 issuers x 6) |
| Issuers with at least one item | 16 |
| Issuers with no item | 4 |
| Class mix | 60 lookup, 12 ratio, 14 change |
| Per slot | S1 16, S2 16, S3 16, S4 12, S5 12, S6 14 |
| Fiscal years covered | 2023, 2024, 2025 |
| Fiscal year-end months | Jan, Jun, Aug, Sep, Nov, Dec |
| Period strata | 15 at `>=2024`, 1 at `2021-2023`, 0 at `<=2020`, 4 with no year |
| Issuers already used by a prior cohort | 11 of 20 |

Class mix follows the six-slot rule: four lookups, one margin, one revenue change. A margin is gross profit divided by revenue, or operating income divided by revenue when gross profit is absent.

Every item carries two or more 10-K accessions that report the same value. A single accession is a refusal.

## Issuers

| CIK | Issuer | Snapshot | FY end month | Chosen FY end | Stratum | Items | Used before |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0000886982 | Goldman Sachs Group | filtered | 12 | - | none | 0 | no |
| 0000315189 | Deere & Co | filtered | 11 | 2024-10-27 | >=2024 | 4 | yes |
| 0000200406 | Johnson & Johnson | filtered | 1 | 2024-12-29 | >=2024 | 5 | no |
| 0000021344 | Coca-Cola Co | filtered | 12 | 2024-12-31 | >=2024 | 6 | yes |
| 0001652044 | Alphabet Inc. | full | 12 | 2023-12-31 | 2021-2023 | 6 | no |
| 0000034088 | Exxon Mobil | filtered | 12 | 2024-12-31 | >=2024 | 4 | no |
| 0000019617 | JPMorgan Chase | filtered | 12 | 2024-12-31 | >=2024 | 4 | yes |
| 0001326801 | Meta Platforms | filtered | 12 | 2024-12-31 | >=2024 | 6 | no |
| 0000093410 | Chevron | filtered | 12 | - | none | 0 | yes |
| 0001045810 | NVIDIA | filtered | 1 | 2025-01-26 | >=2024 | 6 | no |
| 0000078003 | Pfizer | filtered | 12 | 2024-12-31 | >=2024 | 3 | no |
| 0000077476 | PepsiCo | filtered | 12 | 2024-12-28 | >=2024 | 6 | yes |
| 0000104169 | Walmart | full | 1 | - | none | 0 | yes |
| 0000320193 | Apple | full | 9 | 2024-09-28 | >=2024 | 6 | yes |
| 0000731766 | UnitedHealth | filtered | 12 | 2024-12-31 | >=2024 | 6 | no |
| 0000789019 | Microsoft | full | 6 | 2025-06-30 | >=2024 | 6 | yes |
| 0001018724 | Amazon | filtered | 12 | 2024-12-31 | >=2024 | 6 | yes |
| 0000909832 | Costco | filtered | 8 | 2025-08-31 | >=2024 | 6 | no |
| 0000018230 | Caterpillar | filtered | 12 | - | none | 0 | yes |
| 0000051143 | IBM | full | 12 | 2024-12-31 | >=2024 | 6 | yes |

## Determinism

Two authoring runs in separate processes wrote `/tmp/c1.json` and `/tmp/c2.json`. `cmp` reports no difference.

    sha256 = 18e98cd8f681db8606f4cd499235abc180c3ff6468390d9b6677dfcffb9c8a9c

The cohort records the SHA-256 of every input file. A changed snapshot changes the cohort hash. No timestamp, absolute path, locale or dict order reaches the output.

## Deriver check

`verify` re-derived all 86 items from the source facts: 86 checked, **0 disagreements**, exit 0.

**0 of 86 items had a printed cell to compare.** These snapshots carry XBRL only. So the pilot proves that the derived value is stable and re-derivable, not that a printed cell agrees with it. The printed-versus-XBRL check is unexercised here; it is exercised in `mechanical_check` against the answer-semantics fixtures (59 pairs, 0 disagreements).

## What the snapshot cannot do

- 11 of 20 issuers are already in the development or v1 cohort. Running with the exclusion rule (`--exclude-used`) gives **42 items over 8 issuers**. A 168-item validation cohort cannot come from this snapshot alone.
- Periods are concentrated at 2023-2025. No item lands at or before 2020.
- No printed cells, so no second authority.
- Four issuers yield nothing: Goldman Sachs has no revenue tag; Walmart, Chevron and Caterpillar have no single fiscal year where revenue passes the tag and accession checks.

These are limits of the committed data, not defects in the rule. The full refusal record is in `ATL-GT-001-PILOT-REFUSALS.md`.
