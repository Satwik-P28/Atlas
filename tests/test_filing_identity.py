"""Filing identity and point-in-time annual-report resolution.

The regression these tests protect against is concrete: Phase 11.3 resolved
``AMAZON_2017_10K`` to the 10-K *filed* in 2017, which reports fiscal 2016. The fixtures
below are the real accession, period-of-report and filing-date values of the filings that
bug and its neighbours turn on, taken from SEC Company Facts; the adversarial ones are
constructed and labelled as such.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from atlas.finance.filings import (  # noqa: E402
    FilingRef,
    FiscalYearEnd,
    amendment_target,
    check_no_future,
    filings_from_company_facts,
    is_available,
    select_annual,
)

# --- Real SEC filings (values observed in Company Facts / submissions) -------------------

AMAZON_FY2016 = {"accessionNumber": "0001018724-17-000011", "form": "10-K",
                 "reportDate": "2016-12-31", "filingDate": "2017-02-03", "fy": "2016", "fp": "FY"}
AMAZON_FY2017 = {"accessionNumber": "0001018724-18-000004", "form": "10-K",
                 "reportDate": "2017-12-31", "filingDate": "2018-02-02", "fy": "2017", "fp": "FY"}
AMAZON_FY2023 = {"accessionNumber": "0001018724-24-000008", "form": "10-K",
                 "reportDate": "2023-12-31", "filingDate": "2024-02-02", "fy": "2023", "fp": "FY"}
AMAZON_FY2024 = {"accessionNumber": "0001018724-25-000004", "form": "10-K",
                 "reportDate": "2024-12-31", "filingDate": "2025-02-07", "fy": "2024", "fp": "FY"}
WALMART_FY2024 = {"accessionNumber": "0000104169-24-000056", "form": "10-K",
                  "reportDate": "2024-01-31", "filingDate": "2024-03-15", "fy": "2024", "fp": "FY"}
WALMART_FY2025 = {"accessionNumber": "0000104169-25-000021", "form": "10-K",
                  "reportDate": "2025-01-31", "filingDate": "2025-03-14", "fy": "2025", "fp": "FY"}
MICROSOFT_FY2024 = {"accessionNumber": "0000950170-24-087843", "form": "10-K",
                    "reportDate": "2024-06-30", "filingDate": "2024-07-30", "fy": "2024", "fp": "FY"}


def test_fiscal_year_is_the_period_reported_not_the_year_filed():
    resolution = select_annual([AMAZON_FY2016, AMAZON_FY2017], 2017)
    assert resolution.resolved
    assert resolution.accession == "0001018724-18-000004"
    assert resolution.selected.period_of_report == "2017-12-31"


def test_prior_year_filing_is_never_selected_for_the_later_year():
    resolution = select_annual([AMAZON_FY2016, AMAZON_FY2017], 2016)
    assert resolution.accession == "0001018724-17-000011"


def test_declared_fiscal_labels_settle_a_january_year_end():
    assert select_annual([WALMART_FY2024, WALMART_FY2025], 2024).accession == "0000104169-24-000056"
    assert select_annual([WALMART_FY2024, WALMART_FY2025], 2025).accession == "0000104169-25-000021"


def test_june_year_end_resolves_by_period():
    resolution = select_annual([MICROSOFT_FY2024], 2024)
    assert resolution.accession == "0000950170-24-087843"


def test_prior_year_convention_when_the_filer_declares_no_label():
    # Adversarial but realistic: a January year-end whose fiscal 2019 ends 1 February 2020
    # and whose rows carry no fy label. The period-end reading finds nothing, so the
    # resolver applies the prior-year reading and says that it did.
    rows = [{"accessionNumber": "0000000000-20-000001", "form": "10-K",
             "reportDate": "2020-02-01", "filingDate": "2020-03-11"}]
    resolution = select_annual(rows, 2019, fiscal_year_end="0131")
    assert resolution.resolved
    assert resolution.label_convention == "prior_year"


def test_no_period_end_year_reading_means_unavailable_not_a_guess():
    rows = [{"accessionNumber": "0000000000-21-000001", "form": "10-K",
             "reportDate": "2021-02-01", "filingDate": "2021-03-11"}]
    resolution = select_annual(rows, 2019)
    assert resolution.state == "unavailable"
    assert resolution.code == "no_filing_for_fiscal_year"


# --- Amendments -------------------------------------------------------------------------

ORIGINAL = {"accessionNumber": "0000000001-20-000001", "form": "10-K",
            "reportDate": "2019-12-31", "filingDate": "2020-02-20"}
AMENDED = {"accessionNumber": "0000000001-20-000009", "form": "10-K/A",
           "reportDate": "2019-12-31", "filingDate": "2020-08-14"}
OTHER_PERIOD_AMENDMENT = {"accessionNumber": "0000000001-22-000003", "form": "10-K/A",
                          "reportDate": "2021-12-31", "filingDate": "2022-03-01"}


def test_as_reported_keeps_the_original_even_though_an_amendment_exists():
    resolution = select_annual([ORIGINAL, AMENDED], 2019, policy="as_reported")
    assert resolution.accession == "0000000001-20-000001"


def test_latest_known_takes_the_amendment():
    resolution = select_annual([ORIGINAL, AMENDED], 2019, policy="latest_known")
    assert resolution.accession == "0000000001-20-000009"


def test_as_of_before_the_amendment_sees_the_original_only():
    resolution = select_annual([ORIGINAL, AMENDED], 2019, policy="as_of", cutoff="2020-06-01")
    assert resolution.accession == "0000000001-20-000001"


def test_as_of_after_the_amendment_sees_the_amendment():
    resolution = select_annual([ORIGINAL, AMENDED], 2019, policy="as_of", cutoff="2020-09-01")
    assert resolution.accession == "0000000001-20-000009"


def test_an_amendment_of_another_period_does_not_supersede():
    resolution = select_annual([ORIGINAL, AMENDED, OTHER_PERIOD_AMENDMENT], 2019,
                               policy="latest_known")
    assert resolution.accession == "0000000001-20-000009"
    assert amendment_target(FilingRef.from_row(OTHER_PERIOD_AMENDMENT),
                            [FilingRef.from_row(ORIGINAL)]) is None


def test_amendments_only_is_refused_under_as_reported():
    resolution = select_annual([AMENDED], 2019, policy="as_reported")
    assert resolution.state == "unavailable"
    assert resolution.code == "amendments_only"
    # The restated numbers are still reachable under a policy that asks for them.
    assert select_annual([AMENDED], 2019, policy="latest_known").resolved


# --- Point-in-time ----------------------------------------------------------------------

def test_no_filing_before_the_cutoff_is_a_typed_refusal():
    resolution = select_annual([AMAZON_FY2017], 2017, policy="as_of", cutoff="2017-12-31")
    assert resolution.state == "unavailable"
    assert resolution.code == "after_cutoff"


def test_acceptance_timestamp_binds_when_it_is_present():
    row = dict(AMAZON_FY2017, acceptanceDateTime="2018-02-02T16:02:11.000Z")
    filing = FilingRef.from_row(row)
    assert filing.acceptance_datetime == "2018-02-02"
    assert is_available(filing, "2018-02-02")
    assert not is_available(filing, "2018-02-01")
    assert check_no_future([filing], "2018-02-01") == [filing]


def test_missing_acceptance_timestamp_falls_back_to_the_filing_date():
    filing = FilingRef.from_row(AMAZON_FY2017)
    assert filing.acceptance_datetime is None
    assert filing.available_from == "2018-02-02"


# --- Ambiguity --------------------------------------------------------------------------

def test_two_distinct_annual_periods_for_one_label_are_refused():
    transition = {"accessionNumber": "0000000002-19-000001", "form": "10-K",
                  "reportDate": "2019-06-30", "filingDate": "2019-08-01", "fy": "2019"}
    year_end = {"accessionNumber": "0000000002-20-000001", "form": "10-K",
                "reportDate": "2019-12-31", "filingDate": "2020-02-01", "fy": "2019"}
    resolution = select_annual([transition, year_end], 2019, fiscal_year_end="1231")
    assert resolution.state == "ambiguous"
    assert resolution.code == "multiple_periods"
    assert len(resolution.candidates) == 2


def test_two_annual_periods_are_refused_unless_the_caller_states_a_convention():
    # Adversarial: a changed year-end makes fiscal 2023 close on 2023-01-01 and 2023-12-31.
    early = {"accessionNumber": "0000000003-23-000001", "form": "10-K",
             "reportDate": "2023-01-01", "filingDate": "2023-02-16"}
    late = {"accessionNumber": "0000000003-24-000001", "form": "10-K",
            "reportDate": "2023-12-31", "filingDate": "2024-02-01"}
    assert select_annual([early, late], 2023).code == "multiple_periods"
    assert select_annual([early, late], 2023,
                         ambiguous_tie_break="earliest").accession == "0000000003-23-000001"
    assert select_annual([early, late], 2023,
                         ambiguous_tie_break="latest").accession == "0000000003-24-000001"
    with pytest.raises(ValueError):
        select_annual([early, late], 2023, ambiguous_tie_break="whatever")


def test_repository_delegates_selection_to_the_shared_resolver():
    class Stub:
        def for_cik(self, cik, **_kwargs):
            return [dict(AMAZON_FY2016), dict(AMAZON_FY2017)]

    from atlas.ingestion.sec_submissions import FilingRepository

    resolution = FilingRepository.select_annual(Stub(), "0001018724", 2017)
    assert resolution.accession == "0001018724-18-000004"
    assert resolution.policy == "as_reported"


def test_duplicate_rows_for_one_accession_are_not_ambiguous():
    resolution = select_annual([AMAZON_FY2017, AMAZON_FY2017], 2017)
    assert resolution.resolved


def test_unknown_fiscal_year_returns_a_reason_not_an_exception():
    resolution = select_annual([AMAZON_FY2017], 1999)
    assert resolution.state == "unavailable"
    assert resolution.to_dict()["selected"] is None


# --- Company Facts grouping -------------------------------------------------------------

def _fact(accn, start, end, filed, form="10-K", fy=2024, fp="FY", value=1):
    return {"accn": accn, "start": start, "end": end, "filed": filed, "form": form,
            "fy": fy, "fp": fp, "val": value}


def test_company_facts_grouping_uses_the_filings_own_period():
    # Amazon's FY2024 10-K repeats the FY2023 balance sheet. Grouping by accession must
    # give FY2023 to the 2024-filed report and FY2024 to the 2025-filed one.
    payload = {"cik": "0001018724", "facts": {"us-gaap": {"Assets": {"units": {"USD": [
        _fact("0001018724-24-000008", None, "2023-12-31", "2024-02-02", fy=2023),
        _fact("0001018724-25-000004", None, "2023-12-31", "2025-02-07", fy=2024),
        _fact("0001018724-25-000004", None, "2024-12-31", "2025-02-07", fy=2024),
    ]}}}}}
    filings = {filing.accession: filing for filing in filings_from_company_facts(payload)}
    assert filings["0001018724-25-000004"].period_of_report == "2024-12-31"
    assert filings["0001018724-25-000004"].fiscal_year == 2024
    assert select_annual(list(filings.values()), 2023).accession == "0001018724-24-000008"
    assert select_annual(list(filings.values()), 2024).accession == "0001018724-25-000004"


def test_company_facts_grouping_ignores_rows_without_an_accession():
    payload = {"cik": "0000000000", "facts": {"us-gaap": {"Assets": {"units": {"USD": [
        {"accn": "", "end": "2020-12-31", "filed": "2021-02-01", "form": "10-K", "val": 1},
    ]}}}}}
    assert filings_from_company_facts(payload) == []


# --- Politeness -------------------------------------------------------------------------

def test_policy_and_cutoff_are_required_to_be_explicit():
    with pytest.raises(ValueError):
        select_annual([ORIGINAL], 2019, policy="as_of")
    with pytest.raises(ValueError):
        select_annual([ORIGINAL], 2019, policy="whatever")


def test_fiscal_year_end_parsing():
    assert FiscalYearEnd.parse("0131") == FiscalYearEnd(1, 31)
    assert FiscalYearEnd.parse("12/31") == FiscalYearEnd(12, 31)
    assert FiscalYearEnd.parse(None) is None
    with pytest.raises(ValueError):
        FiscalYearEnd(13, 1)
