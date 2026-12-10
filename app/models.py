"""Normalized Olist schema.

Money is integer cents so sums stay exact on SQLite and Postgres. Derived delivery
columns (``purchase_month``, ``estimated_days``, ``actual_days``, ``is_late``) are
written by the ETL from the rules in ``app.domain`` so the API does not reimplement
date arithmetic differently on each database.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Customer(Base):
    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_unique_id: Mapped[str] = mapped_column(String(32), index=True)
    zip_code_prefix: Mapped[str] = mapped_column(String(8))
    city: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(2), index=True)

    orders: Mapped[list[Order]] = relationship(back_populates="customer")


class Seller(Base):
    __tablename__ = "sellers"

    seller_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    zip_code_prefix: Mapped[str] = mapped_column(String(8))
    city: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(2), index=True)


class CategoryTranslation(Base):
    __tablename__ = "category_translations"

    category_name: Mapped[str] = mapped_column(String(80), primary_key=True)
    category_name_english: Mapped[str | None] = mapped_column(String(80))


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    category_name: Mapped[str | None] = mapped_column(
        ForeignKey("category_translations.category_name"),
        index=True,
    )
    name_length: Mapped[int | None] = mapped_column(Integer)
    description_length: Mapped[int | None] = mapped_column(Integer)
    photos_qty: Mapped[int | None] = mapped_column(Integer)
    weight_g: Mapped[int | None] = mapped_column(Integer)
    length_cm: Mapped[int | None] = mapped_column(Integer)
    height_cm: Mapped[int | None] = mapped_column(Integer)
    width_cm: Mapped[int | None] = mapped_column(Integer)

    category: Mapped[CategoryTranslation | None] = relationship()


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("estimated_days >= 0", name="ck_orders_estimated_days"),
        CheckConstraint(
            "actual_days IS NULL OR actual_days >= 0",
            name="ck_orders_actual_days",
        ),
        Index("ix_orders_status_purchase", "status", "purchase_timestamp"),
    )

    order_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    purchase_timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    delivered_carrier_at: Mapped[datetime | None] = mapped_column(DateTime)
    delivered_customer_at: Mapped[datetime | None] = mapped_column(DateTime)
    estimated_delivery_at: Mapped[datetime] = mapped_column(DateTime)
    purchase_month: Mapped[str] = mapped_column(String(7), index=True)
    estimated_days: Mapped[int] = mapped_column(Integer)
    actual_days: Mapped[int | None] = mapped_column(Integer)
    is_late: Mapped[bool | None] = mapped_column(
        Boolean,
        index=True,
        comment="True when the delivered calendar date is after the estimated calendar date.",
    )

    customer: Mapped[Customer] = relationship(back_populates="orders")
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order",
        order_by="OrderItem.order_item_id",
    )
    payments: Mapped[list[Payment]] = relationship(
        back_populates="order",
        order_by="Payment.payment_sequential",
    )
    reviews: Mapped[list[Review]] = relationship(
        back_populates="order",
        order_by="Review.creation_date",
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("price_cents > 0", name="ck_order_items_price"),
        CheckConstraint("freight_cents >= 0", name="ck_order_items_freight"),
    )

    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), primary_key=True)
    order_item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"), index=True)
    seller_id: Mapped[str] = mapped_column(ForeignKey("sellers.seller_id"), index=True)
    shipping_limit_date: Mapped[datetime] = mapped_column(DateTime)
    price_cents: Mapped[int] = mapped_column(Integer, comment="Item price in cents of BRL.")
    freight_cents: Mapped[int] = mapped_column(Integer, comment="Freight in cents of BRL.")

    order: Mapped[Order] = relationship(back_populates="items")
    product: Mapped[Product] = relationship()
    seller: Mapped[Seller] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("installments >= 0", name="ck_payments_installments"),
        CheckConstraint("value_cents >= 0", name="ck_payments_value"),
    )

    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), primary_key=True)
    payment_sequential: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_type: Mapped[str] = mapped_column(String(32), index=True)
    installments: Mapped[int] = mapped_column(Integer)
    value_cents: Mapped[int] = mapped_column(Integer)

    order: Mapped[Order] = relationship(back_populates="payments")


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5", name="ck_reviews_score"),
        Index("ix_reviews_order_id", "order_id"),
    )

    # review_id is not unique in the source: the same id is sometimes attached to
    # two orders. The pair is unique, so both columns form the key.
    review_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), primary_key=True)
    score: Mapped[int] = mapped_column(Integer)
    comment_title: Mapped[str | None] = mapped_column(Text)
    comment_message: Mapped[str | None] = mapped_column(Text)
    creation_date: Mapped[datetime] = mapped_column(DateTime)
    answer_timestamp: Mapped[datetime] = mapped_column(DateTime)

    order: Mapped[Order] = relationship(back_populates="reviews")
