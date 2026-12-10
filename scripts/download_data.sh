#!/usr/bin/env bash
# Download the Olist CSVs into data/raw (or the directory passed as $1).
# With KAGGLE_USERNAME and KAGGLE_KEY set, uses the Kaggle CLI if it is on PATH,
# otherwise kagglehub. Without credentials, downloads the same files from the
# public Olist GitHub mirror at a pinned commit.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$ROOT/data/raw}"
MIRROR_COMMIT="d9e49802f3e92d09ee94ab9ccc5e457f207a8959"
FILES=(
  olist_customers_dataset.csv
  olist_geolocation_dataset.csv
  olist_order_items_dataset.csv
  olist_order_payments_dataset.csv
  olist_order_reviews_dataset.csv
  olist_orders_dataset.csv
  olist_products_dataset.csv
  olist_sellers_dataset.csv
  product_category_name_translation.csv
)

mkdir -p "$DEST"

download_github() {
  local base="https://raw.githubusercontent.com/olist/work-at-olist-data/${MIRROR_COMMIT}/datasets"
  local name
  for name in "${FILES[@]}"; do
    echo "downloading ${name}"
    curl -fsSL "${base}/${name}" -o "${DEST}/${name}"
  done
}

if [[ -n "${KAGGLE_USERNAME:-}" && -n "${KAGGLE_KEY:-}" ]]; then
  if command -v kaggle >/dev/null 2>&1; then
    kaggle datasets download -d olistbr/brazilian-ecommerce -p "$DEST" --unzip
  else
    python3 -m pip install --user kagglehub
    DEST_DIR="$DEST" python3 - <<'PY'
import os
import shutil
from pathlib import Path

import kagglehub

source = Path(kagglehub.dataset_download("olistbr/brazilian-ecommerce"))
dest = Path(os.environ["DEST_DIR"])
dest.mkdir(parents=True, exist_ok=True)
for path in source.glob("*.csv"):
    shutil.copy2(path, dest / path.name)
print(f"copied CSVs from {source} to {dest}")
PY
  fi
else
  echo "KAGGLE_USERNAME and KAGGLE_KEY are not set."
  echo "Downloading the public CSVs from the Olist GitHub mirror (${MIRROR_COMMIT})."
  download_github
fi

echo "Files in ${DEST}:"
ls -lh "${DEST}"/*.csv
