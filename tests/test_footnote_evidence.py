"""ATL-FIX-002: footnoted numerical evidence and controlled qualification.

Every filing fragment in this module is a **synthetic** test fixture written by the project.
It is not a real filing and carries no real issuer data. The tests pin the difference between
the printed evidence (including its footnote markers), the parsed number, the unit/scale, the
referenced footnote content, and whether that evidence supports an unqualified answer.
"""

from __future__ import annotations

import copy
from decimal import Decimal
from pathlib import Path

import pytest

from atlas.core.temporal import iso, utcnow
from atlas.research.certificate import build_certificate, fingerprint
from atlas.research.certificate_verify import (
    TrustedEvidence,
    VerificationLevel,
    build_source_manifest,
    parse_printed,
    verify_payload,
)
from atlas.research.financial_answers import FinancialAnswerEngine
from atlas.research.financial_concepts import ConceptResolver, Resolution, bind
from atlas.research.financial_verification import VerificationError, parse_raw
from atlas.research.knowledge import KnowledgeEngine
from atlas.research.table_cells import extract_cells, parse_number
from atlas.storage.db import Database

CUTOFF = "2025-01-01T00:00:00Z"
ISSUER = "ISS-FOOTNOTE-SYNTHETIC"
ACCESSION = "0000000001-24-000777"
NEUTRAL_NOTE = "Reported on the consolidated basis; no adjustment applies."
SCOPE_NOTE = "Includes only the North America segment."
SYNTHETIC_MARK = "SYNTHETIC TEST FIXTURE — ATL-FIX-002 — project-authored, no real issuer"


def _synthetic_html(
    *,
    cell: str = "21,690 (a)",
    footnotes: tuple[tuple[str, str], ...] = (("a", NEUTRAL_NOTE),),
    extra_rows: tuple[tuple[str, str], ...] = (),
    footnote_location: str = "row",
    unit_text: str = "($ in millions)",
    row_label: str = "Gross profit",
    column_header: str = "2023",
    statement_title: str = "CONSOLIDATED STATEMENTS OF INCOME",
) -> bytes:
    rows = [
        f"<tr><td>Year ended December 31,</td><td>{column_header}</td><td>2022</td></tr>",
        "<tr><td>Net sales</td><td>48,200</td><td>44,900</td></tr>",
        f"<tr><td>{row_label}</td><td>{cell}</td><td>19,720</td></tr>",
    ]
    for label, value in extra_rows:
        rows.append(f"<tr><td>{label}</td><td>{value}</td><td>15,000</td></tr>")
    if footnote_location == "row":
        for marker, text in footnotes:
            rows.append(f"<tr><td>({marker})</td><td>{text}</td></tr>")
    paragraphs = ""
    if footnote_location == "paragraph":
        paragraphs = "".join(f"<p>({marker}) {text}</p>"
                             for marker, text in footnotes)
    return f"""<!DOCTYPE html><html><head><title>{SYNTHETIC_MARK}</title></head>
<body><p>{SYNTHETIC_MARK}</p>
<p>Item 8. Financial Statements</p>
<p>{statement_title}</p>
<p>{unit_text}</p>
<table>
{''.join(rows)}
</table>
{paragraphs}
</body></html>""".encode("utf-8")


def _ingest(
    *,
    cell: str = "21,690 (a)",
    footnotes: tuple[tuple[str, str], ...] = (("a", NEUTRAL_NOTE),),
    extra_rows: tuple[tuple[str, str], ...] = (),
    footnote_location: str = "row",
    unit_text: str = "($ in millions)",
    row_label: str = "Gross profit",
    column_header: str = "2023",
    statement_title: str = "CONSOLIDATED STATEMENTS OF INCOME",
    path: str | Path = ":memory:",
    issuer: str = ISSUER,
) -> tuple[Database, bytes]:
    html = _synthetic_html(cell=cell, footnotes=footnotes, extra_rows=extra_rows,
                           footnote_location=footnote_location, unit_text=unit_text,
                           row_label=row_label, column_header=column_header,
                           statement_title=statement_title)
    database = Database(path)
    database.migrate()
    now = iso(utcnow())
    database.execute(
        "INSERT INTO source (source_id, name, kind, redistribution, created_at) "
        "VALUES ('sec-edgar','SEC EDGAR','sec_edgar','public_domain',?)", (now,))
    database.execute(
        "INSERT INTO issuer (issuer_id, cik, legal_name, entity_type, is_active, "
        "provenance_source, created_at, updated_at) VALUES (?,?,?,'company',1,'test',?,?)",
        (issuer, "0000000001", "Synthetic Footnote Fixture Corp", now, now))
    KnowledgeEngine(database).ingest_document(
        issuer_id=issuer, accession=ACCESSION, form_type="10-K", html=html,
        filed_date="2024-02-15", acceptance_time="2024-02-15T21:30:00Z",
        period_of_report="2023-12-31", rights="public_domain",
        primary_document_url=f"https://www.sec.gov/Archives/{ACCESSION}.htm")
    return database, html


def _answer(database: Database, *, issuer: str = ISSUER) -> tuple[object, object, dict]:
    engine = KnowledgeEngine(database)
    resolver = ConceptResolver(engine)
    resolution = resolver.resolve(issuer, "gross_profit", "2023", CUTOFF)
    assert resolution.cell is not None, resolution.as_dict()
    binding = bind(resolution, issuer, "gross_profit")
    assert binding is not None
    answer = resolver.answers.lookup_bound(binding, CUTOFF)
    return resolution.cell, binding, answer


def test_footnoted_value_parses_and_preserves_original_text_and_marker() -> None:
    database, _html = _ingest()
    cell, binding, answer = _answer(database)
    assert parse_number("21,690 (a)")[0] == Decimal("21690")
    assert parse_raw("21,690 (a)") == 21690
    assert cell.raw == "21,690 (a)"
    assert cell.value == "21690"
    assert cell.footnotes == ["a"]
    assert cell.footnote_status == "resolved"
    assert cell.interpretation_supported is True
    assert cell.footnote_content == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert binding.raw == "21,690 (a)"
    assert binding.value == "21690"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"
    assert answer["value_exact"] == "21690"
    assert answer["inputs"][0]["raw"] == "21,690 (a)"
    assert answer["inputs"][0]["footnotes"] == ["a"]
    assert answer["inputs"][0]["footnote_content"] == [
        {"marker": "a", "text": NEUTRAL_NOTE}]
    assert answer["evidence"]["rows"][0]["printed_value"] == "21,690 (a)"
    assert answer["evidence"]["rows"][0]["footnote_references"] == ["a"]
    assert answer["evidence"]["footnotes"][0]["content"] == [
        {"marker": "a", "text": NEUTRAL_NOTE}]


def test_footnoted_parenthesised_value_preserves_negative_accounting_sign() -> None:
    database, _html = _ingest(cell="(21,690) (a)")
    cell, binding, answer = _answer(database)
    assert cell.sign_convention == "parentheses_negative"
    assert cell.raw == "(21,690) (a)"
    assert cell.value == "-21690"
    assert binding.value == "-21690"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "-21690.00"
    assert answer["value_exact"] == "-21690"
    assert answer["economic_amount"] == "-21690000000"
    assert answer["inputs"][0]["raw"] == "(21,690) (a)"


def test_footnoted_decimal_value_preserves_precision() -> None:
    database, _html = _ingest(cell="1,234.56 (a)")
    cell, _binding, answer = _answer(database)
    assert cell.value == "1234.56"
    assert answer["outcome"] == "answered"
    assert Decimal(answer["value"]) == Decimal("1234.56")
    assert answer["display_places"] == 2
    assert Decimal(answer["economic_amount"]) == Decimal("1234560000")


def test_footnoted_value_reported_in_millions_applies_scale() -> None:
    database, _html = _ingest(cell="21,690 (a)")
    cell, _binding, answer = _answer(database)
    assert cell.scale == 6
    assert answer["outcome"] == "answered"
    assert answer["unit"] == {"kind": "USD", "scale": 6}
    assert answer["economic_amount"] == "21690000000"
    assert answer["evidence"]["scale"] == 6


def test_multiple_footnote_markers_preserve_every_reference_and_note() -> None:
    database, _html = _ingest(
        cell="21,690 (a)(b)",
        footnotes=(("a", NEUTRAL_NOTE), ("b", "Stated in units of millions.")),
    )
    cell, _binding, answer = _answer(database)
    assert cell.raw == "21,690 (a)(b)"
    assert cell.value == "21690"
    assert cell.footnotes == ["a", "b"]
    assert [entry["marker"] for entry in cell.footnote_content] == ["a", "b"]
    assert answer["outcome"] == "answered"
    assert answer["inputs"][0]["raw"] == "21,690 (a)(b)"
    assert answer["inputs"][0]["footnotes"] == ["a", "b"]
    assert [entry["marker"] for entry in
            answer["inputs"][0]["footnote_content"]] == ["a", "b"]


def test_missing_potentially_material_footnote_causes_controlled_refusal() -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=())
    cell, _binding, answer = _answer(database)
    assert cell.value == "21690"
    assert cell.footnotes == ["a"]
    assert cell.footnote_content == []
    assert cell.footnote_status == "unresolved"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_unresolved"
    reject = answer["context"]["footnotes"][0]
    assert reject["raw"] == "21,690 (a)"
    assert reject["footnote_references"] == ["a"]
    assert reject["footnote_content"] == []
    direct = FinancialAnswerEngine(KnowledgeEngine(database)).lookup(
        ISSUER, CUTOFF, metric="Gross profit", period="2023")
    assert direct["outcome"] == "abstained"
    assert direct["reason"] == "footnote_unresolved"


def test_footnote_changing_reporting_scope_blocks_unqualified_answer() -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", SCOPE_NOTE),))
    cell, _binding, answer = _answer(database)
    assert cell.value == "21690"
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_scope_change"
    reject = answer["context"]["footnotes"][0]
    assert reject["raw"] == "21,690 (a)"
    assert reject["footnote_content"] == [{"marker": "a", "text": SCOPE_NOTE}]


def test_footnote_on_a_different_table_cell_is_not_associated() -> None:
    database, _html = _ingest(
        cell="21,690",
        footnotes=(("a", SCOPE_NOTE),),
        extra_rows=(("Other revenue", "48,200 (a)"),),
    )
    engine = KnowledgeEngine(database)
    engine_cells = FinancialAnswerEngine(engine).cells(ISSUER, CUTOFF)
    gross = next(cell for cell in engine_cells
                 if cell.row_label == "Gross profit" and cell.period == "2023")
    revenue = next(cell for cell in engine_cells
                   if cell.row_label == "Other revenue" and cell.period == "2023")
    assert revenue.footnotes == ["a"]
    assert revenue.footnote_content == [{"marker": "a", "text": SCOPE_NOTE}]
    assert revenue.footnote_status == "qualified"
    assert gross.footnotes == []
    assert gross.footnote_content == []
    assert gross.footnote_status == "none"
    assert gross.interpretation_supported is True
    _cell, _binding, answer = _answer(database)
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"


def test_malformed_numeric_text_is_rejected_not_partially_parsed() -> None:
    database, _html = _ingest(cell="21,690 (a", footnotes=())
    engine = KnowledgeEngine(database)
    cell = next(cell for cell in FinancialAnswerEngine(engine).cells(ISSUER, CUTOFF)
                if cell.row_label == "Gross profit" and cell.period == "2023")
    assert cell.status == "unresolved"
    assert cell.reason == "unparseable"
    assert cell.value is None
    with pytest.raises(VerificationError):
        parse_raw("21,690 (a")
    with pytest.raises(Exception):
        parse_printed("21,690 (unaudited)")
    resolution = ConceptResolver(engine).resolve(ISSUER, "gross_profit", "2023", CUTOFF)
    assert resolution.status == "not_found"
    assert resolution.cell is None


def test_malformed_tampered_binding_is_a_controlled_refusal() -> None:
    import dataclasses

    database, _html = _ingest(cell="21,690")
    engine = KnowledgeEngine(database)
    resolution = ConceptResolver(engine).resolve(ISSUER, "gross_profit", "2023", CUTOFF)
    binding = bind(resolution, ISSUER, "gross_profit")
    assert binding is not None
    tampered = dataclasses.replace(binding, raw="21,690 (a", value="21690")
    answer = FinancialAnswerEngine(engine).lookup_bound(tampered, CUTOFF)
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "input_unverified"


def test_ordinary_unannotated_value_is_unchanged() -> None:
    database, _html = _ingest(cell="21,690", footnotes=())
    cell, binding, answer = _answer(database)
    assert cell.raw == "21,690"
    assert cell.value == "21690"
    assert cell.footnotes == []
    assert cell.footnote_status == "none"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"
    assert answer["inputs"][0]["raw"] == "21,690"
    assert "footnotes" not in answer["inputs"][0]
    assert "footnotes" not in answer["evidence"]
    assert all("Footnote" not in item for item in answer["limitations"])
    again = engine_answer = FinancialAnswerEngine(KnowledgeEngine(database)).lookup_bound(
        binding, CUTOFF)
    assert again["reproducibility_fingerprint"] == answer["reproducibility_fingerprint"]


def test_original_blocker_reproduction_answers_end_to_end() -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", NEUTRAL_NOTE),))
    _cell, binding, answer = _answer(database)
    assert answer["outcome"] == "answered"
    assert binding.raw == "21,690 (a)"
    assert answer["value"] == "21690.00"
    record = database.query_one(
        "SELECT footnotes FROM knowledge_table WHERE table_id = ?", (binding.table_id,))
    assert record["footnotes"] and "(a)" in record["footnotes"]
    assert NEUTRAL_NOTE in record["footnotes"]


def test_footnote_paragraph_after_table_is_associated() -> None:
    database, _html = _ingest(
        cell="21,690 (a)", footnotes=(("a", NEUTRAL_NOTE),), footnote_location="paragraph")
    cell, _binding, answer = _answer(database)
    assert cell.footnote_content == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert answer["outcome"] == "answered"


def test_certificate_retains_original_evidence_and_verification_scope() -> None:
    database, html = _ingest(cell="21,690 (a)")
    _cell, binding, answer = _answer(database)
    document = database.query_one(
        "SELECT sha256, primary_document_url, form_type FROM knowledge_document "
        "WHERE document_id = ?", (binding.document_id,))
    certificate = build_certificate(
        research_question="What was synthetic gross profit in 2023?",
        answer=answer, bindings=[binding], cutoff=CUTOFF,
        source_documents={binding.document_id: dict(document)},
        issuer_identity={"cik": "0000000001", "issuer_name": "Synthetic Footnote Fixture Corp"},
    )
    recorded = certificate["input_bindings"][0]
    assert recorded["raw"] == "21,690 (a)"
    assert recorded["value"] == "21690"
    assert recorded["footnotes"] == ["a"]
    assert recorded["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert recorded["footnote_status"] == "resolved"
    assert recorded["interpretation_supported"] is True
    arithmetic = verify_payload(certificate)
    assert arithmetic["level"] == VerificationLevel.ARITHMETIC_VERIFIED.value
    assert arithmetic["semantic_status"]["footnote_qualification"]["status"] == (
        "declared_only_not_source_verified")
    assert arithmetic["semantic_status"]["footnote_qualification"]["status"] != (
        "supported_with_markers_preserved")
    assert any("Footnote scope" in item and "does not independently verify" in item
               for item in arithmetic["limitations"])

    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})
    sourced = verify_payload(certificate, evidence=evidence)
    assert sourced["level"] == VerificationLevel.SOURCE_VERIFIED.value, sourced["reasons"]
    qualification = sourced["semantic_status"]["footnote_qualification"]
    assert qualification["status"] == "snapshot_verified_association_and_content"
    assert qualification["evidence"] == [{
        "marker": "a", "text": NEUTRAL_NOTE, "location": "table_row:3"}]
    assert any("Footnote scope" in item and "independently reconstructed" in item
               for item in sourced["limitations"])

    stripped = copy.deepcopy(certificate)
    stripped["input_bindings"][0].pop("footnotes")
    stripped["input_bindings"][0].pop("footnote_content")
    body = {key: value for key, value in stripped.items() if key != "certificate_fingerprint"}
    stripped["certificate_fingerprint"] = fingerprint(body)
    invalid = verify_payload(stripped)
    assert invalid["level"] == VerificationLevel.INVALID.value
    assert any("footnote_references" in reason for reason in invalid["reasons"])


@pytest.mark.parametrize("note", [
    "Amounts are stated in millions.",
    "Amounts are expressed as percentages.",
    "Amounts are presented on a per-share basis.",
])
def test_footnote_changing_unit_or_scale_blocks_unqualified_answer(note: str) -> None:
    # Table is printed in thousands, so a note that says millions (or another unit) conflicts.
    database, _html = _ingest(
        unit_text="($ in thousands)",
        footnotes=(("a", note),),
    )
    cell, _binding, answer = _answer(database)
    assert cell.scale == 3
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_qualification"
    assert cell.footnote_content == [{"marker": "a", "text": note}]


def test_footnote_with_compatible_unit_does_not_block_answer() -> None:
    database, _html = _ingest(
        unit_text="($ in thousands)",
        cell="21,690 (a)",
        footnotes=(("a", "Stated in units of thousands of U.S. dollars."),),
    )
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "resolved"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"


@pytest.mark.parametrize("note", [
    "Amounts relate to the year ended December 31, 2022.",
    "Amounts are for the three months ended December 31, 2023.",
    "Amounts are presented on a comparative basis.",
])
def test_footnote_changing_period_blocks_unqualified_answer(note: str) -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", note),))
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_qualification"


def test_footnote_with_compatible_period_does_not_block_answer() -> None:
    database, _html = _ingest(
        cell="21,690 (a)",
        footnotes=(("a", "Amounts are for the year ended December 31, 2023."),),
    )
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "resolved"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"


@pytest.mark.parametrize("note", [
    "Amounts exclude the disposal group.",
    "Exclusion of intercompany balances.",
    "Amounts include discontinued operations.",
    "Included amounts relate to continuing operations.",
    "Amounts other than those shown elsewhere.",
    "Except for the disposal group.",
    "Amounts reflect adjustments and reclassifications.",
    "Accounting policy changes affect this line.",
    "Includes only the North America segment.",
    "Consolidated only; not including subsidiaries.",
])
def test_footnote_scope_inclusion_and_exclusion_qualifiers_are_refused(note: str) -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", note),))
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_scope_change"


@pytest.mark.parametrize("note", [
    "Factory closure costs affect future results.",
    "Management expects this trend to continue.",
    "Reflects the adoption of ASU 2023-01.",
    "Equity method investment balances.",
    "Nominal dollars.",
    "Constant currency presentation.",
    "Inflation-adjusted amounts.",
    "Non-GAAP measure.",
    "Restated for the current presentation.",
    "Reported as adjusted for one item.",
    "Prepared in accordance with U.S. GAAP.",
])
def test_unclassified_or_material_footnote_prose_is_refused(note: str) -> None:
    database, _html = _ingest(cell="21,690 (a)", footnotes=(("a", note),))
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] in {"footnote_qualification", "footnote_scope_change"}


def test_footnote_pointer_only_is_unresolved() -> None:
    database, _html = _ingest(
        cell="21,690 (a)",
        footnotes=(("a", "See the notes to the consolidated financial statements."),),
    )
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "unresolved"
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_unresolved"


def test_incorrect_footnote_association_is_not_fabricated_or_accepted() -> None:
    database, _html = _ingest(
        cell="21,690 (a)",
        footnotes=(("b", SCOPE_NOTE),),
    )
    cell, _binding, answer = _answer(database)
    assert cell.footnotes == ["a"]
    assert cell.footnote_missing == ["a"]
    assert cell.footnote_content == []
    assert cell.footnote_status == "unresolved"
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_unresolved"

    import dataclasses

    database2, _html2 = _ingest(cell="21,690 (a)")
    cell2, binding2, _answer2 = _answer(database2)
    assert cell2.footnote_content == [{"marker": "a", "text": NEUTRAL_NOTE}]
    tampered = dataclasses.replace(
        binding2,
        footnote_content=(({"marker": "a", "text": SCOPE_NOTE}),),
        footnote_status="resolved",
        interpretation_supported=True,
    )
    refused = FinancialAnswerEngine(KnowledgeEngine(database2)).lookup_bound(tampered, CUTOFF)
    assert refused["outcome"] == "abstained"
    assert refused["reason"] in {"input_unverified", "footnote_scope_change"}


def _certificate_for(database: Database, binding: object, answer: dict) -> dict:
    document = database.query_one(
        "SELECT sha256, primary_document_url, form_type FROM knowledge_document "
        "WHERE document_id = ?", (binding.document_id,))
    return build_certificate(
        research_question="What was synthetic gross profit in 2023?",
        answer=answer, bindings=[binding], cutoff=CUTOFF,
        source_documents={binding.document_id: dict(document)},
        issuer_identity={"cik": "0000000001", "issuer_name": "Synthetic Footnote Fixture Corp"},
    )


def _resign(payload: dict) -> dict:
    body = {key: value for key, value in payload.items() if key != "certificate_fingerprint"}
    payload["certificate_fingerprint"] = fingerprint(body)
    return payload


def test_re_fingerprinted_certificate_with_scope_or_unit_note_is_refused() -> None:
    database, html = _ingest(cell="21,690 (a)")
    _cell, binding, answer = _answer(database)
    certificate = _certificate_for(database, binding, answer)
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})

    for forged_note in (SCOPE_NOTE, "Amounts are stated in thousands.",
                        "Amounts relate to the year ended December 31, 2022."):
        forged = copy.deepcopy(certificate)
        forged["input_bindings"][0]["footnote_content"] = [
            {"marker": "a", "text": forged_note}]
        forged["input_bindings"][0]["footnote_status"] = "resolved"
        forged["input_bindings"][0]["interpretation_supported"] = True
        _resign(forged)
        arithmetic = verify_payload(forged)
        assert arithmetic["level"] == VerificationLevel.INVALID.value, (
            forged_note, arithmetic["reasons"])
        assert any("footnote_interpretation_supported" in reason
                   for reason in arithmetic["reasons"])
        strict = verify_payload(forged, evidence=evidence)
        assert strict["level"] == VerificationLevel.INVALID.value


def test_certificate_tampered_with_neutral_note_fails_snapshot_reconstruction() -> None:
    database, html = _ingest(cell="21,690 (a)")
    _cell, binding, answer = _answer(database)
    certificate = _certificate_for(database, binding, answer)
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})
    replacement_note = "Reported on the consolidated basis."

    forged = copy.deepcopy(certificate)
    forged["input_bindings"][0]["footnote_content"] = [
        {"marker": "a", "text": replacement_note}]
    forged["input_bindings"][0]["footnote_status"] = "resolved"
    forged["input_bindings"][0]["interpretation_supported"] = True
    _resign(forged)

    arithmetic = verify_payload(forged)
    assert arithmetic["level"] == VerificationLevel.ARITHMETIC_VERIFIED.value
    assert arithmetic["semantic_status"]["footnote_qualification"]["status"] == (
        "declared_only_not_source_verified")

    strict = verify_payload(forged, evidence=evidence)
    assert strict["level"] == VerificationLevel.INVALID.value
    assert any("manifest_footnote_content" in reason for reason in strict["reasons"])

    # Even when the manifest is also forged to agree with the certificate, the trusted snapshot
    # independently reconstructs the real note and rejects the binding.
    forged_manifest = copy.deepcopy(manifest)
    manifest_cell = next(iter(forged_manifest["documents"].values()))["cells"][0]
    manifest_cell["footnote_content"] = [{"marker": "a", "text": replacement_note}]
    forged_evidence = TrustedEvidence(manifest=forged_manifest,
                                      snapshots={ACCESSION: html})
    snapshot_check = verify_payload(forged, evidence=forged_evidence)
    assert snapshot_check["level"] == VerificationLevel.INVALID.value
    assert any("source_footnote_content" in reason
               for reason in snapshot_check["reasons"])


def test_manifest_built_from_tampered_binding_pins_stored_source_evidence() -> None:
    import dataclasses

    database, html = _ingest(cell="21,690 (a)")
    _cell, binding, answer = _answer(database)
    certificate = _certificate_for(database, binding, answer)
    tampered = dataclasses.replace(
        binding,
        footnote_content=(({"marker": "a", "text": SCOPE_NOTE}),),
        footnote_status="resolved",
        interpretation_supported=True,
    )
    manifest = build_source_manifest(database, [tampered],
                                     generated_at="2024-01-01T00:00:00Z")
    pinned = next(iter(manifest["documents"].values()))["cells"][0]
    assert pinned["raw"] == "21,690 (a)"
    assert pinned["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]
    assert pinned["footnote_status"] == "resolved"
    assert pinned["interpretation_supported"] is True

    forged = copy.deepcopy(certificate)
    forged["input_bindings"][0]["footnote_content"] = [
        {"marker": "a", "text": SCOPE_NOTE}]
    _resign(forged)
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})
    report = verify_payload(forged, evidence=evidence)
    assert report["level"] != VerificationLevel.SOURCE_VERIFIED.value
    assert report["level"] == VerificationLevel.INVALID.value


def test_arithmetic_only_does_not_claim_footnote_authenticity_or_preservation() -> None:
    database, html = _ingest(cell="21,690 (a)")
    _cell, binding, answer = _answer(database)
    certificate = _certificate_for(database, binding, answer)
    arithmetic = verify_payload(certificate)
    assert arithmetic["level"] == VerificationLevel.ARITHMETIC_VERIFIED.value
    footnote_status = arithmetic["semantic_status"]["footnote_qualification"]
    assert footnote_status["status"] == "declared_only_not_source_verified"
    assert footnote_status["status"] not in {
        "supported_with_markers_preserved", "snapshot_verified_association_and_content"}
    assert any("does not independently verify" in item for item in arithmetic["limitations"])

    # Removing the marker and footnote fields cannot make arithmetic-only verification claim
    # preservation; strict source verification still rejects the altered raw cell.
    stripped = copy.deepcopy(certificate)
    stripped["input_bindings"][0]["raw"] = "21,690"
    stripped["input_bindings"][0].pop("footnotes")
    stripped["input_bindings"][0].pop("footnote_content")
    stripped["input_bindings"][0].pop("footnote_status")
    stripped["input_bindings"][0].pop("interpretation_supported")
    stripped["input_bindings"][0].pop("interpretation_reason")
    _resign(stripped)
    stripped_arithmetic = verify_payload(stripped)
    assert stripped_arithmetic["level"] == VerificationLevel.ARITHMETIC_VERIFIED.value
    assert "footnote_qualification" not in stripped_arithmetic["semantic_status"]
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})
    stripped_strict = verify_payload(stripped, evidence=evidence)
    assert stripped_strict["level"] == VerificationLevel.INVALID.value


def test_api_preserves_footnotes_and_refuses_qualifier(tmp_path) -> None:
    pytest.importorskip("fastapi", reason="the terminal API requires the terminal extra")
    from fastapi.testclient import TestClient

    from atlas.terminal.api import create_app

    path = tmp_path / "footnote-api.db"
    database, _html = _ingest(path=path)
    database.close()
    client = TestClient(create_app(path), raise_server_exceptions=False)
    local = {"host": "127.0.0.1:8000"}
    resolved = client.post("/api/answers/resolve", headers=local, json={
        "issuer_id": ISSUER, "concept": "gross_profit", "period": "2023", "as_of": CUTOFF})
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert Decimal(body["answer"]["value"]) == Decimal("21690")
    assert body["answer"]["inputs"][0]["raw"] == "21,690 (a)"
    assert body["answer"]["inputs"][0]["footnotes"] == ["a"]
    assert body["evidence"]["raw"] == "21,690 (a)"
    assert body["evidence"]["footnotes"] == ["a"]
    assert body["evidence"]["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]

    certificate_response = client.post("/api/answers/certificate", headers=local, json={
        "issuer_id": ISSUER, "concept": "gross_profit", "period": "2023", "as_of": CUTOFF})
    assert certificate_response.status_code == 200, certificate_response.text
    certificate = certificate_response.json()["certificate"]
    assert certificate["input_bindings"][0]["raw"] == "21,690 (a)"
    assert certificate["input_bindings"][0]["footnotes"] == ["a"]
    assert certificate["input_bindings"][0]["footnote_content"] == [
        {"marker": "a", "text": NEUTRAL_NOTE}]

    refused_path = tmp_path / "footnote-scope.db"
    refused_db, _html = _ingest(path=refused_path, issuer="ISS-FOOTNOTE-SCOPE",
                                footnotes=(("a", SCOPE_NOTE),))
    refused_db.close()
    refused_client = TestClient(create_app(refused_path), raise_server_exceptions=False)
    refused = refused_client.post("/api/answers/resolve", headers=local, json={
        "issuer_id": "ISS-FOOTNOTE-SCOPE", "concept": "gross_profit", "period": "2023",
        "as_of": CUTOFF})
    assert refused.status_code == 422
    error = refused.json()["error"]
    assert error["code"] == "answer_refused"
    assert error["context"]["reason"] == "footnote_scope_change"


def test_mcp_preserves_footnotes_and_refuses_qualifier(tmp_path) -> None:
    from atlas.mcp.server import AtlasMCPServer, MCPServerConfig
    from atlas.mcp.tools import TOOLS

    def call(server: AtlasMCPServer, arguments: dict) -> dict:
        response = server.handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "resolve_financial_question", "arguments": arguments},
        })
        return response["result"]["structuredContent"]

    assert "resolve_financial_question" in TOOLS
    path = tmp_path / "footnote-mcp.db"
    database, _html = _ingest(path=path)
    database.close()
    server = AtlasMCPServer(config=MCPServerConfig(db_path=str(path), call_timeout=10.0))
    payload = call(server, {"issuer_id": ISSUER, "concept": "gross_profit",
                            "period": "2023", "as_of": CUTOFF})
    assert payload["answered"] is True
    assert Decimal(payload["answer"]["value"]) == Decimal("21690")
    assert payload["answer"]["inputs"][0]["raw"] == "21,690 (a)"
    assert payload["answer"]["inputs"][0]["footnotes"] == ["a"]
    assert payload["evidence"]["footnotes"] == ["a"]
    assert payload["evidence"]["footnote_content"] == [{"marker": "a", "text": NEUTRAL_NOTE}]

    refused_path = tmp_path / "footnote-mcp-scope.db"
    refused_db, _html = _ingest(path=refused_path, issuer="ISS-FOOTNOTE-SCOPE",
                                footnotes=(("a", SCOPE_NOTE),))
    refused_db.close()
    refused_server = AtlasMCPServer(config=MCPServerConfig(
        db_path=str(refused_path), call_timeout=10.0))
    refused = call(refused_server, {"issuer_id": "ISS-FOOTNOTE-SCOPE",
                                    "concept": "gross_profit", "period": "2023",
                                    "as_of": CUTOFF})
    assert refused["answered"] is False
    assert refused["refused"] is True
    assert refused["refusal"]["reason"] == "footnote_scope_change"
    assert refused["evidence"]["footnotes"] == ["a"]


def test_cli_demo_exposes_footnote_marker_and_note(tmp_path, monkeypatch, capsys) -> None:
    from atlas.cli import main

    monkeypatch.chdir(tmp_path)
    database = tmp_path / "cli-footnote-demo.db"
    assert main(["--db", str(database), "demo", "--keep"]) == 0
    output = capsys.readouterr().out
    assert "21,690 (a)" in output
    assert "footnotes  : (a)" in output
    assert NEUTRAL_NOTE in output


def _marker_kwargs(location: str) -> dict[str, str]:
    if location == "row_label":
        return {"row_label": "Gross profit (a)"}
    return {"column_header": "2023 (a)"}


def _neutral_template_answer(*, cell: str = "21,690",
                            marker_on: str | None = None) -> dict:
    kwargs = _marker_kwargs(marker_on) if marker_on else {}
    database, _html = _ingest(cell=cell, footnotes=(("a", NEUTRAL_NOTE),), **kwargs)
    _cell, _binding, answer = _answer(database)
    assert answer["outcome"] == "answered"
    return answer


def _forged_source_certificate_and_manifest(
    database: Database, binding: object, html: bytes, *, template: dict
) -> tuple[dict, dict]:
    import dataclasses

    forged_binding = dataclasses.replace(
        binding,
        footnote_content=({"marker": "a", "text": NEUTRAL_NOTE},),
        footnote_status="resolved",
        interpretation_supported=True,
        interpretation_reason=None,
    )
    certificate = _certificate_for(database, forged_binding, template)
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    forged_manifest = copy.deepcopy(manifest)
    manifest_cell = next(iter(forged_manifest["documents"].values()))["cells"][0]
    manifest_cell.update({
        "footnotes": ["a"],
        "footnote_content": [{"marker": "a", "text": NEUTRAL_NOTE}],
        "footnote_status": "resolved",
        "interpretation_supported": True,
        "interpretation_reason": None,
    })
    return certificate, forged_manifest


@pytest.mark.parametrize("location", ["row_label", "column_header"])
def test_row_label_and_column_header_markers_are_associated_and_qualified(location: str) -> None:
    database, _html = _ingest(cell="21,690", footnotes=(("a", SCOPE_NOTE),),
                              **_marker_kwargs(location))
    cell, binding, answer = _answer(database)
    assert cell.raw == "21,690"
    assert cell.footnotes == ["a"]
    assert cell.footnote_content == [{"marker": "a", "text": SCOPE_NOTE}]
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert binding.footnotes == ("a",)
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_scope_change"
    direct = FinancialAnswerEngine(KnowledgeEngine(database)).lookup(
        ISSUER, CUTOFF, metric="Gross profit", period="2023")
    assert direct["outcome"] == "abstained"
    assert direct["reason"] == "footnote_scope_change"
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    pinned = next(iter(manifest["documents"].values()))["cells"][0]
    assert pinned["footnotes"] == ["a"]
    assert pinned["footnote_content"] == [{"marker": "a", "text": SCOPE_NOTE}]
    assert pinned["footnote_status"] == "qualified"
    assert pinned["interpretation_supported"] is False


@pytest.mark.parametrize("location", ["row_label", "column_header"])
def test_row_label_and_column_header_markers_are_reconstructed_from_snapshot(location: str) -> None:
    database, html = _ingest(cell="21,690", footnotes=(("a", NEUTRAL_NOTE),),
                             **_marker_kwargs(location))
    cell, binding, answer = _answer(database)
    assert cell.raw == "21,690"
    assert cell.footnotes == ["a"]
    assert cell.footnote_status == "resolved"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"
    assert answer["inputs"][0]["footnotes"] == ["a"]
    certificate = _certificate_for(database, binding, answer)
    arithmetic = verify_payload(certificate)
    assert arithmetic["level"] == VerificationLevel.ARITHMETIC_VERIFIED.value
    assert arithmetic["semantic_status"]["footnote_qualification"]["status"] == (
        "declared_only_not_source_verified")
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html})
    strict = verify_payload(certificate, evidence=evidence)
    assert strict["level"] == VerificationLevel.SOURCE_VERIFIED.value
    assert strict["reasons"] == []
    qualification = strict["semantic_status"]["footnote_qualification"]
    assert qualification["status"] == "snapshot_verified_association_and_content"
    assert qualification["evidence"] == [
        {"marker": "a", "text": NEUTRAL_NOTE, "location": "table_row:3"}]


@pytest.mark.parametrize("location", ["row_label", "column_header"])
def test_row_label_and_column_header_scope_marker_never_source_verified(location: str) -> None:
    database, html = _ingest(cell="21,690", footnotes=(("a", SCOPE_NOTE),),
                             **_marker_kwargs(location))
    _cell, binding, answer = _answer(database)
    assert answer["outcome"] == "abstained"
    template = _neutral_template_answer(marker_on=location)
    certificate, forged_manifest = _forged_source_certificate_and_manifest(
        database, binding, html, template=template)
    real_manifest = build_source_manifest(
        database, [binding], generated_at="2024-01-01T00:00:00Z")
    strict = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=real_manifest, snapshots={ACCESSION: html}))
    assert strict["level"] == VerificationLevel.INVALID.value
    snapshot_check = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=forged_manifest, snapshots={ACCESSION: html}))
    assert snapshot_check["level"] == VerificationLevel.INVALID.value
    assert any("source_footnote_content" in reason
               for reason in snapshot_check["reasons"])


@pytest.mark.parametrize("order", ["neutral_first", "scope_first"])
def test_conflicting_duplicate_footnote_definitions_are_refused(order: str) -> None:
    notes = (("a", NEUTRAL_NOTE), ("a", SCOPE_NOTE))
    if order == "scope_first":
        notes = tuple(reversed(notes))
    database, html = _ingest(cell="21,690 (a)", footnotes=notes)
    cell, binding, answer = _answer(database)
    assert cell.raw == "21,690 (a)"
    assert cell.footnotes == ["a"]
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_qualification"
    direct = FinancialAnswerEngine(KnowledgeEngine(database)).lookup(
        ISSUER, CUTOFF, metric="Gross profit", period="2023")
    assert direct["outcome"] == "abstained"
    assert direct["reason"] == "footnote_qualification"
    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    pinned = next(iter(manifest["documents"].values()))["cells"][0]
    assert pinned["footnote_status"] == "qualified"
    assert pinned["interpretation_supported"] is False

    template = _neutral_template_answer(cell="21,690 (a)")
    certificate, forged_manifest = _forged_source_certificate_and_manifest(
        database, binding, html, template=template)
    strict = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html}))
    assert strict["level"] == VerificationLevel.INVALID.value
    snapshot_check = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=forged_manifest, snapshots={ACCESSION: html}))
    assert snapshot_check["level"] == VerificationLevel.INVALID.value
    assert any("source_footnote_content" in reason
               for reason in snapshot_check["reasons"])


@pytest.mark.parametrize("unit_text,note", [
    ("(€ in thousands)", "Amounts are stated in $ thousands."),
    ("($ in thousands)", "Amounts are stated in € thousands."),
    ("($ in thousands)", "Amounts are stated in thousands of units."),
    ("($ in thousands)", "Amounts are stated in thousands of shares."),
    ("($ in thousands)", "Amounts are stated in thousands of contracts."),
])
def test_footnote_contradictory_currency_or_unit_is_refused(unit_text: str, note: str) -> None:
    database, _html = _ingest(unit_text=unit_text, footnotes=(("a", note),))
    cell, _binding, answer = _answer(database)
    assert cell.scale == 3
    assert cell.currency == ("EUR" if "€ in" in unit_text else "USD")
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_qualification"


@pytest.mark.parametrize("unit_text,note", [
    ("($ in thousands)", "Amounts are stated in $ thousands."),
    ("(€ in thousands)", "Amounts are stated in € thousands."),
])
def test_footnote_with_compatible_currency_symbol_does_not_block_answer(
    unit_text: str, note: str
) -> None:
    database, _html = _ingest(unit_text=unit_text, footnotes=(("a", note),))
    cell, _binding, answer = _answer(database)
    assert cell.footnote_status == "resolved"
    assert answer["outcome"] == "answered"
    assert answer["value"] == "21690.00"


@pytest.mark.parametrize("note", [
    "Amounts are for the year ended June 30, 2023.",
    "Amounts are as of January 1, 2023.",
])
def test_same_year_reporting_date_contradiction_is_refused(note: str) -> None:
    database, html = _ingest(cell="21,690 (a)", footnotes=(("a", note),))
    cell, binding, answer = _answer(database)
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_qualification"
    direct = FinancialAnswerEngine(KnowledgeEngine(database)).lookup(
        ISSUER, CUTOFF, metric="Gross profit", period="2023")
    assert direct["outcome"] == "abstained"
    assert direct["reason"] == "footnote_qualification"

    manifest = build_source_manifest(database, [binding], generated_at="2024-01-01T00:00:00Z")
    pinned = next(iter(manifest["documents"].values()))["cells"][0]
    assert pinned["footnote_status"] == "qualified"
    assert pinned["interpretation_supported"] is False

    template = _neutral_template_answer(cell="21,690 (a)")
    certificate, forged_manifest = _forged_source_certificate_and_manifest(
        database, binding, html, template=template)
    strict = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html}))
    assert strict["level"] == VerificationLevel.INVALID.value
    snapshot_check = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=forged_manifest, snapshots={ACCESSION: html}))
    assert snapshot_check["level"] == VerificationLevel.INVALID.value


@pytest.mark.parametrize("unit_text,note,field,forged,expected_scale,expected_currency,expected_period", [
    ("($ in thousands)", "Amounts are stated in millions.", "scale", 6, 3, "USD", "2023"),
    ("($ in millions)", "Amounts are for 2022.", "period", "2022", 6, "USD", "2023"),
    ("($ in thousands)", "Amounts are stated in € thousands.", "currency", "EUR", 3, "USD", "2023"),
])
def test_tampered_binding_scale_period_or_currency_cannot_bypass_refusal(
    unit_text: str, note: str, field: str, forged: object,
    expected_scale: int, expected_currency: str, expected_period: str,
) -> None:
    import dataclasses

    database, _html = _ingest(unit_text=unit_text, footnotes=(("a", note),))
    cell, binding, answer = _answer(database)
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    assert answer["reason"] == "footnote_qualification"

    tampered = dataclasses.replace(
        binding,
        **{field: forged},
        footnote_status="resolved",
        interpretation_supported=True,
        interpretation_reason=None,
    )
    refused = FinancialAnswerEngine(KnowledgeEngine(database)).lookup_bound(
        tampered, CUTOFF)
    assert refused["outcome"] == "abstained"
    assert refused["reason"] == "footnote_qualification"

    manifest = build_source_manifest(database, [tampered],
                                     generated_at="2024-01-01T00:00:00Z")
    pinned = next(iter(manifest["documents"].values()))["cells"][0]
    assert pinned["scale"] == expected_scale
    assert pinned["currency"] == expected_currency
    assert pinned["period"] == expected_period
    assert pinned["footnote_status"] == "qualified"
    assert pinned["interpretation_supported"] is False


def test_snapshot_scope_contradiction_is_refused_and_invalid() -> None:
    import dataclasses

    database, html = _ingest(
        cell="21,690 (a)",
        footnotes=(("a", "Reported on the consolidated basis."),),
        statement_title="SEGMENT INFORMATION",
    )
    engine = KnowledgeEngine(database)
    cells = FinancialAnswerEngine(engine).cells(ISSUER, CUTOFF)
    cell = next(candidate for candidate in cells
                if candidate.row_label == "Gross profit" and candidate.period == "2023")
    binding = bind(
        Resolution(status="resolved", concept="gross_profit", period="2023", cell=cell, score=1.0),
        ISSUER, "gross_profit")
    assert binding is not None
    answer = FinancialAnswerEngine(engine).lookup_bound(binding, CUTOFF)
    assert cell.entity_scope == "segment"
    assert cell.footnote_status == "qualified"
    assert cell.interpretation_supported is False
    assert answer["outcome"] == "abstained"
    # ATL-WO-3 precedence: explicit non-consolidated evidence identity (the segment title)
    # outranks the footnote scope-change code on the production answer path.
    assert answer["reason"] == "scope_mismatch"

    tampered = dataclasses.replace(
        binding,
        entity_scope="consolidated",
        footnote_status="resolved",
        interpretation_supported=True,
        interpretation_reason=None,
    )
    refused = FinancialAnswerEngine(KnowledgeEngine(database)).lookup_bound(
        tampered, CUTOFF)
    assert refused["outcome"] == "abstained"
    assert refused["reason"] == "scope_mismatch"

    template = _neutral_template_answer(cell="21,690 (a)")
    certificate = _certificate_for(database, tampered, template)
    manifest = build_source_manifest(database, [binding],
                                     generated_at="2024-01-01T00:00:00Z")
    forged_manifest = copy.deepcopy(manifest)
    pinned = next(iter(forged_manifest["documents"].values()))["cells"][0]
    pinned.update({
        "footnote_status": "resolved",
        "interpretation_supported": True,
        "interpretation_reason": None,
    })
    strict = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=manifest, snapshots={ACCESSION: html}))
    assert strict["level"] == VerificationLevel.INVALID.value
    snapshot_check = verify_payload(
        certificate,
        evidence=TrustedEvidence(manifest=forged_manifest, snapshots={ACCESSION: html}))
    assert snapshot_check["level"] == VerificationLevel.INVALID.value
    assert any(reason.startswith("source_entity_scope") for reason in snapshot_check["reasons"])
