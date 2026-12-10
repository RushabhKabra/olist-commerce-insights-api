"""Aggregate reads. Each function is one question a reviewer can check by hand."""

from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.domain import cents_to_reais, share
from app.models import (
    CategoryTranslation,
    Customer,
    Order,
    OrderItem,
    Payment,
    Product,
    Review,
)
from app.schemas import (
    AnalyticsFilter,
    CategoryListResponse,
    CategoryRow,
    DeliveryResponse,
    DeliveryState,
    PageParams,
    PaymentResponse,
    PaymentRow,
    RevenuePoint,
    RevenueResponse,
    ReviewBucket,
    ReviewResponse,
    RfmResponse,
)
from app.services.queries import (
    apply_purchase_filters,
    category_label_expr,
    delivered_known,
    item_fact_filters,
    order_fact_filters,
    restrict_orders_to_category,
)
from app.services.rfm import CustomerFact, summarize_rfm


def revenue_over_time(session: Session, filters: AnalyticsFilter) -> RevenueResponse:
    statement = (
        select(
            Order.purchase_month,
            func.sum(OrderItem.price_cents),
            func.count(func.distinct(Order.order_id)),
        )
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
        .group_by(Order.purchase_month)
        .order_by(Order.purchase_month)
    )
    statement = item_fact_filters(statement, filters)
    series: list[RevenuePoint] = []
    total_cents = 0
    total_orders = 0
    for month, cents, orders in session.execute(statement):
        month_cents = int(cents or 0)
        month_orders = int(orders or 0)
        total_cents += month_cents
        total_orders += month_orders
        series.append(
            RevenuePoint(
                month=str(month),
                revenue=cents_to_reais(month_cents),
                orders=month_orders,
            )
        )
    return RevenueResponse(
        filters=filters,
        revenue=cents_to_reais(total_cents),
        orders=total_orders,
        series=series,
    )


def top_categories(
    session: Session,
    filters: AnalyticsFilter,
    page: PageParams,
) -> CategoryListResponse:
    label = category_label_expr()
    statement = (
        select(
            label,
            func.sum(OrderItem.price_cents),
            func.count(func.distinct(Order.order_id)),
            func.count(),
        )
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
        .group_by(label)
        .order_by(func.sum(OrderItem.price_cents).desc(), label)
    )
    statement = item_fact_filters(statement, filters)
    rows = list(session.execute(statement))
    page_rows = rows[page.offset : page.offset + page.limit]
    categories = [
        CategoryRow(
            category=str(name),
            revenue=cents_to_reais(int(cents or 0)),
            orders=int(orders or 0),
            items=int(items or 0),
        )
        for name, cents, orders, items in page_rows
    ]
    return CategoryListResponse(
        filters=filters,
        limit=page.limit,
        offset=page.offset,
        total=len(rows),
        categories=categories,
    )


def delivery_performance(session: Session, filters: AnalyticsFilter) -> DeliveryResponse:
    late_flag = case((Order.is_late.is_(True), 1), else_=0)
    grouped = (
        select(
            Customer.state,
            func.count(Order.order_id),
            func.coalesce(func.sum(late_flag), 0),
            func.coalesce(func.sum(Order.actual_days), 0),
            func.coalesce(func.sum(Order.estimated_days), 0),
        )
        .select_from(Order)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .where(delivered_known())
        .group_by(Customer.state)
        .order_by(Customer.state)
    )
    grouped = apply_purchase_filters(grouped, filters)
    grouped = restrict_orders_to_category(grouped, filters)

    by_state: list[DeliveryState] = []
    total_orders = 0
    total_late = 0
    total_actual = 0
    total_estimated = 0
    for state, orders, late_orders, actual_days, estimated_days in session.execute(grouped):
        order_count = int(orders or 0)
        late_count = int(late_orders or 0)
        actual_sum = int(actual_days or 0)
        estimated_sum = int(estimated_days or 0)
        total_orders += order_count
        total_late += late_count
        total_actual += actual_sum
        total_estimated += estimated_sum
        by_state.append(
            DeliveryState(
                state=str(state),
                orders=order_count,
                late_orders=late_count,
                late_rate=share(late_count, order_count),
                avg_actual_days=round(actual_sum / order_count, 2),
                avg_estimated_days=round(estimated_sum / order_count, 2),
            )
        )
    return DeliveryResponse(
        filters=filters,
        orders=total_orders,
        late_orders=total_late,
        late_rate=share(total_late, total_orders) if total_orders else None,
        avg_actual_days=round(total_actual / total_orders, 2) if total_orders else None,
        avg_estimated_days=round(total_estimated / total_orders, 2) if total_orders else None,
        by_state=by_state,
    )


def review_distribution(session: Session, filters: AnalyticsFilter) -> ReviewResponse:
    statement = (
        select(Review.score, func.count())
        .select_from(Review)
        .join(Order, Order.order_id == Review.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .group_by(Review.score)
    )
    statement = order_fact_filters(statement, filters)
    counts = {int(score): int(total) for score, total in session.execute(statement)}
    total = sum(counts.values())
    distribution = [
        ReviewBucket(
            score=score,
            reviews=counts.get(score, 0),
            share=share(counts.get(score, 0), total),
        )
        for score in range(1, 6)
    ]
    average = None
    if total:
        weighted = sum(score * counts.get(score, 0) for score in range(1, 6))
        average = round(weighted / total, 2)
    return ReviewResponse(
        filters=filters,
        reviews=total,
        average_score=average,
        distribution=distribution,
    )


def payment_mix(session: Session, filters: AnalyticsFilter) -> PaymentResponse:
    statement = (
        select(
            Payment.payment_type,
            func.count(),
            func.count(func.distinct(Payment.order_id)),
            func.sum(Payment.value_cents),
        )
        .select_from(Payment)
        .join(Order, Order.order_id == Payment.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
        .group_by(Payment.payment_type)
        .order_by(func.sum(Payment.value_cents).desc(), Payment.payment_type)
    )
    statement = order_fact_filters(statement, filters)
    raw = list(session.execute(statement))
    total_cents = sum(int(cents or 0) for _, _, _, cents in raw)
    payments = [
        PaymentRow(
            payment_type=str(payment_type),
            payments=int(payment_count or 0),
            orders=int(order_count or 0),
            value=cents_to_reais(int(cents or 0)),
            share=share(int(cents or 0), total_cents),
        )
        for payment_type, payment_count, order_count, cents in raw
    ]
    return PaymentResponse(filters=filters, value=cents_to_reais(total_cents), payments=payments)


def rfm_segments(session: Session, filters: AnalyticsFilter) -> RfmResponse:
    statement = (
        select(
            Customer.customer_unique_id,
            func.max(Order.purchase_timestamp),
            func.count(func.distinct(Order.order_id)),
            func.sum(OrderItem.price_cents),
        )
        .select_from(OrderItem)
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Customer, Customer.customer_id == Order.customer_id)
    )
    if filters.category is not None:
        statement = statement.join(Product, Product.product_id == OrderItem.product_id).outerjoin(
            CategoryTranslation,
            CategoryTranslation.category_name == Product.category_name,
        )
    statement = item_fact_filters(statement, filters).group_by(Customer.customer_unique_id)
    facts = [
        CustomerFact(
            customer_unique_id=str(unique_id),
            last_purchase=last_purchase,
            frequency=int(frequency),
            monetary_cents=int(cents or 0),
        )
        for unique_id, last_purchase, frequency, cents in session.execute(statement)
    ]
    return summarize_rfm(facts, filters)
