"""Research memo service.

The service implementation is in ``atlas.research._memo_impl``. This module re-exports it
and excludes the derived ``manifest.memo_id`` from the canonical memo hash.
"""

from __future__ import annotations

from typing import Any

from . import _memo_impl as _impl

for _name, _value in vars(_impl).items():
    if not _name.startswith("__"):
        globals()[_name] = _value
del _name, _value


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
