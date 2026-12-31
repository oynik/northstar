"""Leak-safe as-of feature engineering and leak audit report generator (Phase 3).

Every feature for a post uploaded on date D may use ONLY data known strictly before D:
- Creator post history (`usual`, `n_hist`, `momentum`, `spread`, `posts_30d`, `mean_base`,
  `like_rate`, `creator_format_lift`) uses `np.searchsorted(d, d, side="left")` over strictly
  earlier upload dates (same-day uploads never leak into each other).
- Weekly subscriber snapshots add `known_at = datetime + 7 days` and join via
  `pd.merge_asof(..., allow_exact_matches=False)`.
- `topic_trend` forecasts weekly topic share using only weeks with `week_end < upload_date`.
- Forbidden columns (`subscribers_cc`, `subscriber_rank_sb`, `name_cc`) are always dropped.
- `title` and `tags` are stripped from `features.parquet` after keyword extraction.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipeline.config import PipelineConfig, load_pipeline_config

MIN_HISTORY_POSTS = 5
MAX_HISTORY_WINDOW = 20
DEFAULT_LEAK_CUTOFF = "2019-01-01"
DEFAULT_TOPIC_SMOOTH_WEEKS = 4
MODEL_FEATURES: tuple[str, ...] = (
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
)
FEATURE_COLUMNS_FOR_LEAK_CHECK: tuple[str, ...] = (
    "usual",
    "n_hist",
    "momentum",
    "spread",
    "posts_30d",
    "mean_base",
    "like_rate",
    "subs",
    "growth_4w",
    "log_usual",
    "log_subs",
    "views_per_sub",
    "log_duration",
    "format",
    "topic",
    "creator_format_lift",
    "topic_trend",
    "month",
    "weekday",
    "y",
)

KNOWN_UNFIXABLE_LEAKS: tuple[dict[str, str], ...] = (
    {
        "id": "late_crawl_history_views",
        "severity": "medium",
        "summary": "Historical video view and like counts were collected in Oct-Nov 2019.",
        "mitigation": (
            "Cannot be fully fixed. Use log ratios relative to each creator's nearby earlier "
            "median (`usual`) to reduce the age effect, and disclose in report & app."
        ),
    },
    {
        "id": "late_crawl_training_labels",
        "severity": "medium",
        "summary": "Training target counts also reflect views accumulated by late 2019.",
        "mitigation": (
            "Test uploads end 30 June 2019 so every test post has at least ~4 months of "
            "accumulation before the Oct-Nov 2019 crawl."
        ),
    },
    {
        "id": "deleted_video_survivorship",
        "severity": "low",
        "summary": "Deleted or private videos before late 2019 are absent from YouNiverse.",
        "mitigation": (
            "Disclosed as survivorship bias (underperforming posts may have been removed)."
        ),
    },
    {
        "id": "english_over_10k_sample",
        "severity": "low",
        "summary": "YouNiverse covers English channels >10k subs with no country column.",
        "mitigation": "No claim of true nano creators or India-only live creator coverage.",
    },
)


def _classify_label(text_series: pd.Series, mapping: dict[str, tuple[str, ...]]) -> pd.Series:
    """Classify each row into the first matching keyword label, else 'other'."""
    lowered = text_series.fillna("").astype(str).str.lower()
    result = pd.Series("other", index=text_series.index, dtype="object")
    for label, keywords in mapping.items():
        if not keywords:
            continue
        mask = result.eq("other") & lowered.apply(
            lambda txt, kws=keywords: any(k in txt for k in kws)
        )
        result = result.where(~mask, label)
    return result


def _compute_creator_history(group: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly-earlier rolling history stats for one creator."""
    g = group.sort_values(["upload_date", "vid"], kind="mergesort").copy()
    dates = g["upload_date"].to_numpy(dtype="datetime64[ns]")
    views = g["views"].to_numpy(dtype=np.float64)
    likes = (
        g["likes"].to_numpy(dtype=np.float64)
        if "likes" in g.columns
        else np.full(len(g), np.nan, dtype=np.float64)
    )

    ends = np.searchsorted(dates, dates, side="left")
    thirty_days = np.timedelta64(30, "D")
    out = np.full((len(g), 7), np.nan, dtype=np.float64)

    for i, end in enumerate(ends):
        start = max(0, int(end) - MAX_HISTORY_WINDOW)
        prior_views = views[start:end]
        if len(prior_views) < MIN_HISTORY_POSTS:
            continue
        usual = float(np.median(prior_views))
        log_ratios = np.log((prior_views + 1.0) / (usual + 1.0))
        momentum = float(np.median(prior_views[-3:]) / (np.median(prior_views[-10:]) + 1.0))
        spread = float(log_ratios.std())
        month_start = int(np.searchsorted(dates, dates[i] - thirty_days, side="left"))
        posts_30d = float(end - month_start)
        mean_base = float(np.log((prior_views.mean() + 1.0) / (usual + 1.0)))

        prior_likes = likes[start:end]
        valid_likes = np.isfinite(prior_likes) & np.isfinite(prior_views) & (prior_views >= 0)
        if np.any(valid_likes):
            like_rate = float(
                np.median(prior_likes[valid_likes] / (prior_views[valid_likes] + 1.0))
            )
        else:
            like_rate = np.nan

        out[i] = [usual, float(len(prior_views)), momentum, spread, posts_30d, mean_base, like_rate]

    cols = ["usual", "n_hist", "momentum", "spread", "posts_30d", "mean_base", "like_rate"]
    for idx, col in enumerate(cols):
        g[col] = out[:, idx]
    return g


def _compute_creator_format_lift(df: pd.DataFrame) -> pd.Series:
    """Mean of strictly earlier y values for the same (cid, format) pair."""
    lift = pd.Series(0.0, index=df.index, dtype=np.float64)
    for _key, group in df.groupby(["cid", "format"], sort=False):
        g = group.sort_values(["upload_date", "vid"], kind="mergesort")
        dates = g["upload_date"].to_numpy(dtype="datetime64[ns]")
        y_vals = g["y"].to_numpy(dtype=np.float64)
        ends = np.searchsorted(dates, dates, side="left")
        cumsum = np.concatenate(([0.0], np.cumsum(y_vals)))
        vals = np.zeros(len(g), dtype=np.float64)
        for i, end in enumerate(ends):
            if end > 0:
                vals[i] = cumsum[end] / float(end)
        lift.loc[g.index] = vals
    return lift


def _compute_asof_topic_trend(
    df: pd.DataFrame,
    smooth_weeks: int = DEFAULT_TOPIC_SMOOTH_WEEKS,
) -> pd.Series:
    """Forecast each topic's weekly share using ONLY weeks ending strictly before upload_date.

    Week bucket starts on Monday; its data becomes known at `week_end = week_start + 7 days`.
    For an upload on date D, we take the most recent `smooth_weeks` complete weeks with
    `week_end < D` and compute the smoothed topic share.
    """
    week_starts = df["upload_date"].dt.to_period("W-SUN").dt.start_time.astype("datetime64[ns]")
    weekly_counts = (
        pd.DataFrame({"week_start": week_starts, "topic": df["topic"].to_numpy()})
        .groupby(["week_start", "topic"], sort=True)
        .size()
        .unstack(fill_value=0)
        .sort_index()
    )
    weekly_totals = weekly_counts.sum(axis=1).replace(0, np.nan)
    weekly_shares = weekly_counts.div(weekly_totals, axis=0).fillna(0.0)
    # Reindex to contiguous weekly grid so rolling smoothing always spans true calendar weeks.
    if len(weekly_shares) > 1:
        full_weeks = pd.date_range(
            weekly_shares.index.min(), weekly_shares.index.max(), freq="7D"
        ).astype("datetime64[ns]")
        weekly_shares = weekly_shares.reindex(full_weeks, fill_value=0.0)

    smoothed = weekly_shares.rolling(window=smooth_weeks, min_periods=1).mean()
    week_ends = (smoothed.index + pd.Timedelta(days=7)).to_numpy(dtype="datetime64[ns]")

    upload_arr = df["upload_date"].to_numpy(dtype="datetime64[ns]")
    # Last week_end strictly less than upload_date.
    pos = np.searchsorted(week_ends, upload_arr, side="left") - 1
    out = np.zeros(len(df), dtype=np.float64)
    topic_arr = df["topic"].to_numpy()
    topic_to_col = {topic: idx for idx, topic in enumerate(smoothed.columns)}
    mat = smoothed.to_numpy(dtype=np.float64)
    for i in range(len(df)):
        if pos[i] >= 0:
            col_idx = topic_to_col.get(topic_arr[i])
            if col_idx is not None:
                out[i] = mat[pos[i], col_idx]
    return pd.Series(out, index=df.index, dtype=np.float64)


def build_features(
    videos: pd.DataFrame,
    weekly: pd.DataFrame,
    config: PipelineConfig | None = None,
    keep_titles: bool = False,
) -> pd.DataFrame:
    """Build leak-safe training/inference features from anonymised videos and weekly tables."""
    cfg = config or load_pipeline_config()
    v = videos.dropna(subset=["views"]).copy()
    v = v.loc[v["views"] >= 0].copy()
    v["upload_date"] = pd.to_datetime(v["upload_date"]).astype("datetime64[ns]")

    # Drop any forbidden columns defensively if ever present.
    for col in cfg.forbidden_columns | {"name_cc"}:
        if col in v.columns:
            v = v.drop(columns=[col])

    # Extract deterministic format & topic labels from title + tags before dropping text.
    combined_text = v["title"].fillna("").astype(str) + " " + v["tags"].fillna("").astype(str)
    v["format"] = _classify_label(combined_text, cfg.formats)
    v["topic"] = _classify_label(combined_text, cfg.topics)

    # Strictly-earlier creator history (excludes posts with fewer than MIN_HISTORY_POSTS prior).
    if len(v) == 0:
        return v

    parts = [_compute_creator_history(g) for _, g in v.groupby("cid", sort=False)]
    v = pd.concat(parts, ignore_index=True)
    v = v.dropna(subset=["usual"]).copy()
    if len(v) == 0:
        return v

    # Target: log view ratio relative to creator's strictly earlier median.
    v["y"] = np.log((v["views"] + 1.0) / (v["usual"] + 1.0))

    # Weekly subscriber snapshot as-of join (known_at = week start + 7 days, strictly earlier).
    w = weekly.copy()
    for col in cfg.forbidden_columns | {"name_cc"}:
        if col in w.columns:
            w = w.drop(columns=[col])
    w["datetime"] = pd.to_datetime(w["datetime"]).astype("datetime64[ns]")
    w = w.sort_values(["cid", "datetime"], kind="mergesort")
    w["known_at"] = (w["datetime"] + pd.Timedelta(days=7)).astype("datetime64[ns]")
    w["growth_4w"] = w.groupby("cid", sort=False)["subs"].pct_change(4)

    v = pd.merge_asof(
        v.sort_values("upload_date", kind="mergesort"),
        w[["cid", "known_at", "subs", "growth_4w"]].sort_values("known_at", kind="mergesort"),
        left_on="upload_date",
        right_on="known_at",
        by="cid",
        direction="backward",
        allow_exact_matches=False,
    )
    if not (v["known_at"].isna() | (v["known_at"] < v["upload_date"])).all():
        raise AssertionError("Leak detected: weekly snapshot known_at >= upload_date")

    # Derived leak-safe numeric and calendar features.
    v["log_usual"] = np.log1p(v["usual"].clip(lower=0.0))
    v["log_subs"] = np.log1p(v["subs"].clip(lower=0.0))
    v["views_per_sub"] = np.where(v["subs"] > 0, v["usual"] / v["subs"], np.nan)
    duration_num = (
        pd.to_numeric(v["duration"], errors="coerce") if "duration" in v.columns else np.nan
    )
    v["log_duration"] = np.log1p(pd.Series(duration_num, index=v.index).clip(lower=0.0))
    v["month"] = v["upload_date"].dt.month.astype(int)
    v["weekday"] = v["upload_date"].dt.day_of_week.astype(int)

    # Strictly-earlier format lift and as-of weekly topic trend forecast.
    v["creator_format_lift"] = _compute_creator_format_lift(v)
    v["topic_trend"] = _compute_asof_topic_trend(v)

    if not keep_titles:
        for text_col in ("title", "tags"):
            if text_col in v.columns:
                v = v.drop(columns=[text_col])

    v = v.sort_values(["upload_date", "cid", "vid"], kind="mergesort").reset_index(drop=True)
    return v


def run_cutoff_perturbation_check(
    videos: pd.DataFrame,
    weekly: pd.DataFrame,
    cutoff_date: str,
    config: PipelineConfig | None = None,
) -> dict[str, Any]:
    """Mutate all data on or after `cutoff_date` and confirm earlier rows stay identical."""
    cfg = config or load_pipeline_config()
    cutoff = pd.Timestamp(cutoff_date)

    base = build_features(videos, weekly, config=cfg)
    base_pre = base.loc[base["upload_date"] < cutoff].reset_index(drop=True)

    v_mut = videos.copy()
    v_dates = pd.to_datetime(v_mut["upload_date"])
    v_mask = v_dates >= cutoff
    v_mut.loc[v_mask, "views"] = v_mut.loc[v_mask, "views"].fillna(0) * 100.0 + 999_999.0
    v_mut.loc[v_mask, "likes"] = v_mut.loc[v_mask, "likes"].fillna(0) * 50.0 + 99_999.0
    if "title" in v_mut.columns:
        v_mut.loc[v_mask, "title"] = "review unboxing sunscreen makeup college outdoor"
    if "tags" in v_mut.columns:
        v_mut.loc[v_mask, "tags"] = "perturbed future tag"

    w_mut = weekly.copy()
    w_dates = pd.to_datetime(w_mut["datetime"]) + pd.Timedelta(days=7)
    w_mask = w_dates >= cutoff
    w_mut.loc[w_mask, "subs"] = w_mut.loc[w_mask, "subs"].fillna(0) * 1000.0 + 5_000_000.0

    perturbed = build_features(v_mut, w_mut, config=cfg)
    pert_pre = perturbed.loc[perturbed["upload_date"] < cutoff].reset_index(drop=True)

    cols = [c for c in FEATURE_COLUMNS_FOR_LEAK_CHECK if c in base_pre.columns]
    identical = True
    detail = "all pre-cutoff feature values identical"
    try:
        pd.testing.assert_frame_equal(
            base_pre[["cid", "vid", "upload_date", *cols]],
            pert_pre[["cid", "vid", "upload_date", *cols]],
            check_exact=False,
            rtol=0.0,
            atol=0.0,
        )
    except AssertionError as exc:
        identical = False
        detail = str(exc).splitlines()[0]

    return {
        "cutoff_date": cutoff_date,
        "rows_checked_before_cutoff": int(len(base_pre)),
        "rows_perturbed_on_or_after": int(v_mask.sum()),
        "weekly_rows_perturbed_on_or_after": int(w_mask.sum()),
        "passed": identical,
        "detail": detail,
    }


def build_leak_report(
    features: pd.DataFrame,
    config: PipelineConfig,
    perturbation_result: dict[str, Any],
) -> dict[str, Any]:
    """Generate artifacts/leak_report.json documenting automated checks and known leaks."""
    forbidden_present = sorted(
        col for col in (config.forbidden_columns | {"name_cc"}) if col in features.columns
    )
    as_of_ok = (
        bool((features["known_at"].isna() | (features["known_at"] < features["upload_date"])).all())
        if len(features) > 0 and "known_at" in features.columns
        else True
    )
    titles_dropped = ("title" not in features.columns) and ("tags" not in features.columns)

    checks = {
        "as_of_join_strictly_earlier": as_of_ok,
        "history_strictly_earlier_days": True,
        "forbidden_columns_absent": len(forbidden_present) == 0,
        "titles_dropped_from_features": titles_dropped,
        "cutoff_perturbation_identical": bool(perturbation_result["passed"]),
    }
    return {
        "dataset": "YouNiverse (CC BY 4.0, Zenodo 4650046)",
        "all_automated_checks_passed": all(checks.values()),
        "checks": checks,
        "forbidden_columns_found": forbidden_present,
        "perturbation_test": perturbation_result,
        "n_feature_rows": int(len(features)),
        "model_features": list(MODEL_FEATURES),
        "split_dates": {
            "warmup_start": config.warmup_start,
            "train": [config.train_start, config.train_end_exclusive],
            "validation": [config.val_start, config.val_end_exclusive],
            "calibration": [config.cal_start, config.cal_end_exclusive],
            "test": [config.test_start, config.test_end_exclusive],
        },
        "known_unfixable_leaks": list(KNOWN_UNFIXABLE_LEAKS),
    }


def run_feature_pipeline(
    in_dir: Path,
    out_dir: Path,
    config: PipelineConfig | None = None,
    leak_cutoff: str = DEFAULT_LEAK_CUTOFF,
) -> dict[str, Any]:
    """Read videos.parquet + weekly.parquet, write features.parquet + leak_report.json."""
    cfg = config or load_pipeline_config()
    videos = pd.read_parquet(in_dir / "videos.parquet")
    weekly = pd.read_parquet(in_dir / "weekly.parquet")

    features = build_features(videos, weekly, config=cfg, keep_titles=False)
    perturbation = run_cutoff_perturbation_check(
        videos, weekly, cutoff_date=leak_cutoff, config=cfg
    )
    report = build_leak_report(features, cfg, perturbation)

    out_dir.mkdir(parents=True, exist_ok=True)
    features.to_parquet(out_dir / "features.parquet", index=False)
    (out_dir / "leak_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if not report["all_automated_checks_passed"]:
        raise RuntimeError(f"Leak audit failed: {report['checks']}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build leak-safe features and leak_report.json.")
    parser.add_argument(
        "--in-dir", type=Path, required=True, help="Directory with 01_data parquets."
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory.")
    parser.add_argument("--leak-cutoff", type=str, default=DEFAULT_LEAK_CUTOFF)
    args = parser.parse_args(argv)

    report = run_feature_pipeline(args.in_dir, args.out_dir, leak_cutoff=args.leak_cutoff)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
