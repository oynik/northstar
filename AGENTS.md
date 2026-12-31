# Northstar (Spend It Right): agent rules

Read `docs/IMPLEMENTATION_PLAN.md` and `docs/textbook.pdf` (when present). The implementation plan wins on conflicts.

## Workflow
- Work on one phase at a time, on its branch created from an up-to-date `develop`. Show a plan and wait for approval.
- Write tests with the code. Run `make check` (or the equivalent commands in `README.md` on Windows) before saying a task is done.
- Commit small steps with Conventional Commits (for example `feat(optimiser): add 40% creator cap`).
- Never push to `main`, force-push, merge, tag, or run destructive commands without asking.

## Hard rules
- No feature may use information dated on or after the post's upload date.
- The LLM never produces figures or picks creators. All figures come from the ledger.
- No real channel names or IDs in code, logs, artifacts, UI or docs.
- Never commit `data/`, `.env`, keys or the ID mapping (`id_map*`).
- Label every simulated price `SIMULATED`. Never invent results or metrics.
- Textbook numbers are teaching figures: use them only as test fixtures.
- The app must work when the LLM API is down (`DEMO_OFFLINE=1`).
- Flags say "worth checking", never "fake".

## Stack
Python, pandas, LightGBM (training only), PuLP (`pulp<3.4`), FastAPI, Pydantic, pytest, ruff.
Next.js with TypeScript in `web/`.

## Deeper rules
- `.agents/rules/leakage.md` — temporal splitting, as-of features, and leak audit requirements.
- `.agents/rules/ui.md` — provenance badges, number firewall, accessibility, and footer disclosures.
- `.agents/skills/phase-gate/SKILL.md` — checklist to run before closing any phase.
