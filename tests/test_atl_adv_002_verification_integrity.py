"""ATL-ADV-002 D3 acceptance tests: statement and filing-identity integrity.

These tests use the existing offline synthetic fixture helpers. Negative tests
must fail on the unfixed base by assertion: the old verifier ignores the
statement and filing binding and returns ``verified``.
"""

from __future__ import annotations

import copy
import hashlib
import html
import importlib
import json
import re
from decimal import Decimal
from typing import Any

import pytest

from atlas.research import claims as claim_contract
from atlas.research.memo import (
    integrity_report,
    render_html,
    render_json,
    render_markdown,
)
from test_phase9_3_research_memo import (
    CUTOFF,
    ISSUER,
    _analysis,
    _by_key,
    _claims,
    _evidence,
    _memo,
    _seed,
)

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
LABEL = re.compile(r"_\[(?P<claim_type>[a-z_]+), (?P<outcome>[a-z_]+)\]_$")


def _numbers(line: str) -> list[Decimal]:
    return [
        Decimal(token.replace(",", ""))
        for token in NUMBER.findall(DATE.sub(" ", line))
    ]


def _codes(result: dict[str, Any]) -> set[str]:
    return {item["code"] for item in result["verification"]["diagnostics"]}


def _memo_with_claim_section(db, claims: list[dict[str, Any]]) -> dict[str, Any]:
    memo = _memo(db, claims=claims)
    memo["claims"] = claims
    memo["sections"] = [{
        "id": "financial_summary",
        "title": "Financial summary",
        "claim_ids": [claim["claim_id"] for claim in claims],
        "items": [],
        "notes": [],
    }]
    return memo


def _correct_filing_binding() -> dict[str, Any]:
    """The filing identity of fixture evidence ``EVD-1``, built explicitly."""

    return {
        "issuer_id": ISSUER,
        "evidence_id": "EVD-1",
        "accession_number": "0000320193-24-000001",
        "form_type": "10-Q",
        "filed_date": "2024-05-01",
        "period_start": "2024-01-01",
        "period_end": "2024-03-31",
        "concept": "revenue",
        "unit": "USD",
        "currency": "USD",
        "content_hash": "hash-EVD-1",
        "availability_time": "2024-05-01T16:05:12Z",
    }


# ------------------------------------------------------- D3-T1 statement value
def test_d3_t1_fabricated_statement_value_is_refused_and_not_rendered_verified(db):
    """D3-T1: a statement number that differs from the verified value refuses."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    claim["statement"] = (
        "Net income was 9,999,999,999.00 USD for period 2024-03-31."
    )
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T1: fabricated statement value was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"statement_value_mismatch"}, (
        f"D3-T1: expected exactly statement_value_mismatch, got "
        f"{result['verification']['diagnostics']}"
    )

    rendered = render_markdown(_memo_with_claim_section(db, [result]))
    rendered_lines = [
        line for line in rendered.splitlines()
        if line.startswith("- ") and "9,999,999,999.00" in line
    ]
    assert len(rendered_lines) == 1
    assert not rendered_lines[0].endswith(", verified]_"), (
        f"D3-T1: fabricated statement rendered as verified: {rendered_lines[0]!r}"
    )


# ---------------------------------------------------- D3-T2 value tokenisation
def test_d3_t2a_multiple_financial_numbers_are_refused(db):
    """D3-T2a: more than one distinct number after date removal refuses."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    claim["statement"] = (
        "Net income was 20,000,000.00 USD and 30,000,000.00 USD "
        "for period 2024-03-31."
    )
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T2a: multiple statement numbers were accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"statement_multiple_values"}, (
        f"D3-T2a: expected exactly statement_multiple_values, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t2b_statement_without_a_financial_number_is_refused(db):
    """D3-T2b: a required number that cannot be extracted refuses."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    claim["statement"] = "Net income was reported in USD for period 2024-03-31."
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T2b: unparseable statement was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"statement_unparseable"}, (
        f"D3-T2b: expected exactly statement_unparseable, got "
        f"{result['verification']['diagnostics']}"
    )


# ------------------------------------------------------------- D3-T3 unit/period
@pytest.mark.parametrize(
    "statement",
    [
        "Net income was 20,000,000.00 for period 2024-03-31.",
        "Net income was 20,000,000.00 EUR for period 2024-03-31.",
        "Net income was 20,000,000.00 USD per share for period 2024-03-31.",
    ],
    ids=["absent-unit", "currency-conflict", "different-unit-token"],
)
def test_d3_t3a_statement_unit_absent_or_conflicting_is_refused(db, statement):
    """D3-T3a: the required full claim unit must appear and no other unit may."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    claim["statement"] = statement
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T3a: wrong statement unit was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"statement_unit_mismatch"}, (
        f"D3-T3a: expected exactly statement_unit_mismatch, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t3b_statement_date_conflicting_with_period_end_is_refused(db):
    """D3-T3b: a statement ISO date must equal the bound period end."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    claim["statement"] = (
        "Net income was 20,000,000.00 USD for period 2023-03-31."
    )
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T3b: conflicting statement period was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"statement_period_mismatch"}, (
        f"D3-T3b: expected exactly statement_period_mismatch, got "
        f"{result['verification']['diagnostics']}"
    )


@pytest.mark.parametrize(
    "statement",
    [None, "", "   ", 123, {"text": "Net income was 20,000,000.00 USD."}],
    ids=["null", "empty", "whitespace", "non-string-number", "non-string-object"],
)
def test_d3_t3c_missing_statement_is_refused(db, statement):
    """D3-T3c: absent, null, empty or non-string statement refuses."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    if statement is None:
        claim.pop("statement", None)
    else:
        claim["statement"] = statement
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T3c: missing statement was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"statement_missing"}, (
        f"D3-T3c: expected exactly statement_missing, got "
        f"{result['verification']['diagnostics']}"
    )


# ------------------------------------------------------- D3-T4 filing identity
def test_d3_t4a_missing_filing_identity_binding_is_refused(db):
    """D3-T4a: a cited evidence row without an explicit filing binding refuses."""

    _seed(db)
    claim = _by_key(_claims(db), "revenue")
    claim.pop("filing_binding", None)
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T4a: missing filing identity binding was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"filing_identity_missing"}, (
        f"D3-T4a: expected exactly filing_identity_missing, got "
        f"{result['verification']['diagnostics']}"
    )


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("accession_number", "0000000000-00-000000"),
        ("form_type", "10-K"),
        ("filed_date", "2024-05-02"),
        ("period_start", "2024-01-02"),
        ("period_end", "2024-03-30"),
        ("concept", "net_income"),
        ("unit", "EUR"),
        ("currency", "EUR"),
        ("content_hash", "hash-not-EVD-1"),
        ("evidence_id", "EVD-2"),
        ("issuer_id", "ISS-CIK9999999999"),
        ("availability_time", "2024-05-02T00:00:00Z"),
    ],
)
def test_d3_t4b_mismatched_filing_identity_binding_is_refused(db, field, bad_value):
    """D3-T4b: any bound filing field that differs from stored evidence refuses."""

    _seed(db)
    claim = _by_key(_claims(db), "revenue")
    binding = _correct_filing_binding()
    binding[field] = bad_value
    claim["filing_binding"] = binding
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T4b: mismatched filing binding field {field!r} was accepted: "
        f"outcome {outcome!r}, diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"filing_identity_mismatch"}, (
        f"D3-T4b: expected exactly filing_identity_mismatch for {field!r}, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t4c_multiple_cited_rows_with_different_filing_identity_refuse(db):
    """D3-T4c: multiple cited evidence rows with different identities are ambiguous."""

    _seed(db)
    _evidence(db, evidence_id="EVD-1B", concept="revenue", value="100000000")
    db.execute(
        "UPDATE evidence SET accession_number=?, form_type=?, filed_date=?, "
        "content_hash=? WHERE evidence_id=?",
        ("0000320193-24-000009", "10-K", "2024-05-02", "hash-EVD-1B-amended", "EVD-1B"),
    )
    claim = _by_key(_claims(db), "revenue")
    claim["evidence_ids"] = ["EVD-1", "EVD-1B"]
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T4c: ambiguous filing identity was accepted: outcome {outcome!r}, "
        f"diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"filing_identity_ambiguous"}, (
        f"D3-T4c: expected exactly filing_identity_ambiguous, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t4_derived_input_missing_filing_binding_is_refused(db):
    """D3-T4a for derived claims: every derived input keeps its own filing binding."""

    _seed(db)
    margin = _by_key(_claims(db), "net_margin")
    margin["computation"]["inputs"][0].pop("filing_binding", None)
    result = claim_contract.verify_claim(db, margin)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"filing_identity_missing"}, (
        f"D3-T4a derived: expected exactly filing_identity_missing, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t4_derived_input_mismatched_filing_binding_is_refused(db):
    """D3-T4b for derived claims: an input binding must match its stored row."""

    _seed(db)
    margin = _by_key(_claims(db), "net_margin")
    raw_binding = margin["computation"]["inputs"][0].get("filing_binding")
    assert isinstance(raw_binding, dict), (
        "D3-T4b derived: derived input must carry a filing_binding before mutation"
    )
    binding = dict(raw_binding)
    binding["accession_number"] = "0000000000-00-000000"
    margin["computation"]["inputs"][0]["filing_binding"] = binding
    result = claim_contract.verify_claim(db, margin)
    outcome = result["verification"]["outcome"]
    assert outcome != "verified", (
        f"D3-T4b derived: mismatched input filing binding was accepted: outcome "
        f"{outcome!r}, diagnostics {result['verification']['diagnostics']}"
    )
    assert _codes(result) == {"filing_identity_mismatch"}, (
        f"D3-T4b derived: expected exactly filing_identity_mismatch, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t4_derived_input_ambiguous_filing_identity_is_refused(db):
    """D3-T4c for derived claims: multiple input rows with different identities refuse."""

    _seed(db)
    _evidence(db, evidence_id="EVD-1B", concept="revenue", value="100000000")
    db.execute(
        "UPDATE evidence SET accession_number=?, form_type=?, filed_date=?, "
        "content_hash=? WHERE evidence_id=?",
        ("0000320193-24-000009", "10-K", "2024-05-02", "hash-EVD-1B-amended", "EVD-1B"),
    )
    margin = _by_key(_claims(db), "net_margin")
    for entry in margin["computation"]["inputs"]:
        if entry["key"] == "revenue":
            entry["evidence_ids"] = ["EVD-1", "EVD-1B"]
    result = claim_contract.verify_claim(db, margin)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"filing_identity_ambiguous"}, (
        f"D3-T4c derived: expected exactly filing_identity_ambiguous, got "
        f"{result['verification']['diagnostics']}"
    )


def test_d3_t4_mutated_filing_binding_does_not_render_verified(db):
    """D3 3.2.5: mutating a verified claim's filing binding removes verified rendering."""

    _seed(db)
    claim = _by_key(_claims(db), "revenue")
    claim = claim_contract.verify_claim(db, claim)
    assert claim["verification"]["outcome"] == "verified"
    assert isinstance(claim.get("filing_binding"), dict), (
        "D3-T4: a verified observed fact must carry its filing binding"
    )
    claim["filing_binding"] = dict(claim["filing_binding"])
    claim["filing_binding"]["accession_number"] = "0000000000-00-000000"
    memo = _memo_with_claim_section(db, [claim])
    rendered = render_markdown(memo)
    claim_lines = [
        line for line in rendered.splitlines()
        if line.startswith("- ") and "Revenue was" in line
    ]
    assert len(claim_lines) == 1
    assert not claim_lines[0].endswith(", verified]_"), (
        f"D3-T4: mutated filing binding still rendered verified: {claim_lines[0]!r}"
    )
    payload = json.loads(render_json(memo))
    rendered_claim = next(
        item for item in payload["memo"]["claims"]
        if item["claim_id"] == claim["claim_id"]
    )
    assert rendered_claim["verification"]["outcome"] != "verified", (
        "D3-T4: mutated filing binding kept a verified outcome in JSON"
    )
    assert rendered_claim["verification"]["requires_review"] is True, (
        "D3-T4: mutated filing binding did not require review in JSON verification"
    )
    assert rendered_claim["requires_review"] is True, (
        "D3-T4: mutated filing binding kept top-level requires_review false in JSON"
    )


def test_d3_t4_missing_filing_digest_fails_closed_after_binding_mutation(db):
    """D3 3.2.5: absent filing_identity_sha256 must fail closed, not skip the check."""

    _seed(db)
    claim = _by_key(_claims(db), "revenue")
    claim = claim_contract.verify_claim(db, claim)
    assert claim["verification"]["outcome"] == "verified"
    assert claim["verification"].get("filing_identity_sha256"), (
        "D3-T4: verified observed fact must record filing_identity_sha256"
    )
    claim["verification"].pop("filing_identity_sha256")
    claim["filing_binding"] = dict(claim["filing_binding"])
    claim["filing_binding"]["accession_number"] = "0000000000-00-000000"
    assert claim_contract.verified_state_matches(claim) is False, (
        "D3-T4: verified claim without filing_identity_sha256 skipped the filing check"
    )
    memo = _memo_with_claim_section(db, [claim])
    rendered = render_markdown(memo)
    claim_lines = [
        line for line in rendered.splitlines()
        if line.startswith("- ") and "Revenue was" in line
    ]
    assert len(claim_lines) == 1
    assert not claim_lines[0].endswith(", verified]_"), (
        f"D3-T4: missing filing digest still rendered verified: {claim_lines[0]!r}"
    )
    payload = json.loads(render_json(memo))
    rendered_claim = next(
        item for item in payload["memo"]["claims"]
        if item["claim_id"] == claim["claim_id"]
    )
    assert rendered_claim["verification"]["outcome"] != "verified", (
        "D3-T4: missing filing digest kept a verified outcome in JSON"
    )
    assert rendered_claim["requires_review"] is True, (
        "D3-T4: missing filing digest kept top-level requires_review false in JSON"
    )


# ------------------------------------------------------------- D3-T5 render guard
@pytest.mark.parametrize("mutation", ["statement", "value"])
def test_d3_t5_mutation_after_verification_is_not_rendered_verified(db, mutation):
    """D3-T5: mutate a verified claim without re-verifying; all renderers guard."""

    _seed(db)
    claim = _by_key(_claims(db), "net_income")
    claim = claim_contract.verify_claim(db, claim)
    assert claim["verification"]["outcome"] == "verified"
    original_statement = claim["statement"]
    original_value = claim["value"]

    memo = _memo_with_claim_section(db, [claim])
    memo["sections"] = [{
        "id": "financial_summary",
        "title": "Financial summary",
        "claim_ids": [claim["claim_id"]],
        "items": [{
            "label": original_statement,
            "value": original_value,
            "unit": claim["unit"],
            "outcome": "verified",
        }],
        "notes": [],
    }]

    if mutation == "statement":
        fabricated = "Net income was 9,999,999,999.00 USD for period 2024-03-31."
        claim["statement"] = fabricated
        target = "9,999,999,999.00"
    else:
        claim["value"] = "20000001"
        target = "Net income was"

    markdown = render_markdown(memo)
    claim_lines = [
        line for line in markdown.splitlines()
        if line.startswith("- ") and target in line
    ]
    assert len(claim_lines) == 1, (
        f"D3-T5: expected one rendered claim line for {mutation} mutation, got "
        f"{claim_lines!r}"
    )
    assert not claim_lines[0].endswith(", verified]_"), (
        f"D3-T5: changed {mutation} still rendered verified: {claim_lines[0]!r}"
    )
    assert f"| {claim['claim_id']} | observed_fact | verified |" not in markdown, (
        f"D3-T5: claim register still marks changed {mutation} as verified"
    )

    rendered_html = render_html(memo)
    match = re.search(
        re.escape(html.escape(target)) + r".*?<em>\[observed_fact, (?P<outcome>[a-z_]+)\]</em>",
        rendered_html,
        flags=re.DOTALL,
    )
    assert match is not None, f"D3-T5: changed claim line missing from HTML for {mutation}"
    assert match.group("outcome") != "verified", (
        f"D3-T5: changed {mutation} rendered verified in HTML"
    )

    payload = json.loads(render_json(memo))
    rendered_claim = next(
        item for item in payload["memo"]["claims"]
        if item["claim_id"] == claim["claim_id"]
    )
    assert rendered_claim["verification"]["outcome"] != "verified", (
        f"D3-T5: changed {mutation} kept a verified outcome in JSON"
    )
    assert rendered_claim["requires_review"] is True, (
        f"D3-T5: changed {mutation} kept top-level requires_review false in JSON"
    )
    for section in payload["memo"]["sections"]:
        for item in section.get("items") or []:
            if item.get("label") == original_statement:
                assert item.get("outcome") != "verified", (
                    f"D3-T5: stale verified section item remained in JSON for {mutation}"
                )


# ------------------------------------------------ D3-T6 positive controls/builders
def test_d3_t6a_valid_observed_fact_and_derived_metric_still_verify_and_render(db):
    """D3-T6a: true positive controls pass before and after the fix."""

    _seed(db)
    analysis = _analysis()
    claims = _claims(db, analysis)
    revenue = _by_key(claims, "revenue")
    margin = _by_key(claims, "net_margin")
    assert revenue["verification"]["outcome"] == "verified", (
        f"D3-T6a: valid observed fact regressed: {revenue['verification']}"
    )
    assert margin["verification"]["outcome"] == "verified", (
        f"D3-T6a: valid derived metric regressed: {margin['verification']}"
    )

    memo = _memo(db, analysis, claims=claims)
    memo["sections"] = [{
        "id": "financial_summary",
        "title": "Financial summary",
        "claim_ids": [revenue["claim_id"], margin["claim_id"]],
        "items": [],
        "notes": [],
    }]
    assert memo["integrity"]["dimensions"]["evidence"]["outcome"] == "pass", (
        f"D3-T6a: evidence integrity dimension failed for valid claims: "
        f"{memo['integrity']['dimensions']['evidence']}"
    )

    markdown = render_markdown(memo)
    revenue_lines = [
        line for line in markdown.splitlines()
        if line.startswith("- ") and revenue["statement"] in line
    ]
    margin_lines = [
        line for line in markdown.splitlines()
        if line.startswith("- ") and margin["statement"] in line
    ]
    assert len(revenue_lines) == 1, f"D3-T6a: revenue line count {revenue_lines!r}"
    assert len(margin_lines) == 1, f"D3-T6a: margin line count {margin_lines!r}"
    assert revenue_lines[0].endswith("_[observed_fact, verified]_")
    assert margin_lines[0].endswith("_[derived_financial_metric, verified]_")
    assert _numbers(revenue_lines[0]) == [Decimal(revenue["value"])], (
        f"D3-T6a: rendered revenue value differs from verified value: {revenue_lines[0]!r}"
    )
    assert revenue["unit"] in revenue_lines[0]
    assert _numbers(margin_lines[0]) == [Decimal(margin["value"])], (
        f"D3-T6a: rendered margin value differs from verified value: {margin_lines[0]!r}"
    )

    rendered_html = render_html(memo)
    for claim, claim_type in ((revenue, "observed_fact"), (margin, "derived_financial_metric")):
        needle = (
            f"<li>{html.escape(claim['statement'])} "
            f"<em>[{claim_type}, verified]</em></li>"
        )
        assert rendered_html.count(needle) == 1, (
            f"D3-T6a: expected exactly one verified HTML claim line for "
            f"{claim['key']}, got {rendered_html.count(needle)}"
        )


def test_d3_t6b_model_statements_use_exact_canonical_value_and_full_unit(db):
    """D3-T6b (statement format part): both model branches emit exact value/full unit.

    The authoritative binding part of D3-T6b depends on the D4 binding-record
    contract and is deferred out of this D3-only implementation.
    """

    _seed(db)
    dcf = _by_key(_claims(db), "dcf.value_per_share")
    assert dcf["statement"] == (
        "Compiled FCFF DCF returns value per share = 101.2158 USD per share."
    ), f"D3-T6b: DCF statement is not exact/full-unit: {dcf['statement']!r}"
    assert dcf["verification"]["outcome"] == "verified", (
        f"D3-T6b: valid DCF claim did not verify: {dcf['verification']}"
    )

    institution = _by_key(
        _claims(db, _analysis(institution=True)), "institution.value_per_share"
    )
    assert (
        "returns value_per_share = 295.4643539226478 USD per share."
        in institution["statement"]
    ), f"D3-T6b: institutional statement is not exact/full-unit: {institution['statement']!r}"
    assert institution["verification"]["outcome"] == "verified", (
        f"D3-T6b: valid institutional claim did not verify: {institution['verification']}"
    )

    for claim, claim_type in ((dcf, "model_output"), (institution, "model_output")):
        memo = _memo_with_claim_section(db, [claim])
        markdown = render_markdown(memo)
        lines = [
            line for line in markdown.splitlines()
            if line.startswith("- ") and claim["statement"] in line
        ]
        assert len(lines) == 1, (
            f"D3-T6b: expected one rendered {claim['key']} line, got {lines!r}"
        )
        assert lines[0].endswith(f"_[{claim_type}, verified]_"), (
            f"D3-T6b: valid model line not verified: {lines[0]!r}"
        )
        assert claim["statement"] in lines[0], (
            f"D3-T6b: rendered model line lacks exact statement: {lines[0]!r}"
        )
        assert claim["value"] in lines[0] and claim["unit"] in lines[0]


# ----------------------------------------- adversarial controls and cross-cutting
def test_adversarial_internal_consistency_does_not_override_stored_evidence(db):
    """A changed statement that agrees with a changed claim value still fails evidence."""

    _seed(db)
    claim = _by_key(_claims(db), "revenue")
    claim["value"] = "999999999"
    claim["statement"] = "Revenue was 999999999 USD for period 2024-03-31."
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        "adversarial value substitution was accepted because claim and statement agreed"
    )
    assert "value_mismatch" in _codes(result), (
        f"expected value_mismatch against stored evidence, got "
        f"{result['verification']['diagnostics']}"
    )


def test_model_output_statement_requires_full_unit_and_matching_value(db):
    """D3 applies statement verification to model_output claims too."""

    _seed(db)
    claim = _by_key(_claims(db), "dcf.value_per_share")
    claim = claim_contract.verify_claim(db, claim)
    assert claim["verification"]["outcome"] == "verified"

    unit_swapped = json.loads(json.dumps(claim))
    unit_swapped["statement"] = (
        "Compiled FCFF DCF returns value per share = 101.2158 USD."
    )
    unit_result = claim_contract.verify_claim(db, unit_swapped)
    assert unit_result["verification"]["outcome"] != "verified"
    assert _codes(unit_result) == {"statement_unit_mismatch"}, (
        f"expected statement_unit_mismatch for bare USD, got "
        f"{unit_result['verification']['diagnostics']}"
    )

    value_swapped = json.loads(json.dumps(claim))
    value_swapped["statement"] = (
        "Compiled FCFF DCF returns value per share = 999.99 USD per share."
    )
    value_result = claim_contract.verify_claim(db, value_swapped)
    assert value_result["verification"]["outcome"] != "verified"
    assert _codes(value_result) == {"statement_value_mismatch"}, (
        f"expected statement_value_mismatch for changed model statement, got "
        f"{value_result['verification']['diagnostics']}"
    )


def test_valid_claim_records_statement_and_filing_verification_identity(db):
    """Positive post-fix control: verified claims record statement and filing digests."""

    _seed(db)
    claim = _by_key(_claims(db), "revenue")
    assert claim["verification"]["outcome"] == "verified", (
        f"valid claim not verified: {claim['verification']}"
    )
    verification = claim["verification"]
    assert verification.get("statement_sha256") == hashlib.sha256(
        claim["statement"].encode("utf-8")
    ).hexdigest()
    assert verification.get("verified_value") == claim["value"]
    assert verification.get("verified_unit") == claim["unit"]
    assert verification.get("filing_identity") == claim["filing_binding"]
    assert verification.get("filing_identity_sha256") == hashlib.sha256(
        json.dumps(
            claim["filing_binding"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def test_no_failed_check_without_diagnostic_and_requires_review_on_refusal(db):
    """Cross-cutting: failed checks carry diagnostics; refusals require review."""

    _seed(db)
    mutations = [
        "Net income was 9,999,999,999.00 USD for period 2024-03-31.",
        "Net income was 20,000,000.00 USD and 30,000,000.00 USD for period 2024-03-31.",
        "Net income was reported in USD for period 2024-03-31.",
    ]
    for statement in mutations:
        claim = _by_key(_claims(db), "net_income")
        claim["statement"] = statement
        result = claim_contract.verify_claim(db, claim)
        verification = result["verification"]
        failed_checks = [check for check in verification["checks"] if not check["passed"]]
        if failed_checks:
            assert verification["diagnostics"], (
                f"failed checks without diagnostics: {failed_checks}"
            )
        if verification["outcome"] != "verified":
            assert verification["requires_review"] is True, (
                f"non-verified factual claim did not require review: {verification}"
            )
            assert result["requires_review"] is True
        for diagnostic in verification["diagnostics"]:
            assert diagnostic.get("code") and diagnostic.get("detail"), (
                f"diagnostic lacks code/detail: {diagnostic}"
            )


# --------------------------------------------------------- D4 acceptance tests
def _open_binding():
    import atlas.research.claims  # existing module; import succeeds on reproduction base
    module = None
    try:
        module = importlib.import_module("atlas.research.output_binding")
    except ModuleNotFoundError:
        module = None
    assert module is not None, "atlas.research.output_binding API is absent on reproduction base"
    assert hasattr(module, "create_model_output_binding"), \
        "create_model_output_binding API is absent on reproduction base"
    assert callable(getattr(module, "create_model_output_binding", None)), \
        "create_model_output_binding API is absent on reproduction base"
    return module


def _drop_binding_trigger(db, event):
    db.execute(f"DROP TRIGGER trg_model_output_binding_no_{event}")


def _model_claim(db):
    _seed(db)
    return copy.deepcopy(_by_key(_claims(db), "dcf.value_per_share"))


def test_d4_t1_value_swap_with_audit_metadata_kept(db):
    _open_binding()
    claim = _model_claim(db)
    claim["value"] = "999.99"
    claim["statement"] = "Compiled FCFF DCF returns value per share = 999.99 USD per share."
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_value_mismatch"}


def test_d4_t2_missing_binding_record_no_claim_binding(db):
    _open_binding()
    _seed(db)
    _drop_binding_trigger(db, "delete")
    db.connection.execute("DELETE FROM model_output_binding")
    claim = _by_key(_claims(db), "dcf.value_per_share")
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_missing"}


def test_d4_t3_fingerprint_mismatch(db):
    _open_binding()
    claim = _model_claim(db)
    claim["model"]["fingerprint"] = "FP-OTHER"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_fingerprint_mismatch"}


def test_d4_t4a_audited_output_absent(db):
    _open_binding()
    claim = _model_claim(db)
    binding_id = claim["binding_ref"]["binding_id"]
    _drop_binding_trigger(db, "update")
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    payload = json.loads(row["payload_json"])
    payload.pop("audited_output_ref")
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False), binding_id),
    )
    claim["model"].pop("audited_output_ref", None)
    claim["binding_ref"].pop("audited_output_ref", None)
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_output_missing"}, result["verification"]["diagnostics"]


def test_d4_t4b_bound_exact_value_differs(db):
    _open_binding()
    claim = _model_claim(db)
    claim["value"] = "999.99"
    claim["statement"] = "Compiled FCFF DCF returns value per share = 999.99 USD per share."
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_value_mismatch"}


def test_d4_t5a_binding_record_modified(db):
    _open_binding()
    claim = _model_claim(db)
    binding_id = claim["binding_ref"]["binding_id"]
    _drop_binding_trigger(db, "update")
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    original = json.loads(row["payload_json"])
    payload = dict(original)
    payload["producer"] = "altered.producer"
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
        (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False), binding_id),
    )
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}, result["verification"]["diagnostics"]
    # Altered binding_sha256 column/payload binding also refuses with exactly binding_modified.
    restored = dict(original)
    db.connection.execute(
        "UPDATE model_output_binding SET payload_json = ?, binding_sha256 = ? WHERE binding_id = ?",
        (json.dumps(restored, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
         "0" * 64, binding_id))
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "unsupported"
    assert _codes(result) == {"binding_modified"}


def test_d4_t5b_in_place_update_or_delete_rejected(db):
    _open_binding()
    claim = _model_claim(db)
    binding_id = claim["binding_ref"]["binding_id"]
    from atlas.core.errors import StorageError
    with pytest.raises(StorageError) as updated:
        db.execute("UPDATE model_output_binding SET producer = 'x' WHERE binding_id = ?", (binding_id,))
    assert updated.value.code == "storage_error"
    assert updated.value.message == "integrity violation: binding_immutable"
    with pytest.raises(StorageError) as deleted:
        db.execute("DELETE FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    assert deleted.value.message == "integrity violation: binding_immutable"
    assert db.query_one("SELECT binding_id FROM model_output_binding WHERE binding_id = ?", (binding_id,))


def test_d4_t6a_missing_or_unsupported_schema_refuses(db):
    _open_binding()
    claim = _model_claim(db)
    binding_id = claim["binding_ref"]["binding_id"]
    _drop_binding_trigger(db, "update")
    row = db.query_one("SELECT * FROM model_output_binding WHERE binding_id = ?", (binding_id,))
    original = json.loads(row["payload_json"])
    cases = []
    missing_schema = dict(original)
    missing_schema.pop("schema")
    cases.append(missing_schema)
    missing_version = dict(original)
    missing_version.pop("binding_version")
    cases.append(missing_version)
    unsupported = dict(original)
    unsupported["binding_version"] = 2
    cases.append(unsupported)
    bool_version = dict(original)
    bool_version["binding_version"] = True
    cases.append(bool_version)
    unknown_schema = dict(original)
    unknown_schema["schema"] = "atlas.model_output_binding.v9"
    cases.append(unknown_schema)
    wrong_type_schema = dict(original)
    wrong_type_schema["schema"] = 123
    cases.append(wrong_type_schema)
    for payload in cases:
        db.connection.execute(
            "UPDATE model_output_binding SET payload_json = ? WHERE binding_id = ?",
            (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
             binding_id),
        )
        result = claim_contract.verify_claim(db, claim)
        assert result["verification"]["outcome"] == "incompatible_model"
        assert _codes(result) == {"binding_schema_unsupported"}, result["verification"]["diagnostics"]


def test_d4_t6b_model_identity_mismatch(db):
    _open_binding()
    original = _model_claim(db)
    for mutate in (
        lambda c: c["model"].__setitem__("name", "different_model"),
        lambda c: c["model"].__setitem__("version", "9.9.9"),
        lambda c: c["model"].__setitem__("compiler_version", None),
        lambda c: c["model"].__setitem__("ir_version", "atlas.fec.ir.v9"),
        lambda c: c["model"].__setitem__("operator_versions", {"other": "1"}),
    ):
        claim = copy.deepcopy(original)
        mutate(claim)
        result = claim_contract.verify_claim(db, claim)
        assert result["verification"]["outcome"] != "verified"
        assert _codes(result) == {"binding_model_mismatch"}, result["verification"]["diagnostics"]


def test_d4_t7a_ambiguous_active_bindings(db):
    _open_binding()
    claim = _model_claim(db)
    from datetime import datetime, timezone
    from test_atl_adv_002_binding_store import create_test_fixture_binding
    audit = db.query_one(
        "SELECT audit_id, run_id FROM model_audit WHERE audit_id = ?",
        (claim["model"]["audit_id"],),
    )
    create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"],
        clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc),
    )
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_ambiguous"}


def test_d4_t7b_conflicting_active_bindings(db):
    module = _open_binding()
    claim = _model_claim(db)
    row = db.query_one(
        "SELECT * FROM model_output_binding WHERE binding_id = ?",
        (claim["binding_ref"]["binding_id"],),
    )
    payload = json.loads(row["payload_json"])
    payload.pop("binding_sha256", None)
    payload.pop("binding_id", None)
    payload["model_version"] = "9.9.9"
    payload["created_at"] = "2024-07-02T00:00:00Z"
    digest = module.sha256_json(payload)
    payload["binding_sha256"] = digest
    payload["binding_id"] = "MOB-" + digest[:32]
    db.execute(
        "INSERT INTO model_output_binding (binding_id, schema, binding_version, issuer_id, "
        "claim_key, claim_type, output_key, output_name, run_id, audit_id, security_id, "
        "binding_sha256, supersedes_binding_id, supersession_reason, created_at, producer, "
        "payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (payload["binding_id"], payload["schema"], 1, payload["issuer_id"],
         payload["claim_key"], "model_output", payload["output_key"],
         payload["output_name"], row["run_id"], row["audit_id"], None, digest,
         None, None, payload["created_at"], "test.atl_adv_002.fixture",
         module.canonical_json(payload)),
    )
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert "binding_conflict" in _codes(result)


def test_d4_t8_audit_failure(db):
    module = _open_binding()
    from test_phase9_3_research_memo import _seed_binding_fixture
    from test_atl_adv_002_binding_store import create_test_fixture_binding
    from datetime import datetime, timezone
    _seed(db)
    _drop_binding_trigger(db, "delete")
    db.connection.execute("DELETE FROM model_output_binding")
    _seed_binding_fixture(
        db, branch="dcf", run_id="RUN-FAIL", fingerprint="FP-FAIL",
        model_name="unlevered_fcff_dcf", model_version="1.0.0",
        outputs={"value_per_share": 101.2158, "equity_value": 2.0,
                 "enterprise_value": 3.0, "pv_terminal": 1.5},
        operator_versions={"dcf.model": "1.0.0"},
        assumption_ids=["horizon", "wacc"],
        verdict="not_economically_robust", passed=False, insert_binding=False,
    )
    # Replace the fixture rows with the approved test-local fixture writer.
    db.connection.execute("DELETE FROM model_output_binding")
    audit = db.query_one("SELECT audit_id, run_id FROM model_audit WHERE run_id = 'RUN-FAIL'")
    fixture = create_test_fixture_binding(
        db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
        run_id=audit["run_id"], audit_id=audit["audit_id"],
        clock=lambda: datetime(2024, 7, 1, tzinfo=timezone.utc))
    assert fixture["producer"] == "test.atl_adv_002.fixture"
    claim = copy.deepcopy(_by_key(_claims(db), "dcf.value_per_share"))
    claim["model"]["arithmetic_valid"] = True
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_audit_failed"}
    # Separate production refusal enters through the authorized equity.py call site.
    from atlas.research import equity
    assert hasattr(equity, "create_equity_binding"), (
        "authorized equity.py binding call site is absent")
    writer_rows_before = db.query_one(
        "SELECT COUNT(*) AS n FROM model_output_binding WHERE run_id = 'RUN-FAIL' "
        "AND producer = ?", (module.PRODUCER,))["n"]
    with pytest.raises(module.BindingAuthorityError) as refused:
        equity.create_equity_binding(
            db, issuer_id=ISSUER, claim_key="dcf.value_per_share",
            run_id=audit["run_id"], audit_id=audit["audit_id"],
            clock=lambda: datetime(2024, 7, 2, tzinfo=timezone.utc))
    assert refused.value.code == "binding_authority_failed"
    assert refused.value.reason == "audit_not_passing"
    writer_rows_after = db.query_one(
        "SELECT COUNT(*) AS n FROM model_output_binding WHERE run_id = 'RUN-FAIL' "
        "AND producer = ?", (module.PRODUCER,))["n"]
    assert writer_rows_after == writer_rows_before == 0


def test_d4_t9_claim_only_binding_not_authoritative(db):
    _open_binding()
    claim = _model_claim(db)
    _drop_binding_trigger(db, "delete")
    db.connection.execute(
        "DELETE FROM model_output_binding WHERE binding_id = ?",
        (claim["binding_ref"]["binding_id"],),
    )
    claim["binding"] = {"binding_id": "MOB-" + "x" * 32}
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_not_authoritative"}


def test_d4_t10_institutional_value_swap(db):
    _open_binding()
    _seed(db)
    claim = copy.deepcopy(_by_key(_claims(db, _analysis(institution=True)),
                                 "institution.value_per_share"))
    assert claim["verification"]["outcome"] == "verified"
    original = claim["value"]
    claim["value"] = "1"
    claim["statement"] = claim["statement"].replace(original, "1")
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified"
    assert _codes(result) == {"binding_value_mismatch"}


def test_d4_t11a_positive_control(tmp_path_factory):
    _open_binding()
    from test_phase9_3_research_memo import _real_memo, phase9 as phase9_fixture
    phase9 = next(phase9_fixture.__wrapped__(tmp_path_factory))
    memo_dcf = _real_memo(phase9, "d4-t11a-dcf")
    dcf = _by_key(memo_dcf["claims"], "dcf.value_per_share")
    memo_bank = _real_memo(phase9, "d4-t11a-bank", ticker="JPM")
    bank = _by_key(memo_bank["claims"], "institution.value_per_share")
    assert dcf["verification"]["outcome"] == "verified"
    assert bank["verification"]["outcome"] == "verified"
    assert dcf["value"] and dcf["unit"] == "USD per share"
    assert bank["value"] and bank["unit"] == "USD per share"
    observed = _by_key(memo_dcf["claims"], "revenue")
    assert observed["verification"]["outcome"] == "verified"
    for memo, claim, suffix in ((memo_dcf, dcf, "_[model_output, verified]_"),
                                (memo_bank, bank, "_[model_output, verified]_"),
                                (memo_dcf, observed, "_[observed_fact, verified]_")):
        lines = [line for line in render_markdown(memo).splitlines()
                 if line.startswith("- ") and claim["statement"] in line]
        assert len(lines) == 1
        assert lines[0].endswith(suffix)


def test_d4_t11b_model_claims_after_fix(db):
    _open_binding()
    _seed(db)
    claim = _by_key(_claims(db), "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"
    verification = claim["verification"]
    for field in ("binding_id", "binding_sha256", "model_fingerprint", "run_id",
                  "audited_output_ref", "audit_id", "audit_verdict"):
        assert verification.get(field), field
    assert claim["value"] in claim["statement"] and claim["unit"] in claim["statement"]
    memo = _memo_with_claim_section(db, [claim])
    lines = [line for line in render_markdown(memo).splitlines()
             if line.startswith("- ") and claim["statement"] in line]
    assert len(lines) == 1 and lines[0].endswith("_[model_output, verified]_")


def test_model_output_value_swap_must_change_verification(db):
    """Attack 4: replace a model output value and keep the audit metadata.

    ``model_output`` verification checks the model name, version, compiler, arithmetic flag
    and assumption list. It never compares ``value`` with a recorded model output.

    The assertion requires a non-verified outcome plus a diagnostic about the value, the
    recorded output or the fingerprint. A diagnostic in that category is not proof that the
    value is bound to an audited output; it is evidence that the failure is reported in the
    right category.
    """
    _seed(db)
    claim = _by_key(_claims(db), "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"

    claim["value"] = "999.99"
    claim["statement"] = "Compiled FCFF DCF returns value per share = 999.99 USD."
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    correspondence = [
        item for item in result["verification"]["diagnostics"]
        if item["code"] in {"value_mismatch", "model_output_mismatch", "model_fingerprint_mismatch"}
        or any(word in item.get("detail", "").lower() for word in ("output", "fingerprint", "value"))
    ]
    assert outcome != "verified" and correspondence, (
        "a model-output value is replaced without a correspondence diagnostic: outcome "
        f"{outcome!r}, diagnostics {result['verification']['diagnostics']}"
    )


def test_d4_t13_production_integration(tmp_path_factory):
    module = _open_binding()
    from test_phase9_3_research_memo import _real_memo, phase9 as phase9_fixture
    phase9 = next(phase9_fixture.__wrapped__(tmp_path_factory))
    memo = _real_memo(phase9, "d4-t13-production")
    claim = _by_key(memo["claims"], "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"
    rows = phase9.query(
        "SELECT binding_id FROM model_output_binding WHERE producer = ?", (module.PRODUCER,)
    )
    assert rows
    all_rows = phase9.query("SELECT producer FROM model_output_binding")
    assert all_rows and {r["producer"] for r in all_rows} == {module.PRODUCER}
    run = phase9.query_one("SELECT * FROM model_run WHERE run_id = ?",
                           (claim["model"]["run_id"],))
    assert run is not None and run["issuer_id"] == claim["issuer_id"]
    audit = phase9.query_one("SELECT * FROM model_audit WHERE audit_id = ?",
                             (claim["model"]["audit_id"],))
    assert audit is not None and audit["issuer_id"] == claim["issuer_id"]
    assert claim["binding_ref"]["variant"] == "bound"


# R8 section 5.2 exact confirmation node names for the existing positive controls.
def test_d3_t6a_positive_control(db):
    test_d3_t6a_valid_observed_fact_and_derived_metric_still_verify_and_render(db)


def test_d3_t6b_builder_format(db):
    test_d3_t6b_model_statements_use_exact_canonical_value_and_full_unit(db)
