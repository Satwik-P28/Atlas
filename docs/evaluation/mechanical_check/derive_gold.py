"""Mechanical gold derivation for financial questions.

Two independent paths produce the same exact value:

  printed  a printed cell, read as text, multiplied by its printed scale
  xbrl     a same-accession SEC XBRL fact

Both paths use ``fractions.Fraction``.  A disagreement is a refusal, never a
reconciliation: the item is excluded and counted.  Nothing here calls a model,
reads a network resource, or writes a fixture.

Only committed fixture files are read by the tests and the CLI.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable

USD = "USD"


class Refusal(Exception):
    """A declared refusal.  The item is excluded, never repaired."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# --------------------------------------------------------------------------
# Path 1: the printed cell
# --------------------------------------------------------------------------

def parse_printed(raw: Any) -> Fraction:
    """Parse a printed amount exactly.

    Accepts ``59,427``, ``2,368.4``, ``(1,234)`` for a loss, and a leading
    minus.  An em dash, empty string or ``None`` is a refusal: the cell prints
    no number.
    """
    if raw is None:
        raise Refusal("empty_cell", "no printed amount")
    text = str(raw).strip()
    if text in {"", "-", "\u2014", "\u2013", "n/a", "N/A"}:
        raise Refusal("empty_cell", f"printed text {text!r} carries no amount")

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    text = text.replace(",", "").replace("$", "").strip()
    if text.startswith("-"):
        negative = not negative
        text = text[1:].strip()
    try:
        value = Fraction(Decimal(text))
    except (InvalidOperation, ValueError) as exc:
        raise Refusal("unparsable_cell", f"{raw!r}") from exc
    return -value if negative else value


def printed_value(raw: Any, scale_exponent: int) -> Fraction:
    """Return the printed amount at full unit, from its printed scale."""
    if not isinstance(scale_exponent, int):
        raise Refusal("scale_unresolved", f"scale {scale_exponent!r} is not an integer")
    return parse_printed(raw) * (10 ** scale_exponent)


# --------------------------------------------------------------------------
# Path 2: the XBRL fact
# --------------------------------------------------------------------------

def select_fact(
    facts: Iterable[dict[str, Any]],
    *,
    tag: str,
    accession: str,
    end: str,
    unit: str = USD,
) -> Fraction:
    """Select exactly one consolidated fact for (tag, accession, end, unit).

    More than one distinct value is a refusal.  This is the dimensional-fact
    case: the same tag appears once per segment.  A single implementation must
    not choose between them with the answer in hand.
    """
    rows = [
        row
        for row in facts
        if row.get("tag") == tag
        and row.get("accn") == accession
        and row.get("end") == end
        and row.get("unit") == unit
    ]
    if not rows:
        raise Refusal("fact_absent", f"{tag} {accession} {end} {unit}")
    values = {Fraction(row["val"]) for row in rows}
    if len(values) > 1:
        raise Refusal(
            "fact_ambiguous",
            f"{tag} {accession} {end} has {len(values)} distinct values",
        )
    return values.pop()


# --------------------------------------------------------------------------
# Derivation rules
# --------------------------------------------------------------------------

def percentage_change(current: Fraction, prior: Fraction) -> Fraction:
    """Exact percentage change, in percent, not a ratio."""
    if prior == 0:
        raise Refusal("zero_denominator", "prior value is zero")
    if prior < 0:
        raise Refusal("negative_denominator", f"prior value is {prior}")
    return (current - prior) * 100 / prior


def ratio_percent(part: Fraction, whole: Fraction) -> Fraction:
    """Exact ratio in percent, for margins and segment shares."""
    if whole == 0:
        raise Refusal("zero_denominator", "denominator is zero")
    if whole < 0:
        raise Refusal("negative_denominator", f"denominator is {whole}")
    return part * 100 / whole


def round_half_up_2dp(value: Fraction) -> str:
    """Render a Fraction to two decimals, half away from zero, exactly.

    The convention is explicit: -1.235 renders as -1.24 and -0.004 as "0.00".
    Python's built-in round is half-to-even and must not be used here.
    """
    scaled = value * 100
    negative = scaled < 0
    magnitude = -scaled if negative else scaled
    whole, remainder = divmod(magnitude.numerator, magnitude.denominator)
    if 2 * remainder >= magnitude.denominator:
        whole += 1
    sign = "-" if negative and whole else ""
    return f"{sign}{whole // 100}.{whole % 100:02d}"


def agree(printed: Fraction, xbrl: Fraction, tolerance: Fraction = Fraction(0)) -> bool:
    """The gold rule: exact equality, or a declared printed-unit tolerance."""
    return abs(printed - xbrl) <= tolerance


# --------------------------------------------------------------------------
# Question-level derivation, against committed fixture records
# --------------------------------------------------------------------------

def facts_for(facts: dict[str, list[dict[str, Any]]], cik: str) -> list[dict[str, Any]]:
    key = str(cik).zfill(10)
    if key not in facts:
        raise Refusal("unknown_issuer", key)
    return facts[key]


def derive_lookup(question: dict[str, Any], facts: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Derive one level question from both paths and require agreement."""
    if question.get("gold_class") != "xbrl_verified":
        raise Refusal("not_a_lookup", str(question.get("gold_class")))
    printed = question["review"]["printed"]
    refs = question.get("xbrl") or []
    if len(refs) != 1:
        raise Refusal("wrong_arity", f"lookup has {len(refs)} XBRL refs")

    by_print = printed_value(printed["raw"], printed["scale_exponent"])
    by_xbrl = select_fact(
        facts_for(facts, question["issuer_cik"]),
        tag=refs[0]["tag"],
        accession=question["accession"],
        end=refs[0]["end"],
    )
    if not agree(by_print, by_xbrl):
        raise Refusal(
            "gold_inconsistent",
            f"{question['id']}: printed {by_print} != xbrl {by_xbrl}",
        )
    return {
        "id": question["id"],
        "value": by_xbrl,
        "printed_value": by_print,
        "tag": refs[0]["tag"],
        "end": refs[0]["end"],
    }


def derive_percentage_change(
    question: dict[str, Any], facts: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    """Derive one percentage-change question from printed cells and XBRL."""
    if question.get("operator") != "percentage_change":
        raise Refusal("not_arithmetic", str(question.get("operator")))
    printed = question["review"]["printed"]
    refs = question.get("xbrl") or []
    if len(refs) != 2:
        raise Refusal("wrong_arity", f"arithmetic has {len(refs)} XBRL refs")

    current_print = printed_value(printed["raw"], printed["scale_exponent"])
    prior_print = printed_value(printed["prior_raw"], printed["scale_exponent"])
    by_print = percentage_change(current_print, prior_print)

    rows = facts_for(facts, question["issuer_cik"])
    ordered = sorted(refs, key=lambda ref: ref["end"])
    prior = select_fact(
        rows, tag=ordered[0]["tag"], accession=question["accession"], end=ordered[0]["end"]
    )
    current = select_fact(
        rows, tag=ordered[1]["tag"], accession=question["accession"], end=ordered[1]["end"]
    )
    by_xbrl = percentage_change(current, prior)
    if by_print != by_xbrl:
        raise Refusal(
            "gold_inconsistent",
            f"{question['id']}: printed {by_print} != xbrl {by_xbrl}",
        )
    return {"id": question["id"], "value": by_xbrl, "display": round_half_up_2dp(by_xbrl)}


def prove_absent(
    question: dict[str, Any], facts: dict[str, list[dict[str, Any]]], tag: str
) -> dict[str, Any]:
    """Structural absence: no printed cell and no same-accession fact.

    This proves only that the fixed search found nothing.  It does not prove
    that no human could answer the question from another source.
    """
    printed = question["review"]["printed"]
    if printed.get("raw") not in (None, ""):
        raise Refusal("not_absent", f"{question['id']} prints a value")
    rows = [
        row
        for row in facts_for(facts, question["issuer_cik"])
        if row.get("tag") == tag and row.get("accn") == question["accession"]
    ]
    if rows:
        raise Refusal("not_absent", f"{question['id']} has {len(rows)} {tag} fact(s)")
    return {"id": question["id"], "absent": True, "tag": tag}


def load_fixtures(root: Path) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    questions = json.loads((root / "fixtures/answer_semantics/holdout_questions.json").read_text())
    facts = json.loads((root / "fixtures/answer_semantics/holdout_facts.json").read_text())
    return questions["questions"], facts["facts"]


def main() -> int:
    root = Path(__file__).resolve().parents[3]
    questions, facts = load_fixtures(root)

    derived = 0
    for question in questions:
        if question.get("gold_class") == "xbrl_verified":
            if question.get("operator") == "percentage_change":
                result = derive_percentage_change(question, facts)
                print(f"{result['id']} change%={result['display']}")
            else:
                result = derive_lookup(question, facts)
                print(f"{result['id']} value={result['value']}")
            derived += 1
        else:
            result = prove_absent(question, facts, "GrossProfit")
            print(f"{result['id']} absent={result['tag']}")
    print(f"derived {derived} answerable items mechanically; none reconciled")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
