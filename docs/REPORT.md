# Northstar (Spend It Right) — Technical Report

> **Team / Leader / College:** *[Fill in before expo submission]*
> **Pitch:** *Others tell you whom to pick; we show what you give up, how sure we are, and how the plan can break.*
> **Dataset:** YouNiverse, CC BY 4.0 (Zenodo record `4650046`) · **Live pricing:** `SIMULATED`

---

## Page 1 — Problem, Architecture & Real vs Simulated

### Problem
Brand managers commit creator budgets *before* knowing whether posts will perform. Relying on follower counts rewards legacy creators whose recent attention has faded, misses rising creators, ignores expiring topics, and hides uncertainty. Northstar turns a single sentence and budget into an auditable creator spending plan a manager can question, change, stress-test, and approve.

### System Architecture

```mermaid
flowchart LR
  subgraph Offline ["Offline pipeline (Kaggle CPU)"]
    A["YouNiverse raw files\n(14.2 GB compressed)"] --> B["01_data: channel-first filter\n+ HMAC-SHA256 anonymise"]
    B --> C["02_features: strictly-earlier\nas-of features + leak audit"]
    C --> D["03_train: 4 LightGBM quantiles\n+ conformal CQ + test once"]
  end
  D --> E["artifacts/\n(2.9 MB, no titles/raw IDs)"]
  subgraph Live ["Live stateless app"]
    F["Next.js + TypeScript\n(Vercel)"] <--> G["FastAPI + PuLP/CBC\n(Render Docker)"]
    G <--> H["Optional LLM router\n(DEMO_OFFLINE=1 fallback)"]
  end
  E --> G
```

The API is stateless and requires **no LightGBM** at runtime because predictions, SHAP drivers, and actuals are precomputed. The LLM may only classify into 6 Pydantic-validated tools (`set_budget`, `set_goal`, `why_not`, `add_exclusion`, `explain`, `approve`) and write `{{fN}}` placeholders filled from the numeric ledger.

### Real vs Simulated

| Component | Status | Label / Source |
| --- | --- | --- |
| Posts, views, likes, upload dates, weekly subscribers | **Real** | YouNiverse (`DATA`) |
| Quantile view forecasts (`P10`, `P25`, `P50`, `P90`), SHAP drivers | **Real trained** | LightGBM 4.6.0 (`MODEL`) |
| Sponsorship prices (`followers`, `views`, `mixed`) | **Simulated** | `SIMULATED` (calibrated to 5–10 posts / ₹10L) |
| Manager quote overrides, budget, goal choices | **Manager input** | `MANAGER` |
| Campaign briefs / demo prompt | **Illustrative** | Sunscreen launch example |

---

## Page 2 — Data, Licensing, Filtering, Time Split & Known Leaks

### Dataset & Filtering (`notebooks/01_data.ipynb`)
- **Source:** YouNiverse (English-language YouTube, **CC BY 4.0**, Zenodo `4650046`).
- **Official tables downloaded & MD5-verified:** `df_channels_en.tsv.gz` (`aa4d9089…`), `df_timeseries_en.tsv.gz` (`689cf552…`), `yt_metadata_en.jsonl.gz` (`0514b2ee…`).
- **Channel-first rule:** Select up to `10,000` channels (`random_state=42`) from `{"Howto & Style", "People & Blogs", "Education", "Sports"}`, then retain **all** their uploads from `2015-01-01` onward (warm-up year so early-2016 posts have history).
- **Privacy:** Channel and video IDs are HMAC-SHA256 hashed (first 16 hex chars) with `HASH_SALT` stored solely in Kaggle Secrets. Video titles stay inside private Kaggle output and are never shipped in `artifacts/`.

**Measured Phase 2 counts (`artifacts/data_summary.json`):**
- Channels selected: **10,000** · Videos kept: **3,299,088** · Weekly rows: **1,334,813**
- Sponsored regex matches (`sponsored by|paid partnership|#ad\b`): **20,169** (`0.61%`)
- Active creators before `2019-04-01`: **9,848** (`skincare`: **1,800**, `beauty`: **5,149**, `college_life`: **6,856**, `outdoor`: **6,261`)
- `titles_shipped: false`, `raw_ids_shipped: false`

### Fixed Temporal Split (No Random Splitting)

| Split | Upload dates | Rows | Purpose |
| --- | --- | ---: | --- |
| Warm-up | `2015-01-01` – `2015-12-31` | *(history only)* | Populate prior uploads |
| Train | `2016-01-01` – `2018-09-30` | **1,953,077** | Fit models & category vocab |
| Validation | `2018-10-01` – `2018-12-31` | *(early stop)* | Early stopping only |
| Calibration | `2019-01-01` – `2019-03-31` | **230,192** | Conformal margin `CQ` only |
| Test | `2019-04-01` – `2019-06-30` | **222,545** | Reported once; never tuned on |

### Automated Leak Audit & Known Unfixable Leaks (`artifacts/leak_report.json`)
Executed on all **3,240,112** feature rows:
- `as_of_join_strictly_earlier`: **`true`** (`known_at = datetime + 7d`, `allow_exact_matches=False`)
- `history_strictly_earlier_days`: **`true`** (`np.searchsorted(d, d, side="left")`)
- `forbidden_columns_absent`: **`true`** (`subscribers_cc`, `subscriber_rank_sb`, `name_cc` dropped)
- `titles_dropped_from_features`: **`true`**
- `cutoff_perturbation_identical`: **`true`** (mutating all data ≥ `2019-01-01` left earlier rows bit-for-bit identical)

**Known leaks we cannot fully fix (disclosed honestly):**
1. Historical video view & like counts were crawled in Oct–Nov 2019, after `2019-04-01`. Log ratios reduce the age effect but cannot eliminate it.
2. Training target counts also reflect late-2019 accumulation. Ending test uploads on `2019-06-30` leaves ~4 months before the crawl.
3. Deleted/private videos are missing (survivorship bias).

---

## Page 3 — Target, Features, Model & Conformal Calibration

- **Target:** `y = log((views + 1) / (usual + 1))`, where `usual` is the median of up to 20 strictly earlier uploads (requiring at least 5 prior posts).
- **15 leak-safe features:** `log_usual`, `log_subs`, `views_per_sub`, `growth_4w`, `momentum`, `spread`, `posts_30d`, `n_hist`, `format` *(categorical)*, `topic` *(categorical)*, `log_duration`, `creator_format_lift`, `topic_trend` *(as-of smoothed weekly share)*, `month`, `weekday`. Categorical vocabularies are fit on training data only.
- **Model:** Four deterministic CPU **LightGBM `4.6.0`** quantile regressors (`alpha` ∈ `{0.10, 0.25, 0.50, 0.90}`, `learning_rate=0.03`, `num_leaves=31`, `min_data_in_leaf=100`, `feature_fraction=0.8`, `seed=42`). Adding `P25` powers the **"Play safer"** mode. Quantile outputs are sorted per row to eliminate crossing.
- **Split-conformal calibration:** On `230,192` calibration uploads, `s = max(P10 - y, y - P90)` at 80% target yielded **`CQ = -0.0166`**, meaning raw quantile predictions slightly over-covered on calibration and tightened slightly for test.
- **Exported runtime artifacts (`artifacts/`, 2.9 MB total):** `candidates.parquet` (`9,665` creators as of `2019-04-01`, `C-0001`–`C-9665`, top-3 SHAP drivers), `actuals.parquet` (`219,674` Apr–Jun 2019 uploads, fast-forward only), `eval_report.json`, `leak_report.json`, `model_card.md`, `data_summary.json`, `backtest_report.json`, and `sponsored_correlation.json`.

---

## Page 4 — Evaluation, Coverage & Plan Backtest

### Predictive Performance (Unseen Test: `n = 222,545` uploads, `8,408` creators)

| Metric | Value | Notes |
| --- | ---: | --- |
| Model MAE (`P50`, log ratio) | **`0.8228`** | Primary error metric |
| Recent-median baseline MAE | `0.8427` | Gain `+0.0200`, 95% cluster bootstrap CI **`[+0.0054, +0.0300]`** |
| Recent-mean baseline MAE | `1.1430` | Gain `+0.3202`, 95% cluster bootstrap CI **`[+0.2929, +0.3493]`** |
| **80% interval coverage** | **`79.45%`** (`0.7945`) | Target: `80.0%` |
| Median interval width (log scale) | `2.5431` | Honest wide ranges on noisy views |
| **Spearman rank correlation (views)** | **`0.8863`** | Ranking quality across creators |
| Pinball loss (`P10` / `P25` / `P50` / `P90`) | `0.1707` / `0.3098` / `0.4114` / `0.2207` | Lower is better |

The gain over the recent-median baseline is modest (`+0.0200` log-MAE) yet **statistically significant** across 8,408 creators (95% CI excludes zero). The gain over the recent-mean baseline is large (`+0.3202`).

### Out-of-Sample Campaign Plan Backtest (`2019-04-01` → `2019-06-30`)
80 top niche creators (`beauty`: 36, `outdoor`: 24, `college_life`: 14, `skincare`: 6), ₹10,00,000 budget, 40% cap, max 2 posts (`0.8×` second post), non-posting creators counted as **`0` actual views**:

| `SIMULATED` Price Model | Our MILP | Most Followed (capped) | Best Views / ₹ | Random |
| --- | ---: | ---: | ---: | ---: |
| `followers` (`a·subs^0.8`) | **28,278,301** | 2,851,073 | 23,405,659 | 12,185,716 |
| `views` (`b·usual`) | **6,979,092** | 2,876,479 | 1,931,747 | 6,479,628 |
| `mixed` (avg × lognormal) | 6,367,620 | 1,058,192 | **6,564,442** *(+3.1%)* | 1,662,362 |

Under `followers` and `views` pricing, our optimiser outperformed all three baselines on this snapshot. Under `mixed` pricing, `best_views_per_inr` edged out our MILP by **3.1%** — reported openly as a loss.

### Sponsored Correlation (Not Causal)
Across `219,674` Apr–Jun 2019 uploads (`1,707` sponsored-tagged vs `217,967` organic), the median log view-ratio difference is **`-0.0452`** (`× 0.9558`). Because sponsorships are not randomly assigned, this is reported purely as an observed correlation.

---

## Page 5 — Where It Fails, Limitations, Ethics & Next Steps

### Where It Fails & Honest Limits
1. **Single clean out-of-sample backtest date:** Only `2019-04-01` is strictly disjoint from training and calibration; expanding to rolling retrained backtest origins is future work.
2. **Mixed-pricing loss:** On noisy `mixed` prices, greedy `views_per_inr` beat our MILP by 3.1% on the single test snapshot.
3. **LLM baseline pending:** The deterministic sample builder is implemented (`pipeline/calibrate.py`), but the paid/API-keyed 300–500 post LLM baseline comparison has not yet been executed.
4. **Keyword topic noise:** Substring `"uni"` inflated `college_life` creator counts (`6,856`) in `01_data`; switching to word-boundary regex will sharpen niche targeting in a future re-run.
5. **Pre-2020 English sample:** YouNiverse covers English channels `>10k` subscribers ending in 2019 with no country or audience-demographics column. It makes **no claim** about India-specific live pricing or true nano creators.
6. **Organic uploads vs sponsored posts:** Fast-forward compares predictions to organic uploads because no sponsored-brief performance labels exist in YouNiverse.
7. **Not causal:** Outputs predict organic upload performance under explicit assumptions, not causal sponsorship lift.
8. **300-world stability runtime:** Running 300 live PuLP solves takes ~15–20s on a laptop CPU; precomputing snapshots reduces wait time under 3 seconds.

### Ethics, Privacy & Guardrails
- **Anonymised IDs only:** HMAC-SHA256 with `HASH_SALT` in Kaggle Secrets; display codes `C-0001`–`C-9665`; automated privacy scan confirms 0 raw channel IDs (`UC...`) or secrets in Git.
- **Non-accusatory auditor:** Every anomaly flag says **"worth checking"** with a robust z-score reason — never `"fake"`, `"fraud"`, or `"bot"`.
- **Number firewall:** Rejects unknown ledger IDs, stray digits outside creator codes, and number words (`double`, `half`, `twice`, `percent`, `lakh`).
- **Offline resilience:** Full plan → chat → approve → fast-forward journey runs with `DEMO_OFFLINE=1`.

### Next Steps
1. Run the fixed 300–500 post LLM baseline with temperature 0 and cached replies.
2. Tighten `college_life` topic matching to word boundaries and add rolling-origin retrained backtest dates.
3. Collect consented real creator rate cards and tracked promo-link conversions for a causal pilot.
4. Upgrade PuLP migration cleanly before PuLP 4.0 and add precomputed stability caches.
