# Deployment

**Status: deployment-ready, NOT publicly deployed (no host account was used and no public URL exists).** No hosting account was accessed and no public URL exists. Docker: the image (dashboard + API) was built and run locally (no key or `.env` inside); it has not been pushed to a registry or hosted anywhere.

## Safe public configuration
The public demo is a **read-only recorded/offline demo**: `TOOLSCOPE_PUBLIC_DEMO=1`, no `GEMINI_API_KEY` set anywhere on the host. Visitors need no login or key and can't consume your quota because no provider can be constructed. Live Gemini stays local. The FastAPI service is **not** deployed publicly (it is a local tool); if you ever expose it, set `TOOLSCOPE_PUBLIC_DEMO=1` so all mutations return 403.

## Option A: Docker (Hugging Face Spaces *Docker* SDK, Render, Fly.io, Cloud Run, any container host)
```powershell
docker build -t toolscope .
docker run --rm -p 8600:3000 toolscope          # public-demo defaults are baked in
# open http://localhost:8600
```
The image runs the Next.js dashboard on `$PORT` (default 3000) and the FastAPI backend on 127.0.0.1:8000 inside the same container, so the API is never exposed. Hosts that inject `PORT` are supported (Hugging Face Spaces expects 7860: set `PORT=7860`). Check after deploying: the top bar reads "Read-only demo", the Scenario Runner's Run button is disabled with a reason, Benchmarks shows 11/22 vs 20/22, and `POST /api/runs` returns 403 `PUBLIC_DEMO_READ_ONLY`.

### Deploying the read-only demo to Render (you run these steps; nothing was deployed or validated against Render)
`render.yaml` at the repo root is a Blueprint for one free web service built from the `Dockerfile`, with `TOOLSCOPE_PUBLIC_DEMO=1` and no secrets.
1. Make the GitHub repo reachable by Render (public, or grant Render access to the private repo).
2. In the Render dashboard choose **New -> Blueprint**, select the repo, and apply `render.yaml`.
3. When the build finishes open the service URL. Check three things before sharing it: the page loads, `/api/status` shows `"public_demo": true` and `"gemini_key_configured": false`, and starting a run is refused (403 `PUBLIC_DEMO_READ_ONLY`).
4. Do not add a `GEMINI_API_KEY` to this service. Free instances sleep when idle, so the first visit after a pause is slow.
Only after step 3 passes is it accurate to say the demo is deployed.

## API-only image (private backend, no dashboard)
```powershell
docker build --target api -t toolscope-api .                      # Python only, about 535 MB, starts read-only
docker build --target api --build-arg WITH_POSTGRES=1 -t toolscope-api .   # include the Postgres driver
docker run --rm -p 8000:8000 `
  -e TOOLSCOPE_PUBLIC_DEMO=0 -e TOOLSCOPE_USERS='{"alice":{"token":"<16+ chars>","roles":["operator"]},"bob":{"token":"<16+ chars>","roles":["reviewer"]}}' `
  toolscope-api
```
The default build target (`full`) is the dashboard + API image above. Writable mode needs either `TOOLSCOPE_USERS` (per-user, below) or `TOOLSCOPE_API_TOKEN` (one shared token); with neither, anyone who can reach the port can start runs.

## Per-user reviewers (API)
`TOOLSCOPE_USERS` is a JSON object of named users, each with a token of 16+ characters and roles `operator` (start runs) and/or `reviewer` (approve/reject). When it is set:
- every mutating request needs a user's token (`X-API-Key` or `Authorization: Bearer`);
- the approval actor recorded in the audit trail is the authenticated user name, never the value in the request body;
- a user cannot approve or reject a run they started themselves (set `TOOLSCOPE_ALLOW_SELF_APPROVAL=1` to allow it);
- a malformed value stops the server at startup, and tokens are never returned by any endpoint.
Limit: the dashboard proxy still sends one shared service token to the backend, so dashboard users are not individually identified to the API.

## Dashboard login (optional)
Set `DASHBOARD_PASSWORD` and `DASHBOARD_SESSION_SECRET` (32+ random characters) on the **dashboard** host (server-side env vars only, never `NEXT_PUBLIC_*`). Visitors are then redirected to `/login`; a correct password sets a signed, expiring (12 h), `HttpOnly`, `SameSite=Strict` cookie, and the `/api` proxy rejects every call without it (401 `UNAUTHENTICATED`, except `/api/health`). Failed logins are throttled (5 per minute per client address, in memory). A password without a long secret fails closed: nobody can sign in. Leave both unset for the read-only public demo, which has nothing to protect.
Limits: one shared password, not per-user accounts or roles (per-user identity is the API's `TOOLSCOPE_USERS`); the throttle is per process; the cookie session cannot be revoked server-side before it expires (change the secret to invalidate all sessions); it gates the dashboard and does not replace the backend's token, role and approval checks. Verified locally against a production build with curl (redirect, 401s, wrong/right password, forged cookie, logout) and in a real browser via Playwright (redirect to the sign-in page, wrong-password message, sign-in, HttpOnly/SameSite=Strict cookie not readable from page JS, sign-out, protected pages redirecting again, no overflow on a phone-width screen). The Docker image was not rebuilt with the login.

## Background runs
`POST /runs` with `"wait": false` returns 202 immediately with status `running`; poll `GET /runs/{id}`. At most `TOOLSCOPE_MAX_CONCURRENT_RUNS` (default 4) run at once, more get 429 `BUSY`; live Gemini runs are additionally serialised so the daily request cap cannot be raced. If a worker crashes the run is closed as `error` with no action taken. Runs are threads inside one API process, so they do not survive a restart and there is no external queue; on startup the API closes any run left `running` by a previous process (older than twice `TOOLSCOPE_MAX_RUN_SECONDS` plus 30 s, so a run another process is still working on is not touched) as `error` / `INTERRUPTED`, with no action taken. Such a run is closed, not resumed.

## Postgres
Set `TOOLSCOPE_DB_URL=postgresql+psycopg://user:password@host:5432/dbname` and install `requirements-postgres.txt` (or build with `WITH_POSTGRES=1`). Tables are created on startup. For upgrading an existing database in place there are Alembic migrations (`requirements-migrations.txt`; `python scripts/migrate.py upgrade`, or `stamp-existing` once for a database the app created earlier). A test fails if the migrations and the models drift apart. The migrations are tested on SQLite (every run) and on Postgres 16 (`tests/test_postgres.py`, in a throwaway schema, including a no-drift check). `tests/test_postgres.py` runs against a real Postgres (set `TOOLSCOPE_TEST_POSTGRES_URL`); it includes six threads approving the same action at once, which records exactly one refund.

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
