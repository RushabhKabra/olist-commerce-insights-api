"""ETL cleaning, foreign keys, and a second load of the sample."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import make_engine
from app.etl.__main__ import main
from app.etl.load import load_olist
from app.etl.parsing import DatasetError, normalize_zip, parse_datetime, parse_money_cents
from app.etl.prepare import prepare_tables
from app.models import Base
from tests.conftest import SAMPLE


def test_parsers_normalize_zip_money_and_timestamps() -> None:
    assert normalize_zip("1234") == "01234"
    assert normalize_zip("01001") == "01001"
    assert normalize_zip("abc") is None
    assert parse_money_cents("10.5") == 1050
    assert parse_money_cents("nope") is None
    parsed = parse_datetime("2018-03-01 14:22:03")
    assert parsed is not None
    assert parsed.year == 2018
    assert parse_datetime("") is None


def test_sample_loads_without_dropping_rows() -> None:
    prepared = prepare_tables(SAMPLE)
    assert prepared.dropped == {}
    assert len(prepared.orders) == 400
    shorts = [
        row
        for row in _raw("olist_customers_dataset.csv")
        if len(row["customer_zip_code_prefix"]) < 5
    ]
    assert shorts, "the sample should include a zip prefix that lost its leading zero"
    loaded = next(
        row for row in prepared.customers if row["customer_id"] == shorts[0]["customer_id"]
    )
    assert loaded["zip_code_prefix"] == shorts[0]["customer_zip_code_prefix"].zfill(5)
    assert loaded["state"].isupper()


def test_invalid_orphan_and_duplicate_rows_are_dropped(tmp_path: Path) -> None:
    _write_synthetic(tmp_path)
    prepared = prepare_tables(tmp_path)
    assert len(prepared.orders) == 1
    assert len(prepared.items) == 1
    assert len(prepared.reviews) == 1
    assert prepared.reviews[0]["comment_message"] == "line one\nline two"
    assert prepared.customers[0]["zip_code_prefix"] == "01234"
    assert prepared.customers[0]["state"] == "SP"
    assert prepared.dropped["orders_bad_datetime"] == 1
    assert prepared.dropped["items_duplicate"] == 1
    assert prepared.dropped["items_invalid"] == 1
    assert prepared.dropped["items_orphan_order"] == 1
    assert prepared.dropped["reviews_duplicate"] == 1


def test_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(DatasetError):
        prepare_tables(tmp_path / "missing")


def test_load_is_idempotent_and_enforces_constraints(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'olist.db'}"
    first = load_olist(SAMPLE, url)
    second = load_olist(SAMPLE, url)
    assert first.loaded["orders"] == 400
    assert second.loaded == first.loaded

    engine = make_engine(url)
    Base.metadata.create_all(engine)
    with engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(
            text(
                """
                    INSERT INTO orders (
                        order_id, customer_id, status, purchase_timestamp,
                        estimated_delivery_at, purchase_month, estimated_days
                    ) VALUES (
                        'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'missing-customer',
                        'delivered', '2018-01-01 00:00:00', '2018-01-10 00:00:00',
                        '2018-01', 9
                    )
                    """
            )
        )
    index_rows = engine.connect().execute(
        text("SELECT name FROM sqlite_master WHERE type = 'index'")
    )
    indexes = {row[0] for row in index_rows}
    assert "ix_orders_purchase_month" in indexes
    assert "ix_orders_status_purchase" in indexes
    assert "ix_reviews_order_id" in indexes
    engine.dispose()


def test_cli_loads_the_sample(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'cli.db'}"
    assert main(["load", "--data-dir", str(SAMPLE), "--database-url", url]) == 0


def _raw(name: str) -> list[dict[str, str]]:
    with (SAMPLE / name).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _write_synthetic(directory: Path) -> None:
    customer = (
        "customer_id,customer_unique_id,customer_zip_code_prefix,customer_city,customer_state\n"
        "cust-1,unique-1,1234,sao paulo,sp\n"
    )
    seller = (
        "seller_id,seller_zip_code_prefix,seller_city,seller_state\n"
        "seller-1,2000,rio de janeiro,rj\n"
    )
    category = "product_category_name,product_category_name_english\nbed,bed_bath_table\n"
    product = (
        "product_id,product_category_name,product_name_lenght,product_description_lenght,"
        "product_photos_qty,product_weight_g,product_length_cm,product_height_cm,product_width_cm\n"
        "product-1,bed,10,20,1,100,10,5,5\n"
    )
    orders = (
        "order_id,customer_id,order_status,order_purchase_timestamp,order_approved_at,"
        "order_delivered_carrier_date,order_delivered_customer_date,order_estimated_delivery_date\n"
        "order-1,cust-1,delivered,2018-01-02 10:00:00,2018-01-02 11:00:00,"
        "2018-01-03 12:00:00,2018-01-05 15:00:00,2018-01-10 00:00:00\n"
        "order-bad,cust-1,delivered,not-a-date,,,,\n"
    )
    items = (
        "order_id,order_item_id,product_id,seller_id,shipping_limit_date,price,freight_value\n"
        "order-1,1,product-1,seller-1,2018-01-04 00:00:00,19.90,5.00\n"
        "order-1,1,product-1,seller-1,2018-01-04 00:00:00,19.90,5.00\n"
        "order-1,2,product-1,seller-1,2018-01-04 00:00:00,not-money,5.00\n"
        "missing-order,1,product-1,seller-1,2018-01-04 00:00:00,10.00,1.00\n"
    )
    payments = (
        "order_id,payment_sequential,payment_type,payment_installments,payment_value\n"
        "order-1,1,credit_card,1,24.90\n"
    )
    reviews = (
        "review_id,order_id,review_score,review_comment_title,review_comment_message,"
        "review_creation_date,review_answer_timestamp\n"
        'review-1,order-1,5,,"line one\nline two",2018-01-06 00:00:00,2018-01-07 00:00:00\n'
        'review-1,order-1,5,,"line one\nline two",2018-01-06 00:00:00,2018-01-07 00:00:00\n'
    )
    files = {
        "olist_customers_dataset.csv": customer,
        "olist_sellers_dataset.csv": seller,
        "product_category_name_translation.csv": category,
        "olist_products_dataset.csv": product,
        "olist_orders_dataset.csv": orders,
        "olist_order_items_dataset.csv": items,
        "olist_order_payments_dataset.csv": payments,
        "olist_order_reviews_dataset.csv": reviews,
    }
    for name, contents in files.items():
        (directory / name).write_text(contents, encoding="utf-8")
