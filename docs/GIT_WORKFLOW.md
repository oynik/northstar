# Git & GitHub Workflow

Northstar follows a strict phase-gated branching strategy backed by GitHub Actions CI.

## Branch model

- `main` — protected, always deployable, tagged releases (`v0.0`, `v0.1`, ..., `v1.0-rc`, `v1.0`).
- `develop` — integration branch where phase PRs land.
- Phase branches (created from an up-to-date `develop`):
  - `chore/p0-setup` → `v0.0`
  - `feat/p1-skeleton` → `v0.1`
  - `feat/p2-data` → `v0.2`
  - `feat/p3-features` → `v0.3`
  - `feat/p4-model` → `v0.4`
  - `feat/p5-optimiser` → `v0.5`
  - `feat/p6-agents` → `v0.6`
  - `feat/p7-api` → `v0.7`
  - `feat/p8-web` → `v0.8`
  - `feat/p9-standout` → `v0.9`
  - `feat/p10-deploy` → `v1.0-rc`
  - `docs/p11-submission` → `v1.0`

## Pushing each phase

1. Start a phase from `develop`:
   ```bash
   git switch develop && git pull
   git switch -c feat/p<N>-<name>
   ```
   (On Windows PowerShell 5.1, replace `&&` with `;` and check `$LASTEXITCODE`.)
2. Make small commits using Conventional Commits:
   - `chore(setup): ...`
   - `feat(optimiser): add 40% creator cap`
   - `fix(api): reject unknown ledger IDs`
   - `docs(plan): update phase notes`
3. Run checks locally before every push:
   ```bash
   make check
   ```
   Windows PowerShell equivalent:
   ```powershell
   .\.venv\Scripts\python.exe -m ruff check .
   .\.venv\Scripts\python.exe -m ruff format --check .
   .\.venv\Scripts\python.exe -m pytest -q
   Push-Location web; npm run build; Pop-Location
   ```
4. Push the phase branch and open a PR into `develop`:
   ```bash
   git push -u origin <branch>
   ```
5. Wait for GitHub Actions CI (`.github/workflows/ci.yml`: `python`, `web`, `secret-scan`) to pass and review the diff.
6. **Squash-merge** the phase PR into `develop`.
7. At the phase gate, merge `develop` into `main` with a **normal merge commit** (not a squash), then tag:
   ```bash
   git switch main && git pull
   git merge --no-ff develop -m "chore(release): phase <N> gate"
   git tag -a v0.<N> -m "Phase <N> gate passed"
   git push origin main v0.<N>
   ```
   (Use `v1.0-rc` for Phase 10 and `v1.0` for Phase 11.)
8. Recovery: revert the merge commit (`git revert -m 1 <sha>`) or redeploy the previous tag. Never force-push `main` or `develop`.

## One-time GitHub repository settings (manual)

In GitHub (`oynik/northstar` → **Settings → Branches → Add branch protection rule**):

1. Protect `main`:
   - Require a pull request before merging (at least 1 review when collaborating).
   - Require status checks to pass before merging: select `python`, `web`, and `secret-scan` (visible after the first CI run).
   - Block force pushes and deletions.
2. Optionally protect `develop` with the same required status checks (`python`, `web`, `secret-scan`) and no force pushes.
3. Keep the repository free of raw data (`data/`, `*.tsv.gz`, `*.jsonl.gz`), ID maps (`id_map*`), `.env`, and API keys. If a key is ever pushed, **revoke it first**, then purge it from Git history.
