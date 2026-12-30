"""Verified financial table cells (contract version 9.6.2).

The Phase 9.5 parser preserves a table's rows as text. That is not a semantic grid: it does not
say which cell belongs to which period, unit or sign. This module derives a *cell-level* view and
refuses to guess when the geometry is ambiguous.

A cell is ``verified`` only when:

* the table has exactly one unit interpretation (caption, header or column header),
* the column resolves to exactly one period (or to a period-free label like "Total"),
* the raw text parses to exactly one number with an unambiguous sign,
* the row label is unique within the table or disambiguated by its period column.

Everything else is ``unresolved`` with a machine-readable reason. A dash is *not* zero: filings use
dashes for nil, not-applicable and not-disclosed, and the caption rarely says which.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from ..core.units import (
    contains_scale_token,
    scale_exponents_in_text,
    scale_tokens_in_text,
    strip_scale_tokens,
)

CONTRACT_VERSION = "9.6.2"

_PERIOD = re.compile(r"(?:fy\s*)?((?:19|20)\d{2})(?:\s*[A-Za-z]{0,3}\b)?", re.IGNORECASE)
_NUMBER = re.compile(r"^\(?\s*[-+]?\$?\s*[\d,]*\.?\d+\s*\)?%?$")
_DASHES = {"-", "–", "—", "—", "n/a", "nm", "*"}
_SYMBOLS = {"$", "€", "£", "¥", "%", "usd", "eur", "gbp"}


@dataclass(slots=True)
class Cell:
    document_id: str
    accession: str
    table_id: str
    unit_id: str
    section_path: str
    table_caption: str | None
    row: int
    column: int
    row_label: str
    column_label: str
    period: str | None
    currency: str | None
    unit: str | None
    scale: int | None
    sign_convention: str
    raw: str
    value: str | None
    #: Footnote reference markers printed on this value (for example ``a`` for ``21,690 (a)``).
    footnotes: list[str] = field(default_factory=list)
    #: Only the available footnote definitions whose marker is on this cell.
    footnote_content: list[dict[str, str]] = field(default_factory=list)
    #: Markers on this cell whose definition was not found in the table evidence.
    footnote_missing: list[str] = field(default_factory=list)
    #: ``none``, ``resolved``, ``unresolved`` or ``qualified``.
    footnote_status: str = "none"
    #: False when a footnote qualifier or missing footnote blocks an unqualified answer.
    interpretation_supported: bool = True
    interpretation_reason: str | None = None
    status: str = "unresolved"
    reason: str | None = None
    extraction_method: str = "html_row_column_v1"
    confidence: str = "low"
    geometry: str = "column_header"
    statement_title: str | None = None
    statement_family: str = "unknown"
    entity_scope: str = "unknown"
    title_source: str | None = None
    evidence_validated: bool = False
    evidence_cause: str | None = None
    evidence_non_consolidated: bool = False
    source_sha256: str = ""
    #: Digest of the archived document these bytes came from, when the caller knows it.
    document_sha256: str = ""
    availability_time: str | None = None
    availability_precision: str | None = None
    rights: str | None = None

    @property
    def cell_id(self) -> str:
        payload = f"{self.table_id}:{self.row}:{self.column}:{self.raw}"
        return f"CELL-{hashlib.sha256(payload.encode()).hexdigest()[:16]}"

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["cell_id"] = self.cell_id
        data["contract_version"] = CONTRACT_VERSION
        return data


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def detect_scale(*texts: str) -> tuple[int | None, str | None, str]:
    """Return (power-of-ten scale, currency, basis) if all texts agree, else (None, ..., reason)."""
    found: set[int] = set()
    currency: set[str] = set()
    for text in texts:
        lowered = _norm(text).lower()
        found.update(scale_exponents_in_text(text))
        if "$" in lowered or "usd" in lowered or "u.s. dollar" in lowered:
            currency.add("USD")
        if "€" in lowered or "eur" in lowered:
            currency.add("EUR")
        if "£" in lowered or "gbp" in lowered:
            currency.add("GBP")
    if len(found) > 1:
        return None, None, "conflicting_units"
    if len(currency) > 1:
        return None, None, "conflicting_currencies"
    if not found:
        # Missing scale is unknown, not "ones". Claiming scale 0 when the filing said
        # "millions" elsewhere produces economically false amounts (e.g. 3M FY2022).
        return None, next(iter(currency)) if currency else None, "scale_undetected"
    return next(iter(found)), next(iter(currency)) if currency else None, "detected"


def parse_number(raw: str) -> tuple[Decimal | None, str, str]:
    """Parse one SEC table cell. Returns (value, sign convention, failure reason)."""
    text = _norm(raw)
    if not text:
        return None, "none", "empty_cell"
    if text.lower() in _DASHES:
        # A dash is not zero. Nil, not-applicable and not-disclosed are indistinguishable here.
        return None, "none", "dash_not_zero"
    numeric_text, _markers = split_footnote_markers(text)
    if _markers:
        text = numeric_text
    percent = text.endswith("%")
    candidate = text.rstrip("%").strip()
    negative = False
    if candidate.startswith("(") and candidate.endswith(")"):
        negative = True
        candidate = candidate[1:-1]
    candidate = candidate.replace("$", "").replace(",", "").replace(" ", "")
    if candidate.startswith("-"):
        negative, candidate = True, candidate[1:]
    if not candidate or not re.fullmatch(r"\d*\.?\d+", candidate):
        return None, "none", "unparseable"
    try:
        value = Decimal(candidate)
    except InvalidOperation:
        return None, "none", "unparseable"
    if negative:
        value = -value
    return value, "parentheses_negative" if negative else "plain", "percent" if percent else "parsed"


# A footnote marker is a short parenthesised letter/digit or a symbol run. A parenthesised
# word such as "(unaudited)" or a longer number such as "(1,234)" is not a marker: stripping
# those would turn malformed or qualified text into a confident value.
_MARKER_BODY = r"(?:\(\s*(?:[a-z]{1,2}|\d{1,2})\s*\)|[*\u2020\u2021]+)"
_MARKER_TOKEN = re.compile(r"\(\s*([a-z]{1,2}|\d{1,2})\s*\)|([*\u2020\u2021]+)", re.IGNORECASE)
_FOOTNOTE_SUFFIX = re.compile(rf"(?:\s*[,;]?\s*{_MARKER_BODY})+\s*$", re.IGNORECASE)
_FOOTNOTE_STRIP = re.compile(rf"^(?P<numeric>.+?)(?P<suffix>(?:\s*[,;]?\s*{_MARKER_BODY})+)\s*$",
                             re.IGNORECASE)
_NOTE_MARKER_ONLY = re.compile(
    r"^\s*(?:\(\s*([a-z]{1,2}|\d{1,2})\s*\)|([a-z]{1,2}|\d{1,2})[.)]|([*\u2020\u2021]+))\s*$",
    re.IGNORECASE,
)
_NOTE_DEFINITION = re.compile(
    r"^\s*(?:note\s+)?(?:\(\s*([a-z]{1,2}|\d{1,2})\s*\)|([a-z]{1,2}|\d{1,2})[.):]|"
    r"([*\u2020\u2021]+))\s*(?:[:.\-\u2013\u2014]\s*)?(.*)$",
    re.IGNORECASE,
)
_NOTE_LABEL = re.compile(r"^\s*note\s+([a-z]{1,2}|\d{1,2})\b[\s:.\-\u2013\u2014]*(.*)$",
                         re.IGNORECASE)
_NOTE_EMPTY = {"", "-", "--", "\u2013", "\u2014", "n/a", "na", "none", "nil"}
#: Explicitly harmless phrases. They are removed before classification, but they never excuse
#: unrelated prose: any remaining unclassified words still fail closed.
_NOTE_SAFE = re.compile(
    r"\b(?:no\s+material\s+adjust\w*|no\s+adjustments?\s+applies?|"
    r"no\s+(?:adjustment|adjustments|impact|effect|change)(?:\s+is\s+(?:required|made|necessary))?|"
    r"does\s+not\s+(?:affect|change|alter|modify)|do\s+not\s+(?:affect|change|alter|modify)|"
    r"not\s+material|immaterial|without\s+adjustment|no\s+effect)\b",
    re.IGNORECASE,
)
#: Minimum scope regression surface: inclusion/exclusion, exceptions, discontinued and continuing
#: operations, segments versus consolidated, and adjustments/reclassifications/policy changes.
_NOTE_SCOPE = re.compile(
    r"\b(?:includ(?:e|es|ed|ing)|inclusion|exclud(?:e|es|ed|ing)|exclusion|"
    r"except\b(?!\s+per[- ]share)|other\s+than|"
    r"discontinued\s+operations?|disposal\s+groups?|held\s+for\s+sale|continuing\s+operations?|"
    r"segments?|geographic|regions?|regional|north\s+america|south\s+america|\bemea\b|\beurope\b|"
    r"\basia\b|americas|international|domestic|foreign\s+operations|subsidiar(?:y|ies)|"
    r"parent\s+company|parent[- ]only|stand[- ]alone|affiliates?|variable\s+interest|vies?|"
    r"joint\s+venture|non[- ]?controlling|equity\s+method(?:\s+investment)?|"
    r"components?|divisions?|includes?\s+only|only\s+includes?|not\s+included|"
    r"does\s+not\s+include|partial(?:ly)?\s+owned|carve[- ]?out|"
    r"not\s+consolidated|consolidated\s+(?:only|group|basis\s+only|statements?\s+only)|"
    r"consolidation\s+adjustments?|reclassif\w*|reclassed|"
    r"accounting[- ]polic(?:y|ies)(?:\s+changes?)?|"
    r"changes?\s+in\s+accounting\s+(?:polic(?:y|ies)|principle|estimate)|"
    r"adjust(?:ed|ments?)?)\b",
    re.IGNORECASE,
)
#: Accounting basis, measurement basis and other potentially material qualifiers.
_NOTE_QUALIFIER = re.compile(
    r"\b(?:gaap|ifrs|non[- ]?gaap|unaudited|pro[- ]?forma|recast\w*|restat\w*|revis\w*|"
    r"adjust(?:ed|ment|ments)?|as\s+reported|estimates?|estimated|approximat\w*|"
    r"preliminary|nominal(?:\s+dollars?)?|constant[- ]currency|"
    r"inflation[- ]adjusted|real\s+dollars?|foreign\s+currency|local\s+currency|"
    r"predecessor|successor|short\s+period|partial\s+period|"
    r"subsequent\s+events?|subsequent\s+to|business\s+combination|acquisition\s+date|"
    r"since\s+acquisition|from\s+acquisition|not\s+comparable|does\s+not\s+reflect|"
    r"may\s+not\s+be\s+comparable|net\s+of|gross\s+of|before\s+(?:income\s+)?tax|"
    r"after\s+tax|impairment|one[- ]time|non[- ]recurring|"
    r"comprised?\s+of|comprises|consists?\s+of|see\s+(?:the\s+)?(?:accompanying\s+)?notes?|"
    r"refer\s+to|accompanying\s+notes?|for\s+further|subject\s+to|pending|contingent|"
    r"reflects?|adoption\s+of|\basu\b|update\s+no)\b",
    re.IGNORECASE,
)
_NOTE_POINTER = re.compile(
    r"^\s*(?:(?:see|see\s+also|refer\s+to)\s+(?:the\s+)?(?:accompanying\s+)?notes?\b.*|"
    r"notes?)\s*$",
    re.IGNORECASE,
)
_NOTE_CLAUSE_SPLIT = re.compile(
    r";\s*|(?<=[a-z0-9)%])\.\s+(?=[A-Z])|\.\s*$", re.IGNORECASE)
_NOTE_CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
_NOTE_CURRENCY = re.compile(
    r"([$€£¥]|\b(?:u\.?s\.?\s+dollars?|united\s+states\s+dollars?|usd|dollars?|euros?|eur|"
    r"pounds?\s+sterling|gbp|british\s+pounds?|japanese\s+yen|yen|jpy)\b)",
    re.IGNORECASE,
)
#: Explicit non-monetary units. "Units of dollars" is a filler phrase, not a unit kind.
_NOTE_NON_MONETARY_UNIT = re.compile(
    r"\b(?:units?|shares?|contracts?)\b(?!\s+of\b)", re.IGNORECASE)
_NOTE_UNSUPPORTED_CURRENCY = re.compile(
    r"\b(?:canadian|australian|hong\s+kong|singapore|new\s+zealand)\s+dollars?\b|"
    r"\b(?:yuan|renminbi|cny|swiss\s+francs?|chf)\b", re.IGNORECASE)
_CURRENCY_CODES = {"dollar": "USD", "dollars": "USD", "usd": "USD", "euro": "EUR",
                   "euros": "EUR", "eur": "EUR", "pound": "GBP", "pounds": "GBP",
                   "gbp": "GBP", "yen": "JPY", "jpy": "JPY"}
_NOTE_PERCENT = re.compile(r"\b(?:percent(?:age)?s?|basis\s+points?|bps)\b|%", re.IGNORECASE)
_NOTE_PER_SHARE = re.compile(r"\bper[- ]share\b", re.IGNORECASE)
_PARTIAL_PERIOD = re.compile(
    r"\b(?:quarters?|quarterly|q[1-4]|interim|three[- ]months?|six[- ]months?|nine[- ]months?|"
    r"three\s+months|six\s+months|nine\s+months|months?\s+ended|comparatives?|"
    r"prior\s+(?:year|period|quarter)|preceding\s+(?:year|period|quarter)|"
    r"previous\s+(?:year|period|quarter)|year[- ]over[- ]year|year-on-year|"
    r"versus|vs\.?|compared\s+(?:with|to))\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_MONTHS = (r"january|february|march|april|may|june|july|august|september|october|"
           r"november|december")
_PERIOD_REFERENCE = re.compile(
    r"\b(?:fiscal(?:\s+years?)?|years?[\s-]+ended?|years?\s+ending|periods?\s+ended?|"
    r"as\s+of|at\s+(?:" + _MONTHS + r")\s+\d{1,2}|reporting\s+(?:date|period)|"
    r"year[- ]ended?|fiscal\s+year[- ]end|annual\s+period|twelve\s+months|full\s+year|"
    + _MONTHS + r")\b", re.IGNORECASE)
_NOTE_CONSOLIDATED = re.compile(
    r"^(?:(?:reported|presented|stated|shown|prepared)\s+)?(?:on\s+)?(?:a\s+)?(?:the\s+)?"
    r"consolidated\s+basis$", re.IGNORECASE)
_UNIT_FILLER = re.compile(
    r"\b(?:all|the|amounts?|figures?|values?|numbers?|are|is|were|was|stated|presented|"
    r"reported|shown|expressed|in|of|units?|denominated|currency|dollars?|u\.?s\.?|us|"
    r"euros?|pounds?|sterling|yen|per|share|percentage|percent|as|a|an|table|herein|"
    r"except|data)\b", re.IGNORECASE)
_PERIOD_FILLER = re.compile(
    r"\b(?:for|the|fiscal|years?|year[- ]ended?|ended|ending|end|as|of|at|on|periods?|"
    r"date|reporting|annual|full|twelve|months?|amounts?|figures?|values?|"
    r"numbers?|are|were|is|was|stated|presented|reported|shown|in|applicable|to|this|"
    r"table|herein|statements?|financial)\b", re.IGNORECASE)
_DATE_EXPR = re.compile(
    r"\b(" + _MONTHS + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*((?:19|20)\d{2}))?\b",
    re.IGNORECASE,
)
_MONTH_REFERENCE = re.compile(r"\b(" + _MONTHS + r")\b", re.IGNORECASE)
_INSTANT_DATE = re.compile(
    r"\b(?:as\s+of|at\s+(?:" + _MONTHS + r"))\b", re.IGNORECASE)
_DURATION_PERIOD = re.compile(
    r"\b(?:year|years|period|periods)\b.*\b(?:ended|ending|end)\b|"
    r"\bfor\s+the\s+(?:fiscal\s+)?year\b|\bfiscal\s+year\b|\bannual\s+period\b|"
    r"\btwelve\s+months\b|\bfull\s+year\b", re.IGNORECASE)


def _normalise_marker(marker: Any) -> str:
    text = str(marker or "").strip()
    return text.lower() if re.fullmatch(r"[A-Za-z0-9]{1,2}", text) else text


def split_footnote_markers(raw: str) -> tuple[str, list[str]]:
    """Separate trailing footnote markers from a printed value.

    Returns ``(numeric_text, markers)``. Only the short, recognised marker vocabulary is
    removed; any other trailing text stays in ``numeric_text`` so parsing refuses it instead of
    partially reading the number. More than one marker is preserved in printed order.
    """
    text = _norm(raw)
    match = _FOOTNOTE_STRIP.match(text)
    if not match:
        return text, []
    numeric = match.group("numeric").strip()
    if not numeric:
        # A cell that only prints "(1)" is the accounting negative number -1, not a marker.
        return text, []
    markers: list[str] = []
    for token in _MARKER_TOKEN.finditer(match.group("suffix")):
        marker = _normalise_marker(token.group(1) or token.group(2) or "")
        if marker and marker not in markers:
            markers.append(marker)
    if not markers:
        return text, []
    return numeric, markers


def combine_footnote_markers(*groups: Iterable[str]) -> list[str]:
    """Join marker groups in order, dropping duplicates but preserving printed order."""
    combined: list[str] = []
    for group in groups:
        for marker in group:
            normalised = _normalise_marker(marker)
            if normalised and normalised not in combined:
                combined.append(normalised)
    return combined


def cell_footnote_markers(raw: str, row_label: str = "",
                          column_label: str = "") -> list[str]:
    """Markers attached to a cell by its value, its row label or its column header."""
    return combine_footnote_markers(
        split_footnote_markers(raw)[1],
        split_footnote_markers(row_label)[1],
        split_footnote_markers(column_label)[1],
    )


def printed_column_header(rows: list[list[str]], row_index: int,
                          column_index: int) -> str | None:
    """Return the printed header cell that governs a column, or None when undecidable."""
    header: list[str] | None = None
    best_key = (0, 0)
    for index in range(0, min(row_index, len(rows))):
        cells = [_norm(cell) for cell in rows[index]]
        years = {year for cell in cells for year in _periods(cell)}
        key = (len(years), len([cell for cell in cells if cell]))
        if years and key > best_key:
            header, best_key = cells, key
    if header is None:
        return None
    if column_index < len(header):
        direct = header[column_index]
        if _periods(direct) or split_footnote_markers(direct)[1]:
            return direct
    header_years: list[str] = []
    for cell in header:
        header_years.extend(_periods(cell))
    numeric_columns: list[int] = []
    if row_index < len(rows):
        for column in range(1, len(rows[row_index])):
            text = _norm(str(rows[row_index][column]))
            if not text:
                continue
            numeric, _markers = split_footnote_markers(text)
            _value, _sign, reason = parse_number(numeric)
            if reason in {"parsed", "percent"}:
                numeric_columns.append(column)
    if (len(header_years) == len(set(header_years)) == len(numeric_columns)
            and column_index in numeric_columns):
        year = header_years[numeric_columns.index(column_index)]
        for cell in header:
            if year in _periods(cell):
                return cell
    return None


def split_footnote(raw: str) -> tuple[str, str | None]:
    """Backward-compatible single-string view of :func:`split_footnote_markers`.

    A single marker is returned as itself. Multiple markers are joined with commas in the
    marker field; callers that need the list use ``split_footnote_markers`` or ``Cell.footnotes``.
    """
    numeric, markers = split_footnote_markers(raw)
    if not markers:
        return raw, None
    return numeric, markers[0] if len(markers) == 1 else ",".join(markers)


def _footnote_items(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = __import__("json").loads(text)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            return [parsed]
        parts = re.split(r"\s*\|\s*|\n+", text)
        return [part.strip() for part in parts if part.strip()]
    if isinstance(value, Mapping):
        return [value]
    if isinstance(value, Iterable):
        expanded: list[Any] = []
        for item in value:
            if isinstance(item, str) and " | " in item:
                expanded.extend(part.strip() for part in item.split(" | ") if part.strip())
            else:
                expanded.append(item)
        return expanded
    return [value]


def _parse_note_definition(value: Any) -> tuple[str, str] | None:
    if isinstance(value, Mapping):
        marker = _normalise_marker(value.get("marker") or value.get("key") or "")
        text = _norm(str(value.get("text") or value.get("content") or value.get("body") or ""))
        return (marker, text) if marker else None
    text = _norm(str(value))
    if not text:
        return None
    marker_only = _NOTE_MARKER_ONLY.fullmatch(text)
    if marker_only:
        marker = _normalise_marker(marker_only.group(1) or marker_only.group(2)
                                   or marker_only.group(3) or "")
        return (marker, "") if marker else None
    labeled = _NOTE_LABEL.match(text)
    if labeled:
        return _normalise_marker(labeled.group(1)), _norm(labeled.group(2))
    defined = _NOTE_DEFINITION.match(text)
    if defined:
        marker = _normalise_marker(defined.group(1) or defined.group(2)
                                   or defined.group(3) or "")
        if marker:
            return marker, _norm(defined.group(4))
    return None


class FootnoteDefinitions(dict[str, str]):
    """Marker -> footnote text, plus markers that have contradictory definitions."""

    def __init__(self, *args: Any, conflicts: Iterable[str] = (),
                 **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.conflicts: set[str] = {_normalise_marker(marker) for marker in conflicts
                                   if _normalise_marker(marker)}


def _add_definition(definitions: dict[str, str], conflicts: set[str],
                    marker: Any, text: Any) -> None:
    normalised_marker = _normalise_marker(marker)
    if not normalised_marker:
        return
    cleaned = _norm(str(text or ""))
    if normalised_marker in definitions:
        existing = definitions[normalised_marker]
        if existing and cleaned and existing != cleaned:
            conflicts.add(normalised_marker)
        elif not existing and cleaned:
            definitions[normalised_marker] = cleaned
    else:
        definitions[normalised_marker] = cleaned


def footnote_definitions(*sources: Any) -> FootnoteDefinitions:
    """Map marker -> available footnote text from stored notes and table rows.

    Anything without a recognisable marker is not attached to any cell: guessing that a
    footnote belongs to a neighbouring value is exactly the incorrect association this module
    must avoid. Duplicate definitions for one marker are retained only when they agree;
    contradictory definitions are recorded as conflicts and fail closed.
    """
    definitions: dict[str, str] = {}
    conflicts: set[str] = set()
    for source in sources:
        if isinstance(source, FootnoteDefinitions):
            for marker, text in source.items():
                _add_definition(definitions, conflicts, marker, text)
            conflicts.update(source.conflicts)
            continue
        if isinstance(source, Mapping) and not any(
                key in source for key in
                ("marker", "key", "text", "content", "body")):
            for marker, text in source.items():
                _add_definition(definitions, conflicts, marker, text)
            continue
        for item in _footnote_items(source):
            parsed = _parse_note_definition(item)
            if parsed is None:
                continue
            marker, text = parsed
            _add_definition(definitions, conflicts, marker, text)
    return FootnoteDefinitions(definitions, conflicts=conflicts)


def _row_footnote_definitions(rows: list[list[str]]) -> FootnoteDefinitions:
    found: dict[str, str] = {}
    conflicts: set[str] = set()
    for row in rows:
        cells = [_norm(cell) for cell in row if _norm(cell)]
        if not cells:
            continue
        if len(cells) >= 2 and _NOTE_MARKER_ONLY.fullmatch(cells[0]):
            content = " ".join(cells[1:])
            if re.search(r"[A-Za-z]", content):
                parsed = _parse_note_definition(f"{cells[0]} {content}")
                if parsed and parsed[1]:
                    _add_definition(found, conflicts, parsed[0], parsed[1])
            continue
        parsed = _parse_note_definition(cells[0])
        if parsed and parsed[1] and (len(cells) == 1 or not _NOTE_MARKER_ONLY.fullmatch(cells[0])):
            # A single-cell note or a row whose first cell carries "(a) text".
            if parsed[1] not in _NOTE_EMPTY:
                _add_definition(found, conflicts, parsed[0], parsed[1])
    return FootnoteDefinitions(found, conflicts=conflicts)


def footnote_definitions_from_rows(rows: list[list[str]]) -> FootnoteDefinitions:
    """Public wrapper for footnote definitions printed inside table rows."""
    return _row_footnote_definitions(rows)


def _clauses(text: str) -> list[str]:
    parts = [part.strip() for part in _NOTE_CLAUSE_SPLIT.split(text) if part.strip()]
    return [part.rstrip(".; ") for part in parts if part.rstrip(".; ")]


def _unit_clause_compatible(clause: str, *, scale: int | None, currency: str | None,
                            raw: str, row_label: str) -> bool:
    """Can a unit/scale clause be reconciled with the cell's own interpretation?"""
    """Can a unit/scale clause be reconciled with the cell's own interpretation?"""
    residual = clause
    scale_hits = scale_tokens_in_text(residual, footnote_boundary=True)
    if scale_hits:
        powers = scale_exponents_in_text(residual, footnote_boundary=True)
        if len(powers) != 1 or scale is None or next(iter(powers)) != scale:
            return False
        residual = strip_scale_tokens(residual, footnote_boundary=True)
    if _NOTE_UNSUPPORTED_CURRENCY.search(residual):
        return False
    currency_hits = [match.group(1).lower() for match in _NOTE_CURRENCY.finditer(residual)]
    if currency_hits:
        codes = set()
        for hit in currency_hits:
            if hit in _NOTE_CURRENCY_SYMBOLS:
                codes.add(_NOTE_CURRENCY_SYMBOLS[hit])
            elif hit.startswith("u.s") or hit.startswith("united") or hit in {
                    "usd", "dollar", "dollars"}:
                codes.add("USD")
            else:
                token = hit.split()[-1]
                codes.add(_CURRENCY_CODES.get(token, token.upper()))
        if len(codes) != 1 or not currency or next(iter(codes)) != currency.upper():
            return False
        residual = _NOTE_CURRENCY.sub(" ", residual)
    percent = _NOTE_PERCENT.search(residual)
    if percent:
        if "basis point" in percent.group(0).lower() or percent.group(0).lower() == "bps":
            return False
        numeric, _markers = split_footnote_markers(raw)
        if not numeric.rstrip().endswith("%"):
            return False
        residual = _NOTE_PERCENT.sub(" ", residual)
    if _NOTE_PER_SHARE.search(residual):
        if not re.search(r"\bper[- ]share\b|\beps\b|earnings\s+per\s+share",
                         row_label, re.IGNORECASE):
            return False
        residual = _NOTE_PER_SHARE.sub(" ", residual)
    if _NOTE_NON_MONETARY_UNIT.search(residual):
        # A monetary table cannot be reconciled with a count of units, shares or contracts.
        return False
    residual = _UNIT_FILLER.sub(" ", residual)
    return not re.search(r"[A-Za-z0-9]", residual)


def _period_clause_compatible(clause: str, *, period: str | None,
                              period_context: str = "") -> bool:
    """Can a period/date clause be reconciled with the cell's printed reporting period?"""
    if _PARTIAL_PERIOD.search(clause):
        return False
    if not (_PERIOD_REFERENCE.search(clause) or _YEAR_RE.search(clause)):
        # Not a period clause; let the caller decide from the remaining text.
        return True
    years = set(_YEAR_RE.findall(clause))
    if not years or not period or years != {str(period)}:
        return False
    context = _norm(period_context).lower()
    dates = list(_DATE_EXPR.finditer(clause))
    if dates:
        if not context:
            return False
        for match in dates:
            month = match.group(1).lower()
            day = str(int(match.group(2)))
            date_year = match.group(3)
            if date_year and date_year != str(period):
                return False
            if not re.search(rf"\b{re.escape(month)}\s+0?{day}\b", context, re.IGNORECASE):
                return False
        if _INSTANT_DATE.search(clause):
            if not re.search(r"\bas\s+of\b|\bat\s+", context, re.IGNORECASE):
                return False
        elif _DURATION_PERIOD.search(clause):
            if not _DURATION_PERIOD.search(context):
                return False
        residual = _DATE_EXPR.sub(" ", clause)
    else:
        months = _MONTH_REFERENCE.findall(clause)
        if months:
            if not context:
                return False
            for month in months:
                if not re.search(rf"\b{re.escape(month.lower())}\b", context, re.IGNORECASE):
                    return False
            residual = _MONTH_REFERENCE.sub(" ", clause)
        else:
            residual = clause
    residual = _YEAR_RE.sub(" ", residual)
    residual = _PERIOD_FILLER.sub(" ", residual)
    return not re.search(r"[A-Za-z0-9]", residual)


def _note_compatible(text: str, *, scale: int | None, period: str | None,
                     currency: str | None, row_label: str, entity_scope: str | None,
                     raw: str, period_context: str = "") -> tuple[str | None, str | None]:
    """Return (status, reason) for footnote prose after fail-closed classification."""
    if _NOTE_POINTER.fullmatch(text):
        return "unresolved", "footnote_unresolved"
    for clause in _clauses(text):
        checked = _NOTE_SAFE.sub(" ", clause)
        checked = _norm(checked).strip(" .,;:-\u2013\u2014")
        if not checked:
            continue
        if _NOTE_SCOPE.search(checked):
            return "qualified", "footnote_scope_change"
        if _NOTE_QUALIFIER.search(checked):
            return "qualified", "footnote_qualification"
        if _PARTIAL_PERIOD.search(checked) or _PERIOD_REFERENCE.search(checked) \
                or _YEAR_RE.search(checked):
            if not _period_clause_compatible(checked, period=period,
                                             period_context=period_context):
                return "qualified", "footnote_qualification"
            continue
        if contains_scale_token(checked, footnote_boundary=True) or _NOTE_CURRENCY.search(checked) \
                or _NOTE_UNSUPPORTED_CURRENCY.search(checked) or _NOTE_PERCENT.search(checked) \
                or _NOTE_PER_SHARE.search(checked) or _NOTE_NON_MONETARY_UNIT.search(checked):
            if not _unit_clause_compatible(checked, scale=scale, currency=currency,
                                           raw=raw, row_label=row_label):
                return "qualified", "footnote_qualification"
            continue
        if _NOTE_CONSOLIDATED.fullmatch(checked):
            if entity_scope != "consolidated":
                return "qualified", "footnote_scope_change"
            continue
        # Unrecognised prose cannot be automatically classified as immaterial.
        return "qualified", "footnote_qualification"
    return "resolved", None


def assess_footnotes(markers: Iterable[str], definitions: Mapping[str, str], *,
                     scale: int | None = None, period: str | None = None,
                     currency: str | None = None, row_label: str = "",
                     entity_scope: str | None = None, raw: str = "",
                     period_context: str = ""
                     ) -> tuple[list[dict[str, str]], list[str], str, bool, str | None]:
    """Resolve markers on one cell and decide whether they support an unqualified answer.

    Returns ``(content, missing, status, interpretation_supported, reason)``. Missing content,
    page pointers, scope changes, unit/period/basis changes and unclassified potentially material
    prose are fail-closed. Neutral prose is retained on the evidence and the answer may proceed
    only when its compatibility with the cell's interpretation can be checked.
    """
    refs: list[str] = []
    for marker in markers:
        normalised = _normalise_marker(marker)
        if normalised and normalised not in refs:
            refs.append(normalised)
    if not refs:
        return [], [], "none", True, None
    conflicts = set(getattr(definitions, "conflicts", ()) or ())
    content: list[dict[str, str]] = []
    missing: list[str] = []
    conflicting: list[str] = []
    for marker in refs:
        text = _norm(str(definitions.get(marker) or ""))
        if not text or text.lower() in _NOTE_EMPTY:
            missing.append(marker)
        else:
            content.append({"marker": marker, "text": text})
            if marker in conflicts:
                conflicting.append(marker)
    if missing:
        return content, missing, "unresolved", False, "footnote_unresolved"
    if conflicting:
        return content, [], "qualified", False, "footnote_qualification"
    for entry in content:
        status, reason = _note_compatible(
            _norm(entry["text"]), scale=scale, period=period, currency=currency,
            row_label=row_label, entity_scope=entity_scope, raw=raw,
            period_context=period_context)
        if status != "resolved":
            return content, [], status or "qualified", False, reason
    return content, [], "resolved", True, None


def _periods(header: str) -> list[str]:
    return [match.group(1) for match in _PERIOD.finditer(_norm(header))]


def numeric_text_parses(raw: str) -> bool:
    """True when a cell holds a number (so a period question is meaningful for it)."""
    numeric, _markers = split_footnote_markers(raw)
    value, _sign, reason = parse_number(numeric)
    return reason in {"parsed", "percent"} and value is not None


def _header_slots(rows: list[list[str]], header_rows: list[int]) -> list[str]:
    """The printed header cells that name a column, in reading order.

    The row with the most distinct years is the column-header row; a title row above it
    ("Years Ended") is not a slot. Empty cells are separators, not columns.
    """
    best: list[str] = []
    best_key = (0, 0)
    for index in header_rows:
        if index >= len(rows):
            continue
        cells = [_norm(cell) for cell in rows[index] if _norm(cell)]
        years = {year for cell in cells for year in _periods(cell)}
        key = (len(years), len(cells))
        if key > best_key:
            best, best_key = cells, key
    return best


def _single_year(text: str) -> str | None:
    years = set(_periods(text))
    return next(iter(years)) if len(years) == 1 else None


def _looks_numeric(row: Iterable[str]) -> float:
    cells = [cell for cell in row if _norm(cell)]
    if not cells:
        return 0.0
    numeric = sum(1 for cell in cells if _NUMBER.match(_norm(cell))
                  and not re.fullmatch(r"(19|20)\d{2}", _norm(cell)))
    return numeric / len(cells)


# Flattened tables lose colspan. If annual and interim headings coexist,
# the year alone cannot prove which duration governs an amount.
_INTERIM_HEADER = re.compile(
    r"\b(?:interim|quarters?|quarterly|q[1-4]|[1-4]q|half[- ]year|h[12]|[12]h|(?:first|second) half|semi[- ]?annual|year[- ]to[- ]date|ytd)\b"
    r"|\b(?:months?|mos|weeks?|wks|days?)\b", re.IGNORECASE)
_FULL_DURATION = re.compile(
    r"\b(?:(?:364|365|366|371) days?|(?:12|twelve)[\s-]+(?:months?|mos)|(?:52|53|fifty[ -](?:two|three))[\s-]+(?:weeks?|wks))\b",
    re.IGNORECASE)
_GROUPED = re.compile(
    r"\b(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|thirteen|twenty-six)"
    r"\s*(?:and|or|&|,|/|to|through|versus|vs\.?|[-–])\s*(?:\d{1,2}|twelve|fifty[ -](?:two|three))"
    r"[\s-]+(?:months?|mos|weeks?|wks|days?)\b", re.IGNORECASE)
_DATE_TEXT = r"(?:[A-Za-z]{3,9}\.?\s+\d{1,2}(?:,?\s+\d{4})?|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
_DATE_RANGE = re.compile(
    rf"\b({_DATE_TEXT})\s*(?:through|to|until|[-–])\s*({_DATE_TEXT})\b", re.IGNORECASE)


def _header_date(text: str):
    for fmt in ("%B %d %Y", "%b %d %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text.replace(",", "").replace(".", ""), fmt).date()
        except ValueError:
            continue
    return None


def has_interim_header(*texts: str) -> bool:
    """Reject a nonannual or mixed duration before trusting a printed year."""
    text = " ".join(" ".join(texts).replace("‑", "-").split())
    for start, end in _DATE_RANGE.findall(text):
        a, b = _header_date(start), _header_date(end)
        if not a and b and not re.search(r"\d{4}", start):
            a = _header_date(f"{start} {b.year}")
        if not a or not b or (b - a).days + 1 not in (364, 365, 366, 371):
            return True
    # Removing "52 weeks" first would hide the 13 in "13 and 52 weeks".
    return bool(_GROUPED.search(text) or _INTERIM_HEADER.search(_FULL_DURATION.sub(" ", text)))


def is_duration_heading(text: str) -> bool:
    """Require heading language before using adjacent prose as table evidence."""
    return bool(len(text) <= 160 and (not text.endswith((".", ":", ";")) or re.search(r"\bend(?:ed|ing)\b", text, re.I))
                and re.search(r"\b(?:ended|ending|through|months?|weeks?|days?|quarter|interim|ytd)\b",
                              text, re.IGNORECASE))


def printed_period_context(rows: list[list[str]], row_index: int,
                           *leading_texts: str) -> str:
    """Printed date/period wording that governs a data row, for footnote comparison."""
    parts = [_norm(str(text)) for text in leading_texts if _norm(str(text))]
    header_indices: list[int] = []
    for index in range(0, min(row_index, len(rows), 3)):
        row = rows[index]
        cells = [_norm(str(cell)) for cell in row if _norm(str(cell))]
        if not cells:
            continue
        low_numeric = _looks_numeric(cells) <= 0.34
        if low_numeric and any(_periods(cell) for cell in cells):
            header_indices.append(index)
        elif (header_indices and low_numeric
              and not _norm(str(row[0])) if row else False):
            header_indices.append(index)
    if not header_indices:
        for index in range(0, min(row_index, len(rows))):
            row = rows[index]
            cells = [_norm(str(cell)) for cell in row if _norm(str(cell))]
            if cells and _looks_numeric(cells) <= 0.34 and any(_periods(cell) for cell in cells):
                header_indices.append(index)
                break
    for index in header_indices:
        parts.extend(_norm(str(cell)) for cell in rows[index] if _norm(str(cell)))
    return " ".join(parts)


def _duration_row(row: list[str]) -> bool:
    # A dash in an amount column is a body value, even for a row
    # labelled "Quarterly incentive compensation".
    return (not any(cell.strip() in {"-", "–", "—"} for cell in row[1:])
            and has_interim_header(" ".join(row)))


def interim_subheading(row: list[str]) -> bool:
    """A standalone duration can start another section below the year grid."""
    return _looks_numeric(row) == 0 and _duration_row(row)


def period_header_rows(rows: list[list[str]], max_header_rows: int = 3) -> list[int]:
    """Locate governing header rows without treating body labels as duration headings."""
    header_rows: list[int] = []
    for index, row in enumerate(rows[:max_header_rows]):
        if _looks_numeric(row) <= 0.34 and any(_periods(cell) for cell in row):
            header_rows.append(index)
        elif header_rows and _looks_numeric(row) <= 0.34 and (
            not (row and _norm(row[0])) or
            (_looks_numeric(row) == 0 and _duration_row(row))
        ):
            # A continuation header has an empty row-label cell; a data row starts with its label.
            header_rows.append(index)
    if not header_rows:
        header_rows = [0]
    # A duration can follow the printed year and several empty layout rows.
    for index in range(header_rows[-1] + 1, len(rows)):
        row = rows[index]
        if not any(cell.strip() for cell in row):
            continue
        if _looks_numeric(row) or not _duration_row(row):
            break
        header_rows.append(index)
    return header_rows


def extract_cells(
    table: dict[str, Any], *, document: dict[str, Any], max_header_rows: int = 3
) -> list[Cell]:
    """Derive cells from one stored ``knowledge_table`` row.

    ``table`` needs ``table_id``, ``unit_id``, ``section_path``, ``rows_json`` (list of rows),
    ``caption``, ``units``, ``footnotes``, ``sha256``.
    """
    rows: list[list[str]] = table.get("rows") or table.get("rows_json") or []
    if isinstance(rows, str):
        import json as _json
        rows = _json.loads(rows)
    footnotes_value = table.get("footnotes")
    if isinstance(footnotes_value, str):
        try:
            import json as _json
            footnotes_value = _json.loads(footnotes_value)
        except ValueError:
            footnotes_value = [footnotes_value]
    if isinstance(footnotes_value, dict):
        footnotes_value = [footnotes_value]
    if not isinstance(footnotes_value, list):
        footnotes_value = [footnotes_value] if footnotes_value else []
    if not isinstance(rows, list) or len(rows) < 2:
        return []
    header_rows = period_header_rows(rows, max_header_rows)
    # Filers often put "(Millions, except per share amounts)" in the first table row rather than
    # a caption. Include those header cells when detecting scale.
    header_texts = [" ".join(_norm(cell) for cell in rows[index]) for index in header_rows]
    # Also inspect the first non-period label-like row above the body (unit banner rows).
    for index, row in enumerate(rows[: max(header_rows) + 1]):
        joined = " ".join(_norm(cell) for cell in row)
        if any(word in joined.lower() for word in ("million", "thousand", "billion")):
            header_texts.append(joined)
    scale, currency, unit_basis = detect_scale(table.get("caption") or "",
                                               table.get("units") or "",
                                               *header_texts)
    body_start = max(header_rows) + 1
    interim = has_interim_header(
        table.get("caption") or "", table.get("statement_title") or "",
        table.get("duration_heading") or "",
        *(" ".join(_norm(cell) for cell in row) for row in rows[:body_start]),
    )
    definitions = footnote_definitions(footnotes_value, _row_footnote_definitions(rows))

    # --- grid reconstruction -------------------------------------------------
    # SEC tables often put "$" in its own column and leave empty spacer columns between
    # periods. Reading those as data columns shifts every header by one or more positions and
    # turns real values into "unparseable" cells. Drop columns that are empty, or symbol-only,
    # across the body; then align printed periods, left to right, onto the columns that carry
    # values across the body. Original
    # column indices are preserved on every emitted cell.
    body_rows = rows[body_start:]
    raw_width = max((len(row) for row in rows), default=0)
    kept: list[int] = []
    for column in range(raw_width):
        values = [_norm(row[column]) for row in body_rows if column < len(row)]
        non_empty = [value for value in values if value]
        if not non_empty:
            continue
        if all(value in _SYMBOLS for value in non_empty):
            continue
        kept.append(column)
    if not kept:
        kept = list(range(raw_width))
    width = len(kept)
    headers: list[str] = [""] * width
    header_markers: list[list[str]] = [[] for _ in range(width)]
    for position, column in enumerate(kept):
        parts = []
        for index in header_rows:
            if column < len(rows[index]):
                parts.append(_norm(rows[index][column]))
        headers[position] = " · ".join(dict.fromkeys(part for part in parts if part))
        header_markers[position] = combine_footnote_markers(
            *(split_footnote_markers(part)[1] for part in parts if part))
    # Periods exactly as printed, left to right, in the header rows.
    printed_periods: list[str] = []
    for index in header_rows:
        for cell in rows[index]:
            for period in _periods(cell):
                if period not in printed_periods:
                    printed_periods.append(period)
    # --- period alignment ----------------------------------------------------
    # A flattened header cell is positioned by its own text order, not by the columns it
    # governs. Filers that print a currency symbol in its own column, or a "Change" column
    # between periods, therefore put the 2026 header one or more positions to the left of the
    # 2026 value; reading the header at the value's own column names the wrong year. The header
    # *slot sequence* (period, change, period, ...) is the part of the header that survives
    # flattening, so a row whose numeric-cell count matches the slot count is aligned by order,
    # and the label reported for the cell is the printed header cell that carries that period.
    slots = _header_slots(rows, header_rows)
    source_rows = rows
    rows = [[row[i] if i < len(row) else "" for i in kept] for row in rows]
    cells: list[Cell] = []
    occurrences: dict[str, int] = {}
    labels = [_norm(row[0]) for row in rows[body_start:] if row]
    duplicated = {label for label in labels if labels.count(label) > 1}
    for row_index in range(body_start, len(rows)):
        row = rows[row_index]
        if interim_subheading(source_rows[row_index]):
            interim = True
        label = _norm(row[0]) if row else ""
        label_markers = combine_footnote_markers(split_footnote_markers(label)[1])
        occurrences[label] = occurrences.get(label, 0) + 1
        numeric_columns: list[int] = []
        for candidate in range(1, width):
            text = _norm(row[candidate]) if candidate < len(row) else ""
            if not text:
                continue
            numeric_candidate, _candidate_markers = split_footnote_markers(text)
            _v, _s, candidate_reason = parse_number(numeric_candidate)
            if candidate_reason in {"parsed", "percent"}:
                numeric_columns.append(candidate)
        row_periods = (printed_periods
                       if printed_periods
                       and len(numeric_columns) == len(printed_periods) else [])
        period_context = printed_period_context(
            rows, row_index, table.get("caption") or "", table.get("units") or "")
        for column in range(1, width):
            raw = _norm(row[column]) if column < len(row) else ""
            if not raw:
                continue
            header = headers[column] if column < len(headers) else ""
            periods = _periods(header)
            geometry = "column_header"
            slot = None
            if slots and column in numeric_columns and len(numeric_columns) == len(slots):
                slot = slots[numeric_columns.index(column)]
            slot_period = _single_year(slot) if slot else None
            if slot_period:
                # The value's own column carries no header cell; the slot it aligns with by
                # order does. Reporting that printed header keeps label and period identical.
                geometry = "slot_sequence"
                periods = [slot_period]
                header = slot or header
            elif slot is not None:
                # A comparison column ("Change", "%") has no period of its own; a cell that
                # prints two years in one header names two periods and stays unresolved.
                geometry = "slot_sequence"
                periods = _periods(slot)
                header = slot
            elif periods and numeric_columns and len(slots) < len(numeric_columns) \
                    and column in numeric_columns:
                # The header prints fewer column labels than this row prints values, so the
                # header cell sitting above the value cannot be shown to govern it. Names one
                # period and is contradicted by the row's own order: not decidable.
                geometry = "contested"
                periods = []
            elif row_periods and column in numeric_columns:
                geometry = "row_sequence"
                periods = [row_periods[numeric_columns.index(column)]]
            cell_period = periods[0] if len(set(periods)) == 1 else None
            numeric_text, markers = split_footnote_markers(raw)
            value, sign, reason = parse_number(numeric_text)
            column_markers = list(header_markers[column]) if column < len(header_markers) else []
            if slot is not None:
                column_markers = combine_footnote_markers(
                    column_markers, split_footnote_markers(slot)[1])
            cell_markers = combine_footnote_markers(markers, label_markers, column_markers)
            footnote_content, footnote_missing, footnote_status, supported, footnote_reason = (
                assess_footnotes(cell_markers, definitions, scale=scale, period=cell_period,
                                 currency=currency, row_label=label,
                                 entity_scope=table.get("entity_scope"), raw=raw,
                                 period_context=period_context))
            status, cell_reason = "verified", None
            if periods:
                period = cell_period
                if period is None:
                    status, cell_reason = "unresolved", "merged_period_header"
            else:
                period = None
            if geometry == "contested":
                # The header at this column names one period and the table's own slot order
                # names another. The value is real; which year it belongs to is not decidable
                # from the document, so it must not be bound or cited as either.
                status, cell_reason = "unresolved", "period_column_ambiguous"
            if status == "verified" and reason not in {"parsed", "percent"}:
                status, cell_reason = "unresolved", reason
            if status == "verified" and interim and period:
                status, cell_reason = "unresolved", "interim_period"
            if status == "verified" and unit_basis != "detected":
                status, cell_reason = "unresolved", unit_basis
            if status == "verified" and label in duplicated:
                # Same label twice is only safe when the column periods disambiguate it.
                if not period:
                    status, cell_reason = "unresolved", "duplicate_row_label"
            if status == "verified" and not label:
                status, cell_reason = "unresolved", "missing_row_label"
            cells.append(Cell(
                document_id=document["document_id"], accession=document["accession"],
                table_id=table["table_id"], unit_id=table["unit_id"],
                section_path=table.get("section_path") or "",
                table_caption=table.get("caption"),
                row=row_index, column=kept[column] if column < len(kept) else column,
                row_label=label, column_label=header,
                period=period, currency=currency, unit="USD" if currency == "USD" else table.get("units"),
                scale=scale if status == "verified" else None, sign_convention=sign,
                raw=raw, value=str(value) if status == "verified" and value is not None else None,
                footnotes=cell_markers, footnote_content=footnote_content,
                footnote_missing=footnote_missing, footnote_status=footnote_status,
                interpretation_supported=supported, interpretation_reason=footnote_reason,
                status=status, reason=cell_reason,
                confidence="high" if status == "verified" else "low",
                geometry=geometry if status == "verified" else "unresolved",
                statement_title=table.get("statement_title"),
                statement_family=table.get("statement_family") or "unknown",
                entity_scope=table.get("entity_scope") or "unknown",
                title_source=table.get("title_source"),
                evidence_validated=bool(table.get("evidence_validated")),
                evidence_cause=table.get("evidence_cause"),
                evidence_non_consolidated=bool(table.get("evidence_non_consolidated")),
                source_sha256=table.get("sha256") or "",
                document_sha256=document.get("sha256") or document.get("document_sha256") or "",
                availability_time=document.get("availability_time"),
                availability_precision=document.get("availability_precision"),
                rights=document.get("rights"),
            ))
    return cells


def classify_statement(text: str | None) -> tuple[str | None, str]:
    """Return (statement family, entity scope) from a real heading/caption line.

    Delegates to :mod:`atlas.research.statement_scope` so the flattened and geometry paths agree
    on what a statement is. A note that mentions "consolidated balance sheets" is a note; the
    plural "Statements of Financial Position" is a balance sheet.
    """
    from .statement_scope import classify

    found = classify(text)
    family = None if found.family == "unknown" else found.family
    return family, found.scope


FINANCIAL_CAPTION_HINTS = (
    "balance sheet", "statement of operations", "statements of operations", "income statement",
    "cash flow", "financial position", "in millions", "in thousands", "(in thousands",
    "in billions", "millions of dollars", "thousands of dollars", "dollars in millions",
    "financial statements", "results of operations", "segment",
)
NON_FINANCIAL_LABEL_HINTS = (
    "item 1", "item 2", "item 3", "item 4", "item 5", "item 6", "item 7", "item 8",
    "item 9", "item 10", "item 11", "item 12", "item 13", "item 14", "item 15",
    "present position", "other positions held", "part i", "part ii", "part iii",
)


def classify_table(table: dict[str, Any], cells: list[Cell]) -> tuple[str, str]:
    """Classify a stored table as financial, non-financial or unknown.

    The Phase 9.6.2 "unparseable" count was dominated by tables of contents and executive-bio
    tables. Counting those as extraction failures measures the corpus, not the parser, so they are
    separated instead of being made "verified".
    """
    caption = _norm(table.get("caption") or "").lower()
    section = _norm(table.get("section_path") or "").lower()
    labels = [_norm(cell.row_label).lower() for cell in cells[:40]]
    headers = " ".join(_norm(cell.column_label).lower() for cell in cells[:20])
    haystack = f"{caption} {section} {headers}"
    if any(hint in label for label in labels for hint in NON_FINANCIAL_LABEL_HINTS):
        return "non_financial", "document_navigation_or_personnel_table"
    if any(hint in haystack for hint in FINANCIAL_CAPTION_HINTS):
        if cells:
            return "financial", "caption_or_section_signal"
        return "unknown", "no_cells"
    verified = sum(1 for cell in cells if cell.status == "verified")
    numeric_density = verified / len(cells) if cells else 0.0
    if len(cells) >= 6 and numeric_density >= 0.5:
        return "financial", "numeric_density"
    return "unknown", "no_financial_signal"


def cell_as_of(cell: Cell, cutoff: str) -> bool:
    """A cell may only be used if its document was available at the cutoff."""
    if not cell.availability_time:
        return False
    return cell.availability_time <= cutoff


__all__ = [
    "Cell", "CONTRACT_VERSION", "FootnoteDefinitions", "assess_footnotes", "cell_as_of",
    "cell_footnote_markers", "classify_statement", "classify_table", "combine_footnote_markers",
    "detect_scale", "footnote_definitions", "footnote_definitions_from_rows", "parse_number",
    "printed_column_header", "printed_period_context", "extract_cells",
    "split_footnote", "split_footnote_markers",
]
