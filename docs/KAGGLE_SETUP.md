# Kaggle Setup & Phase 2 Data Runbook

The raw YouNiverse dataset (`yt_metadata_en.jsonl.gz` is 13.6 GB) runs **offline on Kaggle**, never on local laptops or Render.

## One-time Kaggle setup (manual)

1. Create a Kaggle account and complete phone/identity verification.
2. Generate a secret salt locally (do **not** save it in Git or `.env`):
   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Store the generated value in a password manager and in Kaggle **Add-ons → Secrets** as `HASH_SALT`.
3. Create a **private** Kaggle notebook by uploading [`notebooks/01_data.ipynb`](../notebooks/01_data.ipynb).
4. Configure notebook settings:
   - **Internet:** On
   - **Accelerator:** None (CPU only)
   - **Add-ons → Secrets:** Enable `HASH_SALT`
5. Click **Save Version → Save & Run All (Commit)**. (Sessions allow up to 12 hours; large raw `.gz` files stay in `/kaggle/tmp/raw` outside the 20 GB `/kaggle/working` limit.)

## Official checksums (Zenodo record `4650046`)

| File | Size | MD5 |
| --- | --- | --- |
| `df_channels_en.tsv.gz` | 6.0 MB | `aa4d90892aeaae40089b5825c87607c8` |
| `df_timeseries_en.tsv.gz` | 571.1 MB | `689cf552e2a2c906ab7e41c01b2a8627` |
| `yt_metadata_en.jsonl.gz` | 13.6 GB | `0514b2ee52ffaa2c9c27c539038feb60` |

Do not download any other files from the Zenodo record.

## Phase 2 gate checklist

- All 3 MD5 checksums print `[ok]` with exact matches.
- `data_summary.json` reports counts of `skincare`, `beauty`, `college_life`, and `outdoor` creators with uploads strictly before `2019-04-01`.
- If `beauty` or `college_life` creator counts are too low (`< 30`), widen `keep_categories` or raise `max_channels` in `domain/creators.yaml` and re-run `01_data`.
- Attach the private `01_data` output (`videos.parquet`, `weekly.parquet`) as input to `02_features` in Phase 3. **Never** download raw titles or raw IDs into this repo.

## Running the pipeline scripts locally (on mini/test files)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-pipeline.txt
.\.venv\Scripts\python.exe -m pipeline.download --raw-dir data\raw --verify-only
$env:HASH_SALT = "your-local-test-salt"
.\.venv\Scripts\python.exe -m pipeline.filter --raw-dir data\raw --out-dir data\processed
```
