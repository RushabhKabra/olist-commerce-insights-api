"""Single-record lookups."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_page
from app.schemas import CustomerDetail, OrderDetail, PageParams, SellerDetail
from app.services.records import customer_detail, order_detail, seller_detail

router = APIRouter(tags=["Records"])

_HEX_ID = r"^[0-9a-f]{32}$"


@router.get(
    "/orders/{order_id}",
    response_model=OrderDetail,
    summary="One order with items, payments, and reviews",
    description=(
        "is_late compares calendar dates and is null when the customer delivery "
        "timestamp is missing. It does not by itself mean the status is delivered."
    ),
)
def read_order(
    order_id: Annotated[str, Path(pattern=_HEX_ID)],
    session: Annotated[Session, Depends(get_db)],
) -> OrderDetail:
    return order_detail(session, order_id)


@router.get(
    "/customers/{customer_unique_id}",
    response_model=CustomerDetail,
    summary="One customer across orders",
    description=(
        "The path is customer_unique_id, the person-level id. Olist's customer_id "
        "is different for every order. City and state come from the latest order. "
        "total_spend excludes canceled and unavailable orders. recency_days is "
        "measured against the latest non-excluded purchase in the loaded dataset."
    ),
)
def read_customer(
    customer_unique_id: Annotated[str, Path(pattern=_HEX_ID)],
    page: Annotated[PageParams, Depends(get_page)],
    session: Annotated[Session, Depends(get_db)],
) -> CustomerDetail:
    return customer_detail(session, customer_unique_id, page)


@router.get(
    "/sellers/{seller_id}",
    response_model=SellerDetail,
    summary="One seller's revenue, reviews, and late rate",
)
def read_seller(
    seller_id: Annotated[str, Path(pattern=_HEX_ID)],
    session: Annotated[Session, Depends(get_db)],
) -> SellerDetail:
    return seller_detail(session, seller_id)
