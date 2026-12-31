"""Streaming YouNiverse filter and HMAC-SHA256 anonymiser (Phase 2).

Key corrections from docs/IMPLEMENTATION_PLAN.md:
1. Choose channels by category FIRST from df_channels_en.tsv.gz, then keep ALL their videos
   so a creator's "usual" baseline is never distorted by video-level category filtering.
2. Load videos starting from 2015-01-01 as warm-up history (training begins 2016-01-01).
3. Anonymise channel_id and display_id with HMAC-SHA256 using HASH_SALT (no hardcoded salt).
4. Never write raw channel IDs, channel names, or forbidden columns (subscribers_cc,
   subscriber_rank_sb) into outputs or summary JSON.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.config import PipelineConfig, load_pipeline_config

SPONSOR_RE = re.compile(r"sponsored by|paid partnership|#ad\b", re.IGNORECASE)
PRE_LAUNCH_CUTOFF = "2019-04-01"
DEFAULT_BATCH_SIZE = 200_000
DEFAULT_SEED = 42
MIN_NICHE_CREATORS_WARN = 30

VIDEO_SCHEMA = pa.schema(
    [
        ("cid", pa.string()),
        ("vid", pa.string()),
        ("upload_date", pa.string()),
        ("category", pa.string()),
        ("title", pa.string()),
        ("tags", pa.string()),
        ("duration", pa.float64()),
        ("views", pa.float64()),
        ("likes", pa.float64()),
        ("sponsored", pa.bool_()),
    ]
)


def anonymise_id(raw_id: str, salt: bytes) -> str:
    """Return the first 16 lowercase hex chars of HMAC-SHA256(salt, raw_id)."""
    if not salt:
        raise ValueError("HASH_SALT must be non-empty.")
    return hmac.new(salt, raw_id.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def get_hash_salt(explicit: str | None = None) -> bytes:
    """Read HASH_SALT from explicit argument or environment (never use a default)."""
    value = explicit if explicit is not None else os.environ.get("HASH_SALT", "")
    if not value or not value.strip():
        raise ValueError(
            "HASH_SALT is required. Set it in Kaggle Secrets or your environment "
            "(never commit it to Git)."
        )
    return value.strip().encode("utf-8")


def _to_float_or_none(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


def _match_topics(text_lower: str, topics: dict[str, tuple[str, ...]]) -> list[str]:
    matched: list[str] = []
    for topic, keywords in topics.items():
        if any(kw in text_lower for kw in keywords):
            matched.append(topic)
    return matched


def select_channel_pool(
    channels_path: Path,
    keep_categories: frozenset[str],
    max_channels: int,
    seed: int = DEFAULT_SEED,
) -> set[str]:
    """Select channel IDs by category first, sorted before deterministic sampling."""
    channels = pd.read_csv(channels_path, sep="\t", usecols=["channel", "category_cc"])
    eligible = channels.loc[channels["category_cc"].isin(keep_categories), "channel"].dropna()
    eligible = eligible.astype(str).drop_duplicates().sort_values().reset_index(drop=True)
    if len(eligible) > max_channels:
        eligible = eligible.sample(n=max_channels, random_state=seed)
    return set(eligible.tolist())


def filter_videos(
    metadata_path: Path,
    out_videos_path: Path,
    channel_pool: set[str],
    salt: bytes,
    warmup_start: str,
    topics: dict[str, tuple[str, ...]],
    pre_launch_cutoff: str = PRE_LAUNCH_CUTOFF,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> dict[str, Any]:
    """Stream yt_metadata_en.jsonl.gz line-by-line into anonymised videos.parquet."""
    out_videos_path.parent.mkdir(parents=True, exist_ok=True)
    writer = pq.ParquetWriter(out_videos_path, VIDEO_SCHEMA)

    rows: list[dict[str, Any]] = []
    n_scanned = 0
    n_kept = 0
    n_sponsored = 0
    min_date: str | None = None
    max_date: str | None = None
    active_cids_before_cutoff: set[str] = set()
    niche_cids_before_cutoff: dict[str, set[str]] = {t: set() for t in topics}
    category_counts: dict[str, int] = {}

    try:
        with gzip.open(metadata_path, "rt", encoding="utf-8") as handle:
            for line in handle:
                n_scanned += 1
                v = json.loads(line)
                upload_date = str(v.get("upload_date") or "")[:10]
                channel_id = v.get("channel_id")
                if channel_id not in channel_pool or not upload_date or upload_date < warmup_start:
                    continue

                display_id = str(v.get("display_id") or "")
                cid = anonymise_id(str(channel_id), salt)
                vid = anonymise_id(display_id, salt)
                category = str(v.get("categories") or "")
                title = str(v.get("title") or "")
                tags_raw = v.get("tags")
                tags = json.dumps(tags_raw) if isinstance(tags_raw, list) else str(tags_raw or "")
                description = str(v.get("description") or "")
                sponsored = bool(SPONSOR_RE.search(description))

                rows.append(
                    {
                        "cid": cid,
                        "vid": vid,
                        "upload_date": upload_date,
                        "category": category,
                        "title": title,
                        "tags": tags,
                        "duration": _to_float_or_none(v.get("duration")),
                        "views": _to_float_or_none(v.get("view_count")),
                        "likes": _to_float_or_none(v.get("like_count")),
                        "sponsored": sponsored,
                    }
                )
                n_kept += 1
                if sponsored:
                    n_sponsored += 1
                category_counts[category] = category_counts.get(category, 0) + 1
                if min_date is None or upload_date < min_date:
                    min_date = upload_date
                if max_date is None or upload_date > max_date:
                    max_date = upload_date

                if upload_date < pre_launch_cutoff:
                    active_cids_before_cutoff.add(cid)
                    combined = f"{title} {tags}".lower()
                    for topic in _match_topics(combined, topics):
                        niche_cids_before_cutoff[topic].add(cid)

                if len(rows) >= batch_size:
                    writer.write_table(pa.Table.from_pylist(rows, schema=VIDEO_SCHEMA))
                    rows = []

        if rows:
            writer.write_table(pa.Table.from_pylist(rows, schema=VIDEO_SCHEMA))
    finally:
        writer.close()

    niche_counts = {topic: len(cids) for topic, cids in niche_cids_before_cutoff.items()}
    low_coverage = [
        topic for topic, count in niche_counts.items() if count < MIN_NICHE_CREATORS_WARN
    ]
    return {
        "videos_scanned": n_scanned,
        "videos_kept": n_kept,
        "sponsored_videos": n_sponsored,
        "sponsored_rate": round(n_sponsored / n_kept, 6) if n_kept else 0.0,
        "min_upload_date": min_date,
        "max_upload_date": max_date,
        "pre_launch_cutoff": pre_launch_cutoff,
        "active_creators_before_cutoff": len(active_cids_before_cutoff),
        "niche_creators_before_cutoff": niche_counts,
        "low_coverage_niches": low_coverage,
        "video_categories": category_counts,
    }


def filter_weekly_timeseries(
    timeseries_path: Path,
    out_weekly_path: Path,
    channel_pool: set[str],
    salt: bytes,
    forbidden_columns: frozenset[str] = frozenset(),
) -> int:
    """Filter df_timeseries_en.tsv.gz to the channel pool and anonymise channel IDs."""
    ts = pd.read_csv(timeseries_path, sep="\t", parse_dates=["datetime"])
    ts = ts.loc[ts["channel"].isin(channel_pool)].copy()
    ts["cid"] = ts.pop("channel").astype(str).map(lambda c: anonymise_id(c, salt))

    for col in forbidden_columns:
        if col in ts.columns:
            ts = ts.drop(columns=[col])

    # Place anonymised ID first for readability; never include raw channel names/IDs.
    ordered = ["cid"] + [col for col in ts.columns if col != "cid"]
    ts = ts[ordered]

    out_weekly_path.parent.mkdir(parents=True, exist_ok=True)
    ts.to_parquet(out_weekly_path, index=False)
    return len(ts)


def run_filter_pipeline(
    raw_dir: Path,
    out_dir: Path,
    config: PipelineConfig | None = None,
    salt: bytes | None = None,
    seed: int = DEFAULT_SEED,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> dict[str, Any]:
    """Run the full Phase 2 filter & anonymise step and write data_summary.json."""
    cfg = config or load_pipeline_config()
    resolved_salt = salt if salt is not None else get_hash_salt()

    channels_path = raw_dir / "df_channels_en.tsv.gz"
    metadata_path = raw_dir / "yt_metadata_en.jsonl.gz"
    timeseries_path = raw_dir / "df_timeseries_en.tsv.gz"

    pool = select_channel_pool(
        channels_path=channels_path,
        keep_categories=cfg.keep_categories,
        max_channels=cfg.max_channels,
        seed=seed,
    )
    video_stats = filter_videos(
        metadata_path=metadata_path,
        out_videos_path=out_dir / "videos.parquet",
        channel_pool=pool,
        salt=resolved_salt,
        warmup_start=cfg.warmup_start,
        topics=cfg.topics,
        pre_launch_cutoff=cfg.test_start,
        batch_size=batch_size,
    )
    weekly_rows = filter_weekly_timeseries(
        timeseries_path=timeseries_path,
        out_weekly_path=out_dir / "weekly.parquet",
        channel_pool=pool,
        salt=resolved_salt,
        forbidden_columns=cfg.forbidden_columns,
    )

    summary = {
        "dataset": "YouNiverse (CC BY 4.0, Zenodo 4650046)",
        "warmup_start": cfg.warmup_start,
        "keep_categories": sorted(cfg.keep_categories),
        "max_channels": cfg.max_channels,
        "channels_selected": len(pool),
        "weekly_rows_kept": weekly_rows,
        "titles_shipped": False,
        "raw_ids_shipped": False,
        **video_stats,
    }
    summary_path = out_dir / "data_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Filter and anonymise YouNiverse raw files.")
    parser.add_argument("--raw-dir", type=Path, required=True, help="Directory with raw .gz files.")
    parser.add_argument("--out-dir", type=Path, required=True, help="Private output directory.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    args = parser.parse_args(argv)

    summary = run_filter_pipeline(
        raw_dir=args.raw_dir,
        out_dir=args.out_dir,
        seed=args.seed,
        batch_size=args.batch_size,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
