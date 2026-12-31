"""Trend Scout agent: weekly topic share forecasting via rolling-origin backtest (Phase 6).

Compares:
- seasonal_naive: value from 52 weeks earlier (falls back to 4 weeks earlier when shorter)
- exp_smoothing:  simple exponential smoothing (alpha=0.3)

All origins use strictly earlier weeks only (zero future leakage).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

TrendMethod = Literal["seasonal_naive", "exp_smoothing"]
DEFAULT_SMOOTH_ALPHA = 0.30
DEFAULT_SEASONAL_LAG = 52
FALLBACK_SEASONAL_LAG = 4


@dataclass(frozen=True)
class TopicTrendForecast:
    """Computed weekly topic share forecast at campaign go-live."""

    topic: str
    winning_method: TrendMethod
    mae_seasonal_naive: float
    mae_exp_smoothing: float
    latest_share: float
    forecast_share: float
    relative_change: float
    direction: Literal["rising", "flat", "cooling"]
    history_points: tuple[float, ...]
    weeks_ahead: int
    n_backtest_origins: int
    source_label: Literal["MODEL"] = "MODEL"


def _seasonal_naive_forecast(history: Sequence[float], steps_ahead: int = 1) -> float:
    n = len(history)
    if n == 0:
        return 0.0
    lag = DEFAULT_SEASONAL_LAG if n >= DEFAULT_SEASONAL_LAG else FALLBACK_SEASONAL_LAG
    if n >= lag:
        idx = (n - lag) + ((steps_ahead - 1) % lag)
        return float(history[idx])
    return float(history[-1])


def _exp_smoothing_forecast(
    history: Sequence[float],
    alpha: float = DEFAULT_SMOOTH_ALPHA,
) -> float:
    if not history:
        return 0.0
    level = float(history[0])
    for val in history[1:]:
        level = alpha * float(val) + (1.0 - alpha) * level
    return float(level)


def forecast_topic_trend(
    topic: str,
    weekly_shares: Sequence[float],
    weeks_ahead: int = 3,
    min_train_weeks: int = 8,
    alpha: float = DEFAULT_SMOOTH_ALPHA,
) -> TopicTrendForecast:
    """Select the better forecaster by rolling-origin MAE and forecast at `go_live`."""
    series = [max(0.0, float(v)) for v in weekly_shares]
    n = len(series)
    horizon = max(1, int(weeks_ahead))

    naive_errors: list[float] = []
    smooth_errors: list[float] = []

    if n > min_train_weeks:
        for origin in range(min_train_weeks, n):
            past = series[:origin]
            actual = series[origin]
            naive_errors.append(abs(actual - _seasonal_naive_forecast(past, steps_ahead=1)))
            smooth_errors.append(abs(actual - _exp_smoothing_forecast(past, alpha=alpha)))

    mae_naive = float(np.mean(naive_errors)) if naive_errors else float("inf")
    mae_smooth = float(np.mean(smooth_errors)) if smooth_errors else float("inf")

    winning: TrendMethod = "exp_smoothing" if mae_smooth <= mae_naive else "seasonal_naive"
    if winning == "exp_smoothing":
        forecast_val = _exp_smoothing_forecast(series, alpha=alpha)
    else:
        forecast_val = _seasonal_naive_forecast(series, steps_ahead=horizon)

    latest = float(series[-1]) if series else 0.0
    rel_change = (forecast_val - latest) / latest if latest > 0 else 0.0

    if rel_change >= 0.05:
        direction: Literal["rising", "flat", "cooling"] = "rising"
    elif rel_change <= -0.05:
        direction = "cooling"
    else:
        direction = "flat"

    return TopicTrendForecast(
        topic=topic,
        winning_method=winning,
        mae_seasonal_naive=0.0 if not np.isfinite(mae_naive) else mae_naive,
        mae_exp_smoothing=0.0 if not np.isfinite(mae_smooth) else mae_smooth,
        latest_share=latest,
        forecast_share=max(0.0, float(forecast_val)),
        relative_change=float(rel_change),
        direction=direction,
        history_points=tuple(round(v, 5) for v in series[-12:]),
        weeks_ahead=horizon,
        n_backtest_origins=len(naive_errors),
    )


def trend_adjustment_factor(forecast: TopicTrendForecast, max_shift: float = 0.15) -> float:
    """Bounded multiplicative trend factor (policy choice, clamped to +/-15%)."""
    return float(np.clip(1.0 + forecast.relative_change, 1.0 - max_shift, 1.0 + max_shift))
