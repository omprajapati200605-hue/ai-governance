#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
. venv/bin/activate
set -a
. ./.env
set +a

export APP_ENV=production
: "${APP_SECRET:?Set a persistent APP_SECRET in .env}"
: "${APP_ALLOWED_HOSTS:?Set comma-separated production hostnames in .env}"

exec gunicorn app.main:app \
  --worker-class uvicorn_worker.UvicornWorker \
  --workers "${APP_WORKERS:-2}" \
  --bind 127.0.0.1:8000 \
  --forwarded-allow-ips=127.0.0.1 \
  --access-logfile - \
  --error-logfile - \
  --timeout 120
