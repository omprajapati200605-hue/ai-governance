#!/usr/bin/env bash
cd "$(dirname "$0")" && . venv/bin/activate && set -a && . ./.env && set +a
echo "Open http://127.0.0.1:8000   (Ctrl+C to stop)"
exec uvicorn app.main:app --host 127.0.0.1 --port 8000
