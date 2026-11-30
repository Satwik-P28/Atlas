"""Choose the XBRL instance document inside an SEC filing.

An SEC submission names a *primary document*, and that is not always the document that carries
the machine-readable facts. Wells Fargo's 10-K for fiscal 2025, for example, names
``wfc-20251231_d2.htm``, a cover page with 54 ``dei`` facts, no ``xbrli:context`` and no units.
Phase 11.1 measured that page and reported 54 facts for a bank that tags thousands.

The rule here is deliberately narrow. A document is a usable instance when it contains at least
one ``xbrli:context``; among the usable ones, the one with the most inline XBRL facts wins, and
exact ties are broken by document name so the choice is reproducible. Nothing is inferred from a
filename, because filenames differ by filer and by filing agent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

__all__ = [
    "DocumentScore",
    "InstanceSelection",
    "index_names",
    "score_document",
    "select_instance",
]

INLINE_FACT = re.compile(rb"<ix:(?:nonfraction|nonnumeric)\b", re.IGNORECASE)
CONTEXT = re.compile(rb"<xbrli:context\b", re.IGNORECASE)
BARE_CONTEXT = re.compile(rb"<context\b", re.IGNORECASE)
INSTANCE_ROOT = re.compile(rb"<xbrli:xbrl\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class DocumentScore:
    """What one candidate document contains, measured without a full parse."""

    name: str
    bytes: int
    inline_facts: int
    contexts: int
    instance_root: bool

    @property
    def usable(self) -> bool:
        # A context is what makes a fact addressable; a document with facts but no contexts cannot
        # be read as XBRL no matter how many tags it carries.
        return self.contexts > 0


@dataclass(frozen=True, slots=True)
class InstanceSelection:
    """The chosen document, the reason for choosing it, and every candidate considered."""

    name: str | None
    reason: str
    candidates: tuple[DocumentScore, ...]

    @property
    def usable(self) -> bool:
        return self.name is not None

    def as_dict(self) -> dict[str, object]:
        return {
            "selected": self.name,
            "reason": self.reason,
            "candidates": [
                {
                    "name": item.name,
                    "bytes": item.bytes,
                    "inline_facts": item.inline_facts,
                    "contexts": item.contexts,
                    "instance_root": item.instance_root,
                    "usable": item.usable,
                }
                for item in self.candidates
            ],
        }


def index_names(payload: bytes | str) -> list[str]:
    """Document names from an EDGAR filing ``index.json``, in the order the filing lists them."""
    text = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else payload
    try:
        items = json.loads(text)["directory"]["item"]
    except (KeyError, TypeError, ValueError):
        return []
    names: list[str] = []
    for item in items:
        name = item.get("name") if isinstance(item, dict) else None
        if not name or str(name).endswith("/"):
            continue
        names.append(str(name))
    return names


def score_document(name: str, payload: bytes) -> DocumentScore:
    """Count the marks that decide whether a document can serve as a filing instance."""
    return DocumentScore(
        name=name,
        bytes=len(payload),
        inline_facts=len(INLINE_FACT.findall(payload)),
        # Inline documents declare contexts with the xbrli prefix; a plain instance document may
        # put them in the default namespace instead.
        contexts=len(CONTEXT.findall(payload)) or len(BARE_CONTEXT.findall(payload)),
        instance_root=bool(INSTANCE_ROOT.search(payload)),
    )


def select_instance(
    candidates: Iterable[tuple[str, bytes]] | Sequence[DocumentScore],
) -> InstanceSelection:
    """Pick the document to parse, or refuse with a reason when none is usable."""
    scored: list[DocumentScore] = [
        item if isinstance(item, DocumentScore) else score_document(*item)  # type: ignore[arg-type]
        for item in candidates
    ]
    if not scored:
        return InstanceSelection(None, "the filing listed no candidate documents", ())

    usable = [item for item in scored if item.usable]
    if not usable:
        best = max(scored, key=lambda item: (item.inline_facts, item.bytes))
        return InstanceSelection(
            None,
            ("no candidate contains an xbrli:context, so the filing holds no machine-readable "
             f"instance; the closest candidate was {best.name} with {best.inline_facts} inline "
             "fact tags and no contexts"),
            tuple(sorted(scored, key=lambda item: item.name)),
        )

    # Most facts wins; the name breaks ties so two documents that tag the same fact count resolve
    # the same way on every machine.
    chosen = min(usable, key=lambda item: (-item.inline_facts, item.name))
    return InstanceSelection(
        chosen.name,
        (f"{len(usable)} of {len(scored)} documents carry contexts; {chosen.name} carries the most "
         f"inline facts ({chosen.inline_facts}) in {chosen.contexts} contexts"),
        tuple(sorted(scored, key=lambda item: item.name)),
    )
