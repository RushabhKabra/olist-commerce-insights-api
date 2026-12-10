"""Fixtures: one loaded sample database for the API tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.etl.load import load_olist
from app.etl.prepare import prepare_tables
from app.etl.types import PreparedTables
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
MODEL = ROOT / "models" / "late_delivery.joblib"
METRICS = ROOT / "models" / "metrics.json"


@pytest.fixture(scope="session")
def prepared() -> PreparedTables:
    return prepare_tables(SAMPLE)


@pytest.fixture(scope="session")
def database_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    path = tmp_path_factory.mktemp("warehouse") / "olist.db"
    url = f"sqlite:///{path}"
    load_olist(SAMPLE, url)
    return url


@pytest.fixture(scope="session")
def client(database_url: str) -> Iterator[TestClient]:
    settings = Settings(
        database_url=database_url,
        log_level="WARNING",
        model_path=MODEL,
        metrics_path=METRICS,
    )
    application = create_app(settings)
    with TestClient(application) as test_client:
        yield test_client
