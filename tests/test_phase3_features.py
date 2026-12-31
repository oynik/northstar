"""Phase 3 leak-safety tests: same-day exclusion, as-of lag, and cutoff perturbation."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipeline.config import load_pipeline_config
from pipeline.features import (
    build_features,
    run_cutoff_perturbation_check,
    run_feature_pipeline,
)


def _synthetic_dataset() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build two creators spanning 2018-10 through 2019-02 with same-day uploads."""
    dates_a = [
        "2018-10-01",
        "2018-10-08",
        "2018-10-15",
        "2018-10-22",
        "2018-10-29",
        "2018-11-12",
        "2018-11-12",  # Same-day pair!
        "2018-12-10",
        "2019-01-05",
        "2019-01-20",
    ]
    rows: list[dict] = []
    for i, d in enumerate(dates_a):
        rows.append(
            {
                "cid": "anon_a",
                "vid": f"va_{i:02d}",
                "upload_date": d,
                "category": "Howto & Style",
                "title": "Sunscreen review" if i % 2 == 0 else "Makeup tutorial",
                "tags": "skincare spf" if i % 2 == 0 else "beauty",
                "duration": 400.0 + i * 10,
                "views": 10_000.0 + i * 500.0 + (500_000.0 if i == 6 else 0.0),
                "likes": 500.0 + i * 25.0,
                "sponsored": False,
            }
        )
    dates_b = [
        "2018-10-03",
        "2018-10-10",
        "2018-10-17",
        "2018-10-24",
        "2018-10-31",
        "2018-11-20",
        "2019-01-08",
    ]
    for i, d in enumerate(dates_b):
        rows.append(
            {
                "cid": "anon_b",
                "vid": f"vb_{i:02d}",
                "upload_date": d,
                "category": "People & Blogs",
                "title": "College dorm vlog",
                "tags": "college student",
                "duration": 600.0,
                "views": 20_000.0 + i * 1_000.0,
                "likes": 1_200.0 + i * 40.0,
                "sponsored": i == 5,
            }
        )

    videos = pd.DataFrame(rows)
    weekly_dates = pd.date_range("2018-09-02", "2019-01-27", freq="7D")
    weekly_rows = []
    for cid, base_subs in (("anon_a", 50_000.0), ("anon_b", 80_000.0)):
        for j, dt in enumerate(weekly_dates):
            weekly_rows.append(
                {
                    "cid": cid,
                    "datetime": dt,
                    "subs": base_subs + j * 1_000.0,
                    "views": base_subs * 10.0,
                    "subscribers_cc": 9_999_999.0,
                    "subscriber_rank_sb": 1.0,
                }
            )
    weekly = pd.DataFrame(weekly_rows)
    return videos, weekly


def test_same_day_uploads_never_leak_into_each_other() -> None:
    videos, weekly = _synthetic_dataset()
    feat = build_features(videos, weekly)

    pair = feat.loc[feat["vid"].isin(["va_05", "va_06"])].sort_values("vid")
    assert len(pair) == 2
    # Exact same strictly-earlier history window -> identical usual, n_hist, momentum, lift.
    for col in ("usual", "n_hist", "momentum", "spread", "posts_30d", "creator_format_lift"):
        assert pair.iloc[0][col] == pytest.approx(pair.iloc[1][col], abs=0.0)

    # Next post (va_07) DOES see both earlier uploads.
    va_07 = feat.loc[feat["vid"] == "va_07"].iloc[0]
    assert va_07["n_hist"] == 7.0


def test_weekly_as_of_join_is_strictly_earlier() -> None:
    videos, weekly = _synthetic_dataset()
    feat = build_features(videos, weekly)
    assert (feat["known_at"].isna() | (feat["known_at"] < feat["upload_date"])).all()

    # Edge case: week ending ON upload_date must NOT match that upload.
    # 2018-11-05 + 7 days == 2018-11-12 (same date as va_05 and va_06).
    exact_week = pd.DataFrame(
        [
            {
                "cid": "anon_a",
                "datetime": pd.Timestamp("2018-11-05"),
                "subs": 777_777.0,
                "views": 1.0,
            }
        ]
    )
    feat_edge = build_features(videos, exact_week)
    va_05 = feat_edge.loc[feat_edge["vid"] == "va_05"].iloc[0]
    assert pd.isna(va_05["known_at"])
    assert np.isnan(va_05["subs"])


def test_cutoff_perturbation_leaves_all_prior_features_identical() -> None:
    videos, weekly = _synthetic_dataset()
    result = run_cutoff_perturbation_check(videos, weekly, cutoff_date="2019-01-01")
    assert result["rows_checked_before_cutoff"] > 0
    assert result["rows_perturbed_on_or_after"] > 0
    assert result["passed"] is True, result["detail"]


def test_feature_pipeline_writes_parquet_and_leak_report(tmp_path: Path) -> None:
    videos, weekly = _synthetic_dataset()
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir(parents=True)
    videos.to_parquet(in_dir / "videos.parquet", index=False)
    weekly.to_parquet(in_dir / "weekly.parquet", index=False)

    cfg = load_pipeline_config()
    report = run_feature_pipeline(in_dir, out_dir, config=cfg, leak_cutoff="2019-01-01")

    assert report["all_automated_checks_passed"] is True
    assert report["checks"]["cutoff_perturbation_identical"] is True
    assert report["checks"]["forbidden_columns_absent"] is True
    assert report["checks"]["titles_dropped_from_features"] is True
    assert any(leak["id"] == "late_crawl_history_views" for leak in report["known_unfixable_leaks"])

    saved_features = pd.read_parquet(out_dir / "features.parquet")
    assert "title" not in saved_features.columns
    assert "tags" not in saved_features.columns
    assert "subscribers_cc" not in saved_features.columns
    assert "subscriber_rank_sb" not in saved_features.columns

    saved_report = json.loads((out_dir / "leak_report.json").read_text(encoding="utf-8"))
    assert saved_report["all_automated_checks_passed"] is True


def test_notebook_02_features_is_valid_json_and_ast() -> None:
    nb_path = Path(__file__).resolve().parent.parent / "notebooks" / "02_features.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    for cell in nb["cells"]:
        if cell["cell_type"] == "code":
            ast.parse("".join(cell["source"]))
