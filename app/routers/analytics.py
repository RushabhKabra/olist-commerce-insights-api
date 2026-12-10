"""Read-only commerce questions."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_filters, get_page
from app.schemas import (
    AnalyticsFilter,
    CategoryListResponse,
    DeliveryResponse,
    PageParams,
    PaymentResponse,
    RevenueResponse,
    ReviewResponse,
    RfmResponse,
    SellerListResponse,
)
from app.services.analytics import (
    delivery_performance,
    payment_mix,
    revenue_over_time,
    review_distribution,
    rfm_segments,
    top_categories,
)
from app.services.rfm import RFM_DESCRIPTION
from app.services.sellers import seller_leaderboard

router = APIRouter(tags=["Analytics"])


@router.get(
    "/analytics/revenue",
    response_model=RevenueResponse,
    summary="Monthly revenue and order counts",
    description=(
        "Revenue is the sum of item prices in BRL on orders that are not canceled "
        "or unavailable. A category filter sums only the matching items. "
        "An order is counted in a month when it has at least one matching item."
    ),
)
def revenue(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    session: Annotated[Session, Depends(get_db)],
) -> RevenueResponse:
    return revenue_over_time(session, filters)


@router.get(
    "/analytics/categories",
    response_model=CategoryListResponse,
    summary="Categories ranked by revenue",
    description=(
        "Category names are the dataset's English translations, including the "
        "published typos. Categories with no translation keep the Portuguese name."
    ),
)
def categories(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    page: Annotated[PageParams, Depends(get_page)],
    session: Annotated[Session, Depends(get_db)],
) -> CategoryListResponse:
    return top_categories(session, filters, page)


@router.get(
    "/analytics/sellers",
    response_model=SellerListResponse,
    summary="Seller leaderboard",
    description=(
        "Sorted by revenue, then seller id. avg_review_score is the mean of "
        "order-level review scores. late_rate is the share of that seller's "
        "delivered orders whose delivered calendar date is after the estimate. "
        "Both are null when the seller has no reviews or no dated deliveries."
    ),
)
def sellers(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    page: Annotated[PageParams, Depends(get_page)],
    session: Annotated[Session, Depends(get_db)],
) -> SellerListResponse:
    return seller_leaderboard(session, filters, page)


@router.get(
    "/analytics/delivery",
    response_model=DeliveryResponse,
    summary="Delivery performance by customer state",
    description=(
        "Only delivered orders with both a delivered timestamp and an estimate. "
        "A delivery is late when the delivered calendar date is after the estimated "
        "calendar date. The estimate is stored at midnight, so a same-day delivery "
        "is on time. Days are calendar days from the purchase date."
    ),
)
def delivery(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    session: Annotated[Session, Depends(get_db)],
) -> DeliveryResponse:
    return delivery_performance(session, filters)


@router.get(
    "/analytics/reviews",
    response_model=ReviewResponse,
    summary="Review score distribution",
    description=(
        "Counts review rows on orders that are not canceled or unavailable. Scores are 1 to 5."
    ),
)
def reviews(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    session: Annotated[Session, Depends(get_db)],
) -> ReviewResponse:
    return review_distribution(session, filters)


@router.get(
    "/analytics/payments",
    response_model=PaymentResponse,
    summary="Payment method mix",
    description=(
        "value is the sum of payment rows in BRL. share is that value divided by "
        "the filtered total. An order can contribute more than one payment type."
    ),
)
def payments(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    session: Annotated[Session, Depends(get_db)],
) -> PaymentResponse:
    return payment_mix(session, filters)


@router.get(
    "/analytics/customers/rfm",
    response_model=RfmResponse,
    summary="Customer RFM segments",
    description=RFM_DESCRIPTION,
)
def rfm(
    filters: Annotated[AnalyticsFilter, Depends(get_filters)],
    session: Annotated[Session, Depends(get_db)],
) -> RfmResponse:
    return rfm_segments(session, filters)
