"""Train the late-delivery model from an Olist CSV directory.

Example: ``python scripts/train_model.py --data-dir data/raw``
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ml.train import train_and_save  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--model-out", type=Path, default=Path("models/late_delivery.joblib"))
    parser.add_argument("--metrics-out", type=Path, default=Path("models/metrics.json"))
    args = parser.parse_args(argv)
    metrics = train_and_save(args.data_dir, args.model_out, args.metrics_out)
    summary = {
        "n_rows": metrics["n_rows"],
        "n_train": metrics["n_train"],
        "n_test": metrics["n_test"],
        "threshold": metrics["threshold"],
        "roc_auc": metrics["holdout"]["roc_auc"],
        "average_precision": metrics["holdout"]["average_precision"],
        "f1": metrics["holdout"]["at_threshold"]["f1"],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
