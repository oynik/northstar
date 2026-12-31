"""Unified campaign planning service powering Phase 7+ API endpoints.

Combines:
- Precomputed artifacts (or 7-creator textbook fixture when artifacts/ is empty)
- Simulated pricing (`SIMULATED`) + manager quote overrides (`MANAGER`)
- Trend Scout, Influencer Intel, Campaign Auditor, and Arbitration policy
- PuLP/CBC optimisation, why-not re-solve, and price of caution
- Correlated Monte Carlo plan range ("8 times in 10")
- Ask-only-when-it-matters goal check (policy threshold >= 5%)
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
from core.prices import PriceModel, simulate_prices
from core.simulate import PostForecast, simulate_plan_range

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ARTIFACTS_DIR = ROOT_DIR / "artifacts"
ASK_LOSS_THRESHOLD = 0.05  # Policy threshold from docs/IMPLEMENTATION_PLAN.md p. 16.
MODEL_VERSION_FIXTURE = "fixture-pulp-v0.7"
LIVE_POOL_SIZE = 30
ORGANIC_DISCLAIMER = "These are organic uploads, not sponsored posts."
REAL_DATA_NOTICE = (
    "YouNiverse real creators (CC BY 4.0, data ends 2019). Forecasts from LightGBM "
    "quantile models. All prices are SIMULATED."
)
FIXTURE_NOTICE = (
    "TEST FIXTURE DATA: Figures come from the 7-creator teaching example in Chapter 15 "
    "of the textbook. Prices are SIMULATED. Real YouNiverse results replace this once "
    "artifacts/ is exported from Kaggle."
)

# Brand-safety defaults matching domain/creators.yaml.
DEFAULT_BRAND_SAFETY = (
    "skin lightening",
    "skin-lightening",
    "whitening cream",
    "bleach",
    "miracle cure",
    "political",
    "election",
)


def _load_fixture_cards_and_quotes(
    brief: dict[str, Any],
) -> tuple[list[IntelCard], dict[str, int], dict[str, str], dict[str, int]]:
    """Build IntelCard list, prices, price labels, and follower counts from textbook fixture."""
    overrides = {str(k).upper(): int(v) for k, v in (brief.get("price_overrides") or {}).items()}
    cards: list[IntelCard] = []
    prices: dict[str, int] = {}
    price_labels: dict[str, str] = {}
    followers: dict[str, int] = {}

    for creator in TEXTBOOK_CREATORS:
        # Fixture uses textbook teaching figures; P10/P25/P90 illustrate calibrated bands.
        med = float(creator.recent_median_views)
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

    return cards, prices, price_labels, followers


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


def _load_real_pool(
    brief: dict[str, Any],
) -> tuple[
    list[IntelCard],
    dict[str, int],
    dict[str, str],
    dict[str, int],
    list[AuditTarget],
]:
    """Load a deterministic pre-2019-04-01 candidate pool from artifacts/candidates.parquet."""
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

    pool = topic_matched.sort_values("subs", ascending=False).head(LIVE_POOL_SIZE).copy()
    pool["like_rate"] = pool["like_rate"].fillna(0.03).clip(lower=0.0)

    cards: list[IntelCard] = []
    subs_map: dict[str, float] = {}
    usual_map: dict[str, float] = {}
    followers: dict[str, int] = {}
    audit_targets: list[AuditTarget] = []

    for _, row in pool.iterrows():
        code = str(row["code"])
        cards.append(
            build_intel_card(
                creator_code=code,
                p10_views=float(row["p10_views"]),
                p25_views=float(row["p25_views"]),
                p50_views=float(row["p50_views"]),
                p90_views=float(row["p90_views"]),
                like_rate=float(row["like_rate"]),
                n_hist=int(round(float(row["n_hist"]))),
                top_factors_raw=str(row["top_factors_json"]),
            )
        )
        s_val = float(row["subs"])
        u_val = float(row["usual_views"])
        g_val = float(row["growth_4w"]) if np.isfinite(row["growth_4w"]) else None
        m_val = float(row["momentum"]) if np.isfinite(row["momentum"]) else None
        subs_map[code] = s_val
        usual_map[code] = u_val
        followers[code] = int(round(s_val))
        audit_targets.append(
            AuditTarget(
                code=code,
                growth_4w=g_val,
                views_per_sub=u_val / max(1.0, s_val),
                like_rate=float(row["like_rate"]),
                momentum=m_val,
                n_hist=int(round(float(row["n_hist"]))),
                text_blob=f"{row['format']} {row['topic']}",
            )
        )

    price_model: PriceModel = str(brief.get("price_model", "mixed"))  # type: ignore[assignment]
    if price_model not in ("followers", "views", "mixed"):
        price_model = "mixed"
    overrides = {str(k).upper(): int(v) for k, v in (brief.get("price_overrides") or {}).items()}
    quotes = simulate_prices(
        subs=subs_map,
        usual_views=usual_map,
        model=price_model,
        budget_inr=int(brief["budget_inr"]),
        seed=42,
        manager_overrides=overrides,
    )
    prices = {code: q.price_inr for code, q in quotes.items()}
    labels = {code: q.price_label for code, q in quotes.items()}
    return cards, prices, labels, followers, audit_targets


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
    """Load real YouNiverse pool when available, else fallback to textbook fixture."""
    has_real, version = _artifact_status()
    if has_real:
        cards, prices, labels, followers, targets = _load_real_pool(brief)
        return cards, prices, labels, followers, targets, True, version
    cards, prices, labels, followers = _load_fixture_cards_and_quotes(brief)
    targets = _build_fixture_audit_targets(cards, followers)
    return cards, prices, labels, followers, targets, False, MODEL_VERSION_FIXTURE


def load_artifact_status() -> dict[str, Any]:
    has_real, version = _artifact_status()
    return {
        "has_real_artifacts": has_real,
        "artifact_version": version,
        "is_test_fixture": not has_real,
    }


def _build_fixture_audit_targets(
    cards: list[IntelCard],
    followers: dict[str, int],
) -> list[AuditTarget]:
    return [
        AuditTarget(
            code=c.creator_code,
            growth_4w=0.02,
            views_per_sub=c.p50_views / max(1, followers.get(c.creator_code, 1)),
            like_rate=c.like_rate,
            momentum=1.0,
            n_hist=c.n_hist,
            text_blob="",
        )
        for c in cards
    ]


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
    reach_optimal = _score_alloc(reach_plan.allocation, "reach")

    eng_loss = (eng_optimal - eng_with_reach_pick) / eng_optimal if eng_optimal > 0 else 0.0
    reach_loss = (reach_optimal - reach_with_eng_pick) / reach_optimal if reach_optimal > 0 else 0.0
    max_loss = max(eng_loss, reach_loss)
    if max_loss < ASK_LOSS_THRESHOLD:
        return None

    return {
        "prompt": (
            "Do you care more about total views (reach) or likes/comments (engagement)? "
            "The two goals pick different creators."
        ),
        "options": [
            {"value": "reach", "label": "Maximise reach (views)"},
            {"value": "engagement", "label": "Maximise engagement (likes)"},
        ],
        "engagement_loss_ratio": round(eng_loss, 4),
        "reach_loss_ratio": round(reach_loss, 4),
        "threshold_ratio": ASK_LOSS_THRESHOLD,
        "policy_note": "Ask-only-when-it-matters threshold is 5% (policy choice).",
    }


def _load_prices_for_real_pool(
    cards: list[IntelCard],
    subs_by_code: dict[str, float],
    brief: dict[str, Any],
) -> tuple[dict[str, int], dict[str, str]]:
    price_model: PriceModel = brief.get("price_model", "mixed")  # type: ignore[assignment]
    overrides = {str(k).upper(): int(v) for k, v in (brief.get("price_overrides") or {}).items()}
    usual_map = {c.creator_code: c.p50_views for c in cards}
    quotes = simulate_prices(
        subs=subs_by_code,
        usual_views=usual_map,
        model=price_model,
        budget_inr=int(brief["budget_inr"]),
        manager_overrides=overrides,
    )
    prices = {code: q.price_inr for code, q in quotes.items()}
    labels = {code: q.price_label for code, q in quotes.items()}
    return prices, labels


def execute_campaign_plan(
    brief: dict[str, Any],
    why_not_code: str | None = None,
) -> dict[str, Any]:
    """Run the full Phase 7 decision stack and return plan, range, flags, ledger, question."""
    budget_inr = int(brief["budget_inr"])
    rules = brief.get("rules") or {}
    cap = float(rules.get("max_share_per_creator", 0.40))
    max_posts = int(rules.get("max_posts", 2))
    second_mult = float(rules.get("second_post_multiplier", 0.80))
    goal: GoalMode = str(brief.get("goal", "reach"))  # type: ignore[assignment]
    forced_in = [str(c).upper() for c in (brief.get("forced_in") or [])]
    forced_out = [str(c).upper() for c in (brief.get("forced_out") or [])]
    avoid_terms = [str(t) for t in (brief.get("avoid") or [])]

    cards, prices, price_labels, followers, targets, has_real, model_version = load_active_pool(
        brief
    )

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
            "infeasible": {
                "reason": arb.arbitrated_plan.reason,
                "conflicting_rule": arb.arbitrated_plan.conflicting_rule,
                "suggestion": arb.arbitrated_plan.suggestion,
            },
            "plan": None,
            "range": None,
            "flags": flat_flags,
            "ledger": ledger.to_dict(),
            "question": None,
            "price_of_caution": None,
            "explanation": arb.arbitrated_plan.reason,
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
        decision = arb.decisions[code]
        unit_price = prices[code]
        spend = unit_price * posts
        factor = 1.0 + (second_mult if posts >= 2 else 0.0)
        exp_views = decision.candidate.p50_views * factor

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
                "expected_views": int(round(exp_views)),
                "p10_views": int(round(decision.candidate.p10_views or card.p10_views)),
                "p25_views": int(round(decision.candidate.p25_views)),
                "p50_views": int(round(decision.candidate.p50_views)),
                "p90_views": int(round(decision.candidate.p90_views or card.p90_views)),
                "followers": followers[code],
                "engagement_rate": card.like_rate,
                "price_label": p_label,
                "views_label": "DATA" if not has_real else "MODEL",
                "top_factors": list(card.top_factors),
                "arbitration_action": decision.action,
                "arbitration_reason": decision.reason,
            }
        )
        forecasts.append(
            PostForecast(
                code=code,
                posts=posts,
                p10_views=decision.candidate.p10_views or card.p10_views,
                p50_views=decision.candidate.p50_views,
                p90_views=decision.candidate.p90_views or card.p90_views,
            )
        )

    skipped: list[dict[str, Any]] = []
    for card in cards:
        code = card.creator_code
        if code in opt.allocation:
            continue
        decision = arb.decisions[code]
        if decision.candidate.max_posts == 0:
            reason = decision.reason
        elif prices[code] > budget_inr:
            reason = "Unit price exceeds total budget"
        elif prices[code] > cap * budget_inr:
            reason = f"Exceeds {int(cap * 100)}% creator spend cap"
        else:
            reason = "Lower marginal goal value per rupee than selected creators"
        skipped.append(
            {
                "creator_code": code,
                "unit_price_inr": prices[code],
                "recent_median_views": int(round(card.p50_views)),
                "reason": reason,
                "price_label": price_labels[code],
            }
        )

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
        "Expected plan views (P50)",
        mc_range.p50,
        format_views_compact(mc_range.p50),
        "DATA" if not has_real else "MODEL",
        "Correlated Monte Carlo median",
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

    why_not_payload: dict[str, Any] | None = None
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
            template = (
                f"Forcing {why_not_code} into the plan costs {{{{{wn_loss_id}}}}} expected views "
                f"versus the optimal plan of {{{{{views_id}}}}} views."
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
            template = f"Forcing {why_not_code} is infeasible under the current rules."
    else:
        template = (
            f"Allocated {{{{{spend_id}}}}} of {{{{{b_id}}}}} across {{{{{posts_id}}}}} posts. "
            f"Expected reach is {{{{{views_id}}}}} views (calibrated range {{{{{p10_id}}}}} to "
            f"{{{{{p90_id}}}}}). Price of caution: {{{{{caution_id}}}}}."
        )

    fw = validate_and_render(template, ledger, fallback_template=template)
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
        "method": "pulp_cbc_milp",
        "model_version": model_version,
        "is_test_fixture": not has_real,
        "fixture_notice": REAL_DATA_NOTICE if has_real else FIXTURE_NOTICE,
        "why_not": why_not_payload,
    }

    return {
        "brief": brief,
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
        "ledger": ledger.to_dict(),
        "question": question,
        "price_of_caution": {
            "value": caution_val,
            "formatted": format_views_compact(caution_val),
            "ledger_id": caution_id,
        },
        "explanation": fw.text,
        "firewall_ok": fw.accepted,
        "used_fallback": fw.used_fallback,
    }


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
    """Compare an approved plan against actual later uploads (or fixture placeholder)."""
    items = plan.get("items", [])
    has_real, version = _artifact_status()
    actuals_path = DEFAULT_ARTIFACTS_DIR / "actuals.parquet"

    if has_real and actuals_path.is_file():
        import pandas as pd  # Only used when real artifacts exist locally/Render.

        actuals_df = pd.read_parquet(actuals_path)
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
            total_forecast += forecast
            total_actual += realised
            rows.append(
                {
                    "creator_code": code,
                    "planned_posts": posts,
                    "observed_posts": len(realised_vals),
                    "forecast_views": int(round(forecast)),
                    "actual_views": int(round(realised)),
                    "miss": realised < float(item.get("p10_views", 0)),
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

    # Explicit fixture notice when real Kaggle artifacts are not yet exported.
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
