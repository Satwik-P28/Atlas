# Canonical concepts and mapping policy

Atlas maps XBRL to a **closed registry** of 32 canonical concepts. Mapping is exact and
auditable; nothing is inferred from name similarity.

For definitions of the evidence-level terms used throughout these docs (accession,
fiscal period, statement scope, currency, scale, restatement, certificate verification),
see [`GLOSSARY.md`](GLOSSARY.md).

## 1. Policy

1. Each concept lists acceptable source elements **in priority order**. The first element
   the issuer actually reports wins.
2. Resolution is per issuer across the whole `companyfacts` payload, so one issuer always
   maps a concept to one element (consistency across periods).
3. The original element is stored on every record (`taxonomy` + `source_concept`) and
   shown by the CLI and provenance report.
4. A unit of the wrong **kind** is rejected and counted. A different **currency** is a
   separate fact; currencies are never converted or combined.
5. Elements outside the registry are counted and listed (`unmapped_tags`). Apple's
   payload has 505 elements; 31 are mapped, 474 reported as unmapped.
6. Issuer overrides exist but must name an element the issuer reports, otherwise the
   concept is treated as missing — no silent fallback to a different definition.

## 2. Coverage against Apple Inc. (CIK 0000320193)

Measured from the archived `companyfacts` payload (`fixtures/sec/`):

| Metric | Value |
|---|---|
| XBRL elements available | 505 |
| Elements mapped | 31 |
| Canonical concepts populated | **31 of 32** |
| Observations ingested as evidence | 5,737 |
| Availability `exact` (acceptance timestamp) | 3,740 |
| Availability `date` (filed date, end-of-day UTC) | 1,997 |
| Availability `unknown` | 0 |

Unpopulated: `net_income_common` (`NetIncomeLossAvailableToCommonStockholdersBasic`).
Apple reports `NetIncomeLoss`, which maps to `net_income`; Atlas does not substitute it.

## 3. Registry

### Income statement

| Concept | Unit | Period | Source elements (priority order) |
|---|---|---|---|
| `revenue` | monetary | duration | `RevenueFromContractWithCustomerExcludingAssessedTax`, `…IncludingAssessedTax`, `Revenues`, `SalesRevenueNet`, `SalesRevenueGoodsNet` |
| `cost_of_revenue` | monetary | duration | `CostOfRevenue`, `CostOfGoodsAndServicesSold`, `CostOfGoodsSold`, `CostOfServices` |
| `gross_profit` | monetary | duration | `GrossProfit` |
| `operating_expenses` | monetary | duration | `OperatingExpenses` |
| `research_and_development` | monetary | duration | `ResearchAndDevelopmentExpense` |
| `selling_general_administrative` | monetary | duration | `SellingGeneralAndAdministrativeExpense` |
| `operating_income` | monetary | duration | `OperatingIncomeLoss` |
| `pretax_income` | monetary | duration | `IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`, `…MinorityInterestAndIncomeLossFromEquityMethodInvestments` |
| `income_tax_expense` | monetary | duration | `IncomeTaxExpenseBenefit` |
| `net_income` | monetary | duration | `NetIncomeLoss`, `ProfitLoss` |
| `net_income_common` | monetary | duration | `NetIncomeLossAvailableToCommonStockholdersBasic` |
| `eps_basic` | per-share | duration | `EarningsPerShareBasic` |
| `eps_diluted` | per-share | duration | `EarningsPerShareDiluted` |
| `weighted_average_shares_diluted` | shares | duration | `WeightedAverageNumberOfDilutedSharesOutstanding` |
| `interest_expense` | monetary | duration | `InterestExpenseNonoperating`, `InterestExpense` |

### Balance sheet

| Concept | Unit | Period | Source elements |
|---|---|---|---|
| `assets` | monetary | instant | `Assets` |
| `liabilities` | monetary | instant | `Liabilities` |
| `equity` | monetary | instant | `StockholdersEquity`, `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` |
| `preferred_stock` | monetary | instant | `PreferredStockValue`, `PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount` |
| `cash_and_equivalents` | monetary | instant | `CashAndCashEquivalentsAtCarryingValue`, `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents` |
| `short_term_investments` | monetary | instant | `ShortTermInvestments`, `MarketableSecuritiesCurrent`, `AvailableForSaleSecuritiesDebtSecuritiesCurrent` |
| `receivables` | monetary | instant | `AccountsReceivableNetCurrent`, `ReceivablesNetCurrent` |
| `inventory` | monetary | instant | `InventoryNet` |
| `long_term_debt` | monetary | instant | `LongTermDebtNoncurrent`, `LongTermDebt` |
| `short_term_debt` | monetary | instant | `LongTermDebtCurrent`, `OtherShortTermBorrowings`, `ShortTermBorrowings`, `CommercialPaper` |
| `reported_total_debt` | monetary | instant | `DebtLongtermAndShorttermCombinedAmount` (valid as a total only with filing/period support) |
| `shares_outstanding` | shares | instant | `dei:EntityCommonStockSharesOutstanding` |

### Cash flow statement

| Concept | Unit | Period | Source elements |
|---|---|---|---|
| `operating_cash_flow` | monetary | duration | `NetCashProvidedByUsedInOperatingActivities`, `…ContinuingOperations` |
| `investing_cash_flow` | monetary | duration | `NetCashProvidedByUsedInInvestingActivities`, `…ContinuingOperations` |
| `financing_cash_flow` | monetary | duration | `NetCashProvidedByUsedInFinancingActivities`, `…ContinuingOperations` |
| `capex` | monetary | duration | `PaymentsToAcquirePropertyPlantAndEquipment`, `PaymentsToAcquireProductiveAssets`, `PaymentsForCapitalImprovements` |
| `depreciation_amortization` | monetary | duration | `DepreciationDepletionAndAmortization`, `DepreciationAmortizationAndAccretionNet`, `Depreciation` |
| `dividends_paid` | monetary | duration | `PaymentsOfDividends`, `PaymentsOfDividendsCommonStock` |
| `share_repurchases` | monetary | duration | `PaymentsForRepurchaseOfCommonStock` |

## 4. Sign conventions

| Policy | Concepts | Meaning |
|---|---|---|
| `as_reported` | all except below | value used unchanged |
| `magnitude_outflow` | `capex`, `dividends_paid`, `share_repurchases` | concept is a **positive outflow magnitude**; XBRL `Payments*` elements are positive, so no arithmetic is applied. A negative source value is preserved and flagged `suspect` rather than flipped silently. |

## 5. Derivations

| Concept | Rule id | Inputs | Definition |
|---|---|---|---|
| `gross_profit` | `atlas.derived.gross_profit.v1` | `revenue`, `cost_of_revenue` | `revenue − cost_of_revenue`, same unit and period only |
| `derived_total_debt` | `atlas.derived.total_debt.v2` | supported disjoint debt addends | sum of a complete supported set at the same instant and unit; included subsets are excluded and missing components are never zero |
| `total_debt` | `atlas.derived.total_debt.v2` | `reported_total_debt`, `derived_total_debt` | resolved value with `basis` `reported`, `derived`, or `null`; conflicting bases are missing `conflicting` |
| `free_cash_flow` | `atlas.derived.free_cash_flow.v1` | `operating_cash_flow`, `capex` | `operating_cash_flow − capex` (simple definition, not universal) |

Derived values carry `derivation_kind = derived_calculation`, the rule id, and the input
`evidence_id`s. They sit at basis tier 2, so an observed value for the same concept and
period always outranks them.

### Debt support and typed missing values (ATL-WO-1)

Debt tags overlap differently by filer, so Atlas does not infer inclusion, disjointness,
or total-debt status from a tag name, its label, or a global tag table. A debt candidate
is classified for a specific taxonomy element, filing accession (or fixture document),
and reporting period using support attached to that filing/period:

- `reported_total` — the amount is presented as total debt.
- `inclusive_of` — the amount includes named component tags; included subsets are not
  added again to a derived total.
- `disjoint_from` — the amount excludes named component tags and may be added only in
  the complete supported set.
- `inapplicable` — the component or derivation class does not apply; it is **not** zero.
- `unknown` — no support decides inclusion/disjointness; adding candidates is
  `ambiguous`.

The production metrics API exposes typed results for `long_term_debt`,
`short_term_debt`, `reported_total_debt`, `derived_total_debt`, `total_debt`, `ev`, and
`ev_revenue`. Each result carries `status` (`reported`, `derived`, or `missing`), `value`,
`unit`, `reason_code` (`null` when present), `evidence_ids`, `inputs`, and `support`.
A present zero is a real value (`status` reported/derived, `value` 0, real unit, evidence).
A missing result has `value: null`, `unit: null`, a reason code from `unavailable`,
`inapplicable`, `incomplete`, `ambiguous`, `conflicting`, or `unit_mismatch`, and
`missing_inputs` entries of `{key, reason_code}`. EV and EV/revenue consume only a valid
resolved `total_debt`; when it is missing they are missing and preserve the blocking
total-debt reason. Valuation defaults return `debt: null` with typed missing metadata and
the DCF requires an explicit caller `debt` assumption before using the debt bridge.

The materialized-metric model version is `atlas.materialized_metrics.v4`, so snapshots
from earlier model versions are not served.

> Note: the derivation functions are defined and their rules are recorded, but the
> Phase 1 SEC pipeline does **not** automatically synthesise derived facts; a derived
> record is created explicitly (see the provenance test and the API). Automatic
> derivation belongs to the Phase 2 model layer, where dependency tracking is owned.

## 6. Derived metric units and refusal contract

Every terminal derived metric (`gross_margin`, `operating_margin`, `net_margin`,
`liabilities_to_assets`, `roe`, `free_cash_flow`, `revenue_growth`, `market_cap`, `pe`,
`ps`, `earnings_yield`, `fcf_yield`, `book_to_market`, `ev_revenue`, and the shared
unit guard on `total_debt`/`ev`) is computed only from compatible inputs:

* **No conversion and no rescaling.** Currencies are never converted, and a scale
  suffix never changes a value. `USD` and `USD thousands` are different declared units.
* **Scale comparison rule.** Normalize by trimming, collapsing whitespace, stripping one
  leading `$`, and lowercasing. Split at the first space into a 3-letter currency token
  and an optional suffix from the canonical table: `thousand`, `thousands`, `000` (10^3);
  `million`, `millions`, `mm` (10^6); `billion`, `billions`, `bn` (10^9); `trillion`,
  `trillions` (10^12). Equal currency and scale are required; any other suffix is an
  unknown unit (`000s` is accepted only at a footnote-text boundary, not in general
  unit parsing). Canonical output is singular: `USD`, `USD thousand`, `USD million`,
  `USD billion`, or `USD trillion`; source facts keep their reported text.
* **Typed missing results.** Each derived entry has `status` (`derived` or `missing`),
  `value` (`null` when missing), `unit` (`null` when missing), `reason_code`,
  `mismatch_kind` (only for `unit_mismatch`), `missing_inputs`, `mismatch_inputs`,
  `inputs`, `evidence_ids`, and the existing formula/label/period/price fields.
* **Reason precedence.** `conflicting` > `ambiguous` > `unit_mismatch` > `incomplete` >
  `inapplicable` > `unavailable`. For `unit_mismatch`, `mismatch_kind` priority is
  `unknown_unit` > `dimension` > `currency` > `scale`.
* **No zero default.** A missing or mismatched input is never turned into zero, one, or
  an empty list. A reported zero stays valid; a zero denominator is `inapplicable`
  (and `pe`/`ps` require a positive denominator).
* **Ambiguous source facts.** Multiple incompatible facts for one required source
  concept and period become a typed `ambiguous` source result with sorted `candidates`;
  dependents refuse with `ambiguous` instead of picking by sort order.
* **Downstream propagation.** Downstream derived metrics consume the typed result, not
  raw values, and inherit the highest-precedence reason and `mismatch_kind`.
* **Output currency.** `market_cap` and additive monetary metrics use the selected
  input/price currency; `liabilities_to_assets` is `fraction` in both the read model
  and the screener catalog.

## 7. Known semantic caveats (recorded on the concept, surfaced in provenance)

* **Revenue** — gross vs net presentation differs by issuer; four ASC 606 / legacy
  elements are accepted in priority order and the chosen element is always reported.
* **Net income** — `NetIncomeLoss` is attributable to the parent; `ProfitLoss` includes
  non-controlling interests. Not interchangeable.
* **Equity** — the primary element excludes non-controlling interests; the fallback
  includes them. `assets = liabilities + equity` holds only for the matching variant.
* **Cash** — the fallback element includes restricted cash.
* **Debt** — the least comparable balance-sheet concept. `LongTermDebtNoncurrent`
  excludes current maturities; `LongTermDebt` may include current maturities or be a
  total only when filing/period support establishes that treatment. Short-term components
  are heterogeneous (`LongTermDebtCurrent`, `OtherShortTermBorrowings`, `CommercialPaper`)
  and may overlap; unsupported overlap or inclusion is missing `ambiguous`.
* **Shares outstanding** — `dei:` cover-page figure dated at the filing date, not a
  balance-sheet share count.

These are why every normalised value carries its source element: a researcher can see
which definition produced the number.
