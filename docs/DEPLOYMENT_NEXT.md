# Deploying the Next.js frontend + FastAPI backend

Nothing here has been deployed. No public URL exists. Steps below are a plan, not a record.

## Run locally on Windows
Node is not installed system-wide; a portable copy lives in `.tools/` (git-ignored). Or install Node 20+ yourself.

Backend (terminal 1, repo root):
    python -m uvicorn toolscope.api.app:app_factory --factory --app-dir src --port 8000

Frontend (terminal 2):
    cd frontend
    $env:PATH = "$((Resolve-Path ..\.tools\node-v26.15.0-win-x64).Path);$env:PATH"   # only if using the portable Node
    npm install
    $env:BACKEND_URL = "http://127.0.0.1:8000"
    npm run dev            # or: npm run build ; npm run start
Open http://localhost:3000. Live Gemini stays off unless TOOLSCOPE_ALLOW_LIVE=1 is set for the backend.

## Architecture and secrets
The browser only talks to Next.js `/api/*`. A server-side route handler (`frontend/app/api/[...path]/route.ts`) forwards an allowlist of paths to `BACKEND_URL` and adds `TOOLSCOPE_API_TOKEN`. Neither is a `NEXT_PUBLIC_` variable. The Gemini key exists only in the backend environment. No CORS is needed.

## Public read-only demo (recommended first deployment)
Backend env: `TOOLSCOPE_PUBLIC_DEMO=1` (all mutating endpoints return 403 `PUBLIC_DEMO_READ_ONLY`; no Gemini key needed). The UI disables Run / Approve and explains why; recorded runs and benchmarks still work. Recorded data comes from `reports/experiments/*.json`, which must be baked into the backend image.

## Hosting checklist (verify with your provider before choosing)
- Backend runtime: any container host that runs Python 3.11 (Render, Fly.io, Railway, Cloud Run). `docker build --target api` builds an API-only image (see `docs/DEPLOYMENT.md`).
- Persistent storage: SQLite on an ephemeral filesystem is lost on redeploy. For the read-only demo this is acceptable (runs are not needed). For writable use, mount a volume or use Postgres (`TOOLSCOPE_DB_URL`, tested against Postgres 16 in a local container; no migrations yet).
- Long requests: `POST /runs` is synchronous by default; a live run can take tens of seconds. Check the host's request timeout (the proxy allows 120 s), or send `"wait": false` for a background run and poll it.
- Secrets: set `GEMINI_API_KEY` only on the backend host, never in the frontend project.
- Abuse protection: for any non-read-only public deployment, set `TOOLSCOPE_API_TOKEN`, keep the per-day Gemini cap, and use `TOOLSCOPE_USERS` for named reviewers (API only; the dashboard still uses one shared token). Without that, keep it read-only.
- Frontend: Vercel or any Node host; set `BACKEND_URL` (server-side). `next.config.ts` uses `output: "standalone"`.

## Not done
Deployment itself (`render.yaml` is written but was never applied), CI for the frontend, schema migrations, a durable job queue (background runs are in-process threads), a dashboard login.
