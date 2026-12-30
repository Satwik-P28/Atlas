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
