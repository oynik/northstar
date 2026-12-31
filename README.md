# Northstar

Creator campaign budget co-pilot (**Spend It Right** implementation plan) that turns one sentence and a budget into an auditable creator plan a manager can question, change, stress-test, and approve.

> **Status:** Code complete across Phases 0–11 with real YouNiverse artifacts (`9,665` creators, `219,674` fast-forward actuals, `2.9 MB` total in `artifacts/`). Ready for final PR merges, Render/Vercel deploy, and `v1.0` tag.

## What makes Northstar different

Others tell you whom to pick; Northstar shows what you give up, how sure we are, and how the plan can break:

- **Why-not by re-solving** — force a creator in and measure exact views lost with a before/after diff.
- **Number firewall & clickable receipts** — every figure is badged `MODEL`, `DATA`, `MANAGER`, or `SIMULATED`; stray digits, number words, and unknown ledger IDs are rejected.
- **Price of caution** — exact goal-metric cost of safety rules and arbitration limits.
- **Ask only when it matters** — asks reach vs engagement only when the wrong choice loses ≥ 5%.
- **Fast-forward** — reveals real Apr–Jun 2019 organic uploads (`actuals.parquet`), misses included.
- **Plan stability** — 300 seeded re-solves across all 3 `SIMULATED` price models.
- **Flip points** — binary search on price and forecast until PuLP drops each chosen creator.
- **Leak audit panel** — displays verified timing checks (`3,240,112` rows) and known unfixable late-2019 crawl leaks from `artifacts/leak_report.json`.

## Measured results (YouNiverse, unseen Apr–Jun 2019 test)

| Metric | Measured value | Source |
| --- | ---: | --- |
| Channels / videos kept (`≥ 2015-01-01`) | `10,000` / `3,299,088` | [`artifacts/data_summary.json`](artifacts/data_summary.json) |
| Leak-safe feature rows (all 5 checks passed) | `3,240,112` | [`artifacts/leak_report.json`](artifacts/leak_report.json) |
| Train / Calibration / Test rows | `1,953,077` / `230,192` / `222,545` | [`artifacts/eval_report.json`](artifacts/eval_report.json) |
| Model MAE (`P50`, log ratio) | **`0.8228`** | [`artifacts/eval_report.json`](artifacts/eval_report.json) |
| Recent-median baseline MAE (95% bootstrap CI) | `0.8427` (gain `+0.0200`, `[+0.0054, +0.0300]`) | [`artifacts/eval_report.json`](artifacts/eval_report.json) |
| Recent-mean baseline MAE (95% bootstrap CI) | `1.1430` (gain `+0.3202`, `[+0.2929, +0.3493]`) | [`artifacts/eval_report.json`](artifacts/eval_report.json) |
| Split-conformal coverage (80% target, `CQ = -0.0166`) | **`79.45%`** (`0.7945`) | [`artifacts/eval_report.json`](artifacts/eval_report.json) |
| Spearman rank correlation (views) | **`0.8863`** | [`artifacts/eval_report.json`](artifacts/eval_report.json) |

### Out-of-sample plan backtest (`2019-04-01`, 80 niche creators, ₹10L, 40% cap)

| `SIMULATED` Price Model | Our MILP | Most Followed (capped) | Best Views / ₹ | Random |
| --- | ---: | ---: | ---: | ---: |
| `followers` | **28,278,301** | 2,851,073 | 23,405,659 | 12,185,716 |
| `views` | **6,979,092** | 2,876,479 | 1,931,747 | 6,479,628 |
| `mixed` | 6,367,620 | 1,058,192 | **6,564,442** *(+3.1%)* | 1,662,362 |

Source: [`artifacts/backtest_report.json`](artifacts/backtest_report.json). Non-posting creators count as `0`.

## Quick start (runs fully offline with `DEMO_OFFLINE=1`)

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt -r requirements-dev.txt
Push-Location web; npm ci; Pop-Location

# Terminal 1 — FastAPI backend
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --port 8000

# Terminal 2 — Next.js frontend
Push-Location web; npm run dev; Pop-Location
```

Open `http://localhost:3000`.

### Linux / macOS / WSL (with `make`)

```bash
make setup
make check
make api   # Terminal 1
make web   # Terminal 2
```

### Run checks

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pytest -q
Push-Location web; npm run lint; npm run build; Pop-Location
```

## Documentation

- [`docs/REPORT.md`](docs/REPORT.md) — 5-page technical report populated with measured results
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — 2-minute demo script, judge Q&A, rehearsal checklist
- [`docs/DEPLOY.md`](docs/DEPLOY.md) — Docker, Render, and Vercel deployment guide
- [`docs/KAGGLE_SETUP.md`](docs/KAGGLE_SETUP.md) — Kaggle `01_data` → `02_features` → `03_train` runbook
- [`docs/GIT_WORKFLOW.md`](docs/GIT_WORKFLOW.md) — branch, PR, squash-merge, and tagging guide
- [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) — full 11-phase implementation plan

## Phase schedule

| Phase | Branch | Gate | Tag | Status |
| --- | --- | --- | --- | --- |
| 0. Setup | `chore/p0-setup` | CI green on empty project | `v0.0` | Released (`v0.0`) |
| 1. Walking skeleton | `feat/p1-skeleton` | Sentence in, plan out, approve works | `v0.1` | Released (`v0.1`) |
| 2. Data | `feat/p2-data` | Checksums match; niche counts checked | `v0.2` | Gate passed (Kaggle `01_data`) |
| 3. Features | `feat/p3-features` | Leak tests pass | `v0.3` | Gate passed (3.24M rows) |
| 4. Model | `feat/p4-model` | Beats recent median; coverage measured | `v0.4` | Gate passed (`0.8228` vs `0.8427`) |
| 5. Decision engine | `feat/p5-optimiser` | Re-solve, why-not, backtest | `v0.5` | Merged & backtest run |
| 6. Agents | `feat/p6-agents` | Each agent visibly changes a plan | `v0.6` | Merged |
| 7. API & language | `feat/p7-api` | Works with `DEMO_OFFLINE=1` | `v0.7` | Merged |
| 8. Interface | `feat/p8-web` | Non-technical flow works end-to-end | `v0.8` | Merged |
| 9. Stand-out features | `feat/p9-standout-rebased` | Stability, flip points, tripwires, leak panel | `v0.9` | PR ready |
| 10. Harden & deploy | `feat/p10-deploy` | Dockerfile, limits, privacy tests, real artifacts | `v1.0-rc` | Pushed |
| 11. Judging pack | `docs/p11-submission` | Report, video script, final checklist | `v1.0` | In review |

## Data, limitations & disclosures

- **Dataset citation:** YouNiverse dataset, **CC BY 4.0** (Zenodo record `4650046`: `https://zenodo.org/records/4650046`).
- **Temporal scope & late crawl:** English-language YouTube data ending in **2019**; historical view/like counts were collected in Oct–Nov 2019 (disclosed in [`artifacts/leak_report.json`](artifacts/leak_report.json)).
- **Simulated pricing:** Sponsorship prices are not observed in YouNiverse; all generated prices are labelled `SIMULATED`.
- **No claims of causality or live India pricing:** Outputs estimate organic post performance under explicit assumptions, not causal sponsorship lift.
