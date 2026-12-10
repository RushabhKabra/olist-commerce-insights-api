#!/usr/bin/env bash
# Load data/sample into the database from DATABASE_URL, or SQLite by default.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

python -m app.etl load --data-dir data/sample
