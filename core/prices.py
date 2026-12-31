"""Simulated creator pricing models and manager quote overrides (Phase 5).

YouNiverse has no real sponsorship prices. Every generated price is labelled `SIMULATED`.
Only explicit manager-entered quote overrides are labelled `MANAGER`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

PriceModel = Literal["followers", "views", "mixed"]
PRICE_MODELS: tuple[PriceModel, ...] = ("followers", "views", "mixed")

DEFAULT_BUDGET_INR = 1_000_000
TARGET_AVG_POSTS = 7.5  # Midpoint of the plan's 5-10 posts per ₹10,00,000 target.
FOLLOWERS_EXPONENT = 0.8
MIXED_LOGNORMAL_SIGMA = 0.2
MIN_PRICE_INR = 10_000


@dataclass(frozen=True)
class PricedQuote:
    """Single creator unit price with explicit provenance label."""

    creator_code: str
    price_inr: int
    price_model: str
    price_label: Literal["SIMULATED", "MANAGER"]


def _round_price(raw_price: float) -> int:
    """Round simulated quote to nearest ₹1,000 with a sane minimum floor."""
    return max(MIN_PRICE_INR, int(round(raw_price / 1000.0) * 1000))


def calibrate_price_coefficients(
    subs: dict[str, float],
    usual_views: dict[str, float],
    budget_inr: int = DEFAULT_BUDGET_INR,
    target_posts: float = TARGET_AVG_POSTS,
    followers_exponent: float = FOLLOWERS_EXPONENT,
) -> tuple[float, float]:
    """Calibrate (a, b) so median post price makes `budget_inr` buy ~5-10 posts."""
    target_median_price = float(budget_inr) / float(target_posts)

    follower_bases = [
        max(1.0, float(v)) ** followers_exponent for v in subs.values() if np.isfinite(v) and v > 0
    ]
    view_bases = [max(1.0, float(v)) for v in usual_views.values() if np.isfinite(v) and v > 0]

    med_f = float(np.median(follower_bases)) if follower_bases else 1.0
    med_v = float(np.median(view_bases)) if view_bases else 1.0

    a = target_median_price / med_f
    b = target_median_price / med_v
    return a, b


def simulate_prices(
    subs: dict[str, float],
    usual_views: dict[str, float],
    model: PriceModel = "mixed",
    budget_inr: int = DEFAULT_BUDGET_INR,
    target_posts: float = TARGET_AVG_POSTS,
    followers_exponent: float = FOLLOWERS_EXPONENT,
    mixed_sigma: float = MIXED_LOGNORMAL_SIGMA,
    seed: int = 42,
    manager_overrides: dict[str, int] | None = None,
    fixed_coefficients: tuple[float, float] | None = None,
) -> dict[str, PricedQuote]:
    """Generate simulated creator prices under `followers`, `views`, or `mixed`.

    Every generated price is labelled `SIMULATED`. Any creator in `manager_overrides`
    uses the manager's quote and is labelled `MANAGER`. When `fixed_coefficients`
    is supplied, prices stay invariant to the caller's live budget.
    """
    if model not in PRICE_MODELS:
        raise ValueError(f"Unknown price model {model!r}; expected one of {PRICE_MODELS}.")

    codes = sorted(set(subs) | set(usual_views))
    if fixed_coefficients is not None:
        a, b = float(fixed_coefficients[0]), float(fixed_coefficients[1])
    else:
        a, b = calibrate_price_coefficients(
            subs=subs,
            usual_views=usual_views,
            budget_inr=budget_inr,
            target_posts=target_posts,
            followers_exponent=followers_exponent,
        )
    overrides = manager_overrides or {}
    rng = np.random.default_rng(seed)
    quotes: dict[str, PricedQuote] = {}

    for code in codes:
        if code in overrides:
            override_val = int(overrides[code])
            if override_val <= 0:
                raise ValueError(f"Manager quote override for {code} must be positive.")
            quotes[code] = PricedQuote(
                creator_code=code,
                price_inr=override_val,
                price_model="manager_override",
                price_label="MANAGER",
            )
            continue

        s_val = float(subs.get(code, np.nan))
        v_val = float(usual_views.get(code, np.nan))
        p_followers = a * (max(1.0, s_val) ** followers_exponent) if np.isfinite(s_val) else None
        p_views = b * max(1.0, v_val) if np.isfinite(v_val) else None

        if model == "followers":
            raw = p_followers if p_followers is not None else (p_views or float(MIN_PRICE_INR))
        elif model == "views":
            raw = p_views if p_views is not None else (p_followers or float(MIN_PRICE_INR))
        else:
            vals = [p for p in (p_followers, p_views) if p is not None]
            avg = float(np.mean(vals)) if vals else float(MIN_PRICE_INR)
            noise = float(rng.lognormal(mean=0.0, sigma=mixed_sigma))
            raw = avg * noise

        quotes[code] = PricedQuote(
            creator_code=code,
            price_inr=_round_price(raw),
            price_model=model,
            price_label="SIMULATED",
        )

    return quotes
