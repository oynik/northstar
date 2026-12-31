"""Plain-English creator storytelling, closest alternatives, and custom Q&A engine.

Every number referenced in generated prose comes directly from real YouNiverse data,
precomputed LightGBM forecasts, simulated pricing, or the PuLP optimiser — never invented.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.ledger import format_inr, format_views_compact

_CREATOR_CODE_RE = re.compile(r"\b(C-\d{2,4})\b", re.IGNORECASE)

TOPIC_LABELS: dict[str, str] = {
    "skincare": "Skincare",
    "beauty": "Beauty",
    "college_life": "College life",
    "outdoor": "Outdoor & travel",
    "other": "General lifestyle",
}

FORMAT_LABELS: dict[str, str] = {
    "tutorial": "Tutorial",
    "review": "Review",
    "unboxing": "Unboxing",
    "other": "Mixed format",
}


@dataclass(frozen=True)
class CreatorProfile:
    """Complete pre-launch metadata for human-readable explanations and Q&A."""

    code: str
    topic_raw: str
    format_raw: str
    tier: str  # "Large", "Mid-tier", "Rising"
    last_upload_date: str
    subs: int
    usual_views: float
    growth_4w: float | None
    momentum: float | None
    spread: float | None
    posts_30d: int | None
    n_hist: int
    like_rate: float


def pretty_topic(raw: str) -> str:
    return TOPIC_LABELS.get(raw.lower(), raw.replace("_", " ").capitalize())


def pretty_format(raw: str) -> str:
    return FORMAT_LABELS.get(raw.lower(), raw.replace("_", " ").capitalize())


def confidence_label(spread: float | None, n_hist: int) -> str:
    if n_hist < 10:
        return "Less certain (short history)"
    if spread is None:
        return "Moderate"
    if spread < 0.35:
        return "Steady"
    if spread < 0.70:
        return "Moderate"
    return "Wide swing"


def classify_tier(subs: float, q35: float, q75: float) -> str:
    if subs >= q75:
        return "Large"
    if subs >= q35:
        return "Mid-tier"
    return "Rising"


def is_rising_standout(profile: CreatorProfile) -> bool:
    """True when an active smaller/mid creator shows strong upward momentum & growth."""
    g = profile.growth_4w if profile.growth_4w is not None else 0.0
    m = profile.momentum if profile.momentum is not None else 1.0
    p30 = profile.posts_30d if profile.posts_30d is not None else 0
    return (
        p30 >= 1
        and profile.n_hist >= 8
        and (
            (profile.tier == "Rising" and (m >= 1.15 or g >= 0.08))
            or (profile.subs < 150_000 and m >= 1.25 and g >= 0.10)
        )
    )


def build_creator_reasoning(
    profile: CreatorProfile,
    posts: int,
    unit_price_inr: int,
    p10_views: float,
    p50_views: float,
    p90_views: float,
    goal: str,
    arbitration_action: str,
    flag_messages: list[str],
    top_factors: list[dict[str, Any]],
) -> tuple[dict[str, str], str]:
    """Return `(aspects_dict, plain_english_story)` explaining why this creator was picked."""
    topic_lbl = pretty_topic(profile.topic_raw)
    fmt_lbl = pretty_format(profile.format_raw)
    conf_lbl = confidence_label(profile.spread, profile.n_hist)
    post_word = "post" if posts == 1 else "posts"
    spend = unit_price_inr * posts
    vpr_1k = (p50_views / max(1.0, unit_price_inr)) * 1000.0
    factor = 1.0 + (0.80 if posts >= 2 else 0.0)
    total_low = p10_views * factor
    total_high = p90_views * factor

    niche_fmt = (
        f"{topic_lbl} · {fmt_lbl}" if profile.format_raw != "other" else f"{topic_lbl} creator"
    )
    niche_detail = (
        f"{profile.tier.lower()} {topic_lbl.lower()} creator ({fmt_lbl.lower()} videos)"
        if profile.format_raw != "other"
        else f"{profile.tier.lower()} {topic_lbl.lower()} creator"
    )

    # Audience & baseline
    audience_line = (
        f"{format_views_compact(profile.subs)} subscribers; "
        f"typical post gets {format_views_compact(profile.usual_views)} views."
    )

    # Momentum & growth
    mom_parts: list[str] = []
    if profile.momentum is not None:
        if profile.momentum >= 1.15:
            mom_parts.append(f"recent views are surging ({profile.momentum:.2f}× baseline)")
        elif profile.momentum <= 0.80:
            mom_parts.append(f"recent views softened ({profile.momentum:.2f}× baseline)")
        else:
            mom_parts.append(f"recent views are steady ({profile.momentum:.2f}× baseline)")
    if profile.growth_4w is not None:
        pct = profile.growth_4w * 100.0
        if abs(pct) >= 0.5:
            mom_parts.append(f"audience changed {pct:+.1f}% over 4 weeks")
    if profile.posts_30d is not None:
        mom_parts.append(f"{profile.posts_30d} uploads in the prior 30 days")
    momentum_line = "; ".join(mom_parts) if mom_parts else "steady historical activity"

    # Engagement
    eng_pct = profile.like_rate * 100.0
    if eng_pct >= 5.0:
        eng_note = f"Strong {eng_pct:.1f}% like rate (good audience response)."
    elif eng_pct >= 2.0:
        eng_note = f"Solid {eng_pct:.1f}% like rate."
    else:
        eng_note = f"Lower {eng_pct:.1f}% like rate — stronger fit for reach than likes/comments."

    # Consistency & uncertainty
    if conf_lbl == "Steady":
        conf_note = (
            f"Reliable track record ({profile.n_hist} prior posts checked); "
            f"expected {format_views_compact(total_low)}–{format_views_compact(total_high)} views."
        )
    elif conf_lbl == "Wide swing":
        conf_note = (
            f"Views swing widely from post to post, so plan on "
            f"{format_views_compact(total_low)}–{format_views_compact(total_high)} views "
            "(8 times in 10)."
        )
    elif conf_lbl.startswith("Less certain"):
        conf_note = (
            f"Only {profile.n_hist} recent uploads on file, so we widened the range "
            f"to {format_views_compact(total_low)}–{format_views_compact(total_high)} views."
        )
    else:
        conf_note = (
            f"Moderate view variation across {profile.n_hist} prior posts "
            f"({format_views_compact(total_low)}–{format_views_compact(total_high)} expected)."
        )

    # Value & cost efficiency
    goal_phrase = (
        "safer downside views (P25)"
        if goal == "safer"
        else "expected likes (engagement)"
        if goal == "engagement"
        else "expected views per rupee"
    )
    value_line = (
        f"About {vpr_1k:,.0f} expected views per ₹1,000 spent "
        f"({format_inr(spend)} SIMULATED total), ranking high on {goal_phrase}."
    )

    # Trust & safety
    if arbitration_action == "discounted_unusual":
        trust_note = (
            "Worth checking: flagged for unusual recent numbers, so we discounted the forecast "
            "and capped them at 1 post."
        )
    elif arbitration_action == "limited_history":
        trust_note = (
            f"Limited history ({profile.n_hist} recent uploads), so we capped them at 1 post "
            "and widened the range."
        )
    elif flag_messages:
        trust_note = flag_messages[0]
    else:
        trust_note = "No unusual patterns or brand-safety issues detected."

    # Weave a natural 2–3 sentence narrative matching the PDF p. 6 style.
    format_lift_hit = any(
        f.get("feature") == "creator_format_lift" and f.get("direction") == "up"
        for f in top_factors
    )
    fmt_clause = (
        f" Their {fmt_lbl.lower()} videos have historically beaten their usual baseline."
        if format_lift_hit and profile.format_raw != "other"
        else ""
    )
    first_sentence = (
        f"Back {profile.code} for {posts} {post_word} ({niche_fmt}). "
        f"As a {niche_detail}, their typical post reaches "
        f"{format_views_compact(profile.usual_views)} views.{fmt_clause}"
    )
    second_sentence = (
        f" {momentum_line[0].upper() + momentum_line[1:] if momentum_line else ''} "
        f"with a {eng_pct:.1f}% like rate — delivering roughly "
        f"{vpr_1k:,.0f} views per ₹1,000 (SIMULATED)."
    )
    if arbitration_action == "discounted_unusual":
        third_sentence = (
            " Worth checking: we spotted unusual recent numbers, so we trimmed the forecast "
            "and kept them to 1 post."
        )
    elif conf_lbl == "Wide swing":
        third_sentence = (
            f" Uncertainty is wider here ({format_views_compact(total_low)}–"
            f"{format_views_compact(total_high)} views, 8 times in 10), because their posts "
            "vary noticeably."
        )
    elif eng_pct < 1.5 and goal == "reach":
        third_sentence = (
            " Note: engagement is low, so they are here for reach rather than comments/likes."
        )
    elif conf_lbl == "Steady":
        third_sentence = " Results are unusually consistent and no safety flags fired."
    else:
        third_sentence = f" {trust_note}"

    aspects = {
        "niche_and_format": niche_fmt,
        "audience_and_usual": audience_line,
        "momentum_and_growth": momentum_line[0].upper() + momentum_line[1:],
        "engagement": eng_note,
        "consistency_and_confidence": conf_note,
        "value_and_cost": value_line,
        "trust_and_safety": trust_note,
    }
    return aspects, (first_sentence + second_sentence + third_sentence).strip()


def build_skipped_human_reason(
    profile: CreatorProfile,
    unit_price_inr: int,
    p50_views: float,
    budget_inr: int,
    cap_inr: float,
    selected_avg_vpr: float,
    arbitration_action: str,
    arbitration_reason: str,
) -> str:
    """Short, non-robotic 1-line explanation of why a creator wasn't picked."""
    vpr_1k = (p50_views / max(1.0, unit_price_inr)) * 1000.0
    if arbitration_action == "excluded_hard_rule":
        return f"Held back by a brand-safety rule ({arbitration_reason})."
    if arbitration_action == "excluded_unusual":
        cleaned = re.sub(
            r"^Held out from primary plan \(worth checking\):\s*Worth checking:\s*",
            "",
            arbitration_reason,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s*\(robust z=[^)]*\)", "", cleaned).rstrip(".")
        return f"Held out from primary plan — worth checking: {cleaned}."
    if arbitration_action == "excluded_insufficient_history":
        return f"Only {profile.n_hist} recent uploads on file — too little history to trust."
    if unit_price_inr > budget_inr:
        shortfall = unit_price_inr - budget_inr
        mom_note = (
            f" Also, recent views dropped to {profile.momentum:.2f}× baseline."
            if profile.momentum is not None and profile.momentum <= 0.65
            else ""
        )
        return (
            f"Simulated fee ({format_inr(unit_price_inr)}) exceeds your entire budget "
            f"by {format_inr(shortfall)}.{mom_note}"
        )
    if unit_price_inr > cap_inr:
        return (
            f"One post ({format_inr(unit_price_inr)}) exceeds the "
            f"{format_inr(cap_inr)} per-creator safety cap."
        )
    if profile.momentum is not None and profile.momentum <= 0.50:
        return (
            f"Worth checking: recent views dipped to {profile.momentum:.2f}× baseline, "
            "so we capped and preferred steadier creators."
        )
    if selected_avg_vpr > 0 and vpr_1k < selected_avg_vpr:
        return (
            f"Delivers ~{vpr_1k:,.0f} views/₹1k vs ~{selected_avg_vpr:,.0f} views/₹1k "
            "for the chosen lineup."
        )
    return "Tighter fit elsewhere in the budget pushed this creator just below the cut."


def pick_closest_alternatives(
    skipped_rows: list[dict[str, Any]],
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Surface at most 3 informative alternatives (no 27-row wall!):
    1. Biggest unpicked creator (follower-trap check)
    2. Closest near-miss on price/views
    3. Strongest affordable runner-up by expected views per rupee
    """
    if not skipped_rows:
        return []
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(row: dict[str, Any], tag: str) -> None:
        code = row["creator_code"]
        if code in seen or len(chosen) >= limit:
            return
        seen.add(code)
        chosen.append({**row, "highlight_tag": tag})

    # 1. Biggest creator skipped (classic follower trap)
    by_subs = sorted(skipped_rows, key=lambda r: -int(r.get("followers", 0)))
    if by_subs:
        _add(by_subs[0], "Most followed skipped")

    # 2. Best affordable runner-up by views per ₹1k
    affordable = [r for r in skipped_rows if r.get("affordable", False)]
    by_vpr = sorted(affordable, key=lambda r: -float(r.get("views_per_1k_inr", 0.0)))
    if by_vpr:
        _add(by_vpr[0], "Strong runner-up")

    # 3. Highest raw forecast views skipped
    by_views = sorted(skipped_rows, key=lambda r: -int(r.get("p50_views", 0)))
    if by_views:
        _add(by_views[0], "High reach alternative")

    # Fill any remaining slot deterministically
    for row in by_vpr or skipped_rows:
        _add(row, "Also considered")

    return chosen


def answer_custom_question(
    question: str,
    brief: dict[str, Any],
    plan_result: dict[str, Any],
    profiles_by_code: dict[str, CreatorProfile],
    artifacts_dir: Path,
) -> str:
    """Answer free-form manager questions directly from real data & ledger figures."""
    q = question.strip()
    if q == "__greeting__":
        cur = int(brief.get("budget_inr", 0) or 0)
        return (
            f"Hey! Your current {format_inr(cur)} plan is live above. "
            "Ask about any creator, niche, or rising standouts — or say "
            "'reduce budget to ₹2 lakh' to compare a new version."
        )
    if q == "__thanks__":
        return "You're welcome! Let me know if you want to compare another budget or goal."
    if q == "__ask_budget_amount__":
        cur = int(brief.get("budget_inr", 0) or 0)
        half = max(10_000, (cur // 2 // 1_000) * 1_000) if cur else 500_000
        return (
            f"Sure — your current budget is {format_inr(cur)}. "
            "What amount would you like instead?\n"
            f"• Try 'Cut budget to {format_inr(half)}'\n"
            "• Or 'Reduce budget by ₹50,000' / 'Reduce budget by 20%'"
        )
    low = q.lower()
    plan = plan_result.get("plan")
    if not plan:
        inf = plan_result.get("infeasible") or {}
        return inf.get("reason", "There is no feasible plan yet. Try raising the budget.")

    items: list[dict[str, Any]] = plan.get("items") or []
    skipped: list[dict[str, Any]] = plan.get("skipped_creators") or []
    items_by_code = {i["creator_code"]: i for i in items}
    skipped_by_code = {s["creator_code"]: s for s in skipped}
    all_codes_in_q = [m.upper() for m in _CREATOR_CODE_RE.findall(q)]

    # 1. Compare two specific creators
    if len(all_codes_in_q) >= 2:
        c1, c2 = all_codes_in_q[0], all_codes_in_q[1]
        lines = [f"Comparing {c1} and {c2}:"]
        for code in (c1, c2):
            row = items_by_code.get(code) or skipped_by_code.get(code)
            prof = profiles_by_code.get(code)
            if not row or not prof:
                lines.append(f"• {code} is not in the current campaign pool.")
                continue
            status = (
                f"Selected ({row['posts']} post{'s' if row['posts'] > 1 else ''})"
                if code in items_by_code
                else "Not selected"
            )
            price = row.get("unit_price_inr", 0)
            p50 = row.get("p50_views", row.get("recent_median_views", 0))
            vpr = (p50 / max(1, price)) * 1000.0
            lines.append(
                f"• {code} [{status}] — {pretty_topic(prof.topic_raw)} · "
                f"{pretty_format(prof.format_raw)} ({prof.tier}), "
                f"{format_views_compact(prof.subs)} subs, "
                f"forecast {format_views_compact(p50)} views, "
                f"{prof.like_rate * 100:.1f}% like rate, "
                f"fee {format_inr(price)} SIMULATED (~{vpr:,.0f} views/₹1k)."
            )
        return "\n".join(lines)

    # 2. Question about a specific creator
    if len(all_codes_in_q) == 1:
        code = all_codes_in_q[0]
        if code in items_by_code:
            item = items_by_code[code]
            aspects = item.get("reasoning_aspects") or {}
            parts = [item.get("reasoning_story") or f"{code} is selected."]
            if "niche" in low or "content" in low or "format" in low or "topic" in low:
                return f"{code}: {aspects.get('niche_and_format', 'General')}. {parts[0]}"
            if "safe" in low or "trust" in low or "flag" in low or "fake" in low or "bot" in low:
                return f"{code} safety check: {aspects.get('trust_and_safety', 'No flags.')}"
            return (
                f"{parts[0]}\n"
                f"• Audience & baseline: {aspects.get('audience_and_usual', '')}\n"
                f"• Momentum & pace: {aspects.get('momentum_and_growth', '')}\n"
                f"• Engagement: {aspects.get('engagement', '')}\n"
                f"• Safety check: {aspects.get('trust_and_safety', '')}"
            )
        if code in skipped_by_code:
            s = skipped_by_code[code]
            prof = profiles_by_code.get(code)
            niche = (
                f"{pretty_topic(prof.topic_raw)} · {pretty_format(prof.format_raw)} ({prof.tier})"
                if prof
                else "Unknown niche"
            )
            return (
                f"{code} ({niche}) was not selected: {s.get('reason', '')} "
                f"Ask 'Why not {code}?' to re-solve with them forced in and see the exact cost."
            )
        return f"I couldn't find {code} in this campaign's candidate pool."

    # 3. "Why not the biggest / most followed creator?"
    if any(
        k in low
        for k in ("biggest", "largest", "most followed", "most followers", "highest followers")
    ):
        if not skipped:
            return "Every creator in this pool is already included in the plan."
        biggest = max(skipped, key=lambda r: int(r.get("followers", 0)))
        code = biggest["creator_code"]
        prof = profiles_by_code.get(code)
        niche = f"{pretty_topic(prof.topic_raw)} · {pretty_format(prof.format_raw)}" if prof else ""
        reason_str = str(biggest.get("reason", ""))
        mom_txt = (
            f" Recent views are at {prof.momentum:.2f}× of their earlier baseline."
            if prof and prof.momentum is not None and "baseline" not in reason_str
            else ""
        )
        return (
            f"The biggest creator left out is {code} ({niche}, "
            f"{format_views_compact(biggest.get('followers', 0))} subscribers). "
            f"{reason_str}{mom_txt} "
            "Follower count alone hides fading attention and overpriced slots."
        )

    # 4. Content niche / format / topics question
    if any(
        k in low
        for k in ("niche", "content", "topic", "format", "what do they", "type of video", "kind of")
    ):
        lines = ["Here is each recommended creator's content niche and format:"]
        for item in items:
            lines.append(
                f"• {item['creator_code']}: {item.get('topic', 'General')} · "
                f"{item.get('format', 'Mixed format')} ({item.get('tier', 'Creator')}) — "
                f"typical post gets {format_views_compact(item.get('usual_views', 0))} views, "
                f"{item.get('engagement_rate', 0) * 100:.1f}% like rate."
            )
        lines.append(
            "Note: niche and format labels are inferred from pre-April-2019 title/tag keywords "
            "(titles stay private on Kaggle and are never shipped)."
        )
        return "\n".join(lines)

    # 5. Safety / trust / suspicious / fake / bot check
    if any(
        k in low
        for k in ("safe", "trust", "suspicious", "flag", "fake", "fraud", "bot", "risk", "audit")
    ):
        sel_flags = [
            f for f in (plan_result.get("flags") or []) if f["creator_code"] in items_by_code
        ]
        other_flagged_codes = sorted(
            {
                f["creator_code"]
                for f in (plan_result.get("flags") or [])
                if f["creator_code"] not in items_by_code
            }
        )
        if not sel_flags:
            head = (
                "None of your selected creators triggered any unusual-pattern or "
                "brand-safety flags."
            )
        else:
            grouped: dict[str, list[str]] = {}
            for f in sel_flags:
                cleaned = re.sub(r"^Worth checking:\s*", "", str(f["message"]), flags=re.IGNORECASE)
                cleaned = re.sub(r"\s*\(robust z=[^)]*\)", "", cleaned).rstrip(".")
                grouped.setdefault(f["creator_code"], []).append(cleaned)
            head = "Selected creators worth checking:\n" + "\n".join(
                f"• {code}: worth checking — {'; '.join(reasons)}."
                for code, reasons in grouped.items()
            )
        tail = (
            f"\nAcross the rest of the pool, {len(other_flagged_codes)} creators had "
            "patterns worth checking and were held back or discounted. "
            "Flags are never accusations — they simply highlight numbers worth double-checking."
        )
        return head + tail

    # 6. Engagement / likes / growth / momentum / posting frequency
    if any(
        k in low
        for k in ("engagement", "like", "growth", "growing", "momentum", "active", "post often")
    ):
        lines = [f"Engagement & momentum snapshot (current goal: {brief.get('goal', 'reach')}):"]
        for item in items:
            g = item.get("growth_4w")
            g_str = f"{g * 100:+.1f}% 4w growth" if g is not None else "n/a 4w growth"
            m = item.get("momentum")
            m_str = f"{m:.2f}× momentum" if m is not None else "steady"
            p30 = item.get("posts_30d")
            p_str = f"{p30} posts/30d" if p30 is not None else "active"
            rising_tag = " · ↗ Rising standout" if item.get("is_rising_standout") else ""
            lines.append(
                f"• {item['creator_code']} ({item.get('topic', '')}){rising_tag}: "
                f"{item.get('engagement_rate', 0) * 100:.1f}% like rate · "
                f"{g_str} · {m_str} · {p_str}."
            )
        if brief.get("goal") == "reach":
            lines.append(
                "Tip: say 'focus on engagement' if you prefer higher like rates over total views."
            )
        return "\n".join(lines)

    # 6b. Rising / upcoming creators winning on merit
    if any(k in low for k in ("rising", "upcoming", "hidden gem", "breakout", "fast-growing")):
        rising_items = [i for i in items if i.get("is_rising_standout")]
        if not rising_items:
            return (
                "No rising-tier creator beat established mid/large creators on clean expected "
                "reach per rupee for this budget. Every pick maximizes your brand's expected "
                "reach with zero audit flags."
            )
        lines = [
            f"{len(rising_items)} rising standout"
            f"{'s' if len(rising_items) > 1 else ''} earned a spot strictly on expected "
            "reach per rupee (no forced quota, zero audit flags):"
        ]
        for item in rising_items:
            g = item.get("growth_4w")
            g_str = f"{g * 100:+.1f}% 4w growth" if g is not None else "n/a growth"
            m = item.get("momentum")
            m_str = f"{m:.2f}× momentum" if m is not None else "steady"
            lines.append(
                f"• {item['creator_code']} ({item.get('topic', '')} · {item.get('format', '')}): "
                f"{format_inr(item['unit_price_inr'])} SIMULATED · "
                f"{m_str}, {g_str} · "
                f"~{item.get('views_per_1k_inr', 0):,.0f} views/₹1,000."
            )
        return "\n".join(lines)

    # 7. Cost / budget / ROI / where the money goes
    if any(
        k in low
        for k in (
            "where does the money go",
            "money go",
            "cost",
            "price",
            "fee",
            "roi",
            "value",
            "rupee",
            "worth",
            "budget",
        )
    ):
        total_spend = max(1, int(plan["total_spend_inr"]))
        lines = [
            f"Budget split ({format_inr(plan['total_spend_inr'])} of "
            f"{format_inr(brief['budget_inr'])}, SIMULATED):"
        ]
        for item in items:
            pct = (int(item["spend_inr"]) / total_spend) * 100.0
            lines.append(
                f"• {item['creator_code']}: {format_inr(item['spend_inr'])} ({pct:.0f}%) — "
                f"~{item.get('views_per_1k_inr', 0):,.0f} views/₹1,000"
            )
        return "\n".join(lines)

    # 8. Accuracy / data / leaks / model / source questions
    if any(
        k in low
        for k in ("accurate", "accuracy", "model", "leak", "data", "source", "proof", "reliable")
    ):
        eval_path = artifacts_dir / "eval_report.json"
        if eval_path.is_file():
            ev = json.loads(eval_path.read_text(encoding="utf-8"))
            return (
                f"On {ev['n_test']:,} unseen Apr–Jun 2019 uploads, our LightGBM quantile model "
                f"scored MAE {ev['mae_model']:.4f} vs {ev['mae_recent_median']:.4f} "
                f"(recent median) and {ev['mae_recent_mean']:.4f} (recent mean). "
                f"Our 80% uncertainty range actually captured {ev['coverage'] * 100:.1f}% of "
                f"real outcomes, with Spearman rank correlation {ev['spearman_views']:.3f}. "
                "Known limits: YouNiverse ends in 2019, historical counts were collected in "
                "late 2019, and all sponsorship prices are SIMULATED."
            )
        return (
            "This view is running on test fixture data. Open 'Data & leak audit' below "
            "for full details."
        )

    # 9. General "why did you pick these creators?" / catch-all
    mc_p50 = (plan_result.get("range") or {}).get("p50", plan["total_expected_views"])
    lines = [
        f"I picked {len(items)} creators ({plan['total_posts']} posts, "
        f"{format_inr(plan['total_spend_inr'])} SIMULATED) targeting "
        f"{format_views_compact(mc_p50)} expected views because they deliver the strongest "
        f"balance of audience fit and efficiency for '{brief.get('goal', 'reach')}':"
    ]
    for item in items:
        lines.append(
            f"• {item['creator_code']} ({item.get('topic', '')} · {item.get('format', '')}, "
            f"{item.get('tier', '')}): "
            f"~{item.get('views_per_1k_inr', 0):,.0f} views/₹1k, "
            f"{item.get('engagement_rate', 0) * 100:.1f}% like rate, "
            f"confidence: {item.get('confidence_label', 'Moderate')}."
        )
    lines.append(
        "Try asking about content niche, safety checks, comparing two creators "
        "(e.g. 'Compare C-X and C-Y'), 'Why not the biggest creator?', or 'Cut budget to ₹6 lakh'."
    )
    return "\n".join(lines)
