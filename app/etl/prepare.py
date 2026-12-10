"""Clean, dedupe, and resolve foreign keys before anything is inserted."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from app.domain import calendar_days, calendar_is_late, month_key
from app.etl.files import REQUIRED_FILES
from app.etl.parsing import (
    DatasetError,
    blank_to_none,
    normalize_state,
    normalize_zip,
    parse_datetime,
    parse_int,
    parse_money_cents,
    read_csv,
)
from app.etl.types import (
    CategoryRecord,
    CustomerRecord,
    ItemRecord,
    OrderRecord,
    PaymentRecord,
    PreparedTables,
    ProductRecord,
    ReviewRecord,
    SellerRecord,
)


def prepare_tables(data_dir: Path) -> PreparedTables:
    if not data_dir.is_dir():
        raise DatasetError(f"data directory does not exist: {data_dir}")
    missing = [name for name in REQUIRED_FILES if not (data_dir / name).is_file()]
    if missing:
        raise DatasetError(f"data directory is missing: {', '.join(missing)}")

    dropped: Counter[str] = Counter()
    customers = _customers(
        read_csv(data_dir / "olist_customers_dataset.csv", _CUSTOMER_COLUMNS),
        dropped,
    )
    sellers = _sellers(read_csv(data_dir / "olist_sellers_dataset.csv", _SELLER_COLUMNS), dropped)
    categories = _categories(
        read_csv(data_dir / "product_category_name_translation.csv", _CATEGORY_COLUMNS),
        dropped,
    )
    products = _products(
        read_csv(data_dir / "olist_products_dataset.csv", _PRODUCT_COLUMNS),
        dropped,
    )
    orders = _orders(read_csv(data_dir / "olist_orders_dataset.csv", _ORDER_COLUMNS), dropped)
    items = _items(read_csv(data_dir / "olist_order_items_dataset.csv", _ITEM_COLUMNS), dropped)
    payments = _payments(
        read_csv(data_dir / "olist_order_payments_dataset.csv", _PAYMENT_COLUMNS),
        dropped,
    )
    reviews = _reviews(
        read_csv(data_dir / "olist_order_reviews_dataset.csv", _REVIEW_COLUMNS),
        dropped,
    )

    _add_missing_categories(categories, products)
    orders, items, payments, reviews = _drop_orphans(
        customers, sellers, products, orders, items, payments, reviews, dropped
    )
    return PreparedTables(
        customers=customers,
        sellers=sellers,
        categories=categories,
        products=products,
        orders=orders,
        items=items,
        payments=payments,
        reviews=reviews,
        dropped={key: count for key, count in sorted(dropped.items()) if count},
    )


_CUSTOMER_COLUMNS = (
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
    "customer_state",
)
_SELLER_COLUMNS = (
    "seller_id",
    "seller_zip_code_prefix",
    "seller_city",
    "seller_state",
)
_CATEGORY_COLUMNS = ("product_category_name", "product_category_name_english")
_PRODUCT_COLUMNS = (
    "product_id",
    "product_category_name",
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
)
_ORDER_COLUMNS = (
    "order_id",
    "customer_id",
    "order_status",
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
)
_ITEM_COLUMNS = (
    "order_id",
    "order_item_id",
    "product_id",
    "seller_id",
    "shipping_limit_date",
    "price",
    "freight_value",
)
_PAYMENT_COLUMNS = (
    "order_id",
    "payment_sequential",
    "payment_type",
    "payment_installments",
    "payment_value",
)
_REVIEW_COLUMNS = (
    "review_id",
    "order_id",
    "review_score",
    "review_comment_title",
    "review_comment_message",
    "review_creation_date",
    "review_answer_timestamp",
)


def _customers(rows: list[dict[str, str]], dropped: Counter[str]) -> list[CustomerRecord]:
    kept: list[CustomerRecord] = []
    seen: set[str] = set()
    for row in rows:
        customer_id = blank_to_none(row["customer_id"])
        unique_id = blank_to_none(row["customer_unique_id"])
        city = blank_to_none(row["customer_city"])
        state = normalize_state(row["customer_state"])
        zip_code = normalize_zip(row["customer_zip_code_prefix"])
        if (
            customer_id is None
            or unique_id is None
            or city is None
            or state is None
            or zip_code is None
        ):
            dropped["customers_invalid"] += 1
            continue
        if customer_id in seen:
            dropped["customers_duplicate"] += 1
            continue
        seen.add(customer_id)
        kept.append(
            CustomerRecord(
                customer_id=customer_id,
                customer_unique_id=unique_id,
                zip_code_prefix=zip_code,
                city=city,
                state=state,
            )
        )
    return kept


def _sellers(rows: list[dict[str, str]], dropped: Counter[str]) -> list[SellerRecord]:
    kept: list[SellerRecord] = []
    seen: set[str] = set()
    for row in rows:
        seller_id = blank_to_none(row["seller_id"])
        city = blank_to_none(row["seller_city"])
        state = normalize_state(row["seller_state"])
        zip_code = normalize_zip(row["seller_zip_code_prefix"])
        if seller_id is None or city is None or state is None or zip_code is None:
            dropped["sellers_invalid"] += 1
            continue
        if seller_id in seen:
            dropped["sellers_duplicate"] += 1
            continue
        seen.add(seller_id)
        kept.append(
            SellerRecord(
                seller_id=seller_id,
                zip_code_prefix=zip_code,
                city=city,
                state=state,
            )
        )
    return kept


def _categories(rows: list[dict[str, str]], dropped: Counter[str]) -> list[CategoryRecord]:
    kept: list[CategoryRecord] = []
    seen: set[str] = set()
    for row in rows:
        name = blank_to_none(row["product_category_name"])
        if name is None:
            dropped["categories_invalid"] += 1
            continue
        if name in seen:
            dropped["categories_duplicate"] += 1
            continue
        seen.add(name)
        kept.append(
            CategoryRecord(
                category_name=name,
                category_name_english=blank_to_none(row["product_category_name_english"]),
            )
        )
    return kept


def _products(rows: list[dict[str, str]], dropped: Counter[str]) -> list[ProductRecord]:
    kept: list[ProductRecord] = []
    seen: set[str] = set()

    def dimension(row: dict[str, str], column: str) -> int | None:
        return _optional_int(row[column], "products_bad_dimension", dropped)

    for row in rows:
        product_id = blank_to_none(row["product_id"])
        if product_id is None:
            dropped["products_invalid"] += 1
            continue
        if product_id in seen:
            dropped["products_duplicate"] += 1
            continue
        seen.add(product_id)
        kept.append(
            ProductRecord(
                product_id=product_id,
                category_name=blank_to_none(row["product_category_name"]),
                name_length=dimension(row, "product_name_lenght"),
                description_length=dimension(row, "product_description_lenght"),
                photos_qty=dimension(row, "product_photos_qty"),
                weight_g=dimension(row, "product_weight_g"),
                length_cm=dimension(row, "product_length_cm"),
                height_cm=dimension(row, "product_height_cm"),
                width_cm=dimension(row, "product_width_cm"),
            )
        )
    return kept


def _optional_int(value: str, drop_key: str, dropped: Counter[str]) -> int | None:
    if blank_to_none(value) is None:
        return None
    parsed = parse_int(value)
    if parsed is None:
        dropped[drop_key] += 1
        return None
    return parsed


def _orders(rows: list[dict[str, str]], dropped: Counter[str]) -> list[OrderRecord]:
    kept: list[OrderRecord] = []
    seen: set[str] = set()
    for row in rows:
        order_id = blank_to_none(row["order_id"])
        customer_id = blank_to_none(row["customer_id"])
        status = blank_to_none(row["order_status"])
        purchase = parse_datetime(row["order_purchase_timestamp"])
        estimated = parse_datetime(row["order_estimated_delivery_date"])
        if order_id is None or customer_id is None or status is None:
            dropped["orders_invalid"] += 1
            continue
        if purchase is None or estimated is None:
            dropped["orders_bad_datetime"] += 1
            continue
        if order_id in seen:
            dropped["orders_duplicate"] += 1
            continue
        seen.add(order_id)
        delivered = parse_datetime(row["order_delivered_customer_date"])
        actual_days = None if delivered is None else calendar_days(delivered, purchase)
        kept.append(
            OrderRecord(
                order_id=order_id,
                customer_id=customer_id,
                status=status.lower(),
                purchase_timestamp=purchase,
                approved_at=parse_datetime(row["order_approved_at"]),
                delivered_carrier_at=parse_datetime(row["order_delivered_carrier_date"]),
                delivered_customer_at=delivered,
                estimated_delivery_at=estimated,
                purchase_month=month_key(purchase),
                estimated_days=calendar_days(estimated, purchase),
                actual_days=actual_days,
                is_late=calendar_is_late(delivered, estimated),
            )
        )
    return kept


def _items(rows: list[dict[str, str]], dropped: Counter[str]) -> list[ItemRecord]:
    kept: list[ItemRecord] = []
    seen: set[tuple[str, int]] = set()
    for row in rows:
        order_id = blank_to_none(row["order_id"])
        product_id = blank_to_none(row["product_id"])
        seller_id = blank_to_none(row["seller_id"])
        item_id = parse_int(row["order_item_id"])
        shipping = parse_datetime(row["shipping_limit_date"])
        price_cents = parse_money_cents(row["price"])
        freight_cents = parse_money_cents(row["freight_value"])
        if (
            order_id is None
            or product_id is None
            or seller_id is None
            or item_id is None
            or shipping is None
            or price_cents is None
            or freight_cents is None
            or price_cents <= 0
            or freight_cents < 0
        ):
            dropped["items_invalid"] += 1
            continue
        key = (order_id, item_id)
        if key in seen:
            dropped["items_duplicate"] += 1
            continue
        seen.add(key)
        kept.append(
            ItemRecord(
                order_id=order_id,
                order_item_id=item_id,
                product_id=product_id,
                seller_id=seller_id,
                shipping_limit_date=shipping,
                price_cents=price_cents,
                freight_cents=freight_cents,
            )
        )
    return kept


def _payments(rows: list[dict[str, str]], dropped: Counter[str]) -> list[PaymentRecord]:
    kept: list[PaymentRecord] = []
    seen: set[tuple[str, int]] = set()
    for row in rows:
        order_id = blank_to_none(row["order_id"])
        payment_type = blank_to_none(row["payment_type"])
        sequential = parse_int(row["payment_sequential"])
        installments = parse_int(row["payment_installments"])
        value_cents = parse_money_cents(row["payment_value"])
        if (
            order_id is None
            or payment_type is None
            or sequential is None
            or installments is None
            or value_cents is None
            or installments < 0
            or value_cents < 0
        ):
            dropped["payments_invalid"] += 1
            continue
        key = (order_id, sequential)
        if key in seen:
            dropped["payments_duplicate"] += 1
            continue
        seen.add(key)
        kept.append(
            PaymentRecord(
                order_id=order_id,
                payment_sequential=sequential,
                payment_type=payment_type.lower(),
                installments=installments,
                value_cents=value_cents,
            )
        )
    return kept


def _reviews(rows: list[dict[str, str]], dropped: Counter[str]) -> list[ReviewRecord]:
    kept: list[ReviewRecord] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        review_id = blank_to_none(row["review_id"])
        order_id = blank_to_none(row["order_id"])
        score = parse_int(row["review_score"])
        created = parse_datetime(row["review_creation_date"])
        answered = parse_datetime(row["review_answer_timestamp"])
        if (
            review_id is None
            or order_id is None
            or score is None
            or created is None
            or answered is None
            or not 1 <= score <= 5
        ):
            dropped["reviews_invalid"] += 1
            continue
        key = (review_id, order_id)
        if key in seen:
            dropped["reviews_duplicate"] += 1
            continue
        seen.add(key)
        kept.append(
            ReviewRecord(
                review_id=review_id,
                order_id=order_id,
                score=score,
                comment_title=blank_to_none(row["review_comment_title"]),
                comment_message=blank_to_none(row["review_comment_message"]),
                creation_date=created,
                answer_timestamp=answered,
            )
        )
    return kept


def _add_missing_categories(
    categories: list[CategoryRecord],
    products: list[ProductRecord],
) -> None:
    known = {row["category_name"] for row in categories}
    for product in products:
        name = product["category_name"]
        if name is not None and name not in known:
            categories.append(CategoryRecord(category_name=name, category_name_english=None))
            known.add(name)


def _drop_orphans(
    customers: list[CustomerRecord],
    sellers: list[SellerRecord],
    products: list[ProductRecord],
    orders: list[OrderRecord],
    items: list[ItemRecord],
    payments: list[PaymentRecord],
    reviews: list[ReviewRecord],
    dropped: Counter[str],
) -> tuple[list[OrderRecord], list[ItemRecord], list[PaymentRecord], list[ReviewRecord]]:
    customer_ids = {row["customer_id"] for row in customers}
    seller_ids = {row["seller_id"] for row in sellers}
    product_ids = {row["product_id"] for row in products}

    kept_orders: list[OrderRecord] = []
    for order in orders:
        if order["customer_id"] not in customer_ids:
            dropped["orders_orphan_customer"] += 1
            continue
        kept_orders.append(order)
    order_ids = {row["order_id"] for row in kept_orders}

    kept_items: list[ItemRecord] = []
    for item in items:
        if item["order_id"] not in order_ids:
            dropped["items_orphan_order"] += 1
            continue
        if item["product_id"] not in product_ids:
            dropped["items_orphan_product"] += 1
            continue
        if item["seller_id"] not in seller_ids:
            dropped["items_orphan_seller"] += 1
            continue
        kept_items.append(item)

    kept_payments: list[PaymentRecord] = []
    for payment in payments:
        if payment["order_id"] not in order_ids:
            dropped["payments_orphan_order"] += 1
            continue
        kept_payments.append(payment)

    kept_reviews: list[ReviewRecord] = []
    for review in reviews:
        if review["order_id"] not in order_ids:
            dropped["reviews_orphan_order"] += 1
            continue
        kept_reviews.append(review)

    return kept_orders, kept_items, kept_payments, kept_reviews
