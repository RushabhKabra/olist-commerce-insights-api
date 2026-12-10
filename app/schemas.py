"""Request and response models."""

from __future__ import annotations

import re
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.domain import BR_STATES

_CATEGORY = re.compile(r"[a-z0-9_]+")


class AnalyticsFilter(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    state: str | None = None
    category: str | None = None


class PageParams(BaseModel):
    limit: int
    offset: int


class ErrorBody(BaseModel):
    detail: str


class HealthResponse(BaseModel):
    status: str
    database: str
    tables_ready: bool
    model_loaded: bool


class RevenuePoint(BaseModel):
    month: str
    revenue: float
    orders: int


class RevenueResponse(BaseModel):
    filters: AnalyticsFilter
    revenue: float
    orders: int
    series: list[RevenuePoint]


class CategoryRow(BaseModel):
    category: str
    revenue: float
    orders: int
    items: int


class CategoryListResponse(BaseModel):
    filters: AnalyticsFilter
    limit: int
    offset: int
    total: int
    categories: list[CategoryRow]


class SellerRow(BaseModel):
    seller_id: str
    revenue: float
    orders: int
    items: int
    avg_review_score: float | None
    late_rate: float | None


class SellerListResponse(BaseModel):
    filters: AnalyticsFilter
    limit: int
    offset: int
    total: int
    sellers: list[SellerRow]


class DeliveryState(BaseModel):
    state: str
    orders: int
    late_orders: int
    late_rate: float
    avg_actual_days: float
    avg_estimated_days: float


class DeliveryResponse(BaseModel):
    filters: AnalyticsFilter
    orders: int
    late_orders: int
    late_rate: float | None
    avg_actual_days: float | None
    avg_estimated_days: float | None
    by_state: list[DeliveryState]


class ReviewBucket(BaseModel):
    score: int
    reviews: int
    share: float


class ReviewResponse(BaseModel):
    filters: AnalyticsFilter
    reviews: int
    average_score: float | None
    distribution: list[ReviewBucket]


class PaymentRow(BaseModel):
    payment_type: str
    payments: int
    orders: int
    value: float
    share: float


class PaymentResponse(BaseModel):
    filters: AnalyticsFilter
    value: float
    payments: list[PaymentRow]


class SegmentRow(BaseModel):
    segment: str
    customers: int
    share: float
    avg_recency_days: float | None
    avg_frequency: float | None
    avg_monetary: float | None
    total_monetary: float


class RfmResponse(BaseModel):
    filters: AnalyticsFilter
    reference_date: date | None
    customers: int
    segments: list[SegmentRow]


class OrderItemOut(BaseModel):
    order_item_id: int
    product_id: str
    category: str
    seller_id: str
    seller_state: str
    price: float
    freight_value: float
    shipping_limit_date: datetime


class PaymentOut(BaseModel):
    payment_sequential: int
    payment_type: str
    installments: int
    value: float


class ReviewOut(BaseModel):
    review_id: str
    score: int
    comment_title: str | None
    comment_message: str | None
    creation_date: datetime


class OrderCustomerOut(BaseModel):
    customer_unique_id: str
    city: str
    state: str


class OrderDetail(BaseModel):
    order_id: str
    status: str
    purchase_timestamp: datetime
    approved_at: datetime | None
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_at: datetime
    is_late: bool | None
    total_price: float
    total_freight: float
    customer: OrderCustomerOut
    items: list[OrderItemOut]
    payments: list[PaymentOut]
    reviews: list[ReviewOut]


class CustomerOrderOut(BaseModel):
    order_id: str
    status: str
    purchase_timestamp: datetime
    items: int
    total_price: float
    is_late: bool | None


class CustomerDetail(BaseModel):
    customer_unique_id: str
    city: str
    state: str
    zip_code_prefix: str
    order_count: int
    total_spend: float
    first_purchase_at: datetime
    last_purchase_at: datetime
    recency_days: int | None
    recency_reference_date: date | None
    limit: int
    offset: int
    orders: list[CustomerOrderOut]


class SellerCategoryOut(BaseModel):
    category: str
    revenue: float
    items: int


class SellerDetail(BaseModel):
    seller_id: str
    city: str
    state: str
    zip_code_prefix: str
    revenue: float
    orders: int
    items: int
    avg_review_score: float | None
    review_count: int
    delivered_orders: int
    late_orders: int
    late_rate: float | None
    top_categories: list[SellerCategoryOut]


class LateDeliveryRequest(BaseModel):
    customer_state: str = Field(description="Customer state. Brazilian UF code, for example SP.")
    seller_state: str = Field(description="Seller state. Brazilian UF code, for example MG.")
    price: float = Field(gt=0, le=100_000, description="Sum of item prices in BRL.")
    freight_value: float = Field(ge=0, le=10_000, description="Sum of freight values in BRL.")
    item_count: int = Field(
        ge=1,
        le=100,
        description="Number of units. Olist stores one row per unit.",
    )
    category: str = Field(
        description=(
            "English category slug, for example bed_bath_table. Unknown slugs are still scored."
        )
    )
    estimated_days: int = Field(
        ge=1,
        le=365,
        description="Calendar days between purchase and the estimated delivery date.",
    )

    @field_validator("customer_state", "seller_state")
    @classmethod
    def _state(cls, value: str) -> str:
        state = value.strip().upper()
        if state not in BR_STATES:
            raise ValueError("must be a Brazilian state code such as SP or RJ")
        return state

    @field_validator("category")
    @classmethod
    def _category(cls, value: str) -> str:
        slug = value.strip().lower()
        if not _CATEGORY.fullmatch(slug):
            raise ValueError("must be a lowercase slug such as bed_bath_table")
        return slug


class LateDeliveryResponse(BaseModel):
    late_probability: float
    predicted_late: bool
    threshold: float
    same_state: bool
    model: str
