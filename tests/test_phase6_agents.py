"""Phase 6 tests proving each agent (Trend Scout, Intel, Auditor, Arbitration) shapes a plan."""

from __future__ import annotations

import json

import pytest

from agents.arbitrate import arbitrate_candidates, run_arbitrated_plan
from agents.auditor import AuditTarget, audit_creators
from agents.intel import build_intel_card
from agents.trend import forecast_topic_trend, trend_adjustment_factor
from core.fixtures import TEXTBOOK_CREATORS
from core.optimise import InfeasiblePlan


def _base_cards_and_prices() -> tuple[list, dict[str, int]]:
    cards = [
        build_intel_card(
            creator_code=c.code,
            p10_views=c.recent_median_views * 0.7,
            p25_views=c.recent_median_views * 0.85,
            p50_views=float(c.recent_median_views),
            p90_views=c.recent_median_views * 1.4,
            like_rate=c.engagement_rate,
            n_hist=20,
            top_factors_raw=json.dumps(
                [
                    {"feature": "log_usual", "contribution": 0.21},
                    {"feature": "momentum", "contribution": 0.12},
                    {"feature": "topic_trend", "contribution": -0.04},
                ]
            ),
        )
        for c in TEXTBOOK_CREATORS
    ]
    prices = {c.code: c.price_inr for c in TEXTBOOK_CREATORS}
    return cards, prices


def test_trend_scout_rolling_origin_and_bounded_factor() -> None:
    # Rising share series favors exponential smoothing over lagged seasonal naive.
    rising = [0.05, 0.06, 0.07, 0.08, 0.09, 0.10, 0.12, 0.13, 0.15, 0.18, 0.21, 0.24]
    fc = forecast_topic_trend("skincare", rising, weeks_ahead=3, min_train_weeks=6)
    assert fc.n_backtest_origins == 6
    assert fc.winning_method in {"seasonal_naive", "exp_smoothing"}
    assert fc.source_label == "MODEL"
    assert len(fc.history_points) == 12
    assert 0.85 <= trend_adjustment_factor(fc) <= 1.15


def test_intel_card_formats_shap_drivers_without_lightgbm() -> None:
    cards, _ = _base_cards_and_prices()
    c03 = next(c for c in cards if c.creator_code == "C-03")
    assert c03.range_label == "8 times in 10"
    assert len(c03.top_factors) == 3
    assert c03.top_factors[0]["label"] == "Creator's usual views"
    assert c03.top_factors[2]["direction"] == "down"


def test_auditor_flags_say_worth_checking_and_never_accuse() -> None:
    targets = [
        AuditTarget(code="C-01", growth_4w=0.01, views_per_sub=0.25, like_rate=0.04, momentum=1.0),
        AuditTarget(code="C-02", growth_4w=0.02, views_per_sub=0.28, like_rate=0.04, momentum=0.98),
        AuditTarget(
            code="C-03", growth_4w=0.015, views_per_sub=0.26, like_rate=0.045, momentum=1.05
        ),
        AuditTarget(
            code="C-04",
            growth_4w=0.018,
            views_per_sub=0.27,
            like_rate=0.042,
            momentum=0.99,
            text_blob="Reviewing skin-lightening claims on campus",
        ),
        AuditTarget(
            code="C-05", growth_4w=0.95, views_per_sub=0.29, like_rate=0.041, momentum=0.35
        ),
    ]
    flags_map = audit_creators(
        targets,
        brand_safety_keywords=["skin-lightening"],
        avoid_terms=["political"],
    )
    assert any(f.severity == "hard_rule" for f in flags_map["C-04"])
    assert any(f.signal == "growth_4w" for f in flags_map["C-05"])
    assert any(f.signal == "recent_fall" for f in flags_map["C-05"])

    forbidden = ("fake", "fraud", "bot")
    for flags in flags_map.values():
        for flag in flags:
            low = flag.message.lower()
            assert "worth checking" in low
            assert all(word not in low for word in forbidden)


def test_arbitration_order_and_visible_price_of_caution() -> None:
    cards, prices = _base_cards_and_prices()
    # Mutate history lengths to exercise all 4 tiers cleanly.
    adjusted_cards = []
    for card in cards:
        if card.creator_code == "C-06":
            adjusted_cards.append(
                build_intel_card(card.creator_code, 40_000, 50_000, 60_000, 80_000, n_hist=3)
            )
        elif card.creator_code == "C-04":
            adjusted_cards.append(
                build_intel_card(card.creator_code, 80_000, 95_000, 110_000, 150_000, n_hist=7)
            )
        else:
            adjusted_cards.append(card)

    flags_map = audit_creators(
        [
            AuditTarget(
                code="C-02",
                growth_4w=0.01,
                views_per_sub=0.3,
                like_rate=0.04,
                momentum=1.0,
                text_blob="contains political endorsement",
            ),
            AuditTarget(
                code="C-05",
                growth_4w=0.02,
                views_per_sub=0.3,
                like_rate=0.04,
                momentum=0.30,  # recent fall -> unusual_numbers
            ),
            AuditTarget(code="C-03", growth_4w=0.015, views_per_sub=0.3, like_rate=0.04),
            AuditTarget(code="C-04", growth_4w=0.015, views_per_sub=0.3, like_rate=0.04),
        ],
        avoid_terms=["political"],
    )

    decisions = arbitrate_candidates(adjusted_cards, prices, flags_by_code=flags_map)
    assert decisions["C-02"].action == "excluded_hard_rule"
    assert decisions["C-02"].candidate.max_posts == 0
    assert decisions["C-05"].action == "discounted_unusual"
    assert decisions["C-05"].candidate.max_posts == 1
    assert decisions["C-05"].candidate.discount_multiplier == pytest.approx(0.80)
    assert decisions["C-04"].action == "limited_history"
    assert decisions["C-04"].candidate.max_posts == 1
    assert decisions["C-04"].candidate.p10_views < 80_000
    assert decisions["C-04"].candidate.p90_views > 150_000
    assert decisions["C-06"].action == "excluded_insufficient_history"
    assert decisions["C-06"].candidate.max_posts == 0

    result = run_arbitrated_plan(
        intel_cards=adjusted_cards,
        prices_by_code=prices,
        budget_inr=1_000_000,
        flags_by_code=flags_map,
    )
    assert not isinstance(result.raw_plan, InfeasiblePlan)
    assert not isinstance(result.arbitrated_plan, InfeasiblePlan)
    # Excluding C-02 and discounting/capping C-05 and C-04 visibly changes the plan & cost.
    assert result.raw_plan.allocation != result.arbitrated_plan.allocation
    assert result.price_of_caution_value is not None
    assert result.price_of_caution_value > 0.0
