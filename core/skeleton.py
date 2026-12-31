"""Minimal Phase 1 walking-skeleton planner (no LLM, no trained model, no PuLP yet)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from core.fixtures import TEXTBOOK_CREATORS, FixtureCreator

DEFAULT_BUDGET_INR = 1_000_000
MAX_SHARE_PER_CREATOR = 0.40
MAX_POSTS_PER_CREATOR = 2
SECOND_POST_MULTIPLIER = 0.80
SKELETON_MODEL_VERSION = "fixture-recent-median-v0.1"

_LAKH_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|l\b)",
    re.IGNORECASE,
)
_CRORE_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:crores?|cr\b)",
    re.IGNORECASE,
)
_THOUSAND_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*k\b",
    re.IGNORECASE,
)
_PLAIN_RUPEE_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_LARGE_COMMA_NUMBER_PATTERN = re.compile(r"\b(\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)\b")


@dataclass(frozen=True)
class ParsedBudget:
    """Budget extracted from a user sentence via deterministic keyword rules."""

    budget_inr: int
    assumed: bool
    matched_text: str | None


@dataclass(frozen=True)
class PlanLine:
    """One creator allocation in the Phase 1 skeleton plan."""

    creator_code: str
    posts: int
    unit_price_inr: int
    spend_inr: int
    recent_median_views: int
    expected_views: int
    followers: int
    engagement_rate: float
    price_label: str
    views_label: str


@dataclass(frozen=True)
class SkeletonPlan:
    """Deterministic greedy recent-median plan for Phase 1."""

    budget_inr: int
    budget_assumed: bool
    matched_budget_text: str | None
    total_spend_inr: int
    remaining_budget_inr: int
    total_expected_views: int
    total_posts: int
    max_share_per_creator: float
    max_posts_per_creator: int
    second_post_multiplier: float
    model_version: str
    is_test_fixture: bool
    items: tuple[PlanLine, ...]
    skipped_creators: tuple[dict[str, Any], ...]


def parse_budget_inr(sentence: str) -> ParsedBudget:
    """Parse an INR budget from free text using keyword rules.

    Falls back to ₹10,00,000 and marks ``assumed=True`` when no budget phrase is found.
    """
    text = sentence.strip()
    if not text:
        return ParsedBudget(budget_inr=DEFAULT_BUDGET_INR, assumed=True, matched_text=None)

    for pattern, multiplier in (
        (_CRORE_PATTERN, 10_000_000),
        (_LAKH_PATTERN, 100_000),
        (_THOUSAND_PATTERN, 1_000),
    ):
        match = pattern.search(text)
        if match:
            value = int(round(float(match.group(1)) * multiplier))
            if value > 0:
                return ParsedBudget(
                    budget_inr=value,
                    assumed=False,
                    matched_text=match.group(0).strip(),
                )

    match = _PLAIN_RUPEE_PATTERN.search(text)
    if match:
        value = int(round(float(match.group(1).replace(",", ""))))
        if value > 0:
            return ParsedBudget(
                budget_inr=value,
                assumed=False,
                matched_text=match.group(0).strip(),
            )

    match = _LARGE_COMMA_NUMBER_PATTERN.search(text)
    if match:
        value = int(match.group(1).replace(",", ""))
        if value > 0:
            return ParsedBudget(
                budget_inr=value,
                assumed=False,
                matched_text=match.group(0).strip(),
            )

    return ParsedBudget(budget_inr=DEFAULT_BUDGET_INR, assumed=True, matched_text=None)


def build_skeleton_plan(
    sentence: str,
    creators: tuple[FixtureCreator, ...] = TEXTBOOK_CREATORS,
    max_share_per_creator: float = MAX_SHARE_PER_CREATOR,
    max_posts_per_creator: int = MAX_POSTS_PER_CREATOR,
    second_post_multiplier: float = SECOND_POST_MULTIPLIER,
) -> SkeletonPlan:
    """Build a greedy recent-median plan respecting budget and creator spend cap."""
    parsed = parse_budget_inr(sentence)
    budget = parsed.budget_inr
    creator_cap = budget * max_share_per_creator

    # Build candidate post slots ranked by marginal recent-median views per rupee.
    slots: list[tuple[float, str, int, int, int]] = []
    for creator in creators:
        for post_num in range(1, max_posts_per_creator + 1):
            factor = 1.0 if post_num == 1 else second_post_multiplier
            marginal_views = int(round(creator.recent_median_views * factor))
            efficiency = marginal_views / creator.price_inr
            slots.append((efficiency, creator.code, post_num, creator.price_inr, marginal_views))

    # Deterministic tie-break: higher efficiency, then lower creator code, then earlier post.
    slots.sort(key=lambda item: (-item[0], item[1], item[2]))

    selected_posts: dict[str, int] = {c.code: 0 for c in creators}
    selected_views: dict[str, int] = {c.code: 0 for c in creators}
    creator_by_code = {c.code: c for c in creators}
    spend_left = budget

    # Greedily add post slots, ensuring post 2 is never selected before post 1.
    for _eff, code, post_num, price, marginal_views in slots:
        if selected_posts[code] != post_num - 1:
            continue
        if price > spend_left:
            continue
        if (selected_posts[code] + 1) * price > creator_cap:
            continue
        selected_posts[code] += 1
        selected_views[code] += marginal_views
        spend_left -= price

    items: list[PlanLine] = []
    skipped: list[dict[str, Any]] = []
    for creator in creators:
        posts = selected_posts[creator.code]
        if posts > 0:
            items.append(
                PlanLine(
                    creator_code=creator.code,
                    posts=posts,
                    unit_price_inr=creator.price_inr,
                    spend_inr=posts * creator.price_inr,
                    recent_median_views=creator.recent_median_views,
                    expected_views=selected_views[creator.code],
                    followers=creator.followers,
                    engagement_rate=creator.engagement_rate,
                    price_label=creator.price_label,
                    views_label=creator.views_label,
                )
            )
        else:
            if creator.price_inr > budget:
                reason = "Unit price exceeds total budget"
            elif creator.price_inr > creator_cap:
                reason = f"Exceeds {int(max_share_per_creator * 100)}% creator spend cap"
            else:
                reason = "Lower marginal views per rupee than selected creators"
            skipped.append(
                {
                    "creator_code": creator.code,
                    "unit_price_inr": creator.price_inr,
                    "recent_median_views": creator.recent_median_views,
                    "reason": reason,
                    "price_label": creator_by_code[creator.code].price_label,
                }
            )

    total_spend = sum(line.spend_inr for line in items)
    total_views = sum(line.expected_views for line in items)
    total_posts = sum(line.posts for line in items)

    return SkeletonPlan(
        budget_inr=budget,
        budget_assumed=parsed.assumed,
        matched_budget_text=parsed.matched_text,
        total_spend_inr=total_spend,
        remaining_budget_inr=budget - total_spend,
        total_expected_views=total_views,
        total_posts=total_posts,
        max_share_per_creator=max_share_per_creator,
        max_posts_per_creator=max_posts_per_creator,
        second_post_multiplier=second_post_multiplier,
        model_version=SKELETON_MODEL_VERSION,
        is_test_fixture=all(c.is_test_fixture for c in creators),
        items=tuple(items),
        skipped_creators=tuple(skipped),
    )


def compute_approval_record(
    brief: dict[str, Any],
    plan: dict[str, Any],
    model_version: str = SKELETON_MODEL_VERSION,
    approved_at: datetime | None = None,
) -> dict[str, Any]:
    """Build a deterministic SHA-256 approval record without server-side storage."""
    canonical = json.dumps(
        {"brief": brief, "plan": plan, "model_version": model_version},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    timestamp = (approved_at or datetime.now(UTC)).isoformat()
    return {
        "approval_id": f"APR-{digest[:12].upper()}",
        "plan_hash": digest,
        "model_version": model_version,
        "approved_at": timestamp,
        "is_test_fixture": bool(plan.get("is_test_fixture", True)),
        "storage_note": (
            "Stateless API: store this approval record in the browser or download the JSON file."
        ),
        "brief": brief,
        "plan": plan,
    }
