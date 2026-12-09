"""Property-based tests for invariants that must hold for every input."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from atlas.core.temporal import iso, parse_iso
from atlas.core.units import canonical_decimal, parse_decimal
from atlas.market.actions import ActionType, CorporateAction
from atlas.market.adjust import split_adjust, split_factor_for
from atlas.market.bars import Bar
from atlas.research.table_cells import extract_cells
from atlas.research.table_geometry import parse_tables


@settings(max_examples=80)
@given(
    st.decimals(
        min_value=Decimal("-1e15"),
        max_value=Decimal("1e15"),
        allow_nan=False,
        allow_infinity=False,
        places=8,
    )
)
def test_decimal_survives_canonical_storage(value):
    text = canonical_decimal(value)
    assert parse_decimal(text) == value
    # Storing twice must be stable (idempotent ingestion depends on this).
    assert canonical_decimal(text) == text


@settings(max_examples=40)
@given(st.datetimes(min_value=datetime(1990, 1, 1), max_value=datetime(2035, 1, 1), timezones=st.just(timezone.utc)))
def test_timestamps_survive_canonical_storage(moment):
    text = iso(moment)
    assert text.endswith("Z")
    assert parse_iso(text).replace(microsecond=0) == moment.replace(microsecond=0)
    assert iso(parse_iso(text)) == text


def _bar(price: Decimal, session: str = "2020-01-02") -> Bar:
    return Bar(
        security_id="SEC-property",
        mic="XNAS",
        ts_utc=f"{session}T20:00:00Z",
        open=price,
        high=price,
        low=price,
        close=price,
        volume=Decimal("1000"),
        currency="USD",
        source_id="atlas-synthetic",
    )


@settings(max_examples=50)
@given(
    st.decimals(min_value=Decimal("0.01"), max_value=Decimal("10000"), places=4),
    st.integers(min_value=1, max_value=20),
    st.integers(min_value=1, max_value=20),
)
def test_split_factor_converts_pre_and_post_split_prices(price, ratio_to, ratio_from):
    assume(ratio_to != ratio_from)
    action_type = ActionType.SPLIT.value if ratio_to > ratio_from else ActionType.REVERSE_SPLIT.value
    action = CorporateAction(
        security_id="SEC-property",
        action_type=action_type,
        source_id="atlas-synthetic",
        ex_date="2020-01-03",
        ratio_from=Decimal(ratio_from),
        ratio_to=Decimal(ratio_to),
    )
    bars = [_bar(price, "2020-01-02"), _bar(price, "2020-01-03")]
    series = split_adjust(bars, [action])
    # Pre-split prices are normalised; the ex-date bar is untouched. Decimal division is
    # not always exact, so compare within a tolerance far tighter than a cent.
    assert series.bars[0].close == bars[0].close / series.bars[0].split_factor
    assert abs(series.bars[0].close * series.bars[0].split_factor - bars[0].close) <= bars[0].close * Decimal("1e-20")
    assert series.bars[1].close == bars[1].close
    assert series.bars[1].split_factor == Decimal(1)
    expected = Decimal(ratio_to) / Decimal(ratio_from)
    assert split_factor_for("2020-01-02", [action]) == expected


@settings(max_examples=30)
@given(st.lists(st.dates(min_value=date(2020, 1, 1), max_value=date(2020, 12, 31)), min_size=2, max_size=6, unique=True))
def test_adjustment_of_multiple_splits_is_monotone_in_factor(sessions):
    sessions = sorted(sessions)
    bars = [_bar(Decimal("100"), session.isoformat()) for session in sessions]
    actions = [
        CorporateAction(
            security_id="SEC-property",
            action_type=ActionType.SPLIT.value,
            source_id="atlas-synthetic",
            ex_date=sessions[-1].isoformat(),
            ratio_from=Decimal(1),
            ratio_to=Decimal(2),
        )
    ]
    series = split_adjust(bars, actions)
    factors = [bar.split_factor for bar in series.bars]
    # Factor is non-increasing over time: splits only renormalise the past.
    assert factors == sorted(factors, reverse=True)
    assert factors[-1] == Decimal(1)


# ------------------------------------------------------------------ malformed HTML tables
#: Values filers print, including the forms that are not numbers. Issuer-prepared filings are
#: not vendor data, so the parser has to survive everything a table can legally contain.
_CELL_TEXT = st.sampled_from([
    "", "   ", "Year", "Amount", "Net sales", "Total assets", "Total assets(a)", "Revenue",
    "Cost of sales", "Gross profit", "2022", "32,765", "1,000", "(1,234)", "12%", "2,368.4",
    "9,999", "3,665,743", "-500", "abc",
])
#: Span attributes as a filer may write them: valid, empty, zero, negative and not a number
#: at all. All are legal HTML and none may crash or hang the parser.
_SPAN = st.sampled_from(["", "1", "2", "3", "0", "-2", "abc", "2.5", "  2  ", "50%"])

# One row is a list of (text, colspan, rowspan); a table is a few such rows. Kept small so the
# examples stay cheap to render, parse and re-check.
_TABLE_ROWS = st.lists(
    st.lists(st.tuples(_CELL_TEXT, _SPAN, _SPAN), min_size=1, max_size=4),
    min_size=1,
    max_size=5,
)

_DOCUMENT = {"document_id": "DOC-1", "accession": "0000000020-24-000001",
             "availability_time": "2021-02-10T00:00:00Z", "availability_precision": "observed",
             "rights": "public_domain"}


def _cell_html(text: str, colspan: str, rowspan: str) -> str:
    attributes = ""
    if colspan:
        attributes += f' colspan="{colspan}"'
    if rowspan:
        attributes += f' rowspan="{rowspan}"'
    return f"<td{attributes}>{text}</td>"


def _render_table(rows) -> str:
    body = "".join("<tr>" + "".join(_cell_html(*cell) for cell in row) + "</tr>" for row in rows)
    return f"<html><body><p>Item 8. Financial Statements</p><table>{body}</table></body></html>"


def _table_payload(table) -> dict:
    return {
        "table_id": "TAB-1", "unit_id": "U-1", "section_path": "Item 8",
        "caption": table.caption or "", "units": "",
        "rows": [[cell.text if cell else "" for cell in row] for row in table.grid],
        "footnotes": [], "sha256": "deadbeef",
    }


@settings(max_examples=60, deadline=2000)
@given(_TABLE_ROWS)
def test_malformed_tables_parse_deterministically(rows):
    """A table with irregular spans, ragged rows or no usable header still parses.

    Termination is the invariant, so the deadline is part of the test: a parser that becomes
    pathologically slow on some shape fails here instead of hanging a research run. Parsing the
    same bytes twice must agree, because evidence identity is keyed by the table digest.
    """
    html = _render_table(rows)

    first = parse_tables(html)
    again = parse_tables(html)

    assert [table.digest for table in first] == [table.digest for table in again]
    for table in first:
        assert len(table.digest) == 64 and all(c in "0123456789abcdef" for c in table.digest)
        # ``width`` is derived from the grid, so the two can never disagree.
        assert table.width == max((len(row) for row in table.grid), default=0)
        assert all(row for row in table.grid)


@settings(max_examples=60, deadline=2000)
@given(_TABLE_ROWS)
def test_cell_locators_stay_inside_the_table_they_came_from(rows):
    """A citation must point at a cell that exists in the parsed table.

    ``row``/``column`` index the table's own grid, and every stored cell carries its evidence
    id, table id and source digest. An out-of-range locator would make a citation unresolvable,
    which is the one thing the evidence contract forbids.
    """
    tables = parse_tables(_render_table(rows))

    for table in tables:
        width = max((len(row) for row in table.grid), default=0)
        for cell in extract_cells(_table_payload(table), document=_DOCUMENT):
            assert 0 <= cell.row < max(len(table.grid), 1), (cell.row, len(table.grid))
            assert 0 <= cell.column < max(width, 1), (cell.column, width)
            assert cell.cell_id and cell.table_id == "TAB-1"
            assert cell.source_sha256 == "deadbeef"


@settings(max_examples=60, deadline=2000)
@given(_TABLE_ROWS)
def test_every_cell_is_either_usable_evidence_or_explains_why_it_is_not(rows):
    """A refusal is never silent, and a usable cell is complete.

    An unverified cell must name its reason, so a reader can see why the number was not used.
    A verified cell must carry the value, the printed label and the scale that go with it,
    because those are what make the figure checkable against the filing.
    """
    tables = parse_tables(_render_table(rows))

    for table in tables:
        for cell in extract_cells(_table_payload(table), document=_DOCUMENT):
            if cell.status == "verified":
                assert cell.value is not None, (cell.row_label, cell.raw, cell.reason)
                assert cell.row_label, cell.raw
                assert cell.scale is not None, (cell.row_label, cell.raw)
            else:
                assert cell.reason, (cell.status, cell.row_label, cell.raw)
