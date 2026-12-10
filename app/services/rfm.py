"""Recency, frequency, and monetary segments.

Scores are fixed rules, not a model. Recency is measured against the latest purchase
in the filtered set, so a sample that ends in 2018 is not judged against today's date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain import cents_to_reais, share
from app.schemas import AnalyticsFilter, RfmResponse, SegmentRow

SEGMENT_ORDER: tuple[str, ...] = (
    "champions",
    "loyal",
    "at_risk",
    "big_spenders",
    "recent",
    "hibernating",
    "need_attention",
)

RFM_DESCRIPTION = (
    "Recency, frequency, and monetary value for customer_unique_id. "
    "Recency is days between the customer's last included purchase and the latest "
    "included purchase in the filter, not the wall clock. "
    "Recency score: 5 within 30 days, 4 within 90, 3 within 180, 2 within 365, else 1. "
    "Frequency score: 1 through 4 orders map to scores 1 through 4; 5 or more is 5. "
    "Monetary score: quintiles of included spend (linear percentile). "
    "If spend does not vary, every customer gets monetary score 3. "
    "Segments, first match: "
    "champions (repeat, recency >= 4, monetary >= 4); "
    "loyal (repeat, recency >= 3); "
    "at_risk (repeat, recency <= 2); "
    "big_spenders (one order, monetary >= 4, recency >= 3); "
    "recent (one order, recency >= 4); "
    "hibernating (recency <= 2); "
    "need_attention (everyone else). "
    "Canceled and unavailable orders are excluded."
)


@dataclass(frozen=True)
class CustomerFact:
    customer_unique_id: str
    last_purchase: datetime
    frequency: int
    monetary_cents: int


def recency_score(days: int) -> int:
    if days <= 30:
        return 5
    if days <= 90:
        return 4
    if days <= 180:
        return 3
    if days <= 365:
        return 2
    return 1


def frequency_score(orders: int) -> int:
    if orders >= 5:
        return 5
    return max(orders, 1)


def monetary_score(cents: int, edges: tuple[float, float, float, float] | None) -> int:
    if edges is None:
        return 3
    p20, p40, p60, p80 = edges
    if cents >= p80:
        return 5
    if cents >= p60:
        return 4
    if cents >= p40:
        return 3
    if cents >= p20:
        return 2
    return 1


def percentile_edges(values: list[int]) -> tuple[float, float, float, float] | None:
    """Linear percentiles. None when the 20th and 80th percentiles are equal."""

    if not values:
        return None
    ordered = sorted(values)

    def percentile(fraction: float) -> float:
        if len(ordered) == 1:
            return float(ordered[0])
        position = (len(ordered) - 1) * fraction
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        weight = position - lower
        return ordered[lower] * (1 - weight) + ordered[upper] * weight

    edges = (percentile(0.2), percentile(0.4), percentile(0.6), percentile(0.8))
    if edges[0] == edges[3]:
        return None
    return edges


def segment_for(recency: int, frequency: int, monetary: int) -> str:
    if frequency >= 2 and recency >= 4 and monetary >= 4:
        return "champions"
    if frequency >= 2 and recency >= 3:
        return "loyal"
    if frequency >= 2 and recency <= 2:
        return "at_risk"
    if frequency == 1 and monetary >= 4 and recency >= 3:
        return "big_spenders"
    if frequency == 1 and recency >= 4:
        return "recent"
    if recency <= 2:
        return "hibernating"
    return "need_attention"


def summarize_rfm(facts: list[CustomerFact], filters: AnalyticsFilter) -> RfmResponse:
    if not facts:
        return RfmResponse(
            filters=filters,
            reference_date=None,
            customers=0,
            segments=_empty_segments(),
        )

    reference = max(fact.last_purchase for fact in facts)
    edges = percentile_edges([fact.monetary_cents for fact in facts])
    grouped: dict[str, list[tuple[int, int, int]]] = {name: [] for name in SEGMENT_ORDER}
    for fact in facts:
        days = (reference.date() - fact.last_purchase.date()).days
        scores = (
            days,
            fact.frequency,
            fact.monetary_cents,
        )
        name = segment_for(
            recency_score(days),
            frequency_score(fact.frequency),
            monetary_score(fact.monetary_cents, edges),
        )
        grouped[name].append(scores)

    total = len(facts)
    segments: list[SegmentRow] = []
    for name in SEGMENT_ORDER:
        rows = grouped[name]
        count = len(rows)
        if count == 0:
            segments.append(
                SegmentRow(
                    segment=name,
                    customers=0,
                    share=0.0,
                    avg_recency_days=None,
                    avg_frequency=None,
                    avg_monetary=None,
                    total_monetary=0.0,
                )
            )
            continue
        recency_values = [row[0] for row in rows]
        frequency_values = [row[1] for row in rows]
        monetary_values = [row[2] for row in rows]
        segments.append(
            SegmentRow(
                segment=name,
                customers=count,
                share=share(count, total),
                avg_recency_days=round(sum(recency_values) / count, 1),
                avg_frequency=round(sum(frequency_values) / count, 2),
                avg_monetary=cents_to_reais(round(sum(monetary_values) / count)),
                total_monetary=cents_to_reais(sum(monetary_values)),
            )
        )
    return RfmResponse(
        filters=filters,
        reference_date=reference.date(),
        customers=total,
        segments=segments,
    )


def _empty_segments() -> list[SegmentRow]:
    return [
        SegmentRow(
            segment=name,
            customers=0,
            share=0.0,
            avg_recency_days=None,
            avg_frequency=None,
            avg_monetary=None,
            total_monetary=0.0,
        )
        for name in SEGMENT_ORDER
    ]
