"""ATL-ADV-001: adversarial verification of the research-memo evidence certificate.

An evidence certificate is the memo's claim register, the verifier that fills each claim's
``verification`` block, the section that renders the claim sentences, and the export
manifest that seals the bytes. An adversary hands over a certificate with one field changed.
If verification or rendering still presents it as sound, the certificate is not sound.

The synthetic evidence and memo builders already exist in
``tests/test_phase9_3_research_memo.py``. They are imported rather than duplicated so this
module tests the verifier, not a second copy of the fixtures. One test runs the real
``ResearchMemoService.build`` against the committed SEC fixture, because a seal rebuilt in a
fixture does not exercise the production seal.

Tests that fail are the defect reproductions. Each one demands the specific rejection reason
the defect is about, so a fix for a different reason does not satisfy it. Tests named
``..._still_...`` and the characterisation tests are controls that pass today.

Run only this file:

    .venv/bin/python -m pytest tests/test_atl_adv_001_certificate_attacks.py -q
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from atlas.research import claims as claim_contract
from atlas.research.memo import (
    ResearchMemoService,
    memo_hash,
    render_markdown,
    verify_export,
)
from atlas.storage.db import Database
from test_phase9_3_research_memo import (  # noqa: E402 - shared adversarial fixtures
    _by_key,
    _claims,
    _evidence,
    _memo,
    _seed,
)

ROOT = Path(__file__).resolve().parents[1]
FABRICATED = "9,999,999,999.00"
LABEL = re.compile(r"_\[(?P<claim_type>[a-z_]+), (?P<outcome>[a-z_]+)\]_$")


@pytest.fixture(scope="module")
def phase9(tmp_path_factory):
    """The committed SEC fixture, so one test can run the real build path."""
    path = tmp_path_factory.mktemp("atl-adv-001-cert") / "phase9.db"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_phase9_db.py"),
         "--db", str(path), "--tickers", "AAPL"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    db = Database(path, create=False)
    yield db
    db.close()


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


def _period_reason(result):
    """Checks or diagnostics that name the period as the reason for a rejection."""
    verification = result["verification"]
    checks = [
        check for check in verification["checks"]
        if not check["passed"] and "period" in f"{check['name']} {check['detail']}".lower()
    ]
    diagnostics = [
        item for item in verification["diagnostics"]
        if "period" in f"{item.get('code', '')} {item.get('detail', '')}".lower()
    ]
    return checks + diagnostics


# ------------------------------------------------------------------ defect reproductions
def test_derived_claim_with_a_relabelled_period_must_not_verify(db):
    """Attack 1: change one period label on a derived claim, keep both input values.

    ``_verify_inputs`` marks an input ``matched`` as soon as a stored value equals the claim
    input. When the stored period differs it also appends an ``input <key> period`` check
    with ``passed: False``, but no diagnostic. The outcome reads only diagnostics and
    arithmetic, so the claim is published as ``verified``.

    The assertion requires a period-specific reason, so a fix that rejects the claim for an
    unrelated reason does not satisfy it.
    """
    _seed(db)
    margin = _by_key(_claims(db), "net_margin")
    assert margin["verification"]["outcome"] == "verified"

    margin["period"]["end"] = "2023-03-31"
    result = claim_contract.verify_claim(db, margin)
    outcome = result["verification"]["outcome"]
    reasons = _period_reason(result)
    assert outcome != "verified" and reasons, (
        "a derived claim whose inputs are stored under a different period is not rejected "
        f"for the period: outcome {outcome!r}, period reasons {reasons}, failed checks "
        f"{[c for c in result['verification']['checks'] if not c['passed']]}"
    )


def test_factual_claim_with_the_period_label_removed_must_not_verify(db):
    """Attack 2: delete the period label and change nothing else.

    The period comparison runs only ``if claim["period"].get("end")``. With the label gone
    the comparison is skipped, so a claim whose own sentence still names a period verifies
    without any record for that period being compared.

    The assertion requires the temporal reason, not just any rejection, and not a change to
    the rendered text.
    """
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    assert revenue["verification"]["outcome"] == "verified"
    assert "2024-03-31" in revenue["statement"]

    revenue["period"] = {}
    result = claim_contract.verify_claim(db, revenue)
    outcome = result["verification"]["outcome"]
    reasons = _period_reason(result)
    assert outcome != "verified" and reasons, (
        "a period-dependent factual claim with the period label removed verifies without "
        f"the stored period being compared: outcome {outcome!r}, period reasons {reasons}"
    )


def test_an_unsupported_number_must_not_be_presented_as_fully_verified(db):
    """Attack 3: put a number the evidence does not hold into the printed sentence.

    An unsupported numerical statement must not be presented as fully verified. Two
    corrections satisfy this: rejecting the claim, or rebuilding the sentence from the
    verified structured value so the fabricated number is not printed. The assertion parses
    the rendered label exactly, so ``partially_verified`` does not read as ``verified``.
    """
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    memo = _memo_with_a_claim_section(db, [revenue])

    revenue["statement"] = f"Revenue was {FABRICATED} USD for period 2024-03-31."
    fresh = claim_contract.verify_claim(db, revenue)
    memo["claims"] = [fresh]
    markdown = render_markdown(memo)

    observed = [
        line for line in markdown.splitlines()
        if (match := LABEL.search(line)) and match.group("claim_type") == "observed_fact"
    ]
    assert observed, "no observed_fact line reached the renderer; the section did not render"
    fully_verified = [
        line for line in observed
        if LABEL.search(line).group("outcome") == "verified"
    ]
    presented = [line for line in fully_verified if FABRICATED in line]
    assert not presented, (
        "the memo prints a number that is not the evidenced one and labels it fully "
        f"verified; value field {fresh['value']!r}, printed line {presented[0]!r}"
    )


def test_model_output_value_swap_must_change_verification(db):
    """Attack 4: replace a model output value and keep the audit metadata.

    ``model_output`` verification checks the model name, version, compiler, arithmetic flag
    and assumption list. It never compares ``value`` with a recorded model output. The
    assertion requires a diagnostic about the value, the recorded output or the fingerprint,
    so rejecting the claim for an unrelated reason does not satisfy it.
    """
    _seed(db)
    claim = _by_key(_claims(db), "dcf.value_per_share")
    assert claim["verification"]["outcome"] == "verified"

    claim["value"] = "999.99"
    claim["statement"] = "Compiled FCFF DCF returns value per share = 999.99 USD."
    result = claim_contract.verify_claim(db, claim)
    outcome = result["verification"]["outcome"]
    correspondence = [
        item for item in result["verification"]["diagnostics"]
        if item["code"] in {"value_mismatch", "model_output_mismatch", "model_fingerprint_mismatch"}
        or any(word in item.get("detail", "").lower() for word in ("output", "fingerprint", "value"))
    ]
    assert outcome != "verified" and correspondence, (
        "a model-output value is replaced without a correspondence failure: outcome "
        f"{outcome!r}, diagnostics {result['verification']['diagnostics']}"
    )


def test_the_declared_memo_hash_is_never_checked(db):
    """Attack 5b: replace the manifest's declared memo hash with zeros.

    The declared ``memo_content_hash`` is only tested for presence. This assertion does not
    demand a field name: it requires that the verifier reports a difference that concerns the
    memo hash. Rejecting the document outright is also accepted.
    """
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format="json")
    clean = verify_export(export)

    zeroed = json.loads(json.dumps(export))
    zeroed["manifest"]["memo_content_hash"] = "0" * 64
    try:
        altered = verify_export(zeroed)
    except Exception:  # rejecting an inconsistent document is an acceptable outcome
        return

    changed = {key for key in set(clean) | set(altered) if clean.get(key) != altered.get(key)}
    memo_related = {key for key in changed if "memo" in key.lower()}
    assert memo_related, (
        "an invalid declared memo hash produces no memo-related difference in the verdict; "
        f"changed keys {sorted(changed)}, verdict {altered}"
    )


def test_the_published_memo_hash_is_recomputable_from_a_real_build(phase9):
    """Attack 5c: recompute the memo hash of a memo from the production build path.

    ``build`` computes ``content_hash``, then sets ``memo_id`` and ``manifest.memo_id``.
    ``_hashable`` excludes the top-level ``memo_id`` but keeps ``manifest.memo_id``, so the
    published hash cannot be recomputed from the published memo. This runs the real
    ``ResearchMemoService.build``, not a fixture that rebuilds the seal.
    """
    memo = ResearchMemoService(phase9).build("AAPL")
    assert memo["manifest"].get("memo_id") == memo["memo_id"]
    assert memo_hash(memo) == memo["content_hash"], (
        "the published memo hash cannot be recomputed from the published memo: memo_hash "
        "covers manifest.memo_id, which build() writes after the hash"
    )


# ------------------------------------------------------------------------------ controls
def test_export_verification_reports_byte_consistency_only(db):
    """Characterisation, not a defect claim.

    This records what ``verify_export`` returns today: byte consistency and the presence of
    the declared memo hash, and nothing about authenticity. Whether export integrity must go
    beyond byte consistency is an owner decision, so this test states the current behaviour
    instead of prescribing a verdict.
    """
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format="json")
    verdict = verify_export(export)
    assert verdict["content_hash_matches"] is True
    assert verdict["memo_hash_present"] is True
    assert "memo_hash_matches" not in verdict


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


def test_a_clean_export_is_byte_stable(db):
    """Control: byte stability and byte consistency only. Nothing about memo integrity."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    first = service.export(saved["object_id"], format="json")
    second = service.export(saved["object_id"], format="json")
    assert first["content"] == second["content"]
    assert verify_export(first)["content_hash_matches"] is True
