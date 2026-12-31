"""Phase 9 tests: plan stability, flip points, tripwires, leak audit, sponsored correlation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from api.main import app
from core.fixtures import TEXTBOOK_CREATORS
from core.optimise import InfeasiblePlan, OptimiseCandidate, optimise_plan
from core.standout import (
    build_tripwires,
    compute_flip_points,
    compute_plan_stability,
    load_leak_report,
    summarize_sponsored_correlation,
)

client = TestClient(app)


def _candidates() -> tuple[list[OptimiseCandidate], dict[str, float], dict[str, float]]:
    cands = [
        OptimiseCandidate(
            code=c.code,
            price_inr=c.price_inr,
            p50_views=float(c.recent_median_views),
            p25_views=float(c.recent_median_views) * 0.85,
            like_rate=c.engagement_rate,
            p10_views=float(c.recent_median_views) * 0.70,
            p90_views=float(c.recent_median_views) * 1.40,
        )
        for c in TEXTBOOK_CREATORS
    ]
    subs = {c.code: float(c.followers) for c in TEXTBOOK_CREATORS}
    usual = {c.code: float(c.recent_median_views) for c in TEXTBOOK_CREATORS}
    return cands, subs, usual


def test_plan_stability_is_deterministic_across_all_three_price_models() -> None:
    cands, subs, usual = _candidates()
    r1 = compute_plan_stability(cands, subs, usual, budget_inr=1_000_000, n_worlds=30, seed=42)
    r2 = compute_plan_stability(cands, subs, usual, budget_inr=1_000_000, n_worlds=30, seed=42)
    assert r1 == r2
    assert r1["price_label"] == "SIMULATED"
    assert set(r1["price_models"]) == {"followers", "views", "mixed"}
    assert r1["n_worlds"] == 30
    assert all(0.0 <= row["selection_share"] <= 1.0 for row in r1["creators"])


def test_flip_points_actually_drop_creator_in_optimiser() -> None:
    cands, _, _ = _candidates()
    flips = compute_flip_points(cands, budget_inr=1_000_000, goal="reach", cap=0.40)
    assert len(flips) > 0

    for row in flips:
        code = row["creator_code"]
        if row["price_flip_inr"] is not None:
            bumped = [
                OptimiseCandidate(
                    code=c.code,
                    price_inr=int(row["price_flip_inr"]) + 10_000
                    if c.code == code
                    else c.price_inr,
                    p50_views=c.p50_views,
                    p25_views=c.p25_views,
                    like_rate=c.like_rate,
                )
                for c in cands
            ]
            res = optimise_plan(bumped, budget_inr=1_000_000, goal="reach", cap=0.40)
            assert not isinstance(res, InfeasiblePlan)
            assert code not in res.allocation

        if row["forecast_flip_views"] is not None:
            cut = [
                OptimiseCandidate(
                    code=c.code,
                    price_inr=c.price_inr,
                    p50_views=max(0.0, row["forecast_flip_views"] - 1_000.0)
                    if c.code == code
                    else c.p50_views,
                    p25_views=c.p25_views,
                    like_rate=c.like_rate,
                )
                for c in cands
            ]
            res = optimise_plan(cut, budget_inr=1_000_000, goal="reach", cap=0.40)
            assert not isinstance(res, InfeasiblePlan)
            assert code not in res.allocation


def test_tripwires_leak_report_and_sponsored_correlation() -> None:
    tw = build_tripwires(
        [
            {"creator_code": "C-03", "posts": 2, "p10_views": 161_000, "expected_views": 414_000},
            {"creator_code": "C-06", "posts": 1, "p10_views": 42_000, "expected_views": 60_000},
        ]
    )
    assert tw[0]["action"] == "pause_second_payment"
    assert "161k" in tw[0]["rule"]
    assert tw[1]["action"] == "review_renewal"

    # When artifacts/leak_report.json is absent, never fabricate passing check results.
    leak = load_leak_report(artifacts_dir=Path("/nonexistent-northstar-dir"))
    assert leak["all_automated_checks_passed"] is None
    assert len(leak["known_unfixable_leaks"]) >= 1

    # Sponsored correlation marks causal_claim=False.
    rng = np.random.default_rng(0)
    y = np.concatenate([rng.normal(-0.1, 0.2, 50), rng.normal(0.0, 0.2, 50)])
    flags = [True] * 50 + [False] * 50
    corr = summarize_sponsored_correlation(y, flags, min_per_group=30)
    assert corr["supported"] is True
    assert corr["causal_claim"] is False
    assert "correlation" in corr["note"].lower()


def test_standout_and_leak_report_endpoints() -> None:
    plan_resp = client.post(
        "/api/plan",
        json={"sentence": "Promote sunscreen with ₹10 lakh"},
    )
    assert plan_resp.status_code == 200
    brief = plan_resp.json()["brief"]

    standout_resp = client.post("/api/standout", json={"brief": brief, "n_worlds": 30})
    assert standout_resp.status_code == 200
    st = standout_resp.json()
    assert st["stability"]["n_worlds"] == 30
    assert len(st["flip_points"]) > 0
    assert len(st["tripwires"]) > 0

    leak_resp = client.get("/api/leak-report")
    assert leak_resp.status_code == 200
    assert "known_unfixable_leaks" in leak_resp.json()
