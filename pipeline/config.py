"""Domain configuration and official YouNiverse dataset manifest for the offline pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "domain" / "creators.yaml"

ZENODO_BASE_URL = "https://zenodo.org/records/4650046/files"

# Official MD5 checksums from Zenodo record 4650046 (only these 3 tables are allowed).
ALLOWED_YOUNIVERSE_FILES: dict[str, dict[str, Any]] = {
    "df_channels_en.tsv.gz": {
        "md5": "aa4d90892aeaae40089b5825c87607c8",
        "approx_size_mb": 6.0,
    },
    "df_timeseries_en.tsv.gz": {
        "md5": "689cf552e2a2c906ab7e41c01b2a8627",
        "approx_size_mb": 571.1,
    },
    "yt_metadata_en.jsonl.gz": {
        "md5": "0514b2ee52ffaa2c9c27c539038feb60",
        "approx_size_mb": 13926.4,
    },
}


@dataclass(frozen=True)
class PipelineConfig:
    """Typed view of domain/creators.yaml used across pipeline scripts."""

    warmup_start: str
    train_start: str
    train_end_exclusive: str
    val_start: str
    val_end_exclusive: str
    cal_start: str
    cal_end_exclusive: str
    test_start: str
    test_end_exclusive: str
    keep_categories: frozenset[str]
    max_channels: int
    forbidden_columns: frozenset[str]
    formats: dict[str, tuple[str, ...]]
    topics: dict[str, tuple[str, ...]]
    brand_safety_keywords: tuple[str, ...]


def load_pipeline_config(path: Path = DEFAULT_CONFIG_PATH) -> PipelineConfig:
    """Load and validate pipeline settings from domain/creators.yaml."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    dataset = raw["dataset"]
    splits = dataset["splits"]

    return PipelineConfig(
        warmup_start=str(dataset["warmup_start"]),
        train_start=str(splits["train_start"]),
        train_end_exclusive=str(splits["train_end_exclusive"]),
        val_start=str(splits["val_start"]),
        val_end_exclusive=str(splits["val_end_exclusive"]),
        cal_start=str(splits["cal_start"]),
        cal_end_exclusive=str(splits["cal_end_exclusive"]),
        test_start=str(splits["test_start"]),
        test_end_exclusive=str(splits["test_end_exclusive"]),
        keep_categories=frozenset(str(c) for c in dataset["keep_categories"]),
        max_channels=int(dataset["max_channels"]),
        forbidden_columns=frozenset(str(c) for c in dataset["forbidden_columns"]),
        formats={k: tuple(str(kw).lower() for kw in v) for k, v in raw["formats"].items()},
        topics={k: tuple(str(kw).lower() for kw in v) for k, v in raw["topics"].items()},
        brand_safety_keywords=tuple(str(kw).lower() for kw in raw["brand_safety_keywords"]),
    )
