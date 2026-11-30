"""The optional Arelle adapter: what it checks, what it refuses to claim, and how it degrades.

Arelle is not a dependency of Atlas, so every test that needs it is skipped with a stated reason
when it is absent. The degradation path is tested without it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from atlas.institutional import arelle_adapter
from atlas.institutional.arelle_adapter import available, validate

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "xbrl_instance_selection"
INLINE = FIXTURE / "instance.htm"
PLAIN = FIXTURE / "plain_instance.xml"
CONTRADICTION = FIXTURE / "plain_instance_contradiction.xml"

needs_arelle = pytest.mark.skipif(not available(), reason="Arelle is not installed")


def test_the_adapter_degrades_without_arelle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(arelle_adapter, "available", lambda: False)
    report = validate(PLAIN)
    payload = report.as_dict()
    assert payload["status"] == "unavailable"
    assert payload["checks"]["arelle"]["status"] == "not_run"
    assert payload["ok"] is False
    assert "Arelle is not installed" in payload["checks"]["arelle"]["detail"]


def test_a_missing_document_is_an_error_not_a_report() -> None:
    with pytest.raises(FileNotFoundError):
        validate(FIXTURE / "does-not-exist.htm")


@needs_arelle
def test_report_records_the_validator_and_the_claim_boundary() -> None:
    payload = validate(INLINE).as_dict()
    assert payload["status"] == "validated"
    assert payload["validator"] == "Arelle"
    assert payload["validator_version"]
    assert "not the economic correctness" in payload["claim"]
    assert any("not evidence" in limit for limit in payload["limits"])
    json.dumps(payload)


@needs_arelle
def test_report_is_pinned_to_the_document_bytes() -> None:
    payload = validate(PLAIN).as_dict()
    assert payload["sha256"] == hashlib.sha256(PLAIN.read_bytes()).hexdigest()


@needs_arelle
def test_inline_extraction_and_dimensional_contexts_are_measured() -> None:
    payload = validate(PLAIN).as_dict()
    extraction = payload["checks"]["inline_xbrl_extraction"]
    assert extraction["status"] == "pass"
    assert "7 facts" in extraction["detail"]
    assert "3 contexts" in extraction["detail"]
    dimensional = payload["checks"]["dimensional_contexts"]
    assert dimensional["status"] == "pass"
    assert "1 of 3 contexts carry a dimension" in dimensional["detail"]


@needs_arelle
def test_duplicate_consistency_uses_the_precision_rule() -> None:
    payload = validate(PLAIN).as_dict()
    verdicts = payload["duplicate_verdicts"]
    assert verdicts["precision_consistent"] >= 1
    assert verdicts["genuine_contradiction"] == 0
    assert payload["checks"]["duplicate_fact_consistency"]["status"] == "pass"


@needs_arelle
def test_a_real_contradiction_fails_the_check() -> None:
    payload = validate(CONTRADICTION).as_dict()
    assert payload["duplicate_verdicts"]["genuine_contradiction"] == 1
    assert payload["checks"]["duplicate_fact_consistency"]["status"] == "fail"
    assert payload["ok"] is False


@needs_arelle
def test_units_and_extension_namespaces_are_reported() -> None:
    payload = validate(PLAIN).as_dict()
    assert payload["checks"]["units_and_decimals"]["status"] == "pass"
    assert payload["extension_namespaces"] == ["http://www.examplebancorp.com/20251231"]
    extensions = payload["checks"]["custom_taxonomy_extensions"]
    assert extensions["detail"] == "1 extension namespaces"


@needs_arelle
def test_absent_calculation_linkbase_is_not_a_pass() -> None:
    payload = validate(PLAIN).as_dict()
    check = payload["checks"]["calculation_relationships"]
    assert check["status"] == "not_applicable"
    assert "nothing was checked" in check["detail"]


@needs_arelle
def test_dqc_rules_are_reported_as_not_run_rather_than_passing() -> None:
    payload = validate(PLAIN).as_dict()
    assert payload["checks"]["dqc_rules"]["status"] == "not_run"
    assert "no DQC rule was applied" in payload["checks"]["dqc_rules"]["detail"]


@needs_arelle
def test_structural_log_entries_are_not_dropped() -> None:
    # The inline fixture is missing its taxonomy, so Arelle records string-form findings. A
    # report that silently dropped them would look cleaner than the document is.
    payload = validate(INLINE).as_dict()
    assert payload["messages"], "the structural log was empty"
    assert all({"code", "message"} <= set(item) for item in payload["messages"])
