"""Primary-key and natural-key lookups."""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.domain import EXCLUDED_ORDER_STATUSES
from app.models import Customer, Order, OrderItem, Product, Seller


def get_order(session: Session, order_id: str) -> Order | None:
    statement = (
        select(Order)
        .where(Order.order_id == order_id)
        .options(
            selectinload(Order.customer),
            selectinload(Order.items)
            .selectinload(OrderItem.product)
            .selectinload(Product.category),
            selectinload(Order.items).selectinload(OrderItem.seller),
            selectinload(Order.payments),
            selectinload(Order.reviews),
        )
    )
    return session.scalars(statement).one_or_none()


def get_seller(session: Session, seller_id: str) -> Seller | None:
    return session.get(Seller, seller_id)


def latest_customer(session: Session, customer_unique_id: str) -> Customer | None:
    statement = (
        select(Customer)
        .join(Order, Order.customer_id == Customer.customer_id)
        .where(Customer.customer_unique_id == customer_unique_id)
        .order_by(Order.purchase_timestamp.desc(), Order.order_id)
        .limit(1)
    )
    return session.scalars(statement).first()


def customer_orders(
    session: Session,
    customer_unique_id: str,
    *,
    limit: int,
    offset: int,
) -> tuple[int, list[Order]]:
    base = (
        select(Order)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .where(Customer.customer_unique_id == customer_unique_id)
    )
    total = session.scalar(select(func.count()).select_from(base.subquery()))
    statement = (
        base.options(selectinload(Order.items))
        .order_by(Order.purchase_timestamp.desc(), Order.order_id)
        .limit(limit)
        .offset(offset)
    )
    return int(total or 0), list(session.scalars(statement))


def customer_spend_cents(session: Session, customer_unique_id: str) -> int:
    statement = (
        select(func.coalesce(func.sum(OrderItem.price_cents), 0))
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .where(Customer.customer_unique_id == customer_unique_id)
        .where(Order.status.notin_(EXCLUDED_ORDER_STATUSES))
    )
    return int(session.scalar(statement) or 0)


def customer_purchase_bounds(
    session: Session,
    customer_unique_id: str,
) -> tuple[datetime, datetime] | None:
    statement = (
        select(func.min(Order.purchase_timestamp), func.max(Order.purchase_timestamp))
        .join(Customer, Customer.customer_id == Order.customer_id)
        .where(Customer.customer_unique_id == customer_unique_id)
    )
    raw_first, raw_last = session.execute(statement).one()
    first = cast(datetime | None, raw_first)
    last = cast(datetime | None, raw_last)
    if first is None or last is None:
        return None
    return first, last


def customer_last_included_purchase(
    session: Session,
    customer_unique_id: str,
) -> datetime | None:
    statement = (
        select(Order.purchase_timestamp)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .where(Customer.customer_unique_id == customer_unique_id)
        .where(Order.status.notin_(EXCLUDED_ORDER_STATUSES))
        .order_by(Order.purchase_timestamp.desc())
        .limit(1)
    )
    return session.scalar(statement)


def dataset_reference_timestamp(session: Session) -> datetime | None:
    statement = select(func.max(Order.purchase_timestamp)).where(
        Order.status.notin_(EXCLUDED_ORDER_STATUSES)
    )
    return session.scalar(statement)
