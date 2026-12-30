"""Bounded financial-answer compiler on top of the Financial-Economic Compiler (9.6.3).

Every supported question is compiled into a typed FEC model, executed by
``atlas.fec.ExecutionEngine``, and then recomputed by
``atlas.research.financial_verification`` with independent parsing and ``Fraction`` arithmetic.
If the two disagree, Atlas refuses to present an answer.

The engine does not re-implement FEC arithmetic. What remains here is the mapping from verified
table cells to typed plan inputs, the financial validity rules (same concept, period, scale,
currency) and the evidence contract of the answer.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any, Iterable

from atlas.core.temporal import conservative_instant
from atlas.core.units import (
    UnitKind,
    apply_scale_exponent,
    apply_unit_scale,
    canonical_unit_from_parts,
    contains_scale_token,
    is_canonical_scale_exponent,
    parse_canonical_unit,
)
from atlas.fec import ExecutionEngine, compile_model
from atlas.fec.compiler import COMPILER_VERSION
from atlas.fec.operators import operator_versions
from atlas.finance.derived_units import classify_operation

from .financial_verification import (
    VerificationError,
    evaluate as verify_evaluate,
    parse_raw,
    round_half_up,
)
from .statement_scope import (
    INCOMPATIBLE_SCOPES,
    PRIMARY_FAMILIES,
    classify as classify_statement_title,
    is_note_or_schedule_title,
    resolve_evidence_identity,
    strip_table_wrapper,
)
from .table_cells import (
    Cell,
    extract_cells,
    split_footnote_markers,
)

ENGINE_VERSION = "10.1.0"
OPERATOR_VERSION = COMPILER_VERSION
ABSTENTION_REASONS = {
    "no_verified_cells",
    "metric_not_found",
    "metric_ambiguous",
    "period_not_found",
    "input_unverified",
    "unit_mismatch",
    "period_mismatch",
    "zero_denominator",
    "missing_input",
    "insufficient_inputs",
    "future_evidence",
    "vintage_conflict",
    "verification_disagreement",
    # Fail-closed arithmetic: the operands exist but do not describe the same measured thing.
    "incompatible_operands",
    "scope_mismatch",
    "definitional_ambiguity",
    "statement_scope_unresolved",
    # A footnote reference is part of the evidence contract, not decoration. A missing note or
    # a note that can change the amount's scope/basis blocks an unqualified answer.
    "footnote_unresolved",
    "footnote_qualification",
    "footnote_scope_change",
}
#: Reporting scopes a consolidated arithmetic answer may never use as an operand.
NON_CONSOLIDATED_SCOPES = frozenset({"segment", "parent", "subsidiary", "consolidating_member"})
# Display precision by answer type. Exact Fraction/Decimal output is preserved separately.
_DISPLAY_PLACES = {
    "reported_value": 2,
    "sum": 2,
    "percentage_change": 2,
    "margin_percent": 2,
    "ratio": 4,
    "multiple": 4,
    "yield": 4,
    "duration": 4,
    "probability": 6,
    "basis_point_sensitivity": 4,
}
_ROUNDING_POLICY = "typed_half_up_by_answer_type"


@dataclass(slots=True)
class InputRef:
    cell: Cell


def reported_amount(cell: Cell) -> tuple[str | None, int | None, str | None, str | None]:
    """Equal printed digits alone cannot establish agreement between vintages."""
    return cell.value, cell.scale, cell.currency, cell.unit


def _disagreement(cells: list[Cell]) -> str | None:
    if len({reported_amount(cell) for cell in cells}) <= 1:
        return None
    if len({cell.document_id for cell in cells}) > 1:
        return "vintage_conflict"
    return "metric_ambiguous"


def _fingerprint(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _decimal(text: Any) -> Any:
    from decimal import Decimal
    try:
        return Decimal(str(text))
    except Exception:  # noqa: BLE001
        return None


def _cell_parts_unit(cell: Cell):
    """Canonical parsed unit reconstructed from a cell's currency and scale parts."""
    if cell.currency is None or cell.scale is None:
        return None
    unit_text = canonical_unit_from_parts(cell.currency, cell.scale)
    if unit_text is None:
        return None
    parsed = parse_canonical_unit(unit_text)
    return parsed if parsed.valid else None


def _unit_mismatch_kind(cells: Iterable[Cell]) -> str | None:
    """Return the shared mismatch kind for cells, preserving scalar compatibility."""
    items = list(cells)
    for cell in items:
        if cell.scale is None or not is_canonical_scale_exponent(cell.scale):
            return "unknown_unit"
    parsed_pairs = []
    for cell in items:
        if cell.currency:
            parsed = _cell_parts_unit(cell)
            if parsed is None:
                return "unknown_unit"
            parsed_pairs.append((cell.row_label or "cell", parsed))
    if len(parsed_pairs) == len(items):
        return classify_operation(parsed_pairs, UnitKind.MONETARY)
    # Legacy currency-less scalar cells: both scales are validated above.
    if len({cell.scale for cell in items}) > 1:
        return "scale"
    if len({cell.currency for cell in items}) > 1:
        return "currency"
    return None


def _answer_unit_kind(cell: Cell):
    """Canonical currency kind for a monetary cell; preserve legacy unknown units."""
    if cell.currency:
        parsed = _cell_parts_unit(cell)
        if parsed is not None and parsed.currency:
            return parsed.currency
        return str(cell.currency).strip().upper() or cell.unit
    return cell.unit


def _fec_type(cell: Cell) -> str:
    if cell.currency == "USD":
        return "Money[USD]"
    if "share" in cell.row_label.lower():
        return "Shares"
    # Unknown unit: FEC still enforces arithmetic consistency, but no currency is claimed.
    return "Scalar"


def _compile_and_run(name: str, inputs: list[dict[str, Any]], nodes: list[dict[str, Any]],
                     output: str, values: dict[str, Any]) -> dict[str, Any]:
    spec = {
        "schema_version": "atlas.model.v1",
        "name": name,
        "version": "1.0.0",
        "interface": "graph",
        "inputs": inputs,
        "nodes": nodes,
        "outputs": {"value": output},
    }
    model = compile_model(spec)
    result = ExecutionEngine(use_cache=False).execute(model, values, persist=False)
    encoded = result["exact_outputs"]["value"]
    raw = encoded["value"] if isinstance(encoded, dict) else encoded
    return {
        "value": Decimal(str(raw)),
        "compiler_version": model.compiler_version,
        "fingerprint": result["fingerprint"],
        "run_id": result["run_id"],
        "trace": result["trace"],
        "operator_versions": result["manifest"]["operator_versions"],
        "spec": spec,
    }


def _decimal_to_fraction(value: Decimal) -> Fraction:
    return Fraction(value)


class FinancialAnswerEngine:
    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self.db = engine.db

    # ---------------------------------------------------------------- identity gate
    def _expected_family_for_metric(self, metric: str | None) -> str | None:
        if not metric:
            return None
        from .financial_concepts import CONCEPTS, _label_score

        if metric in CONCEPTS:
            concept = CONCEPTS[metric]
            return "balance_sheet" if concept.statement == "balance" else concept.statement
        best = None
        best_score = 0.0
        for concept in CONCEPTS.values():
            try:
                score = max((_label_score(metric, alias) for alias in concept.aliases),
                            default=0.0)
            except Exception:  # noqa: BLE001 - an unknown label has no expected family
                score = 0.0
            if score > best_score:
                best, best_score = concept, score
        if best is None or best_score < 2.0:
            return None
        return "balance_sheet" if best.statement == "balance" else best.statement

    def _cell_evidence(self, cell: Cell,
                       expected_family: str | None = None) -> tuple[bool, bool, str | None]:
        """Return (valid, explicitly_non_consolidated, cause) for one cell."""
        if getattr(cell, "evidence_validated", False):
            family = cell.statement_family or "unknown"
            if (cell.entity_scope != "consolidated" or not cell.statement_title
                    or family not in PRIMARY_FAMILIES):
                return (False, bool(getattr(cell, "evidence_non_consolidated", False)
                                    or cell.entity_scope in INCOMPATIBLE_SCOPES),
                        getattr(cell, "evidence_cause", None) or "invalid_identity")
            if expected_family is not None and family != expected_family:
                return False, False, "wrong_family"
            return True, False, None
        cause = getattr(cell, "evidence_cause", None)
        if cause is not None:
            return (False, bool(getattr(cell, "evidence_non_consolidated", False)
                                or cell.entity_scope in INCOMPATIBLE_SCOPES), cause)
        # A synthetic Cell with no stored table row is validated from its own fields.
        title = strip_table_wrapper(cell.statement_title)
        non_cons = bool(getattr(cell, "evidence_non_consolidated", False)
                        or cell.entity_scope in INCOMPATIBLE_SCOPES)
        if not title:
            return False, non_cons, "untitled"
        cls = classify_statement_title(title)
        if is_note_or_schedule_title(title) or cls.family not in PRIMARY_FAMILIES:
            if cls.scope in INCOMPATIBLE_SCOPES or cell.entity_scope in INCOMPATIBLE_SCOPES:
                non_cons = True
            cause = ("note_or_schedule_title" if (is_note_or_schedule_title(title)
                                                  or cls.family == "note")
                     else "wrong_statement_family")
            return False, non_cons, cause
        if cls.scope in INCOMPATIBLE_SCOPES or cell.entity_scope in INCOMPATIBLE_SCOPES:
            return False, True, "non_consolidated"
        if cls.scope != "consolidated" or cell.entity_scope != "consolidated":
            return False, non_cons, "scope_not_consolidated"
        stored_family = cell.statement_family or "unknown"
        if stored_family not in PRIMARY_FAMILIES or stored_family != cls.family:
            return False, non_cons, "conflicting_title_family"
        if expected_family is not None and cls.family != expected_family:
            return False, False, "wrong_family"
        return True, False, None

    def _evidence_partition(
        self, matches: Iterable[Cell], expected_family: str | None = None
    ) -> tuple[list[Cell], list[tuple[Cell, bool, str | None]]]:
        valid: list[Cell] = []
        invalid: list[tuple[Cell, bool, str | None]] = []
        for cell in matches:
            ok, non_cons, cause = self._cell_evidence(cell, expected_family)
            if ok:
                valid.append(cell)
            else:
                invalid.append((cell, non_cons, cause))
        return valid, invalid

    def _evidence_refusal(self, reason: str, cells: Iterable[Cell], *,
                          expected_family: str | None = None,
                          expected_by_cell: dict[int, str | None] | None = None,
                          **context: Any) -> dict[str, Any]:
        rejected: list[dict[str, Any]] = []
        for cell in cells:
            cell_expected = expected_family
            if expected_by_cell is not None and id(cell) in expected_by_cell:
                cell_expected = expected_by_cell[id(cell)]
            valid, _non_cons, cause = self._cell_evidence(cell, cell_expected)
            rejected.append({
                "cell_id": cell.cell_id, "row_label": cell.row_label,
                "period": cell.period, "value": cell.value, "raw": cell.raw,
                "table_id": cell.table_id, "document_id": cell.document_id,
                "statement_title": cell.statement_title,
                "statement_family": cell.statement_family,
                "entity_scope": cell.entity_scope,
                "title_source": cell.title_source, "validated": valid,
                "identity_cause": cause,
            })
        cause = next((item["identity_cause"] for item in rejected
                      if item["identity_cause"]), None)
        return self._refuse(reason, candidates=rejected, rejected=rejected, cause=cause,
                            **context)

    # ---------------------------------------------------------------- evidence
    def cells(self, issuer_id: str, cutoff: str | None) -> list[Cell]:
        documents = self.db.query(
            "SELECT document_id, accession, availability_time, availability_precision, rights, "
            "filed_date, sha256 FROM knowledge_document WHERE issuer_id = ? AND form_type IN ('10-K', '10-K/A') "
            "AND status = 'indexed'", (issuer_id,))
        cutoff = conservative_instant(cutoff) if cutoff else None
        out: list[Cell] = []
        for stored in documents:
            document = dict(stored)
            # A date-only availability is not an instant: it orders as the end of its day.
            document["availability_time"] = conservative_instant(document["availability_time"])
            if cutoff and document["availability_time"] > cutoff:
                continue
            tables = self.db.query(
                "SELECT table_id, unit_id, section_path, caption, units, footnotes, rows_json, sha256 "
                "FROM knowledge_table WHERE document_id = ?", (document["document_id"],))
            units = {unit["unit_id"]: dict(unit) for unit in self.db.query(
                "SELECT unit_id, ordinal, unit_kind, heading, body FROM knowledge_unit "
                "WHERE document_id = ?", (document["document_id"],))}
            for table in tables:
                row = dict(table)
                # Statement identity comes from the document's own text, not the truncated
                # section path ("Item 8"): the nearest statement title in this unit, then the
                # immediately preceding unit.
                statement = _statement_context(units, dict(table))
                row.update(statement)
                row["rows"] = json.loads(row.pop("rows_json"))
                notes = table["footnotes"]
                if not notes:
                    parsed_notes: list[str] = []
                else:
                    try:
                        candidate = json.loads(notes)
                        parsed_notes = candidate if isinstance(candidate, list) else [str(candidate)]
                    except ValueError:
                        parsed_notes = [str(notes)]
                row["footnotes"] = parsed_notes
                out.extend(extract_cells(row, document=dict(document)))
        return out

    def find(self, cells: Iterable[Cell], metric: str, period: str) -> list[Cell]:
        """Resolve a metric to cells at one period (exact label, then token-set equality)."""
        wanted = {token for token in _tokenize(metric)}
        phrase = metric.strip().lower()
        candidates = [cell for cell in cells
                      if cell.status == "verified" and (not period or cell.period == period)]
        exact = [cell for cell in candidates if cell.row_label.strip().lower() == phrase]
        if exact:
            return exact
        return [cell for cell in candidates if wanted and set(_tokenize(cell.row_label)) == wanted]

    # ---------------------------------------------------------------- bindings
    def validate_binding(self, binding: Any, cutoff: str) -> list[str]:
        """Revalidate a resolved binding against the store before any arithmetic."""
        problems: list[str] = []
        document = self.db.query_one(
            "SELECT document_id, issuer_id, accession, availability_time, "
            "availability_precision, rights, sha256 "
            "FROM knowledge_document WHERE document_id = ?", (binding.document_id,))
        if document is None:
            return ["document_missing"]
        if document["issuer_id"] != binding.issuer_id:
            problems.append("issuer_mismatch")
        if binding.accession != document["accession"]:
            problems.append("accession_mismatch")
        # The later of the two: a binding cannot vouch for its own earlier availability.
        available = [conservative_instant(value) for value in
                     (binding.availability_time, document["availability_time"]) if value]
        if not available or max(available) > conservative_instant(cutoff):
            problems.append("future_evidence")
        table = self.db.query_one(
            "SELECT table_id, document_id, unit_id, section_path, caption, units, "
            "sha256, rows_json, footnotes FROM knowledge_table WHERE table_id = ?",
            (binding.table_id,))
        if table is None:
            problems.append("table_missing")
        else:
            if table["sha256"] != binding.source_table_sha256:
                problems.append("table_hash_mismatch")
            if table["unit_id"] != binding.unit_id:
                problems.append("unit_mismatch")
            rows = json.loads(table["rows_json"] or "[]")
            valid_coordinates = (0 <= binding.row < len(rows)
                                 and 0 <= binding.column < len(rows[binding.row]))
            sourced = False
            if valid_coordinates:
                sourced = " ".join(rows[binding.row][binding.column].split()) == binding.raw
            if not sourced:
                problems.append("cell_not_in_source")
            printed = set(re.findall(r"(?:19|20)\d{2}", table["rows_json"] or ""))
            if not binding.period or binding.period not in printed:
                problems.append("period_mismatch")
            if valid_coordinates:
                # Re-derive scale, currency, period, scope and footnote evidence from the
                # stored table and its surrounding units. Never trust the binding's declared
                # metadata to classify its own footnote qualifiers.
                source_units = {unit["unit_id"]: dict(unit) for unit in self.db.query(
                    "SELECT unit_id, ordinal, unit_kind, heading, body FROM knowledge_unit "
                    "WHERE document_id = ?", (binding.document_id,))}
                source_table = dict(table)
                source_table["rows"] = rows
                statement = _statement_context(source_units, source_table)
                source_table.update(statement)
                if not statement.get("evidence_validated"):
                    if statement.get("evidence_non_consolidated"):
                        problems.append("scope_mismatch")
                    else:
                        problems.append("statement_scope_unresolved")
                else:
                    expected = self._expected_family_for_metric(getattr(binding, "concept", None))
                    if expected and statement.get("statement_family") != expected:
                        problems.append("statement_scope_unresolved")
                    elif (getattr(binding, "statement_family", None)
                          not in (None, statement.get("statement_family"))
                          or getattr(binding, "entity_scope", None)
                          not in (None, statement.get("entity_scope"))
                          or strip_table_wrapper(getattr(binding, "statement_title", None))
                          != strip_table_wrapper(statement.get("statement_title"))):
                        problems.append("statement_scope_unresolved")
                source_cells = extract_cells(source_table, document=dict(document))
                source_cell = next(
                    (candidate for candidate in source_cells
                     if candidate.row == binding.row and candidate.column == binding.column),
                    None)
                if source_cell is not None:
                    if source_cell.period != binding.period:
                        problems.append("period_mismatch")
                    if source_cell.scale != binding.scale:
                        problems.append("scale_mismatch")
                    if source_cell.currency != binding.currency:
                        problems.append("currency_mismatch")
                    if ((source_cell.entity_scope or "unknown")
                            != (getattr(binding, "entity_scope", None) or "unknown")):
                        problems.append("entity_scope_mismatch")
                    cell_markers = list(source_cell.footnotes)
                    content = [dict(entry) for entry in source_cell.footnote_content]
                    footnote_status = source_cell.footnote_status
                    supported = source_cell.interpretation_supported
                    footnote_reason = source_cell.interpretation_reason
                    binding_refs = list(getattr(binding, "footnotes", ()) or ())
                    binding_content = [dict(entry) for entry in
                                       (getattr(binding, "footnote_content", ()) or ())]
                    if binding_refs != cell_markers:
                        problems.append("footnote_references_mismatch")
                    if binding_content != content:
                        problems.append("footnote_content_mismatch")
                    if cell_markers:
                        if footnote_status == "unresolved":
                            problems.append("footnote_unresolved")
                        elif footnote_status == "qualified":
                            problems.append(footnote_reason or "footnote_qualification")
                        if (getattr(binding, "interpretation_supported", True) is not supported
                                or getattr(binding, "footnote_status", "none")
                                != footnote_status):
                            problems.append("footnote_interpretation_mismatch")
        try:
            unit = self.engine.unit(binding.unit_id)
        except Exception:  # noqa: BLE001
            unit = None
        if not unit:
            problems.append("unit_missing")
        else:
            body = (unit.get("body") or "").encode("utf-8")
            digest = hashlib.sha256(body).hexdigest()
            stored = unit.get("sha256")
            # A SHA field is not verification: recompute from stored bytes.
            if not stored or stored != digest:
                problems.append("unit_hash_mismatch")
        parsed_value = None
        try:
            parsed_value = parse_raw(binding.raw)
        except (VerificationError, ValueError):
            problems.append("value_does_not_match_raw")
        if (binding.value is None or parsed_value is None
                or _decimal(binding.value) != parsed_value):
            problems.append("value_does_not_match_raw")
        if binding.scale is None:
            problems.append("scale_unknown")
        return sorted(set(problems))

    def cell_from_binding(self, binding: Any) -> Cell:
        return Cell(
            document_id=binding.document_id, accession=binding.accession,
            table_id=binding.table_id, unit_id=binding.unit_id,
            section_path="", table_caption=binding.statement_title, row=binding.row,
            column=binding.column, row_label=binding.row_label,
            column_label=binding.column_label, period=binding.period,
            currency=binding.currency, unit=binding.currency, scale=binding.scale,
            sign_convention="plain", raw=binding.raw, value=binding.value,
            footnotes=list(getattr(binding, "footnotes", ()) or ()),
            footnote_content=[dict(entry) for entry in
                              (getattr(binding, "footnote_content", ()) or ())],
            footnote_missing=list(getattr(binding, "footnote_missing", ()) or ()),
            footnote_status=getattr(binding, "footnote_status", "none"),
            interpretation_supported=getattr(binding, "interpretation_supported", True),
            interpretation_reason=getattr(binding, "interpretation_reason", None),
            status="verified", reason=None, extraction_method="binding",
            confidence="high", source_sha256=binding.source_table_sha256,
            availability_time=binding.availability_time,
            availability_precision=binding.availability_precision, rights=binding.rights,
            statement_title=binding.statement_title,
            statement_family=binding.statement_family, entity_scope=binding.entity_scope,
            title_source=getattr(binding, "title_source", None),
            evidence_validated=bool(getattr(binding, "evidence_validated", False)),
            evidence_cause=getattr(binding, "evidence_cause", None),
            evidence_non_consolidated=bool(getattr(binding, "evidence_non_consolidated", False)))

    def lookup_bound(self, binding: Any, cutoff: str) -> dict[str, Any]:
        return self._bound("lookup", [binding], cutoff, formula="lookup(cell)",
                           answer_type="reported_value", metric=binding.row_label,
                           period=binding.period or "")

    def percentage_change_bound(self, current: Any, prior: Any, cutoff: str,
                                metric: str) -> dict[str, Any]:
        return self._bound("percentage_change", [current, prior], cutoff,
                           formula="(current - prior) / prior * 100",
                           answer_type="percentage_change", metric=metric,
                           period=f"{current.period} vs {prior.period}")

    def ratio_bound(self, numerator: Any, denominator: Any, cutoff: str) -> dict[str, Any]:
        return self._bound("ratio", [numerator, denominator], cutoff,
                           formula="numerator / denominator", answer_type="ratio",
                           metric=f"{numerator.row_label} / {denominator.row_label}",
                           period=numerator.period or "")

    def margin_bound(self, numerator: Any, revenue: Any, cutoff: str) -> dict[str, Any]:
        return self._bound("margin", [numerator, revenue], cutoff,
                           formula="numerator / revenue * 100",
                           answer_type="margin_percent",
                           metric=f"{numerator.row_label} margin", period=numerator.period or "")

    def _bound(self, operator: str, bindings: list[Any], cutoff: str, *, formula: str,
               answer_type: str, metric: str, period: str) -> dict[str, Any]:
        problems: list[str] = []
        for binding in bindings:
            problems.extend(self.validate_binding(binding, cutoff))
        if problems:
            problem_set = set(problems)
            if "scope_mismatch" in problem_set:
                return self._refuse("scope_mismatch", problems=sorted(problem_set))
            if "statement_scope_unresolved" in problem_set:
                return self._refuse("statement_scope_unresolved", problems=sorted(problem_set))
            footnote_reason = next((reason for reason in
                                    ("footnote_scope_change", "footnote_qualification",
                                     "footnote_unresolved")
                                    if reason in problem_set), None)
            if footnote_reason:
                footnote_context = [{
                    "cell_id": binding.cell_id,
                    "raw": binding.raw,
                    "footnote_references": list(getattr(binding, "footnotes", ()) or ()),
                    "footnote_content": [dict(entry) for entry in
                                         (getattr(binding, "footnote_content", ()) or ())],
                    "footnote_status": getattr(binding, "footnote_status", None),
                    "interpretation_supported": getattr(binding, "interpretation_supported", None),
                } for binding in bindings
                    if list(getattr(binding, "footnotes", ()) or ())
                    or split_footnote_markers(binding.raw)[1]]
                return self._refuse(footnote_reason, problems=sorted(set(problems)),
                                    footnotes=footnote_context)
            return self._refuse("input_unverified", problems=sorted(set(problems)))
        cells = [self.cell_from_binding(binding) for binding in bindings]
        if operator == "lookup":
            cell = cells[0]
            return self._run(
                operator="lookup", name="Reported value", formula=formula,
                answer_type=answer_type, metric=metric, period=period, cells=cells,
                inputs=[{"name": "value", "type": _fec_type(cell), "required": True}],
                nodes=[], output="value", values={"value": cell.value},
                raw_values=[cell.raw],
                limitations=["Value is quoted from one verified cell bound by the resolver."])
        if operator == "percentage_change":
            cur, prev = cells
            kind = _fec_type(cur)
            return self._run(
                operator=operator, name="Percentage change", formula=formula,
                answer_type=answer_type, metric=metric, period=period, cells=cells,
                inputs=[{"name": "current", "type": kind, "required": True},
                        {"name": "prior", "type": kind, "required": True},
                        {"name": "hundred", "type": "Scalar", "default": 100}],
                nodes=[{"id": "delta", "op": "sub", "inputs": ["current", "prior"]},
                       {"id": "fraction", "op": "div", "inputs": ["delta", "prior"]},
                       {"id": "scaled", "op": "mul", "inputs": ["fraction", "hundred"]}],
                output="scaled",
                values={"current": cur.value, "prior": prev.value, "hundred": 100},
                raw_values=[cur.raw, prev.raw], limitations=[])
        if operator == "ratio":
            top, bottom = cells
            return self._run(
                operator=operator, name="Ratio", formula=formula, answer_type=answer_type,
                metric=metric, period=period, cells=cells,
                inputs=[{"name": "numerator", "type": _fec_type(top), "required": True},
                        {"name": "denominator", "type": _fec_type(bottom), "required": True}],
                nodes=[{"id": "quotient", "op": "div", "inputs": ["numerator", "denominator"]}],
                output="quotient",
                values={"numerator": top.value, "denominator": bottom.value},
                raw_values=[top.raw, bottom.raw], limitations=[])
        top, bottom = cells
        return self._run(
            operator="margin", name="Margin", formula=formula, answer_type=answer_type,
            metric=metric, period=period, cells=cells,
            inputs=[{"name": "numerator", "type": _fec_type(top), "required": True},
                    {"name": "revenue", "type": _fec_type(bottom), "required": True},
                    {"name": "hundred", "type": "Scalar", "default": 100}],
            nodes=[{"id": "fraction", "op": "div", "inputs": ["numerator", "revenue"]},
                   {"id": "scaled", "op": "mul", "inputs": ["fraction", "hundred"]}],
            output="scaled",
            values={"numerator": top.value, "revenue": bottom.value, "hundred": 100},
            raw_values=[top.raw, bottom.raw], limitations=[])

    def _disagreement_evidence(self, cells: list[Cell]) -> list[dict[str, Any]]:
        """Retain every distinct filing and amount, including any amended vintage."""
        witnesses = {}
        for cell in cells:
            witnesses.setdefault((cell.document_id, cell.row_label, cell.period, reported_amount(cell)), cell)
        return [{**self._input_payload(cell), "unit": cell.unit} for cell in witnesses.values()]

    # ---------------------------------------------------------------- operators
    def lookup(self, issuer_id: str, cutoff: str, *, metric: str, period: str) -> dict[str, Any]:
        cells = self.cells(issuer_id, cutoff)
        matches = self.find(cells, metric, period)
        if not matches:
            return self._refuse("metric_not_found", metric=metric, period=period)
        expected = self._expected_family_for_metric(metric)
        valid, invalid = self._evidence_partition(matches, expected)
        if not valid:
            reason = ("scope_mismatch" if any(non_cons for _, non_cons, _ in invalid)
                      else "statement_scope_unresolved")
            return self._evidence_refusal(reason, matches, expected_family=expected,
                                          metric=metric, period=period)
        if conflict := _disagreement(valid):
            return self._refuse(conflict, metric=metric,
                                candidates=self._disagreement_evidence(valid))
        cell = valid[0]
        return self._run(
            operator="lookup", name="Reported value", formula="lookup(cell)",
            answer_type="reported_value", metric=metric, period=period, cells=[cell],
            inputs=[{"name": "value", "type": _fec_type(cell), "required": True}],
            nodes=[], output="value", values={"value": cell.value},
            raw_values=[cell.raw],
            limitations=["Value is quoted from a verified table cell; no computation was performed."],
        )

    def percentage_change(self, issuer_id: str, cutoff: str, *, metric: str,
                          current_period: str, prior_period: str) -> dict[str, Any]:
        cells = self.cells(issuer_id, cutoff)
        current, prior = self.find(cells, metric, current_period), self.find(cells, metric, prior_period)
        expected = self._expected_family_for_metric(metric)
        refusal, cur, prev = self._require_selection(current, prior, current_period,
                                                     prior_period, left_expected=expected,
                                                     right_expected=expected)
        if refusal:
            return refusal
        kind = _fec_type(cur)
        return self._run(
            operator="percentage_change", name="Percentage change",
            formula="(current - prior) / prior * 100", answer_type="percentage_change",
            metric=metric, period=f"{current_period} vs {prior_period}", cells=[cur, prev],
            inputs=[{"name": "current", "type": kind, "required": True},
                    {"name": "prior", "type": kind, "required": True},
                    {"name": "hundred", "type": "Scalar", "default": 100}],
            nodes=[{"id": "delta", "op": "sub", "inputs": ["current", "prior"]},
                   {"id": "fraction", "op": "div", "inputs": ["delta", "prior"]},
                   {"id": "scaled", "op": "mul", "inputs": ["fraction", "hundred"]}],
            output="scaled",
            values={"current": cur.value, "prior": prev.value, "hundred": 100},
            raw_values=[cur.raw, prev.raw],
            limitations=["Both cells must report the same concept; row labels were required to match."],
        )

    def ratio(self, issuer_id: str, cutoff: str, *, numerator: str, denominator: str,
              period: str) -> dict[str, Any]:
        cells = self.cells(issuer_id, cutoff)
        top, bottom = self.find(cells, numerator, period), self.find(cells, denominator, period)
        refusal, top_cell, bottom_cell = self._require_selection(
            top, bottom, period, period, allow_same_period=True,
            left_expected=self._expected_family_for_metric(numerator),
            right_expected=self._expected_family_for_metric(denominator))
        if refusal:
            return refusal
        return self._run(
            operator="ratio", name="Ratio", formula="numerator / denominator",
            answer_type="ratio", metric=f"{numerator} / {denominator}", period=period,
            cells=[top_cell, bottom_cell],
            inputs=[{"name": "numerator", "type": _fec_type(top_cell), "required": True},
                    {"name": "denominator", "type": _fec_type(bottom_cell), "required": True}],
            nodes=[{"id": "quotient", "op": "div", "inputs": ["numerator", "denominator"]}],
            output="quotient", values={"numerator": top_cell.value, "denominator": bottom_cell.value},
            raw_values=[top_cell.raw, bottom_cell.raw],
            limitations=["Ratio is dimensionless; both inputs must share scale and currency."],
        )

    def margin(self, issuer_id: str, cutoff: str, *, numerator: str, revenue: str,
               period: str) -> dict[str, Any]:
        cells = self.cells(issuer_id, cutoff)
        top, bottom = self.find(cells, numerator, period), self.find(cells, revenue, period)
        refusal, top_cell, bottom_cell = self._require_selection(
            top, bottom, period, period, allow_same_period=True,
            left_expected=self._expected_family_for_metric(numerator),
            right_expected=self._expected_family_for_metric(revenue))
        if refusal:
            return refusal
        return self._run(
            operator="margin", name="Margin", formula="numerator / revenue * 100",
            answer_type="margin_percent", metric=f"{numerator} margin", period=period,
            cells=[top_cell, bottom_cell],
            inputs=[{"name": "numerator", "type": _fec_type(top_cell), "required": True},
                    {"name": "revenue", "type": _fec_type(bottom_cell), "required": True},
                    {"name": "hundred", "type": "Scalar", "default": 100}],
            nodes=[{"id": "fraction", "op": "div", "inputs": ["numerator", "revenue"]},
                   {"id": "scaled", "op": "mul", "inputs": ["fraction", "hundred"]}],
            output="scaled", values={"numerator": top_cell.value, "revenue": bottom_cell.value,
                                     "hundred": 100},
            raw_values=[top_cell.raw, bottom_cell.raw],
            limitations=["Margin definition follows the two row labels used; a different "
                         "definition in the filing would produce a different number."],
        )

    def total(self, issuer_id: str, cutoff: str, *, components: list[str],
              period: str) -> dict[str, Any]:
        cells = self.cells(issuer_id, cutoff)
        chosen: list[Cell] = []
        for component in components:
            matches = self.find(cells, component, period)
            if not matches:
                return self._refuse("missing_input", component=component, period=period)
            expected = self._expected_family_for_metric(component)
            valid, invalid = self._evidence_partition(matches, expected)
            if not valid:
                reason = ("scope_mismatch" if any(non_cons for _, non_cons, _ in invalid)
                          else "statement_scope_unresolved")
                return self._evidence_refusal(reason, matches, expected_family=expected,
                                              component=component, period=period)
            if conflict := _disagreement(valid):
                return self._refuse(conflict, component=component, period=period,
                                    candidates=self._disagreement_evidence(valid))
            chosen.append(valid[0])
        inputs = [{"name": f"c{index}", "type": _fec_type(cell), "required": True}
                  for index, cell in enumerate(chosen)]
        nodes: list[dict[str, Any]] = []
        running = "c0"
        for index in range(1, len(chosen)):
            node_id = f"sum{index}"
            nodes.append({"id": node_id, "op": "add", "inputs": [running, f"c{index}"]})
            running = node_id
        values = {f"c{index}": cell.value for index, cell in enumerate(chosen)}
        return self._run(
            operator="total", name="Component total", formula="sum(components)",
            answer_type="sum", metric=" + ".join(components), period=period, cells=chosen,
            inputs=inputs, nodes=nodes, output=running, values=values,
            raw_values=[cell.raw for cell in chosen],
            limitations=["Components must be exhaustive and non-overlapping; that was assumed, "
                         "not proven."],
        )

    # ---------------------------------------------------------------- plumbing
    def _require_selection(self, left: list[Cell], right: list[Cell], left_period: str,
                           right_period: str, allow_same_period: bool = False,
                           left_expected: str | None = None,
                           right_expected: str | None = None
                           ) -> tuple[dict[str, Any] | None, Cell | None, Cell | None]:
        if not left or not right:
            return self._refuse("missing_input",
                                missing=[p for p, cells in ((left_period, left), (right_period, right))
                                         if not cells]), None, None
        left_valid, left_invalid = self._evidence_partition(left, left_expected)
        right_valid, right_invalid = self._evidence_partition(right, right_expected)
        disputes = [(reason, cells) for cells in (left_valid, right_valid)
                    if (reason := _disagreement(cells))]
        if disputes:
            reason = ("vintage_conflict" if any(r == "vintage_conflict" for r, _ in disputes)
                      else "metric_ambiguous")
            evidence = self._disagreement_evidence([c for _, cells in disputes for c in cells])
            return self._refuse(reason, candidates=evidence), None, None
        invalid_on_empty: list[tuple[Cell, bool, str | None]] = []
        contested: list[Cell] = []
        if not left_valid:
            invalid_on_empty.extend(left_invalid)
            contested.extend(cell for cell, _, _ in left_invalid)
        if not right_valid:
            invalid_on_empty.extend(right_invalid)
            contested.extend(cell for cell, _, _ in right_invalid)
        if invalid_on_empty:
            reason = ("scope_mismatch" if any(non_cons for _, non_cons, _ in invalid_on_empty)
                      else "statement_scope_unresolved")
            expected_by_cell = {id(cell): left_expected for cell in left}
            expected_by_cell.update({id(cell): right_expected for cell in right})
            return self._evidence_refusal(reason, contested,
                                          expected_by_cell=expected_by_cell,
                                          left=[cell.cell_id for cell, _, _ in left_invalid],
                                          right=[cell.cell_id for cell, _, _ in right_invalid]), None, None
        a, b = left_valid[0], right_valid[0]
        if not allow_same_period and a.period == b.period:
            return self._refuse("period_mismatch", detail="both inputs report the same period"), None, None
        mismatch_kind = _unit_mismatch_kind([a, b])
        if mismatch_kind is not None:
            return self._refuse("unit_mismatch", left=[a.scale, a.currency],
                                right=[b.scale, b.currency], mismatch_kind=mismatch_kind), None, None
        # A ratio across two filings combines amounts that may never have been printed together:
        # an amended or later filing can restate one side. Refuse unless the definitions match.
        if a.accession != b.accession:
            return self._refuse("incompatible_operands", detail="mixed_source_accession",
                                left=a.accession, right=b.accession), None, None
        scopes = {cell.entity_scope for cell in (a, b)
                  if cell.entity_scope not in {None, "unknown"}}
        if scopes & NON_CONSOLIDATED_SCOPES:
            return self._refuse("scope_mismatch", scopes=sorted(scopes),
                                detail="a consolidated question cannot be computed from a "
                                       "segment, parent or subsidiary statement"), None, None
        if len(scopes) > 1:
            return self._refuse("incompatible_operands", detail="mixed_reporting_scope",
                                scopes=sorted(scopes)), None, None
        if not a.period or not b.period:
            return self._refuse("period_mismatch", detail="an operand has no explicit period"), None, None
        return None, a, b

    def _require(self, left: list[Cell], right: list[Cell], left_period: str, right_period: str,
                 allow_same_period: bool = False, left_expected: str | None = None,
                 right_expected: str | None = None) -> dict[str, Any] | None:
        refusal, _a, _b = self._require_selection(left, right, left_period, right_period,
                                                  allow_same_period, left_expected=left_expected,
                                                  right_expected=right_expected)
        return refusal

    def _footnote_refusal(self, cells: list[Cell]) -> dict[str, Any] | None:
        """Fail closed when a depended-on value has an unresolved or qualifying footnote."""
        for cell in cells:
            references = list(cell.footnotes) or split_footnote_markers(cell.raw)[1]
            if not references:
                continue
            content_markers = {str(entry.get("marker")) for entry in cell.footnote_content}
            resolved = (cell.footnote_status == "resolved" and cell.interpretation_supported
                        and set(references) <= content_markers)
            if resolved:
                continue
            reason = (cell.interpretation_reason
                      if cell.interpretation_reason in {"footnote_unresolved",
                                                       "footnote_qualification",
                                                       "footnote_scope_change"}
                      else ("footnote_scope_change" if cell.footnote_status == "qualified"
                            else "footnote_unresolved"))
            return self._refuse(reason, cell_id=cell.cell_id,
                                footnote_references=references,
                                footnote_content=[dict(entry) for entry in cell.footnote_content],
                                footnote_status=cell.footnote_status,
                                interpretation_supported=cell.interpretation_supported,
                                detail=(cell.interpretation_reason
                                        or "footnote qualifier is not resolved for this evidence"))
        return None

    def _run(self, *, operator: str, name: str, formula: str, answer_type: str, metric: str,
             period: str, cells: list[Cell], inputs: list[dict[str, Any]],
             nodes: list[dict[str, Any]], output: str, values: dict[str, Any],
             raw_values: list[str], limitations: list[str]) -> dict[str, Any]:
        footnote_refusal = self._footnote_refusal(cells)
        if footnote_refusal is not None:
            return footnote_refusal
        # Scale/currency consistency before any arithmetic (beyond pairwise checks above).
        scales = {cell.scale for cell in cells}
        currencies = {cell.currency for cell in cells}
        if None in scales:
            return self._refuse("unit_mismatch", detail="one or more inputs have unknown scale",
                                mismatch_kind="unknown_unit")
        mismatch_kind = _unit_mismatch_kind(cells)
        if mismatch_kind is not None or len(scales) > 1 or len(currencies) > 1:
            return self._refuse("unit_mismatch", scales=sorted(scales, key=lambda s: s or -1),
                                currencies=sorted(str(c) for c in currencies),
                                mismatch_kind=mismatch_kind or "unknown_unit")
        try:
            fec = _compile_and_run(name, inputs, nodes, output, values)
        except Exception as exc:  # noqa: BLE001 - a compiler refusal is a refusal, not a crash
            return self._refuse("missing_input", detail=f"FEC refused the plan: {exc}")
        try:
            verified = verify_evaluate(operator, raw_values)
        except (VerificationError, ValueError) as exc:
            return self._refuse("verification_disagreement", detail=f"verifier refused: {exc}")
        places = _DISPLAY_PLACES.get(answer_type, 2)
        displayed = round_half_up(verified, places=places)
        fec_displayed = fec["value"].quantize(Decimal(10) ** -places)
        if displayed != fec_displayed:
            return self._refuse(
                "verification_disagreement",
                fec=str(fec["value"]), independent=str(verified),
                displayed_fec=str(fec_displayed), displayed_independent=str(displayed))
        unit = ({"kind": "percent", "scale": 0} if "percent" in answer_type
                else {"kind": "ratio", "scale": 0} if answer_type == "ratio"
                else {"kind": _answer_unit_kind(cells[0]), "scale": cells[0].scale})
        economic = None
        if answer_type in {"reported_value", "sum"} and cells[0].scale is not None:
            # ``verified`` is a Fraction. Stringifying a non-integral Fraction yields "n/d",
            # which Decimal cannot parse: a printed value like "2,368.4" crashed the answer
            # path instead of producing 2,368,400,000. The scale comes from the shared parser.
            if cells[0].currency:
                unit_text = canonical_unit_from_parts(cells[0].currency, cells[0].scale)
                if unit_text is None:
                    return self._refuse("unit_mismatch", detail="unknown canonical unit",
                                        mismatch_kind="unknown_unit")
                scaled = apply_unit_scale(verified, unit_text)
            else:
                scaled = apply_scale_exponent(verified, cells[0].scale)
            economic = (str(scaled.numerator) if scaled.denominator == 1
                        else str(Decimal(scaled.numerator) / Decimal(scaled.denominator)))
        # The full evidence contract: what was asked, what was resolved, what was printed, where
        # it was printed, how it was verified and what would make it wrong. A citation is
        # necessary but not sufficient; ``verification_stages`` keeps retrieval, selection,
        # numerical recomputation and final validity as separate claims.
        annotated = any(cell.footnotes for cell in cells)
        rows_payload: list[dict[str, Any]] = []
        for cell in cells:
            row_payload: dict[str, Any] = {
                "label": cell.row_label, "index": cell.row,
                "printed_value": cell.raw, "column_header": cell.column_label,
                "period": cell.period,
            }
            if cell.footnotes:
                row_payload.update({
                    "footnote_references": list(cell.footnotes),
                    "footnote_content": [dict(entry) for entry in cell.footnote_content],
                    "footnote_status": cell.footnote_status,
                    "interpretation_supported": cell.interpretation_supported,
                })
            rows_payload.append(row_payload)
        evidence = {
            "requested_concept": metric,
            "resolved_concepts": [getattr(cell, "concept", None) for cell in cells]
            if any(getattr(cell, "concept", None) for cell in cells) else [metric],
            "displayed_value": str(displayed),
            "economic_value": economic,
            "unit": unit,
            "period": period,
            "accession": cells[0].accession,
            "statement": [{"family": cell.statement_family, "scope": cell.entity_scope,
                           "title": cell.statement_title, "table_id": cell.table_id,
                           "title_source": cell.title_source,
                           "validated": self._cell_evidence(cell)[0]}
                          for cell in cells],
            "rows": rows_payload,
            "scale": cells[0].scale,
            "currency": cells[0].currency,
            "document_sha256": [getattr(cell, "document_sha256", "") for cell in cells],
            "source_table_sha256": [cell.source_sha256 for cell in cells],
            "arithmetic": {"operator": operator, "formula": formula,
                           "operands": [cell.raw for cell in cells]} if nodes else None,
            "limitations": limitations,
        }
        if annotated:
            evidence["footnotes"] = [
                {"cell_id": cell.cell_id, "printed_value": cell.raw,
                 "references": list(cell.footnotes),
                 "content": [dict(entry) for entry in cell.footnote_content],
                 "status": cell.footnote_status,
                 "interpretation_supported": cell.interpretation_supported}
                for cell in cells if cell.footnotes]
        stages = {
            "source_retrieval": "verified_cells_from_archived_document",
            "semantic_selection": "resolved_concept_and_row",
            "numerical_verification": "fec_vs_independent_fraction",
            "final_validity": "verified_but_not_proven_correct",
        }
        payload = {
            "engine_version": ENGINE_VERSION, "operator_version": OPERATOR_VERSION,
            "answer_type": answer_type, "value": str(displayed), "period": period,
            "formula": formula, "cells": [cell.cell_id for cell in cells],
            "fec_fingerprint": fec["fingerprint"],
            "value_exact": str(verified), "display_places": places,
        }
        return {
            "outcome": "answered",
            # The operator names the computation a verifier must reproduce; ``answer_type``
            # describes the answer's shape. Recording it here keeps certificates from inferring
            # one from the other.
            "operator": operator,
            "answer_type": answer_type,
            "value": str(displayed),
            "value_exact": str(verified),
            "display_places": places,
            "economic_amount": economic,
            "unit": unit,
            "currency": cells[0].currency,
            "period": period,
            "metric": metric,
            "formula": formula,
            "operator_version": OPERATOR_VERSION,
            "engine_version": ENGINE_VERSION,
            "inputs": [self._input_payload(cell) for cell in cells],
            "evidence": evidence,
            "verification_stages": stages,
            "verification": {
                "independent_recomputation": True,
                "method": "Fraction verifier over raw text vs FEC execution",
                "verifier_version": "9.6.4",
                "rounding_policy": _ROUNDING_POLICY,
                "display_places": places,
                **(({"footnote_handling": "markers_preserved_raw_numeric_excludes_recognized_markers"})
                   if annotated else {}),
            },
            "fec": {
                "compiler_version": fec["compiler_version"],
                "model_fingerprint": fec["fingerprint"],
                "run_id": fec["run_id"],
                "operator_versions": fec["operator_versions"],
                "plan": fec["spec"],
                "trace": fec["trace"],
            },
            "limitations": limitations + ([
                "Footnote markers are preserved in the printed evidence; the parsed numeric value "
                "excludes only recognised markers. Footnote qualification was checked separately "
                "and is not an arithmetic claim.",
            ] if annotated else []) + [
                "Computed values are never presented as quoted filings; the source cells are the "
                "authoritative statement.",
                "Display rounding is applied only after exact verification; intermediates stay exact.",
            ],
            "reproducibility_fingerprint": _fingerprint(payload),
        }

    def _input_payload(self, cell: Cell) -> dict[str, Any]:
        try:
            unit = self.engine.unit(cell.unit_id)
        except Exception:  # noqa: BLE001 - a missing passage is a validation failure
            unit = None
        payload = {
            "cell_id": cell.cell_id, "unit_id": cell.unit_id, "table_id": cell.table_id,
            "document_id": cell.document_id, "accession": cell.accession,
            "section_path": cell.section_path, "row": cell.row, "column": cell.column,
            "row_label": cell.row_label, "column_label": cell.column_label,
            "period": cell.period, "raw": cell.raw, "value": cell.value,
            "scale": cell.scale, "currency": cell.currency,
            "document_sha256": getattr(cell, "document_sha256", ""),
            "statement_title": cell.statement_title,
            "statement_family": cell.statement_family, "entity_scope": cell.entity_scope,
            "title_source": cell.title_source, "validated": self._cell_evidence(cell)[0],
            "unit_sha256": (unit or {}).get("sha256"),
            "availability_time": cell.availability_time,
            "availability_precision": cell.availability_precision,
            "rights": cell.rights,
        }
        if cell.footnotes:
            payload.update({
                "footnotes": list(cell.footnotes),
                "footnote_content": [dict(entry) for entry in cell.footnote_content],
                "footnote_status": cell.footnote_status,
                "interpretation_supported": cell.interpretation_supported,
                "interpretation_reason": cell.interpretation_reason,
            })
        return payload

    def _refuse(self, reason: str, *, mismatch_kind: str | None = None,
                **context: Any) -> dict[str, Any]:
        assert reason in ABSTENTION_REASONS, reason
        if reason != "unit_mismatch":
            mismatch_kind = None
        return {
            "outcome": "abstained", "reason": reason, "mismatch_kind": mismatch_kind,
            "context": context,
            "engine_version": ENGINE_VERSION, "operator_version": OPERATOR_VERSION,
            "limitations": ["Atlas does not guess missing, ambiguous or unit-incompatible inputs."],
        }


def _table_rows(table: dict) -> list:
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
    return rows if isinstance(rows, list) else []


def _statement_context(units: dict[str, dict], table: dict) -> dict[str, Any]:
    """Validated explicit statement identity and unit scale from the document's own text.

    Identity is validated before any candidate can be scored: the table needs an explicit
    consolidated primary-statement title from its caption, an in-table title, a heading, or an
    attached preceding title block. Section headings ("Item 8") and unit-only captions are not
    titles; note, schedule, segment and conflicting titles are rejected.
    """
    current = units.get(table.get("unit_id"), {})
    ordinal = int(current.get("ordinal", 0) or 0)
    by_ordinal = {int(unit.get("ordinal", -1)): unit for unit in units.values()}
    blocks: list[dict] = [current] + [by_ordinal[ordinal - step] for step in (1, 2, 3, 4)
                                      if ordinal - step in by_ordinal]
    rows = _table_rows(table)
    identity = resolve_evidence_identity({**table, "rows": rows}, units)
    scale_hint = None
    scale_patterns = (
        "in millions", "in thousands", "in billions",
        "millions of dollars", "thousands of dollars", "billions of dollars",
        "dollars in millions", "dollars in thousands", "dollars in billions",
        "(millions)", "(thousands)", "(billions)",
        "(millions,", "(thousands,", "(billions,",
        "millions,", "thousands,", "billions,",
        # Bare unit words: 3M prints "(Millions, except per share amounts)" in-table.
        "millions", "thousands", "billions", "trillions",
        "in trillions", "trillions of dollars", "dollars in trillions",
        "(trillions)", "(trillions,", "trillions,",
        "$ in millions", "$ in thousands", "usd in millions",
    )
    if not table.get("units"):
        # Search the surrounding prose first. The table's own body is only a fallback, and
        # footnote rows are removed from it: a footnote inside the table that says "in
        # millions" describes that footnote, not necessarily the statement scale.
        for block in blocks[1:]:
            body = str(block.get("body") or "")
            heading = str(block.get("heading") or "")
            # Prefer the text that actually carries the scale phrase. Headings are often the
            # section title ("Item 8") while the scale lives in a neighbouring body line.
            for candidate in (body, heading, f"{heading}\n{body}"):
                lowered = candidate.lower()
                if (any(pattern in lowered for pattern in scale_patterns)
                        or contains_scale_token(candidate)):
                    scale_hint = candidate[:200]
                    break
            if scale_hint:
                break
        if not scale_hint and current:
            body = str(current.get("body") or "")
            kept = [line for line in body.splitlines()
                    if not re.match(r"^\s*(?:note\s+\w+|\([a-z]{1,2}\)|\(\d{1,2}\)|"
                                    r"[*\u2020\u2021]+)\s*(?:\||$)", line, re.IGNORECASE)]
            candidate = "\n".join(kept)
            if (any(pattern in candidate.lower() for pattern in scale_patterns)
                    or contains_scale_token(candidate)):
                scale_hint = candidate[:200]
    caption = str(table.get("caption") or "").lower()
    caption_has_scale = contains_scale_token(caption)
    units_value = table.get("units") or (None if caption_has_scale else scale_hint)
    return {
        "statement_title": identity.title,
        "statement_family": identity.family or "unknown",
        "entity_scope": identity.scope or "unknown",
        "title_source": identity.title_source,
        "evidence_validated": identity.validated,
        "evidence_cause": identity.cause,
        "evidence_non_consolidated": identity.non_consolidated,
        "units": units_value,
    }


def _tokenize(text: str) -> list[str]:
    import re
    return re.findall(r"[a-z]{3,}", text.lower())


__all__ = ["FinancialAnswerEngine", "ENGINE_VERSION", "OPERATOR_VERSION", "ABSTENTION_REASONS"]
