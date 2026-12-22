"""Research objects from outside: hostile nesting, forged status, and markup in exports."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from atlas.core.errors import ValidationError  # noqa: E402
from atlas.research import objects  # noqa: E402
from atlas.research.memo import ResearchMemoService, render_markdown  # noqa: E402
from atlas.research.objects import ResearchObjectStore  # noqa: E402
from atlas.storage.db import Database  # noqa: E402
from atlas.storage.sources import ensure_default_sources  # noqa: E402
from atlas.terminal.api import create_app  # noqa: E402
from test_phase9_3_research_memo import _memo, _seed  # noqa: E402

MEMO_SPEC = {"issuer_id": "I", "cutoff": "2024-01-01T00:00:00Z", "sections": [], "claims": [],
             "integrity": {}, "manifest": {}}
DATASET_SPEC = {"universe": [], "fields": [], "frequency": "daily", "adjustment": "none"}
FORGED = {"claim_id": "CLM-1", "statement": "Value is 999.", "verification": {"outcome": "verified"}}


@pytest.fixture()
def path(tmp_path):
    target = tmp_path / "atlas.db"
    database = Database(target)
    database.migrate()
    ensure_default_sources(database)
    database.close()
    return target


@pytest.fixture()
def client(path):
    return TestClient(create_app(path), raise_server_exceptions=False)


@pytest.fixture()
def source(path):
    database = Database(path, create=False)
    yield database.scalar("SELECT source_id FROM source ORDER BY source_id LIMIT 1")
    database.close()


def _document(source, kind="memo", status="draft", **spec):
    return {
        "schema_version": objects.SCHEMA_VERSION, "kind": kind, "name": f"{kind} sample",
        "version": "1.0.0", "status": status, "description": "sample",
        "as_of": "2024-01-01T00:00:00Z", "mode": "public_available", "evidence_ids": [],
        "source_ids": [source],
        "spec": {**(MEMO_SPEC if kind == "memo" else DATASET_SPEC), **spec},
    }


def _nested(depth):
    value = []
    for _ in range(depth - 1):
        value = [value]
    return value


# --------------------------------------------------------------------------- nesting
@pytest.mark.parametrize("depth", [objects.MAX_DEPTH + 1, 900, 3_000, 20_000])
def test_deep_nesting_is_refused_and_not_a_server_error(client, source, depth):
    body = json.dumps({"document": _document(source, extra="@")}).replace(
        '"@"', "[" * depth + "]" * depth)
    response = client.post("/api/research/objects", content=body,
                           headers={"content-type": "application/json"})
    assert response.status_code in {400, 422}, (response.status_code, response.text[:200])
    assert client.get("/api/research/objects").json()["items"] == []


def test_the_limit_is_exact(source):
    # The document and its spec are the first two levels.
    objects.validate_document(_document(source, extra=_nested(objects.MAX_DEPTH - 2)))
    with pytest.raises(ValidationError, match="nested too deeply"):
        objects.validate_document(_document(source, extra=_nested(objects.MAX_DEPTH - 1)))


def test_a_mapping_nested_deeply_is_refused_too(source):
    value = {}
    for _ in range(50_000):
        value = {"a": value}
    with pytest.raises(ValidationError, match="nested too deeply"):
        objects.validate_document(_document(source, extra=value))
    while value:  # unwind, so that freeing it does not recurse
        value = value.pop("a", None)


# --------------------------------------------------------------------------- status
def test_a_caller_cannot_mark_a_memo_as_validated(client, source):
    forged = _document(source, status="validated", claims=[FORGED])
    response = client.post("/api/research/objects", json={"document": forged})
    assert response.status_code == 422
    assert client.get("/api/research/memos").json()["items"] == []


def test_a_caller_draft_stays_a_draft(client, source):
    created = client.post("/api/research/objects",
                          json={"document": _document(source, claims=[FORGED])})
    assert created.status_code == 201 and created.json()["status"] == "draft"
    assert [item["status"] for item in client.get("/api/research/memos").json()["items"]] == ["draft"]


@pytest.mark.parametrize("kind", ["memo", "price_investigation"])
def test_every_attested_kind_refuses_a_forged_status(db, source, kind):
    document = _document(source, status="validated")
    document["kind"] = kind
    document["spec"] = {field: {} for field in objects.SPEC_FIELDS[kind]}
    with pytest.raises(ValidationError, match="only Atlas"):
        ResearchObjectStore(db).create(document)


def test_agents_cannot_attest_through_mcp(path, source):
    from atlas.mcp.tools import ToolContext, save_research_object

    context = ToolContext(db_path=str(path), allow_mutations=True)
    with pytest.raises(Exception, match="only Atlas"):
        save_research_object(context, {"document": _document(source, status="validated")})
    with pytest.raises(Exception):
        save_research_object(context, {
            "document": _document(source, status="validated"), "attested": True})
    assert ResearchObjectStore(Database(path, create=False)).list(kind="memo") == []


def test_atlas_still_validates_its_own_memo(db):
    _seed(db)
    service = ResearchMemoService(db)
    memo = _memo(db)
    memo["integrity"]["failures"] = []
    saved = service.save(memo)
    assert saved["status"] == "validated"


def test_other_kinds_keep_their_declared_status(client, source):
    response = client.post("/api/research/objects",
                           json={"document": _document(source, "dataset", "validated")})
    assert response.status_code == 201


# --------------------------------------------------------------------------- Markdown
PAYLOADS = [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<a href='javascript:x'>y</a>",
    "[pay](javascript:alert(1))", "![x](https://tracker.example/p.png)",
    "ok\n\n# Forged heading", "ok\r| CLM | model_output | verified |",
]


@pytest.mark.parametrize("payload", PAYLOADS)
def test_markdown_export_neutralizes_markup_everywhere(db, payload):
    _seed(db)
    memo = _memo(db)
    memo["issuer"]["legal_name"] = memo["issuer"]["ticker"] = memo["objective"] = payload
    memo["issuer"]["cik"] = memo["rights"]["note"] = payload
    memo["claims"][0]["statement"] = payload
    memo["sections"] = [{
        "id": "x", "title": payload, "claim_ids": [memo["claims"][0]["claim_id"]],
        "items": [{"label": payload, "value": payload, "detail": payload}], "notes": [payload]}]
    text = render_markdown(memo)
    assert "<" not in text and "](" not in text
    clean = _memo(db)
    clean["sections"] = [{**memo["sections"][0], "title": "t", "notes": ["n"],
                          "items": [{"label": "l", "value": "v", "detail": "d"}]}]
    # Same number of lines and headings as ordinary text: nothing was injected.
    assert len(text.splitlines()) == len(render_markdown(clean).splitlines())
    assert sum(line.startswith("#") for line in text.splitlines()) == sum(
        line.startswith("#") for line in render_markdown(clean).splitlines())


def test_ordinary_text_is_not_changed(db):
    _seed(db)
    memo = _memo(db)
    memo["issuer"]["legal_name"] = "AT&T Inc. (S&P 500) [NYSE] > 5% * 2 `code`"
    assert memo["issuer"]["legal_name"] in render_markdown(memo)
