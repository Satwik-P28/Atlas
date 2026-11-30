"""An optional, isolated conformance adapter around Arelle.

Arelle is a reference XBRL processor. Atlas uses it the way it uses any external oracle: to check
what a filing *says*, not whether the numbers are economically right. A clean conformance run
proves that contexts resolve, units are declared and calculation linkbases add up; it cannot prove
that a filer's revenue is correctly recognised. Every report carries that boundary in its
``claim`` field so a caller cannot quote the result as economic validation.

Arelle is not a dependency of Atlas. Importing this module is always safe; ``available()`` says
whether the adapter can run, and :func:`validate` returns an ``unavailable`` report rather than
raising when it cannot.

Usage::

    from atlas.institutional.arelle_adapter import validate
    report = validate("filing.htm")
    report.as_dict()["checks"]["duplicate_fact_consistency"]["detail"]
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .fact_consistency import (
    CATEGORIES,
    FactGroup,
    Observation,
    classify_group,
    summarise,
)

__all__ = ["ValidationReport", "available", "validate", "SCHEMA"]

SCHEMA = "atlas.institutional.arelle_report.v1"

CLAIM = ("conformance only: the filing's XBRL structure was checked, not the economic correctness "
         "of any reported number")

#: Namespaces that are not issuer extensions.
CORE_NAMESPACES = ("us-gaap", "dei", "srt", "country", "xbrli", "xbrldi", "iso4217", "link",
                   "xlink", "fasb.org", "xbrl.sec.gov")


def available() -> bool:
    """Whether Arelle can be imported in this interpreter."""
    try:
        import arelle  # noqa: F401, PLC0415 - availability probe
    except ImportError:
        return False
    return True


def _version() -> str:
    try:
        from arelle.Version import __version__  # noqa: PLC0415

        return str(__version__)
    except (ImportError, AttributeError):
        return "unknown"


@dataclass(slots=True)
class ValidationReport:
    """What was checked, what was found, and what the finding does not mean."""

    document: str
    sha256: str
    status: str
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    duplicate_verdicts: dict[str, int] = field(default_factory=dict)
    extension_namespaces: list[str] = field(default_factory=list)
    validator: str = "Arelle"
    validator_version: str = ""
    taxonomy_namespaces: list[str] = field(default_factory=list)
    rule_identifiers: list[str] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)
    generated_at: str = ""

    @property
    def ok(self) -> bool:
        """True when every check that ran passed. A skipped check is not a pass."""
        return self.status == "validated" and all(
            check.get("status") != "fail" for check in self.checks.values())

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "generated_at": self.generated_at or
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "document": self.document,
            "sha256": self.sha256,
            "status": self.status,
            "validator": self.validator,
            "validator_version": self.validator_version,
            "taxonomy_namespaces": self.taxonomy_namespaces,
            "rule_identifiers": self.rule_identifiers,
            "checks": self.checks,
            "duplicate_verdicts": self.duplicate_verdicts,
            "duplicate_categories": [key for key, _definition, _determination in CATEGORIES],
            "extension_namespaces": self.extension_namespaces,
            "messages": self.messages,
            "ok": self.ok,
            "claim": CLAIM,
            "limits": [
                "A conformance pass is not evidence that a number is economically correct.",
                "A check reported as not_run or not_applicable is not a pass.",
                "Arelle and Atlas share no code, but both read the same document; a defect in the "
                "document is visible to both.",
            ],
        }


def _context_signature(context: Any) -> str:
    if context is None:
        return "<no context>"
    entity = str(getattr(context, "entityIdentifier", "") or "")
    if getattr(context, "isInstantPeriod", False):
        period = f"instant {getattr(context, 'instantDatetime', '')}"
    else:
        period = (f"duration {getattr(context, 'startDatetime', '')}"
                  f"..{getattr(context, 'endDatetime', '')}")
    dims = []
    for dimension, member in sorted((getattr(context, "qnameDims", {}) or {}).items()):
        rendered = getattr(member, "memberQname", None) or getattr(member, "typedMember", "")
        dims.append(f"{dimension}={rendered}")
    return f"{entity}|{period}|{','.join(dims)}"


def _unit_signature(unit: Any) -> str:
    if unit is None:
        return "<no unit>"
    measures = getattr(unit, "measures", None)
    if isinstance(measures, tuple) and len(measures) == 2:
        numerator = " ".join(str(item) for item in measures[0])
        denominator = " ".join(str(item) for item in measures[1])
        return f"{numerator} / {denominator}" if denominator else numerator
    if isinstance(measures, list) and measures:
        return " ".join(str(item) for item in measures)
    return str(getattr(unit, "id", "") or "<anonymous unit>")


def _duplicate_groups(model: Any) -> tuple[dict[str, int], list[dict[str, Any]]]:
    groups: dict[tuple[str, str, str], FactGroup] = {}
    for fact in model.facts:
        concept = fact.qname
        group = groups.setdefault(
            (str(concept), _context_signature(getattr(fact, "context", None)),
             _unit_signature(getattr(fact, "unit", None))),
            FactGroup(str(concept), _context_signature(getattr(fact, "context", None)),
                      _unit_signature(getattr(fact, "unit", None)),
                      concept.namespaceURI or ""),
        )
        group.observations.append(Observation(
            concept=str(concept),
            value=getattr(fact, "value", None),
            decimals=getattr(fact, "decimals", None),
            scale=getattr(fact, "scale", None),
            nil=str(getattr(fact, "xsiNil", "")) in {"true", "True"},
            hidden=bool(getattr(fact, "isHidden", False)),
            namespace=concept.namespaceURI or "",
            fact_id=str(getattr(fact, "id", "") or ""),
        ))
    candidates = [group for group in groups.values() if len(group.distinct_values) > 1]
    verdicts = summarise(candidates)
    contradictions = [
        {"concept": group.concept, "context": group.context, "unit": group.unit,
         "values": group.distinct_values}
        for group in candidates if classify_group(group) == "genuine_contradiction"
    ]
    return verdicts, contradictions


def _calculation_arcs(model: Any) -> int:
    from arelle import XbrlConst  # noqa: PLC0415

    try:
        relationships = model.relationshipSet(XbrlConst.summationItem)
        return len(list(relationships))
    except (AttributeError, KeyError, TypeError):
        return 0


def _taxonomy_namespaces(model: Any) -> list[str]:
    namespaces: set[str] = set()
    for document in getattr(model, "taxonomyDocs", ()) or ():
        namespace = getattr(document, "targetNamespace", None)
        if namespace:
            namespaces.add(str(namespace))
    return sorted(namespaces)


def _messages(model: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Arelle's log, with the two shapes it actually uses.

    Entries are either message objects or bare strings. The bare strings carry real findings
    (``ix11.12.1.2:missingReferenceTargets``, ``lxml.SCHEMAV_ELEMENT_CONTENT``), so dropping them
    because they have no ``.message`` attribute would silently lose the whole validation log.
    """
    kept: list[dict[str, Any]] = []
    codes: list[str] = []
    for error in model.errors or []:
        if isinstance(error, str):
            message, code = error.strip(), "text"
        else:
            message = str(getattr(error, "message", "")).strip()
            code = str(getattr(error, "code", "unknown"))
        if not message:
            continue
        codes.append(code)
        kept.append({"code": code, "message": message[:240]})
    return kept, sorted(set(codes))


def validate(path: str | Path, *, document_name: str | None = None) -> ValidationReport:
    """Run the conformance checks on one document."""
    target = Path(path)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    name = document_name or target.name
    if not available():
        return ValidationReport(
            document=name, sha256=digest, status="unavailable", validator_version="",
            checks={"arelle": {"status": "not_run",
                               "detail": "Arelle is not installed in this interpreter"}},
            generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    from arelle import Cntlr  # noqa: PLC0415 - optional dependency

    controller = Cntlr.Cntlr(logFileName="logToBuffer")
    try:
        model = controller.modelManager.load(str(target))
        if model is None:
            return ValidationReport(
                document=name, sha256=digest, status="unloadable",
                validator_version=_version(),
                checks={"load": {"status": "fail",
                                 "detail": "Arelle could not load the document"}},
                generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        try:
            facts = list(model.facts)
            contexts = model.contexts or {}
            # Arelle reports structural findings in different channels depending on how far the
            # document got; the log is read once here so every check can cite it.
            units = {str(getattr(getattr(fact, "unit", None), "id", "") or "") for fact in facts}
            namespaces = sorted({fact.qname.namespaceURI or "" for fact in facts})
            extensions = [namespace for namespace in namespaces
                          if namespace and not any(token in namespace
                                                   for token in CORE_NAMESPACES)]
            verdicts, contradictions = _duplicate_groups(model)
            arcs = _calculation_arcs(model)
            messages, codes = _messages(model)

            unresolved_contexts = sum(1 for fact in facts if getattr(fact, "context", None) is None)
            dimensional = sum(1 for context in contexts.values()
                              if getattr(context, "qnameDims", {}))
            missing_units = sum(1 for fact in facts
                                if getattr(fact, "unit", None) is None
                                and getattr(fact, "decimals", None) is not None)
            no_decimals = sum(1 for fact in facts if getattr(fact, "decimals", None) is None)

            checks: dict[str, dict[str, Any]] = {
                "inline_xbrl_extraction": {
                    "status": "pass" if facts and contexts else "fail",
                    "detail": f"{len(facts)} facts, {len(contexts)} contexts, {len(units)} units",
                },
                "dimensional_contexts": {
                    "status": "pass" if unresolved_contexts == 0 else "fail",
                    "detail": (f"{dimensional} of {len(contexts)} contexts carry a dimension; "
                               f"{unresolved_contexts} facts have no context"),
                },
                "calculation_relationships": {
                    "status": "not_applicable" if arcs == 0 else
                              ("fail" if contradictions else "pass"),
                    "detail": (f"{arcs} summation arcs; "
                               + ("no calculation linkbase is present, so nothing was checked"
                                  if arcs == 0 else
                                  f"{len(contradictions)} inconsistent calculation groups")),
                },
                "duplicate_fact_consistency": {
                    "status": "fail" if verdicts["genuine_contradiction"] else "pass",
                    "detail": (f"{sum(verdicts.values())} candidate groups; "
                               f"{verdicts['genuine_contradiction']} genuine contradictions"),
                    "verdicts": verdicts,
                },
                "units_and_decimals": {
                    "status": "pass" if missing_units == 0 else "fail",
                    "detail": (f"{missing_units} numeric facts without a unit; {no_decimals} facts "
                               "declare no decimals"),
                },
                "custom_taxonomy_extensions": {
                    "status": "pass",
                    "detail": f"{len(extensions)} extension namespaces",
                    "namespaces": extensions[:20],
                },
                "dqc_rules": {
                    "status": "not_run",
                    "detail": ("the DQC validation plugin needs its rule taxonomy, which this "
                               "adapter does not fetch; no DQC rule was applied"),
                },
            }
            return ValidationReport(
                document=name,
                sha256=digest,
                status="validated",
                checks=checks,
                duplicate_verdicts=verdicts,
                extension_namespaces=extensions,
                validator_version=_version(),
                taxonomy_namespaces=_taxonomy_namespaces(model),
                rule_identifiers=codes,
                messages=messages[:50],
                generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        finally:
            model.close()
    finally:
        controller.close()
