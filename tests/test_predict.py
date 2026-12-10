"""The late-delivery model scores a row and reports the holdout it was trained on."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.ml.features import FEATURE_ORDER
from app.ml.train import train_and_save
from tests.conftest import METRICS, MODEL, SAMPLE


def test_predict_is_deterministic_and_validated(client: TestClient) -> None:
    payload = {
        "customer_state": "SP",
        "seller_state": "sp",
        "price": 129.9,
        "freight_value": 15.5,
        "item_count": 2,
        "category": "bed_bath_table",
        "estimated_days": 12,
    }
    first = client.post("/predict/late-delivery", json=payload)
    second = client.post("/predict/late-delivery", json=payload)
    assert first.status_code == 200
    body = first.json()
    assert body == second.json()
    assert 0 <= body["late_probability"] <= 1
    assert body["predicted_late"] is (body["late_probability"] >= body["threshold"])
    assert body["same_state"] is True
    assert body["model"] == "logistic_regression"

    unknown = dict(payload, category="not_a_real_category")
    scored = client.post("/predict/late-delivery", json=unknown)
    assert scored.status_code == 200
    assert 0 <= scored.json()["late_probability"] <= 1

    invalid = [
        dict(payload, price=-1),
        dict(payload, customer_state="ZZ"),
        dict(payload, item_count=0),
        dict(payload, estimated_days=0),
    ]
    for bad in invalid:
        assert client.post("/predict/late-delivery", json=bad).status_code == 422


def test_artifact_matches_the_full_holdout() -> None:
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    artifact = joblib.load(MODEL)
    assert metrics["n_rows"] > 90_000
    assert metrics["n_train"] + metrics["n_test"] == metrics["n_rows"]
    assert metrics["late_train"] + metrics["late_test"] > 1_000
    assert metrics["split"] == "chronological"
    assert metrics["holdout"]["roc_auc"] == 0.6989
    assert metrics["baselines"]["shorter_promise_roc_auc"] == 0.7503
    assert metrics["holdout"]["at_threshold"]["f1"] == 0.1057
    assert artifact["threshold"] == metrics["threshold"]
    assert artifact["model_name"] == metrics["model_name"]
    assert list(artifact["feature_order"]) == list(FEATURE_ORDER)
    holdout = metrics["holdout"]["at_threshold"]
    for key in ("precision", "recall", "f1", "accuracy"):
        assert 0 <= holdout[key] <= 1


def test_training_smoke_on_the_sample(tmp_path: Path) -> None:
    metrics = train_and_save(SAMPLE, tmp_path / "model.joblib", tmp_path / "metrics.json")
    assert metrics["n_rows"] > 100
    assert metrics["n_train"] + metrics["n_test"] == metrics["n_rows"]
    artifact = joblib.load(tmp_path / "model.joblib")
    assert artifact["pipeline"] is not None


def test_missing_model_is_a_503(tmp_path: Path) -> None:
    database = tmp_path / "empty.db"
    settings = Settings(
        database_url=f"sqlite:///{database}",
        log_level="WARNING",
        model_path=tmp_path / "missing.joblib",
        metrics_path=tmp_path / "missing.json",
    )
    with TestClient(create_app(settings)) as client:
        health = client.get("/health")
        assert health.status_code == 503
        assert health.json()["model_loaded"] is False
        assert (
            client.post(
                "/predict/late-delivery",
                json={
                    "customer_state": "SP",
                    "seller_state": "RJ",
                    "price": 10,
                    "freight_value": 1,
                    "item_count": 1,
                    "category": "toys",
                    "estimated_days": 10,
                },
            ).status_code
            == 503
        )


def test_health_and_openapi(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body == {
        "status": "ok",
        "database": "ok",
        "tables_ready": True,
        "model_loaded": True,
    }
    paths = client.get("/openapi.json").json()["paths"]
    expected = {
        "/health",
        "/analytics/revenue",
        "/analytics/categories",
        "/analytics/sellers",
        "/analytics/delivery",
        "/analytics/reviews",
        "/analytics/payments",
        "/analytics/customers/rfm",
        "/orders/{order_id}",
        "/customers/{customer_unique_id}",
        "/sellers/{seller_id}",
        "/predict/late-delivery",
    }
    assert expected <= set(paths)
