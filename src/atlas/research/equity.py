"""Equity research service.

The service implementation is in ``atlas.research._equity_impl``. This module re-exports
it and applies the valuation-admission contract for issuers whose business model has no
implemented valuation method.
"""

from __future__ import annotations

from typing import Any, Iterable

from . import _equity_impl as _impl

for _name, _value in vars(_impl).items():
    if not _name.startswith("__"):
        globals()[_name] = _value
del _name, _value


def _valuation_eligibility(
    issuer: dict[str, Any],
    missing: Iterable[str],
    available: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Decide which methodology is admissible and whether its inputs are present."""
    classification = classify_business_model(issuer.get("sic"))
    sic = classification["sic"]
    missing = sorted(set(missing))
    if classification["method"] is None:
        return {
            "status": "unsupported_methodology",
            "method": None,
            "rejected_method": VALUATION_METHOD,
            "financial_institution": False,
            "business_model": classification["business_model"],
            "method_basis": classification["basis"],
            "sic": sic,
            "missing_inputs": [],
            "reasons": [
                classification["basis"],
                "No validated methodology is implemented for this business model.",
            ],
            "required_remedy": "a validated methodology for this business model before valuation",
        }
    if classification["method"] in (RESIDUAL_INCOME, JUSTIFIED_EARNINGS):
        method_missing = (
            missing_inputs(classification["method"], available)
            if available is not None else []
        )
        status = "unsupported_methodology" if not method_missing else "insufficient_data"
        return {
            "status": status,
            "method": classification["method"],
            "rejected_method": VALUATION_METHOD,
            "financial_institution": True,
            "business_model": classification["business_model"],
            "method_basis": classification["basis"],
            "sic": sic,
            "missing_inputs": method_missing,
            "reasons": [
                f"SIC {sic} identifies a {classification['business_model']}; an unlevered "
                "free-cash-flow-to-firm DCF is not an economically valid model here because debt "
                "and deposits are operating inputs and interest expense is an operating cost.",
                "Atlas applies "
                + (
                    "residual income on book value"
                    if classification["method"] == RESIDUAL_INCOME
                    else "justified earnings on diluted EPS"
                )
                + f" (`{classification['method']}`) instead: "
                + (
                    institutions.BANK_MODEL_VERSION
                    if classification["method"] == RESIDUAL_INCOME
                    else institutions.INSURER_MODEL_VERSION
                )
                + ".",
                (
                    "Required inputs for this method are missing: " + ", ".join(method_missing) + "."
                    if method_missing else
                    "All required inputs for this method are present in the evidence store."
                ),
            ],
            "required_remedy": (
                "additional reported facts before this method can execute" if method_missing else None
            ),
        }
    reasons = []
    if missing:
        reasons.append("Required valuation inputs are missing: " + ", ".join(missing) + ".")
    return {
        "status": "eligible" if not missing else "insufficient_data",
        "method": DCF,
        "rejected_method": None,
        "financial_institution": False,
        "business_model": classification["business_model"],
        "method_basis": classification["basis"],
        "sic": sic,
        "reasons": reasons,
        "required_remedy": None if not missing else "additional reported facts before valuation",
    }


_impl._valuation_eligibility = _valuation_eligibility
