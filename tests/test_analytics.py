"""Analytics endpoints against an independent aggregation of the sample."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.domain import cents_to_reais
from app.etl.types import PreparedTables
from app.schemas import AnalyticsFilter
from app.services.rfm import CustomerFact, summarize_rfm
from tests.reference import (
    delivery_totals,
    payment_cents,
    qualifying_items,
    revenue_cents,
    review_score_counts,
    seller_revenue,
)


def test_revenue_matches_the_item_prices(client: TestClient, prepared: PreparedTables) -> None:
    cents, orders = revenue_cents(prepared)
    body = client.get("/analytics/revenue").json()
    assert body["orders"] == orders
    assert body["revenue"] == cents_to_reais(cents)
    assert sum(point["orders"] for point in body["series"]) == orders
    months = [point["month"] for point in body["series"]]
    assert months == sorted(months)
    assert body["series"][0]["month"] == "2017-01"
    assert body["series"][-1]["month"] == "2018-08"


def test_state_category_and_date_filters_change_revenue(
    client: TestClient,
    prepared: PreparedTables,
) -> None:
    cents, orders = revenue_cents(prepared, state="SP")
    body = client.get("/analytics/revenue", params={"state": "sp"}).json()
    assert body["orders"] == orders
    assert body["revenue"] == cents_to_reais(cents)
    assert body["filters"]["state"] == "SP"

    unfiltered = client.get("/analytics/revenue").json()["orders"]
    narrowed = client.get(
        "/analytics/revenue",
        params={"date_from": "2018-01-01", "date_to": "2018-01-31"},
    ).json()
    assert narrowed["orders"] < unfiltered
    assert narrowed["orders"] > 0

    categories = client.get("/analytics/categories", params={"limit": 1}).json()
    top = categories["categories"][0]["category"]
    filtered_cents, filtered_orders = revenue_cents(prepared, category=top)
    filtered = client.get("/analytics/revenue", params={"category": top}).json()
    assert filtered["orders"] == filtered_orders
    assert filtered["revenue"] == cents_to_reais(filtered_cents)
    assert client.get("/analytics/revenue", params={"category": ""}).json()["orders"] == unfiltered


def test_filter_validation(client: TestClient) -> None:
    inverted = client.get(
        "/analytics/revenue",
        params={"date_from": "2018-02-01", "date_to": "2018-01-01"},
    )
    assert inverted.status_code == 422
    assert client.get("/analytics/revenue", params={"state": "Sao"}).status_code == 422
    assert client.get("/analytics/revenue", params={"state": "ZZ"}).status_code == 422
    assert client.get("/analytics/sellers", params={"limit": 0}).status_code == 422
    assert client.get("/analytics/categories", params={"category": "Bed Bath"}).status_code == 422


def test_categories_are_sorted_and_paginated(client: TestClient, prepared: PreparedTables) -> None:
    first = client.get("/analytics/categories", params={"limit": 1, "offset": 0}).json()
    second = client.get("/analytics/categories", params={"limit": 1, "offset": 1}).json()
    assert first["total"] == second["total"]
    assert first["total"] > 1
    assert first["categories"][0]["category"] != second["categories"][0]["category"]
    assert first["categories"][0]["revenue"] >= second["categories"][0]["revenue"]
    cents = sum(item["price_cents"] for item, _order in qualifying_items(prepared))
    listed = client.get("/analytics/categories", params={"limit": 100}).json()
    assert sum(round(row["revenue"] * 100) for row in listed["categories"]) == cents


def test_seller_leaderboard_matches_revenue(client: TestClient, prepared: PreparedTables) -> None:
    expected = seller_revenue(prepared)
    body = client.get("/analytics/sellers", params={"limit": 100, "offset": 0}).json()
    assert body["total"] == len(expected)
    seen: list[tuple[int, str]] = []
    for row in body["sellers"]:
        cents = round(row["revenue"] * 100)
        assert cents == expected[row["seller_id"]]
        assert row["orders"] > 0
        if row["late_rate"] is not None:
            assert 0 <= row["late_rate"] <= 1
        seen.append((cents, row["seller_id"]))
    assert seen == sorted(seen, key=lambda item: (-item[0], item[1]))
    page = client.get("/analytics/sellers", params={"limit": 1, "offset": len(expected)}).json()
    assert page["sellers"] == []
    assert page["total"] == len(expected)


def test_delivery_uses_calendar_dates(client: TestClient, prepared: PreparedTables) -> None:
    orders, late = delivery_totals(prepared)
    body = client.get("/analytics/delivery").json()
    assert body["orders"] == orders
    assert body["late_orders"] == late
    assert late > 0
    assert body["late_rate"] == round(late / orders, 4)
    assert sum(row["orders"] for row in body["by_state"]) == orders
    sp_orders, sp_late = delivery_totals(prepared, state="SP")
    sp = client.get("/analytics/delivery", params={"state": "SP"}).json()
    assert sp["orders"] == sp_orders
    assert sp["late_orders"] == sp_late


def test_reviews_and_payments(client: TestClient, prepared: PreparedTables) -> None:
    counts = review_score_counts(prepared)
    reviews = client.get("/analytics/reviews").json()
    assert reviews["reviews"] == sum(counts.values())
    assert [bucket["score"] for bucket in reviews["distribution"]] == [1, 2, 3, 4, 5]
    assert sum(bucket["reviews"] for bucket in reviews["distribution"]) == reviews["reviews"]
    assert abs(sum(bucket["share"] for bucket in reviews["distribution"]) - 1) < 0.01

    payments = payment_cents(prepared)
    body = client.get("/analytics/payments").json()
    assert round(body["value"] * 100) == sum(payments.values())
    assert {row["payment_type"] for row in body["payments"]} == set(payments)
    assert abs(sum(row["share"] for row in body["payments"]) - 1) < 0.01


def test_rfm_segments_match_customer_facts(client: TestClient, prepared: PreparedTables) -> None:
    grouped: dict[str, list] = {}
    orders = {row["order_id"]: row for row in prepared.orders}
    customers = {row["customer_id"]: row for row in prepared.customers}
    for item, order in qualifying_items(prepared):
        unique_id = customers[order["customer_id"]]["customer_unique_id"]
        bucket = grouped.setdefault(unique_id, [])
        bucket.append(item)
    facts = []
    for unique_id, items in grouped.items():
        purchase_times = [orders[item["order_id"]]["purchase_timestamp"] for item in items]
        facts.append(
            CustomerFact(
                customer_unique_id=unique_id,
                last_purchase=max(purchase_times),
                frequency=len({item["order_id"] for item in items}),
                monetary_cents=sum(item["price_cents"] for item in items),
            )
        )
    expected = summarize_rfm(facts, AnalyticsFilter()).model_dump(mode="json")
    body = client.get("/analytics/customers/rfm").json()
    assert body["customers"] == expected["customers"]
    assert body["reference_date"] == expected["reference_date"]
    assert {row["segment"]: row["customers"] for row in body["segments"]} == {
        row["segment"]: row["customers"] for row in expected["segments"]
    }
    assert sum(row["customers"] for row in body["segments"]) == body["customers"]
    assert any(row["customers"] > 0 and row["avg_frequency"] >= 2 for row in body["segments"])
