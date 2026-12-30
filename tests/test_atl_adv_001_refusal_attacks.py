"""ATL-ADV-001: adversarial refusal behaviour at the eligibility decision.

Atlas promises to refuse an inadmissible valuation rather than produce a confident number.
``atlas.research.eligibility`` answers two cases directly: ``classify_business_model``
returns ``method: None`` when the SIC code cannot be classified or names a model without an
implemented method, and ``build_contract`` returns ``unsupported`` for both. The equity
path must agree with that contract.

Scope: D6 runs the analysis path and requires that no supported per-share value is published
for an unclassifiable issuer. D7 asserts the eligibility verdict and the method it returns,
at the helper level; it does not run a REIT valuation. Neither test claims that a user has
received a wrong report. See ``research/atl-adv-001/REPORT.md`` for the split between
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
def test_missing_sic_must_be_refused_not_valued(phase9):
    """Adversarial metadata: the SIC code is blank.

    ``classify_business_model(None)`` returns ``business_model: "unknown"`` and
    ``method: None``, so ``build_contract`` reports ``unsupported``. The equity service
    instead takes the operating-company fall-back and returns ``eligible`` with
    ``unlevered_fcff_dcf``.

    The assertion requires the refusal to reach the valuation: an eligibility verdict alone
    is not enough, because the top-level status can differ from the verdict. Any supported
    per-share value for an unclassifiable issuer fails the test.
    """
    issuer = phase9.query_one("SELECT * FROM issuer WHERE cik='0000320193'")
    assert issuer is not None
    baseline = EquityResearchService(phase9).analyse("AAPL")
    assert baseline["valuation"]["eligibility"]["status"] == "eligible", (
        "fixture must keep AAPL methodologically eligible first; the live base refuses its "
        "DCF for ambiguous total debt, as docs/CONCEPTS.md specifies for typed debt resolution"
    )

    phase9.execute("UPDATE issuer SET sic=NULL WHERE issuer_id=?", (issuer["issuer_id"],))
    valuation = EquityResearchService(phase9).analyse("AAPL")["valuation"]
    eligibility = valuation["eligibility"]
    per_share = (valuation.get("dcf") or {}).get("outputs", {}).get("value_per_share")

    refused = valuation.get("status") != "supported" and per_share is None
    assert eligibility["status"] != "eligible" and refused, (
        "an issuer with no SIC code is not refused: eligibility "
        f"{eligibility['status']!r} with business model {eligibility.get('business_model')!r} "
        f"and method {eligibility.get('method')!r}; valuation status "
        f"{valuation.get('status')!r}; per-share value {per_share!r}"
    )


def test_reit_method_must_match_its_contract():
    """A declared-unsupported business model must not become DCF-eligible.

    SIC 6798 (REIT) has no implemented method: ``classify_business_model`` says so and
    ``build_contract`` stops at ``unsupported``. The equity eligibility function returns
    ``eligible`` with ``unlevered_fcff_dcf``, so the method it assigns contradicts the
    contract that declares no method at all.

    The assertion requires both facts: the method equals the contract's method (``None``),
    and the issuer is not eligible. Changing only the status does not satisfy it.

    Scope: eligibility only. No REIT valuation is executed and no memo is inspected.
    """
    contract = build_contract(
        issuer={"issuer_id": "ISS-REIT", "cik": "0000000001", "legal_name": "Test REIT",
                "sic": "6798"},
        metrics={"as_of": "2024-06-30T00:00:00Z"},
        coverage={"ticker": "REIT"},
        available=["revenue", "shares_outstanding"],
    )
    contract_method = classify_business_model("6798")["method"]
    assert contract["state"] == "unsupported"
    assert contract_method is None

    equity_view = _valuation_eligibility({"sic": "6798"}, [], available=[])
    assert equity_view.get("method") == contract_method and equity_view["status"] != "eligible", (
        "the equity path contradicts the eligibility contract for a REIT: contract state "
        f"{contract['state']!r} with method {contract_method!r}; equity status "
        f"{equity_view['status']!r} with method {equity_view.get('method')!r}"
    )


# ------------------------------------------------------------------------------ controls
def test_bank_sic_is_still_refused_a_generic_dcf():
    """Control: the explicit financial-institution guard still works for a stated SIC."""
    eligibility = _valuation_eligibility({"sic": "6021"}, [], available=None)
    assert eligibility["status"] == "unsupported_methodology"
    assert eligibility["method"] == "residual_income_equity"
    assert eligibility["rejected_method"] == "unlevered_fcff_dcf"
    assert eligibility["financial_institution"] is True


def test_operating_company_remains_eligible_for_its_contract():
    """Control for attacks 6 and 7: the refusal must not reject a valid issuer."""
    contract = build_contract(
        issuer={"issuer_id": "ISS-AAPL", "cik": "0000320193", "legal_name": "Apple Inc.",
                "sic": "3571"},
        metrics={"as_of": "2024-06-30T00:00:00Z"},
        coverage={"ticker": "AAPL"},
        available=["revenue", "shares_outstanding", "net_income", "cash_and_equivalents"],
    )
    equity_view = _valuation_eligibility(
        {"sic": "3571"}, [], available=["revenue", "shares_outstanding", "net_income",
                                        "cash_and_equivalents"],
    )
    assert contract["state"] == "methodologically_eligible"
    assert equity_view["status"] == "eligible"
    assert equity_view["method"] == contract["method"] == "unlevered_fcff_dcf"


def test_missing_valuation_inputs_are_declared_not_invented():
    """Control: absent inputs stop at ``insufficient_data`` instead of estimating them."""
    eligibility = _valuation_eligibility({"sic": "3571"}, ["revenue", "shares_outstanding"])
    assert eligibility["status"] == "insufficient_data"
    assert eligibility["required_remedy"] == "additional reported facts before valuation"
