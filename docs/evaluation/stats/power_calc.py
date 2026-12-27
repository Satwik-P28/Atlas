"""Reproducible power calculation for the ATL-GT-001 comparison.

This file is the single source of truth for every detectable-effect figure,
required sample size and sensitivity number printed in
`ATL-GT-001-PROTOCOL.md` and `ATL-GT-001-VALIDATION-COHORT.md`.  It reads no
data and no fixture.  Run it to reproduce the reported numbers:

    python3 docs/evaluation/stats/power_calc.py

Model (revision 0.8)

* Primary inference: the empirical issuer-cluster sandwich variance, computed
  from the issuer-level totals in `cluster_sandwich`.  The interval is a
  normal-reference Wald interval with a finite-cluster variance correction:
  the critical value is z, not a Student's t quantile, and G - 1 is used only
  in the variance correction, not as degrees of freedom.  The design-effect
  interval in `planning_interval` is a planning quantity only and is never the
  reported result (GT-R3-B5, GT-R4-B3).
* Planned test: cluster-robust score/Wald test on the paired difference in
  proportions.  For item i, d_i = +1 when system A is correct and B is wrong,
  -1 when B is correct and A is wrong, and 0 when the two agree.
  delta_hat = mean(d_i).  No exactness is claimed.
* ICC: rho is the intra-issuer correlation of d_i inside one issuer.  It is a
  nuisance planning parameter, estimated from the validation split, not a
  fixed truth.
* Design effect: DE = 1 + (m - 1) * rho, with m = 6 items per issuer.
* Item-level variance of delta_hat: v = (s - delta^2) / n, with s = p10 + p01
  the total discordance and delta = p10 - p01 the difference.
* Cluster-aware standard error: SE = sqrt(DE * (s - delta^2) / n).
* Power: Phi(delta / SE - z_{1-alpha/2}), two-sided alpha 0.05, power 0.80.
  `power` is the upper-tail term alone.  `power_two_sided` adds the opposite
  tail, Phi(-delta / SE - z), so the expression is complete (GT-M5).  At 420
  items under the planning alternative the second term is 6.6e-7, so the two
  expressions agree to four decimals there (GT-M7-B8).  This is an approximate
  normal-theory calculation; no exactness is claimed.
* Confirmation size: C = max(288, required_items(delta=0.10, ...).items), the
  floor inside the calculation and not a claim about it (GT-M7-B1).  The
  768-item proposed ceiling is reported, never applied silently.

Two conventions are kept apart on purpose.

1. Reference alternative, for sample-size planning only: s = 0.30 and
   delta = 0.10, so p10 = 0.20 and p01 = 0.10 and the asymmetry share
   p10 / s = 2/3.  This answers "how many items are needed to detect ten
   points?".
2. MDE convention, for the detectable-effect figures only: s stays at 0.30
   and delta varies, so p10 = (s + delta) / 2, p01 = (s - delta) / 2 and the
   asymmetry share varies.  This answers "what effect can this many items
   detect?".

A fixed s and a fixed asymmetry ratio cannot both hold while delta varies.
Revision 0.3 fixed both, which made the printed detectable effects too
optimistic and left the model inconsistent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

ALPHA = 0.05
POWER = 0.80
ITEMS_PER_ISSUER = 6
REFERENCE_DISCORDANCE = 0.30
REFERENCE_DELTA = 0.10
REFERENCE_RHO = 0.15
ILLUSTRATION_ISSUERS = 70
ILLUSTRATION_ITEMS = ILLUSTRATION_ISSUERS * ITEMS_PER_ISSUER
CONFIRMATION_FLOOR = 288
CONFIRMATION_CEILING = 768


def z_two_sided(alpha: float = ALPHA) -> float:
    """z_{1-alpha/2}, without scipy: invert the normal CDF by bisection."""
    return _norm_ppf(1 - alpha / 2)


def z_power(power: float = POWER) -> float:
    return _norm_ppf(power)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    low, high = -10.0, 10.0
    for _ in range(200):
        mid = (low + high) / 2
        if _norm_cdf(mid) < p:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def design_effect(rho: float = REFERENCE_RHO, items_per_issuer: int = ITEMS_PER_ISSUER) -> float:
    """DE = 1 + (m - 1) * rho.  rho = 0.15 and m = 6 give 1.75."""
    if not 0.0 <= rho < 1.0:
        raise ValueError(f"rho out of range: {rho}")
    if items_per_issuer < 1:
        raise ValueError(f"items_per_issuer out of range: {items_per_issuer}")
    return 1.0 + (items_per_issuer - 1) * rho


def alternatives(delta: float, discordance: float) -> tuple[float, float]:
    """p10 and p01 for a difference delta at total discordance s."""
    if not 0.0 < discordance <= 1.0:
        raise ValueError(f"discordance out of range: {discordance}")
    p10 = (discordance + delta) / 2
    p01 = (discordance - delta) / 2
    if p01 < 0:
        raise ValueError("delta larger than total discordance")
    return p10, p01


def cluster_se(delta: float, discordance: float, items: int, rho: float = REFERENCE_RHO) -> float:
    """Cluster-aware standard error of delta_hat."""
    return math.sqrt(design_effect(rho) * (discordance - delta * delta) / items)


def power(delta: float, discordance: float, items: int, rho: float = REFERENCE_RHO, alpha: float = ALPHA) -> float:
    """Approximate normal-theory power at difference delta."""
    se = cluster_se(delta, discordance, items, rho)
    return _norm_cdf(delta / se - z_two_sided(alpha))


def power_two_sided(delta: float, discordance: float, items: int, rho: float = REFERENCE_RHO, alpha: float = ALPHA) -> float:
    """Complete two-sided power: both rejection tails (GT-M5)."""
    se = cluster_se(delta, discordance, items, rho)
    z = z_two_sided(alpha)
    return _norm_cdf(delta / se - z) + _norm_cdf(-delta / se - z)


def planning_interval(delta_hat: float, discordance: float, items: int, rho: float = REFERENCE_RHO, alpha: float = ALPHA) -> tuple[float, float]:
    """Planning interval from the design effect.  Not the primary estimate.

    This uses the assumed ICC and total discordance, not issuer-level data, so
    two datasets with the same discordance and effect get the same interval
    (GT-R3-B5).  It is a planning quantity only.
    """
    half = z_two_sided(alpha) * cluster_se(delta_hat, discordance, items, rho)
    return delta_hat - half, delta_hat + half


def cluster_sandwich(
    by_issuer: dict[str, list[float]],
    alpha: float = ALPHA,
    planned_items: int | None = None,
) -> dict[str, float | str | int | None]:
    """Empirical issuer-cluster sandwich variance of delta_hat.

    For issuer g, U_g = sum over its items of (d_i - delta_hat), and
    Var_hat = G / (G - 1) * sum_g U_g^2 / n^2, the finite-cluster correction.
    The interval is a normal-reference Wald interval with that corrected
    variance: the critical value is z, not t on G - 1 degrees of freedom.

    Frozen denominators (GT-R4-B3): an abstention, crash or empty answer is
    scored as incorrect for the affected system.  The paired difference is +1
    when only system A is correct, -1 when only system B is correct, and 0 when
    both systems have the same correctness outcome.  Every frozen item remains
    in the primary analysis.  A missing evaluation record is an
    evidence-integrity failure: with `planned_items`, a shortfall returns
    `incomplete_records` and no variance, even when no observation is left at
    all, so a caller cannot silently drop it.  Complete-case analysis is a
    separately labelled sensitivity result only.

    Count matching is a numerical safeguard, not a record-identity check: two
    observations could hide a missing item when the caller supplies grouped
    numbers without item identities.  Enforcing record identity belongs to the
    evaluation ingestion, which does not exist yet (GT-R4-B3.1).

    Zero variance returns a zero-width interval with reason `zero_variance` and
    `significance: not_established`.  That is not evidence of zero population
    uncertainty, and it does not support an ordinary Wald significance claim.
    """
    clusters = [values for values in by_issuer.values() if values]
    n = sum(len(values) for values in clusters)
    # The planned count is checked first, so an entirely missing record set is
    # an integrity failure and not a generic empty-sample error (GT-R4-B3.1).
    if planned_items is not None:
        if n > planned_items:
            raise ValueError(f"more observations ({n}) than planned items ({planned_items})")
        if n < planned_items:
            return {"delta": None, "n": n, "clusters": len(clusters), "var": None, "se": None,
                    "low": None, "high": None, "reason": "incomplete_records",
                    "missing": planned_items - n, "significance": "not_established"}
    if n == 0:
        raise ValueError("no paired observations")
    delta_hat = sum(sum(values) for values in clusters) / n
    g = len(clusters)
    if g < 2:
        return {"delta": delta_hat, "n": n, "clusters": g, "var": None, "se": None,
                "low": None, "high": None, "reason": "too_few_clusters",
                "significance": "not_established"}
    total = sum((sum(value - delta_hat for value in values)) ** 2 for values in clusters)
    var = (g / (g - 1)) * total / (n * n)
    if var == 0:
        return {"delta": delta_hat, "n": n, "clusters": g, "var": 0.0, "se": 0.0,
                "low": delta_hat, "high": delta_hat, "reason": "zero_variance",
                "significance": "not_established",
                "note": "zero observed variance is not zero population uncertainty"}
    se = math.sqrt(var)
    half = z_two_sided(alpha) * se
    return {"delta": delta_hat, "n": n, "clusters": g, "var": var, "se": se,
            "low": delta_hat - half, "high": delta_hat + half, "reason": "ok",
            "significance": "normal_reference_wald"}


@dataclass(frozen=True)
class Requirement:
    delta: float
    discordance: float
    rho: float
    power: float
    alpha: float
    effective_pairs: float
    items_exact: float
    issuers_exact: float
    items: int
    issuers: int


def required_items(
    delta: float = REFERENCE_DELTA,
    discordance: float = REFERENCE_DISCORDANCE,
    rho: float = REFERENCE_RHO,
    items_per_issuer: int = ITEMS_PER_ISSUER,
    alpha: float = ALPHA,
    target_power: float = POWER,
) -> Requirement:
    """Items needed for `delta` at 80% power, rounded up to whole issuers."""
    de = design_effect(rho, items_per_issuer)
    z = z_two_sided(alpha) + z_power(target_power)
    items = de * z * z * (discordance - delta * delta) / (delta * delta)
    issuers_exact = items / items_per_issuer
    issuers = math.ceil(issuers_exact)
    return Requirement(
        delta=delta,
        discordance=discordance,
        rho=rho,
        power=target_power,
        alpha=alpha,
        effective_pairs=items / de,
        items_exact=items,
        issuers_exact=issuers_exact,
        items=issuers * items_per_issuer,
        issuers=issuers,
    )


def confirmation_items(
    discordance: float = REFERENCE_DISCORDANCE,
    rho: float = REFERENCE_RHO,
    delta: float = REFERENCE_DELTA,
    floor: int = CONFIRMATION_FLOOR,
    ceiling: int = CONFIRMATION_CEILING,
) -> dict[str, float | int | str | bool]:
    """The binding confirmation size C = max(floor, required_items(...).items).

    The floor is part of the calculation, not a separate check after it: three
    permitted planning cells need fewer than 288 items (150, 264 and 228), so C
    is 288 there (GT-M7-B1).  `binding` records which term produced C.  A C
    above `ceiling` does not round down and does not expand: `exceeds_ceiling`
    is set, and the gate stops (protocol section 4.1.3).
    """
    requirement = required_items(delta=delta, discordance=discordance, rho=rho)
    items = max(floor, requirement.items)
    return {
        "required_items": requirement.items,
        "required_issuers": requirement.issuers,
        "floor": floor,
        "ceiling": ceiling,
        "items": items,
        "issuers": items // ITEMS_PER_ISSUER,
        "binding": "floor" if requirement.items < floor else "calculation",
        "exceeds_ceiling": items > ceiling,
    }


def mde(
    items: int,
    discordance: float = REFERENCE_DISCORDANCE,
    rho: float = REFERENCE_RHO,
    alpha: float = ALPHA,
    target_power: float = POWER,
) -> float:
    """Detectable difference at `items`, total discordance held fixed.

    delta = sqrt((z_a + z_b)^2 * DE * s / (n + (z_a + z_b)^2 * DE))
    """
    if items < 1:
        raise ValueError(f"items out of range: {items}")
    de = design_effect(rho)
    z = z_two_sided(alpha) + z_power(target_power)
    return math.sqrt(z * z * de * discordance / (items + z * z * de))


def report() -> str:
    lines: list[str] = []
    z_a, z_b = z_two_sided(), z_power()
    lines.append("ATL-GT-001 cluster-aware power calculation, revision 0.8")
    lines.append(f"two-sided alpha {ALPHA}, power {POWER}, {ITEMS_PER_ISSUER} items per issuer")
    lines.append(f"z_alpha {z_a:.6f}, z_power {z_b:.6f}, sum squared {(z_a + z_b) ** 2:.6f}")
    lines.append("")

    lines.append("Design effect")
    for rho in (0.00, 0.15, 0.30):
        lines.append(f"  rho {rho:.2f}: DE 1 + 5 * rho = {design_effect(rho):.2f}")
    lines.append("")

    lines.append("Reference alternative for planning: s 0.30, delta 0.10 (p10 0.20, p01 0.10)")
    req = required_items()
    lines.append(f"  effective pairs needed {req.effective_pairs:.1f}")
    lines.append(f"  items exact {req.items_exact:.1f}")
    lines.append(f"  issuers exact {req.issuers_exact:.1f}")
    lines.append(f"  items after rounding up to whole issuers {req.items} ({req.issuers} issuers)")
    lines.append(
        f"  420-item illustration ({ILLUSTRATION_ISSUERS} issuers): a power illustration only, not a recruitment target (GT-M1)"
    )
    lines.append(f"  power at {req.items} items and delta 0.10: {power(0.10, 0.30, req.items):.4f}")
    lines.append(
        "  complete two-sided power at 168, 288, 420 items and delta 0.10: "
        + ", ".join(f"{power_two_sided(0.10, 0.30, items):.4f}" for items in (168, 288, 420))
    )
    lines.append(
        f"  opposite tail at 420 items: {_norm_cdf(-0.10 / cluster_se(0.10, 0.30, 420) - z_a):.2e}"
    )
    lines.append("")

    lines.append("MDE convention: s fixed at 0.30, delta varies, asymmetry share varies")
    for items in (168, 288):
        value = mde(items)
        p10, p01 = alternatives(value, REFERENCE_DISCORDANCE)
        lines.append(
            f"  {items} items (effective {items / design_effect():.1f}): "
            f"delta {value:.4f} = {value * 100:.1f} points, "
            f"power {power(value, 0.30, items):.4f}, "
            f"p10 {p10:.4f}, p01 {p01:.4f}"
        )
    lines.append("")

    lines.append("Retired figures")
    lines.append("  233.1 effective pairs and 407.9 items: revision 0.2/0.3 inversion, not reproducible")
    lines.append(f"  this calculation: {req.effective_pairs:.1f} effective pairs, {req.items_exact:.1f} items, {req.items} items rounded")
    lines.append("  420 items covers the reference planning scenario and the rounding, not the sensitivity range")
    lines.append("")

    lines.append("Sensitivity: MDE at 168 and 288 items, and items for 10 points")
    lines.append("  s     rho   DE    MDE168  MDE288  effective10  items10  issuers10")
    for discordance in (0.20, 0.30, 0.40):
        for rho in (0.00, 0.15, 0.30):
            row = required_items(discordance=discordance, rho=rho)
            lines.append(
                f"  {discordance:.2f}  {rho:.2f}  {design_effect(rho):.2f}  "
                f"{mde(168, discordance, rho) * 100:6.1f}  {mde(288, discordance, rho) * 100:6.1f}  "
                f"{row.effective_pairs:11.1f}  {row.items:7d}  {row.issuers:9d}"
            )
    lines.append("")

    lines.append("Sensitivity range check: how many conditions need more than 420 items")
    over = [
        (discordance, rho, required_items(discordance=discordance, rho=rho).items)
        for discordance in (0.20, 0.30, 0.40)
        for rho in (0.00, 0.15, 0.30)
        if required_items(discordance=discordance, rho=rho).items > ILLUSTRATION_ITEMS
    ]
    lines.append(f"  conditions over 420 items: {len(over)} of 9, largest {max(row[2] for row in over) if over else 0}")
    lines.append("")

    lines.append("Confirmation size C = max(288, required_items) by planning cell (GT-M7-B1)")
    lines.append("  s     rho   requirement    C  issuers  binding")
    for discordance in (0.20, 0.30, 0.40):
        for rho in (0.00, 0.15, 0.30):
            row = confirmation_items(discordance=discordance, rho=rho)
            lines.append(
                f"  {discordance:.2f}  {rho:.2f}  {row['required_items']:11d}  {row['items']:4d}  "
                f"{row['issuers']:7d}  {row['binding']}"
            )
    lines.append("")

    lines.append("Planning interval (design effect, not empirical): delta_hat 0.10, s 0.30, n 168, rho 0.15")
    low, high = planning_interval(0.10, 0.30, 168)
    lines.append(f"  SE {cluster_se(0.10, 0.30, 168):.4f}, 95% planning interval [{low:.4f}, {high:.4f}]")
    lines.append("")

    lines.append("Empirical cluster sandwich (normal-reference Wald), worked example: 8 issuers of 6 items")
    example = {f"g{index}": [1.0 if (index + k) % 3 == 0 else -1.0 if (index + k) % 5 == 0 else 0.0 for k in range(6)] for index in range(8)}
    result = cluster_sandwich(example)
    lines.append(
        f"  delta {result['delta']:.4f}, clusters {result['clusters']}, n {result['n']}, "
        f"SE {result['se']:.4f}, 95% interval [{result['low']:.4f}, {result['high']:.4f}], reason {result['reason']}"
    )
    return "\n".join(lines)


def main() -> int:
    print(report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
