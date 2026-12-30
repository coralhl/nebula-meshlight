#!/bin/sh
set -eu

echo "Applying database migrations..."
alembic upgrade head

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${APP_PORT:-8300}" \
  --proxy-headers \
  --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}"
