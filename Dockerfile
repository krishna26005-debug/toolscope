# ToolScope public-demo image: Next.js dashboard + FastAPI backend, read-only. No API keys inside.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund --legacy-peer-deps
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src \
    TOOLSCOPE_PUBLIC_DEMO=1 TOOLSCOPE_ALLOW_LIVE=0 PORT=3000
WORKDIR /app
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY data/fictional_orders ./data/fictional_orders
COPY data/policies ./data/policies
COPY data/fixtures ./data/fixtures
COPY benchmarks ./benchmarks
COPY reports ./reports
COPY docs ./docs
COPY --from=web /web/.next/standalone ./web
COPY --from=web /web/.next/static ./web/.next/static
COPY --from=web /web/public ./web/public
COPY docker/start.sh ./start.sh
RUN useradd -m appuser && chmod +x start.sh && mkdir -p data reports && chown -R appuser /app
USER appuser
EXPOSE 3000
HEALTHCHECK CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["./start.sh"]
