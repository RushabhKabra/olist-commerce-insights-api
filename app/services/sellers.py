"""Seller revenue, review score, and late-delivery rate.

An order with two sellers counts once for each of them. The review score is the
order's mean score, so a multi-item order is not weighted by how many rows it has.
Late rate uses delivered orders whose calendar-late flag is known.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.domain import DELIVERED_STATUS, EXCLUDED_ORDER_STATUSES, cents_to_reais
from app.models import (
    CategoryTranslation,
    Customer,
    Order,
    OrderItem,
    Product,
    Review,
)
from app.schemas import AnalyticsFilter, PageParams, SellerListResponse, SellerRow
from app.services.queries import category_label_expr, item_fact_filters


@dataclass(frozen=True)
class SellerStats:
    seller_id: str
    revenue_cents: int
    orders: int
    items: int
    avg_review_score: float | None
    review_count: int
    delivered_orders: int
    late_orders: int

    @property
    def late_rate(self) -> float | None:
        if self.delivered_orders == 0:
            return None
        return round(self.late_orders / self.delivered_orders, 4)

    @property
    def revenue(self) -> float:
        return cents_to_reais(self.revenue_cents)


def seller_stats(
    session: Session,
    filters: AnalyticsFilter,
    seller_id: str | None = None,
) -> list[SellerStats]:
    facts = _item_base(filters, seller_id).subquery()
    known_delivery = and_(facts.c.status == DELIVERED_STATUS, facts.c.is_late.is_not(None))
    late = and_(known_delivery, facts.c.is_late.is_(True))
    summary = (
        select(
            facts.c.seller_id,
            func.sum(facts.c.revenue_cents),
            func.sum(facts.c.item_count),
            func.count(),
            func.coalesce(func.sum(case((known_delivery, 1), else_=0)), 0),
            func.coalesce(func.sum(case((late, 1), else_=0)), 0),
        )
        .select_from(facts)
        .group_by(facts.c.seller_id)
    )
    reviews = {
        str(seller): (float(score) if score is not None else None, int(count or 0))
        for seller, score, count in session.execute(_review_statement(filters, seller_id))
    }
    stats: list[SellerStats] = []
    for seller, revenue_cents, items, orders, delivered, late_orders in session.execute(summary):
        score, review_count = reviews.get(str(seller), (None, 0))
        rounded_score = None if score is None else round(score, 2)
        stats.append(
            SellerStats(
                seller_id=str(seller),
                revenue_cents=int(revenue_cents or 0),
                orders=int(orders or 0),
                items=int(items or 0),
                avg_review_score=rounded_score,
                review_count=review_count,
                delivered_orders=int(delivered or 0),
                late_orders=int(late_orders or 0),
            )
        )
    stats.sort(key=lambda row: (-row.revenue_cents, row.seller_id))
    return stats


def seller_leaderboard(
    session: Session,
    filters: AnalyticsFilter,
    page: PageParams,
) -> SellerListResponse:
    rows = seller_stats(session, filters)
    page_rows = rows[page.offset : page.offset + page.limit]
    return SellerListResponse(
        filters=filters,
        limit=page.limit,
        offset=page.offset,
        total=len(rows),
        sellers=[
            SellerRow(
                seller_id=row.seller_id,
                revenue=row.revenue,
                orders=row.orders,
                items=row.items,
                avg_review_score=row.avg_review_score,
                late_rate=row.late_rate,
            )
            for row in page_rows
        ],
    )


def top_categories_for_seller(
    session: Session,
    seller_id: str,
    limit: int = 5,
) -> list[tuple[str, int, int]]:
    label = category_label_expr()
    statement = (
        select(label, func.sum(OrderItem.price_cents), func.count())
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
        .where(OrderItem.seller_id == seller_id)
        .where(Order.status.notin_(EXCLUDED_ORDER_STATUSES))
        .group_by(label)
        .order_by(func.sum(OrderItem.price_cents).desc(), label)
        .limit(limit)
    )
    return [
        (str(name), int(cents or 0), int(items or 0))
        for name, cents, items in session.execute(statement)
    ]


def _item_base(filters: AnalyticsFilter, seller_id: str | None) -> Any:
    statement = (
        select(
            OrderItem.seller_id.label("seller_id"),
            Order.order_id.label("order_id"),
            func.sum(OrderItem.price_cents).label("revenue_cents"),
            func.count().label("item_count"),
            Order.status.label("status"),
            Order.is_late.label("is_late"),
        )
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
        .group_by(OrderItem.seller_id, Order.order_id, Order.status, Order.is_late)
    )
    statement = item_fact_filters(statement, filters)
    if seller_id is not None:
        statement = statement.where(OrderItem.seller_id == seller_id)
    return statement


def _review_statement(filters: AnalyticsFilter, seller_id: str | None) -> Any:
    order_score = (
        select(Review.order_id.label("order_id"), func.avg(Review.score).label("score"))
        .group_by(Review.order_id)
        .subquery()
    )
    seller_orders = (
        select(OrderItem.seller_id.label("seller_id"), Order.order_id.label("order_id"))
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
        .group_by(OrderItem.seller_id, Order.order_id)
    )
    seller_orders = item_fact_filters(seller_orders, filters)
    if seller_id is not None:
        seller_orders = seller_orders.where(OrderItem.seller_id == seller_id)
    seller_orders_sq = seller_orders.subquery()
    return (
        select(
            seller_orders_sq.c.seller_id,
            func.avg(order_score.c.score),
            func.count(order_score.c.score),
        )
        .select_from(seller_orders_sq)
        .join(order_score, order_score.c.order_id == seller_orders_sq.c.order_id)
        .group_by(seller_orders_sq.c.seller_id)
    )
