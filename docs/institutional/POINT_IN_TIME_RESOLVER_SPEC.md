# Point-in-time filing resolution (Phase 11.6, Priority 1)

`src/atlas/finance/filings.py` is the application component that replaces the Phase 11.3
selector. The old selector accepted a filing when **either** its period of report or its
filing date fell in the requested calendar year, then kept the earliest. For
`AMAZON_2017_10K` that returned the 10-K filed in 2017, which reports fiscal 2016, and the
question was then answered — or refused — against a document that does not cover it.
Phase 11.5 corrected this in an experiment; this phase moves the correction into the
application, with typed policies and tests.

## Five times, kept separate

| Quantity | Example | Used for |
| --- | --- | --- |
| Fiscal reporting period | fiscal 2018 | which period the question asks about |
| Calendar period end | 2018-12-31, or 2019-01-31 for a January year-end | matching against the label |
| Filing submission time | `filingDate` 2019-02-07 | the day-precision availability date |
| Public availability | `acceptanceDateTime` 2019-02-07T16:02:11 | exact-precision availability, when SEC supplies it |
| Atlas acquisition time | `acquired_at` | provenance only; never evidence of availability |

The resolver never uses the acquisition time to decide visibility and never treats a
*filing date* as the period the filing reports.

## Canonical identity

`FilingRef` carries CIK, accession, form and base form, period of report, filing date,
acceptance timestamp, primary document, document digest, acquisition time, amendment
target, XBRL flags and the filer's own `fy`/`fp` labels when available. `from_row` accepts
SEC submissions rows, stored-filing rows and Company Facts rows, so one type crosses the
ingestion boundary.

## Policy is explicit

| Policy | Question it answers | Behaviour |
| --- | --- | --- |
| `as_reported` | what the company originally filed | original (non-amendment) filing; **refuses** when only amendments are present |
| `latest_known` | what is true now | most recent filing for the period, including an amendment |
| `as_of(cutoff)` | what was knowable on a date | `latest_known` restricted to filings public by the cutoff; refuses when nothing was public |

An amendment is tied to the period it reports. `amendment_target()` matches on base form and
period of report, so a 10-K/A for fiscal 2021 can never supersede fiscal 2022 merely by
being newer. The Phase 11.3 code had no amendment handling at all.

Calling `as_of` without a cutoff, or naming an unknown policy, raises instead of defaulting.

## Fiscal-year labels are a convention, not a fact

Two readings exist and they disagree on real filings:

- **Period-of-report year** — the calendar year the period closes in. This is what the
  FinanceBench document labels use, and what Phase 11.5's corrected rule applied.
- **Declared fiscal year** — the filer's own `fy` label, which can be the year before.

Evidence from the 150 cases (see the generated table below): with the benchmark's
period-of-report convention the resolver reproduces the benchmark accession in **144 of
150** cases; with the filer's declared label it agrees on **131**. Johnson & Johnson is the
clearest case: its fiscal 2022 closes 2023-01-01, so the benchmark's "FY2023" document is
the filing the filer labels 2022. Both readings are defensible; the resolver requires the
caller to choose (`label_source="period_end"` or `"declared"`) and records the choice in the
result.

<!-- generated:resolver -->
| Outcome | Cases |
| --- | ---: |
| Resolved to the benchmark accession | 144 |
| Resolved to a different filing | 0 |
| Typed ambiguity (refused) | 2 |
| No archive | 4 |
| **considered** | **150** |

| Label convention | Agreement with the benchmark |
| --- | ---: |
| Period-of-report year (benchmark convention) | 144 |
| Filer's declared fiscal-year label | 131 |
<!-- /generated:resolver -->

## Two annual periods in one label

A January year-end can put two annual closes in one calendar year (2023-01-01 and
2023-12-31), and a changed year-end does the same. The default is a typed
`ambiguous / multiple_periods` refusal, because picking either silently would be a guess. A
caller that knows its convention states it: `ambiguous_tie_break="earliest"`,
`"latest"` or `"declared"`. The like-for-like benchmark run states `earliest`, which is the
benchmark's own convention.

## Company Facts is not a filing index

A Company Facts payload repeats prior-period values inside later filings. Amazon's FY2024
10-K carries the FY2023 balance sheet, so a naive "the period is the latest date in the
accession" rule dates the report months after it closes — for 3M, the FY2018 10-K contains
a 2019-01-31 date and was nearly dated a year late. `filings_from_company_facts` instead
groups by accession and takes the end of the longest annual duration (300–400 days) as the
filing's own period, keeping the filer's `fy`/`fp` labels when the payload supplies them.

## Availability precision

`acceptanceDateTime` is used when present, otherwise `filingDate`. Both are US/Eastern
wall-clock values without an offset, so the resolver compares **dates**, not instants: a
filing accepted at 16:02 is treated as available for the whole of its filing date, never
earlier. That is conservative in the direction of not leaking future information, and
`conservative_cutoff()` documents the choice. `check_no_future()` returns the filings that
violate a cutoff, for leakage tests.

## What is tested

`tests/test_filing_identity.py` (24 tests) covers: the Amazon FY2017 regression; Walmart's
January year-end with declared labels; Microsoft's June year-end; the prior-year convention
when no label is declared; unavailable rather than guessed; `as_reported` versus
`latest_known` versus `as_of` around an amendment; an amendment of another period; an
amendments-only archive; acceptance-timestamp binding; two distinct periods refused and
resolved only under an explicit tie-break; duplicate rows for one accession;
Company Facts grouping with comparatives; unknown policy and missing cutoff; fiscal-year-end
parsing; and delegation from `FilingRepository.select_annual`.

## Limits

- The Company Facts archive contains no amendments, so amendment behaviour is tested on
  fixtures, not on live filings.
- Only annual reports are resolved. Quarters, 8-Ks and transition reports have no policy
  here.
- Ticker and issuer identity are not re-resolved; a reused ticker is out of scope.
- Acceptance timestamps are not converted from Eastern time, by design; a caller that needs
  intraday precision must supply its own offset convention.
- The 150-case agreement is measured against the benchmark's accession, which is itself
  derived from FinanceBench's document naming. It is agreement with a convention, not
  ground truth about which filing a question "really" means.
