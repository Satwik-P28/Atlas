"""Studio needs a missing cash balance to be distinguishable from reported zero."""

import pytest

from atlas.fec.valuation import defaults_from_metrics


@pytest.mark.parametrize("cash", [None, 0, 25])
def test_cash_default_requires_an_observation(cash):
    defaults = defaults_from_metrics({"metrics": {
        "revenue": {"value": 100}, "shares_outstanding": {"value": 10},
        "total_debt": {"value": 0}, "cash_and_equivalents": {"value": cash},
    }})
    assert defaults["cash"] == cash


@pytest.mark.parametrize("reported, supplied", [(None, {}), (0, {}), (None, {"cash": 0})])
def test_dcf_cash_guard(monkeypatch, reported, supplied):
    from atlas.core.errors import MissingDataError
    from atlas.fec import valuation

    monkeypatch.setattr(valuation.read_models, "resolve_company",
                        lambda *_: {"issuer_id": "test", "legal_name": "Fixture Co"})
    monkeypatch.setattr(valuation, "get_issuer_metrics", lambda *a, **kw: {"metrics": {
        "revenue": {"value": 100}, "shares_outstanding": {"value": 10},
        "total_debt": {"value": 0}, "cash_and_equivalents": {"value": reported},
    }})

    class ReachedCompiler(Exception):
        pass

    def inspect(assumptions, **kwargs):
        assert assumptions["cash"] == 0
        raise ReachedCompiler

    monkeypatch.setattr(valuation, "build_dcf_spec", inspect)
    if reported is None and not supplied:
        with pytest.raises(MissingDataError, match="cash is missing"):
            valuation.run_dcf(None, "test", supplied)
    else:
        with pytest.raises(ReachedCompiler):
            valuation.run_dcf(None, "test", supplied)


def test_blank_cash_is_not_reported_zero():
    defaults = defaults_from_metrics({"metrics": {
        "revenue": {"value": 100}, "shares_outstanding": {"value": 10},
        "total_debt": {"value": 0}, "cash_and_equivalents": {"value": ""},
    }})
    assert defaults["cash"] is None
