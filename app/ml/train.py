"""Fit the late-delivery model and write the artifact plus holdout metrics.

The split is chronological: the earliest 80% of delivered orders train the model,
and the latest 20% are the holdout. The decision threshold maximizes F1 on the
training split only. Holdout numbers are reported once and are not used to pick
the model.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.ml.dataset import TrainingRow, build_training_rows
from app.ml.features import (
    CATEGORICAL_INDEXES,
    FEATURE_ORDER,
    MIN_CATEGORY_FREQUENCY,
    NUMERIC_INDEXES,
)

MODEL_NAME = "logistic_regression"
HOLDOUT_FRACTION = 0.2


def train_and_save(data_dir: Path, model_path: Path, metrics_path: Path) -> dict[str, Any]:
    rows = build_training_rows(data_dir)
    if len(rows) < 50:
        raise RuntimeError(f"not enough delivered orders to train: {len(rows)}")
    cut = int(len(rows) * (1 - HOLDOUT_FRACTION))
    train_rows = rows[:cut]
    test_rows = rows[cut:]
    pipeline = _pipeline()
    y_train = _labels(train_rows)
    y_test = _labels(test_rows)
    if len(set(y_train.tolist())) < 2:
        raise RuntimeError("training split has a single class")
    pipeline.fit(_matrix(train_rows), y_train)
    train_proba = pipeline.predict_proba(_matrix(train_rows))[:, 1]
    test_proba = pipeline.predict_proba(_matrix(test_rows))[:, 1]
    threshold, train_f1 = _best_f1_threshold(y_train, train_proba)
    metrics = _metrics(
        rows=rows,
        train_rows=train_rows,
        test_rows=test_rows,
        y_train=y_train,
        y_test=y_test,
        test_proba=test_proba,
        threshold=threshold,
        train_f1=train_f1,
        pipeline=pipeline,
    )
    artifact = {
        "pipeline": pipeline,
        "threshold": threshold,
        "model_name": MODEL_NAME,
        "feature_order": list(FEATURE_ORDER),
    }
    model_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, model_path)
    metrics_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    return metrics


def _pipeline() -> Pipeline:
    preprocessor = ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), NUMERIC_INDEXES),
            (
                "cat",
                OneHotEncoder(
                    handle_unknown="infrequent_if_exist",
                    min_frequency=MIN_CATEGORY_FREQUENCY,
                    sparse_output=False,
                ),
                CATEGORICAL_INDEXES,
            ),
        ]
    )
    return Pipeline(
        steps=[
            ("prep", preprocessor),
            (
                "model",
                LogisticRegression(
                    max_iter=1000,
                    class_weight="balanced",
                    solver="lbfgs",
                    random_state=42,
                ),
            ),
        ]
    )


def _matrix(rows: list[TrainingRow]) -> np.ndarray:
    return np.array(
        [
            [
                row["price"],
                row["freight_value"],
                row["item_count"],
                row["estimated_days"],
                row["same_state"],
                row["customer_state"],
                row["seller_state"],
                row["category"],
            ]
            for row in rows
        ],
        dtype=object,
    )


def _labels(rows: list[TrainingRow]) -> np.ndarray:
    return np.array([row["late"] for row in rows], dtype=int)


def _best_f1_threshold(y_true: np.ndarray, proba: np.ndarray) -> tuple[float, float]:
    best_threshold = 0.5
    best_f1 = -1.0
    for step in range(5, 96):
        threshold = step / 100
        score = float(f1_score(y_true, proba >= threshold, zero_division=0))
        if score > best_f1 or (score == best_f1 and threshold > best_threshold):
            best_f1 = score
            best_threshold = threshold
    return best_threshold, round(best_f1, 4)


def _classification(
    y_true: np.ndarray,
    proba: np.ndarray,
    threshold: float,
) -> dict[str, float | int]:
    predicted = proba >= threshold
    return {
        "precision": round(float(precision_score(y_true, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, predicted, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, predicted, zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_true, predicted)), 4),
        "predicted_positive_rate": round(float(predicted.mean()), 4),
    }


def _auc(y_true: np.ndarray, scores: np.ndarray) -> float | None:
    if len(np.unique(y_true)) < 2:
        return None
    return round(float(roc_auc_score(y_true, scores)), 4)


def _metrics(
    *,
    rows: list[TrainingRow],
    train_rows: list[TrainingRow],
    test_rows: list[TrainingRow],
    y_train: np.ndarray,
    y_test: np.ndarray,
    test_proba: np.ndarray,
    threshold: float,
    train_f1: float,
    pipeline: Pipeline,
) -> dict[str, Any]:
    import sklearn

    estimated_days = np.array([row["estimated_days"] for row in test_rows], dtype=float)
    different_state = np.array([1 - row["same_state"] for row in test_rows], dtype=float)
    holdout: dict[str, Any] = {
        "roc_auc": _auc(y_test, test_proba),
        "average_precision": None
        if len(np.unique(y_test)) < 2
        else round(float(average_precision_score(y_test, test_proba)), 4),
        "brier": round(float(brier_score_loss(y_test, test_proba)), 4) if len(test_rows) else None,
        "at_threshold": _classification(y_test, test_proba, threshold),
        "at_0_5": _classification(y_test, test_proba, 0.5),
    }
    return {
        "model_name": MODEL_NAME,
        "class_weight": "balanced",
        "solver": "lbfgs",
        "min_frequency": MIN_CATEGORY_FREQUENCY,
        "split": "chronological",
        "holdout_fraction": HOLDOUT_FRACTION,
        "threshold": threshold,
        "threshold_rule": (
            "Maximize F1 on the training split. Ties take the higher threshold. "
            "The holdout was not used to choose it."
        ),
        "train_f1_at_threshold": train_f1,
        "n_rows": len(rows),
        "n_train": len(train_rows),
        "n_test": len(test_rows),
        "late_train": int(y_train.sum()),
        "late_test": int(y_test.sum()),
        "train_purchase_start": train_rows[0]["purchase_timestamp"],
        "train_purchase_end": train_rows[-1]["purchase_timestamp"],
        "test_purchase_start": test_rows[0]["purchase_timestamp"],
        "test_purchase_end": test_rows[-1]["purchase_timestamp"],
        "positive_rate_train": round(float(y_train.mean()), 4),
        "positive_rate_test": round(float(y_test.mean()), 4),
        "holdout": holdout,
        "baselines": {
            "majority_class_accuracy": round(float(1 - y_test.mean()), 4),
            "shorter_promise_roc_auc": _auc(y_test, -estimated_days),
            "different_state_roc_auc": _auc(y_test, different_state),
        },
        "coefficients": _coefficients(pipeline),
        "features": list(FEATURE_ORDER),
        "label": "Delivered calendar date is after the estimated calendar date.",
        "primary_seller": "Highest item price, then lowest seller_id.",
        "sklearn_version": sklearn.__version__,
        "limitation": (
            "class_weight='balanced' makes late_probability a ranking score, not a "
            "calibrated frequency. About 7% of delivered orders are late. "
            "Categories seen on fewer than "
            f"{MIN_CATEGORY_FREQUENCY} training orders share one weight, and so does "
            "any category absent from training."
        ),
    }


def _coefficients(pipeline: Pipeline) -> dict[str, list[dict[str, float | str]]]:
    preprocessor: ColumnTransformer = pipeline.named_steps["prep"]
    model: LogisticRegression = pipeline.named_steps["model"]
    names = [_pretty_feature(str(name)) for name in preprocessor.get_feature_names_out()]
    paired = sorted(zip(names, model.coef_[0], strict=True), key=lambda item: float(item[1]))
    negative = [
        {"feature": name, "coefficient": round(float(value), 4)}
        for name, value in paired[:8]
        if float(value) < 0
    ]
    positive = [
        {"feature": name, "coefficient": round(float(value), 4)}
        for name, value in reversed(paired[-8:])
        if float(value) > 0
    ]
    return {"positive": positive, "negative": negative}


def _pretty_feature(name: str) -> str:
    numeric = ["price", "freight_value", "item_count", "estimated_days", "same_state"]
    categorical = ["customer_state", "seller_state", "category"]
    if name.startswith("num__"):
        token = name.split("__", 1)[1]
        index = int(token[1:]) if token.startswith("x") else int(token)
        return numeric[index]
    if name.startswith("cat__"):
        body = name.split("__", 1)[1]
        column_token, value = body.split("_", 1)
        # Names look like x5_SP. x5 is the original matrix column, and the
        # categorical block starts at column 5.
        column_index = int(column_token[1:]) - NUMERIC_INDEXES[-1] - 1
        cleaned = value.removesuffix("_sklearn")
        return f"{categorical[column_index]}={cleaned}"
    return name
