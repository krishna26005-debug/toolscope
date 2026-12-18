# ToolScope public-demo image: Next.js dashboard + FastAPI backend, read-only. No API keys inside.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund --legacy-peer-deps
COPY frontend/ ./
RUN npm run build

# ---- API only (no Node, no dashboard): `docker build --target api -t toolscope-api .` --------------------------------
# Starts read-only (public demo). For a private deployment set TOOLSCOPE_PUBLIC_DEMO=0 and TOOLSCOPE_USERS or TOOLSCOPE_API_TOKEN.
FROM python:3.11-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src \
    TOOLSCOPE_PUBLIC_DEMO=1 TOOLSCOPE_ALLOW_LIVE=0 PORT=8000
WORKDIR /app
COPY requirements.txt requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Postgres driver is optional: build with --build-arg WITH_POSTGRES=1 to include it
ARG WITH_POSTGRES=0
RUN if [ "$WITH_POSTGRES" = "1" ]; then pip install --no-cache-dir -r requirements-postgres.txt; fi
COPY src ./src
COPY data/fictional_orders ./data/fictional_orders
COPY data/policies ./data/policies
COPY data/fixtures ./data/fixtures
COPY benchmarks ./benchmarks
COPY reports ./reports
COPY docs ./docs
RUN useradd -m appuser && mkdir -p data reports && chown -R appuser /app
USER appuser
EXPOSE 8000
HEALTHCHECK CMD python -c "import os,urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health',timeout=3)" || exit 1
CMD ["sh", "-c", "exec python -m uvicorn toolscope.api.app:app_factory --factory --app-dir src --host 0.0.0.0 --port ${PORT:-8000}"]

# ---- Full public-demo image (default target): Next.js dashboard + API ---------------------------------------------------
FROM api AS full
ENV PORT=3000
USER root
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /web/.next/standalone ./web
COPY --from=web /web/.next/static ./web/.next/static
COPY --from=web /web/public ./web/public
COPY docker/start.sh ./start.sh
RUN chmod +x start.sh && chown -R appuser /app
USER appuser
EXPOSE 3000
HEALTHCHECK CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["./start.sh"]
