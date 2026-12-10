"""SQL fragments shared by the analytics queries.

Category filters on item facts keep only matching items. Category filters on
order facts keep an order when it contains at least one matching item.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.sql import and_

from app.domain import DELIVERED_STATUS, EXCLUDED_ORDER_STATUSES, UNKNOWN_CATEGORY
from app.models import CategoryTranslation, Customer, Order, OrderItem, Product
from app.schemas import AnalyticsFilter


def category_label_expr() -> ColumnElement[str]:
    return func.coalesce(
        CategoryTranslation.category_name_english,
        Product.category_name,
        UNKNOWN_CATEGORY,
    )


def apply_purchase_filters(statement: Any, filters: AnalyticsFilter) -> Any:
    if filters.date_from is not None:
        start = datetime.combine(filters.date_from, time.min)
        statement = statement.where(Order.purchase_timestamp >= start)
    if filters.date_to is not None:
        end = datetime.combine(filters.date_to + timedelta(days=1), time.min)
        statement = statement.where(Order.purchase_timestamp < end)
    if filters.state is not None:
        statement = statement.where(Customer.state == filters.state)
    return statement


def commercial_orders() -> ColumnElement[bool]:
    return Order.status.notin_(EXCLUDED_ORDER_STATUSES)


def category_order_ids(category: str) -> Any:
    label = category_label_expr()
    return (
        select(OrderItem.order_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
        .where(label == category)
    )


def restrict_orders_to_category(statement: Any, filters: AnalyticsFilter) -> Any:
    if filters.category is None:
        return statement
    return statement.where(Order.order_id.in_(category_order_ids(filters.category)))


def item_fact_filters(statement: Any, filters: AnalyticsFilter) -> Any:
    statement = statement.where(commercial_orders())
    statement = apply_purchase_filters(statement, filters)
    if filters.category is not None:
        statement = statement.where(category_label_expr() == filters.category)
    return statement


def order_fact_filters(statement: Any, filters: AnalyticsFilter) -> Any:
    statement = statement.where(commercial_orders())
    statement = apply_purchase_filters(statement, filters)
    return restrict_orders_to_category(statement, filters)


def delivered_known() -> ColumnElement[bool]:
    return and_(Order.is_late.is_not(None), Order.status == DELIVERED_STATUS)
