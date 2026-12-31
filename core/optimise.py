"""PuLP/CBC binary integer optimiser, why-not re-solve, and price of caution (Phase 5)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

import pulp

from core.ledger import format_inr

GoalMode = Literal["reach", "safer", "engagement"]

DEFAULT_MAX_SHARE = 0.40
DEFAULT_MAX_POSTS = 2
SECOND_POST_MULTIPLIER = 0.80


@dataclass(frozen=True)
class OptimiseCandidate:
    """Minimal numeric input needed to optimise a creator allocation."""

    code: str
    price_inr: int
    p50_views: float
    p25_views: float
    like_rate: float = 0.0
    p10_views: float | None = None
    p90_views: float | None = None
    max_posts: int = DEFAULT_MAX_POSTS
    discount_multiplier: float = 1.0


@dataclass(frozen=True)
class OptimisedPlan:
    """Optimal discrete plan returned by the CBC solver."""

    allocation: dict[str, int]
    total_spend_inr: int
    remaining_budget_inr: int
    objective_value: float
    total_posts: int
    goal: GoalMode
    budget_inr: int
    cap: float
    forced_in: tuple[str, ...]
    forced_out: tuple[str, ...]
    status: str = "Optimal"


@dataclass(frozen=True)
class InfeasiblePlan:
    """Structured explanation returned when constraints admit no valid plan."""

    reason: str
    conflicting_rule: str
    suggestion: str


@dataclass(frozen=True)
class WhyNotResult:
    """Cost and diff of forcing a creator into the plan and re-solving."""

    creator_code: str
    base_plan: OptimisedPlan
    forced_plan: OptimisedPlan | InfeasiblePlan
    value_lost: float | None
    spend_delta_inr: int | None
    allocation_diff: dict[str, dict[str, int]] | None


def _unit_value(candidate: OptimiseCandidate, goal: GoalMode) -> float:
    if goal == "safer":
        base = float(candidate.p25_views)
    elif goal == "engagement":
        base = float(candidate.p50_views) * max(0.0, float(candidate.like_rate))
    else:
        base = float(candidate.p50_views)
    return base * float(candidate.discount_multiplier)


def solve_raw(
    creators: Iterable[str],
    value: dict[str, float],
    price: dict[str, int],
    budget: int,
    forced_in: Iterable[str] = (),
    forced_out: Iterable[str] = (),
    cap: float = DEFAULT_MAX_SHARE,
    max_posts_by_creator: dict[str, int] | None = None,
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
) -> dict[str, int] | None:
    """Solve the creator post-allocation MILP using PuLP/CBC; return None if infeasible."""
    creator_list = sorted(set(creators))
    forced_in_set = set(forced_in)
    forced_out_set = set(forced_out)
    if forced_in_set & forced_out_set:
        return None
    if budget < 0:
        return None

    posts_map = {
        c: max(0, min(2, int((max_posts_by_creator or {}).get(c, DEFAULT_MAX_POSTS))))
        for c in creator_list
    }
    prob = pulp.LpProblem("northstar_plan", pulp.LpMaximize)
    x = pulp.LpVariable.dicts(
        "x",
        [(c, k) for c in creator_list for k in (1, 2)],
        cat="Binary",
    )

    prob += pulp.lpSum(
        value[c] * (1.0 if k == 1 else second_post_multiplier) * x[c, k] for c, k in x
    )
    prob += pulp.lpSum(price[c] * x[c, k] for c, k in x) <= budget

    for c in creator_list:
        prob += x[c, 2] <= x[c, 1]
        if posts_map[c] < 2:
            prob += x[c, 2] == 0
        if posts_map[c] < 1:
            prob += x[c, 1] == 0

        if c in forced_in_set:
            prob += x[c, 1] == 1
        else:
            prob += price[c] * (x[c, 1] + x[c, 2]) <= cap * budget

        if c in forced_out_set:
            prob += x[c, 1] == 0

    status = prob.solve(pulp.PULP_CBC_CMD(msg=False))
    if pulp.LpStatus[status] != "Optimal":
        return None

    allocation: dict[str, int] = {}
    for c in creator_list:
        count = int(round((x[c, 1].value() or 0.0) + (x[c, 2].value() or 0.0)))
        if count > 0:
            allocation[c] = count
    return allocation


def explain_infeasibility(
    candidates: dict[str, OptimiseCandidate],
    budget_inr: int,
    forced_in: Iterable[str],
    forced_out: Iterable[str],
    cap: float,
) -> InfeasiblePlan:
    """Return a clear, rule-specific explanation when the MILP has no feasible plan."""
    forced_in_set = set(forced_in)
    forced_out_set = set(forced_out)

    overlap = sorted(forced_in_set & forced_out_set)
    if overlap:
        codes = ", ".join(overlap)
        return InfeasiblePlan(
            reason=f"{codes} cannot be both forced in and excluded.",
            conflicting_rule="forced_in vs forced_out",
            suggestion=f"Remove {codes} from either forced_in or forced_out.",
        )

    missing = sorted(c for c in forced_in_set if c not in candidates)
    if missing:
        codes = ", ".join(missing)
        return InfeasiblePlan(
            reason=f"Forced creator(s) not available in candidate pool: {codes}.",
            conflicting_rule="candidate_pool",
            suggestion=f"Remove {codes} from forced_in or widen eligibility filters.",
        )

    blocked = sorted(c for c in forced_in_set if candidates[c].max_posts < 1)
    if blocked:
        codes = ", ".join(blocked)
        return InfeasiblePlan(
            reason=f"Forced creator(s) are blocked by policy/hard rules: {codes}.",
            conflicting_rule="max_posts_policy",
            suggestion=f"Remove {codes} from forced_in or override the policy rule.",
        )

    forced_cost = sum(candidates[c].price_inr for c in forced_in_set)
    if forced_cost > budget_inr:
        shortfall = forced_cost - budget_inr
        codes = ", ".join(sorted(forced_in_set))
        return InfeasiblePlan(
            reason=(
                f"Forced creator(s) ({codes}) cost {format_inr(forced_cost)}, exceeding the "
                f"{format_inr(budget_inr)} budget by {format_inr(shortfall)}."
            ),
            conflicting_rule="budget_limit",
            suggestion=(
                f"Raise budget to at least {format_inr(forced_cost)} or remove a forced creator."
            ),
        )

    return InfeasiblePlan(
        reason=(
            f"No combination satisfies budget {format_inr(budget_inr)} with a "
            f"{int(cap * 100)}% creator cap and current exclusions."
        ),
        conflicting_rule="creator_cap_or_budget",
        suggestion="Raise the budget, relax the creator cap, or remove exclusions.",
    )


def optimise_plan(
    candidates: Iterable[OptimiseCandidate],
    budget_inr: int,
    goal: GoalMode = "reach",
    cap: float = DEFAULT_MAX_SHARE,
    forced_in: Iterable[str] = (),
    forced_out: Iterable[str] = (),
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
) -> OptimisedPlan | InfeasiblePlan:
    """Solve for the best campaign allocation under written rules."""
    cand_map = {c.code: c for c in candidates}
    forced_in_tuple = tuple(sorted(set(forced_in)))
    forced_out_tuple = tuple(sorted(set(forced_out)))

    values = {code: _unit_value(cand, goal) for code, cand in cand_map.items()}
    prices = {code: int(cand.price_inr) for code, cand in cand_map.items()}
    max_posts = {code: int(cand.max_posts) for code, cand in cand_map.items()}

    allocation = solve_raw(
        creators=cand_map.keys(),
        value=values,
        price=prices,
        budget=budget_inr,
        forced_in=forced_in_tuple,
        forced_out=forced_out_tuple,
        cap=cap,
        max_posts_by_creator=max_posts,
        second_post_multiplier=second_post_multiplier,
    )
    if allocation is None:
        return explain_infeasibility(cand_map, budget_inr, forced_in_tuple, forced_out_tuple, cap)

    total_spend = sum(prices[c] * n for c, n in allocation.items())
    objective = sum(
        values[c] * (1.0 + (second_post_multiplier if n == 2 else 0.0))
        for c, n in allocation.items()
    )
    return OptimisedPlan(
        allocation=allocation,
        total_spend_inr=total_spend,
        remaining_budget_inr=budget_inr - total_spend,
        objective_value=objective,
        total_posts=sum(allocation.values()),
        goal=goal,
        budget_inr=budget_inr,
        cap=cap,
        forced_in=forced_in_tuple,
        forced_out=forced_out_tuple,
    )


def why_not(
    candidates: Iterable[OptimiseCandidate],
    creator_code: str,
    budget_inr: int,
    goal: GoalMode = "reach",
    cap: float = DEFAULT_MAX_SHARE,
    forced_in: Iterable[str] = (),
    forced_out: Iterable[str] = (),
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
) -> WhyNotResult:
    """Force `creator_code` into the plan and re-solve to measure exact value lost."""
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
        raise ValueError(f"Base plan is infeasible: {base.reason}")

    next_forced_in = tuple(sorted(set(forced_in) | {creator_code}))
    next_forced_out = tuple(sorted(set(forced_out) - {creator_code}))
    forced = optimise_plan(
        cand_list,
        budget_inr=budget_inr,
        goal=goal,
        cap=cap,
        forced_in=next_forced_in,
        forced_out=next_forced_out,
        second_post_multiplier=second_post_multiplier,
    )
    if isinstance(forced, InfeasiblePlan):
        return WhyNotResult(
            creator_code=creator_code,
            base_plan=base,
            forced_plan=forced,
            value_lost=None,
            spend_delta_inr=None,
            allocation_diff=None,
        )

    all_codes = sorted(set(base.allocation) | set(forced.allocation))
    diff = {
        c: {"before": base.allocation.get(c, 0), "after": forced.allocation.get(c, 0)}
        for c in all_codes
        if base.allocation.get(c, 0) != forced.allocation.get(c, 0)
    }
    return WhyNotResult(
        creator_code=creator_code,
        base_plan=base,
        forced_plan=forced,
        value_lost=base.objective_value - forced.objective_value,
        spend_delta_inr=forced.total_spend_inr - base.total_spend_inr,
        allocation_diff=diff,
    )


def price_of_caution(
    relaxed_plan: OptimisedPlan,
    cautious_plan: OptimisedPlan,
) -> float:
    """Measure the exact goal-metric difference between relaxed and rule-constrained solves."""
    return relaxed_plan.objective_value - cautious_plan.objective_value
