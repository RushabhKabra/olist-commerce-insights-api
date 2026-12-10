#!/usr/bin/env bash
# Load the committed sample, then serve. Retries cover Postgres startup.
set -euo pipefail

cd "$(dirname "$0")/.."

attempts=15
for ((attempt = 1; attempt <= attempts; attempt++)); do
  if python -m app.etl load --data-dir data/sample; then
    break
  fi
  if ((attempt == attempts)); then
    echo "database load failed" >&2
    exit 1
  fi
  echo "waiting for the database (${attempt}/${attempts})" >&2
  sleep 2
done

exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
