#!/bin/sh
# Start both services inside the HF Space container.
# Backend on 127.0.0.1:8000 (proxied by Next via rewrites), frontend on $PORT.
set -e

cd /app/backend
python3 -m uvicorn app.main:app \
    --host 127.0.0.1 --port 8000 --workers 1 \
    --proxy-headers --forwarded-allow-ips='*' &
BACKEND_PID=$!

cd /app/frontend
PORT="${PORT:-3000}" HOSTNAME=0.0.0.0 node server.js &
FRONTEND_PID=$!

# If either dies, stop the other and exit so HF restarts the container.
wait -n "$BACKEND_PID" "$FRONTEND_PID"
kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null
exit 1
