# Spend It Right (Northstar): implementation plan

> Exported from `North star implementation plan.pdf` (Dec 30, 2026 · Raj).
> Build a co-pilot that turns one sentence and a budget into a creator plan a manager can question, change and approve. The work runs in 11 phases over 15 days. Every phase ends with a test gate, a pull request and a Git tag.

## How to use this plan in Antigravity

1. Create the project folder and put the textbook at `docs/textbook.pdf`.
2. Export this doc as Markdown to `docs/IMPLEMENTATION_PLAN.md`.
3. Create `AGENTS.md` from the Phase 0 text below.
4. Give the agent one phase at a time. Review its plan before it writes code.
5. Merge only when the phase gate passes.

Where this plan and the textbook differ, this plan wins. Numbers in the textbook are teaching figures, so never hardcode them or show them as results.

## How we stand out

Our pitch: **others tell you whom to pick; we show what you give up, how sure we are, and how the plan can break.**

| Feature | What the judge sees | Source |
| --- | --- | --- |
| Why-not by re-solving | Force a creator in and see the views lost | Textbook |
| Number firewall and receipts | Every figure is clickable and badged `MODEL`, `DATA`, `MANAGER` or `SIMULATED` | Textbook |
| Price of caution | What each safety rule costs in views | Textbook |
| Ask only when it matters | A question appears only if the answers give different plans | Textbook |
| Fast-forward | What the picks really did later, misses included | Textbook |
| Plan stability | "C-03 stays in the plan in 94% of simulated worlds" | Added |
| Flip point | "C-05 drops out if its price rises above ₹X" | Added |
| Leak audit panel | Automated timing checks and the leaks we could not fix | Added |

The example figures in the table are placeholders. Other teams may build similar things, so the advantage comes from features that work and are tested.

- **Plan stability:** re-solve 300 times with sampled forecasts across the three price models. Report how often each creator is picked.
- **Flip point:** binary-search one creator's price, then its forecast, until the optimiser drops it.
- **Leak audit:** the pipeline writes `leak_report.json`, and the app displays it.

## Corrections to apply on top of the textbook

| Issue | Risk | What to do |
| --- | --- | --- |
| Sample code filters videos by category | A creator's "usual" skips their other posts | Choose channels first, then keep all their videos |
| Upload filter starts in 2016 | Early 2016 posts have no history | Load from 2015 as warm-up; train from 2016 |
| Trend forecast used as a model feature | Leaks the future if fitted once on all weeks | Compute it as of each post's upload date |
| Several posts on one day | A same-day post enters the history | Use strictly earlier dates only |
| "Play safer" uses P25 | Only P10, P50 and P90 are trained | Train a fourth P25 model |
| Number firewall blocks digits only | "Double" or "half" slips through | Also reject number words; reject unknown ledger IDs |
| Free hosts lose local files on restart | Approval records disappear | Keep the record in the browser, with download; database optional |

## Architecture

```text
OFFLINE (Kaggle)
  raw files -> filter -> anonymise -> as-of features -> train -> calibrate -> test
                                |
                          artifacts/ (small files)
LIVE
  Next.js (Vercel) <-> FastAPI (Render) <-> LLM API (parse and explain only)
                                |- optimiser (PuLP/CBC)
                                |- auditor, arbitration, ledger
                                |- simulate, stability, flip point
```

| Part | May do | Must never do |
| --- | --- | --- |
| LLM | Turn text into an action; word the explanation | Invent numbers or choose creators |
| Models | Predict ranges, topic trend, flags | Decide the budget |
| Optimiser | Choose creators and posts under written rules | Guess performance |
| Manager | Set goals, override, approve | Be forced to fill in forms |

The API is stateless: the browser sends the campaign brief with every message. The server never trains and needs no LightGBM, because predictions are precomputed.

## Judging map

| Criterion | Proof in the product | Phases |
| --- | --- | --- |
| Experience, 40% | One sentence to first plan; live re-plan; one useful question; approval | 7, 8 |
| Prediction and reasoning, 40% | Two baselines, coverage, plan backtest, visible effect of each agent | 3 to 6, 9 |
| Technical, 20% | One-command rebuild, tests, offline fallback, small stack | 0, 10 |

Required deliverables: GitHub repo, live app, report of up to 5 pages and a 2-minute video. Do not build a search engine, a dashboard or a chatbot without a trained model.

## Manual setup (you do these, not the agent)

- Read the launch announcement: deadline, AI coding tool rules, prior-work rules and ownership.
- Install Antigravity, Git, Python (same major.minor as Kaggle), Node.js LTS and Docker (optional).
- GitHub: create a private repo; turn on branch protection for `main`.
- Kaggle: create an account, verify phone and complete any identity check.
- LLM: create an API key (for example Google AI Studio); check current free limits.
- Render and Vercel: sign up with GitHub.
- Generate a secret salt: `python -c "import secrets;print(secrets.token_hex(32))"`. Store it in Kaggle Secrets and a password manager.
- Give teammates roles: model, systems, experience, story.

| Variable | Where it lives | Purpose |
| --- | --- | --- |
| `HASH_SALT` | Kaggle Secrets only | Anonymises creator IDs |
| `LLM_API_KEY`, `LLM_MODEL` | Local `.env`, Render | Language layer |
| `LLM_TIMEOUT_S` | Local `.env`, Render | Fallback after this many seconds (start at 8) |
| `ALLOWED_ORIGINS` | Render | CORS allowlist |
| `DEMO_OFFLINE` | Local `.env`, Render | `1` forces templates and cached replies |
| `NEXT_PUBLIC_API_URL` | Vercel | API address |

## Git workflow

```text
main     protected, always deployable, tagged releases
develop  integration branch
feat/p2-data-pipeline, feat/p5-optimiser, fix/..., docs/...
```

1. Start: `git switch develop && git pull && git switch -c feat/p<N>-<name>`.
2. Commit small steps with Conventional Commits, for example `feat(optimiser): add 40% creator cap`.
3. Run `make check` (lint and tests) before every push.
4. Open a PR into `develop`. CI must pass and a teammate reviews the diff.
5. Squash-merge. At each phase gate, merge `develop` into `main` with a normal merge commit, not a squash.
6. Tag: `git tag -a v0.<N> -m "Phase <N> gate passed" && git push origin v0.<N>`.
7. Broken release: `git revert` the merge or redeploy the previous tag. Never force-push `main` or `develop`.

Never commit raw data, the ID mapping, `.env` or keys. If a key is pushed, revoke it first, then clean the history.

## Phase schedule

Days count from the release of the problem statement.

| Phase | Days | Branch | Gate to pass | Tag |
| --- | --- | --- | --- | --- |
| 0. Setup | 1 | `chore/p0-setup` | CI green on an empty project | `v0.0` |
| 1. Walking skeleton | 2 | `feat/p1-skeleton` | Sentence in, plan out, approve works | `v0.1` |
| 2. Data | 1–3 | `feat/p2-data` | Enough niche creators; checksums match | `v0.2` |
| 3. Features | 3–4 | `feat/p3-features` | Leak tests pass | `v0.3` |
| 4. Model | 4–5 | `feat/p4-model` | Beats recent median; coverage measured | `v0.4` |
| 5. Decision engine | 6–8 | `feat/p5-optimiser` | Re-solve and why-not work; backtest run | `v0.5` |
| 6. Agents | 9–10 | `feat/p6-agents` | Each agent visibly changes a plan | `v0.6` |
| 7. API and language | 7–10 | `feat/p7-api` | Works with the LLM switched off | `v0.7` |
| 8. Interface | 7–11 | `feat/p8-web` | A non-technical person finishes unaided | `v0.8` |
| 9. Stand-out features | 11–12 | `feat/p9-standout` | Stability, flip point, fast-forward | `v0.9` |
| 10. Harden and deploy | 12–13 | `feat/p10-deploy` | Fresh-machine test; live URL | `v1.0-rc` |
| 11. Judging pack | 13–15 | `docs/p11-submission` | Report, video, rehearsal | `v1.0` |

If time runs short, cut in this order: flip point, leak panel, plan stability, ask-when-it-matters. Never cut the four tests, calibrated ranges or re-planning.

## Phase 0: project setup

Repository layout:

```text
spend-it-right/
  AGENTS.md README.md Makefile .env.example .gitignore
  .agents/rules/ .agents/skills/phase-gate/SKILL.md
  docs/ textbook.pdf, IMPLEMENTATION_PLAN.md
  domain/creators.yaml          rules, topics, keywords, price settings
  pipeline/ download.py filter.py features.py train.py calibrate.py export.py
  core/ predict.py prices.py optimise.py simulate.py ledger.py
  agents/ trend.py intel.py auditor.py arbitrate.py
  api/ web/ eval/ tests/ notebooks/ artifacts/
```

- Put longer topic rules in `.agents/rules/` (for example `leakage.md`, `ui.md`), each under 12,000 characters.
- Use `.agents/skills/`, not workflows, for repeatable procedures.
- `.gitignore` must include `data/`, `*.jsonl.gz`, `*.tsv.gz`, `.env*`, `!.env.example`, `id_map*`, `node_modules/`, `.venv/`, `.next/`.
- `Makefile` offers `setup`, `check` (ruff and pytest), `api`, `web`, `evaluate`.
- CI (`.github/workflows/ci.yml`) runs on each PR: Python lint and tests, `npm ci && npm run build`, and a secret scan such as gitleaks.
- Lock exact versions after the first install, choosing releases at least two weeks old.

## Phase 1: walking skeleton

- Make a fixture of the textbook's seven creators, marked as test data.
- `POST /api/plan` parses budget by keyword rules and returns a plan from recent-median forecasts.
- One Next.js page: input box, plan cards, approve button.
- **Gate:** one sentence gives a plan in the browser, and approve returns a saved record.

## Phase 2: data pipeline on Kaggle

Data: YouNiverse, CC BY 4.0, from Zenodo record `4650046`. Cite it in the README, report and app footer.

| File needed | Size | MD5 |
| --- | --- | --- |
| `df_channels_en.tsv.gz` | 6.0 MB | `aa4d90892aeaae40089b5825c87607c8` |
| `df_timeseries_en.tsv.gz` | 571.1 MB | `689cf552e2a2c906ab7e41c01b2a8627` |
| `yt_metadata_en.jsonl.gz` | 13.6 GB | `0514b2ee52ffaa2c9c27c539038feb60` |

Do not download the other files.

Kaggle settings:
1. New notebook, private. Internet on, Accelerator None (LightGBM runs on CPU).
2. Add-ons → Secrets: add `HASH_SALT`.
3. Put large temporary files outside `/kaggle/working` (saves up to 20 GB). Run `df -h` first.
4. Sessions last up to 12 hours; use Save Version → Save & Run All for long runs.
5. Three notebooks: `01_data`, `02_features`, `03_train`. Attach each output as input to the next.

Notebook 01 chooses channels in `KEEP = {"Howto & Style", "People & Blogs", "Education", "Sports"}` (up to `MAX_CHANNELS = 10000`, `random_state=42`), keeps all their videos with `upload_date >= "2015-01-01"`, HMAC-SHA256 hashes `channel_id` and `display_id` (first 16 hex chars) with `HASH_SALT`, detects `sponsored` via regex (`sponsored by|paid partnership|#ad\b`), and writes `videos.parquet` and `weekly.parquet`.

- **Gate:** checksums match, and beauty and student-life creators with activity before 1 April 2019 are counted. Titles stay in the private Kaggle output and are never shipped.

## Phase 3: leak-safe features (notebook 02)

- Compute `usual`, `n_hist`, `momentum`, `spread`, `posts_30d`, `mean_base` using `np.searchsorted(d, d, side="left")` over up to the 20 strictly earlier uploads (require `len(p) >= 5`).
- Target: `y = log((views + 1) / (usual + 1))`.
- Weekly subscribers: `known_at = datetime + 7 days`, `pd.merge_asof(..., allow_exact_matches=False)`. Assert `known_at.isna() | (known_at < upload_date)`.
- Additional features: `log_usual`, `log_subs`, `views_per_sub`, `month`, `weekday`, `log_duration`, `format` (tutorial, review, unboxing, other), `topic`, `creator_format_lift` (strictly earlier dates), `topic_trend` (as-of weekly share forecast).
- Never use `subscribers_cc` or `subscriber_rank_sb`.
- Save `features.parquet` and `leak_report.json`.
- **Gate:** a test changes all data on or after a cut-off date and confirms that earlier rows' features stay identical. Disclose that historical view counts were collected in late 2019.

## Phase 4: train, calibrate, test (notebook 03)

| Split | Upload dates | Use |
| --- | --- | --- |
| Train | Jan 2016 – Sep 2018 | Fit |
| Validation | Oct – Dec 2018 | Early stopping and tuning |
| Calibration | Jan – Mar 2019 | Conformal correction only |
| Test | Apr – Jun 2019 | Report once; never tune on it |

Features: `log_usual`, `log_subs`, `views_per_sub`, `growth_4w`, `momentum`, `spread`, `posts_30d`, `n_hist`, `format`, `topic`, `log_duration`, `creator_format_lift`, `topic_trend`, `month`, `weekday`. Categorical: `format`, `topic`.

Train four LightGBM quantile models (`alpha` in `[0.1, 0.25, 0.5, 0.9]`, deterministic, `seed=42`). Sort quantile outputs. Compute conformal correction `CQ` at 80% coverage from calibration residuals `max(P10 - y, y - P90)`. Evaluate on test once: `mae_model`, `mae_recent_median`, `mae_recent_mean`, `coverage`, `median_width`, `pinball` (`p10`, `p50`, `p90`), Spearman rank correlation, bootstrap CI over creators (1,000 resamples), breakdowns by creator size/history/category/month/sponsored, and an LLM baseline on 300–500 test posts (same features, no titles/names, temperature 0, replies cached).

Export to `artifacts/` (no titles, names, raw IDs or ID mapping):
- `candidates.parquet` (as of 1 April 2019, codes `C-001`..., predicted formats/topics, P10/P25/P50/P90 widened by `CQ`, engagement rate, flags, SHAP `pred_contrib=True`).
- `actuals.parquet` (real later posts, loaded only by fast-forward).
- `eval_report.json`, `leak_report.json`, `model_card.md`, LightGBM version used.

- **Gate (day 5):** model beats recent median and coverage is measured. Report a small gain honestly.

## Phase 5: decision engine

- Prices are `SIMULATED`: `followers` (`a * subs^0.8`), `views` (`b * usual`), `mixed` (average × seeded lognormal noise). Calibrate `a` and `b` so ₹10,00,000 buys 5–10 posts. Manager overrides badged `MANAGER`.
- PuLP (`pulp<3.4`) CBC binary integer programme: up to 2 posts per creator (`x[c,2] <= x[c,1]`), second post value `× 0.8`, creator cap `0.40 * budget` (unless `forced_in`), respect `forced_out`. Return `None` with conflicting-rule explanation when infeasible.
- Value: P50 views (default), P25 ("play safer"), or historical like rate (engagement).
- Plan range: Monte Carlo with shared factor (start `rho = 0.3`, estimate from validation errors). Per-post sigma = `(ln P90 - ln P10) / 2.563`. Never sum P10s.
- Backtest across past dates comparing most-followed, best views per rupee, random, and ours under all three price models. Non-posting creator = 0. Report win rate and bootstrap CI, including losses. Label any pre-April-2019 dates.
- Tests: budget never exceeded; cap holds; worse forecast lowers spend; deterministic output; infeasible requests explain themselves; textbook 7-creator fixture totals 1,294k at ₹10 lakh.

## Phase 6: the three agents and arbitration

| Agent | Build | Shows on the card |
| --- | --- | --- |
| Trend Scout | Weekly topic share; seasonal naive vs smoothing with rolling-origin backtest; forecast at go-live | Computed trend line |
| Influencer Intel | Quantile models | Range and top factors |
| Campaign Auditor | Robust z-score on weekly gains, views per sub, like ratio, recent fall; brand-safety keywords, then TF-IDF + logistic regression if labelled | "Worth checking" with reason |

Arbitration order:
1. Hard rule broken → exclude and show the rule.
2. Unusual numbers → discount `× 0.8` and limit to 1 post.
3. Little history (5–9 posts) → limit spend and widen range.
4. Under 5 posts → exclude.

Label discounts and limits as policy choices. Report price of caution as the difference between the two solves.

## Phase 7: API and language layer

| Endpoint | Input | Output |
| --- | --- | --- |
| `POST /api/plan` | sentence or brief | brief, plan, range, flags, ledger, optional question |
| `POST /api/chat` | brief, message | new brief, plan, diff, explanation |
| `POST /api/approve` | brief, plan | approval record with hash, model version, time |
| `POST /api/fastforward` | approved plan | real later results, misses included |
| `GET /health` | none | status and artifact version |

- Brief schema: `product`, `audience`, `budget_inr`, `goal`, `topics`, `avoid`, `go_live`, `rules` (`max_share_per_creator`, `max_posts`), `forced_in`, `forced_out`, `assumed`.
- LLM tools: `set_budget`, `set_goal`, `why_not`, `add_exclusion`, `explain`, `approve` (all validated with Pydantic).
- LLM writes `{{f1}}` placeholders; code fills from the ledger. Reject stray digits, number words, and unknown IDs; fall back to template.
- Treat titles and creator text as data. No tool can edit forecasts.
- Timeout/error → keyword rules and templates. Cache replies for demo script.
- Ask reach vs engagement only if wrong choice loses at least 5% of goal metric (policy threshold).
- **Gate:** full journey passes with `DEMO_OFFLINE=1`.

## Phase 8: interface

One Next.js + TypeScript screen:
- Input box, editable assumption chips.
- One recommended plan: creators, posts, spend, range in plain words ("8 times in 10").
- Side panel: what you give up, what could prove it wrong, price of caution.
- Why-not buttons, pushback text box, visible before/after diff.
- Clickable figures showing source and badge. Approve and download record.
- States: loading, empty, error, infeasible, slow-server message, mobile layout, keyboard access, readable contrast.
- Footer: data citation, "data ends 2019", "prices simulated".
- **Gate:** non-technical user goes from goal to approval unaided.

## Phase 9: stand-out features

- **Plan stability:** 300 seeded re-solves; show each creator's selection share (precompute if >3s).
- **Flip point:** binary search on price, then forecast, for each chosen creator.
- **Fast-forward:** reveals real later uploads beside the most-followed plan; show "These are organic uploads, not sponsored posts."
- **Leak audit panel:** reads `leak_report.json`.
- **Sponsored adjustment:** only if data supports it; describe as correlation.
- **Tripwires:** "if the first post ends below its low figure, pause the second payment".

## Phase 10: production hardening and deployment

- Input limits, request size limit, rate limit on chat, CORS allowlist.
- Secrets only in env vars; clean secret scan; dependency audit.
- Structured logs without keys or personal data; friendly errors.
- Artifacts loaded and schema-checked at startup; `/health` fails if missing.
- Timeouts, one retry, and fallback on LLM calls.
- Privacy tests (no real names) and no-invented-numbers tests.
- Dockerfile (`python:3.12-slim`) running `uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}`.
- Commit small `artifacts/` files so Render builds from repo.
- Render (Docker runtime, branch `main`, health path `/health`) + Vercel (root `web`, `NEXT_PUBLIC_API_URL`) + set `ALLOWED_ORIGINS`.
- Smoke test full journey on a phone.
- **Gate:** clone on a fresh machine, follow only the README, and it runs.

## Phase 11: judging pack

- Report (up to 5 pages): (1) Problem, diagram, real vs simulated; (2) Data, licence, filtering, time split, known leaks; (3) Target, features, model, calibration; (4) Four checks, coverage, plan test under three price models; (5) Where it fails, limits, ethics, next steps.
- 2-minute video: vague sentence → first plan with ranges → one useful question → why-not & diff → budget to ₹6 lakh + flag & price of caution → figure source & approve → fast-forward with misses & results table.
- Final release checklist: every phase gate tagged (`v1.0` on `main`), `make check` & CI green, live URL tested, numbers match `eval_report.json`, no names/raw IDs/keys/raw data, dataset citation & simulated labels present, offline demo rehearsed twice.
