# Deployment & Hardening Guide (Phase 10)

## Local Docker check

```bash
docker build -t northstar-api .
docker run --rm -p 8000:8000 -e DEMO_OFFLINE=1 northstar-api
```

Verify:
- `http://localhost:8000/health` returns `{"status":"ok",...}`
- `http://localhost:8000/docs` opens FastAPI interactive docs

## 1. Deploy API on Render

1. Sign in to [Render](https://render.com) with GitHub.
2. Click **New → Blueprint** (reads `render.yaml`) or **New → Web Service**:
   - **Repo:** `oynik/northstar`
   - **Branch:** `main`
   - **Runtime:** Docker
   - **Health Check Path:** `/health`
3. Environment variables:
   - `DEMO_OFFLINE`: `1` (keep `1` as safe fallback; switch to `0` only after setting `LLM_API_KEY`)
   - `LLM_TIMEOUT_S`: `8`
   - `LLM_MODEL`: `gemini-2.0-flash`
   - `LLM_API_KEY`: *(optional secret — never commit)*
   - `ALLOWED_ORIGINS`: set to your exact Vercel URL after step 2 (e.g. `https://northstar.vercel.app`)
4. Remember: Render's free tier sleeps after 15 idle minutes and takes ~1 minute to wake. Our UI shows a slow-server notice automatically after 4 seconds.

## 2. Deploy Web on Vercel

1. Sign in to [Vercel](https://vercel.com) with GitHub and import `oynik/northstar`.
2. Set **Root Directory** to `web`.
3. Add environment variable:
   - `NEXT_PUBLIC_API_URL`: your Render API URL (e.g. `https://northstar-api.onrender.com`)
4. Deploy, then copy the live Vercel URL back into Render's `ALLOWED_ORIGINS` and redeploy Render.

## 3. Smoke-test checklist (desktop + mobile)

- Open the live Vercel URL on a phone.
- Type `"Promote our sunscreen to college students with ₹10 lakh"` → **Build plan**.
- Click **Why not C-01?**, verify diff & exact views lost.
- Type `"Cut budget to ₹6 lakh"` → verify updated plan & diff.
- Click any badged figure → confirm receipt modal opens and `Esc`/Close works.
- Click **Stress-test (300 worlds)**, **Leak audit**, and **Approve plan → Download JSON**.
- Confirm the offline fallback works even with `DEMO_OFFLINE=1`.
- Confirm footer shows YouNiverse CC BY 4.0 citation, `"Data ends 2019"`, and `"Prices are SIMULATED"`.
