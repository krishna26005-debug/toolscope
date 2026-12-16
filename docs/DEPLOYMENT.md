# Deployment

**Status: deployment-ready, NOT publicly deployed.** No hosting account was accessed and no public URL exists. Docker: the image (dashboard + API) was built and run locally (no key or `.env` inside); it has not been pushed to a registry or hosted anywhere.

## Safe public configuration
The public demo is a **read-only recorded/offline demo**: `TOOLSCOPE_PUBLIC_DEMO=1`, no `GEMINI_API_KEY` set anywhere on the host. Visitors need no login or key and can't consume your quota because no provider can be constructed. Live Gemini stays local. The FastAPI service is **not** deployed publicly (it is a local tool); if you ever expose it, set `TOOLSCOPE_PUBLIC_DEMO=1` so all mutations return 403.

## Option A: Docker (Hugging Face Spaces *Docker* SDK, Render, Fly.io, Cloud Run, any container host)
```powershell
docker build -t toolscope .
docker run --rm -p 8600:3000 toolscope          # public-demo defaults are baked in
# open http://localhost:8600
```
The image runs the Next.js dashboard on `$PORT` (default 3000) and the FastAPI backend on 127.0.0.1:8000 inside the same container, so the API is never exposed. Hosts that inject `PORT` are supported (Hugging Face Spaces expects 7860: set `PORT=7860`). Check after deploying: the top bar reads "Read-only demo", the Scenario Runner's Run button is disabled with a reason, Benchmarks shows 11/22 vs 20/22, and `POST /api/runs` returns 403 `PUBLIC_DEMO_READ_ONLY`.

## Option B: Dashboard and API on separate hosts
See `docs/DEPLOYMENT_NEXT.md` (set `BACKEND_URL` and, if used, `TOOLSCOPE_API_TOKEN` on the dashboard host only; the Gemini key only on a private backend).

## Local live mode (your key stays on your machine)
```powershell
Copy-Item .env.example .env ; notepad .env      # set GEMINI_API_KEY, GEMINI_MODEL, TOOLSCOPE_ALLOW_LIVE=1
python -m uvicorn toolscope.api.app:app_factory --factory --app-dir src --port 8000   # with TOOLSCOPE_ALLOW_LIVE=1 in .env
cd frontend; npm start                                                              # http://localhost:3000
```

## Publishing to GitHub (requires your authorization)
```powershell
git add -A
git status          # confirm .env is not listed
git commit -m "ToolScope"
gh repo create toolscope --public --source . --push      # or create the repo in the browser and `git remote add origin … ; git push -u origin main`
```
After the first push, check the **Actions** tab: the `ci` workflow must pass before you claim CI status.

## Storage
Public mode keeps runs in an in-memory SQLite database (lost on restart; visitors don't see each other's runs because each server process shares one DB only for its lifetime). Recorded benchmark experiments are static JSON files in `reports/experiments/`. Local mode uses `data/toolscope.db` (git-ignored).

## Troubleshooting
- *ModuleNotFoundError: toolscope* — run commands from the project root; scripts and the UI add `src/` themselves; for uvicorn use `--app-dir src`.
- *Benchmark page says "Run both agents first"* — `reports/experiments/` is empty; run the two benchmark commands.
- *Gemini `AUTH`* — key wrong or from a different project; *`QUOTA_EXHAUSTED`* — wait for the quota reset; ToolScope deliberately does not retry it; *model not found* — rerun `python scripts/check_gemini.py` and copy a listed model name.
- *Port in use* — `npm start -- -p 3100` for the dashboard, `--port 8100` for uvicorn (then set `BACKEND_URL`).
- *`npm install` fails on peer dependencies* — use `npm install --legacy-peer-deps`.
