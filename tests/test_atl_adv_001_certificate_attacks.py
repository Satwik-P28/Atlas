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

Tests that fail are the defect reproductions. A test named ``provisional_...`` depends on a
policy the owner has not settled; it records current behaviour and must be re-read when that
policy is decided. The characterisation tests pass today and record what the code does; they
do not prescribe a contract.

Run only this file:

    .venv/bin/python -m pytest tests/test_atl_adv_001_certificate_attacks.py -q
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from atlas.core.errors import IntegrityViolation
from atlas.research import claims as claim_contract
from atlas.research.objects import canonical, content_hash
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
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
FAILURE_MARKERS = {"mismatch", "mismatched", "fail", "failed", "invalid", "absent", "missing"}
_ABSENT = object()
_FACTUAL_CLAIM_KEYS = ("revenue", "net_margin", "dcf.value_per_share")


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


def _observed_lines(markdown):
    """Rendered claim lines as ``(outcome label, line)`` for observed facts."""
    found = []
    for line in markdown.splitlines():
        match = LABEL.search(line)
        if match and match.group("claim_type") == "observed_fact":
            found.append((match.group("outcome"), line))
    return found


def _financial_numbers(line):
    """Numbers in a rendered sentence, with date literals removed first.

    Bounded on purpose: this separates ISO dates from financial numbers and keeps a leading
    minus sign. It is not a general parser, and it does not try to read scaled or rounded
    forms.
    """
    return [Decimal(token.replace(",", "")) for token in NUMBER.findall(DATE.sub(" ", line))]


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


def _is_failure_verdict(value):
    """A value that reads as a failed check, not as extra metadata."""
    if value is False or value is None:
        return True
    return isinstance(value, str) and value.strip().lower() in FAILURE_MARKERS


# ------------------------------------------------------------------ defect reproductions
def test_derived_claim_with_a_relabelled_period_must_not_verify(db):
    """Attack 1: change one period label on a derived claim, keep both input values.

    ``_verify_inputs`` marks an input ``matched`` as soon as a stored value equals the claim
    input. When the stored period differs it also appends an ``input <key> period`` check
    with ``passed: False``, but no diagnostic. The outcome reads only diagnostics and
    arithmetic, so the claim is published as ``verified``.

    The assertion requires a non-verified outcome plus period-related diagnostic evidence. It
    does not establish that the period is the only cause of a future refusal.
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
        f"with period evidence: outcome {outcome!r}, period reasons {reasons}, failed checks "
        f"{[c for c in result['verification']['checks'] if not c['passed']]}"
    )


def test_provisional_factual_claim_with_the_period_label_removed_must_not_verify(db):
    """Permanent regression (owner decision): delete the period label and change nothing else.

    Every factual numeric claim must carry an explicit temporal scope. Removing the period
    must produce ``missing_period_label`` and prevent ``verified``. The historical test name is
    kept so the finding node stays stable.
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
    """Attack 3: put a number the evidence does not hold into a printed sentence.

    Both claims are verified fresh after the mutation and rendered in one memo, so a
    corrected verifier is exercised. The bounded numerical rule is: a line labelled exactly
    ``verified`` must carry exactly one financial number, it must equal the claim's verified
    value (sign kept), and the claim's unit must appear. Dates are removed before the numbers
    are read.

    A valid control claim must satisfy that rule. An invalid claim satisfies the test if it is
    refused (no line, or any other label) or rendered with its verified value. Suppressing
    every financial claim fails the control.
    """
    _seed(db)
    claims = _claims(db)
    control = _by_key(claims, "revenue")
    invalid = _by_key(claims, "net_income")
    invalid["statement"] = f"Net income was {FABRICATED} USD for period 2024-03-31."

    fresh_control = claim_contract.verify_claim(db, control)
    fresh_invalid = claim_contract.verify_claim(db, invalid)
    memo = _memo_with_a_claim_section(db, [control, invalid])
    memo["claims"] = [fresh_control, fresh_invalid]
    rendered = _observed_lines(render_markdown(memo))

    control_lines = [entry for entry in rendered if "Revenue" in entry[1]]
    assert len(control_lines) == 1, (
        "the valid control claim must render exactly one line; "
        f"rendered observed lines: {rendered}"
    )
    control_label, control_line = control_lines[0]
    control_numbers = _financial_numbers(control_line)
    assert (
        control_label == "verified"
        and control_numbers == [Decimal(control["value"])]
        and control["unit"] in control_line
    ), (
        "the valid control claim is not presented with its verified value: label "
        f"{control_label!r}, numbers {control_numbers}, value {control['value']!r}, "
        f"line {control_line!r}"
    )

    invalid_lines = [entry for entry in rendered if entry != control_lines[0]]
    presented = [
        (label, line) for label, line in invalid_lines
        if label == "verified"
        and not (
            _financial_numbers(line) == [Decimal(invalid["value"])]
            and invalid["unit"] in line
        )
    ]
    assert not presented, (
        "the memo presents a number that is not the verified value under a fully verified "
        f"label; verified value {invalid['value']!r}, line {presented[0][1]!r}"
    )


def test_model_output_value_swap_must_change_verification(db):
    """Attack 4: replace a model output value and keep the audit metadata.

    ``model_output`` verification checks the model name, version, compiler, arithmetic flag
    and assumption list. It never compares ``value`` with a recorded model output.

    The assertion requires a non-verified outcome plus a diagnostic about the value, the
    recorded output or the fingerprint. A diagnostic in that category is not proof that the
    value is bound to an audited output; it is evidence that the failure is reported in the
    right category.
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
        "a model-output value is replaced without a correspondence diagnostic: outcome "
        f"{outcome!r}, diagnostics {result['verification']['diagnostics']}"
    )


def test_provisional_the_declared_memo_hash_is_never_checked(db):
    """Permanent regression (owner decision): replace the declared memo hash with zeros.

    A declared memo hash is a mandatory content-integrity commitment. A malformed or
    mismatched declared hash raises ``IntegrityViolation``; any other exception propagates and
    fails the test, because an unrelated runtime failure is not a refusal. The historical test
    name is kept so the finding node stays stable.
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
    except IntegrityViolation:
        return
    changed = {key for key in set(clean) | set(altered) if clean.get(key) != altered.get(key)}
    failures = [
        key for key in changed
        if "memo" in key.lower() and _is_failure_verdict(altered.get(key))
    ]
    assert failures, (
        "an invalid declared memo hash produces no failed memo check, only "
        f"{'informational metadata' if changed else 'no difference'}: changed keys "
        f"{sorted(changed)}, verdict {altered}"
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


def test_a_memo_hash_ignores_the_derived_memo_id(db):
    """Control for attack 5c: the derived memo id must not change the hash."""
    _seed(db)
    memo = _memo(db)
    baseline = memo_hash(memo)
    memo["memo_id"] = f"RMO-{baseline[:16]}"
    memo["manifest"]["memo_id"] = memo["memo_id"]
    assert memo_hash(memo) == baseline


# --------------------------------------------------------------- characterisation tests
def test_export_verification_reports_byte_consistency_for_an_untouched_export(db):
    """Characterisation, not a contract.

    Records what ``verify_export`` returns for an untouched export today: byte consistency
    and a presence flag. It makes no claim about whether that is the intended contract, and
    it does not forbid a future verifier from adding stronger checks.
    """
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    verdict = verify_export(service.export(saved["object_id"], format="json"))
    assert verdict["content_hash_matches"] is True
    assert verdict["memo_hash_present"] is True
    assert verdict["actual"] == verdict["expected"]


def test_a_resealed_export_stays_byte_consistent(db):
    """Characterisation of the bytes only.

    An export whose claim was edited and whose digests were recomputed still has content
    that matches its own digest. The check reads the export bytes directly, so it does not
    call ``verify_export`` at all: a future verifier that refuses a resealed export outright
    cannot fail this test.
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

    assert hashlib.sha256(resealed["content"].encode("utf-8")).hexdigest() == (
        resealed["manifest"]["content_hash"]
    ), "the resealed bytes do not match the digest recorded with them"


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
    """Reordering is a no-op. Two real records are cited so the order can differ.

    ATL-ADV-002 D3-T4c (tests/test_atl_adv_002_verification_integrity.py) makes two cited
    rows with different evidence ids an explicit ``filing_identity_ambiguous`` refusal.
    """
    _seed(db)
    _evidence(db, evidence_id="EVD-1B", concept="revenue", value="100000000")
    revenue = _by_key(_claims(db), "revenue")
    revenue["evidence_ids"] = ["EVD-1", "EVD-1B"]
    forward = claim_contract.verify_claim(db, revenue)
    assert forward["verification"]["outcome"] == "unsupported"
    assert any(
        item["code"] == "filing_identity_ambiguous"
        for item in forward["verification"]["diagnostics"]
    )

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


def test_missing_period_label_is_reported_for_every_factual_claim_type(db):
    """Control for attack 2: reported, derived and model claims all need a temporal scope."""
    _seed(db)
    claims = _claims(db)
    for key in ("revenue", "net_margin", "dcf.value_per_share"):
        claim = json.loads(json.dumps(_by_key(claims, key)))
        claim["period"] = {}
        result = claim_contract.verify_claim(db, claim)
        assert result["verification"]["outcome"] != "verified", (
            f"missing period on {key} did not stop verified: {result['verification']}"
        )
        assert any(
            item["code"] == "missing_period_label"
            for item in result["verification"]["diagnostics"]
        ), f"missing_period_label absent for {key}: {result['verification']['diagnostics']}"


def test_factual_claims_with_explicit_periods_still_verify(db):
    """Positive control: the temporal-scope rule keeps valid factual claims verified."""
    _seed(db)
    claims = _claims(db)
    for key in ("revenue", "net_margin", "dcf.value_per_share"):
        claim = _by_key(claims, key)
        assert claim["verification"]["outcome"] == "verified", (
            f"valid claim {key} is not verified: {claim['verification']}"
        )


def test_atemporal_non_factual_claims_do_not_require_a_period_label(db):
    """Control: structural metadata and assumptions stay outside the factual rule."""
    _seed(db)
    for key in ("assumption.wacc", "disclosure.business_model"):
        claim = _by_key(_claims(db), key)
        claim["period"] = {}
        result = claim_contract.verify_claim(db, claim)
        assert result["verification"]["outcome"] == claim_contract.NON_FACTUAL_OUTCOME
        assert not any(
            item["code"] == "missing_period_label"
            for item in result["verification"]["diagnostics"]
        )


def test_unknown_period_in_the_statement_is_not_covered_by_the_period_field(db):
    """Control: a structured period must not hide an ambiguous published statement."""
    _seed(db)
    revenue = _by_key(_claims(db), "revenue")
    revenue["statement"] = "Revenue was 100000000 USD for period unknown."
    result = claim_contract.verify_claim(db, revenue)
    assert result["verification"]["outcome"] != "verified"
    assert any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    )


def test_declared_memo_hash_rejects_missing_and_malformed_exports(db):
    """Control for attack 5b: a declared memo hash is mandatory and well formed."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format="json")
    clean = verify_export(export)
    assert clean["content_hash_matches"] is True
    assert clean["memo_hash_present"] is True

    malformed = json.loads(json.dumps(export))
    malformed["manifest"]["memo_content_hash"] = "not-a-sha256"
    with pytest.raises(IntegrityViolation):
        verify_export(malformed)

    missing = json.loads(json.dumps(export))
    missing["manifest"].pop("memo_content_hash", None)
    with pytest.raises(IntegrityViolation):
        verify_export(missing)


def test_load_and_export_refuse_a_mismatched_declared_memo_hash(db):
    """Control: verification runs on load and export build, not only on a returned verdict."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    row = db.query_one(
        "SELECT document_json FROM research_object WHERE object_id = ?",
        (saved["object_id"],),
    )
    document = json.loads(row["document_json"])
    document["spec"]["content_hash"] = "0" * 64
    db.execute(
        "UPDATE research_object SET document_json = ?, content_hash = ? WHERE object_id = ?",
        (canonical(document), content_hash(document), saved["object_id"]),
    )
    with pytest.raises(IntegrityViolation):
        service.get(saved["object_id"])
    with pytest.raises(IntegrityViolation):
        service.export(saved["object_id"], format="json")


@pytest.mark.parametrize("claim_key", _FACTUAL_CLAIM_KEYS)
@pytest.mark.parametrize(
    "period",
    [
        pytest.param(_ABSENT, id="absent"),
        pytest.param(None, id="none"),
        pytest.param("2024-03-31", id="string"),
        pytest.param(["2024-03-31"], id="list"),
        pytest.param(20240331, id="integer"),
        pytest.param({}, id="empty-object"),
        pytest.param({"start": "2024-01-01"}, id="start-only"),
    ],
)
def test_temporal_scope_rejects_bad_period_shapes_for_every_factual_claim(db, claim_key, period):
    """Regression control: absent or non-object period values never crash and never verify."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    if period is _ABSENT:
        claim.pop("period", None)
    else:
        claim["period"] = period
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        f"bad period shape {period!r} on {claim_key} still verified: {result['verification']}"
    )
    assert any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    ), f"missing_period_label absent for {claim_key}: {result['verification']['diagnostics']}"


@pytest.mark.parametrize(
    "claim_key,period",
    [
        ("revenue", {"end": ""}),
        ("revenue", {"end": "unknown"}),
        ("revenue", {"end": "TBD"}),
        ("revenue", {"end": "N/A"}),
        ("revenue", {"as_of": "not-a-date"}),
        ("revenue", {"end": "2024-02-30"}),
        ("revenue", {"end": "2024-Q1"}),
        ("net_margin", {"end": "0000-00-00"}),
        ("net_margin", {"end": "1900-01-01"}),
        ("net_margin", {"end": "9999-12-31"}),
        ("net_margin", {"as_of": 20240331}),
        ("net_margin", {"start": "TBD", "end": "2024-03-31"}),
        ("net_margin", {"end": ["2024-03-31"]}),
        ("dcf.value_per_share", {"valuation_date": "not-a-date"}),
        ("dcf.value_per_share", {"valuation_date": "unknown"}),
        ("dcf.value_per_share", {"valuation_date": "TBD"}),
        ("dcf.value_per_share", {"valuation_date": "N/A"}),
        ("dcf.value_per_share", {"end": "0000-00-00"}),
        ("dcf.value_per_share", {"end": "2024-99-99"}),
        ("dcf.value_per_share", {"end": 20240331}),
        ("dcf.value_per_share", {"start": "unknown", "valuation_date": "2024-03-31"}),
    ],
)
def test_temporal_scope_rejects_non_date_and_placeholder_values(db, claim_key, period):
    """Regression control: non-date and placeholder period values cannot verify."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    claim["period"] = period
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        f"bad period value {period!r} on {claim_key} still verified: {result['verification']}"
    )
    assert any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    ), f"missing_period_label absent for {claim_key}: {result['verification']['diagnostics']}"


@pytest.mark.parametrize("claim_key", _FACTUAL_CLAIM_KEYS)
@pytest.mark.parametrize("date_key", ["end", "as_of", "valuation_date"])
def test_documented_temporal_scope_keys_still_verify(db, claim_key, date_key):
    """Positive control: accepted keys verify when they match evidence and statement dates."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    claim["period"] = {date_key: "2024-03-31"}
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] == "verified", (
        f"documented period key {date_key} did not verify {claim_key}: {result['verification']}"
    )
    assert not any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    )


_STATEMENT_PERIOD_VARIANTS = (
    "unspecified period",
    "unknown period",
    "period not specified",
    "period is not specified",
    "date unknown",
    "date is unspecified",
    "as-of date TBD",
    "valuation date N/A",
    "period: N/A",
    "no explicit period label",
    "forecast period unspecified",
    "undated",
    "not dated",
    "period that is unknown",
    "period - unspecified",
    "without any explicit period",
    "forecast period unavailable",
    "as-of TBD",
    "for TBD",
    "TBD",
)


@pytest.mark.parametrize("claim_key", _FACTUAL_CLAIM_KEYS)
@pytest.mark.parametrize("phrase", _STATEMENT_PERIOD_VARIANTS)
def test_unknown_period_statement_variants_are_rejected_for_every_factual_type(
    db, claim_key, phrase,
):
    """Regression control: a structured period cannot mask an unspecified period statement."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    claim["statement"] = f"{claim['statement']} {phrase}"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        f"statement variant {phrase!r} on {claim_key} still verified: {result['verification']}"
    )
    assert any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    ), f"missing_period_label absent for {claim_key}: {result['verification']['diagnostics']}"


def test_verify_export_requires_declared_memo_hash_without_schema_or_format(db):
    """Regression control: memo_content_hash is required even without schema or format."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    rendered = service.export(saved["object_id"], format="markdown")
    content = rendered["content"]
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    with pytest.raises(IntegrityViolation):
        verify_export({"content": content, "manifest": {"content_hash": digest}})
    with pytest.raises(IntegrityViolation):
        verify_export({"content": content, "manifest": {
            "content_hash": digest, "memo_content_hash": "not-a-sha256",
        }})
    json_export = service.export(saved["object_id"], format="json")
    stripped = json.loads(json.dumps(json_export))
    stripped["manifest"].pop("schema", None)
    stripped["manifest"].pop("format", None)
    stripped["manifest"]["memo_content_hash"] = "0" * 64
    with pytest.raises(IntegrityViolation):
        verify_export(stripped)


@pytest.mark.parametrize("format_name", ["markdown", "html", "pdf"])
def test_rendered_exports_do_not_claim_independent_memo_hash_verification(db, format_name):
    """Regression control: rendered formats are marked as not memo-hash verifiable."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format=format_name)
    verdict = verify_export(export)
    assert verdict["content_hash_matches"] is True
    assert verdict["memo_hash_present"] is True
    assert verdict["memo_hash_verified"] is False
    assert verdict["memo_hash_verifiable"] is False


def test_json_export_recomputes_and_marks_memo_hash_verified(db):
    """Positive control: JSON is the export format with verified memo hash recomputation."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    verdict = verify_export(service.export(saved["object_id"], format="json"))
    assert verdict["content_hash_matches"] is True
    assert verdict["memo_hash_present"] is True
    assert verdict["memo_hash_verified"] is True
    assert verdict["memo_hash_verifiable"] is True


@pytest.mark.parametrize("format_name", ["markdown", "html", "pdf"])
def test_forged_rendered_export_containing_hash_is_not_memo_verified(db, format_name):
    """Regression control: a hash substring in rendered content is not memo verification."""
    _seed(db)
    service = ResearchMemoService(db)
    saved = service.save(_memo(db))
    export = service.export(saved["object_id"], format=format_name)
    declared = export["manifest"]["memo_content_hash"]
    if isinstance(export["content"], bytes):
        forged: str | bytes = b"forged " + declared.encode("utf-8")
        payload = forged
    else:
        forged = f"forged {declared}\n"
        payload = forged.encode("utf-8")
    tampered = dict(export)
    tampered["content"] = forged
    tampered["manifest"] = dict(export["manifest"])
    tampered["manifest"]["content_hash"] = hashlib.sha256(payload).hexdigest()
    verdict = verify_export(tampered)
    assert verdict["content_hash_matches"] is True
    assert verdict["memo_hash_present"] is True
    assert verdict["memo_hash_verified"] is False
    assert verdict["memo_hash_verifiable"] is False


_PUNCTUATED_AS_OF_AND_TIMEFRAME_VARIANTS = (
    "as of: unknown",
    "as of - unspecified",
    "as of, TBD",
    "as of; N/A",
    "as of. unknown",
    "as of (unknown)",
    "as of: not specified",
    "as-of: unknown",
    "as-of - unspecified",
    "as-of; TBD",
    "as-of, N/A",
    "as-of. unknown",
    "as-of / TBD",
    "timeframe unknown",
    "timeframe unspecified",
    "timeframe: TBD",
    "unknown timeframe",
    "timeframe is not specified",
)


@pytest.mark.parametrize("claim_key", _FACTUAL_CLAIM_KEYS)
@pytest.mark.parametrize("phrase", _PUNCTUATED_AS_OF_AND_TIMEFRAME_VARIANTS)
def test_punctuated_as_of_and_timeframe_unknown_statements_are_rejected(
    db, claim_key, phrase,
):
    """Regression control: punctuated as-of and timeframe unknowns cannot verify."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    claim["statement"] = f"{claim['statement']} {phrase}"
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        f"statement variant {phrase!r} on {claim_key} still verified: {result['verification']}"
    )
    assert any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    ), f"missing_period_label absent for {claim_key}: {result['verification']['diagnostics']}"


@pytest.mark.parametrize("claim_key", _FACTUAL_CLAIM_KEYS)
@pytest.mark.parametrize("date_key", ["as_of", "valuation_date"])
def test_accepted_period_keys_cannot_contradict_evidence_and_statement_date(
    db, claim_key, date_key,
):
    """Regression control: as_of and valuation_date are bound to evidence and statement dates."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    claim["period"] = {date_key: "2020-01-01"}
    if claim_key == "dcf.value_per_share":
        claim["statement"] = f"{claim['statement']} Valuation date 2024-03-31."
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        f"contradictory period.{date_key} on {claim_key} still verified: {result['verification']}"
    )
    assert any(
        "period" in item["code"]
        for item in result["verification"]["diagnostics"]
    ), f"period contradiction was not diagnosed: {result['verification']['diagnostics']}"


@pytest.mark.parametrize("claim_key", _FACTUAL_CLAIM_KEYS)
def test_conflicting_accepted_period_keys_are_rejected(db, claim_key):
    """Regression control: accepted period keys must agree before they satisfy scope."""
    _seed(db)
    claim = json.loads(json.dumps(_by_key(_claims(db), claim_key)))
    claim["period"] = {
        "end": "2024-03-31",
        "as_of": "2024-03-31",
        "valuation_date": "2020-01-01",
    }
    result = claim_contract.verify_claim(db, claim)
    assert result["verification"]["outcome"] != "verified", (
        f"conflicting period keys on {claim_key} still verified: {result['verification']}"
    )
    assert any(
        item["code"] == "missing_period_label"
        for item in result["verification"]["diagnostics"]
    ), f"missing_period_label absent for {claim_key}: {result['verification']['diagnostics']}"
