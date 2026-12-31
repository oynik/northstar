"""Arbitration policy combining Trend Scout, Intel, and Auditor outputs (Phase 6).

Exact priority order from docs/IMPLEMENTATION_PLAN.md:
1. Hard rule broken        -> exclude (`max_posts=0`) and show the exact rule.
2. Unusual numbers flag    -> discount `x 0.80` and limit to `1` post (policy choice).
3. Little history (5-9)    -> limit to `1` post and widen P10/P90 range (policy choice).
4. Under 5 posts (<5)      -> exclude (`max_posts=0`).

Reports the exact `price_of_caution` as the goal-metric difference between the
un-arbitrated solve and the arbitrated solve.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from agents.auditor import AuditFlag
from agents.intel import IntelCard
from agents.trend import TopicTrendForecast, trend_adjustment_factor
from core.optimise import (
    DEFAULT_MAX_POSTS,
    DEFAULT_MAX_SHARE,
    SECOND_POST_MULTIPLIER,
    GoalMode,
    InfeasiblePlan,
    OptimiseCandidate,
    OptimisedPlan,
    optimise_plan,
    price_of_caution,
)

UNUSUAL_DISCOUNT_MULTIPLIER = 0.80
UNUSUAL_MAX_POSTS = 1
LIMITED_HISTORY_MIN = 5
LIMITED_HISTORY_MAX = 9
LIMITED_HISTORY_MAX_POSTS = 1
LIMITED_HISTORY_P10_MULT = 0.85
LIMITED_HISTORY_P90_MULT = 1.15

ArbitrationAction = Literal[
    "ok",
    "excluded_hard_rule",
    "excluded_unusual",
    "discounted_unusual",
    "limited_history",
    "excluded_insufficient_history",
]


@dataclass(frozen=True)
class ArbitratedCreator:
    """Adjusted candidate plus transparent arbitration decision and policy notes."""

    candidate: OptimiseCandidate
    action: ArbitrationAction
    reason: str
    policy_choice: bool
    flags: tuple[AuditFlag, ...]
    trend_factor: float


@dataclass(frozen=True)
class ArbitratedPlanResult:
    """Side-by-side un-arbitrated vs arbitrated plans and exact price of caution."""

    raw_plan: OptimisedPlan | InfeasiblePlan
    arbitrated_plan: OptimisedPlan | InfeasiblePlan
    price_of_caution_value: float | None
    decisions: dict[str, ArbitratedCreator]


def arbitrate_candidates(
    intel_cards: Iterable[IntelCard],
    prices_by_code: dict[str, int],
    flags_by_code: dict[str, list[AuditFlag]] | None = None,
    trend_by_topic: dict[str, TopicTrendForecast] | None = None,
    topic_by_code: dict[str, str] | None = None,
    max_posts_default: int = DEFAULT_MAX_POSTS,
    exclude_unusual: bool = False,
) -> dict[str, ArbitratedCreator]:
    """Apply the 4-tier arbitration order and Trend Scout bounded multiplier."""
    flags_map = flags_by_code or {}
    trends = trend_by_topic or {}
    topics = topic_by_code or {}
    decisions: dict[str, ArbitratedCreator] = {}

    for card in intel_cards:
        code = card.creator_code
        price = int(prices_by_code[code])
        creator_flags = tuple(flags_map.get(code, ()))
        topic = topics.get(code)
        trend_mult = trend_adjustment_factor(trends[topic]) if (topic and topic in trends) else 1.0

        p10 = card.p10_views * trend_mult
        p25 = card.p25_views * trend_mult
        p50 = card.p50_views * trend_mult
        p90 = card.p90_views * trend_mult

        hard_flags = [f for f in creator_flags if f.severity == "hard_rule"]
        unusual_flags = [f for f in creator_flags if f.severity == "unusual_numbers"]

        if hard_flags:
            action: ArbitrationAction = "excluded_hard_rule"
            max_posts = 0
            discount = 1.0
            reason = f"Excluded by hard rule: {hard_flags[0].message}"
            is_policy = False
        elif unusual_flags:
            if exclude_unusual:
                action = "excluded_unusual"
                max_posts = 0
                discount = 1.0
                reason = f"Held out from primary plan (worth checking): {unusual_flags[0].message}"
                is_policy = True
            else:
                action = "discounted_unusual"
                max_posts = UNUSUAL_MAX_POSTS
                discount = UNUSUAL_DISCOUNT_MULTIPLIER
                reason = (
                    f"Policy choice: ×{UNUSUAL_DISCOUNT_MULTIPLIER:.2f} discount & max "
                    f"{UNUSUAL_MAX_POSTS} post ({unusual_flags[0].message})"
                )
                is_policy = True
        elif card.n_hist < LIMITED_HISTORY_MIN:
            action = "excluded_insufficient_history"
            max_posts = 0
            discount = 1.0
            reason = (
                f"Policy choice: excluded (only {card.n_hist} prior posts; "
                f"minimum {LIMITED_HISTORY_MIN})."
            )
            is_policy = True
        elif card.n_hist <= LIMITED_HISTORY_MAX:
            action = "limited_history"
            max_posts = LIMITED_HISTORY_MAX_POSTS
            discount = 1.0
            p10 *= LIMITED_HISTORY_P10_MULT
            p90 *= LIMITED_HISTORY_P90_MULT
            reason = (
                f"Policy choice: limited history ({card.n_hist} posts) -> "
                f"max {LIMITED_HISTORY_MAX_POSTS} post & widened uncertainty range."
            )
            is_policy = True
        else:
            action = "ok"
            max_posts = max_posts_default
            discount = 1.0
            reason = "No audit flags; full forecast applied."
            is_policy = False

        cand = OptimiseCandidate(
            code=code,
            price_inr=price,
            p50_views=p50,
            p25_views=p25,
            like_rate=card.like_rate,
            p10_views=p10,
            p90_views=p90,
            max_posts=max_posts,
            discount_multiplier=discount,
        )
        decisions[code] = ArbitratedCreator(
            candidate=cand,
            action=action,
            reason=reason,
            policy_choice=is_policy,
            flags=creator_flags,
            trend_factor=trend_mult,
        )

    return decisions


def run_arbitrated_plan(
    intel_cards: Iterable[IntelCard],
    prices_by_code: dict[str, int],
    budget_inr: int,
    goal: GoalMode = "reach",
    cap: float = DEFAULT_MAX_SHARE,
    forced_in: Iterable[str] = (),
    forced_out: Iterable[str] = (),
    flags_by_code: dict[str, list[AuditFlag]] | None = None,
    trend_by_topic: dict[str, TopicTrendForecast] | None = None,
    topic_by_code: dict[str, str] | None = None,
    max_posts_default: int = DEFAULT_MAX_POSTS,
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
    exclude_unusual: bool = False,
) -> ArbitratedPlanResult:
    """Solve both raw (no auditor limits) and arbitrated plans and report price of caution."""
    cards = list(intel_cards)
    raw_cands = [
        OptimiseCandidate(
            code=card.creator_code,
            price_inr=int(prices_by_code[card.creator_code]),
            p50_views=card.p50_views,
            p25_views=card.p25_views,
            like_rate=card.like_rate,
            p10_views=card.p10_views,
            p90_views=card.p90_views,
            max_posts=max_posts_default,
            discount_multiplier=1.0,
        )
        for card in cards
    ]
    raw_plan = optimise_plan(
        raw_cands,
        budget_inr=budget_inr,
        goal=goal,
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
        second_post_multiplier=second_post_multiplier,
    )

    decisions = arbitrate_candidates(
        intel_cards=cards,
        prices_by_code=prices_by_code,
        flags_by_code=flags_by_code,
        trend_by_topic=trend_by_topic,
        topic_by_code=topic_by_code,
        max_posts_default=max_posts_default,
        exclude_unusual=exclude_unusual,
    )
    arb_cands = [d.candidate for d in decisions.values()]
    arb_plan = optimise_plan(
        arb_cands,
        budget_inr=budget_inr,
        goal=goal,
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
        second_post_multiplier=second_post_multiplier,
    )

    # Clean-first fallback: only allow discounted flagged creators if clean pool is infeasible.
    if exclude_unusual and isinstance(arb_plan, InfeasiblePlan):
        decisions = arbitrate_candidates(
            intel_cards=cards,
            prices_by_code=prices_by_code,
            flags_by_code=flags_by_code,
            trend_by_topic=trend_by_topic,
            topic_by_code=topic_by_code,
            max_posts_default=max_posts_default,
            exclude_unusual=False,
        )
        arb_cands = [d.candidate for d in decisions.values()]
        arb_plan = optimise_plan(
            arb_cands,
            budget_inr=budget_inr,
            goal=goal,
            cap=cap,
            forced_in=forced_in,
            forced_out=forced_out,
            second_post_multiplier=second_post_multiplier,
        )

    caution_cost: float | None = None
    if isinstance(raw_plan, OptimisedPlan) and isinstance(arb_plan, OptimisedPlan):
        caution_cost = price_of_caution(raw_plan, arb_plan)

    return ArbitratedPlanResult(
        raw_plan=raw_plan,
        arbitrated_plan=arb_plan,
        price_of_caution_value=caution_cost,
        decisions=decisions,
    )
