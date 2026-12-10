"""Score one order from purchase-time features."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.ml.features import FEATURE_ORDER
from app.schemas import LateDeliveryRequest, LateDeliveryResponse

MODEL_NAME = "logistic_regression"


def load_artifact(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    loaded = joblib.load(path)
    if not isinstance(loaded, dict):
        return None
    if "pipeline" not in loaded or "threshold" not in loaded:
        return None
    return loaded


def score_late_delivery(
    artifact: dict[str, Any],
    payload: LateDeliveryRequest,
) -> LateDeliveryResponse:
    same_state = payload.customer_state == payload.seller_state
    row = np.array(
        [
            [
                payload.price,
                payload.freight_value,
                payload.item_count,
                payload.estimated_days,
                1 if same_state else 0,
                payload.customer_state,
                payload.seller_state,
                payload.category,
            ]
        ],
        dtype=object,
    )
    if list(artifact.get("feature_order", FEATURE_ORDER)) != list(FEATURE_ORDER):
        raise RuntimeError("model artifact feature order does not match this build")
    raw = float(artifact["pipeline"].predict_proba(row)[0, 1])
    probability = round(raw, 4)
    threshold = float(artifact["threshold"])
    return LateDeliveryResponse(
        late_probability=probability,
        predicted_late=probability >= threshold,
        threshold=threshold,
        same_state=same_state,
        model=str(artifact.get("model_name", MODEL_NAME)),
    )
