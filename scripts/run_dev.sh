#!/usr/bin/env bash
# Load the sample warehouse and start the API with reload.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

python -m app.etl load --data-dir data/sample
exec python -m uvicorn app.main:app --reload --host 127.0.0.1 --port "${PORT:-8000}"
