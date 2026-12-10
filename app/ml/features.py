"""Column order for the late-delivery logistic regression.

The saved pipeline is fit on a matrix with this exact order. Serving builds the
same row. ``same_state`` is derived from the two states so a caller cannot
contradict them.
"""

from __future__ import annotations

FEATURE_ORDER: tuple[str, ...] = (
    "price",
    "freight_value",
    "item_count",
    "estimated_days",
    "same_state",
    "customer_state",
    "seller_state",
    "category",
)

NUMERIC_INDEXES: list[int] = [0, 1, 2, 3, 4]
CATEGORICAL_INDEXES: list[int] = [5, 6, 7]
MIN_CATEGORY_FREQUENCY = 50
