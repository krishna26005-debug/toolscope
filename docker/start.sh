#!/bin/sh
# One container, two processes: FastAPI on 127.0.0.1:8000 (internal only) and the Next.js dashboard on $PORT.
set -e
python -m uvicorn toolscope.api.app:app_factory --factory --host 127.0.0.1 --port 8000 &
API=$!
trap 'kill $API 2>/dev/null' EXIT
cd /app/web
HOSTNAME=0.0.0.0 PORT="${PORT:-3000}" BACKEND_URL=http://127.0.0.1:8000 exec node server.js
