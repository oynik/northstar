# Northstar — 2-Minute Demo Video Script & Judge Q&A

## Video Timeline (2:00 total)

| Time | Screen / Action | Narration (exact beats) |
| --- | --- | --- |
| `0:00–0:12` | Home screen, empty state | Type the vague sentence: `"Promote our sunscreen to college students with ₹10 lakh"`. *"Most creator tools hand you a spreadsheet. Northstar turns one sentence into a plan you can question, break, and verify."* |
| `0:12–0:35` | Click **Build plan** | Show the recommended plan on real YouNiverse creators, editable assumption chips, `SIMULATED` / `MODEL` badges, and the horizontal **"8 times in 10"** Monte Carlo range bar. *"Every figure is badged and backed by a ledger."* |
| `0:35–0:50` | Highlight **One question that changes the plan** card | Point out it only appears when picking the wrong goal loses at least 5%. Click between Reach and Play safer (`P25`) to show live re-solving. |
| `0:50–1:10` | Click **Why not `C-XXXX`?** on a skipped creator | Show the exact views lost and before/after diff table in the side panel. *"Every objection becomes a constraint and we re-solve."* |
| `1:10–1:28` | Type `"Cut budget to ₹6 lakh"` in pushback box → click **Re-plan** | Show the mix changes (not scaled proportionally), the **Worth checking** auditor flags, and the **Price of caution** card. |
| `1:28–1:40` | Click a badged figure → Receipt modal (`Esc` to close) → **Approve plan** → **Download JSON** | Show Ledger ID (`fN`), source, raw value, and saved `APR-...` record with SHA-256 hash in browser storage. |
| `1:40–2:00` | Click **Fast-forward**, **Stress-test (300 worlds)**, and **Leak audit** | Highlight `"These are organic uploads, not sponsored posts."`, real `leak_report.json` (`3,240,112` rows, all 5 checks passed), and flash the real metrics table (`0.8228` vs `0.8427` median / `1.1430` mean, `79.45%` coverage, `0.8863` Spearman, all 3 price models incl. the `mixed` loss). |

## Judge Q&A (strictly backed by measured results)

| Judge asks | Honest answer |
| --- | --- |
| **Why not just use an LLM?** | An LLM never computes numbers or picks creators here — PuLP/CBC optimises over calibrated LightGBM quantile forecasts, and the LLM is blocked from emitting stray digits or number words by our ledger firewall. *(Note: the API-keyed 300–500 post LLM baseline comparison script is ready and still pending a live run.)* |
| **Did your simulated prices create the win?** | We tested all three `SIMULATED` price models on unseen Apr–Jun 2019 uploads with non-posters scored zero. Our MILP beat all baselines under `followers` (`28.3M` vs `2.9M` most-followed) and `views` (`7.0M` vs `2.9M`), and **lost by 3.1%** to `best_views_per_inr` under `mixed` (`6.37M` vs `6.56M`). We report losses openly. |
| **Does 80% mean 80%?** | On `222,545` unseen Apr–Jun 2019 test uploads, measured split-conformal coverage was **`79.45%`** (`CQ = -0.0166`). |
| **Is this causal?** | No. Sponsored posts correlated with a `-0.0452` log-ratio diff (`× 0.9558`) across `1,707` sponsored vs `217,967` organic uploads — strictly correlational, not causal. A tracked promo-link pilot is the next step. |
| **Does it work for India today?** | Not claimed. YouNiverse is English-language YouTube ending in 2019 with no country or demographics column, and all prices are `SIMULATED`. |
| **What leaks couldn't you fix?** | Historical views/likes were collected in Oct–Nov 2019 (late crawl), training labels share that accumulation window, and deleted/private videos are missing. All three are listed right in the app's Leak Audit panel. |

## Pre-recording rehearsal checklist (do twice)
- [ ] Start locally with `DEMO_OFFLINE=1` (zero dependence on Wi-Fi or LLM quota).
- [ ] Confirm no real channel names, personal tokens, or `.env` appear on screen.
- [ ] Verify footer shows YouNiverse CC BY 4.0 citation, `"Data ends 2019"`, and `"Prices are SIMULATED"`.
- [ ] Confirm every number mentioned matches `artifacts/eval_report.json` and `artifacts/backtest_report.json`.
