"""The Wells Fargo defect, as a regression test.

Phase 11.1 selected the SEC *primary document* and parsed it. For one issuer that document is a
cover page with 54 ``dei`` facts and no ``xbrli:context``, so a bank with thousands of tagged
numbers was measured as having 54. These tests pin the rule that fixes it, against a synthetic
filing with the same shape.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from atlas.ingestion.xbrl_instance import (
    DocumentScore,
    index_names,
    score_document,
    select_instance,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "xbrl_instance_selection"


def fixture_candidates() -> list[tuple[str, bytes]]:
    names = index_names((FIXTURE / "index.json").read_bytes())
    return [(name, (FIXTURE / name).read_bytes()) for name in names
            if (FIXTURE / name).is_file()]


def test_cover_page_is_not_a_usable_instance() -> None:
    score = score_document("cover.htm", (FIXTURE / "cover.htm").read_bytes())
    assert score.inline_facts > 0
    assert score.contexts == 0
    assert score.usable is False


def test_selection_prefers_the_document_that_carries_contexts() -> None:
    selection = select_instance(fixture_candidates())
    assert selection.usable
    assert selection.name == "instance.htm"
    # The graph image listed by the filing is smaller than a byte of XBRL: it must not win.
    assert "R1.htm" not in {item.name for item in selection.candidates}


def test_exhibit_without_xbrl_marks_scores_zero() -> None:
    score = score_document("exhibit.xml", (FIXTURE / "exhibit.xml").read_bytes())
    assert (score.inline_facts, score.contexts, score.instance_root) == (0, 0, False)


def test_selection_refuses_when_nothing_carries_contexts() -> None:
    candidates = [(name, payload) for name, payload in fixture_candidates()
                  if name != "instance.htm"]
    selection = select_instance(candidates)
    assert selection.usable is False
    assert selection.name is None
    assert "no candidate contains an xbrli:context" in selection.reason
    assert "cover.htm" in selection.reason


def test_selection_refuses_an_empty_filing() -> None:
    selection = select_instance([])
    assert (selection.usable, selection.name) == (False, None)
    assert "no candidate documents" in selection.reason


def test_ties_are_broken_by_name_deterministically() -> None:
    body = b'<xbrli:context id="c"/>' + b'<ix:nonFraction name="a" contextRef="c">1</ix:nonFraction>'
    first = select_instance([("b.htm", body), ("a.htm", body)])
    second = select_instance([("a.htm", body), ("b.htm", body)])
    assert first.name == second.name == "a.htm"


def test_plain_instance_documents_with_default_namespace_contexts_are_usable() -> None:
    payload = (b'<?xml version="1.0"?><xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance">'
               b'<context id="c0"><entity/></context></xbrli:xbrl>')
    score = score_document("report.xml", payload)
    assert score.contexts == 1
    assert score.instance_root is True
    assert select_instance([("report.xml", payload)]).name == "report.xml"


def test_index_names_reads_the_sec_directory_shape() -> None:
    names = index_names((FIXTURE / "index.json").read_bytes())
    assert names[:3] == ["instance.htm", "cover.htm", "exhibit.xml"]
    assert index_names(b"not json") == []
    assert index_names(json.dumps({"directory": {"item": []}}).encode()) == []


def test_scores_are_serialisable_for_evidence() -> None:
    selection = select_instance(fixture_candidates())
    payload = selection.as_dict()
    json.dumps(payload)
    assert payload["selected"] == "instance.htm"
    assert all({"name", "inline_facts", "contexts", "usable"} <= set(item)
               for item in payload["candidates"])


@pytest.mark.parametrize("name,payload", [("x.htm", b"<ix:nonFraction>")])
def test_document_without_contexts_is_reported_by_name(name: str, payload: bytes) -> None:
    selection = select_instance([DocumentScore(name, len(payload), 1, 0, False)])
    assert selection.usable is False
    assert name in selection.reason
