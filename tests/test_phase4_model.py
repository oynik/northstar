"""Phase 4 tests: temporal splits, 4-quantile LightGBM, conformal CQ, export & privacy."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.calibrate import (
    bootstrap_mae_gain,
    build_llm_baseline_sample,
    compute_conformal_q,
)
from pipeline.config import load_pipeline_config
from pipeline.export import run_train_eval_export
from pipeline.train import FEATURE_COLS, QUANTILES, split_temporal


def _synthetic_features(seed: int = 7) -> pd.DataFrame:
    """Create synthetic feature rows spanning all four fixed split windows."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    date_ranges = [
        pd.date_range("2016-06-01", "2018-09-20", periods=80),  # train
        pd.date_range("2018-10-05", "2018-12-20", periods=24),  # val
        pd.date_range("2019-01-05", "2019-03-25", periods=24),  # cal
        pd.date_range("2019-04-05", "2019-06-20", periods=24),  # test
    ]
    cids = [f"anon_{i:02d}" for i in range(6)]
    formats = ["tutorial", "review", "unboxing", "other"]
    topics = ["skincare", "beauty", "college_life", "outdoor"]

    idx = 0
    for dates in date_ranges:
        for dt in dates:
            cid = cids[idx % len(cids)]
            momentum = float(rng.uniform(0.7, 1.4))
            usual = float(rng.uniform(5_000, 80_000))
            subs = float(usual * rng.uniform(2.0, 6.0))
            fmt = formats[idx % len(formats)]
            topic = topics[idx % len(topics)]
            noise = float(rng.normal(0.0, 0.2))
            y = 0.5 * (momentum - 1.0) + noise
            views = max(0.0, np.exp(y) * (usual + 1.0) - 1.0)
            rows.append(
                {
                    "cid": cid,
                    "vid": f"v_{idx:04d}",
                    "upload_date": dt,
                    "category": "Howto & Style",
                    "views": views,
                    "likes": views * 0.05,
                    "sponsored": (idx % 7 == 0),
                    "usual": usual,
                    "n_hist": float(rng.integers(5, 21)),
                    "momentum": momentum,
                    "spread": float(rng.uniform(0.1, 0.6)),
                    "posts_30d": float(rng.integers(1, 8)),
                    "mean_base": float(rng.normal(0.0, 0.1)),
                    "like_rate": float(rng.uniform(0.02, 0.08)),
                    "subs": subs,
                    "growth_4w": float(rng.normal(0.02, 0.05)),
                    "log_usual": float(np.log1p(usual)),
                    "log_subs": float(np.log1p(subs)),
                    "views_per_sub": usual / subs,
                    "log_duration": float(np.log1p(rng.uniform(180, 900))),
                    "format": fmt,
                    "topic": topic,
                    "creator_format_lift": float(rng.normal(0.0, 0.1)),
                    "topic_trend": float(rng.uniform(0.1, 0.4)),
                    "month": int(dt.month),
                    "weekday": int(dt.day_of_week),
                    "y": y,
                }
            )
            idx += 1
    return pd.DataFrame(rows)


def test_fixed_temporal_splits_do_not_overlap() -> None:
    df = _synthetic_features()
    cfg = load_pipeline_config()
    splits = split_temporal(df, config=cfg)

    assert len(splits.train) == 80
    assert len(splits.val) == 24
    assert len(splits.cal) == 24
    assert len(splits.test) == 24
    assert splits.train["upload_date"].max() < splits.val["upload_date"].min()
    assert splits.val["upload_date"].max() < splits.cal["upload_date"].min()
    assert splits.cal["upload_date"].max() < splits.test["upload_date"].min()


def test_conformal_q_and_cluster_bootstrap() -> None:
    preds = np.array(
        [
            [-0.2, -0.1, 0.0, 0.2],
            [-0.1, 0.0, 0.1, 0.2],
            [-0.3, -0.1, 0.0, 0.1],
            [-0.2, -0.05, 0.0, 0.2],
            [-0.2, -0.1, 0.0, 0.3],
        ]
    )
    y = np.array([0.0, 0.5, -0.5, 0.1, 0.0])
    cq = compute_conformal_q(preds, y, target_coverage=0.8)
    assert cq >= 0.0

    cids = np.array(["a", "a", "b", "b", "c"])
    err_model = np.array([0.1, 0.2, 0.1, 0.1, 0.2])
    err_base = np.array([0.3, 0.3, 0.3, 0.3, 0.3])
    boot = bootstrap_mae_gain(cids, err_model, err_base, n_resamples=200, seed=42)
    assert boot["mean"] > 0.0
    assert boot["ci_low_95"] <= boot["mean"] <= boot["ci_high_95"]
    assert boot["n_creators"] == 3


def test_end_to_end_train_calibrate_export_and_privacy(tmp_path: Path) -> None:
    df = _synthetic_features()
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "artifacts"
    in_dir.mkdir(parents=True)
    df.to_parquet(in_dir / "features.parquet", index=False)
    (in_dir / "leak_report.json").write_text(
        json.dumps({"all_automated_checks_passed": True}), encoding="utf-8"
    )

    report = run_train_eval_export(
        in_dir=in_dir,
        out_dir=out_dir,
        min_data_in_leaf=5,
        num_boost_round=50,
        early_stopping_rounds=10,
        n_bootstrap=100,
        seed=42,
    )

    assert len(QUANTILES) == 4
    assert 0.25 in QUANTILES
    for q in (10, 25, 50, 90):
        assert (out_dir / "models" / f"lgb_q{q}.txt").is_file()

    assert (out_dir / "eval_report.json").is_file()
    assert (out_dir / "leak_report.json").is_file()
    assert (out_dir / "model_card.md").is_file()

    assert 0.0 <= report["coverage"] <= 1.0
    assert set(report["pinball"]) == {"p10", "p25", "p50", "p90"}
    assert "lightgbm_version" in report
    assert "breakdowns" in report

    candidates = pd.read_parquet(out_dir / "candidates.parquet")
    actuals = pd.read_parquet(out_dir / "actuals.parquet")
    assert len(candidates) > 0
    assert len(actuals) > 0
    assert (candidates["code"].str.match(r"^C-\d{3}$")).all()
    assert (candidates["p10_views"] <= candidates["p25_views"]).all()
    assert (candidates["p25_views"] <= candidates["p50_views"]).all()
    assert (candidates["p50_views"] <= candidates["p90_views"]).all()
    assert "title" not in candidates.columns
    assert "tags" not in candidates.columns
    assert "title" not in actuals.columns

    # SHAP top factors JSON parses cleanly.
    parsed_factors = json.loads(candidates.iloc[0]["top_factors_json"])
    assert len(parsed_factors) == 3
    assert set(parsed_factors[0]) == {"feature", "contribution"}

    # LLM baseline sample contains safe features only.
    llm_sample = build_llm_baseline_sample(df, n_samples=10, seed=42)
    assert len(llm_sample) == 10
    assert "cid" not in llm_sample.columns
    assert "title" not in llm_sample.columns
    assert set(FEATURE_COLS).issubset(set(llm_sample.columns))


def test_notebook_03_train_is_valid_json_and_ast() -> None:
    nb_path = Path(__file__).resolve().parent.parent / "notebooks" / "03_train.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    for cell in nb["cells"]:
        if cell["cell_type"] == "code":
            ast.parse("".join(cell["source"]))
