"""ATL-ADV-001: adversarial verification of the research-memo evidence certificate.

An evidence certificate is the memo's claim register, the verifier that fills each claim's
``verification`` block, the section that renders the claim sentences, and the export
manifest that seals the bytes. An adversary hands over a certificate with one field changed.
If verification or rendering still presents it as sound, the certificate is not sound.

The synthetic evidence and memo builders already exist in
``tests/test_phase9_3_research_memo.py``. They are imported rather than duplicated so this
module tests the verifier, not a second copy of the fixtures.

Tests that fail are the defect reproductions; each failure message names the mutation that
survives verification. Tests named ``..._still_...`` are controls that pass today and must
keep passing after any fix.

Run only this file:

    .venv/bin/python -m pytest tests/test_atl_adv_001_certificate_attacks.py -q
"""

from __future__ import annotations

import hashlib
import json

from atlas.research import claims as claim_contract
from atlas.research.memo import (
    ResearchMemoService,
    memo_hash,
    render_markdown,
    verify_export,
)
from test_phase9_3_research_memo import (  # noqa: E402 - shared adversarial fixtures
    _by_key,
    _claims,
    _evidence,
    _memo,
    _seed,
)


def _memo_with_a_claim_section(db, claims):
    """Build the fixture memo and add a section that renders ``claims``.

    The stock fixture has one section whose ``claim_ids`` list is empty, so the Markdown
    renderer never prints a claim sentence. A rendering claim needs a section that
    references the claim id.
    """
    memo = _memo(db, claims=claims)
    memo["sections"] = [{
        "id": "numerical_validation",
        "title": "Numerical validation",
        "claim_ids": [claim["claim_id"] for claim in claims],
        "items": [],
        "notes": [],
    }]
    return memo


# ------------------------------------------------------------------ defect reproductions
def test_derived_claim_with_a_relabelled_period_must_not_verify(db):
    """Attack 1: change one period label on a derived claim, keep both input values.

    ``_verify_inputs`` marks an input ``matched`` as soon as a stored value equals the claim
    input. When the stored period differs it also appends an ``input <key> period`` check
    with ``passed: False``, but no diagnostic. The outcome test reads only diagnostics and
    arithmetic reproduction, so the claim is published as ``verified`` while one of its own
    checks says an input does not cover the claimed period.
    """
    _seed(db)
    margin = _by_key(_claims(db), "net_margin")
    assert margin["verification"]["outcome"] == "verified"

    margin["period"]["end"] = "2023-03-31"
    result = claim_contract.verify_claim(db, margin)
    failed = [check for check in result["verification"]["checks"] if not check["passed"]]
    assert result["verification"]["outcome"] != "verified", (
        "a derived claim whose inputs are stored under a different period still verifies; "
        "the failed period checks raise no diagnostic and do not reach the outcome; "
        f"failed checks: {failed}"
    )


def test_factual_claim_with_the_period_label_removed_must_not_verify(db):
    """Attack 2: delete the period label and change nothing else.

    The period comparison in ``verify_claim`` runs only ``if claim["period"].get("end")``.
    With the label removed the comparison is skipped, so a claim whose own sentence still
    names a period verifies without any record for that period being looked at.
    """
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    assert revenue["verification"]["outcome"] == "verified"
    assert "2024-03-31" in revenue["statement"]

    revenue["period"] = {}
    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] != "verified", (
        "a period-dependent factual claim with the period label removed verifies without "
        "the stored period being compared; the sentence still names 2024-03-31"
    )


def test_the_rendered_statement_number_must_match_the_verified_value(db):
    """Attack 3: swap the number the memo prints, keep the value and the evidence ids.

    Verification compares ``value`` with the stored record but never reads ``statement``.
    Markdown renders ``statement`` verbatim in its section. The certificate therefore can
    carry a ``verified`` label and print a number that no stored evidence supports.
    """
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    memo = _memo_with_a_claim_section(db, [revenue])

    revenue["statement"] = "Revenue was 9,999,999,999.00 USD for period 2024-03-31."
    fresh = claim_contract.verify_claim(db, revenue)
    memo["claims"] = [fresh]
    markdown = render_markdown(memo)

    printed = next(line for line in markdown.splitlines() if "9,999,999,999.00" in line)
    labelled_verified = "verified" in printed
    assert fresh["verification"]["outcome"] != "verified" and not labelled_verified, (
        "the memo prints a number that is not the evidenced one and labels it verified; "
        f"value field {fresh['value']!r}, printed line {printed!r}"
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


def test_a_resealed_export_is_indistinguishable_from_a_clean_one(db):
    """Attack 5a: edit a claim, reseal the export, and ask the verifier for a verdict.

    ``verify_export`` compares the SHA-256 of ``content`` with a hash carried inside the
    same attacker-supplied manifest. Both sides can be recomputed by the attacker, so a
    resealed export verifies exactly like the clean one. Detecting this needs a commitment
    the attacker cannot recompute; the verifier has none.
    """
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format="json")

    payload = json.loads(export["content"])
    memo = payload["memo"]
    altered = next(claim for claim in memo["claims"] if claim["claim_type"] == "observed_fact")
    altered["value"] = "1"
    altered["statement"] = "Revenue was 1.00 USD for period 2024-03-31."
    memo["content_hash"] = memo_hash(memo)
    memo["manifest"]["content_hash"] = memo["content_hash"]

    resealed = dict(export)
    resealed["content"] = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    resealed["manifest"] = dict(export["manifest"])
    resealed["manifest"]["content_hash"] = hashlib.sha256(
        resealed["content"].encode("utf-8")
    ).hexdigest()

    verdict = verify_export(resealed)
    assert verdict["content_hash_matches"] is False or verdict["memo_hash_present"] is False, (
        "a resealed export with a fabricated claim returns the same verdict as the clean "
        f"export: {verdict}; byte consistency is the only integrity check"
    )


def test_the_manifest_memo_hash_is_never_compared_with_the_memo(db):
    """Attack 5b: replace the manifest's memo hash with zeros.

    The manifest field ``memo_content_hash`` is only tested for presence
    (``memo_hash_present``). Replacing it with 64 zeros leaves every verdict unchanged, so
    the field records nothing that verification checks.
    """
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format="json")
    clean = verify_export(export)

    zeroed = json.loads(json.dumps(export))
    zeroed["manifest"]["memo_content_hash"] = "0" * 64
    assert verify_export(zeroed) != clean, (
        "the manifest's memo hash is never compared with the memo: a manifest whose memo "
        f"hash is 64 zeros returns the identical verdict {clean}"
    )


def test_the_memo_hash_survives_the_manifest_seal_order(db):
    """Attack 5c: recompute the memo hash from a memo sealed in the order ``build`` uses.

    ``build`` computes ``content_hash``, then sets ``memo_id`` and ``manifest.memo_id``.
    ``_hashable`` excludes the top-level ``memo_id`` but keeps ``manifest.memo_id``, so the
    published hash cannot be recomputed from the published memo.
    """
    _seed(db)
    memo = _memo(db)
    sealed = memo["content_hash"]
    memo["memo_id"] = f"RMO-{sealed[:16]}"
    memo["manifest"]["memo_id"] = memo["memo_id"]
    memo["manifest"]["content_hash"] = sealed
    assert memo_hash(memo) == sealed, (
        "the published memo hash cannot be recomputed from the published memo: memo_hash "
        "covers manifest.memo_id, which build() writes after the hash"
    )


# ------------------------------------------------------------------------------ controls
def test_a_derived_claim_with_matching_periods_still_verifies(db):
    """Control: the fix for attack 1 must not reject a consistent derived claim."""
    _seed(db)
    margin = _by_key(_claims(db), "net_margin")
    result = claim_contract.verify_claim(db, margin)
    assert result["verification"]["outcome"] == "verified"
    assert all(check["passed"] for check in result["verification"]["checks"])


def test_value_swap_in_the_value_field_is_rejected(db):
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    revenue["value"] = "20000000"
    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] == "unsupported"
    assert any(item["code"] == "value_mismatch" for item in result["verification"]["diagnostics"])


def test_reordering_two_cited_records_does_not_change_the_verification(db):
    """Reordering is a no-op. Two real records are cited so the order can differ."""
    _seed(db)
    _evidence(db, evidence_id="EVD-1B", concept="revenue", value="100000000")
    revenue = _by_key(_claims(db), "revenue")
    revenue["evidence_ids"] = ["EVD-1", "EVD-1B"]
    forward = claim_contract.verify_claim(db, revenue)
    assert forward["verification"]["outcome"] == "verified"

    revenue["evidence_ids"] = ["EVD-1B", "EVD-1"]
    assert len(revenue["evidence_ids"]) == 2
    reversed_result = claim_contract.verify_claim(db, revenue)
    assert reversed_result["verification"] == forward["verification"]


def test_swapping_the_cited_record_is_rejected(db):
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


def test_a_clean_export_round_trips(db):
    """Control: the export of an untouched memo is stable and byte-consistent."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    first = service.export(saved["object_id"], format="json")
    second = service.export(saved["object_id"], format="json")
    assert first["content"] == second["content"]
    assert verify_export(first)["content_hash_matches"] is True
