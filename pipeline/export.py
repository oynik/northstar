"""Export privacy-safe app artifacts for Phase 4 (candidates, actuals, model card).

Outputs written to `out_dir` (must hold NO titles, tags, names, raw IDs, or ID mapping):
- candidates.parquet: each creator's latest state strictly before 2019-04-01, predicted
  across formats and topics, with anonymous display codes (C-001, C-002, ...), calibrated
  P10/P25/P50/P90 view forecasts, historical like_rate, and top-3 SHAP drivers.
- actuals.parquet: real later uploads (2019-04-01 <= upload_date < 2019-07-01), loaded
  only by fast-forward.
- eval_report.json: measured test metrics and bootstrap CIs.
- model_card.md: factual model card populated strictly from eval_report.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from pipeline.calibrate import evaluate_models, log_ratio_to_views, save_eval_report
from pipeline.config import PipelineConfig, load_pipeline_config
from pipeline.train import (
    FEATURE_COLS,
    QUANTILES,
    apply_category_vocab,
    predict_quantiles,
    split_temporal,
    train_quantile_models,
)

FORBIDDEN_ARTIFACT_COLS = frozenset(
    {"title", "tags", "name_cc", "subscribers_cc", "subscriber_rank_sb", "channel_id", "display_id"}
)


def _assert_artifact_privacy(df: pd.DataFrame, name: str) -> None:
    leaked = sorted(col for col in FORBIDDEN_ARTIFACT_COLS if col in df.columns)
    if leaked:
        raise AssertionError(f"Privacy violation in {name}: forbidden columns {leaked}")


def _extract_top_shap_factors(
    booster: lgb.Booster,
    prepared_x: pd.DataFrame,
    top_k: int = 3,
) -> list[str]:
    """Extract top-k absolute SHAP drivers from LightGBM pred_contrib=True as JSON strings."""
    contrib = booster.predict(prepared_x, pred_contrib=True)
    # Last column is the bias/expected value term.
    feat_contrib = contrib[:, :-1]
    names = list(prepared_x.columns)
    encoded: list[str] = []
    for row in feat_contrib:
        order = np.argsort(np.abs(row))[::-1][:top_k]
        drivers = [
            {"feature": names[int(i)], "contribution": round(float(row[int(i)]), 4)} for i in order
        ]
        encoded.append(json.dumps(drivers))
    return encoded


def export_candidates_and_actuals(
    features_df: pd.DataFrame,
    models: dict[float, lgb.Booster],
    vocab: dict[str, list[str]],
    cq: float,
    out_dir: Path,
    config: PipelineConfig | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Export candidates.parquet (as of 2019-04-01) and actuals.parquet (later test posts)."""
    cfg = config or load_pipeline_config()
    work = features_df.copy()
    work["upload_date"] = pd.to_datetime(work["upload_date"]).astype("datetime64[ns]")
    cutoff = pd.Timestamp(cfg.test_start)
    test_end = pd.Timestamp(cfg.test_end_exclusive)

    # Candidate pool is defined strictly from activity BEFORE cutoff (no future-aware pool!).
    pre = work.loc[work["upload_date"] < cutoff].sort_values(
        ["cid", "upload_date", "vid"], kind="mergesort"
    )
    latest = pre.groupby("cid", sort=True, as_index=False).tail(1).reset_index(drop=True)
    latest["code"] = [f"C-{i + 1:03d}" for i in range(len(latest))]
    cid_to_code = dict(zip(latest["cid"], latest["code"], strict=True))

    formats = list(vocab["format"])
    topics = list(vocab["topic"])

    grid_rows: list[pd.DataFrame] = []
    for fmt in formats:
        for topic in topics:
            chunk = latest.copy()
            chunk["format"] = fmt
            chunk["topic"] = topic
            grid_rows.append(chunk)
    grid = pd.concat(grid_rows, ignore_index=True)

    preds = predict_quantiles(models, grid, vocab, quantiles=QUANTILES)
    usual = grid["usual"].to_numpy(dtype=np.float64)
    p10_y = preds[:, 0] - cq
    p25_y = preds[:, 1]
    p50_y = preds[:, 2]
    p90_y = preds[:, 3] + cq

    prepared_x = apply_category_vocab(grid, vocab)[list(FEATURE_COLS)]
    top_factors = _extract_top_shap_factors(models[0.5], prepared_x, top_k=3)

    candidates = pd.DataFrame(
        {
            "code": grid["code"].to_numpy(),
            "as_of_date": cfg.test_start,
            "last_upload_date": grid["upload_date"].dt.strftime("%Y-%m-%d").to_numpy(),
            "format": grid["format"].astype(str).to_numpy(),
            "topic": grid["topic"].astype(str).to_numpy(),
            "usual_views": usual,
            "subs": grid["subs"].to_numpy(dtype=np.float64),
            "growth_4w": grid["growth_4w"].to_numpy(dtype=np.float64),
            "momentum": grid["momentum"].to_numpy(dtype=np.float64),
            "spread": grid["spread"].to_numpy(dtype=np.float64),
            "posts_30d": grid["posts_30d"].to_numpy(dtype=np.float64),
            "n_hist": grid["n_hist"].to_numpy(dtype=np.float64),
            "like_rate": grid["like_rate"].to_numpy(dtype=np.float64),
            "p10_views": log_ratio_to_views(p10_y, usual),
            "p25_views": log_ratio_to_views(p25_y, usual),
            "p50_views": log_ratio_to_views(p50_y, usual),
            "p90_views": log_ratio_to_views(p90_y, usual),
            "conformal_q": float(cq),
            "top_factors_json": top_factors,
        }
    )
    _assert_artifact_privacy(candidates, "candidates.parquet")

    # Actual later posts for fast-forward ONLY (only for known pre-cutoff candidates).
    later = work.loc[(work["upload_date"] >= cutoff) & (work["upload_date"] < test_end)].copy()
    later = later.loc[later["cid"].isin(cid_to_code)].copy()
    actuals = pd.DataFrame(
        {
            "code": later["cid"].map(cid_to_code).to_numpy(),
            "upload_date": later["upload_date"].dt.strftime("%Y-%m-%d").to_numpy(),
            "format": later["format"].astype(str).to_numpy(),
            "topic": later["topic"].astype(str).to_numpy(),
            "views": later["views"].to_numpy(dtype=np.float64),
            "likes": later["likes"].to_numpy(dtype=np.float64)
            if "likes" in later.columns
            else np.nan,
            "sponsored": later["sponsored"].astype(bool).to_numpy()
            if "sponsored" in later.columns
            else False,
        }
    ).reset_index(drop=True)
    _assert_artifact_privacy(actuals, "actuals.parquet")

    out_dir.mkdir(parents=True, exist_ok=True)
    candidates.to_parquet(out_dir / "candidates.parquet", index=False)
    actuals.to_parquet(out_dir / "actuals.parquet", index=False)
    return candidates, actuals


def render_model_card(report: dict[str, Any], config: PipelineConfig) -> str:
    """Render factual model_card.md strictly from measured eval_report values."""
    spearman = f"{report['spearman_views']:.4f}" if report["spearman_views"] is not None else "n/a"
    b_med = report["bootstrap_gain_over_recent_median"]
    b_mean = report["bootstrap_gain_over_recent_mean"]
    return "\n".join(
        [
            "# Northstar Model Card",
            "",
            "- **Dataset:** YouNiverse (CC BY 4.0, Zenodo record `4650046`)",
            f"- **LightGBM version (training only):** `{report['lightgbm_version']}`",
            "- **Quantiles trained:** `P10`, `P25` (play safer), `P50`, `P90`",
            f"- **Conformal margin (`CQ`, target {int(report['target_coverage'] * 100)}%):** "
            f"`{report['Q']:.4f}`",
            "",
            "## Fixed temporal splits",
            "",
            f"- Train: `{config.train_start}` to `< {config.train_end_exclusive}` "
            f"(`n={report['n_train']}`)",
            f"- Validation: `{config.val_start}` to `< {config.val_end_exclusive}`",
            f"- Calibration: `{config.cal_start}` to `< {config.cal_end_exclusive}` "
            f"(`n={report['n_cal']}`)",
            f"- Test (reported once): `{config.test_start}` to `< {config.test_end_exclusive}` "
            f"(`n={report['n_test']}`)",
            "",
            "## Test metrics (log view ratio `y`)",
            "",
            f"- Model MAE (`P50`): `{report['mae_model']:.4f}`",
            f"- Recent-median baseline MAE: `{report['mae_recent_median']:.4f}` "
            f"(gain: `{b_med['mean']:.4f}`, 95% CI `[{b_med['ci_low_95']:.4f}, "
            f"{b_med['ci_high_95']:.4f}]`)",
            f"- Recent-mean baseline MAE: `{report['mae_recent_mean']:.4f}` "
            f"(gain: `{b_mean['mean']:.4f}`, 95% CI `[{b_mean['ci_low_95']:.4f}, "
            f"{b_mean['ci_high_95']:.4f}]`)",
            f"- Interval coverage (`[P10 - CQ, P90 + CQ]`): `{report['coverage']:.4f}`",
            f"- Median interval width: `{report['median_width']:.4f}`",
            f"- Spearman rank correlation (views): `{spearman}`",
            f"- Pinball loss: `P10={report['pinball']['p10']:.4f}`, "
            f"`P25={report['pinball']['p25']:.4f}`, "
            f"`P50={report['pinball']['p50']:.4f}`, "
            f"`P90={report['pinball']['p90']:.4f}`",
            "",
            "## Known limits",
            "",
            "- Historical view/like counts were collected in Oct–Nov 2019 (late crawl).",
            "- English-language YouTube channels >10k subs; no country or demographics column.",
            "- Sponsorship prices are not observed in YouNiverse and are labelled `SIMULATED`.",
            "- Outputs reflect organic upload performance, not causal sponsorship lift.",
            "",
        ]
    )


def run_train_eval_export(
    in_dir: Path,
    out_dir: Path,
    config: PipelineConfig | None = None,
    min_data_in_leaf: int = 100,
    num_boost_round: int = 3000,
    early_stopping_rounds: int = 100,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """End-to-end Phase 4 runner: train -> calibrate -> test once -> export artifacts."""
    cfg = config or load_pipeline_config()
    df = pd.read_parquet(in_dir / "features.parquet")
    splits = split_temporal(df, config=cfg)

    models, vocab = train_quantile_models(
        splits.train,
        splits.val,
        num_boost_round=num_boost_round,
        early_stopping_rounds=early_stopping_rounds,
        min_data_in_leaf=min_data_in_leaf,
        seed=seed,
        out_dir=out_dir / "models",
    )
    report = evaluate_models(
        models=models,
        vocab=vocab,
        train_df=splits.train,
        cal_df=splits.cal,
        test_df=splits.test,
        n_bootstrap=n_bootstrap,
        seed=seed,
    )
    save_eval_report(report, out_dir / "eval_report.json")
    export_candidates_and_actuals(
        features_df=df,
        models=models,
        vocab=vocab,
        cq=float(report["Q"]),
        out_dir=out_dir,
        config=cfg,
    )
    (out_dir / "model_card.md").write_text(render_model_card(report, cfg), encoding="utf-8")

    # Copy leak_report.json forward when present.
    leak_src = in_dir / "leak_report.json"
    if leak_src.is_file():
        (out_dir / "leak_report.json").write_text(
            leak_src.read_text(encoding="utf-8"), encoding="utf-8"
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train, calibrate, test, and export artifacts.")
    parser.add_argument("--in-dir", type=Path, required=True, help="Directory with 02_features.")
    parser.add_argument("--out-dir", type=Path, required=True, help="Artifact output directory.")
    parser.add_argument("--min-data-in-leaf", type=int, default=100)
    parser.add_argument("--n-bootstrap", type=int, default=1000)
    args = parser.parse_args(argv)

    report = run_train_eval_export(
        args.in_dir,
        args.out_dir,
        min_data_in_leaf=args.min_data_in_leaf,
        n_bootstrap=args.n_bootstrap,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
