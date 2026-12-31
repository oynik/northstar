"""Phase 5 tests: prices, PuLP optimiser, textbook 1,294k fixture, simulation, and backtest."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.fixtures import TEXTBOOK_CREATORS
from core.optimise import (
    InfeasiblePlan,
    OptimiseCandidate,
    optimise_plan,
    price_of_caution,
    why_not,
)
from core.prices import PRICE_MODELS, simulate_prices
from core.simulate import PostForecast, estimate_rho_from_residuals, simulate_plan_range
from eval.backtest import BacktestSnapshot, run_backtest


def _textbook_candidates() -> list[OptimiseCandidate]:
    return [
        OptimiseCandidate(
            code=c.code,
            price_inr=c.price_inr,
            p50_views=float(c.recent_median_views),
            p25_views=float(c.recent_median_views) * 0.8,
            like_rate=c.engagement_rate,
        )
        for c in TEXTBOOK_CREATORS
    ]


def test_textbook_seven_creators_10l_plan_totals_1294k() -> None:
    plan = optimise_plan(_textbook_candidates(), budget_inr=1_000_000, goal="reach", cap=0.40)
    assert not isinstance(plan, InfeasiblePlan)
    assert plan.total_spend_inr == 1_000_000
    assert plan.objective_value == pytest.approx(1_294_000.0)
    assert plan.allocation == {"C-02": 1, "C-03": 2, "C-04": 2, "C-05": 2}


def test_textbook_6l_plan_totals_830k_and_why_not_c01_costs_184k() -> None:
    cands = _textbook_candidates()
    plan_6l = optimise_plan(cands, budget_inr=600_000, goal="reach", cap=0.40)
    assert not isinstance(plan_6l, InfeasiblePlan)
    assert plan_6l.total_spend_inr == 600_000
    assert plan_6l.objective_value == pytest.approx(830_000.0)
    assert plan_6l.allocation == {"C-03": 1, "C-04": 2, "C-05": 2, "C-06": 1}

    wn = why_not(cands, creator_code="C-01", budget_inr=1_000_000, goal="reach", cap=0.40)
    assert not isinstance(wn.forced_plan, InfeasiblePlan)
    assert wn.forced_plan.objective_value == pytest.approx(1_110_000.0)
    assert wn.value_lost == pytest.approx(184_000.0)
    assert wn.allocation_diff is not None and "C-01" in wn.allocation_diff


def test_cap_determinism_worse_forecast_and_infeasible_explanations() -> None:
    cands = _textbook_candidates()
    p1 = optimise_plan(cands, budget_inr=1_000_000, cap=0.40)
    p2 = optimise_plan(cands, budget_inr=1_000_000, cap=0.40)
    assert p1 == p2
    assert not isinstance(p1, InfeasiblePlan)

    # Cap holds for every non-forced creator.
    cand_map = {c.code: c for c in cands}
    for code, count in p1.allocation.items():
        assert count * cand_map[code].price_inr <= 0.40 * 1_000_000

    # Worse forecast lowers that creator's spend.
    worse = [
        OptimiseCandidate(
            code=c.code,
            price_inr=c.price_inr,
            p50_views=1_000.0 if c.code == "C-03" else c.p50_views,
            p25_views=800.0 if c.code == "C-03" else c.p25_views,
            like_rate=c.like_rate,
        )
        for c in cands
    ]
    p_worse = optimise_plan(worse, budget_inr=1_000_000, cap=0.40)
    assert not isinstance(p_worse, InfeasiblePlan)
    assert p_worse.allocation.get("C-03", 0) < p1.allocation.get("C-03", 0)

    # Price of caution compares relaxed vs constrained.
    relaxed = optimise_plan(cands, budget_inr=1_000_000, cap=1.0)
    assert not isinstance(relaxed, InfeasiblePlan)
    assert price_of_caution(relaxed, p1) >= 0.0

    # Infeasible: forced creator exceeds budget.
    inf_budget = optimise_plan(cands, budget_inr=400_000, forced_in=["C-01"])
    assert isinstance(inf_budget, InfeasiblePlan)
    assert inf_budget.conflicting_rule == "budget_limit"
    assert "C-01" in inf_budget.reason

    # Infeasible: forced_in intersects forced_out.
    inf_conflict = optimise_plan(
        cands, budget_inr=1_000_000, forced_in=["C-02"], forced_out=["C-02"]
    )
    assert isinstance(inf_conflict, InfeasiblePlan)
    assert inf_conflict.conflicting_rule == "forced_in vs forced_out"


def test_simulated_price_models_and_manager_override() -> None:
    subs = {c.code: float(c.followers) for c in TEXTBOOK_CREATORS}
    views = {c.code: float(c.recent_median_views) for c in TEXTBOOK_CREATORS}

    for model in PRICE_MODELS:
        quotes = simulate_prices(subs, views, model=model, budget_inr=1_000_000, seed=42)
        assert set(quotes) == set(subs)
        assert all(q.price_label == "SIMULATED" for q in quotes.values())
        avg_posts = 1_000_000 / np.median([q.price_inr for q in quotes.values()])
        assert 5.0 <= avg_posts <= 10.0

    with_override = simulate_prices(subs, views, model="mixed", manager_overrides={"C-01": 250_000})
    assert with_override["C-01"].price_inr == 250_000
    assert with_override["C-01"].price_label == "MANAGER"
    assert with_override["C-02"].price_label == "SIMULATED"


def test_monte_carlo_range_does_not_sum_p10s() -> None:
    forecasts = [
        PostForecast(
            code=f"C-{i:02d}", posts=1, p10_views=60_000, p50_views=100_000, p90_views=160_000
        )
        for i in range(1, 6)
    ]
    res = simulate_plan_range(forecasts, rho=0.30, n_draws=3000, seed=42)
    assert res.p10 < res.p50 < res.p90
    assert res.p10 > res.naive_sum_p10
    assert res.p90 < res.naive_sum_p90
    assert res.plain_label == "8 times in 10"

    # Correlation estimator returns sane bounded rho.
    rng = np.random.default_rng(0)
    shared = rng.normal(size=(40, 1))
    mat = shared + 0.5 * rng.normal(size=(40, 4))
    rho_est = estimate_rho_from_residuals(mat)
    assert 0.5 < rho_est < 0.95


def test_backtest_runs_all_price_models_and_scores_non_posters_zero() -> None:
    df = pd.DataFrame(
        [
            {
                "code": c.code,
                "subs": float(c.followers),
                "usual_views": float(c.recent_median_views),
                "p25_views": float(c.recent_median_views) * 0.8,
                "p50_views": float(c.recent_median_views),
                "like_rate": c.engagement_rate,
            }
            for c in TEXTBOOK_CREATORS
        ]
    )
    snaps = [
        BacktestSnapshot(
            as_of_date="2019-01-01",  # overlaps calibration -> must be flagged
            candidates=df,
            actual_views_by_code={
                "C-02": [300_000.0],
                "C-03": [240_000.0, 200_000.0],
                "C-05": [190_000.0],  # only 1 post; 2nd post scores 0!
                # C-04 did not post -> 0!
            },
        ),
        BacktestSnapshot(
            as_of_date="2019-04-01",  # clean test date
            candidates=df,
            actual_views_by_code={
                "C-02": [350_000.0],
                "C-03": [260_000.0, 210_000.0],
                "C-04": [120_000.0],
                "C-05": [210_000.0, 160_000.0],
            },
        ),
    ]
    report = run_backtest(snaps, budget_inr=1_000_000, n_bootstrap=100, seed=42)
    assert set(report["by_price_model"]) == set(PRICE_MODELS)
    for model_data in report["by_price_model"].values():
        assert model_data["price_label"] == "SIMULATED"
        assert model_data["n_dates"] == 2
        assert model_data["dates"][0]["overlaps_train_or_cal"] is True
        assert model_data["dates"][1]["overlaps_train_or_cal"] is False
