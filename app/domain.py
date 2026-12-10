"""Business definitions shared by the ETL, the API, and training.

Keeping them in one place is the point: a late delivery means the same thing in the
warehouse tables, the JSON, and the model label.
"""

from __future__ import annotations

from datetime import datetime

BR_STATES = frozenset(
    {
        "AC",
        "AL",
        "AM",
        "AP",
        "BA",
        "CE",
        "DF",
        "ES",
        "GO",
        "MA",
        "MG",
        "MS",
        "MT",
        "PA",
        "PB",
        "PE",
        "PI",
        "PR",
        "RJ",
        "RN",
        "RO",
        "RR",
        "RS",
        "SC",
        "SE",
        "SP",
        "TO",
    }
)

# Orders in these statuses are excluded from revenue, reviews, payments, and RFM.
EXCLUDED_ORDER_STATUSES = ("canceled", "unavailable")
DELIVERED_STATUS = "delivered"
UNKNOWN_CATEGORY = "unknown"


def calendar_is_late(delivered: datetime | None, estimated: datetime | None) -> bool | None:
    """Late means the delivered calendar date is after the estimated calendar date.

    Olist stores ``order_estimated_delivery_date`` at midnight. Comparing the raw
    timestamps would mark every delivery later that same day as late.
    """

    if delivered is None or estimated is None:
        return None
    return delivered.date() > estimated.date()


def calendar_days(end: datetime, start: datetime) -> int:
    return (end.date() - start.date()).days


def month_key(value: datetime) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def category_label(english: str | None, portuguese: str | None) -> str:
    """Prefer the published English translation. Fall back to the Portuguese name.

    Two source categories have no official translation. They stay in Portuguese
    rather than being renamed here.
    """

    if english:
        return english
    if portuguese:
        return portuguese
    return UNKNOWN_CATEGORY


def cents_to_reais(cents: int) -> float:
    return round(cents / 100, 2)


def share(part: int, whole: int) -> float:
    if whole == 0:
        return 0.0
    return round(part / whole, 4)
