"""Dependency checks for the process, the database, and the model file."""

from __future__ import annotations

from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas import HealthResponse

REQUIRED_TABLES = frozenset(
    {
        "customers",
        "sellers",
        "category_translations",
        "products",
        "orders",
        "order_items",
        "payments",
        "reviews",
    }
)


def build_health(session: Session, artifact: dict[str, Any] | None) -> HealthResponse:
    database = "ok"
    tables_ready = False
    try:
        session.execute(text("SELECT 1"))
        names = set(inspect(session.get_bind()).get_table_names())
        tables_ready = names >= REQUIRED_TABLES
    except SQLAlchemyError:
        database = "unavailable"
    model_loaded = artifact is not None
    status = "ok" if database == "ok" and tables_ready and model_loaded else "degraded"
    return HealthResponse(
        status=status,
        database=database,
        tables_ready=tables_ready,
        model_loaded=model_loaded,
    )
