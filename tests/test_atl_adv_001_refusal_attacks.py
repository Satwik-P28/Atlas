"""ATL-ADV-001: adversarial refusal behaviour at the eligibility decision.

Atlas promises to refuse an inadmissible valuation rather than produce a confident number.
``atlas.research.eligibility`` answers two cases directly: ``classify_business_model``
returns ``method: None`` when the SIC code cannot be classified or names a model without an
implemented method, and ``build_contract`` returns ``unsupported`` for both. The equity
path must agree with that contract.

Scope: these two tests assert the **eligibility verdict** only. They do not claim that a
published memo contained a wrong per-share value, and they do not test the arithmetic of a
valuation that does run. See ``research/atl-adv-001/REPORT.md`` for the split between
eligibility, execution, arithmetic validity and economic support.

Run only this file:

    .venv/bin/python -m pytest tests/test_atl_adv_001_refusal_attacks.py -q
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from atlas.research.eligibility import build_contract, classify_business_model
from atlas.research.equity import EquityResearchService, _valuation_eligibility
from atlas.storage.db import Database

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def phase9(tmp_path_factory):
    """Build the committed SEC fixture for one issuer, as the project documents."""
    path = tmp_path_factory.mktemp("atl-adv-001") / "phase9.db"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "build_phase9_db.py"),
            "--db", str(path),
            "--tickers", "AAPL",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    db = Database(path, create=False)
    yield db
    db.close()


# ------------------------------------------------------------------ defect reproductions
def test_missing_sic_makes_an_unclassifiable_issuer_eligible_for_a_dcf(phase9):
    """Adversarial metadata: the SIC code is blank.

    ``classify_business_model(None)`` returns ``business_model: "unknown"`` and
    ``method: None``, so ``build_contract`` reports ``unsupported``. The equity service's
    own eligibility function instead takes the operating-company fall-back and returns
    ``eligible`` with ``unlevered_fcff_dcf``.

    This test asserts the eligibility verdict. The analysis status and any per-share value
    are reported in the failure message, not asserted.
    """
    issuer = phase9.query_one("SELECT * FROM issuer WHERE cik='0000320193'")
    assert issuer is not None
    baseline = EquityResearchService(phase9).analyse("AAPL")
    assert baseline["valuation"]["status"] == "supported", "fixture must value AAPL first"

    phase9.execute("UPDATE issuer SET sic=NULL WHERE issuer_id=?", (issuer["issuer_id"],))
    analysis = EquityResearchService(phase9).analyse("AAPL")
    valuation = analysis["valuation"]
    eligibility = valuation["eligibility"]
    per_share = (valuation.get("dcf") or {}).get("outputs", {}).get("value_per_share")

    assert eligibility["status"] != "eligible", (
        "an issuer with no SIC code is reported as DCF-eligible; the business model is "
        f"{eligibility.get('business_model')!r} and the method {eligibility.get('method')!r}. "
        f"For context only (not asserted): analysis status {valuation.get('status')!r}, "
        f"per-share value {per_share!r}"
    )


def test_reit_is_eligible_for_a_method_its_contract_reports_unsupported():
    """A declared-unsupported business model must not become DCF-eligible.

    SIC 6798 (REIT) has no implemented method: ``classify_business_model`` says so and
    ``build_contract`` stops at ``unsupported``. The equity eligibility function returns
    ``eligible`` with a DCF because it intercepts only the two institution methods. Two
    public entry points disagree about the same issuer, and the permissive one is the one
    that gates valuation.

    This test asserts the eligibility verdict at the helper level. It does not run a REIT
    valuation and makes no claim about a published memo.
    """
    contract = build_contract(
        issuer={"issuer_id": "ISS-REIT", "cik": "0000000001", "legal_name": "Test REIT",
                "sic": "6798"},
        metrics={"as_of": "2024-06-30T00:00:00Z"},
        coverage={"ticker": "REIT"},
        available=["revenue", "shares_outstanding"],
    )
    assert contract["state"] == "unsupported"
    assert classify_business_model("6798")["method"] is None

    equity_view = _valuation_eligibility({"sic": "6798"}, [], available=[])
    assert equity_view["status"] != "eligible", (
        "a REIT is DCF-eligible in the equity path while the eligibility contract reports "
        f"it as unsupported; method={equity_view.get('method')!r}"
    )


# ------------------------------------------------------------------------------ controls
def test_bank_sic_is_still_refused_a_generic_dcf():
    """Control: the explicit financial-institution guard still works for a stated SIC."""
    eligibility = _valuation_eligibility({"sic": "6021"}, [], available=None)
    assert eligibility["status"] == "unsupported_methodology"
    assert eligibility["method"] == "residual_income_equity"
    assert eligibility["rejected_method"] == "unlevered_fcff_dcf"
    assert eligibility["financial_institution"] is True


def test_missing_valuation_inputs_are_declared_not_invented():
    """Control: absent inputs stop at ``insufficient_data`` instead of estimating them."""
    eligibility = _valuation_eligibility({"sic": "3571"}, ["revenue", "shares_outstanding"])
    assert eligibility["status"] == "insufficient_data"
    assert eligibility["required_remedy"] == "additional reported facts before valuation"
