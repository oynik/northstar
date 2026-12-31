"""Phase 2 tests on synthetic mini-datasets verifying filtering, checksums, and privacy."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from pipeline.config import ALLOWED_YOUNIVERSE_FILES, load_pipeline_config
from pipeline.download import download_youniverse, md5_file, verify_raw_files
from pipeline.filter import anonymise_id, get_hash_salt, run_filter_pipeline


def _write_synthetic_youniverse(raw_dir: Path) -> dict[str, str]:
    """Create tiny valid YouNiverse-shaped .gz files for offline unit testing."""
    raw_dir.mkdir(parents=True, exist_ok=True)

    channels = pd.DataFrame(
        [
            {"channel": "UC_RAW_BEAUTY_1", "category_cc": "Howto & Style"},
            {"channel": "UC_RAW_STUDENT_2", "category_cc": "People & Blogs"},
            {"channel": "UC_RAW_EXCLUDED_3", "category_cc": "Gaming"},
        ]
    )
    channels.to_csv(raw_dir / "df_channels_en.tsv.gz", sep="\t", index=False, compression="gzip")

    posts = [
        # Pre-2015 video should be excluded (before warm-up).
        {
            "channel_id": "UC_RAW_BEAUTY_1",
            "display_id": "VID_OLD_0",
            "upload_date": "2014-12-31",
            "categories": "Howto & Style",
            "title": "Old sunscreen test",
            "description": "",
            "tags": ["sunscreen"],
            "duration": 300,
            "view_count": 1000,
            "like_count": 50,
        },
        # Warm-up 2015 post in an off-category MUST be kept because channel is in pool.
        {
            "channel_id": "UC_RAW_BEAUTY_1",
            "display_id": "VID_KEEP_1",
            "upload_date": "2015-06-15",
            "categories": "Entertainment",
            "title": "Makeup haul & sunscreen review",
            "description": "This video is sponsored by ExampleBrand",
            "tags": ["beauty", "spf"],
            "duration": 600,
            "view_count": 25000,
            "like_count": 1200,
        },
        # Post after 2019-04-01 stays in parquet, excluded from pre-launch active count.
        {
            "channel_id": "UC_RAW_BEAUTY_1",
            "display_id": "VID_LATE_2",
            "upload_date": "2019-04-10",
            "categories": "Howto & Style",
            "title": "Spring skincare",
            "description": "#ad check link",
            "tags": ["skincare"],
            "duration": 420,
            "view_count": 30000,
            "like_count": 1500,
        },
        # Student-life creator upload before cutoff.
        {
            "channel_id": "UC_RAW_STUDENT_2",
            "display_id": "VID_KEEP_3",
            "upload_date": "2018-09-01",
            "categories": "People & Blogs",
            "title": "College dorm tour & study routine",
            "description": "Organic vlog, no sponsorship here.",
            "tags": ["college", "student"],
            "duration": 500,
            "view_count": 18000,
            "like_count": 900,
        },
        # Excluded category channel must be dropped.
        {
            "channel_id": "UC_RAW_EXCLUDED_3",
            "display_id": "VID_DROP_4",
            "upload_date": "2018-09-01",
            "categories": "Gaming",
            "title": "Gameplay stream",
            "description": "",
            "tags": ["gaming"],
            "duration": 900,
            "view_count": 50000,
            "like_count": 2000,
        },
    ]
    with gzip.open(raw_dir / "yt_metadata_en.jsonl.gz", "wt", encoding="utf-8") as fh:
        for post in posts:
            fh.write(json.dumps(post) + "\n")

    weekly = pd.DataFrame(
        [
            {
                "channel": "UC_RAW_BEAUTY_1",
                "datetime": "2018-08-26",
                "views": 100000,
                "subs": 50000,
                "subscribers_cc": 999999,
                "subscriber_rank_sb": 12,
            },
            {
                "channel": "UC_RAW_STUDENT_2",
                "datetime": "2018-08-26",
                "views": 60000,
                "subs": 30000,
                "subscribers_cc": 888888,
                "subscriber_rank_sb": 50,
            },
            {
                "channel": "UC_RAW_EXCLUDED_3",
                "datetime": "2018-08-26",
                "views": 200000,
                "subs": 70000,
                "subscribers_cc": 777777,
                "subscriber_rank_sb": 5,
            },
        ]
    )
    weekly.to_csv(raw_dir / "df_timeseries_en.tsv.gz", sep="\t", index=False, compression="gzip")

    return {
        "beauty": "UC_RAW_BEAUTY_1",
        "student": "UC_RAW_STUDENT_2",
        "excluded": "UC_RAW_EXCLUDED_3",
    }


def test_allowed_manifest_has_exact_three_tables() -> None:
    assert set(ALLOWED_YOUNIVERSE_FILES) == {
        "df_channels_en.tsv.gz",
        "df_timeseries_en.tsv.gz",
        "yt_metadata_en.jsonl.gz",
    }
    assert ALLOWED_YOUNIVERSE_FILES["df_channels_en.tsv.gz"]["md5"] == (
        "aa4d90892aeaae40089b5825c87607c8"
    )
    assert ALLOWED_YOUNIVERSE_FILES["df_timeseries_en.tsv.gz"]["md5"] == (
        "689cf552e2a2c906ab7e41c01b2a8627"
    )
    assert ALLOWED_YOUNIVERSE_FILES["yt_metadata_en.jsonl.gz"]["md5"] == (
        "0514b2ee52ffaa2c9c27c539038feb60"
    )


def test_download_refuses_disallowed_file_and_verifies_md5(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="allowed YouNiverse tables"):
        download_youniverse(tmp_path, filenames=["num_comments.tsv.gz"], verify_only=True)

    sample = tmp_path / "df_channels_en.tsv.gz"
    sample.write_bytes(b"not-the-real-file")
    assert md5_file(sample) == hashlib.md5(b"not-the-real-file", usedforsecurity=False).hexdigest()

    results = verify_raw_files(tmp_path, filenames=["df_channels_en.tsv.gz"])
    assert results["df_channels_en.tsv.gz"]["status"] == "mismatch"


def test_hash_salt_is_required_and_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HASH_SALT", raising=False)
    with pytest.raises(ValueError, match="HASH_SALT is required"):
        get_hash_salt()

    salt = b"unit-test-secret-salt"
    h1 = anonymise_id("UC_RAW_TEST", salt)
    h2 = anonymise_id("UC_RAW_TEST", salt)
    assert h1 == h2
    assert len(h1) == 16
    assert h1 != anonymise_id("UC_RAW_TEST", b"different-salt")


def test_filter_pipeline_channel_first_warmup_and_privacy(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "out"
    raw_ids = _write_synthetic_youniverse(raw_dir)
    salt = b"test-salt-for-phase-2"
    cfg = load_pipeline_config()

    summary = run_filter_pipeline(
        raw_dir=raw_dir,
        out_dir=out_dir,
        config=cfg,
        salt=salt,
        batch_size=2,
    )

    videos = pd.read_parquet(out_dir / "videos.parquet")
    weekly = pd.read_parquet(out_dir / "weekly.parquet")

    # 3 videos kept: 2015 off-category Entertainment post + 2019 skincare + 2018 student vlog.
    assert len(videos) == 3
    assert set(videos["category"]) == {"Entertainment", "Howto & Style", "People & Blogs"}
    assert (videos["upload_date"] >= "2015-01-01").all()
    assert int(videos["sponsored"].sum()) == 2

    # Raw IDs and forbidden columns must NEVER appear in outputs or summary JSON.
    summary_text = (out_dir / "data_summary.json").read_text(encoding="utf-8")
    for raw_id in raw_ids.values():
        assert raw_id not in set(videos["cid"])
        assert raw_id not in set(weekly["cid"])
        assert raw_id not in summary_text
    assert "VID_KEEP_1" not in set(videos["vid"])
    assert "subscribers_cc" not in weekly.columns
    assert "subscriber_rank_sb" not in weekly.columns
    assert len(weekly) == 2

    # Niche coverage strictly before 2019-04-01.
    assert summary["channels_selected"] == 2
    assert summary["active_creators_before_cutoff"] == 2
    assert summary["niche_creators_before_cutoff"]["beauty"] == 1
    assert summary["niche_creators_before_cutoff"]["skincare"] == 1
    assert summary["niche_creators_before_cutoff"]["college_life"] == 1
    assert summary["titles_shipped"] is False
    assert summary["raw_ids_shipped"] is False


def test_kaggle_notebook_is_valid_json_without_secrets() -> None:
    nb_path = Path(__file__).resolve().parent.parent / "notebooks" / "01_data.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    source = "\n".join("".join(cell.get("source", [])) for cell in nb["cells"])
    assert "HASH_SALT" in source
    assert "aa4d90892aeaae40089b5825c87607c8" in source
    assert "689cf552e2a2c906ab7e41c01b2a8627" in source
    assert "0514b2ee52ffaa2c9c27c539038feb60" in source
    assert "2015-01-01" in source
