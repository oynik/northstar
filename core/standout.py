"""Stand-out analysis features (Phase 9): stability, flip points, tripwires, leak audit.

All figures are computed directly by the optimiser/data layer (zero LLM math).
- Plan stability: seeded re-solves sampling forecasts across all 3 SIMULATED price models.
- Flip point: binary search on one creator's price (up) then forecast (down) until dropped.
- Tripwires: actionable monitoring rule tied to each selected creator's low P10 estimate.
- Leak audit: reads artifacts/leak_report.json without ever inventing passing results.
- Sponsored adjustment: correlation summary only, never a causal claim.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np

from core.ledger import format_inr, format_views_compact
from core.optimise import (
    DEFAULT_MAX_SHARE,
    SECOND_POST_MULTIPLIER,
    GoalMode,
    InfeasiblePlan,
    OptimiseCandidate,
    optimise_plan,
)
from core.prices import PRICE_MODELS, PriceModel, simulate_prices
from core.simulate import post_log_sigma

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ARTIFACTS_DIR = ROOT_DIR / "artifacts"
DEFAULT_STABILITY_WORLDS = 300


def compute_plan_stability(
    candidates: Iterable[OptimiseCandidate],
    subs_by_code: dict[str, float],
    usual_by_code: dict[str, float],
    budget_inr: int,
    goal: GoalMode = "reach",
    cap: float = DEFAULT_MAX_SHARE,
    n_worlds: int = DEFAULT_STABILITY_WORLDS,
    seed: int = 42,
    price_models: tuple[PriceModel, ...] = PRICE_MODELS,
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
) -> dict[str, Any]:
    """Re-solve across `n_worlds` sampled forecast worlds split across the 3 price models."""
    cand_list = list(candidates)
    if not cand_list or n_worlds <= 0:
        return {"n_worlds": 0, "price_models": list(price_models), "creators": []}

    rng = np.random.default_rng(seed)
    counts = {c.code: 0 for c in cand_list}
    feasible_worlds = 0

    worlds_per_model = max(1, n_worlds // len(price_models))
    remainder = n_worlds - worlds_per_model * len(price_models)

    for m_idx, p_model in enumerate(price_models):
        n_this = worlds_per_model + (1 if m_idx < remainder else 0)
        quotes = simulate_prices(
            subs=subs_by_code,
            usual_views=usual_by_code,
            model=p_model,
            budget_inr=budget_inr,
            seed=seed + m_idx * 37,
        )
        for _ in range(n_this):
            sampled_cands: list[OptimiseCandidate] = []
            for c in cand_list:
                lo = c.p10_views if c.p10_views is not None else c.p50_views * 0.70
                hi = c.p90_views if c.p90_views is not None else c.p50_views * 1.40
                sigma = post_log_sigma(lo, hi)
                shock = float(rng.standard_normal())
                mult = float(np.exp(np.clip(sigma * shock, -1.5, 1.5)))
                sampled_cands.append(
                    OptimiseCandidate(
                        code=c.code,
                        price_inr=quotes[c.code].price_inr,
                        p50_views=max(1.0, c.p50_views * mult),
                        p25_views=max(1.0, c.p25_views * mult),
                        like_rate=c.like_rate,
                        p10_views=lo,
                        p90_views=hi,
                        max_posts=c.max_posts,
                        discount_multiplier=c.discount_multiplier,
                    )
                )
            solved = optimise_plan(
                sampled_cands,
                budget_inr=budget_inr,
                goal=goal,
                cap=cap,
                second_post_multiplier=second_post_multiplier,
            )
            if isinstance(solved, InfeasiblePlan):
                continue
            feasible_worlds += 1
            for code in solved.allocation:
                counts[code] += 1

    denom = max(1, feasible_worlds)
    creators = [
        {
            "creator_code": code,
            "selected_worlds": count,
            "total_worlds": feasible_worlds,
            "selection_share": round(count / denom, 4),
            "summary": (
                f"{code} stays in the plan in {round(count / denom * 100)}% of simulated worlds"
            ),
        }
        for code, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    return {
        "n_worlds": feasible_worlds,
        "requested_worlds": n_worlds,
        "price_models": list(price_models),
        "price_label": "SIMULATED",
        "creators": creators,
    }


def _replace_candidate(
    cand_list: list[OptimiseCandidate],
    code: str,
    *,
    price_inr: int | None = None,
    p50_views: float | None = None,
    p25_views: float | None = None,
) -> list[OptimiseCandidate]:
    out: list[OptimiseCandidate] = []
    for c in cand_list:
        if c.code != code:
            out.append(c)
        else:
            out.append(
                OptimiseCandidate(
                    code=c.code,
                    price_inr=c.price_inr if price_inr is None else int(price_inr),
                    p50_views=c.p50_views if p50_views is None else float(p50_views),
                    p25_views=c.p25_views if p25_views is None else float(p25_views),
                    like_rate=c.like_rate,
                    p10_views=c.p10_views,
                    p90_views=c.p90_views,
                    max_posts=c.max_posts,
                    discount_multiplier=c.discount_multiplier,
                )
            )
    return out


def compute_flip_points(
    candidates: Iterable[OptimiseCandidate],
    budget_inr: int,
    goal: GoalMode = "reach",
    cap: float = DEFAULT_MAX_SHARE,
    forced_in: Iterable[str] = (),
    forced_out: Iterable[str] = (),
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
    iterations: int = 18,
) -> list[dict[str, Any]]:
    """Binary-search price (upward) and forecast (downward) until each chosen creator drops out."""
    cand_list = list(candidates)
    base = optimise_plan(
        cand_list,
        budget_inr=budget_inr,
        goal=goal,
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
        second_post_multiplier=second_post_multiplier,
    )
    if isinstance(base, InfeasiblePlan):
        return []

    cand_map = {c.code: c for c in cand_list}
    forced_in_set = set(forced_in)
    results: list[dict[str, Any]] = []

    for code in sorted(base.allocation):
        orig = cand_map[code]
        if code in forced_in_set:
            results.append(
                {
                    "creator_code": code,
                    "forced_in": True,
                    "price_flip_inr": None,
                    "price_headroom_pct": None,
                    "forecast_flip_views": None,
                    "forecast_cushion_pct": None,
                    "summary": f"{code} is forced in by the manager and cannot be dropped.",
                }
            )
            continue

        # 1. Price flip point (binary search upward between current price and budget+1).
        hi_price = max(orig.price_inr + 1_000, int(cap * budget_inr) + 1_000, budget_inr + 1_000)
        lo_price = orig.price_inr
        test_hi = optimise_plan(
            _replace_candidate(cand_list, code, price_inr=hi_price),
            budget_inr=budget_inr,
            goal=goal,
            cap=cap,
            forced_in=forced_in,
            forced_out=forced_out,
            second_post_multiplier=second_post_multiplier,
        )
        price_flip: int | None = None
        if not isinstance(test_hi, InfeasiblePlan) and code not in test_hi.allocation:
            for _ in range(iterations):
                mid = (lo_price + hi_price) // 2
                if mid <= lo_price or mid >= hi_price:
                    break
                solved = optimise_plan(
                    _replace_candidate(cand_list, code, price_inr=mid),
                    budget_inr=budget_inr,
                    goal=goal,
                    cap=cap,
                    forced_in=forced_in,
                    forced_out=forced_out,
                    second_post_multiplier=second_post_multiplier,
                )
                if not isinstance(solved, InfeasiblePlan) and code in solved.allocation:
                    lo_price = mid
                else:
                    hi_price = mid
            price_flip = hi_price

        # 2. Forecast flip point (binary search downward multiplier in [0, 1]).
        lo_mult, hi_mult = 0.0, 1.0
        test_zero = optimise_plan(
            _replace_candidate(cand_list, code, p50_views=0.0, p25_views=0.0),
            budget_inr=budget_inr,
            goal=goal,
            cap=cap,
            forced_in=forced_in,
            forced_out=forced_out,
            second_post_multiplier=second_post_multiplier,
        )
        forecast_flip: int | None = None
        if not isinstance(test_zero, InfeasiblePlan) and code not in test_zero.allocation:
            for _ in range(iterations):
                mid_m = (lo_mult + hi_mult) / 2.0
                solved = optimise_plan(
                    _replace_candidate(
                        cand_list,
                        code,
                        p50_views=orig.p50_views * mid_m,
                        p25_views=orig.p25_views * mid_m,
                    ),
                    budget_inr=budget_inr,
                    goal=goal,
                    cap=cap,
                    forced_in=forced_in,
                    forced_out=forced_out,
                    second_post_multiplier=second_post_multiplier,
                )
                if not isinstance(solved, InfeasiblePlan) and code in solved.allocation:
                    hi_mult = mid_m
                else:
                    lo_mult = mid_m
            base_metric = orig.p25_views if goal == "safer" else orig.p50_views
            forecast_flip = int(round(base_metric * lo_mult))

        price_headroom = (
            round((price_flip - orig.price_inr) / orig.price_inr * 100.0, 1)
            if price_flip is not None and orig.price_inr > 0
            else None
        )
        base_metric = orig.p25_views if goal == "safer" else orig.p50_views
        forecast_cushion = (
            round((base_metric - forecast_flip) / base_metric * 100.0, 1)
            if forecast_flip is not None and base_metric > 0
            else None
        )
        summary = (
            f"{code} drops out if its price rises to {format_inr(price_flip)} "
            f"(+{price_headroom}% headroom)"
            if price_flip is not None
            else f"{code} remains selected up to the cap test limit."
        )
        if forecast_flip is not None:
            summary += (
                f", or if its forecast falls below {format_views_compact(forecast_flip)} views."
            )

        results.append(
            {
                "creator_code": code,
                "forced_in": False,
                "current_price_inr": orig.price_inr,
                "price_flip_inr": price_flip,
                "price_headroom_pct": price_headroom,
                "forecast_flip_views": forecast_flip,
                "forecast_cushion_pct": forecast_cushion,
                "price_label": "SIMULATED",
                "summary": summary,
            }
        )

    return results


def build_tripwires(plan_items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build monitoring tripwires tied to each selected creator's calibrated P10 floor."""
    tripwires: list[dict[str, Any]] = []
    for item in plan_items:
        code = str(item["creator_code"])
        posts = int(item["posts"])
        low_floor = int(round(float(item.get("p10_views", item["expected_views"] * 0.7))))
        if posts >= 2:
            rule = (
                f"If {code}'s first post ends below {format_views_compact(low_floor)} views "
                "(its low figure), pause the second payment and review before proceeding."
            )
            severity = "pause_second_payment"
        else:
            rule = (
                f"If {code}'s post ends below {format_views_compact(low_floor)} views "
                "(its low figure), pause follow-on bookings with this creator."
            )
            severity = "review_renewal"
        tripwires.append(
            {
                "creator_code": code,
                "posts": posts,
                "low_threshold_views": low_floor,
                "action": severity,
                "rule": rule,
            }
        )
    return tripwires


def load_leak_report(artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR) -> dict[str, Any]:
    """Read artifacts/leak_report.json, or return a clearly labelled pending placeholder."""
    path = artifacts_dir / "leak_report.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))

    return {
        "dataset": "YouNiverse (CC BY 4.0, Zenodo 4650046)",
        "status": "pending_kaggle_export",
        "all_automated_checks_passed": None,
        "checks": {},
        "note": (
            "artifacts/leak_report.json has not been exported from Kaggle notebook "
            "02_features yet. Local unit tests in tests/test_phase3_features.py pass on "
            "synthetic data; no real-dataset audit status is claimed until exported."
        ),
        "known_unfixable_leaks": [
            {
                "id": "late_crawl_history_views",
                "severity": "medium",
                "summary": "Historical video view and like counts were collected in Oct-Nov 2019.",
            },
            {
                "id": "late_crawl_training_labels",
                "severity": "medium",
                "summary": "Training target counts also reflect views accumulated by late 2019.",
            },
            {
                "id": "deleted_video_survivorship",
                "severity": "low",
                "summary": "Deleted or private videos before late 2019 are absent from YouNiverse.",
            },
        ],
    }


def summarize_sponsored_correlation(
    log_ratios: Iterable[float],
    sponsored_flags: Iterable[bool],
    min_per_group: int = 30,
) -> dict[str, Any]:
    """Report correlation (never causation) between sponsored label and log view ratio."""
    y = np.asarray(list(log_ratios), dtype=np.float64)
    sp = np.asarray(list(sponsored_flags), dtype=bool)
    valid = np.isfinite(y)
    y_sp = y[valid & sp]
    y_org = y[valid & ~sp]
    if len(y_sp) < min_per_group or len(y_org) < min_per_group:
        return {
            "supported": False,
            "n_sponsored": int(len(y_sp)),
            "n_organic": int(len(y_org)),
            "note": (
                "Insufficient sponsored observations to estimate a reliable correlation; "
                "no adjustment applied."
            ),
            "causal_claim": False,
        }
    diff = float(np.median(y_sp) - np.median(y_org))
    return {
        "supported": True,
        "n_sponsored": int(len(y_sp)),
        "n_organic": int(len(y_org)),
        "median_log_ratio_diff": round(diff, 4),
        "multiplier_correlation": round(float(np.exp(diff)), 4),
        "note": (
            "Observed correlation only — sponsored posts are not randomly assigned, "
            "so this is NOT a causal effect."
        ),
        "causal_claim": False,
    }
