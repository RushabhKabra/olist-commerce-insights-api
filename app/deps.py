"""Shared FastAPI dependencies."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated

from fastapi import HTTPException, Query

from app.domain import BR_STATES
from app.schemas import AnalyticsFilter, PageParams

_CATEGORY = re.compile(r"[a-z0-9_]+")


def get_filters(
    date_from: Annotated[
        date | None,
        Query(description="Inclusive start date (YYYY-MM-DD) on the purchase timestamp."),
    ] = None,
    date_to: Annotated[
        date | None,
        Query(description="Inclusive end date (YYYY-MM-DD) on the purchase timestamp."),
    ] = None,
    state: Annotated[
        str | None,
        Query(description="Customer state, a Brazilian UF code such as SP."),
    ] = None,
    category: Annotated[
        str | None,
        Query(description="English category slug such as bed_bath_table."),
    ] = None,
) -> AnalyticsFilter:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to")

    normalized_state: str | None = None
    if state is not None and state.strip() != "":
        normalized_state = state.strip().upper()
        if normalized_state not in BR_STATES:
            raise HTTPException(
                status_code=422,
                detail="state must be a Brazilian UF code such as SP or RJ",
            )

    normalized_category: str | None = None
    if category is not None and category.strip() != "":
        normalized_category = category.strip().lower()
        if not _CATEGORY.fullmatch(normalized_category):
            raise HTTPException(
                status_code=422,
                detail="category must be a lowercase slug such as bed_bath_table",
            )

    return AnalyticsFilter(
        date_from=date_from,
        date_to=date_to,
        state=normalized_state,
        category=normalized_category,
    )


def get_page(
    limit: Annotated[int, Query(ge=1, le=100, description="Page size. Maximum 100.")] = 20,
    offset: Annotated[int, Query(ge=0, description="Number of rows to skip.")] = 0,
) -> PageParams:
    return PageParams(limit=limit, offset=offset)
