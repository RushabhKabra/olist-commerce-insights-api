"""Late-delivery score from features known when the order is placed."""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, HTTPException, Request

from app.schemas import LateDeliveryRequest, LateDeliveryResponse
from app.services.predict import score_late_delivery

router = APIRouter(tags=["Prediction"])


@router.post(
    "/predict/late-delivery",
    response_model=LateDeliveryResponse,
    summary="Probability that a delivery will miss the estimated date",
    description=(
        "Features are known at purchase: states, price, freight, unit count, "
        "category, and the promised number of calendar days. same_state is derived. "
        "late_probability is a ranking score from a class-balanced logistic regression, "
        "not a calibrated frequency. The threshold maximizes training F1. "
        "Holdout metrics are in models/metrics.json."
    ),
)
def predict_late_delivery(payload: LateDeliveryRequest, request: Request) -> LateDeliveryResponse:
    artifact = cast(dict[str, Any] | None, request.app.state.artifact)
    if artifact is None:
        raise HTTPException(status_code=503, detail="late-delivery model is not available")
    return score_late_delivery(artifact, payload)
