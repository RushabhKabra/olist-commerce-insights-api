"""Order-level training rows from the same cleaned tables the API loads."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import TypedDict

from app.domain import DELIVERED_STATUS, category_label
from app.etl.prepare import prepare_tables
from app.etl.types import ItemRecord


class TrainingRow(TypedDict):
    order_id: str
    purchase_timestamp: str
    price: float
    freight_value: float
    item_count: int
    estimated_days: int
    same_state: int
    customer_state: str
    seller_state: str
    category: str
    late: int


def build_training_rows(data_dir: Path) -> list[TrainingRow]:
    prepared = prepare_tables(data_dir)
    customers = {row["customer_id"]: row for row in prepared.customers}
    sellers = {row["seller_id"]: row for row in prepared.sellers}
    products = {row["product_id"]: row for row in prepared.products}
    english = {row["category_name"]: row["category_name_english"] for row in prepared.categories}
    items_by_order: dict[str, list[ItemRecord]] = defaultdict(list)
    for item in prepared.items:
        items_by_order[item["order_id"]].append(item)

    rows: list[TrainingRow] = []
    for order in prepared.orders:
        if order["status"] != DELIVERED_STATUS or order["is_late"] is None:
            continue
        order_items = items_by_order.get(order["order_id"])
        if not order_items:
            continue
        primary = min(order_items, key=lambda item: (-item["price_cents"], item["seller_id"]))
        product = products[primary["product_id"]]
        portuguese = product["category_name"]
        translated = english.get(portuguese) if portuguese is not None else None
        customer = customers[order["customer_id"]]
        seller = sellers[primary["seller_id"]]
        rows.append(
            TrainingRow(
                order_id=order["order_id"],
                purchase_timestamp=order["purchase_timestamp"].isoformat(sep=" "),
                price=sum(item["price_cents"] for item in order_items) / 100,
                freight_value=sum(item["freight_cents"] for item in order_items) / 100,
                item_count=len(order_items),
                estimated_days=order["estimated_days"],
                same_state=int(customer["state"] == seller["state"]),
                customer_state=customer["state"],
                seller_state=seller["state"],
                category=category_label(translated, portuguese),
                late=int(order["is_late"]),
            )
        )
    rows.sort(key=lambda row: (row["purchase_timestamp"], row["order_id"]))
    return rows
