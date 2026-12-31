"""Historical plan backtest across all 3 SIMULATED price models (Phase 5).

Compares four strategies under identical budget, creator cap, and prices:
- ours:                MILP optimiser maximising predicted P50 views
- most_followed:       greedy pick by subscriber count
- best_views_per_inr:  greedy pick by usual_views / price
- random:              seeded random feasible allocation

A selected creator who did NOT post in the outcome window counts as 0 actual views.
Any backtest date before 2019-04-01 overlaps training or calibration and is explicitly
labelled `overlaps_train_or_cal=True`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from core.optimise import (
    DEFAULT_MAX_SHARE,
    SECOND_POST_MULTIPLIER,
    InfeasiblePlan,
    OptimiseCandidate,
    optimise_plan,
)
from core.prices import PRICE_MODELS, PriceModel, simulate_prices

CLEAN_TEST_START = "2019-04-01"


@dataclass(frozen=True)
class BacktestSnapshot:
    """One historical campaign planning date and its realised outcome window."""

    as_of_date: str
    candidates: pd.DataFrame  # code, subs, usual_views, p25_views, p50_views, like_rate
    actual_views_by_code: dict[str, list[float]]  # sorted post views; missing creator = 0


def _realised_views(
    allocation: dict[str, int],
    actual_views_by_code: dict[str, list[float]],
) -> float:
    """Sum realised views for allocated posts; non-posting creators contribute 0."""
    total = 0.0
    for code, posts in allocation.items():
        observed = actual_views_by_code.get(code, [])
        for k in range(posts):
            total += float(observed[k]) if k < len(observed) else 0.0
    return total


def _greedy_allocation(
    candidates: list[OptimiseCandidate],
    scores: dict[str, float],
    budget_inr: int,
    cap: float,
) -> dict[str, int]:
    """Deterministic greedy allocator honoring budget, cap, and max 2 posts per creator."""
    ordered = sorted(candidates, key=lambda c: (-scores[c.code], c.code))
    allocation: dict[str, int] = {}
    spend_left = budget_inr
    cap_inr = cap * budget_inr

    for cand in ordered:
        count = 0
        for _ in range(cand.max_posts):
            if cand.price_inr <= spend_left and (count + 1) * cand.price_inr <= cap_inr:
                count += 1
                spend_left -= cand.price_inr
        if count > 0:
            allocation[cand.code] = count
    return allocation


def _random_allocation(
    candidates: list[OptimiseCandidate],
    budget_inr: int,
    cap: float,
    rng: np.random.Generator,
) -> dict[str, int]:
    shuffled = list(candidates)
    rng.shuffle(shuffled)
    scores = {cand.code: float(len(shuffled) - i) for i, cand in enumerate(shuffled)}
    return _greedy_allocation(candidates, scores, budget_inr, cap)


def _bootstrap_ci(
    diffs: list[float],
    n_resamples: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    if not diffs:
        return {"mean": 0.0, "ci_low_95": 0.0, "ci_high_95": 0.0}
    arr = np.asarray(diffs, dtype=np.float64)
    rng = np.random.default_rng(seed)
    means = np.array(
        [rng.choice(arr, size=len(arr), replace=True).mean() for _ in range(n_resamples)],
        dtype=np.float64,
    )
    lo, hi = np.quantile(means, [0.025, 0.975])
    return {"mean": float(arr.mean()), "ci_low_95": float(lo), "ci_high_95": float(hi)}


def run_backtest(
    snapshots: list[BacktestSnapshot],
    budget_inr: int = 1_000_000,
    cap: float = DEFAULT_MAX_SHARE,
    price_models: tuple[PriceModel, ...] = PRICE_MODELS,
    seed: int = 42,
    n_bootstrap: int = 1000,
) -> dict[str, Any]:
    """Run historical strategy comparison across every requested simulated price model."""
    results_by_model: dict[str, Any] = {}

    for model_idx, price_model in enumerate(price_models):
        rows: list[dict[str, Any]] = []
        rng = np.random.default_rng(seed + model_idx * 101)

        for snap_idx, snap in enumerate(snapshots):
            df = snap.candidates.copy()
            subs_map = dict(zip(df["code"].astype(str), df["subs"].astype(float), strict=True))
            usual_map = dict(
                zip(df["code"].astype(str), df["usual_views"].astype(float), strict=True)
            )
            quotes = simulate_prices(
                subs=subs_map,
                usual_views=usual_map,
                model=price_model,
                budget_inr=budget_inr,
                seed=seed + snap_idx,
            )
            cands = [
                OptimiseCandidate(
                    code=str(row["code"]),
                    price_inr=quotes[str(row["code"])].price_inr,
                    p50_views=float(row["p50_views"]),
                    p25_views=float(row["p25_views"]),
                    like_rate=float(row.get("like_rate", 0.0)),
                )
                for _, row in df.iterrows()
            ]
            ours_res = optimise_plan(
                cands,
                budget_inr=budget_inr,
                goal="reach",
                cap=cap,
                second_post_multiplier=SECOND_POST_MULTIPLIER,
            )
            ours_alloc = {} if isinstance(ours_res, InfeasiblePlan) else ours_res.allocation

            follow_alloc = _greedy_allocation(cands, subs_map, budget_inr, cap)
            vpr_scores = {c.code: usual_map[c.code] / max(1, c.price_inr) for c in cands}
            vpr_alloc = _greedy_allocation(cands, vpr_scores, budget_inr, cap)
            rand_alloc = _random_allocation(cands, budget_inr, cap, rng)

            ours_actual = _realised_views(ours_alloc, snap.actual_views_by_code)
            follow_actual = _realised_views(follow_alloc, snap.actual_views_by_code)
            vpr_actual = _realised_views(vpr_alloc, snap.actual_views_by_code)
            rand_actual = _realised_views(rand_alloc, snap.actual_views_by_code)

            rows.append(
                {
                    "as_of_date": snap.as_of_date,
                    "overlaps_train_or_cal": bool(snap.as_of_date < CLEAN_TEST_START),
                    "price_label": "SIMULATED",
                    "ours": ours_actual,
                    "most_followed": follow_actual,
                    "best_views_per_inr": vpr_actual,
                    "random": rand_actual,
                    "diff_vs_most_followed": ours_actual - follow_actual,
                    "diff_vs_views_per_inr": ours_actual - vpr_actual,
                    "diff_vs_random": ours_actual - rand_actual,
                }
            )

        n_dates = len(rows)
        results_by_model[price_model] = {
            "price_label": "SIMULATED",
            "n_dates": n_dates,
            "win_rate_vs_most_followed": (
                sum(1 for r in rows if r["diff_vs_most_followed"] > 0) / n_dates if n_dates else 0.0
            ),
            "win_rate_vs_views_per_inr": (
                sum(1 for r in rows if r["diff_vs_views_per_inr"] > 0) / n_dates if n_dates else 0.0
            ),
            "win_rate_vs_random": (
                sum(1 for r in rows if r["diff_vs_random"] > 0) / n_dates if n_dates else 0.0
            ),
            "ci_diff_vs_most_followed": _bootstrap_ci(
                [r["diff_vs_most_followed"] for r in rows],
                n_resamples=n_bootstrap,
                seed=seed,
            ),
            "ci_diff_vs_views_per_inr": _bootstrap_ci(
                [r["diff_vs_views_per_inr"] for r in rows],
                n_resamples=n_bootstrap,
                seed=seed,
            ),
            "ci_diff_vs_random": _bootstrap_ci(
                [r["diff_vs_random"] for r in rows],
                n_resamples=n_bootstrap,
                seed=seed,
            ),
            "dates": rows,
        }

    return {
        "budget_inr": budget_inr,
        "cap": cap,
        "clean_test_start": CLEAN_TEST_START,
        "price_label": "SIMULATED",
        "by_price_model": results_by_model,
    }
