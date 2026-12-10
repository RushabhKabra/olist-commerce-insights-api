"""Rows ready to insert. Column names match the ORM."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict


class CustomerRecord(TypedDict):
    customer_id: str
    customer_unique_id: str
    zip_code_prefix: str
    city: str
    state: str


class SellerRecord(TypedDict):
    seller_id: str
    zip_code_prefix: str
    city: str
    state: str


class CategoryRecord(TypedDict):
    category_name: str
    category_name_english: str | None


class ProductRecord(TypedDict):
    product_id: str
    category_name: str | None
    name_length: int | None
    description_length: int | None
    photos_qty: int | None
    weight_g: int | None
    length_cm: int | None
    height_cm: int | None
    width_cm: int | None


class OrderRecord(TypedDict):
    order_id: str
    customer_id: str
    status: str
    purchase_timestamp: datetime
    approved_at: datetime | None
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_at: datetime
    purchase_month: str
    estimated_days: int
    actual_days: int | None
    is_late: bool | None


class ItemRecord(TypedDict):
    order_id: str
    order_item_id: int
    product_id: str
    seller_id: str
    shipping_limit_date: datetime
    price_cents: int
    freight_cents: int


class PaymentRecord(TypedDict):
    order_id: str
    payment_sequential: int
    payment_type: str
    installments: int
    value_cents: int


class ReviewRecord(TypedDict):
    review_id: str
    order_id: str
    score: int
    comment_title: str | None
    comment_message: str | None
    creation_date: datetime
    answer_timestamp: datetime


@dataclass
class PreparedTables:
    customers: list[CustomerRecord]
    sellers: list[SellerRecord]
    categories: list[CategoryRecord]
    products: list[ProductRecord]
    orders: list[OrderRecord]
    items: list[ItemRecord]
    payments: list[PaymentRecord]
    reviews: list[ReviewRecord]
    dropped: dict[str, int]


@dataclass(frozen=True)
class LoadReport:
    loaded: dict[str, int]
    dropped: dict[str, int]
