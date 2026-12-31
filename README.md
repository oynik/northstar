# Northstar

Creator campaign budget co-pilot (**Spend It Right** implementation plan) that turns one sentence and a budget into an auditable creator plan a manager can question, change, and approve.

> **Status:** Phase 1 (walking skeleton on test-fixture data). Sentence in → fixture plan out → browser-saved approval record works locally. Trained models and PuLP optimisation arrive in Phases 4–5.

## What makes Northstar different

Others tell you whom to pick; Northstar shows what you give up, how sure we are, and how the plan can break:

- **Why-not by re-solving** — force a creator in and measure views lost.
- **Number firewall & receipts** — every figure is clickable and badged `MODEL`, `DATA`, `MANAGER`, or `SIMULATED`.
- **Price of caution** — what each safety rule costs in views.
- **Ask only when it matters** — ask a clarifying question only when answers produce meaningfully different plans.
- **Fast-forward** — reveal what the picks actually did later, misses included.
- **Plan stability** — share of 300 simulated worlds where each creator stays selected.
- **Flip point** — price and forecast thresholds where the optimiser drops a creator.
- **Leak audit panel** — automated timing checks and known unfixable leaks from `artifacts/leak_report.json`.

## Repository layout

```text
northstar/
  AGENTS.md                  # Agent rules read automatically by Antigravity
  Makefile                   # Cross-target commands (setup, check, api, web, evaluate)
  pyproject.toml             # Ruff + pytest configuration
  requirements-dev.txt       # Exact-pinned dev/CI tools
  requirements-api.txt       # Runtime API dependencies (added Phase 1/7)
  .env.example               # Template for local/Render/Vercel env vars
  .gitignore                 # Blocks raw data, id_map*, .env*, caches
  .github/
    workflows/ci.yml         # PR/push CI: ruff, pytest, web build, gitleaks
    PULL_REQUEST_TEMPLATE.md
  .agents/
    rules/                   # leakage.md, ui.md
    skills/phase-gate/       # Phase gate checklist skill
  docs/
    IMPLEMENTATION_PLAN.md   # Markdown export of the PDF plan
    GIT_WORKFLOW.md          # Branch, PR, merge, and tagging guide
  domain/
    creators.yaml            # Topics, formats, keywords, pricing & policy config
  pipeline/                  # Offline Kaggle/data pipeline (Phases 2–4)
  core/                      # Pricing, optimiser, simulation, ledger (Phase 5+)
  agents/                    # Trend Scout, Intel, Auditor, Arbitration (Phase 6)
  api/                       # Stateless FastAPI service (Phase 1, 7, 10)
  web/                       # Next.js + TypeScript UI (Phase 1, 8, 9)
  eval/                      # Backtests and evaluation scripts (Phases 4–5)
  tests/                     # Automated pytest suite
  notebooks/                 # Kaggle notebooks 01_data, 02_features, 03_train
  artifacts/                 # Small committed model outputs (no titles/raw IDs)
```

> **Note:** Add `docs/textbook.pdf` locally if you have the reference textbook. Where the textbook and `docs/IMPLEMENTATION_PLAN.md` differ, the implementation plan wins.

## Quick start

### Linux / macOS / WSL (with `make`)

```bash
make setup
make check
```

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt -r requirements-dev.txt
Push-Location web; npm ci; Pop-Location

# Run checks
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pytest -q
Push-Location web; npm run build; Pop-Location
```

> **Python version note:** Kaggle and the deployment Dockerfile target **Python 3.12**. CI runs Python 3.12. Avoid Python-version-specific syntax outside `>=3.11`.

### Run the Phase 1 walking skeleton locally (Windows PowerShell)

Terminal 1 (API):

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --port 8000
```

Terminal 2 (Web):

```powershell
Push-Location web; npm run dev; Pop-Location
```

Open `http://localhost:3000`. All Phase 1 figures come from the 7-creator textbook test fixture (`is_test_fixture: true`), and all prices are labelled `SIMULATED`.

## Phase schedule

| Phase | Branch | Gate | Tag | Status |
| --- | --- | --- | --- | --- |
| 0. Setup | `chore/p0-setup` | CI green on an empty project | `v0.0` | Released (`v0.0`) |
| 1. Walking skeleton | `feat/p1-skeleton` | Sentence in, plan out, approve works | `v0.1` | In progress |
| 2. Data | `feat/p2-data` | Enough niche creators; checksums match | `v0.2` | Planned |
| 3. Features | `feat/p3-features` | Leak tests pass | `v0.3` | Planned |
| 4. Model | `feat/p4-model` | Beats recent median; coverage measured | `v0.4` | Planned |
| 5. Decision engine | `feat/p5-optimiser` | Re-solve & why-not work; backtest run | `v0.5` | Planned |
| 6. Agents | `feat/p6-agents` | Each agent visibly changes a plan | `v0.6` | Planned |
| 7. API & language | `feat/p7-api` | Works with the LLM switched off | `v0.7` | Planned |
| 8. Interface | `feat/p8-web` | Non-technical person finishes unaided | `v0.8` | Planned |
| 9. Stand-out features | `feat/p9-standout` | Stability, flip point, fast-forward | `v0.9` | Planned |
| 10. Harden & deploy | `feat/p10-deploy` | Fresh-machine test; live URL | `v1.0-rc` | Planned |
| 11. Judging pack | `docs/p11-submission` | Report, video, rehearsal | `v1.0` | Planned |

See [`docs/GIT_WORKFLOW.md`](docs/GIT_WORKFLOW.md) for how branches, PRs, merges, tags, and branch protection work.

## Data, limitations & disclosures

- **Dataset citation:** YouNiverse dataset, licensed **CC BY 4.0** (Zenodo record `4650046`: `https://zenodo.org/records/4650046`).
- **Temporal scope:** English-language YouTube data ending in **2019**; historical view counts in YouNiverse were collected in late 2019 (disclosed in the leak audit).
- **Simulated pricing:** Sponsorship prices are not observed in YouNiverse; all generated prices are labelled `SIMULATED`.
- **No claims of causality or live India pricing:** Outputs estimate organic post performance under explicit assumptions, not causal sponsorship lift.
