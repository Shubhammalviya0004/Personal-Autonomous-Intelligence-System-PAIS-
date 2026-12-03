#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
if [ "${1:-backend}" = "frontend" ]; then
    cd frontend
    exec npm run dev
fi
export PYTHONPATH=backend
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --workers 1 --no-proxy-headers
