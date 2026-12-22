# Where valuation inputs come from

Atlas never fills a gap in a company's filings with a figure of its own. A run uses a reported figure, a figure you supply, or one of the standing defaults listed here. Each result says which, in `input_origins`.

## DCF

| Input | Source | If the filings do not give it |
|---|---|---|
| `revenue`, `shares` | Filings | Refused |
| `debt` | Filings (`total_debt`) | Refused until you supply it |
| `operating_margin` | Filings: operating income ÷ revenue | Refused until you supply it |
| `revenue_growth` | Filings: latest annual change, repeated each year | Refused until you supply it |
| `capex_pct_revenue` | Filings: capital expenditure ÷ revenue | Refused until you supply it |
| `cash` | Filings | Refused until you supply it |
| `wacc` 9%, `terminal_growth` 2.5%, `horizon` 5 | Standing default | Always used unless you change it |
| `tax_rate` 21%, `da_pct_revenue` 4%, `nwc_pct_revenue` 2% | Standing default | Always used unless you change it |

A refusal has `status: unsupported_data` from the research service and HTTP 422 from the API. `missing_inputs` names each figure. Supply it with the request, for example `{"operating_margin": 0.15}`, and the result records it as yours.

Atlas does not estimate operating income from other lines. Pre-tax income plus interest includes non-operating items, and revenue less the main cost lines leaves some costs out.

**Growth is limited.** Reported growth outside −20% to +30% is limited to that range, because one rate is repeated for every year. The result lists it in `adjusted_inputs` with the reported figure, and the audit warns about it.

## Banks and insurers

| Input | Default | Origin |
|---|---|---|
| Bank `sustainable_roe` | From filings | `evidence` |
| Bank `cost_of_equity` | 10%, or 11% for capital-markets firms | `atlas_default` |
| Bank `payout_ratio`, `horizon`, `terminal_growth` | 40%, 5 years, 2.5% | `atlas_default` |
| Insurer `cost_of_equity`, `growth`, `payout_ratio`, `terminal_growth` | 9%, 4%, 35%, 2.5% | `atlas_default` |

## Origins

| Value | Meaning | Memo wording |
|---|---|---|
| `evidence` | Reported in, or derived from, stored filings | "Forecast input" |
| `evidence_adjusted` | Reported, then limited by the growth rule | "Forecast input" |
| `caller` | Supplied with the request and different from Atlas's value | "Analyst assumption" |
| `atlas_default` | A standing default that no analyst chose | "Atlas default" |
