"""Unified campaign planning service powering the Northstar co-pilot API.

Combines:
- Balanced, strictly pre-2019-04-01 YouNiverse candidate pool (large + mid-tier + rising)
  or the 7-creator textbook fixture when `USE_FIXTURE=1` / artifacts are absent
- Simulated pricing (`SIMULATED`) + manager quote overrides (`MANAGER`)
- Influencer Intel, Campaign Auditor ("worth checking"), and Arbitration policy
- PuLP/CBC optimisation, why-not re-solve, and price of caution
- Correlated Monte Carlo plan range ("8 times in 10")
- Plain-English multi-aspect reasoning, closest 3 alternatives, and direct custom Q&A
- Auditable Ledger + strict number firewall
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from agents.arbitrate import run_arbitrated_plan
from agents.auditor import AuditTarget, audit_creators
from agents.intel import IntelCard, build_intel_card
from core.fixtures import TEXTBOOK_CREATORS, TEXTBOOK_FIXTURE_VERSION
from core.ledger import Ledger, format_inr, format_views_compact, validate_and_render
from core.optimise import GoalMode, InfeasiblePlan, OptimisedPlan, optimise_plan, why_not
from core.prices import PricedQuote, PriceModel, calibrate_price_coefficients, simulate_prices
from core.reasoning import (
    CreatorProfile,
    answer_custom_question,
    build_creator_reasoning,
    build_skipped_human_reason,
    classify_tier,
    confidence_label,
    is_rising_standout,
    pick_closest_alternatives,
    pretty_format,
    pretty_topic,
)
from core.simulate import PostForecast, simulate_plan_range

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ARTIFACTS_DIR = ROOT_DIR / "artifacts"
ASK_LOSS_THRESHOLD = 0.05  # Policy threshold from docs/IMPLEMENTATION_PLAN.md p. 16.
MODEL_VERSION_FIXTURE = "fixture-pulp-v0.7"
REFERENCE_BUDGET_INR = 1_000_000
LIVE_POOL_SIZE = 180
ORGANIC_DISCLAIMER = "These are organic uploads, not sponsored posts."
REAL_DATA_NOTICE = (
    "YouNiverse real creators (CC BY 4.0, data ends 2019). Forecasts from LightGBM "
    "quantile models. All prices are SIMULATED."
)
FIXTURE_NOTICE = (
    "TEST FIXTURE DATA: Figures come from the 7-creator teaching example in Chapter 15 "
    "of the textbook. Prices are SIMULATED."
)

DEFAULT_BRAND_SAFETY = (
    "skin lightening",
    "skin-lightening",
    "whitening cream",
    "bleach",
    "miracle cure",
    "political",
    "election",
)

_FIXTURE_TOPICS: dict[str, tuple[str, str]] = {
    "C-01": ("beauty", "tutorial"),
    "C-02": ("skincare", "review"),
    "C-03": ("skincare", "tutorial"),
    "C-04": ("college_life", "review"),
    "C-05": ("college_life", "tutorial"),
    "C-06": ("beauty", "unboxing"),
    "C-07": ("outdoor", "other"),
}


def _load_fixture_pool(
    brief: dict[str, Any],
) -> tuple[
    list[IntelCard],
    dict[str, int],
    dict[str, str],
    dict[str, int],
    dict[str, CreatorProfile],
    list[AuditTarget],
]:
    """Build IntelCard list, quotes, profiles, and audit targets from textbook fixture."""
    overrides = {str(k).upper(): int(v) for k, v in (brief.get("price_overrides") or {}).items()}
    cards: list[IntelCard] = []
    prices: dict[str, int] = {}
    price_labels: dict[str, str] = {}
    followers: dict[str, int] = {}
    profiles: dict[str, CreatorProfile] = {}
    targets: list[AuditTarget] = []

    for creator in TEXTBOOK_CREATORS:
        med = float(creator.recent_median_views)
        topic_raw, fmt_raw = _FIXTURE_TOPICS.get(creator.code, ("skincare", "other"))
        tier = (
            "Large"
            if creator.followers >= 700_000
            else "Mid-tier"
            if creator.followers >= 120_000
            else "Rising"
        )
        cards.append(
            build_intel_card(
                creator_code=creator.code,
                p10_views=med * 0.70,
                p25_views=med * 0.85,
                p50_views=med,
                p90_views=med * 1.40,
                like_rate=creator.engagement_rate,
                n_hist=20,
                top_factors_raw=[
                    {"feature": "log_usual", "contribution": 0.22},
                    {"feature": "momentum", "contribution": 0.08},
                ],
            )
        )
        if creator.code in overrides:
            prices[creator.code] = overrides[creator.code]
            price_labels[creator.code] = "MANAGER"
        else:
            prices[creator.code] = creator.price_inr
            price_labels[creator.code] = "SIMULATED"
        followers[creator.code] = creator.followers
        profiles[creator.code] = CreatorProfile(
            code=creator.code,
            topic_raw=topic_raw,
            format_raw=fmt_raw,
            tier=tier,
            last_upload_date="2019-03-31",
            subs=creator.followers,
            usual_views=med,
            growth_4w=0.02,
            momentum=1.0,
            spread=0.30,
            posts_30d=4,
            n_hist=20,
            like_rate=creator.engagement_rate,
        )
        targets.append(
            AuditTarget(
                code=creator.code,
                growth_4w=0.02,
                views_per_sub=med / max(1, creator.followers),
                like_rate=creator.engagement_rate,
                momentum=1.0,
                n_hist=20,
                text_blob="",
            )
        )

    return cards, prices, price_labels, followers, profiles, targets


@lru_cache(maxsize=1)
def _cached_candidates_df(path_str: str) -> pd.DataFrame:
    return pd.read_parquet(path_str)


@lru_cache(maxsize=1)
def _cached_actuals_df(path_str: str) -> pd.DataFrame:
    return pd.read_parquet(path_str)


def _use_fixture_forced() -> bool:
    return os.getenv("USE_FIXTURE", "0").strip().lower() in {"1", "true", "yes"}


def _artifact_status(artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR) -> tuple[bool, str]:
    """Return `(has_real_artifacts, version_label)`."""
    if _use_fixture_forced():
        return False, TEXTBOOK_FIXTURE_VERSION
    candidates = artifacts_dir / "candidates.parquet"
    eval_report = artifacts_dir / "eval_report.json"
    if candidates.is_file() and eval_report.is_file():
        try:
            meta = json.loads(eval_report.read_text(encoding="utf-8"))
            lgb_ver = str(meta.get("lightgbm_version", "unknown"))
            return True, f"youniverse-lgb-{lgb_ver}"
        except (OSError, json.JSONDecodeError):
            pass
    return False, TEXTBOOK_FIXTURE_VERSION


def _pick_by_topic_balance(
    df: pd.DataFrame,
    topics: list[str],
    limit: int,
    sort_cols: list[str],
    ascending: list[bool],
) -> pd.DataFrame:
    """Pick up to `limit` rows balanced across requested topics (so skincare isn't drowned out)."""
    if len(df) <= limit or not topics:
        return df.sort_values(sort_cols, ascending=ascending).head(limit)

    buckets: list[pd.DataFrame] = []
    for topic in topics:
        sub = df.loc[df["topic"] == topic].sort_values(sort_cols, ascending=ascending)
        if len(sub) > 0:
            buckets.append(sub)
    if len(buckets) <= 1:
        return df.sort_values(sort_cols, ascending=ascending).head(limit)

    picked_indices: list[Any] = []
    seen: set[str] = set()
    max_len = max(len(b) for b in buckets)
    for idx in range(max_len):
        for bucket in buckets:
            if len(picked_indices) >= limit:
                break
            if idx < len(bucket):
                row = bucket.iloc[idx]
                code = str(row["code"])
                if code not in seen:
                    seen.add(code)
                    picked_indices.append(bucket.index[idx])
        if len(picked_indices) >= limit:
            break
    return df.loc[picked_indices]


@lru_cache(maxsize=6)
def _reference_price_table(candidates_path: str, price_model: PriceModel) -> dict[str, PricedQuote]:
    """Build ONE immutable simulated price table across all valid creators.

    Coefficients (a, b) are calibrated ONCE at ₹10L on active sponsorable creators
    (`usual_views >= 25k`, `posts_30d >= 1`) so every creator keeps the exact same
    `SIMULATED` fee regardless of the manager's budget, topic, or pool subset.
    """
    df = _cached_candidates_df(candidates_path)
    valid = df.dropna(subset=["subs", "usual_views", "p50_views", "p25_views"])
    valid = valid.loc[
        (valid["subs"] > 0) & (valid["usual_views"] > 0) & (valid["n_hist"] >= 5)
    ].sort_values("code")

    bench = valid.loc[(valid["posts_30d"].fillna(0) >= 1) & (valid["usual_views"] >= 25_000)]
    if len(bench) < 50:
        bench = valid
    bench_subs = {str(r.code): float(r.subs) for r in bench.itertuples(index=False)}
    bench_usual = {str(r.code): float(r.usual_views) for r in bench.itertuples(index=False)}
    fixed_coeffs = calibrate_price_coefficients(
        subs=bench_subs,
        usual_views=bench_usual,
        budget_inr=REFERENCE_BUDGET_INR,
        target_posts=7.5,
    )

    all_subs = {str(r.code): float(r.subs) for r in valid.itertuples(index=False)}
    all_usual = {str(r.code): float(r.usual_views) for r in valid.itertuples(index=False)}
    return simulate_prices(
        subs=all_subs,
        usual_views=all_usual,
        model=price_model,
        budget_inr=REFERENCE_BUDGET_INR,
        target_posts=7.5,
        seed=42,
        fixed_coefficients=fixed_coeffs,
    )


def _select_balanced_pool(
    valid: pd.DataFrame,
    requested_topics: list[str] | None = None,
    target_size: int = LIVE_POOL_SIZE,
) -> pd.DataFrame:
    """Build a brand-first active niche pool where all creator sizes compete fairly.

    Prefers active creators (`posts_30d >= 1`), gives full room to the highest-reach
    creators in every requested topic, AND includes high-efficiency rising creators
    so genuine hidden gems can win strictly on expected reach per rupee (no forced quota).
    """
    active = valid.loc[valid["posts_30d"].fillna(0) >= 1].copy()
    work = active if len(active) >= min(target_size, len(valid)) else valid.copy()
    if len(work) <= target_size:
        return work.sort_values("code").reset_index(drop=True)

    topics = requested_topics or sorted(work["topic"].dropna().astype(str).unique().tolist())
    # 75% highest expected reach (brand-first) + 25% top reach-efficiency (rising gems compete).
    reach_quota = int(round(target_size * 0.75))
    reach_pick = _pick_by_topic_balance(
        work, topics, reach_quota, ["p50_views", "code"], [False, True]
    )
    rest = work.loc[~work["code"].isin(set(reach_pick["code"]))].copy()
    rest["_eff"] = rest["p50_views"] / (rest["subs"].clip(lower=1.0) ** 0.8)
    eff_pick = _pick_by_topic_balance(
        rest,
        topics,
        target_size - len(reach_pick),
        ["_eff", "p50_views", "code"],
        [False, False, True],
    )
    combined = pd.concat([reach_pick, eff_pick], ignore_index=True).drop_duplicates(subset=["code"])
    return (
        combined.drop(columns=[c for c in ("_eff",) if c in combined.columns])
        .sort_values("code")
        .reset_index(drop=True)
    )


def _load_real_pool(
    brief: dict[str, Any],
) -> tuple[
    list[IntelCard],
    dict[str, int],
    dict[str, str],
    dict[str, int],
    dict[str, CreatorProfile],
    list[AuditTarget],
]:
    """Load a balanced pre-2019-04-01 candidate pool from artifacts/candidates.parquet."""
    df = _cached_candidates_df(str(DEFAULT_ARTIFACTS_DIR / "candidates.parquet"))
    valid = df.dropna(subset=["subs", "usual_views", "p50_views", "p25_views"]).copy()
    valid = valid.loc[
        (valid["subs"] > 0) & (valid["usual_views"] > 0) & (valid["n_hist"] >= 5)
    ].copy()

    requested_topics = [str(t) for t in (brief.get("topics") or [])]
    topic_matched = (
        valid.loc[valid["topic"].isin(requested_topics)].copy()
        if requested_topics
        else pd.DataFrame()
    )
    if len(topic_matched) < 12:
        topic_matched = valid.loc[
            valid["topic"].isin(["skincare", "beauty", "college_life", "outdoor"])
        ].copy()
    if len(topic_matched) == 0:
        topic_matched = valid

    q35 = float(topic_matched["subs"].quantile(0.35))
    q75 = float(topic_matched["subs"].quantile(0.75))
    pool = _select_balanced_pool(
        topic_matched,
        requested_topics=requested_topics,
        target_size=LIVE_POOL_SIZE,
    )
    pool["like_rate"] = pool["like_rate"].fillna(0.03).clip(lower=0.0)

    cards: list[IntelCard] = []
    subs_map: dict[str, float] = {}
    usual_map: dict[str, float] = {}
    followers: dict[str, int] = {}
    profiles: dict[str, CreatorProfile] = {}
    audit_targets: list[AuditTarget] = []

    for _, row in pool.iterrows():
        code = str(row["code"])
        s_val = float(row["subs"])
        u_val = float(row["usual_views"])
        g_val = float(row["growth_4w"]) if np.isfinite(row["growth_4w"]) else None
        m_val = float(row["momentum"]) if np.isfinite(row["momentum"]) else None
        sp_val = float(row["spread"]) if np.isfinite(row["spread"]) else None
        p30_val = int(round(float(row["posts_30d"]))) if np.isfinite(row["posts_30d"]) else None
        nh_val = int(round(float(row["n_hist"])))
        lr_val = float(row["like_rate"])

        cards.append(
            build_intel_card(
                creator_code=code,
                p10_views=float(row["p10_views"]),
                p25_views=float(row["p25_views"]),
                p50_views=float(row["p50_views"]),
                p90_views=float(row["p90_views"]),
                like_rate=lr_val,
                n_hist=nh_val,
                top_factors_raw=str(row["top_factors_json"]),
            )
        )
        subs_map[code] = s_val
        usual_map[code] = u_val
        followers[code] = int(round(s_val))
        profiles[code] = CreatorProfile(
            code=code,
            topic_raw=str(row["topic"]),
            format_raw=str(row["format"]),
            tier=classify_tier(s_val, q35, q75),
            last_upload_date=str(row["last_upload_date"]),
            subs=int(round(s_val)),
            usual_views=u_val,
            growth_4w=g_val,
            momentum=m_val,
            spread=sp_val,
            posts_30d=p30_val,
            n_hist=nh_val,
            like_rate=lr_val,
        )
        audit_targets.append(
            AuditTarget(
                code=code,
                growth_4w=g_val,
                views_per_sub=u_val / max(1.0, s_val),
                like_rate=lr_val,
                momentum=m_val,
                n_hist=nh_val,
                text_blob=f"{row['format']} {row['topic']}",
            )
        )

    price_model: PriceModel = str(brief.get("price_model", "mixed"))  # type: ignore[assignment]
    if price_model not in ("followers", "views", "mixed"):
        price_model = "mixed"
    overrides = {str(k).upper(): int(v) for k, v in (brief.get("price_overrides") or {}).items()}
    candidates_path = str(DEFAULT_ARTIFACTS_DIR / "candidates.parquet")
    ref_table = _reference_price_table(candidates_path, price_model)
    prices: dict[str, int] = {}
    labels: dict[str, str] = {}
    for code in subs_map:
        if code in overrides:
            prices[code] = int(overrides[code])
            labels[code] = "MANAGER"
        else:
            q = ref_table[code]
            prices[code] = q.price_inr
            labels[code] = q.price_label
    return cards, prices, labels, followers, profiles, audit_targets


def load_active_pool(
    brief: dict[str, Any],
) -> tuple[
    list[IntelCard],
    dict[str, int],
    dict[str, str],
    dict[str, int],
    list[AuditTarget],
    bool,
    str,
]:
    """Load active pool (real YouNiverse when available, else textbook fixture)."""
    has_real, version = _artifact_status()
    if has_real:
        cards, prices, labels, followers, _profiles, targets = _load_real_pool(brief)
        return cards, prices, labels, followers, targets, True, version
    cards, prices, labels, followers, _profiles, targets = _load_fixture_pool(brief)
    return cards, prices, labels, followers, targets, False, MODEL_VERSION_FIXTURE


def _load_active_pool_with_profiles(
    brief: dict[str, Any],
) -> tuple[
    list[IntelCard],
    dict[str, int],
    dict[str, str],
    dict[str, int],
    dict[str, CreatorProfile],
    list[AuditTarget],
    bool,
    str,
]:
    has_real, version = _artifact_status()
    if has_real:
        cards, prices, labels, followers, profiles, targets = _load_real_pool(brief)
        return cards, prices, labels, followers, profiles, targets, True, version
    cards, prices, labels, followers, profiles, targets = _load_fixture_pool(brief)
    return cards, prices, labels, followers, profiles, targets, False, MODEL_VERSION_FIXTURE


def load_artifact_status() -> dict[str, Any]:
    has_real, version = _artifact_status()
    return {
        "has_real_artifacts": has_real,
        "artifact_version": version,
        "is_test_fixture": not has_real,
    }


def _maybe_ask_goal_question(
    candidates: list,
    budget_inr: int,
    cap: float,
    forced_in: list[str],
    forced_out: list[str],
) -> dict[str, Any] | None:
    """Ask reach vs engagement ONLY if the wrong choice loses >= 5% of the goal metric."""
    reach_plan = optimise_plan(
        candidates,
        budget_inr=budget_inr,
        goal="reach",
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
    )
    eng_plan = optimise_plan(
        candidates,
        budget_inr=budget_inr,
        goal="engagement",
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
    )
    if isinstance(reach_plan, InfeasiblePlan) or isinstance(eng_plan, InfeasiblePlan):
        return None
    if reach_plan.allocation == eng_plan.allocation:
        return None

    cand_map = {c.code: c for c in candidates}

    def _score_alloc(alloc: dict[str, int], goal: GoalMode) -> float:
        total = 0.0
        for code, posts in alloc.items():
            c = cand_map[code]
            unit = c.p50_views if goal == "reach" else c.p50_views * c.like_rate
            total += unit * (1.0 + (0.80 if posts == 2 else 0.0))
        return total

    eng_with_reach_pick = _score_alloc(reach_plan.allocation, "engagement")
    eng_optimal = _score_alloc(eng_plan.allocation, "engagement")
    reach_with_eng_pick = _score_alloc(eng_plan.allocation, "reach")
    reach_optimal = _score_alloc(eng_plan.allocation, "reach")

    eng_loss = (eng_optimal - eng_with_reach_pick) / eng_optimal if eng_optimal > 0 else 0.0
    reach_loss = (reach_optimal - reach_with_eng_pick) / reach_optimal if reach_optimal > 0 else 0.0
    if max(eng_loss, reach_loss) < ASK_LOSS_THRESHOLD:
        return None

    return {
        "prompt": (
            "Quick question before you lock this in: do you care more about total views "
            "(reach) or audience response (engagement)? The two goals back different creators."
        ),
        "options": [
            {"value": "reach", "label": "Focus on reach (more views)"},
            {"value": "engagement", "label": "Focus on engagement (more likes)"},
        ],
        "engagement_loss_ratio": round(eng_loss, 4),
        "reach_loss_ratio": round(reach_loss, 4),
        "threshold_ratio": ASK_LOSS_THRESHOLD,
        "policy_note": "Shown only because picking the wrong goal loses at least 5%.",
    }


def _brief_understood_summary(brief: dict[str, Any], has_real: bool) -> str:
    product = str(brief.get("product", "campaign product")).capitalize()
    audience = str(brief.get("audience", "general audience"))
    budget_txt = format_inr(int(brief["budget_inr"]))
    goal_raw = str(brief.get("goal", "reach"))
    goal_txt = (
        "safer downside reach"
        if goal_raw == "safer"
        else "engagement (likes)"
        if goal_raw == "engagement"
        else "maximum reach (views)"
    )
    topics = [pretty_topic(str(t)) for t in (brief.get("topics") or [])]
    topics_txt = ", ".join(topics) if topics else "General lifestyle"
    avoid = brief.get("avoid") or []
    avoid_txt = f" · Avoiding: {', '.join(avoid)}" if avoid else ""
    src_note = (
        "using real YouNiverse creator history"
        if has_real
        else "using the 7-creator textbook test fixture"
    )
    return (
        f"{product} for {audience} · {budget_txt} budget · Goal: {goal_txt} · "
        f"Niches: {topics_txt}{avoid_txt} ({src_note})."
    )


def execute_campaign_plan(
    brief: dict[str, Any],
    why_not_code: str | None = None,
    custom_question: str | None = None,
) -> dict[str, Any]:
    """Run the full decision stack and return clean, human-readable plan, reasoning & ledger."""
    budget_inr = int(brief["budget_inr"])
    rules = brief.get("rules") or {}
    cap = float(rules.get("max_share_per_creator", 0.40))
    max_posts = int(rules.get("max_posts", 2))
    second_mult = float(rules.get("second_post_multiplier", 0.80))
    goal: GoalMode = str(brief.get("goal", "reach"))  # type: ignore[assignment]
    forced_in = [str(c).upper() for c in (brief.get("forced_in") or [])]
    forced_out = [str(c).upper() for c in (brief.get("forced_out") or [])]
    avoid_terms = [str(t) for t in (brief.get("avoid") or [])]

    (
        cards,
        prices,
        price_labels,
        followers,
        profiles,
        targets,
        has_real,
        model_version,
    ) = _load_active_pool_with_profiles(brief)

    flags_by_code = audit_creators(
        targets,
        brand_safety_keywords=DEFAULT_BRAND_SAFETY,
        avoid_terms=avoid_terms,
    )
    arb = run_arbitrated_plan(
        intel_cards=cards,
        prices_by_code=prices,
        budget_inr=budget_inr,
        goal=goal,
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
        flags_by_code=flags_by_code,
        max_posts_default=max_posts,
        second_post_multiplier=second_mult,
        exclude_unusual=has_real,
    )

    ledger = Ledger()
    b_id = ledger.add(
        "budget_inr",
        "Campaign budget",
        budget_inr,
        format_inr(budget_inr),
        "MANAGER",
        "Campaign brief",
    )

    flat_flags = [
        {
            "creator_code": flag.creator_code,
            "signal": flag.signal,
            "severity": flag.severity,
            "message": flag.message,
            "badge": flag.source_label,
        }
        for flags in flags_by_code.values()
        for flag in flags
    ]

    if isinstance(arb.arbitrated_plan, InfeasiblePlan):
        return {
            "brief": brief,
            "understood_summary": _brief_understood_summary(brief, has_real),
            "infeasible": {
                "reason": arb.arbitrated_plan.reason,
                "conflicting_rule": arb.arbitrated_plan.conflicting_rule,
                "suggestion": arb.arbitrated_plan.suggestion,
            },
            "plan": None,
            "range": None,
            "flags": flat_flags,
            "selected_flags": [],
            "pool_flagged_count": len({f["creator_code"] for f in flat_flags}),
            "ledger": ledger.to_dict(),
            "question": None,
            "price_of_caution": None,
            "explanation": arb.arbitrated_plan.reason,
            "chat_reply": arb.arbitrated_plan.reason,
            "firewall_ok": True,
            "used_fallback": True,
        }

    opt = arb.arbitrated_plan
    card_map = {c.creator_code: c for c in cards}

    items: list[dict[str, Any]] = []
    forecasts: list[PostForecast] = []
    for code in sorted(opt.allocation):
        posts = opt.allocation[code]
        card = card_map[code]
        prof = profiles[code]
        decision = arb.decisions[code]
        unit_price = prices[code]
        spend = unit_price * posts
        factor = 1.0 + (second_mult if posts >= 2 else 0.0)
        p10_v = decision.candidate.p10_views or card.p10_views
        p50_v = decision.candidate.p50_views
        p90_v = decision.candidate.p90_views or card.p90_views
        exp_views = p50_v * factor
        vpr_1k = (p50_v / max(1.0, unit_price)) * 1000.0
        creator_flag_msgs = [f.message for f in flags_by_code.get(code, [])]
        aspects, story = build_creator_reasoning(
            profile=prof,
            posts=posts,
            unit_price_inr=unit_price,
            p10_views=p10_v,
            p50_views=p50_v,
            p90_views=p90_v,
            goal=goal,
            arbitration_action=decision.action,
            flag_messages=creator_flag_msgs,
            top_factors=list(card.top_factors),
        )

        p_label = price_labels[code]
        ledger.add(
            f"spend_{code}",
            f"{code} spend",
            spend,
            format_inr(spend),
            p_label,  # type: ignore[arg-type]
            "Simulated pricing" if p_label == "SIMULATED" else "Manager quote override",
        )
        ledger.add(
            f"views_{code}",
            f"{code} expected views",
            exp_views,
            format_views_compact(exp_views),
            "DATA" if not has_real else "MODEL",
            "Textbook fixture" if not has_real else "LightGBM quantile model",
        )
        items.append(
            {
                "creator_code": code,
                "posts": posts,
                "unit_price_inr": unit_price,
                "spend_inr": spend,
                "recent_median_views": int(round(card.p50_views)),
                "usual_views": int(round(prof.usual_views)),
                "expected_views": int(round(exp_views)),
                "p10_views": int(round(p10_v)),
                "p25_views": int(round(decision.candidate.p25_views)),
                "p50_views": int(round(p50_v)),
                "p90_views": int(round(p90_v)),
                "followers": followers[code],
                "engagement_rate": card.like_rate,
                "views_per_1k_inr": round(vpr_1k, 0),
                "topic": pretty_topic(prof.topic_raw),
                "topic_raw": prof.topic_raw,
                "format": pretty_format(prof.format_raw),
                "tier": prof.tier,
                "last_upload_date": prof.last_upload_date,
                "growth_4w": prof.growth_4w,
                "momentum": prof.momentum,
                "spread": prof.spread,
                "posts_30d": prof.posts_30d,
                "n_hist": prof.n_hist,
                "confidence_label": confidence_label(prof.spread, prof.n_hist),
                "audit_status": (
                    "Worth checking"
                    if creator_flag_msgs
                    or decision.action
                    in ("discounted_unusual", "excluded_unusual", "excluded_hard_rule")
                    else "No flags"
                ),
                "is_rising_standout": is_rising_standout(prof),
                "reasoning_aspects": aspects,
                "reasoning_story": story,
                "price_label": p_label,
                "views_label": "DATA" if not has_real else "MODEL",
                "top_factors": list(card.top_factors),
                "arbitration_action": decision.action,
                "arbitration_reason": decision.reason,
            }
        )
        forecasts.append(
            PostForecast(code=code, posts=posts, p10_views=p10_v, p50_views=p50_v, p90_views=p90_v)
        )

    avg_sel_vpr = float(np.mean([i["views_per_1k_inr"] for i in items])) if items else 0.0
    cap_inr = cap * budget_inr

    skipped: list[dict[str, Any]] = []
    for card in cards:
        code = card.creator_code
        if code in opt.allocation:
            continue
        prof = profiles[code]
        decision = arb.decisions[code]
        unit_price = prices[code]
        vpr_1k = (card.p50_views / max(1.0, unit_price)) * 1000.0
        reason = build_skipped_human_reason(
            profile=prof,
            unit_price_inr=unit_price,
            p50_views=card.p50_views,
            budget_inr=budget_inr,
            cap_inr=cap_inr,
            selected_avg_vpr=avg_sel_vpr,
            arbitration_action=decision.action,
            arbitration_reason=decision.reason,
        )
        skipped.append(
            {
                "creator_code": code,
                "unit_price_inr": unit_price,
                "recent_median_views": int(round(card.p50_views)),
                "p50_views": int(round(card.p50_views)),
                "followers": followers[code],
                "topic": pretty_topic(prof.topic_raw),
                "format": pretty_format(prof.format_raw),
                "tier": prof.tier,
                "views_per_1k_inr": round(vpr_1k, 0),
                "affordable": (
                    unit_price <= cap_inr
                    and unit_price <= budget_inr
                    and decision.candidate.max_posts >= 1
                ),
                "reason": reason,
                "price_label": price_labels[code],
            }
        )

    closest_alternatives = pick_closest_alternatives(skipped, limit=3)

    mc_range = simulate_plan_range(forecasts, rho=0.30, n_draws=2000, seed=42)
    spend_id = ledger.add(
        "total_spend",
        "Total planned spend",
        opt.total_spend_inr,
        format_inr(opt.total_spend_inr),
        "SIMULATED" if all(lbl == "SIMULATED" for lbl in price_labels.values()) else "MANAGER",
        "Optimiser total spend",
    )
    views_id = ledger.add(
        "expected_views",
        "Expected plan views (Monte Carlo median)",
        mc_range.p50,
        format_views_compact(mc_range.p50),
        "DATA" if not has_real else "MODEL",
        (
            f"Correlated Monte Carlo P50 (sum of individual medians: "
            f"{format_views_compact(sum(i['expected_views'] for i in items))})"
        ),
    )
    p10_id = ledger.add(
        "range_p10",
        "Low plan estimate (P10)",
        mc_range.p10,
        format_views_compact(mc_range.p10),
        "MODEL",
        "Correlated Monte Carlo P10",
    )
    p90_id = ledger.add(
        "range_p90",
        "High plan estimate (P90)",
        mc_range.p90,
        format_views_compact(mc_range.p90),
        "MODEL",
        "Correlated Monte Carlo P90",
    )
    posts_id = ledger.add(
        "total_posts",
        "Total posts",
        opt.total_posts,
        str(opt.total_posts),
        "MODEL",
        "PuLP/CBC optimiser",
    )
    caution_val = float(arb.price_of_caution_value or 0.0)
    caution_id = ledger.add(
        "price_of_caution",
        "Price of caution",
        caution_val,
        format_views_compact(caution_val),
        "MODEL",
        "Difference between un-arbitrated and arbitrated solves",
    )

    # Always keep the main plan summary intact and calm (firewall-verified).
    if caution_val > 0:
        plan_template = (
            f"Allocated {{{{{spend_id}}}}} of {{{{{b_id}}}}} across {{{{{posts_id}}}}} posts. "
            f"Expected reach is {{{{{views_id}}}}} views (range {{{{{p10_id}}}}} to "
            f"{{{{{p90_id}}}}}). Safety rules cost {{{{{caution_id}}}}} views."
        )
    else:
        plan_template = (
            f"Allocated {{{{{spend_id}}}}} of {{{{{b_id}}}}} across {{{{{posts_id}}}}} posts. "
            f"Expected reach is {{{{{views_id}}}}} views (range {{{{{p10_id}}}}} to "
            f"{{{{{p90_id}}}}})."
        )
    fw = validate_and_render(plan_template, ledger, fallback_template=plan_template)

    # Separate `why_not` answer so clicking "Ask why not" never destroys the main summary.
    why_not_payload: dict[str, Any] | None = None
    chat_reply: str | None = None
    if why_not_code:
        arb_cands = [d.candidate for d in arb.decisions.values()]
        wn = why_not(
            arb_cands,
            creator_code=why_not_code,
            budget_inr=budget_inr,
            goal=goal,
            cap=cap,
            forced_in=forced_in,
            forced_out=forced_out,
            second_post_multiplier=second_mult,
        )
        prof = profiles.get(why_not_code)
        niche_hint = (
            f" ({pretty_topic(prof.topic_raw)} · {pretty_format(prof.format_raw)}, {prof.tier})"
            if prof
            else ""
        )
        if isinstance(wn.forced_plan, OptimisedPlan) and wn.value_lost is not None:
            wn_loss_id = ledger.add(
                f"why_not_loss_{why_not_code}",
                f"Views lost forcing {why_not_code}",
                wn.value_lost,
                format_views_compact(wn.value_lost),
                "MODEL",
                f"Re-solve with {why_not_code} forced in",
            )
            why_not_payload = {
                "creator_code": why_not_code,
                "feasible": True,
                "value_lost": wn.value_lost,
                "spend_delta_inr": wn.spend_delta_inr,
                "allocation_diff": wn.allocation_diff,
                "forced_allocation": wn.forced_plan.allocation,
                "loss_ledger_id": wn_loss_id,
            }
            loss_fmt = format_views_compact(wn.value_lost)
            skip_reason = next(
                (s["reason"] for s in skipped if s["creator_code"] == why_not_code), ""
            )
            chat_reply = (
                f"Why not {why_not_code}{niche_hint}?\n"
                f"• {skip_reason}\n"
                f"• Forcing {why_not_code} in would cut expected reach by {loss_fmt} views."
            )
        else:
            reason_txt = (
                wn.forced_plan.reason
                if isinstance(wn.forced_plan, InfeasiblePlan)
                else "Cannot force creator into this plan."
            )
            why_not_payload = {
                "creator_code": why_not_code,
                "feasible": False,
                "reason": reason_txt,
            }
            prof_mom = (
                f"\n• Recent views are at {prof.momentum:.2f}× usual"
                if prof and prof.momentum is not None and prof.momentum < 0.80
                else ""
            )
            chat_reply = (
                f"Why not {why_not_code}?\n"
                f"• {reason_txt}{prof_mom}\n"
                f"• Budget is spread across {len(items)} stronger-value creators instead."
            )

    selected_codes = {i["creator_code"] for i in items}
    selected_flags = [f for f in flat_flags if f["creator_code"] in selected_codes]
    pool_flagged_count = len(
        {f["creator_code"] for f in flat_flags if f["creator_code"] not in selected_codes}
    )

    question = _maybe_ask_goal_question(
        [d.candidate for d in arb.decisions.values()],
        budget_inr=budget_inr,
        cap=cap,
        forced_in=forced_in,
        forced_out=forced_out,
    )

    plan_payload = {
        "total_spend_inr": opt.total_spend_inr,
        "remaining_budget_inr": opt.remaining_budget_inr,
        "total_expected_views": int(round(opt.objective_value))
        if goal in ("reach", "safer")
        else int(round(sum(item["expected_views"] for item in items))),
        "total_posts": opt.total_posts,
        "items": items,
        "skipped_creators": skipped,
        "closest_alternatives": closest_alternatives,
        "method": "pulp_cbc_milp",
        "model_version": model_version,
        "is_test_fixture": not has_real,
        "fixture_notice": REAL_DATA_NOTICE if has_real else FIXTURE_NOTICE,
        "why_not": why_not_payload,
    }

    result = {
        "brief": brief,
        "understood_summary": _brief_understood_summary(brief, has_real),
        "infeasible": None,
        "plan": plan_payload,
        "range": {
            "p10": int(round(mc_range.p10)),
            "p50": int(round(mc_range.p50)),
            "p90": int(round(mc_range.p90)),
            "mean": int(round(mc_range.mean)),
            "rho": mc_range.rho,
            "n_draws": mc_range.n_draws,
            "plain_label": mc_range.plain_label,
        },
        "flags": flat_flags,
        "selected_flags": selected_flags,
        "pool_flagged_count": pool_flagged_count,
        "ledger": ledger.to_dict(),
        "question": question,
        "price_of_caution": {
            "value": caution_val,
            "formatted": format_views_compact(caution_val),
            "ledger_id": caution_id,
            "is_nonzero": caution_val > 0,
        },
        "explanation": fw.text,
        "chat_reply": chat_reply or fw.text,
        "firewall_ok": fw.accepted,
        "used_fallback": fw.used_fallback,
    }

    if custom_question:
        result["chat_reply"] = answer_custom_question(
            question=custom_question,
            brief=brief,
            plan_result=result,
            profiles_by_code=profiles,
            artifacts_dir=DEFAULT_ARTIFACTS_DIR,
        )

    return result


def compute_plan_diff(
    before_plan: dict[str, Any] | None,
    after_plan: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build structured before/after diff for live chat re-planning."""
    if not before_plan or not after_plan:
        return {"changed": before_plan != after_plan, "creators": [], "spend_delta_inr": 0}

    before_map = {item["creator_code"]: item["posts"] for item in before_plan.get("items", [])}
    after_map = {item["creator_code"]: item["posts"] for item in after_plan.get("items", [])}
    codes = sorted(set(before_map) | set(after_map))
    creators = [
        {
            "creator_code": code,
            "before_posts": before_map.get(code, 0),
            "after_posts": after_map.get(code, 0),
        }
        for code in codes
        if before_map.get(code, 0) != after_map.get(code, 0)
    ]
    return {
        "changed": bool(creators)
        or before_plan.get("total_spend_inr") != after_plan.get("total_spend_inr"),
        "creators": creators,
        "spend_delta_inr": int(after_plan.get("total_spend_inr", 0))
        - int(before_plan.get("total_spend_inr", 0)),
        "expected_views_delta": int(after_plan.get("total_expected_views", 0))
        - int(before_plan.get("total_expected_views", 0)),
    }


def run_fastforward(plan: dict[str, Any]) -> dict[str, Any]:
    """Compare an approved plan against actual later uploads (with misses included)."""
    items = plan.get("items", [])
    has_real, version = _artifact_status()
    actuals_path = DEFAULT_ARTIFACTS_DIR / "actuals.parquet"

    if has_real and actuals_path.is_file():
        actuals_df = _cached_actuals_df(str(actuals_path))
        rows = []
        total_forecast = 0.0
        total_actual = 0.0
        for item in items:
            code = str(item["creator_code"])
            posts = int(item["posts"])
            sub = actuals_df.loc[actuals_df["code"] == code].sort_values("upload_date")
            realised_vals = sub["views"].head(posts).astype(float).tolist()
            realised = float(sum(realised_vals))
            forecast = float(item["expected_views"])
            low_floor = float(item.get("p10_views", 0)) * (1.0 + (0.80 if posts >= 2 else 0.0))
            total_forecast += forecast
            total_actual += realised
            rows.append(
                {
                    "creator_code": code,
                    "topic": item.get("topic", ""),
                    "planned_posts": posts,
                    "observed_posts": len(realised_vals),
                    "forecast_views": int(round(forecast)),
                    "actual_views": int(round(realised)),
                    "miss": realised < low_floor or len(realised_vals) == 0,
                }
            )
        return {
            "disclaimer": ORGANIC_DISCLAIMER,
            "is_test_fixture": False,
            "artifact_version": version,
            "total_forecast_views": int(round(total_forecast)),
            "total_actual_views": int(round(total_actual)),
            "rows": rows,
        }

    return {
        "disclaimer": ORGANIC_DISCLAIMER,
        "is_test_fixture": True,
        "artifact_version": version,
        "note": (
            "Real later uploads (actuals.parquet) are not present yet. "
            "Export artifacts from Kaggle notebook 03_train to populate fast-forward results."
        ),
        "total_forecast_views": int(plan.get("total_expected_views", 0)),
        "total_actual_views": None,
        "rows": [],
    }
