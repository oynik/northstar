"""Four-quantile LightGBM training pipeline (P10, P25, P50, P90) for Phase 4.

Trains strictly offline on the fixed temporal split from domain/creators.yaml:
- Train:       2016-01-01 <= upload_date < 2018-10-01
- Validation:  2018-10-01 <= upload_date < 2019-01-01 (early stopping only)
- Calibration: 2019-01-01 <= upload_date < 2019-04-01 (conformal CQ only)
- Test:        2019-04-01 <= upload_date < 2019-07-01 (reported once; never tune on it)

Never tune on test. LightGBM is training/export only and is NOT shipped in the live API.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from pipeline.config import PipelineConfig, load_pipeline_config

QUANTILES: tuple[float, ...] = (0.1, 0.25, 0.5, 0.9)
FEATURE_COLS: tuple[str, ...] = (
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
CATEGORICAL_COLS: tuple[str, ...] = ("format", "topic")


@dataclass(frozen=True)
class TemporalSplits:
    """Fixed chronological dataset partitions."""

    train: pd.DataFrame
    val: pd.DataFrame
    cal: pd.DataFrame
    test: pd.DataFrame


def fit_category_vocab(train_df: pd.DataFrame) -> dict[str, list[str]]:
    """Fit categorical vocabularies on training data ONLY (never inspect val/cal/test)."""
    vocab: dict[str, list[str]] = {}
    for col in CATEGORICAL_COLS:
        values = sorted(train_df[col].fillna("other").astype(str).unique().tolist())
        if "other" not in values:
            values.append("other")
        vocab[col] = values
    return vocab


def apply_category_vocab(df: pd.DataFrame, vocab: dict[str, list[str]]) -> pd.DataFrame:
    """Apply a training-fit categorical vocabulary, mapping unseen values to 'other'."""
    out = df.copy()
    for col in CATEGORICAL_COLS:
        allowed = vocab[col]
        raw = out[col].fillna("other").astype(str)
        mapped = raw.where(raw.isin(allowed), "other")
        out[col] = pd.Categorical(mapped, categories=allowed)
    return out


def split_temporal(df: pd.DataFrame, config: PipelineConfig | None = None) -> TemporalSplits:
    """Partition features strictly using the fixed split dates in domain/creators.yaml."""
    cfg = config or load_pipeline_config()
    work = df.copy()
    work["upload_date"] = pd.to_datetime(work["upload_date"]).astype("datetime64[ns]")

    def _slice(start: str, end_exclusive: str) -> pd.DataFrame:
        mask = (work["upload_date"] >= pd.Timestamp(start)) & (
            work["upload_date"] < pd.Timestamp(end_exclusive)
        )
        return work.loc[mask].reset_index(drop=True)

    return TemporalSplits(
        train=_slice(cfg.train_start, cfg.train_end_exclusive),
        val=_slice(cfg.val_start, cfg.val_end_exclusive),
        cal=_slice(cfg.cal_start, cfg.cal_end_exclusive),
        test=_slice(cfg.test_start, cfg.test_end_exclusive),
    )


def default_lgb_params(
    alpha: float,
    min_data_in_leaf: int = 100,
    seed: int = 42,
) -> dict[str, Any]:
    """Deterministic CPU LightGBM quantile parameters from the implementation plan."""
    return {
        "objective": "quantile",
        "alpha": float(alpha),
        "metric": "quantile",
        "learning_rate": 0.03,
        "num_leaves": 31,
        "min_data_in_leaf": int(min_data_in_leaf),
        "feature_fraction": 0.8,
        "seed": int(seed),
        "deterministic": True,
        "force_row_wise": True,
        "verbose": -1,
    }


def train_quantile_models(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    quantiles: tuple[float, ...] = QUANTILES,
    num_boost_round: int = 3000,
    early_stopping_rounds: int = 100,
    min_data_in_leaf: int = 100,
    seed: int = 42,
    out_dir: Path | None = None,
) -> tuple[dict[float, lgb.Booster], dict[str, list[str]]]:
    """Train one deterministic LightGBM quantile model per alpha with validation early stop."""
    vocab = fit_category_vocab(train_df)
    tr = apply_category_vocab(train_df, vocab)
    va = apply_category_vocab(val_df, vocab)

    models: dict[float, lgb.Booster] = {}
    for q in quantiles:
        params = default_lgb_params(alpha=q, min_data_in_leaf=min_data_in_leaf, seed=seed)
        dtrain = lgb.Dataset(
            tr[list(FEATURE_COLS)],
            label=tr["y"].to_numpy(dtype=np.float64),
            categorical_feature=list(CATEGORICAL_COLS),
            free_raw_data=False,
        )
        dval = lgb.Dataset(
            va[list(FEATURE_COLS)],
            label=va["y"].to_numpy(dtype=np.float64),
            reference=dtrain,
            free_raw_data=False,
        )
        booster = lgb.train(
            params,
            dtrain,
            num_boost_round=num_boost_round,
            valid_sets=[dval],
            callbacks=[lgb.early_stopping(stopping_rounds=early_stopping_rounds, verbose=False)],
        )
        models[q] = booster
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            booster.save_model(str(out_dir / f"lgb_q{int(round(q * 100))}.txt"))

    if out_dir is not None:
        (out_dir / "category_vocab.json").write_text(json.dumps(vocab, indent=2), encoding="utf-8")

    return models, vocab


def predict_quantiles(
    models: dict[float, lgb.Booster],
    df: pd.DataFrame,
    vocab: dict[str, list[str]],
    quantiles: tuple[float, ...] = QUANTILES,
) -> np.ndarray:
    """Predict quantiles and sort along axis=1 to prevent quantile crossing."""
    prepared = apply_category_vocab(df, vocab)
    x = prepared[list(FEATURE_COLS)]
    raw = np.column_stack([models[q].predict(x) for q in quantiles])
    return np.sort(raw, axis=1)
