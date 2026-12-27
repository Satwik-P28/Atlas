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
from atlas.research import table_geometry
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
# examples stay cheap to render, parse and re-check. Malformed branches add missing row ends,
# unclosed cells, nested tables or stray closing tags around the same generated shape.
_GENERATED_ROWS = st.lists(
    st.lists(st.tuples(_CELL_TEXT, _SPAN, _SPAN), min_size=1, max_size=4),
    min_size=0,
    max_size=4,
)
_MARKUP = st.sampled_from([
    "well_formed", "unclosed_tr", "unclosed_tags", "nested_tables", "stray_closing_tags",
])
_ANCHOR_HEADER = [("", "1", "1"), ("2022", "1", "1"), ("2021", "1", "1")]
_ANCHOR_DATA = [("Revenue", "1", "1"), ("1,000", "1", "1"), ("900", "1", "1")]


def _with_anchor(rows):
    # extract_cells scans only the first three rows for headers. Keep a canonical data row at
    # index <= 3 so every example has at least one body cell to check. A generated rowspan can
    # push that row's values past the header columns, leaving no body cell at all, so the table
    # also ends with canonical rows: the longest valid span is three rows, and it can cover at
    # most the first two of them.
    return [
        _ANCHOR_HEADER, *rows[:2], _ANCHOR_DATA, *rows[2:],
        _ANCHOR_DATA, _ANCHOR_DATA, _ANCHOR_DATA,
    ]


_TABLE_ROWS = _GENERATED_ROWS.map(_with_anchor)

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


def _render_table(rows, markup: str = "well_formed") -> str:
    body = "".join(
        "<tr>" + "".join(_cell_html(*cell) for cell in row)
        + ("" if markup == "unclosed_tr" else "</tr>")
        for row in rows
    )
    if markup == "unclosed_tags":
        body += "<tr><td>Broken<td>2022<td>9"
    elif markup == "nested_tables":
        body += ("<tr><td><table><tr><td>Inner</td><td>2022</td><td>50</td><td>60</td>"
                 "</tr></table></td></tr>")
    closing = "</table>" + ("</td></tr>" if markup == "stray_closing_tags" else "")
    return f"<html><body><p>Item 8. Financial Statements</p><table>{body}{closing}</body></html>"


def _table_payload(table) -> dict:
    return {
        "table_id": "TAB-1", "unit_id": "U-1", "section_path": "Item 8",
        "caption": table.caption or "In millions USD", "units": "",
        "rows": [[cell.text if cell else "" for cell in row] for row in table.grid],
        "footnotes": [], "sha256": "deadbeef",
    }


@settings(max_examples=60, deadline=2000)
@given(_TABLE_ROWS, _MARKUP)
def test_malformed_tables_parse_deterministically(rows, markup):
    """A table with irregular spans, ragged rows, malformed markup or no usable header parses.

    Termination is the invariant, so the deadline is part of the test: a parser that becomes
    pathologically slow on some shape fails here instead of hanging a research run. The cache is
    cleared between parses so the second parse reads the bytes again; identical bytes must agree
    because evidence identity is keyed by the table digest.
    """
    html = _render_table(rows, markup)

    table_geometry._parse_cached.cache_clear()
    first = parse_tables(html)
    table_geometry._parse_cached.cache_clear()
    again = parse_tables(html)

    assert first, "the generator must produce at least one table"
    assert again
    assert first == again
    for table in first:
        assert len(table.digest) == 64 and all(c in "0123456789abcdef" for c in table.digest)
        assert table.grid and table.width > 0
        assert all(row for row in table.grid)
        assert len(table.grid) >= len(table.rows)
        # The grid contains only parsed cells, and every parsed cell survives expansion.
        parsed_ids = {id(raw) for raw_row in table.rows for raw in raw_row}
        assert all(
            cell is None or id(cell) in parsed_ids
            for grid_row in table.grid
            for cell in grid_row
        )
        for raw_row in table.rows:
            for raw in raw_row:
                assert any(
                    cell is raw for grid_row in table.grid for cell in grid_row
                ), raw


def test_rowspan_cannot_displace_every_canonical_data_row():
    """Regression: the seed-24 shape used to leave the generated table with zero body cells."""
    rows = _with_anchor([[("Year", "", "2"), ("2022", "  2  ", "  2  ")]])
    table = parse_tables(_render_table(rows, "well_formed"))[0]
    cells = extract_cells(_table_payload(table), document=_DOCUMENT)
    assert cells, "the generator must keep at least one body cell"
    assert any(cell.row_label == "Revenue" and cell.raw == "1,000" for cell in cells)


def test_generated_table_with_several_rows_keeps_body_cells():
    """Positive control: a normal generated table with several rows still yields cells."""
    rows = _with_anchor([
        [("Cost of sales", "1", "1"), ("500", "1", "1"), ("400", "1", "1")],
        [("Gross profit", "1", "1"), ("500", "1", "1"), ("500", "1", "1")],
    ])
    table = parse_tables(_render_table(rows, "well_formed"))[0]
    cells = extract_cells(_table_payload(table), document=_DOCUMENT)
    labels = {cell.row_label for cell in cells}
    assert cells, "a normal multi-row table must yield body cells"
    assert {"Cost of sales", "Gross profit"} <= labels


@settings(max_examples=60, deadline=2000)
@given(_TABLE_ROWS, _MARKUP)
def test_cell_locators_stay_inside_the_table_they_came_from(rows, markup):
    """A citation must point at a cell that exists in the parsed table.

    ``row``/``column`` index the table's own grid, and every stored cell carries its evidence
    id, table id and source digest. An out-of-range locator, or one whose raw text differs from
    the payload cell at that position, would make a citation unresolvable, which is the one
    thing the evidence contract forbids.
    """
    tables = parse_tables(_render_table(rows, markup))

    assert tables, "the generator must produce at least one table"
    checked = 0
    for table in tables:
        assert table.grid, "a table with no grid has no cells to check"
        assert table.width > 0
        payload = _table_payload(table)
        payload_rows = payload["rows"]
        for cell in extract_cells(payload, document=_DOCUMENT):
            checked += 1
            assert 0 <= cell.row < len(table.grid), (cell.row, len(table.grid))
            assert 0 <= cell.column < table.width, (cell.column, table.width)
            assert cell.row < len(payload_rows), cell.row
            assert cell.column < len(payload_rows[cell.row]), (cell.row, cell.column)
            assert payload_rows[cell.row][cell.column] == cell.raw, (
                cell.row, cell.column, cell.raw, payload_rows[cell.row][cell.column])
            assert cell.cell_id and cell.table_id == "TAB-1"
            assert cell.source_sha256 == "deadbeef"
    assert checked > 0, "the generator must produce at least one cell"


@settings(max_examples=60, deadline=2000)
@given(_TABLE_ROWS, _MARKUP)
def test_every_cell_is_either_usable_evidence_or_explains_why_it_is_not(rows, markup):
    """A refusal is never silent, and a usable cell is complete.

    An unverified cell must name its reason, so a reader can see why the number was not used.
    A verified cell must carry the value, the printed label and the scale that go with it,
    because those are what make the figure checkable against the filing.
    """
    tables = parse_tables(_render_table(rows, markup))

    assert tables, "the generator must produce at least one table"
    cells = [
        cell
        for table in tables
        for cell in extract_cells(_table_payload(table), document=_DOCUMENT)
    ]
    assert cells, "the generator must produce at least one cell"
    for cell in cells:
        if cell.status == "verified":
            assert cell.value is not None, (cell.row_label, cell.raw, cell.reason)
            assert cell.row_label, cell.raw
            assert cell.scale is not None, (cell.row_label, cell.raw)
        else:
            assert cell.reason, (cell.status, cell.row_label, cell.raw)
