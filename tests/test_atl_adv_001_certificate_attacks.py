"""ATL-ADV-001: adversarial verification of the research-memo evidence certificate.

An evidence certificate is the memo's claim register, the verifier that fills each claim's
``verification`` block, and the export manifest that seals the bytes. An adversary hands over
a certificate with one field changed. If verification still says ``verified``, the
certificate is unsound and the memo can publish a confident number that no stored evidence
supports.

The synthetic evidence and memo builders already exist in
``tests/test_phase9_3_research_memo.py``. They are imported rather than duplicated so this
module tests the verifier, not a second copy of the fixtures.

Tests that fail are the defect reproductions; each failure message names the mutation that
survives verification. Tests named ``..._is_rejected`` are controls that pass today.

Run only this file:

    .venv/bin/python -m pytest tests/test_atl_adv_001_certificate_attacks.py -q
"""

from __future__ import annotations

import hashlib
import json

from atlas.research import claims as claim_contract
from atlas.research.memo import ResearchMemoService, render_markdown, verify_export
from test_phase9_3_research_memo import (  # noqa: E402 - shared adversarial fixtures
    _analysis,
    _by_key,
    _claims,
    _memo,
    _seed,
)


# ------------------------------------------------------------------ defect reproductions
def test_derived_claim_with_a_relabelled_period_must_not_verify(db):
    """Attack 1: change one period label on a derived claim, keep both input values.

    ``_verify_inputs`` records ``input <key> period`` with ``passed: False`` when an input
    record covers a different period, but it appends no diagnostic. The outcome test only
    reads diagnostics, so the claim is published as ``verified`` while one of its own checks
    says the input does not cover the claimed period.
    """
    _seed(db)
    margin = _by_key(_claims(db), "net_margin")
    assert margin["verification"]["outcome"] == "verified"

    margin["period"]["end"] = "2023-03-31"
    result = claim_contract.verify_claim(db, margin)
    failed = [check for check in result["verification"]["checks"] if not check["passed"]]
    assert result["verification"]["outcome"] != "verified", (
        "a derived claim whose inputs cover a different period still verifies; "
        f"failed checks with no diagnostic: {failed}"
    )


def test_observed_fact_with_no_period_label_must_not_verify(db):
    """Attack 2: delete the period label from a factual claim.

    The period check in ``verify_claim`` runs only ``if claim["period"].get("end")``. With
    the label removed the check is skipped and the claim verifies against any stored period,
    so the certificate cannot say which period it certifies.
    """
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    revenue["period"] = {}
    revenue["statement"] = "Revenue was 100,000,000.00 USD for period unknown."

    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] != "verified", (
        "a factual claim with no period label verifies against an arbitrary stored period"
    )


def test_observed_fact_statement_number_must_match_the_verified_value(db):
    """Attack 3: swap the number in the sentence the memo renders.

    Verification checks ``value`` against the evidence but never parses ``statement``.
    Markdown and HTML render ``statement`` verbatim, so the report can print a confident
    number that is not the evidenced one.
    """
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    revenue["statement"] = "Revenue was 9,999,999,999.00 USD for period 2024-03-31."
    rendered = render_markdown(_memo(db, claims=[revenue]))

    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] != "verified", (
        "the rendered sentence can state an arbitrary number while verification reports "
        f"'verified' for the unchanged value field; rendered tail: {rendered.splitlines()[-6:]}"
    )


def test_model_output_value_swap_must_change_verification(db):
    """Attack 4: replace a model output value and keep the audit metadata.

    ``model_output`` verification checks the model name, version, compiler, arithmetic flag
    and assumption list. It never compares ``value`` with a recorded model output, so a
    swapped per-share value verifies unchanged under the same fingerprint.
    """
    _seed(db)
    claim = _by_key(_claims(db), "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"

    claim["value"] = "999.99"
    claim["statement"] = "Compiled FCFF DCF returns value per share = 999.99 USD."
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        "a model-output value can be replaced without changing verification; the value is "
        "not bound to the audited output or the fingerprint"
    )


def test_export_verification_recomputes_the_memo_hash(db):
    """Attack 5: reseal a tampered export, then forge the memo hash.

    ``verify_export`` compares the SHA-256 of ``content`` with a hash carried inside the same
    manifest. Both sides are attacker-controlled, and the manifest's memo hash is only
    checked for presence, never recomputed from the memo.
    """
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format="json")

    payload = json.loads(export["content"])
    tampered = next(
        claim for claim in payload["memo"]["claims"] if claim["claim_type"] == "observed_fact"
    )
    tampered["value"] = "1"
    tampered["statement"] = "Revenue was 1.00 USD for period 2024-03-31."
    content = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    export["content"] = content
    export["manifest"]["content_hash"] = hashlib.sha256(content.encode("utf-8")).hexdigest()

    resealed = verify_export(export)
    assert resealed["content_hash_matches"] is True
    assert resealed.get("memo_hash_matches") is False, (
        "a resealed export with an altered claim is not detected: verify_export never "
        "recomputes the memo content hash from the memo"
    )

    export["manifest"]["memo_content_hash"] = "0" * 64
    assert verify_export(export).get("memo_hash_matches") is False, (
        "a manifest whose memo content hash was replaced with zeros still verifies"
    )


# ------------------------------------------------------------------------------ controls
def test_value_swap_in_the_value_field_is_rejected(db):
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    revenue["value"] = "20000000"
    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] == "unsupported"
    assert any(item["code"] == "value_mismatch" for item in result["verification"]["diagnostics"])


def test_reordering_evidence_does_not_change_the_certificate(db):
    """Reordering the cited ids is a no-op: identifiers are sorted and de-duplicated."""
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    before = claim_contract.verify_claim(db, revenue)
    revenue["evidence_ids"] = list(reversed(revenue["evidence_ids"]))
    assert before["verification"] == claim_contract.verify_claim(db, revenue)["verification"]


def test_swapping_cited_records_between_two_claims_is_rejected(db):
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    revenue["evidence_ids"] = ["EVD-2"]
    assert claim_contract.verify_claim(db, revenue)["verification"]["outcome"] == "unsupported"


def test_wrong_unit_is_rejected(db):
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    db.execute("UPDATE evidence SET unit='shares' WHERE evidence_id='EVD-1'")
    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] == "unsupported"
    assert any(item["code"] == "unit_mismatch" for item in result["verification"]["diagnostics"])
