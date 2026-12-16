# Financial mapping audit (Phase 11.3, Stage 5)

Atlas maps 33 canonical concepts to **62 declared us-gaap elements**, each with one of five classes.
The audit question is not "how many mappings are there" but **which of them may be substituted for
one another, and which must never be**. This document records the high-risk families, the families
Atlas refuses to map, and the period-migration behaviour that makes the difference observable.

Code: `src/atlas/core/equivalence.py`. Tests: `tests/test_equivalence_families.py` (8) plus the
registry-completeness test that fails the build when a registry tag has no declared class.

## The five classes

| Class | Meaning | Substitutable? |
| --- | --- | --- |
| `exact` | the element's own definition is the canonical quantity | yes |
| `conditional` | equivalent under a stated condition, which travels with the value | only with the condition |
| `issuer_specific` | a filer extension; comparable inside one issuer's history only | never across issuers |
| `different` | a related measure that is *not* the canonical quantity | never silently |
| `unresolved` | undeclared us-gaap element or no mapping at all | never |

`assess_tag` decides by namespace as well as name: an element in a filer's own namespace is
`issuer_specific`, an unknown us-gaap element is `unresolved`. Neither is guessed.

## High-risk families, as classified

| Family | Element | Class | Why it matters |
| --- | --- | --- | --- |
| Revenue | `RevenueFromContractWithCustomerExcludingAssessedTax` | exact | the ASC 606 measure |
| | `RevenueFromContractWithCustomerIncludingAssessedTax` | conditional | gross of assessed taxes; larger |
| | `Revenues` | conditional | a total that may include revenue outside the contract line |
| | `SalesRevenueNet` | **different** | pre-606 net sales, kept by filers for continuity |
| | `SalesRevenueGoodsNet` | **different** | goods only |
| Net income | `NetIncomeLoss` | exact | attributable to the parent |
| | `ProfitLoss` | **different** | includes non-controlling interests |
| | `NetIncomeLossAvailableToCommonStockholdersBasic` | exact (own concept) | after preferred dividends |
| Operating income | `OperatingIncomeLoss` | exact | the only element accepted |
| | `IncomeLossFromContinuingOperationsBeforeIncomeTaxes…` | not mapped | includes non-operating items |
| Debt | `LongTermDebtNoncurrent` | exact | non-current only (`long_term_debt`) |
| | `LongTermDebt` | **different** | total long-term incl. current maturities (`long_term_debt_total`) |
| | `LongTermDebtCurrent` | exact (own concept) | the current portion (`long_term_debt_current`), already in `LongTermDebt` |
| | `OtherShortTermBorrowings`, `ShortTermBorrowings` | conditional | overlap with commercial paper varies (`short_term_borrowings`, `other_short_term_borrowings`) |
| | `CommercialPaper` | **different** | a funding instrument, not the debt total (`commercial_paper`) |
| | `DebtLongtermAndShorttermCombinedAmount` | conditional | direct aggregate accepted only when declared scope matches gross borrowings excluding leases |
| | `*And*LeaseObligations`, `FinanceLeaseLiability`, `CapitalLeaseObligations`, `OperatingLeaseLiability` | **different** | lease liabilities excluded from total-debt scope and preserved as excluded evidence |
| Cash | `CashAndCashEquivalentsAtCarryingValue` | exact | unrestricted cash and equivalents |
| | `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents` | **different** | bundles restricted cash |
| Equity | `StockholdersEquity` | exact | attributable to the parent |
| | `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` | **different** | total equity, not parent equity |
| Capex | `PaymentsToAcquirePropertyPlantAndEquipment` | exact | PP&E additions |
| | `PaymentsToAcquireProductiveAssets` | conditional | broader asset base |
| | `PaymentsForCapitalImprovements` | conditional | the usual REIT presentation |
| Operating cash flow | `NetCashProvidedByUsedInOperatingActivities` | exact | total |
| | `…ContinuingOperations` | **different** | excludes discontinued operations |
| Free cash flow | *derived* | — | OCF − capex, never a filer's own "FCF" element |

The pattern is deliberate: the element that contains *more* than the canonical quantity (taxes,
current maturities, restricted balances, non-controlling interests) is `different`, never `exact`.
Each such mapping is pinned by a test that fails if the class is ever tightened to `exact`.

## Families Atlas does not map

Silence is not a classification, so they are declared in `UNSUPPORTED_FAMILIES` with a reason:

| Family | Reason (abbreviated) |
| --- | --- |
| `noncontrolling_interest` | `MinorityInterest` is a balance-sheet claim between liabilities and parent equity; folding it into either changes the quantity |
| `total_debt` | no single canonical XBRL aggregate; resolved only by `atlas.core.debt` with explicit coverage, overlap, missing-zero and lease-liability policies |
| `restricted_cash` | the combined element mixes restricted and unrestricted balances; a restricted-only balance has no canonical concept |
| `reit_ffo` | FFO is a NAREIT non-GAAP measure assembled by the filer; Atlas will not derive one silently from net income plus D&A |
| `bank_net_interest_income` | industry elements (`InterestIncomeExpenseNet`, `InterestAndDividendIncomeOperating`) have no analogue in the industrial set |
| `insurance_premiums_and_claims` | premiums, losses and acquisition costs are insurance-specific; not mapped to industrial revenue or expense |
| `segment_revenue` | dimensional members stay in the context; a segment total is never substituted for consolidated revenue |

Banks, insurers and REITs are therefore **partially supported by design**: their industrial lines
(revenue where tagged, assets, equity) map, their industry lines are explicitly unsupported. A
valuation that needs FFO or net interest income must say so rather than receive a proxy.

## Tag migration across periods

Filers move between elements — most visibly at ASC 606 adoption, where `SalesRevenueNet` gives way to
the contract-with-customer elements. Atlas handles this without changing the economic definition:

- every fact keeps its own `source_concept` beside the canonical concept, so the element used for a
  period is always visible;
- `different` elements are never substituted silently, so a series stops rather than mixing a pre-606
  net-sales figure with a post-606 contract revenue figure;
- a gap is reported as a gap (the coverage experiments show these as "no reported value"), not
  filled by a nearby tag.

What this does **not** do: decide that a pre-606 and a post-606 figure are comparable. That is an
analyst's judgement and is left out of the data layer on purpose.

## Role of Arelle

Arelle is used as an independent **technical** reference: it parses the document, resolves contexts
and evaluates calculation linkbases (`XBRL_CONFORMANCE_REPORT.md`). It is not used to decide
equivalence — a taxonomy's definition and an issuer's usage are different questions, and no
reference implementation answers whether two filers mean the same thing by similarly named elements.

Calculation-linkbase checks remain `not_applicable` for filings that omit the linkbase, and the DQC
rule set is still `not_run`. Neither is claimed as coverage.

## Limits

- 62 tags over 33 concepts covers the income statement, balance sheet and cash-flow headline lines.
  It does not cover the notes, pensions, leases, tax detail or per-share dilution mechanics.
- Conditions are prose, not machine-checked predicates; a caller must read them.
- Segment and dimensional facts are preserved but not mapped: a per-segment series requires the
  caller to select the member explicitly.
