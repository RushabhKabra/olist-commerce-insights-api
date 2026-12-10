"""Assemble one order, customer, or seller from the normalized tables."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.crud import (
    customer_last_included_purchase,
    customer_orders,
    customer_purchase_bounds,
    customer_spend_cents,
    dataset_reference_timestamp,
    get_order,
    get_seller,
    latest_customer,
)
from app.domain import category_label, cents_to_reais
from app.models import Order, OrderItem, Product
from app.schemas import (
    AnalyticsFilter,
    CustomerDetail,
    CustomerOrderOut,
    OrderCustomerOut,
    OrderDetail,
    OrderItemOut,
    PageParams,
    PaymentOut,
    ReviewOut,
    SellerCategoryOut,
    SellerDetail,
)
from app.services.sellers import seller_stats, top_categories_for_seller


def order_detail(session: Session, order_id: str) -> OrderDetail:
    order = get_order(session, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"order {order_id} not found")
    price_cents = sum(item.price_cents for item in order.items)
    freight_cents = sum(item.freight_cents for item in order.items)
    return OrderDetail(
        order_id=order.order_id,
        status=order.status,
        purchase_timestamp=order.purchase_timestamp,
        approved_at=order.approved_at,
        delivered_carrier_at=order.delivered_carrier_at,
        delivered_customer_at=order.delivered_customer_at,
        estimated_delivery_at=order.estimated_delivery_at,
        is_late=order.is_late,
        total_price=cents_to_reais(price_cents),
        total_freight=cents_to_reais(freight_cents),
        customer=OrderCustomerOut(
            customer_unique_id=order.customer.customer_unique_id,
            city=order.customer.city,
            state=order.customer.state,
        ),
        items=[_item_out(item) for item in order.items],
        payments=[
            PaymentOut(
                payment_sequential=payment.payment_sequential,
                payment_type=payment.payment_type,
                installments=payment.installments,
                value=cents_to_reais(payment.value_cents),
            )
            for payment in order.payments
        ],
        reviews=[
            ReviewOut(
                review_id=review.review_id,
                score=review.score,
                comment_title=review.comment_title,
                comment_message=review.comment_message,
                creation_date=review.creation_date,
            )
            for review in order.reviews
        ],
    )


def customer_detail(session: Session, customer_unique_id: str, page: PageParams) -> CustomerDetail:
    customer = latest_customer(session, customer_unique_id)
    if customer is None:
        raise HTTPException(status_code=404, detail=f"customer {customer_unique_id} not found")
    bounds = customer_purchase_bounds(session, customer_unique_id)
    if bounds is None:
        raise HTTPException(status_code=404, detail=f"customer {customer_unique_id} not found")
    first_purchase, last_purchase = bounds
    total, orders = customer_orders(
        session,
        customer_unique_id,
        limit=page.limit,
        offset=page.offset,
    )
    reference = dataset_reference_timestamp(session)
    last_included = customer_last_included_purchase(session, customer_unique_id)
    recency_days = None
    reference_date = None
    if reference is not None and last_included is not None:
        reference_date = reference.date()
        recency_days = (reference_date - last_included.date()).days
    return CustomerDetail(
        customer_unique_id=customer.customer_unique_id,
        city=customer.city,
        state=customer.state,
        zip_code_prefix=customer.zip_code_prefix,
        order_count=total,
        total_spend=cents_to_reais(customer_spend_cents(session, customer_unique_id)),
        first_purchase_at=first_purchase,
        last_purchase_at=last_purchase,
        recency_days=recency_days,
        recency_reference_date=reference_date,
        limit=page.limit,
        offset=page.offset,
        orders=[_customer_order(order) for order in orders],
    )


def seller_detail(session: Session, seller_id: str) -> SellerDetail:
    seller = get_seller(session, seller_id)
    if seller is None:
        raise HTTPException(status_code=404, detail=f"seller {seller_id} not found")
    stats = seller_stats(session, AnalyticsFilter(), seller_id)
    row = stats[0] if stats else None
    categories = [
        SellerCategoryOut(category=name, revenue=cents_to_reais(cents), items=items)
        for name, cents, items in top_categories_for_seller(session, seller_id)
    ]
    return SellerDetail(
        seller_id=seller.seller_id,
        city=seller.city,
        state=seller.state,
        zip_code_prefix=seller.zip_code_prefix,
        revenue=0.0 if row is None else row.revenue,
        orders=0 if row is None else row.orders,
        items=0 if row is None else row.items,
        avg_review_score=None if row is None else row.avg_review_score,
        review_count=0 if row is None else row.review_count,
        delivered_orders=0 if row is None else row.delivered_orders,
        late_orders=0 if row is None else row.late_orders,
        late_rate=None if row is None else row.late_rate,
        top_categories=categories,
    )


def _item_out(item: OrderItem) -> OrderItemOut:
    product: Product = item.product
    english = None if product.category is None else product.category.category_name_english
    return OrderItemOut(
        order_item_id=item.order_item_id,
        product_id=item.product_id,
        category=category_label(english, product.category_name),
        seller_id=item.seller_id,
        seller_state=item.seller.state,
        price=cents_to_reais(item.price_cents),
        freight_value=cents_to_reais(item.freight_cents),
        shipping_limit_date=item.shipping_limit_date,
    )


def _customer_order(order: Order) -> CustomerOrderOut:
    return CustomerOrderOut(
        order_id=order.order_id,
        status=order.status,
        purchase_timestamp=order.purchase_timestamp,
        items=len(order.items),
        total_price=cents_to_reais(sum(item.price_cents for item in order.items)),
        is_late=order.is_late,
    )
