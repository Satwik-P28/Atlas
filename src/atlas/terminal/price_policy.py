"""One price policy for derived company market metrics.

A synthetic quote is a demonstration fixture, not an observation of a real issuer. It may
price the synthetic demonstration issuer, and it may price a fiscal period it is dated
close to (the deterministic fixtures and fresh quotes). A stale synthetic quote must never
be combined with later statements, because that would present a market capitalisation or
P/E as if it described the reported period.

The policy wraps the base company metrics read model at import time so every caller
(company page, metric cache, screener, peers) gets the same answer.
"""

from __future__ import annotations

from typing import Any

from ..core.temporal import parse_date

#: Revision of this price policy. Part of the metric cache generation token so a policy
#: change invalidates old snapshots without bumping MODEL_VERSION.
PRICE_POLICY_REVISION = "atlas.price_policy.v1"

#: A synthetic quote may price a fiscal period only when it is close to that period end.
SYNTHETIC_PRICE_MAX_GAP_DAYS = 90
SYNTHETIC_DEMO_ISSUER_IDS = frozenset({"ISS-CIK0001900003"})

_DEPENDENT_MARKET_METRICS = (
    "market_cap",
    "pe",
    "ps",
    "earnings_yield",
    "fcf_yield",
    "book_to_market",
    "ev",
    "ev_revenue",
)

_CONCEPT_FOR_METRIC = {
    "pe": "net_income",
    "ps": "revenue",
    "earnings_yield": "net_income",
    "fcf_yield": "free_cash_flow",
    "book_to_market": "equity",
}


def is_synthetic_demo_issuer(issuer: Any) -> bool:
    legal_name = str(issuer.get("legal_name") or "").lower()
    cik = str(issuer.get("cik") or "").lstrip("0")
    return (
        str(issuer.get("issuer_id") or "") in SYNTHETIC_DEMO_ISSUER_IDS
        or cik == "1900003"
        or "(synthetic)" in legal_name
    )


def _price_refusal(
    *, price_as_of: str, price_source: str | None, period_end: str | None
) -> dict[str, Any] | None:
    if price_source != "synthetic":
        return None
    if period_end is None:
        return {
            "status": "excluded",
            "reason": "synthetic_price_without_period",
            "price_as_of": price_as_of,
            "period_end": None,
            "gap_days": None,
            "message": (
                f"synthetic price dated {price_as_of} has no matching fiscal period; "
                "Atlas does not apply it to market capitalisation or P/E"
            ),
        }
    try:
        gap_days = abs((parse_date(period_end) - parse_date(price_as_of)).days)
    except (TypeError, ValueError):
        gap_days = None
    if gap_days is not None and gap_days <= SYNTHETIC_PRICE_MAX_GAP_DAYS:
        return None
    gap_text = f"{gap_days} days" if gap_days is not None else "an unknown number of days"
    return {
        "status": "excluded",
        "reason": "synthetic_price_stale",
        "price_as_of": price_as_of,
        "period_end": period_end,
        "gap_days": gap_days,
        "message": (
            f"synthetic price dated {price_as_of} is {gap_text} from the fiscal period end "
            f"{period_end}; Atlas does not apply it to market capitalisation or P/E"
        ),
    }


def _exclude_market_metrics(payload: dict[str, Any], refusal: dict[str, Any]) -> None:
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        return
    message = str(refusal["message"])
    period_end = refusal.get("period_end")

    def mark_missing(
        key: str,
        blockers: list[dict[str, str]],
        note: str | None = None,
    ) -> None:
        entry = metrics.get(key)
        if not isinstance(entry, dict):
            return
        updated = dict(entry)
        updated.update(
            {
                "value": None,
                "text": None,
                "unit": None,
                "status": "missing",
                "reason_code": "inapplicable",
                "mismatch_kind": None,
                "missing_inputs": blockers,
                "mismatch_inputs": None,
            }
        )
        if note is not None:
            updated["note"] = note
        metrics[key] = updated

    mark_missing(
        "market_cap",
        [{"key": "price", "reason_code": "inapplicable"}],
        message,
    )
    for key in ("pe", "ps", "earnings_yield", "fcf_yield", "book_to_market"):
        concept = _CONCEPT_FOR_METRIC[key]
        if key in ("pe", "ps"):
            note = f"{message}. trailing {concept.replace('_', ' ')} for FY ending {period_end}"
        else:
            note = (
                f"{message}. trailing {concept.replace('_', ' ')} for FY ending {period_end} "
                "divided by market cap"
            )
        mark_missing(key, [{"key": "market_cap", "reason_code": "inapplicable"}], note)
    mark_missing("ev", [{"key": "market_cap", "reason_code": "inapplicable"}])
    mark_missing(
        "ev_revenue",
        [
            {"key": "ev", "reason_code": "inapplicable"},
            {"key": "market_cap", "reason_code": "inapplicable"},
        ],
    )

    missing = payload.get("missing")
    if isinstance(missing, list):
        for key in _DEPENDENT_MARKET_METRICS:
            if key in metrics and key not in missing:
                missing.append(key)
    notes = payload.get("notes")
    if isinstance(notes, list):
        if message not in notes:
            notes.append(message)


def apply_price_policy(module: Any) -> None:
    """Wrap ``module.issuer_metrics`` (and the base peer lookup) with one price policy."""
    original = module.issuer_metrics

    def issuer_metrics(
        db: Any,
        issuer_identifier: str,
        *,
        as_of: str | None = None,
        mode: str | None = None,
        market_basis: str | None = None,
    ) -> dict[str, Any]:
        payload = original(
            db,
            issuer_identifier,
            as_of=as_of,
            mode=mode,
            market_basis=market_basis,
        )
        price_as_of = payload.get("price_as_of")
        price_source = payload.get("price_source")
        period_end = payload.get("period_end")
        issuer = module.resolve_company(db, issuer_identifier)
        refusal = None
        if (
            price_as_of is not None
            and price_source == "synthetic"
            and not is_synthetic_demo_issuer(issuer)
        ):
            refusal = _price_refusal(
                price_as_of=str(price_as_of),
                price_source=str(price_source),
                period_end=str(period_end) if period_end is not None else None,
            )
        if refusal is not None:
            _exclude_market_metrics(payload, refusal)
            payload["price_policy"] = refusal
        else:
            payload["price_policy"] = {
                "status": "included" if price_as_of is not None else "unavailable",
                "reason": None,
                "price_as_of": price_as_of,
                "price_source": price_source,
                "period_end": period_end,
                "gap_days": None,
                "message": None,
            }
        return payload

    module.issuer_metrics = issuer_metrics
    module._base.issuer_metrics = issuer_metrics
