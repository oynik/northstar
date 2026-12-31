"""Conformal calibration, evaluation metrics, bootstrap CIs, and breakdowns (Phase 4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from pipeline.train import QUANTILES, predict_quantiles

DEFAULT_TARGET_COVERAGE = 0.80
DEFAULT_BOOTSTRAP_RESAMPLES = 1000
DEFAULT_LLM_SAMPLE_MIN = 300
DEFAULT_LLM_SAMPLE_MAX = 500


def compute_conformal_q(
    cal_preds: np.ndarray,
    cal_y: np.ndarray,
    target_coverage: float = DEFAULT_TARGET_COVERAGE,
) -> float:
    """Split-conformal margin CQ widening [P10, P90] on calibration residuals only."""
    if cal_preds.shape[1] < 4 or len(cal_y) == 0:
        raise ValueError("Calibration requires non-empty arrays with 4 sorted quantiles.")
    scores = np.maximum(cal_preds[:, 0] - cal_y, cal_y - cal_preds[:, 3])
    n = len(scores)
    k = int(np.ceil((n + 1) * target_coverage))
    idx = min(max(k, 1), n) - 1
    return float(np.sort(scores)[idx])


def pinball_loss(q: float, y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Mean pinball (quantile) loss."""
    diff = y_true - y_pred
    return float(np.mean(np.maximum(q * diff, (q - 1.0) * diff)))


def log_ratio_to_views(pred_y: np.ndarray, usual: np.ndarray) -> np.ndarray:
    """Invert y = log((views + 1) / (usual + 1)) back to non-negative expected views."""
    return np.maximum(0.0, np.exp(pred_y) * (usual + 1.0) - 1.0)


def bootstrap_mae_gain(
    cids: np.ndarray,
    err_model: np.ndarray,
    err_baseline: np.ndarray,
    n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = 42,
) -> dict[str, float]:
    """Cluster bootstrap over creators for (MAE_baseline - MAE_model). Positive = model wins."""
    df = pd.DataFrame({"cid": cids, "diff": err_baseline - err_model})
    grouped = df.groupby("cid", sort=True)["diff"].agg(["sum", "count"])
    sums = grouped["sum"].to_numpy(dtype=np.float64)
    counts = grouped["count"].to_numpy(dtype=np.float64)
    n_creators = len(sums)
    if n_creators == 0:
        return {"mean": 0.0, "ci_low_95": 0.0, "ci_high_95": 0.0, "n_creators": 0}

    rng = np.random.default_rng(seed)
    gains = np.empty(n_resamples, dtype=np.float64)
    for i in range(n_resamples):
        idx = rng.integers(0, n_creators, size=n_creators)
        total_count = counts[idx].sum()
        gains[i] = sums[idx].sum() / total_count if total_count > 0 else 0.0

    lo, hi = np.quantile(gains, [0.025, 0.975])
    return {
        "mean": float(np.mean(err_baseline - err_model)),
        "ci_low_95": float(lo),
        "ci_high_95": float(hi),
        "n_creators": int(n_creators),
    }


def _slice_metrics(
    sub_df: pd.DataFrame,
    y: np.ndarray,
    p50: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
) -> dict[str, Any]:
    if len(sub_df) == 0:
        return {"n": 0}
    return {
        "n": int(len(sub_df)),
        "mae_model": float(np.abs(y - p50).mean()),
        "mae_recent_median": float(np.abs(y).mean()),
        "coverage": float(((y >= lo) & (y <= hi)).mean()),
        "median_width": float(np.median(hi - lo)),
    }


def compute_breakdowns(
    test_df: pd.DataFrame,
    train_df: pd.DataFrame,
    p50: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
) -> dict[str, dict[str, Any]]:
    """Compute coverage and error slices by size, history length, category, month, sponsored."""
    y = test_df["y"].to_numpy(dtype=np.float64)
    out: dict[str, dict[str, Any]] = {}

    # Creator size terciles fit ONLY on train_df subs (no test leakage).
    train_subs = train_df["subs"].dropna() if "subs" in train_df.columns else pd.Series([], float)
    if len(train_subs) >= 3 and "subs" in test_df.columns:
        q1, q2 = np.quantile(train_subs.to_numpy(dtype=np.float64), [1 / 3, 2 / 3])
        subs_vals = test_df["subs"].to_numpy(dtype=np.float64)
        size_bins = np.where(
            np.isnan(subs_vals),
            "unknown",
            np.where(subs_vals <= q1, "small", np.where(subs_vals <= q2, "medium", "large")),
        )
        out["creator_size"] = {
            label: _slice_metrics(
                test_df.loc[size_bins == label],
                y[size_bins == label],
                p50[size_bins == label],
                lo[size_bins == label],
                hi[size_bins == label],
            )
            for label in ("small", "medium", "large", "unknown")
            if np.any(size_bins == label)
        }

    # History length buckets.
    n_hist = test_df["n_hist"].to_numpy(dtype=np.float64)
    hist_bins = np.where(n_hist < 10, "5_to_9", np.where(n_hist < 20, "10_to_19", "20_plus"))
    out["history_length"] = {
        label: _slice_metrics(
            test_df.loc[hist_bins == label],
            y[hist_bins == label],
            p50[hist_bins == label],
            lo[hist_bins == label],
            hi[hist_bins == label],
        )
        for label in ("5_to_9", "10_to_19", "20_plus")
        if np.any(hist_bins == label)
    }

    for col in ("category", "month", "sponsored"):
        if col not in test_df.columns:
            continue
        series = test_df[col].fillna("unknown").astype(str).to_numpy()
        out[col] = {
            val: _slice_metrics(
                test_df.loc[series == val],
                y[series == val],
                p50[series == val],
                lo[series == val],
                hi[series == val],
            )
            for val in sorted(set(series.tolist()))
        }

    return out


def build_llm_baseline_sample(
    test_df: pd.DataFrame,
    n_samples: int = 400,
    seed: int = 42,
) -> pd.DataFrame:
    """Create a deterministic, title-free, ID-free test sample for the LLM baseline."""
    safe_cols = [
        "log_usual",
        "log_subs",
        "views_per_sub",
        "growth_4w",
        "momentum",
        "spread",
        "posts_30d",
        "n_hist",
        "format",
        "topic",
        "log_duration",
        "creator_format_lift",
        "topic_trend",
        "month",
        "weekday",
    ]
    present = [col for col in safe_cols if col in test_df.columns]
    size = min(n_samples, len(test_df))
    sampled = test_df.sample(n=size, random_state=seed) if size < len(test_df) else test_df.copy()
    out = sampled[present].reset_index(drop=True)
    out.insert(0, "sample_id", [f"S-{i:04d}" for i in range(len(out))])
    return out


def evaluate_models(
    models: dict[float, lgb.Booster],
    vocab: dict[str, list[str]],
    train_df: pd.DataFrame,
    cal_df: pd.DataFrame,
    test_df: pd.DataFrame,
    target_coverage: float = DEFAULT_TARGET_COVERAGE,
    n_bootstrap: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = 42,
) -> dict[str, Any]:
    """Calibrate CQ on `cal_df`, evaluate ONCE on `test_df`, and return eval_report dict."""
    cal_preds = predict_quantiles(models, cal_df, vocab, quantiles=QUANTILES)
    cal_y = cal_df["y"].to_numpy(dtype=np.float64)
    cq = compute_conformal_q(cal_preds, cal_y, target_coverage=target_coverage)

    test_preds = predict_quantiles(models, test_df, vocab, quantiles=QUANTILES)
    lo = test_preds[:, 0] - cq
    p25 = test_preds[:, 1]
    p50 = test_preds[:, 2]
    hi = test_preds[:, 3] + cq
    y = test_df["y"].to_numpy(dtype=np.float64)
    mean_base = test_df["mean_base"].to_numpy(dtype=np.float64)
    usual = test_df["usual"].to_numpy(dtype=np.float64)
    cids = test_df["cid"].to_numpy()

    err_model = np.abs(y - p50)
    err_median = np.abs(y)
    err_mean = np.abs(y - mean_base)

    pred_views = log_ratio_to_views(p50, usual)
    actual_views = (
        test_df["views"].to_numpy(dtype=np.float64)
        if "views" in test_df.columns
        else log_ratio_to_views(y, usual)
    )
    corr = spearmanr(pred_views, actual_views)
    spearman_val = float(corr.statistic) if np.isfinite(corr.statistic) else None

    mae_model = float(err_model.mean())
    mae_recent_median = float(err_median.mean())
    mae_recent_mean = float(err_mean.mean())

    report: dict[str, Any] = {
        "lightgbm_version": lgb.__version__,
        "target_coverage": target_coverage,
        "Q": cq,
        "n_train": int(len(train_df)),
        "n_cal": int(len(cal_df)),
        "n_test": int(len(test_df)),
        "mae_model": mae_model,
        "mae_recent_median": mae_recent_median,
        "mae_recent_mean": mae_recent_mean,
        "beats_recent_median": bool(mae_model < mae_recent_median),
        "beats_recent_mean": bool(mae_model < mae_recent_mean),
        "coverage": float(((y >= lo) & (y <= hi)).mean()),
        "median_width": float(np.median(hi - lo)),
        "pinball": {
            "p10": pinball_loss(0.1, y, lo),
            "p25": pinball_loss(0.25, y, p25),
            "p50": pinball_loss(0.5, y, p50),
            "p90": pinball_loss(0.9, y, hi),
        },
        "spearman_views": spearman_val,
        "bootstrap_gain_over_recent_median": bootstrap_mae_gain(
            cids, err_model, err_median, n_resamples=n_bootstrap, seed=seed
        ),
        "bootstrap_gain_over_recent_mean": bootstrap_mae_gain(
            cids, err_model, err_mean, n_resamples=n_bootstrap, seed=seed
        ),
        "breakdowns": compute_breakdowns(test_df, train_df, p50, lo, hi),
    }
    return report


def save_eval_report(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
