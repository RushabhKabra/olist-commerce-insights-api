"""CSV names published with the Olist dataset, excluding the geolocation extract.

Geolocation is a zip-prefix centroid table of about a million rows. The API uses
customer and seller state as the distance proxy, so that file is not loaded.
"""

from __future__ import annotations

REQUIRED_FILES: tuple[str, ...] = (
    "olist_customers_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
)
