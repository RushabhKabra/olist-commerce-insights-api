"""Build the committed sample from a full Olist extract.

The sample is a deterministic 400-order subset. Field values are copied verbatim.
Run: ``python scripts/build_sample.py --source /path/to/raw --dest data/sample``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

TARGET_ORDERS = 400
REPEAT_MIN_ORDERS = 4
CANCELED_ORDERS = 10
CALENDAR_LATE_MIN = 5
SAME_DAY_LATE_MIN = 5
MONTHS = [f"{year}-{month:02d}" for year in (2017, 2018) for month in range(1, 13)]
MONTHS = [month for month in MONTHS if "2017-01" <= month <= "2018-08"]
MIRROR_COMMIT = "d9e49802f3e92d09ee94ab9ccc5e457f207a8959"

ORDER_FILE = "olist_orders_dataset.csv"
CUSTOMER_FILE = "olist_customers_dataset.csv"
ITEM_FILE = "olist_order_items_dataset.csv"
PAYMENT_FILE = "olist_order_payments_dataset.csv"
REVIEW_FILE = "olist_order_reviews_dataset.csv"
PRODUCT_FILE = "olist_products_dataset.csv"
SELLER_FILE = "olist_sellers_dataset.csv"
TRANSLATION_FILE = "product_category_name_translation.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--dest", type=Path, default=Path("data/sample"))
    args = parser.parse_args(argv)
    write_sample(args.source, args.dest)
    return 0


def write_sample(source: Path, dest: Path) -> None:
    orders = _read(source / ORDER_FILE)
    customers = _read(source / CUSTOMER_FILE)
    items = _read(source / ITEM_FILE)
    payments = _read(source / PAYMENT_FILE)
    reviews = _read(source / REVIEW_FILE)
    products = _read(source / PRODUCT_FILE)
    sellers = _read(source / SELLER_FILE)

    selected = _select_order_ids(orders, customers)
    order_ids = set(selected)
    orders_out = [row for row in orders if row["order_id"] in order_ids]
    customer_ids = {row["customer_id"] for row in orders_out}
    customers_out = [row for row in customers if row["customer_id"] in customer_ids]
    items_out = [row for row in items if row["order_id"] in order_ids]
    product_ids = {row["product_id"] for row in items_out}
    seller_ids = {row["seller_id"] for row in items_out}
    products_out = [row for row in products if row["product_id"] in product_ids]
    sellers_out = [row for row in sellers if row["seller_id"] in seller_ids]
    payments_out = [row for row in payments if row["order_id"] in order_ids]
    reviews_out = [row for row in reviews if row["order_id"] in order_ids]

    dest.mkdir(parents=True, exist_ok=True)
    _write(dest / ORDER_FILE, orders_out, ("order_id",))
    _write(dest / CUSTOMER_FILE, customers_out, ("customer_id",))
    _write(dest / ITEM_FILE, items_out, ("order_id", "order_item_id"))
    _write(dest / PAYMENT_FILE, payments_out, ("order_id", "payment_sequential"))
    _write(dest / REVIEW_FILE, reviews_out, ("review_id", "order_id"))
    _write(dest / PRODUCT_FILE, products_out, ("product_id",))
    _write(dest / SELLER_FILE, sellers_out, ("seller_id",))
    shutil.copyfile(source / TRANSLATION_FILE, dest / TRANSLATION_FILE)

    status_counts = Counter(row["order_status"] for row in orders_out)
    manifest = {
        "dataset": "Olist Brazilian E-Commerce Public Dataset",
        "license": "CC BY-NC-SA 4.0",
        "kaggle_url": "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
        "mirror_url": "https://github.com/olist/work-at-olist-data",
        "mirror_commit": MIRROR_COMMIT,
        "orders": len(orders_out),
        "status_counts": dict(sorted(status_counts.items())),
        "files": {
            path.name: {"rows": _data_rows(path), "sha256": _sha256(path)}
            for path in sorted(dest.glob("*.csv"))
        },
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (dest / "SOURCE.txt").write_text(_source_text(status_counts, len(orders_out)), encoding="utf-8")
    summary = {"orders": len(orders_out), "status_counts": manifest["status_counts"]}
    print(json.dumps(summary, indent=2))


def _select_order_ids(
    orders: list[dict[str, str]],
    customers: list[dict[str, str]],
) -> list[str]:
    unique_of = {row["customer_id"]: row["customer_unique_id"] for row in customers}
    by_unique: dict[str, list[str]] = defaultdict(list)
    order_by_id = {row["order_id"]: row for row in orders}
    for order in orders:
        by_unique[unique_of[order["customer_id"]]].append(order["order_id"])

    selected: list[str] = []
    seen: set[str] = set()

    def add(order_id: str) -> None:
        if order_id not in seen:
            seen.add(order_id)
            selected.append(order_id)

    for unique_id in sorted(uid for uid, ids in by_unique.items() if len(ids) >= REPEAT_MIN_ORDERS):
        for order_id in sorted(by_unique[unique_id]):
            add(order_id)

    core = set(selected)
    canceled = sorted(
        order_id
        for order_id, order in order_by_id.items()
        if order["order_status"] == "canceled" and order_id not in seen
    )
    for order_id in canceled[:CANCELED_ORDERS]:
        add(order_id)
        core.add(order_id)

    candidates: dict[str, list[str]] = {month: [] for month in MONTHS}
    for order_id, order in order_by_id.items():
        if order_id in seen or order["order_status"] != "delivered":
            continue
        month = order["order_purchase_timestamp"][:7]
        if month in candidates:
            candidates[month].append(order_id)
    for month in candidates:
        candidates[month].sort()

    while len(seen) < TARGET_ORDERS:
        progressed = False
        for month in MONTHS:
            if len(seen) >= TARGET_ORDERS:
                break
            bucket = candidates[month]
            if bucket:
                add(bucket.pop(0))
                progressed = True
        if not progressed:
            break

    _ensure(
        selected,
        seen,
        core,
        order_by_id,
        _is_calendar_late,
        CALENDAR_LATE_MIN,
        _is_same_day_timestamp_late,
    )
    _ensure(
        selected,
        seen,
        core,
        order_by_id,
        _is_same_day_timestamp_late,
        SAME_DAY_LATE_MIN,
        _is_calendar_late,
    )
    return selected


def _ensure(
    selected: list[str],
    seen: set[str],
    core: set[str],
    order_by_id: dict[str, dict[str, str]],
    predicate: Callable[[dict[str, str]], bool],
    minimum: int,
    protect: Callable[[dict[str, str]], bool],
) -> None:
    have = [order_id for order_id in selected if predicate(order_by_id[order_id])]
    if len(have) >= minimum:
        return
    needed = minimum - len(have)
    extras = sorted(
        order_id
        for order_id, order in order_by_id.items()
        if order_id not in seen and predicate(order)
    )
    removable = sorted(
        (
            order_id
            for order_id in selected
            if order_id not in core and not protect(order_by_id[order_id])
        ),
        reverse=True,
    )
    for drop_id, add_id in zip(removable, extras, strict=False):
        if needed == 0:
            break
        selected.remove(drop_id)
        seen.remove(drop_id)
        selected.append(add_id)
        seen.add(add_id)
        needed -= 1


def _is_calendar_late(order: dict[str, str]) -> bool:
    delivered = _parsed(order["order_delivered_customer_date"])
    estimated = _parsed(order["order_estimated_delivery_date"])
    if delivered is None or estimated is None or order["order_status"] != "delivered":
        return False
    return delivered.date() > estimated.date()


def _is_same_day_timestamp_late(order: dict[str, str]) -> bool:
    delivered = _parsed(order["order_delivered_customer_date"])
    estimated = _parsed(order["order_estimated_delivery_date"])
    if delivered is None or estimated is None or order["order_status"] != "delivered":
        return False
    return delivered > estimated and delivered.date() == estimated.date()


def _parsed(value: str) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} has no header")
        rows: list[dict[str, str]] = []
        for raw in reader:
            row = {}
            for key, value in raw.items():
                if key is None:
                    continue
                row[key] = "" if value is None else value
            rows.append(row)
        return rows


def _write(path: Path, rows: list[dict[str, str]], sort_fields: tuple[str, ...]) -> None:
    if not rows:
        raise ValueError(f"no rows to write for {path.name}")
    fieldnames = list(rows[0].keys())
    ordered = sorted(rows, key=lambda row: tuple(row[field] for field in sort_fields))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(ordered)


def _data_rows(path: Path) -> int:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_text(status_counts: Counter[str], orders: int) -> str:
    statuses = ", ".join(f"{name}={count}" for name, count in sorted(status_counts.items()))
    return (
        "Brazilian E-Commerce Public Dataset by Olist\n"
        "Source page: https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce\n"
        "Files copied from: https://github.com/olist/work-at-olist-data\n"
        f"Mirror commit: {MIRROR_COMMIT} (2022-03-04)\n"
        "License: CC BY-NC-SA 4.0 "
        "(Creative Commons Attribution-NonCommercial-ShareAlike 4.0)\n"
        "https://creativecommons.org/licenses/by-nc-sa/4.0/\n"
        "\n"
        f"This directory is a subset of {orders} orders, not the full 99,441.\n"
        "Field values are copied verbatim. The ETL does the type cleaning.\n"
        "\n"
        "Selection, in order, from scripts/build_sample.py:\n"
        "1. Every order from a customer_unique_id with at least "
        f"{REPEAT_MIN_ORDERS} orders in the full dataset.\n"
        f"2. The {CANCELED_ORDERS} canceled orders with the smallest order_id\n"
        "   that are not already included.\n"
        "3. Round-robin across 2017-01 through 2018-08, taking remaining\n"
        "   delivered orders with the smallest order_id, until the sample\n"
        f"   reaches {TARGET_ORDERS}.\n"
        "4. If needed, replace fill orders so the sample contains at least\n"
        f"   {CALENDAR_LATE_MIN} calendar-late deliveries and {SAME_DAY_LATE_MIN}\n"
        "   deliveries that miss the midnight timestamp but land on the\n"
        "   estimated calendar date.\n"
        "\n"
        "Related customer, item, payment, review, product, and seller rows\n"
        "are the raw rows referenced by those orders.\n"
        "product_category_name_translation.csv is the full 71-row file.\n"
        "\n"
        f"Status counts in this sample: {statuses}\n"
    )


if __name__ == "__main__":
    raise SystemExit(main())
