"""RFM score rules, including the percentile example used in the README."""

from __future__ import annotations

from datetime import datetime

from app.domain import calendar_is_late
from app.schemas import AnalyticsFilter
from app.services.rfm import (
    SEGMENT_ORDER,
    CustomerFact,
    monetary_score,
    percentile_edges,
    recency_score,
    segment_for,
    summarize_rfm,
)


def test_calendar_late_ignores_the_midnight_estimate() -> None:
    estimated = datetime(2018, 1, 10, 0, 0, 0)
    same_day = datetime(2018, 1, 10, 18, 30, 0)
    next_day = datetime(2018, 1, 11, 8, 0, 0)
    assert calendar_is_late(same_day, estimated) is False
    assert calendar_is_late(next_day, estimated) is True
    assert calendar_is_late(None, estimated) is None


def test_segment_rules() -> None:
    assert segment_for(5, 4, 5) == "champions"
    assert segment_for(5, 2, 2) == "loyal"
    assert segment_for(2, 3, 5) == "at_risk"
    assert segment_for(5, 1, 5) == "big_spenders"
    assert segment_for(3, 1, 5) == "big_spenders"
    assert segment_for(5, 1, 2) == "recent"
    assert segment_for(1, 1, 5) == "hibernating"
    assert segment_for(3, 1, 2) == "need_attention"


def test_linear_percentiles_and_summary() -> None:
    edges = percentile_edges([100, 200, 300, 400, 500])
    assert edges is not None
    assert [round(edge) for edge in edges] == [180, 260, 340, 420]
    assert [monetary_score(cents, edges) for cents in (100, 200, 300, 400, 500)] == [1, 2, 3, 4, 5]
    assert percentile_edges([10, 10, 10]) is None
    assert recency_score(0) == 5
    assert recency_score(400) == 1

    reference = datetime(2018, 8, 1, 12, 0, 0)
    facts = [
        CustomerFact("champ", reference, 4, 50_000),
        CustomerFact("once", datetime(2018, 7, 20), 1, 1_000),
    ]
    summary = summarize_rfm(facts, AnalyticsFilter())
    assert summary.reference_date is not None
    assert summary.reference_date.isoformat() == "2018-08-01"
    assert summary.customers == 2
    counts = {row.segment: row.customers for row in summary.segments}
    assert sum(counts.values()) == 2
    assert set(counts) == set(SEGMENT_ORDER)
    assert counts["recent"] == 1
