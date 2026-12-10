"""Replace the warehouse tables with a prepared extract."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from sqlalchemy import Table, insert, text

from app.db import Base, make_engine
from app.etl.prepare import prepare_tables
from app.etl.types import LoadReport
from app.models import (
    CategoryTranslation,
    Customer,
    Order,
    OrderItem,
    Payment,
    Product,
    Review,
    Seller,
)

# Stay under SQLite's historical 999 bound-variable limit on the widest row.
_INSERT_CHUNK = 40


def load_olist(data_dir: Path, database_url: str) -> LoadReport:
    prepared = prepare_tables(data_dir)
    engine = make_engine(database_url)
    loaded: dict[str, int] = {}
    try:
        with engine.begin() as connection:
            if engine.dialect.name == "sqlite":
                connection.execute(text("PRAGMA foreign_keys=OFF"))
            Base.metadata.drop_all(connection)
            Base.metadata.create_all(connection)
            if engine.dialect.name == "sqlite":
                connection.execute(text("PRAGMA foreign_keys=ON"))
            batches: tuple[tuple[Any, str, Sequence[Any]], ...] = (
                (CategoryTranslation.__table__, "categories", prepared.categories),
                (Customer.__table__, "customers", prepared.customers),
                (Seller.__table__, "sellers", prepared.sellers),
                (Product.__table__, "products", prepared.products),
                (Order.__table__, "orders", prepared.orders),
                (OrderItem.__table__, "order_items", prepared.items),
                (Payment.__table__, "payments", prepared.payments),
                (Review.__table__, "reviews", prepared.reviews),
            )
            for table, name, rows in batches:
                _insert_rows(connection, table, rows)
                loaded[name] = len(rows)
    finally:
        engine.dispose()
    return LoadReport(loaded=loaded, dropped=prepared.dropped)


def _insert_rows(connection: Any, table: Table, rows: Sequence[Any]) -> None:
    statement = insert(table)
    for start in range(0, len(rows), _INSERT_CHUNK):
        chunk = cast(Sequence[dict[str, Any]], rows[start : start + _INSERT_CHUNK])
        connection.execute(statement, chunk)
