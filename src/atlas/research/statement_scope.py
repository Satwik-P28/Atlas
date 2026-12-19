"""Statement identity and reporting scope for filing tables (version 10.1.0).

A printed row label is not statement context. ``Total assets`` appears on the consolidated
balance sheet, on a subsidiary's balance sheet, in a fair-value note, in a segment reconciliation
and in a consolidating schedule, and the numbers differ. Both resolvers therefore need the same
answer to two questions before a candidate may compete:

* **What kind of table is this?** (income statement, balance sheet, cash-flow statement, note,
  segment disclosure, schedule …)
* **What reporting scope does it describe?** (the consolidated entity, a parent-only column, a
  reportable segment, a subsidiary, one member of a consolidating schedule)

The classifier is lexical and deliberately conservative: a title must look like a statement title,
and note-shaped text ("Amounts Offset in the Consolidated Balance Sheets", "Supplemental Data for
Financial Position", "fair value … measured on a recurring basis") is classified as a note even
when it mentions "balance sheets". That distinction is the one that let an offset note win over the
real Intel balance sheet, and that let a supplementary consolidating schedule make Caterpillar's
consolidated totals look ambiguous.

Nothing here is issuer-specific. Every rule is a property of the printed English title.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

#: Statement families. ``note`` and ``unknown`` are refusals, not statements.
FAMILIES = ("income", "balance_sheet", "cash_flow", "equity", "segment", "note", "unknown")
#: Reporting scopes, ordered from most to least consolidated.
SCOPES = ("consolidated", "consolidating_member", "parent", "segment", "subsidiary", "unknown")

CONSOLIDATED_REQUIRED = "consolidated"
#: Scopes that can never satisfy a question about the consolidated entity.
INCOMPATIBLE_SCOPES = frozenset({"parent", "segment", "subsidiary", "consolidating_member"})
#: Families that are explicit primary statements.
PRIMARY_FAMILIES = ("income", "balance_sheet", "cash_flow", "equity")

_NOTE_MARKERS = (
    "amounts offset", "offset in the", "fair value", "supplemental", "supplementary",
    "selected financial data", "summarized", "reconciliation", "reconciles", "rollforward",
    "roll-forward", "average balance", "average balances", "disaggregat", "by segment",
    "by geographic", "segment information", "geographic area information", "schedule of",
    "schedule i", "schedule ii", "notes to consolidated", "notes to financial",
)
#: Markers strong enough to demote a *table* whose last title-shaped line names a statement: a
#: page headed "selected financial data for BCC" must not lend its "Financial Position" line the
#: identity of Boeing's consolidated statement.
TABLE_CONTEXT_NOTE_MARKERS = (
    "amounts offset", "fair value", "supplemental", "supplementary", "selected financial data",
    "summarized", "reconciliation", "reconciles", "rollforward", "roll-forward",
    "average balance", "average balances", "disaggregat", "schedule of",
)
#: Generic note/schedule prefixes are decisive even when the rest of the line names a statement.
_NOTE_PREFIX = re.compile(r"^\s*(?:note|notes|schedule)\b", re.IGNORECASE)

_TITLE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("segment", re.compile(
        r"\bsegment (information|reporting|results)\b|\bbusiness segments?\b|"
        r"\bgeographic (area )?information\b", re.IGNORECASE)),
    ("balance_sheet", re.compile(
        r"\bbalance sheets?\b|\bstatements? of financial (position|condition)\b|"
        r"\bfinancial position\b|\bfinancial condition\b", re.IGNORECASE)),
    ("cash_flow", re.compile(r"\bstatements? of cash flows?\b|\bcash flows? statements?\b",
                             re.IGNORECASE)),
    ("equity", re.compile(
        r"\bstatements? of (changes in )?(stockholders'?|shareholders'?|members'?)?\s*equity\b|"
        r"\bchanges in (stockholders'?|shareholders'?)\s*equity\b", re.IGNORECASE)),
    ("income", re.compile(
        r"\bstatements? of (consolidated )?(income|operations|earnings)\b|"
        r"\bincome statements?\b|\bconsolidated statements? of operations\b|"
        r"\bconsolidated results of operations\b|\bstatements? of loss\b", re.IGNORECASE)),
)

_CONSOLIDATED_MARKERS = ("consolidated", "and subsidiaries", "and subsidiary", "combined")
_EXACT_CONSOLIDATED = re.compile(
    r"\b(?:consolidated|combined)\b|\band subsidiaries?\b", re.IGNORECASE)
_PARENT_MARKERS = ("parent company", "parent-only", "parent only", "parent guarantor",
                   "parent and guarantor", "parent guarantor and subsidiary issuer")
_SUBSIDIARY_MARKERS = ("subsidiary issuer", "subsidiaries of the registrant", "subsidiary")
_CONSOLIDATING_MARKERS = ("consolidating", "supplemental consolidating", "combining")

#: A title line longer than this is prose about a table, not the table's title.
MAX_TITLE_CHARS = 130
_SENTENCE_END = (".", ";", ":")


@dataclass(frozen=True, slots=True)
class StatementClass:
    family: str
    scope: str
    title: str | None = None
    evidence: str = "no_title"

    @property
    def is_statement(self) -> bool:
        return self.family in {"income", "balance_sheet", "cash_flow", "equity"}


def norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def is_note_text(text: str | None) -> bool:
    lowered = norm(text).lower()
    return any(marker in lowered for marker in _NOTE_MARKERS)


def context_is_note(text: str | None) -> bool:
    """Is the surrounding prose enough to demote a statement-shaped title line?"""
    lowered = norm(text).lower()
    return any(marker in lowered for marker in TABLE_CONTEXT_NOTE_MARKERS)


def is_note_or_schedule_title(text: str | None) -> bool:
    """Note/schedule detection, including the generic prefix classification used to miss."""
    cleaned = norm(text)
    if not cleaned:
        return False
    if _NOTE_PREFIX.match(cleaned):
        return True
    if is_note_text(cleaned):
        return True
    lowered = cleaned.lower()
    if re.search(r"\b(?:supplemental|supplementary)\b", lowered):
        return True
    if re.search(r"\b(?:note|notes)\s+\d", lowered):
        return True
    if re.search(r"\bschedule\s+(?:i|ii|iii|iv|\d+)\b", lowered):
        return True
    return False


def classify(text: str | None) -> StatementClass:
    """Classify one printed line as a statement title, a note, or neither.

    Order matters. Note markers are checked first: "Amounts Offset in the Consolidated Balance
    Sheets" names the balance sheet but is a note about it, and treating it as the statement is
    exactly the confusion this module exists to prevent.
    """
    cleaned = norm(text)
    if not cleaned:
        return StatementClass("unknown", "unknown", None, "empty")
    if len(cleaned) > MAX_TITLE_CHARS:
        return StatementClass("unknown", "unknown", cleaned[:MAX_TITLE_CHARS], "prose")
    lowered = cleaned.lower()
    # A 10-K section heading is not a statement title. "Item 8. Financial Statements and
    # Supplementary Data" contains a note marker and, without this guard, classified every table
    # under it as a note — including the consolidated statements themselves.
    if (re.match(r"^(item|part)\s+\d", lowered)
            or lowered.startswith(("management's discussion", "management\u2019s discussion"))):
        return StatementClass("unknown", "unknown", cleaned, "section_heading")
    # A segment disclosure is a note in the filing, but "segment" is the more useful identity:
    # it says why the table's numbers are not the consolidated group's.
    if re.search(r"\bsegment (information|reporting|results)\b|\bgeographic (area )?information\b",
                 cleaned, re.IGNORECASE):
        return StatementClass("segment", "segment", cleaned, "segment_title")
    if is_note_text(lowered):
        return StatementClass("note", _scope(lowered, family=None), cleaned, "note_marker")
    if _NOTE_PREFIX.match(cleaned):
        # A generic "Note 4 — Consolidated Balance Sheets" or "Schedule I — …" is a note or
        # schedule, regardless of the statement words that follow the prefix.
        return StatementClass("note", _scope(lowered, family=None), cleaned, "note_prefix")
    for family, pattern in _TITLE_PATTERNS:
        if pattern.search(cleaned):
            return StatementClass(family, _scope(lowered, family=family), cleaned, "title_pattern")
    return StatementClass("unknown", "unknown", cleaned, "no_pattern")


def _scope(lowered: str, *, family: str | None) -> str:
    if any(marker in lowered for marker in _PARENT_MARKERS):
        return "parent"
    if any(marker in lowered for marker in _SUBSIDIARY_MARKERS) and "subsidiaries" not in lowered:
        return "subsidiary"
    if any(marker in lowered for marker in _CONSOLIDATING_MARKERS):
        return "consolidating_member"
    if family == "segment":
        return "segment"
    if any(marker in lowered for marker in _CONSOLIDATED_MARKERS):
        return "consolidated"
    return "unknown"


def scope_compatible(required: str, found: str) -> bool:
    """May a candidate with ``found`` scope answer a question that needs ``required``?"""
    if required != CONSOLIDATED_REQUIRED:
        return True
    return found not in INCOMPATIBLE_SCOPES


_SEGMENT_GROUP_MARKERS = (
    "segment", "products", "transportation", "solutions", "banking", "markets",
    "services", "international", "americas", "emea", "asia", "europe", "industrial",
    "consumer", "commercial", "financial", "machinery", "energy",
)


def group_scope(label: str | None) -> str:
    """Scope of one column group inside a consolidating table header.

    A banner ("STATEMENT 1", the registrant's name) is *not* a column group. Returning
    ``unknown`` for it is what keeps a two-group false positive from making an ordinary
    consolidated statement look like a consolidating schedule.
    """
    lowered = norm(label).lower()
    if not lowered:
        return "unknown"
    if any(marker in lowered for marker in ("adjust", "eliminat", "reclass")):
        return "adjustment"
    if "consolidated" in lowered or "combined" in lowered or lowered == "total":
        return "consolidated"
    if any(marker in lowered for marker in _SEGMENT_GROUP_MARKERS):
        return "segment"
    return "unknown"


def title_from_text(text: str | None) -> StatementClass:
    """The last title-shaped line in a block of preceding text.

    Titles are printed as short own-line paragraphs. Page numbers, "Table of Contents" and prose
    that ends in a full stop are skipped rather than guessed at.
    """
    if not text:
        return StatementClass("unknown", "unknown", None, "no_text")
    lines = [part.strip() for part in re.split(r"\u2029|\u2022", text) if part.strip()]
    for line in reversed(lines[-10:]):
        if not (0 < len(line) <= MAX_TITLE_CHARS):
            continue
        if line.rstrip().endswith((".", ":", ";")):
            continue
        candidate = classify(line)
        if candidate.family != "unknown":
            return candidate
    return StatementClass("unknown", "unknown", None, "no_title_line")


# --------------------------------------------------------------------------- evidence identity
@dataclass(frozen=True, slots=True)
class EvidenceIdentity:
    """Validated (or rejected) statement identity of one stored table."""

    validated: bool
    family: str
    scope: str
    title: str | None
    title_source: str | None
    cause: str | None
    non_consolidated: bool
    candidates: tuple[dict[str, Any], ...] = ()


_TITLE_SOURCE_RANK = {"caption": 0, "in_table_title": 1, "heading": 2, "preceding_block": 3}


def strip_table_wrapper(text: str | None) -> str:
    """Remove the internal ``Table:`` wrapper from an extracted caption/title string."""
    cleaned = norm(text)
    if not cleaned:
        return ""
    cleaned = re.sub(r"(?:^|\s)table\s*:\s*", " ", cleaned, flags=re.IGNORECASE)
    return norm(cleaned)


def has_consolidated_marker(text: str | None) -> bool:
    return bool(_EXACT_CONSOLIDATED.search(norm(text)))


def _candidate_line_ok(text: str) -> bool:
    cleaned = norm(text)
    if not cleaned or len(cleaned) > MAX_TITLE_CHARS:
        return False
    return not cleaned.endswith(_SENTENCE_END)


def _is_registrant_header(text: str | None) -> bool:
    cleaned = norm(text)
    if not _candidate_line_ok(cleaned):
        return False
    cls = classify(cleaned)
    if cls.family != "unknown" or cls.evidence == "section_heading":
        return False
    if is_note_or_schedule_title(cleaned):
        return False
    return has_consolidated_marker(cleaned)


def _is_unit_or_date_line(text: str | None) -> bool:
    """Unit, scale or date wording may sit between a title and its table."""
    cleaned = norm(text)
    if not cleaned or len(cleaned) > MAX_TITLE_CHARS:
        return False
    if cleaned.endswith((".", ";")):
        return False
    if classify(cleaned).family != "unknown":
        return False
    lowered = cleaned.lower()
    if (re.search(r"\b(?:millions?|thousands?|billions?|per[- ]share|dollars?)\b", lowered)
            or "$" in lowered):
        return True
    words = re.findall(r"[a-z]+", lowered)
    if re.search(r"(?:19|20)\d{2}", lowered) and words:
        allowed = {
            "for", "the", "year", "years", "period", "periods", "ended", "ending", "end",
            "as", "of", "at", "on", "and", "to", "fiscal", "annual", "twelve", "months",
            "month", "quarter", "quarters", "three", "six", "nine", "day", "days",
            "january", "february", "march", "april", "may", "june", "july", "august",
            "september", "october", "november", "december",
        }
        if all(word in allowed for word in words):
            return True
    return False


def _rows_of(table: dict[str, Any]) -> list[list[str]]:
    rows = table.get("rows")
    if rows is None:
        raw = table.get("rows_json")
        if isinstance(raw, str) and raw:
            try:
                rows = json.loads(raw)
            except ValueError:
                rows = []
        elif isinstance(raw, list):
            rows = raw
    if not isinstance(rows, list):
        return []
    cleaned: list[list[str]] = []
    for row in rows:
        if isinstance(row, list):
            cleaned.append([norm(str(cell)) for cell in row])
    return cleaned


def _unit_lines(unit: dict[str, Any]) -> list[str]:
    return [norm(line) for line in str(unit.get("body") or "").splitlines() if norm(line)]


def _recognized_title(text: str, *, is_caption: bool = False) -> tuple[str, str, str, StatementClass] | None:
    """Return (family, printed_text, raw_text, class) when a line is an explicit title."""
    cleaned = strip_table_wrapper(text)
    if not cleaned:
        return None
    if not is_caption and not _candidate_line_ok(cleaned):
        return None
    cls = classify(cleaned)
    if is_note_or_schedule_title(cleaned):
        family = "segment" if cls.family == "segment" else "note"
        return family, cleaned, norm(text), cls
    if cls.family in PRIMARY_FAMILIES or cls.family in {"note", "segment"}:
        return cls.family, cleaned, norm(text), cls
    return None


def _candidate_scope(family: str, cleaned: str, cls: StatementClass,
                     adjacent: str | None) -> str:
    lowered = cleaned.lower()
    known_family = cls.family if cls.family in FAMILIES else family
    scope = _scope(lowered, family=known_family)
    if family == "segment":
        scope = "segment"
    if scope in INCOMPATIBLE_SCOPES:
        return scope
    if has_consolidated_marker(lowered):
        return "consolidated"
    if adjacent and _is_registrant_header(adjacent) and has_consolidated_marker(adjacent):
        return "consolidated"
    if scope != "unknown":
        return scope
    return "unknown"


def resolve_evidence_identity(table: dict[str, Any],
                              units: dict[str, dict] | None) -> EvidenceIdentity:
    """Validate the explicit primary-statement identity of one stored table.

    Every explicit title source is collected. A cell may be answer evidence only when the table
    has at least one explicit consolidated primary-statement title and all collected sources
    agree on family and scope. Untitled, unit-only, note/schedule-only, segment-only and
    conflicting tables are rejected; explicit non-consolidated scope is flagged separately so
    callers can return ``scope_mismatch``.
    """
    unit_map = {key: dict(value) for key, value in (units or {}).items() if isinstance(value, dict)}
    by_ordinal: dict[int, dict[str, Any]] = {}
    for unit in unit_map.values():
        try:
            by_ordinal[int(unit.get("ordinal", -1))] = unit
        except (TypeError, ValueError):
            continue
    current = unit_map.get(str(table.get("unit_id") or ""))
    current_ordinal = None
    if current is not None:
        try:
            current_ordinal = int(current.get("ordinal"))
        except (TypeError, ValueError):
            current_ordinal = None
    ordered_ordinals = sorted(by_ordinal)
    candidates: list[dict[str, Any]] = []

    def add_candidate(text: str, source: str, adjacent: str | None, *,
                      is_caption: bool = False) -> None:
        found = _recognized_title(text, is_caption=is_caption)
        if found is None:
            return
        family, cleaned, raw_text, cls = found
        scope = _candidate_scope(family, cleaned, cls, adjacent)
        candidates.append({
            "title": cleaned, "printed": cleaned, "raw": raw_text, "source": source,
            "family": family, "scope": scope,
            "note_marker": is_note_or_schedule_title(cleaned) or family in {"note", "segment"},
        })

    def immediate_previous_unit_line(ordinal: int) -> str | None:
        earlier = [value for value in ordered_ordinals if value < ordinal]
        if not earlier:
            return None
        previous = by_ordinal[earlier[-1]]
        if previous.get("unit_kind") == "table":
            return None
        lines = _unit_lines(previous)
        return lines[-1] if lines else None

    # 1. Table caption (always a candidate when present).
    caption = norm(table.get("caption"))
    if caption:
        add_candidate(caption, "caption", immediate_previous_unit_line(current_ordinal)
                      if current_ordinal is not None else None, is_caption=True)

    # 2. In-table title in the first 3 rows and first 3 cells.
    for row in _rows_of(table)[:3]:
        for cell in row[:3]:
            if not norm(cell):
                continue
            before = len(candidates)
            add_candidate(cell, "in_table_title", None)
            # Only recognised lines count; add_candidate already filters them.

    # 3. Current unit heading or attached preceding title line.
    if current_ordinal is not None:
        preceding = [by_ordinal[value] for value in ordered_ordinals
                     if value < current_ordinal][-4:]
        for unit in reversed(preceding):
            if unit.get("unit_kind") == "table":
                break
            lines = _unit_lines(unit)
            if not lines:
                continue
            attached = False
            previous_line = immediate_previous_unit_line(int(unit.get("ordinal")))
            for index in range(len(lines) - 1, -1, -1):
                line = lines[index]
                if not _candidate_line_ok(line):
                    break
                cls = classify(line)
                if cls.evidence == "section_heading":
                    break
                adjacent = lines[index - 1] if index > 0 else previous_line
                source = ("heading" if unit.get("unit_kind") == "heading"
                          else "preceding_block")
                found = _recognized_title(line)
                if found is not None:
                    add_candidate(line, source, adjacent)
                    attached = True
                    break
                if _is_unit_or_date_line(line):
                    continue
                break
            if attached:
                break
        # A current unit heading that was not encountered as its own preceding unit is only
        # usable when its originating heading unit is still attached (within the same scan
        # boundary and with no intervening table). The scan above enforces that boundary, so
        # the propagated heading is not trusted independently.

    if not candidates:
        return EvidenceIdentity(False, "unknown", "unknown", None, None, "untitled", False, ())
    families = {item["family"] for item in candidates}
    scopes = {item["scope"] for item in candidates}
    non_consolidated = any(scope in INCOMPATIBLE_SCOPES for scope in scopes)
    note_marker = any(item["note_marker"] for item in candidates)
    all_primary = all(item["family"] in PRIMARY_FAMILIES for item in candidates)
    all_consolidated = all(item["scope"] == "consolidated" for item in candidates)
    validated = bool(all_primary and not note_marker and all_consolidated
                     and len(families) == 1 and len(scopes) == 1)
    if validated:
        chosen = min(candidates, key=lambda item: _TITLE_SOURCE_RANK.get(item["source"], 9))
        family = chosen["family"]
        scope = "consolidated"
        cause = None
    else:
        chosen = min(candidates, key=lambda item: _TITLE_SOURCE_RANK.get(item["source"], 9))
        family = next(iter(families)) if len(families) == 1 else next(iter(families))
        scope = next(iter(scopes)) if len(scopes) == 1 else "unknown"
        if non_consolidated:
            cause = "non_consolidated"
        elif any(item["family"] == "segment" for item in candidates):
            cause = "segment_title"
        elif note_marker:
            cause = "note_or_schedule_title"
        elif not all_primary:
            cause = "invalid_title_family"
        elif len(families) > 1:
            cause = "conflicting_title_family"
        elif len(scopes) > 1 or not all_consolidated:
            cause = "scope_not_consolidated"
        else:
            cause = "invalid_title"
    metadata = tuple({
        "title": item["title"], "title_source": item["source"],
        "statement_family": item["family"], "entity_scope": item["scope"],
        "note_marker": item["note_marker"],
    } for item in candidates)
    return EvidenceIdentity(
        validated, family, scope if scope != "unknown" else chosen["scope"],
        chosen["title"], chosen["source"], cause, non_consolidated, metadata)


__all__ = [
    "CONSOLIDATED_REQUIRED", "FAMILIES", "INCOMPATIBLE_SCOPES", "MAX_TITLE_CHARS",
    "PRIMARY_FAMILIES", "SCOPES", "EvidenceIdentity", "StatementClass", "classify",
    "context_is_note", "group_scope", "has_consolidated_marker", "is_note_or_schedule_title",
    "is_note_text", "norm", "resolve_evidence_identity", "scope_compatible",
    "strip_table_wrapper", "title_from_text",
]
