"""Research memo service.

The service implementation is in ``atlas.research._memo_impl``. This module re-exports it
and enforces the memo-hash contract: derived ``manifest.memo_id`` is excluded from the
canonical hash, and the declared memo hash is verified on load, save and export.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from ..core.errors import IntegrityViolation
from . import _memo_impl as _impl

for _name, _value in vars(_impl).items():
    if not _name.startswith("__"):
        globals()[_name] = _value
del _name, _value

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_RENDERED_FORMATS = frozenset({"markdown", "html", "pdf"})


def _hashable(memo: dict[str, Any]) -> dict[str, Any]:
    """Strip derived fields so the hash is stable and independently recomputable."""
    body = {
        key: value for key, value in memo.items()
        if key not in {"content_hash", "generated_at", "memo_id"}
    }
    manifest = dict(body.get("manifest") or {})
    manifest.pop("content_hash", None)
    manifest.pop("memo_id", None)
    body["manifest"] = manifest
    body["claims"] = [
        {key: value for key, value in claim.items() if key != "research_object_id"}
        for claim in body.get("claims") or []
    ]
    return body


memo_hash = _impl.memo_hash
_impl._hashable = _hashable


def _require_hash(value: Any, *, field: str, context: str) -> str:
    if not isinstance(value, str) or not _HASH_RE.fullmatch(value):
        raise IntegrityViolation(
            "declared memo hash is missing or malformed",
            field=field,
            context=context,
            declared=value,
        )
    return value


def _verified_memo_hash(memo: dict[str, Any], *, context: str) -> str:
    declared = _require_hash(memo.get("content_hash"), field="content_hash", context=context)
    computed = memo_hash(memo)
    if declared != computed:
        raise IntegrityViolation(
            "declared memo hash does not match the memo content",
            context=context,
            declared=declared,
            computed=computed,
        )
    manifest = memo.get("manifest")
    if isinstance(manifest, dict) and manifest.get("content_hash") is not None:
        if manifest.get("content_hash") != declared:
            raise IntegrityViolation(
                "declared manifest content hash does not match the memo content hash",
                context=context,
                declared=manifest.get("content_hash"),
                expected=declared,
            )
    return declared


def verify_export(export: dict[str, Any]) -> dict[str, Any]:
    """Verify export bytes and the declared memo hash where the format permits it."""
    content = export["content"]
    payload_bytes = content if isinstance(content, bytes) else str(content).encode("utf-8")
    digest = hashlib.sha256(payload_bytes).hexdigest()
    manifest = export.get("manifest")
    if not isinstance(manifest, dict):
        raise IntegrityViolation(
            "export manifest is missing or malformed",
            context="export",
            field="manifest",
        )
    declared_memo_hash = _require_hash(
        manifest.get("memo_content_hash"), field="memo_content_hash", context="export"
    )
    text = payload_bytes.decode("utf-8", errors="replace")
    format_name = manifest.get("format")
    is_json = format_name == "json" or (
        format_name not in _RENDERED_FORMATS and text.lstrip().startswith("{")
    )
    memo_hash_verified = False
    if is_json:
        try:
            payload = json.loads(text)
        except (TypeError, ValueError) as exc:
            raise IntegrityViolation(
                "export content is not valid JSON; declared memo hash cannot be verified",
                context="export",
                declared=declared_memo_hash,
            ) from exc
        memo = payload.get("memo") if isinstance(payload, dict) else None
        if not isinstance(memo, dict):
            raise IntegrityViolation(
                "export JSON has no memo object to verify the declared memo hash",
                context="export",
                declared=declared_memo_hash,
            )
        computed = memo_hash(memo)
        if declared_memo_hash != computed:
            raise IntegrityViolation(
                "declared memo hash does not match the exported memo",
                context="export",
                declared=declared_memo_hash,
                computed=computed,
            )
        memo_declared = _require_hash(
            memo.get("content_hash"), field="memo.content_hash", context="export"
        )
        if memo_declared != computed:
            raise IntegrityViolation(
                "exported memo content hash does not match the memo content",
                context="export",
                declared=memo_declared,
                computed=computed,
            )
        memo_hash_verified = True
    return {
        "content_hash_matches": digest == manifest.get("content_hash"),
        "memo_hash_present": declared_memo_hash is not None,
        "memo_hash_verified": memo_hash_verified,
        "memo_hash_verifiable": is_json,
        "schema": manifest.get("schema"),
        "expected": manifest.get("content_hash"),
        "actual": digest,
    }


_BaseService = _impl.ResearchMemoService
_original_get = _BaseService.get
_original_save = _BaseService.save
_original_export = _BaseService.export


def _get(self, object_id: str) -> dict[str, Any]:
    stored = _original_get(self, object_id)
    raw = self.store.get(object_id)
    document = raw.get("document")
    if not isinstance(document, dict) or raw.get("content_hash") != _impl.content_hash(document):
        raise IntegrityViolation(
            "stored memo document does not match its stored content hash",
            object_id=object_id,
        )
    _verified_memo_hash(stored.get("memo") or {}, context="loaded memo")
    return stored


def _save(self, memo: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    _verified_memo_hash(memo, context="save")
    return _original_save(self, memo, **kwargs)


def _export(self, object_id: str, *, format: str = "markdown") -> dict[str, Any]:
    stored = self.get(object_id)
    declared = _verified_memo_hash(stored.get("memo") or {}, context="export build")
    export = _original_export(self, object_id, format=format)
    export["manifest"]["memo_content_hash"] = declared
    verify_export(export)
    return export


_BaseService.get = _get
_BaseService.save = _save
_BaseService.export = _export
_impl.verify_export = verify_export
