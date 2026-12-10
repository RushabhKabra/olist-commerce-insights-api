"""Order, customer, and seller lookups, including the calendar-late definition."""

from __future__ import annotations

import csv
from datetime import datetime

from fastapi.testclient import TestClient

from app.domain import cents_to_reais
from app.etl.types import PreparedTables
from tests.conftest import SAMPLE
from tests.reference import repeat_customer_id


def test_order_detail_matches_the_raw_csv(client: TestClient) -> None:
    orders = _rows("olist_orders_dataset.csv")
    items = _rows("olist_order_items_dataset.csv")
    customers = {row["customer_id"]: row for row in _rows("olist_customers_dataset.csv")}
    delivered = next(
        row
        for row in orders
        if row["order_status"] == "delivered" and row["order_delivered_customer_date"]
    )
    body = client.get(f"/orders/{delivered['order_id']}").json()
    assert body["status"] == delivered["order_status"]
    assert body["purchase_timestamp"].replace("T", " ") == delivered["order_purchase_timestamp"]
    item_rows = [row for row in items if row["order_id"] == delivered["order_id"]]
    cents = round(sum(float(row["price"]) for row in item_rows) * 100)
    assert body["total_price"] == cents_to_reais(cents)
    assert body["customer"]["state"] == customers[delivered["customer_id"]]["customer_state"]
    delivered_at = datetime.fromisoformat(delivered["order_delivered_customer_date"])
    estimated = datetime.fromisoformat(delivered["order_estimated_delivery_date"])
    assert body["is_late"] is (delivered_at.date() > estimated.date())


def test_same_day_delivery_is_not_late_and_a_later_day_is(client: TestClient) -> None:
    orders = _rows("olist_orders_dataset.csv")
    same_day = None
    later_day = None
    for row in orders:
        if row["order_status"] != "delivered" or not row["order_delivered_customer_date"]:
            continue
        delivered = datetime.fromisoformat(row["order_delivered_customer_date"])
        estimated = datetime.fromisoformat(row["order_estimated_delivery_date"])
        if delivered > estimated and delivered.date() == estimated.date():
            same_day = row["order_id"]
        if delivered.date() > estimated.date():
            later_day = row["order_id"]
    assert same_day is not None
    assert later_day is not None
    assert client.get(f"/orders/{same_day}").json()["is_late"] is False
    assert client.get(f"/orders/{later_day}").json()["is_late"] is True


def test_unknown_and_invalid_ids(client: TestClient) -> None:
    missing = "0" * 32
    assert client.get(f"/orders/{missing}").status_code == 404
    assert client.get(f"/customers/{missing}").status_code == 404
    assert client.get(f"/sellers/{missing}").status_code == 404
    assert client.get("/orders/not-an-id").status_code == 422
    assert client.get("/customers/not-an-id").status_code == 422


def test_repeat_customer_and_seller_detail(client: TestClient, prepared: PreparedTables) -> None:
    unique_id = repeat_customer_id(prepared)
    body = client.get(f"/customers/{unique_id}").json()
    assert body["order_count"] >= 4
    assert body["customer_unique_id"] == unique_id
    assert len(body["state"]) == 2
    assert body["recency_days"] is not None
    assert body["recency_days"] >= 0

    sellers = client.get("/analytics/sellers", params={"limit": 1}).json()
    seller_id = sellers["sellers"][0]["seller_id"]
    detail = client.get(f"/sellers/{seller_id}").json()
    assert detail["seller_id"] == seller_id
    assert detail["revenue"] == sellers["sellers"][0]["revenue"]
    assert detail["late_rate"] == sellers["sellers"][0]["late_rate"]
    assert detail["top_categories"]
    assert detail["city"]


def _rows(name: str) -> list[dict[str, str]]:
    with (SAMPLE / name).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))
