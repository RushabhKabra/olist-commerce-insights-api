"""The committed sample is a real, consistent subset."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import datetime

from tests.conftest import SAMPLE

MONTHS = [f"{year}-{month:02d}" for year in (2017, 2018) for month in range(1, 13)]
MONTHS = [month for month in MONTHS if "2017-01" <= month <= "2018-08"]


def _rows(name: str) -> list[dict[str, str]]:
    with (SAMPLE / name).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def test_manifest_hashes_match_the_files() -> None:
    manifest = json.loads((SAMPLE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["mirror_commit"] == "d9e49802f3e92d09ee94ab9ccc5e457f207a8959"
    assert manifest["orders"] == 400
    assert manifest["license"] == "CC BY-NC-SA 4.0"
    for name, info in manifest["files"].items():
        path = SAMPLE / name
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == info["sha256"]
        with path.open(newline="", encoding="utf-8-sig") as handle:
            assert sum(1 for _ in csv.DictReader(handle)) == info["rows"]


def test_sample_covers_the_selection_guarantees() -> None:
    orders = _rows("olist_orders_dataset.csv")
    customers = _rows("olist_customers_dataset.csv")
    items = _rows("olist_order_items_dataset.csv")
    payments = _rows("olist_order_payments_dataset.csv")
    reviews = _rows("olist_order_reviews_dataset.csv")
    products = _rows("olist_products_dataset.csv")
    sellers = _rows("olist_sellers_dataset.csv")
    translation = _rows("product_category_name_translation.csv")

    assert len(orders) == 400
    assert len(translation) == 71
    assert len({row["order_id"] for row in orders}) == 400

    order_ids = {row["order_id"] for row in orders}
    customer_ids = {row["customer_id"] for row in customers}
    product_ids = {row["product_id"] for row in products}
    seller_ids = {row["seller_id"] for row in sellers}
    assert {row["customer_id"] for row in orders} <= customer_ids
    assert {row["order_id"] for row in items} <= order_ids
    assert {row["product_id"] for row in items} <= product_ids
    assert {row["seller_id"] for row in items} <= seller_ids
    assert {row["order_id"] for row in payments} <= order_ids
    assert {row["order_id"] for row in reviews} <= order_ids

    unique_of = {row["customer_id"]: row["customer_unique_id"] for row in customers}
    counts: Counter[str] = Counter(unique_of[row["customer_id"]] for row in orders)
    assert max(counts.values()) >= 4

    statuses = Counter(row["order_status"] for row in orders)
    assert statuses["canceled"] >= 10
    months = {row["order_purchase_timestamp"][:7] for row in orders}
    assert set(MONTHS) <= months

    calendar_late = 0
    same_day_late = 0
    for row in orders:
        if row["order_status"] != "delivered" or not row["order_delivered_customer_date"]:
            continue
        delivered = datetime.fromisoformat(row["order_delivered_customer_date"])
        estimated = datetime.fromisoformat(row["order_estimated_delivery_date"])
        if delivered.date() > estimated.date():
            calendar_late += 1
        if delivered > estimated and delivered.date() == estimated.date():
            same_day_late += 1
    assert calendar_late >= 5
    assert same_day_late >= 5


def test_source_file_credits_olist() -> None:
    text = (SAMPLE / "SOURCE.txt").read_text(encoding="utf-8")
    assert "CC BY-NC-SA 4.0" in text
    assert "kaggle.com/datasets/olistbr/brazilian-ecommerce" in text
    assert "d9e49802f3e92d09ee94ab9ccc5e457f207a8959" in text
