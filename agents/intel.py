"""Influencer Intel agent: packages calibrated quantile forecasts & SHAP drivers (Phase 6).

Consumes precomputed artifact rows only — requires NO LightGBM at runtime.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class IntelCard:
    """Plain-language forecast summary for one creator card."""

    creator_code: str
    p10_views: float
    p25_views: float
    p50_views: float
    p90_views: float
    like_rate: float
    n_hist: int
    top_factors: tuple[dict[str, Any], ...]
    range_label: str = "8 times in 10"
    source_label: Literal["MODEL"] = "MODEL"


_FEATURE_LABELS: dict[str, str] = {
    "log_usual": "Creator's usual views",
    "log_subs": "Subscriber base",
    "views_per_sub": "Views per subscriber",
    "growth_4w": "4-week subscriber growth",
    "momentum": "Recent view momentum",
    "spread": "Upload consistency",
    "posts_30d": "Recent posting pace",
    "n_hist": "History length",
    "format": "Video format fit",
    "topic": "Topic fit",
    "log_duration": "Video length",
    "creator_format_lift": "Past lift in this format",
    "topic_trend": "Topic weekly trend",
    "month": "Seasonality (month)",
    "weekday": "Upload weekday",
}


def parse_top_factors(raw: str | list[dict[str, Any]] | None) -> tuple[dict[str, Any], ...]:
    """Decode SHAP top-3 JSON into readable factor entries."""
    if not raw:
        return ()
    data = json.loads(raw) if isinstance(raw, str) else raw
    parsed: list[dict[str, Any]] = []
    for entry in data[:3]:
        feat = str(entry.get("feature", "unknown"))
        contrib = float(entry.get("contribution", 0.0))
        parsed.append(
            {
                "feature": feat,
                "label": _FEATURE_LABELS.get(feat, feat),
                "contribution": round(contrib, 4),
                "direction": "up" if contrib >= 0 else "down",
            }
        )
    return tuple(parsed)


def build_intel_card(
    creator_code: str,
    p10_views: float,
    p25_views: float,
    p50_views: float,
    p90_views: float,
    like_rate: float = 0.0,
    n_hist: int = 20,
    top_factors_raw: str | list[dict[str, Any]] | None = None,
) -> IntelCard:
    """Create a sorted, validated Influencer Intel card from precomputed quantiles."""
    lo, q25, med, hi = sorted(
        [max(0.0, float(v)) for v in (p10_views, p25_views, p50_views, p90_views)]
    )
    return IntelCard(
        creator_code=creator_code,
        p10_views=lo,
        p25_views=q25,
        p50_views=med,
        p90_views=hi,
        like_rate=max(0.0, float(like_rate)),
        n_hist=max(0, int(n_hist)),
        top_factors=parse_top_factors(top_factors_raw),
    )
