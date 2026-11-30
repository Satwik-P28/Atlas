"""The equivalence layer must say what it cannot map, not stay silent about it.

Phase 11.2 declared 62 tags over 33 concepts with five classes. Phase 11.3 adds the families Atlas
refuses to map, because an unmapped concept and a deliberately unsupported one look identical to a
caller unless the refusal is declared.
"""

from __future__ import annotations

import pytest

from atlas.core.concepts import CONCEPTS
from atlas.core.equivalence import (Equivalence, UNSUPPORTED_FAMILIES, assess_tag, declared_tags,
                                    mappings_for)

#: Tags that look interchangeable and are not. If any of these ever becomes EXACT, a caller will
#: silently receive a different quantity.
NOT_EXACT = {
    ("net_income", "us-gaap:ProfitLoss"),
    ("equity", "us-gaap:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    ("cash_and_equivalents",
     "us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    ("long_term_debt", "us-gaap:LongTermDebt"),
}


def test_every_registry_tag_is_still_classified() -> None:
    declared = {(mapping.concept, mapping.tag) for mapping in declared_tags()}
    missing = [
        (concept, tag)
        for concept, spec in CONCEPTS.items()
        for tag in (spec.tags if hasattr(spec, "tags") else [])
        if (concept, tag) not in declared and not str(tag).startswith(("dei:", "srt:"))
    ]
    assert not missing, missing


@pytest.mark.parametrize("concept,tag", sorted(NOT_EXACT))
def test_ambiguous_tags_are_never_exact(concept: str, tag: str) -> None:
    assessment = assess_tag(*tag.split(":"))
    assert assessment.equivalence != Equivalence.EXACT


def test_unsupported_families_are_declared_with_a_reason() -> None:
    assert UNSUPPORTED_FAMILIES
    for family, reason in UNSUPPORTED_FAMILIES.items():
        assert reason.strip(), family
        assert len(reason) > 40, family


def test_unknown_tags_are_classified_by_namespace_not_guessed() -> None:
    # A us-gaap tag Atlas has not classified is unresolved: it might be anything.
    assert assess_tag("us-gaap", "ASixPackOfSomething").equivalence == Equivalence.UNRESOLVED
    # A filer extension is issuer-specific: comparable inside that filer, never across issuers.
    assert assess_tag("http://example.com/atlas/ext", "AdjustedEbita").equivalence \
        == Equivalence.ISSUER_SPECIFIC


def test_conditional_mappings_carry_their_condition() -> None:
    for concept in ("revenue", "short_term_debt", "capex"):
        for mapping in mappings_for(concept):
            if mapping.equivalence == Equivalence.CONDITIONAL:
                assert mapping.condition.strip(), (concept, mapping.tag)
