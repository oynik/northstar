# Leakage prevention rules

These rules govern every script and notebook in `pipeline/`, `core/`, `agents/`, and `tests/`.

1. **Channel pool first, all videos second**: Select channels from `df_channels_en.tsv.gz` by category first, then keep *all* videos uploaded by those channels so a creator's usual baseline is not distorted by category filtering.
2. **Warm-up window**: Load uploads from `2015-01-01` as history warm-up; train only from `2016-01-01`.
3. **Strictly earlier dates**: For every rolling/historical feature (`usual`, `n_hist`, `momentum`, `spread`, `posts_30d`, `mean_base`, `creator_format_lift`), use `side="left"` on `upload_date` so same-day uploads never leak into each other.
4. **Weekly snapshot lag**: Weekly subscriber snapshots add `known_at = datetime + 7 days` and join via `pd.merge_asof(..., left_on="upload_date", right_on="known_at", by="cid", allow_exact_matches=False)`. Assert `known_at.isna() | (known_at < upload_date)`.
5. **As-of topic trends**: `topic_trend` must be computed using only weeks strictly before the post's upload date (seasonal naive or smoothing) — never fit once across all weeks.
6. **Forbidden columns**: Never use `subscribers_cc` or `subscriber_rank_sb`.
7. **Fixed time splits** (do not change without explicit approval):
   - Train: `2016-01-01` to `2018-09-30` (inclusive; `< 2018-10-01`)
   - Validation: `2018-10-01` to `2018-12-31` (`< 2019-01-01`)
   - Calibration (conformal only): `2019-01-01` to `2019-03-31` (`< 2019-04-01`)
   - Test (report once; never tune on it): `2019-04-01` to `2019-06-30` (`< 2019-07-01`)
8. **Automated gate**: Perturb all rows on or after a cut-off date and assert that features on earlier rows are byte-for-byte identical. Write results and known unfixable leaks (e.g. historical view counts collected in late 2019) to `artifacts/leak_report.json`.
9. **Privacy**: Anonymise channel and video IDs using HMAC-SHA256 with `HASH_SALT` from Kaggle Secrets. Titles stay in private Kaggle output and are never shipped in `artifacts/` or committed to Git.
