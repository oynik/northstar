"""Correlated Monte Carlo plan-range simulation (Phase 5).

Never sum individual P10s across creators (that assumes perfect 100% correlation and
dramatically overstates downside). Instead, sample correlated log-normal post outcomes
using a shared market factor with correlation `rho` (default 0.30, or estimated from
validation residuals).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

DEFAULT_RHO = 0.30
DEFAULT_DRAWS = 2000
NORMAL_80_WIDTH = 2.563  # z_0.90 - z_0.10 = 1.2815 - (-1.2815)
SECOND_POST_MULTIPLIER = 0.80


@dataclass(frozen=True)
class PostForecast:
    """Per-creator calibrated quantile forecast for Monte Carlo simulation."""

    code: str
    posts: int
    p10_views: float
    p50_views: float
    p90_views: float


@dataclass(frozen=True)
class PlanRange:
    """Simulated total campaign outcome distribution (80% interval: P10 to P90)."""

    p10: float
    p50: float
    p90: float
    mean: float
    rho: float
    n_draws: int
    naive_sum_p10: float
    naive_sum_p90: float
    plain_label: str = "8 times in 10"


def post_log_sigma(p10_views: float, p90_views: float) -> float:
    """Estimate log-normal sigma from calibrated P10 and P90 views."""
    lo = max(1.0, float(p10_views))
    hi = max(lo, float(p90_views))
    return float((np.log(hi) - np.log(lo)) / NORMAL_80_WIDTH)


def estimate_rho_from_residuals(
    residuals_matrix: np.ndarray,
    default_rho: float = DEFAULT_RHO,
) -> float:
    """Estimate average pairwise error correlation across creators from validation residuals."""
    if residuals_matrix.ndim != 2 or residuals_matrix.shape[1] < 2 or residuals_matrix.shape[0] < 3:
        return default_rho
    corr = np.corrcoef(residuals_matrix, rowvar=False)
    upper = corr[np.triu_indices_from(corr, k=1)]
    finite = upper[np.isfinite(upper)]
    if len(finite) == 0:
        return default_rho
    return float(np.clip(np.mean(finite), 0.0, 0.95))


def simulate_plan_range(
    forecasts: Iterable[PostForecast],
    rho: float = DEFAULT_RHO,
    n_draws: int = DEFAULT_DRAWS,
    seed: int = 42,
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
) -> PlanRange:
    """Run seeded correlated Monte Carlo draws for the whole campaign plan."""
    items = [f for f in forecasts if f.posts > 0]
    if not items:
        return PlanRange(
            p10=0.0,
            p50=0.0,
            p90=0.0,
            mean=0.0,
            rho=rho,
            n_draws=n_draws,
            naive_sum_p10=0.0,
            naive_sum_p90=0.0,
        )

    clipped_rho = float(np.clip(rho, 0.0, 1.0))
    common_w = float(np.sqrt(clipped_rho))
    idio_w = float(np.sqrt(1.0 - clipped_rho))

    rng = np.random.default_rng(seed)
    shared = rng.standard_normal(size=n_draws)
    totals = np.zeros(n_draws, dtype=np.float64)
    naive_p10 = 0.0
    naive_p90 = 0.0

    for item in items:
        mu = float(np.log(max(1.0, item.p50_views)))
        sigma = post_log_sigma(item.p10_views, item.p90_views)
        # Same creator's two posts share both market shock and creator draw.
        creator_shock = rng.standard_normal(size=n_draws)
        z = common_w * shared + idio_w * creator_shock
        post1 = np.exp(mu + sigma * z)

        factor = 1.0 + (second_post_multiplier if item.posts >= 2 else 0.0)
        totals += post1 * factor
        naive_p10 += float(item.p10_views) * factor
        naive_p90 += float(item.p90_views) * factor

    p10, p50, p90 = np.quantile(totals, [0.10, 0.50, 0.90])
    return PlanRange(
        p10=float(p10),
        p50=float(p50),
        p90=float(p90),
        mean=float(np.mean(totals)),
        rho=clipped_rho,
        n_draws=n_draws,
        naive_sum_p10=naive_p10,
        naive_sum_p90=naive_p90,
    )
