"""CSV price-bar import: edge cases from one synthetic fixture (issue #29).

``fixtures/market/synthetic_import_edge_cases.csv`` holds one case per line, so every
assertion below names the physical line it is about (the header is line 1). The expected
behaviour is described in ``docs/DATA_PROVIDERS.md`` under "How the CSV importer treats
problem rows". All values are invented and no vendor data is involved.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from atlas.ingestion.market_csv import CsvImportResult, import_csv_bars

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "market" / "synthetic_import_edge_cases.csv"
)


def _import(path: Path) -> CsvImportResult:
    return import_csv_bars(path, security_id="SYN-EDGE", mic="XNAS", source_id="csv-import")


@pytest.fixture(scope="module")
def result() -> CsvImportResult:
    return _import(FIXTURE)


def _bars(result: CsvImportResult) -> dict[str, tuple[str, str, str, str, str | None]]:
    return {bar.session_date: bar.ohlcv() for bar in result.bars}


def _issues(result: CsvImportResult, row: int) -> list[tuple[str, str | None]]:
    return [(issue["code"], issue.get("field")) for issue in result.issues if issue.get("row") == row]


def test_only_the_expected_rows_become_bars(result):
    """Bad rows are skipped one by one; the rows after them are still read."""
    assert result.rows_read == 12
    assert result.rows_skipped == 6
    assert [bar.session_date for bar in result.bars] == [
        "2024-12-02",
        "2024-12-06",
        "2024-12-09",
        "2024-12-10",
        "2024-12-11",
        "2024-12-12",
    ]
    assert _bars(result)["2024-12-12"] == ("102", "103", "101", "102.5", "1000")


def test_every_reported_issue_is_accounted_for(result):
    assert [(issue["row"], issue["code"]) for issue in result.issues] == [
        (3, "duplicate_row_in_source"),
        (4, "duplicate_row_in_source"),
        (5, "missing_ohlc"),
        (7, "unparsable_timestamp"),
        (8, "unparsable_number"),
        (8, "missing_ohlc"),
    ]
    assert {issue["severity"] for issue in result.issues} == {"error"}


def test_first_row_of_a_duplicated_session_wins(result):
    """Lines 3 and 4 repeat the session on line 2, the second time in another date format."""
    assert _bars(result)["2024-12-02"] == ("100", "101", "99", "100.5", "1000")
    details = [issue["detail"] for issue in result.issues if issue["row"] in (3, 4)]
    assert all("2024-12-02 already present at row 2" in detail for detail in details)


def test_missing_price_skips_the_row_without_filling_it(result):
    assert _issues(result, 5) == [("missing_ohlc", None)]
    assert "2024-12-03" not in _bars(result)


def test_blank_date_never_becomes_a_bar(tmp_path):
    path = tmp_path / "blank_date.csv"
    path.write_text("date,open,high,low,close\n,100,101,99,100.5\n", encoding="utf-8")
    result = _import(path)
    assert result.bars == []
    assert result.rows_skipped == 1


@pytest.mark.xfail(
    strict=True,
    reason="a blank date cell is skipped without an issue; only an absent cell reports missing_date",
)
def test_blank_date_is_reported(result):
    """The module contract says unparsable rows are reported as issues and skipped."""
    assert _issues(result, 6) == [("missing_date", None)]


def test_impossible_date_is_reported_and_skipped(result):
    """2024-02-30 is not moved to a neighbouring day."""
    assert _issues(result, 7) == [("unparsable_timestamp", None)]
    assert not any(day.startswith(("2024-02", "2024-03")) for day in _bars(result))


def test_non_numeric_price_names_the_field_and_skips_the_row(result):
    assert _issues(result, 8) == [("unparsable_number", "close"), ("missing_ohlc", None)]
    assert "2024-12-05" not in _bars(result)


def test_thousands_separators_keep_the_scale(result):
    assert _issues(result, 9) == []
    assert _bars(result)["2024-12-06"] == ("1000.5", "1010", "995.25", "1005.75", "1234567")


def test_blank_volume_is_unknown_not_zero(result):
    assert _issues(result, 12) == []
    assert _bars(result)["2024-12-11"] == ("100", "101", "99", "100.5", None)


@pytest.mark.parametrize(
    ("row", "session", "stored"),
    [
        pytest.param(10, "2024-12-09", ("10050", "10100", "9900", "10075", "1000"), id="decimal-comma"),
        pytest.param(11, "2024-12-10", ("10000", "10100", "9900", "10050", "1000"), id="price-in-cents"),
    ],
)
def test_known_limitation_wrong_scale_is_not_detected(result, row, session, stored):
    """Both rows are 100 times too large and pass without an issue.

    This records a documented limitation, not a goal. If the importer gains a scale or
    locale check, update this test together with ``docs/DATA_PROVIDERS.md``.
    """
    assert _issues(result, row) == []
    assert _bars(result)[session] == stored
