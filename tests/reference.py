"""Independent aggregations over prepared tables.

These functions restate the metric definitions in plain Python so the API tests
are not comparing the SQL to itself.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from app.domain import DELIVERED_STATUS, category_label
from app.etl.types import ItemRecord, OrderRecord, PreparedTables

EXCLUDED = frozenset({"canceled", "unavailable"})


def english_by_category(prepared: PreparedTables) -> dict[str, str | None]:
    return {row["category_name"]: row["category_name_english"] for row in prepared.categories}


def product_label(prepared: PreparedTables, product_id: str) -> str:
    products = {row["product_id"]: row for row in prepared.products}
    english = english_by_category(prepared)
    product = products[product_id]
    name = product["category_name"]
    translated = english.get(name) if name is not None else None
    return category_label(translated, name)


def qualifying_items(
    prepared: PreparedTables,
    *,
    state: str | None = None,
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[tuple[ItemRecord, OrderRecord]]:
    orders = {row["order_id"]: row for row in prepared.orders}
    customers = {row["customer_id"]: row for row in prepared.customers}
    kept: list[tuple[ItemRecord, OrderRecord]] = []
    for item in prepared.items:
        order = orders[item["order_id"]]
        if order["status"] in EXCLUDED:
            continue
        customer = customers[order["customer_id"]]
        if state is not None and customer["state"] != state:
            continue
        purchased = order["purchase_timestamp"].date()
        if date_from is not None and purchased < date_from:
            continue
        if date_to is not None and purchased > date_to:
            continue
        if category is not None and product_label(prepared, item["product_id"]) != category:
            continue
        kept.append((item, order))
    return kept


def revenue_cents(prepared: PreparedTables, **filters: object) -> tuple[int, int]:
    items = qualifying_items(prepared, **filters)  # type: ignore[arg-type]
    orders = {order["order_id"] for _, order in items}
    return sum(item["price_cents"] for item, _ in items), len(orders)


def order_matches_category(prepared: PreparedTables, order_id: str, category: str | None) -> bool:
    if category is None:
        return True
    return any(
        item["order_id"] == order_id and product_label(prepared, item["product_id"]) == category
        for item in prepared.items
    )


def delivery_totals(
    prepared: PreparedTables,
    *,
    state: str | None = None,
    category: str | None = None,
) -> tuple[int, int]:
    customers = {row["customer_id"]: row for row in prepared.customers}
    orders = 0
    late = 0
    for order in prepared.orders:
        if order["status"] != DELIVERED_STATUS or order["is_late"] is None:
            continue
        if state is not None and customers[order["customer_id"]]["state"] != state:
            continue
        if not order_matches_category(prepared, order["order_id"], category):
            continue
        orders += 1
        late += int(order["is_late"])
    return orders, late


def seller_revenue(prepared: PreparedTables) -> dict[str, int]:
    totals: dict[str, int] = defaultdict(int)
    for item, _order in qualifying_items(prepared):
        totals[item["seller_id"]] += item["price_cents"]
    return dict(totals)


def review_score_counts(prepared: PreparedTables) -> dict[int, int]:
    orders = {row["order_id"]: row for row in prepared.orders}
    counts: dict[int, int] = defaultdict(int)
    for review in prepared.reviews:
        order = orders[review["order_id"]]
        if order["status"] in EXCLUDED:
            continue
        counts[review["score"]] += 1
    return dict(counts)


def payment_cents(prepared: PreparedTables) -> dict[str, int]:
    orders = {row["order_id"]: row for row in prepared.orders}
    totals: dict[str, int] = defaultdict(int)
    for payment in prepared.payments:
        order = orders[payment["order_id"]]
        if order["status"] in EXCLUDED:
            continue
        totals[payment["payment_type"]] += payment["value_cents"]
    return dict(totals)


def repeat_customer_id(prepared: PreparedTables) -> str:
    orders = {row["order_id"]: row for row in prepared.orders}
    customers = {row["customer_id"]: row for row in prepared.customers}
    counts: dict[str, int] = defaultdict(int)
    for order in orders.values():
        counts[customers[order["customer_id"]]["customer_unique_id"]] += 1
    ranked = sorted((count, unique_id) for unique_id, count in counts.items())
    count, unique_id = ranked[-1]
    if count < 4:
        raise AssertionError("sample has no customer with 4 orders")
    return unique_id


def raw_purchase(value: str) -> datetime:
    return datetime.fromisoformat(value)
