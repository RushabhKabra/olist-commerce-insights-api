# Commerce Insights API

Read-only FastAPI service over the [Olist Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce): about 100,000 orders from 2016 to 2018. It answers how revenue moved, which categories and sellers contributed, where deliveries missed the promise, how customers split on recency / frequency / spend, and how likely one new order is to arrive late.

The demo database is a real 400-order subset. The late-delivery model is trained on the full public extract. Numbers below are from those runs, not targets.

## Run the demo

```bash
python3 -m venv .venv
source .venv/bin/activate
make install
make demo
```

`make demo` loads `data/sample` into SQLite and serves `http://127.0.0.1:8000`. Interactive docs are at `/docs`.

```bash
docker compose up --build
```

Compose starts Postgres 16 and the API. The database password in `docker-compose.yml` is only for that local demo. The image is `python:3.12-slim` and runs as a non-root user. On startup it loads the same sample.

## Endpoints

Filters on the analytics routes: `date_from`, `date_to` (inclusive purchase dates), `state` (customer UF, such as `SP`), `category` (English slug, such as `bed_bath_table`). `limit` (1–100) and `offset` paginate categories, sellers, and the orders inside a customer. Unknown ids return 404. Bad filters and bad predict bodies return 422. `/health` returns 503 when the tables or the model file are missing.

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/health` | Database, tables, and whether the model file loaded |
| GET | `/analytics/revenue` | Monthly item-price revenue and order counts |
| GET | `/analytics/categories` | Categories ranked by revenue |
| GET | `/analytics/sellers` | Seller revenue, average review, late rate |
| GET | `/analytics/delivery` | Late rate and calendar days by customer state |
| GET | `/analytics/reviews` | Review-score distribution |
| GET | `/analytics/payments` | Payment-type mix |
| GET | `/analytics/customers/rfm` | RFM segment counts |
| GET | `/orders/{order_id}` | One order with items, payments, and reviews |
| GET | `/customers/{customer_unique_id}` | One person across orders |
| GET | `/sellers/{seller_id}` | One seller |
| POST | `/predict/late-delivery` | Late-delivery score |

`customer_unique_id` is the person. Olist's `customer_id` changes on every order.

## Sample responses

These are from `make demo` after loading `data/sample`. Revenue is the sum of item prices on the 387 orders that are not `canceled` or `unavailable` (the sample has 10 canceled and 3 unavailable). Payment totals are higher because they include freight.

```bash
curl -s http://127.0.0.1:8000/analytics/reviews
```

The body below is the response with null filters removed. Every analytics payload also echoes `date_from`, `date_to`, `state`, and `category`.

```json
{
  "reviews": 396,
  "average_score": 4.37,
  "distribution": [
    {"score": 1, "reviews": 26, "share": 0.0657},
    {"score": 2, "reviews": 9, "share": 0.0227},
    {"score": 3, "reviews": 24, "share": 0.0606},
    {"score": 4, "reviews": 69, "share": 0.1742},
    {"score": 5, "reviews": 268, "share": 0.6768}
  ]
}
```

`GET /analytics/revenue` on this sample returns `revenue: 49817.19` and `orders: 387`, from `2017-01` (437.55, 18 orders) through `2018-08`. `GET /analytics/categories?limit=3` ranks `telephony` (4893.14), `watches_gifts` (4816.19), and `sports_leisure` (3388.69). `GET /analytics/delivery` reports 385 delivered orders, 18 late (4.68%), average 11.87 actual days against 25.32 estimated days. São Paulo in that response is 153 orders, 6 late, late rate 0.0392.

```bash
curl -s http://127.0.0.1:8000/orders/00010242fe8c5a6d1ba2dd792cb16214
```

```json
{
  "order_id": "00010242fe8c5a6d1ba2dd792cb16214",
  "status": "delivered",
  "purchase_timestamp": "2017-09-13T08:59:02",
  "estimated_delivery_at": "2017-09-29T00:00:00",
  "delivered_customer_at": "2017-09-20T23:43:48",
  "is_late": false,
  "total_price": 58.9,
  "total_freight": 13.29,
  "customer": {"customer_unique_id": "871766c5855e863f6eccc05f988b23cb", "city": "campos dos goytacazes", "state": "RJ"},
  "items": [
    {"order_item_id": 1, "category": "cool_stuff", "seller_state": "SP", "price": 58.9, "freight_value": 13.29}
  ],
  "payments": [{"payment_type": "credit_card", "installments": 2, "value": 72.19}],
  "reviews": [{"score": 5, "comment_message": "Perfeito, produto entregue antes do combinado."}]
}
```

That order was delivered on 20 September against a 29 September estimate, so `is_late` is false, and the review says it arrived before the promise. Price 58.90 plus freight 13.29 is the 72.19 payment. The JSON above is the relevant fields. The full body also includes ids, approval and carrier timestamps, and the review id. A delivery on the estimated calendar date is also on time, even though the stored estimate is midnight and the delivery timestamp is later that day. The test suite checks an order where those two comparisons disagree.

```bash
curl -s -X POST http://127.0.0.1:8000/predict/late-delivery \
  -H 'content-type: application/json' \
  -d '{"customer_state":"RJ","seller_state":"SP","price":129.90,"freight_value":22.40,"item_count":1,"category":"bed_bath_table","estimated_days":8}'
```

```json
{
  "late_probability": 0.9239,
  "predicted_late": true,
  "threshold": 0.63,
  "same_state": false,
  "model": "logistic_regression"
}
```

`late_probability` is a ranking score, not a calibrated 92% chance. See the model section.

## Model

`scripts/train_model.py` fits a class-balanced logistic regression on delivered orders. Features known at purchase: customer state, seller state (the seller of the highest-priced item), price, freight, unit count, category, promised calendar days, and a same-state flag. The label is the same calendar-date rule as the API. Categories with fewer than 50 training orders share one weight.

The split is chronological and was not used to pick the algorithm: train on the earliest 80%, score the latest 20% once.

| | Train | Holdout |
| --- | ---: | ---: |
| Orders | 77,176 | 19,294 |
| Purchase window | 2016-09-15 to 2018-05-26 | 2018-05-26 to 2018-08-29 |
| Late orders | 5,860 (7.59%) | 674 (3.49%) |

Holdout, at the training F1 threshold of 0.63:

| Metric | Value |
| --- | ---: |
| ROC-AUC | 0.699 |
| Average precision | 0.077 |
| Precision | 0.061 |
| Recall | 0.404 |
| F1 | 0.106 |
| Accuracy | 0.762 |
| Brier score | 0.263 |

Two baselines on the same holdout:

- Always predict on time: accuracy **0.965**. The model is worse on accuracy because it flags 23% of holdout orders and only 3.5% are late.
- Risk score = shorter promised window: ROC-AUC **0.750**. That beats the full model (0.699). A different-state flag alone scores 0.402, which is worse than chance.

The extra features did not beat "how many days did the seller promise?" on ranking. The negative coefficient on `estimated_days` (-0.64) is the part that matches that baseline. State coefficients are large for small states and should not be read as stable effects. `class_weight="balanced"` plus a drop in the late rate from 7.6% to 3.5% is why the score is not a frequency. Full output is `models/metrics.json`.

## Dataset

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), license [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The files used here were copied from the public mirror [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data) at commit `d9e49802f3e92d09ee94ab9ccc5e457f207a8959`. The orders file matches sha256 `8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf`.

`data/sample` is 400 real orders, not a synthetic table. The rule is in `scripts/build_sample.py` and `data/sample/SOURCE.txt`: every order from customers with at least four orders in the full extract, ten canceled orders, then a round-robin of delivered orders from 2017-01 through 2018-08, with a few swaps so the sample contains both calendar-late deliveries and same-day deliveries that only look late if you compare the midnight timestamp. Related rows are copied verbatim. The category translation file is the full 71-row file. The sample is biased toward repeat buyers so RFM is visible. On the full extract, most customers order once. Do not quote the sample's 10.7% champions share as an Olist-wide fact.

The full CSVs are not committed. Download them with:

```bash
# Kaggle, when KAGGLE_USERNAME and KAGGLE_KEY are set:
bash scripts/download_data.sh
# without those variables the script uses the pinned GitHub mirror

python -m app.etl load --data-dir data/raw
python scripts/train_model.py --data-dir data/raw
```

Geolocation is downloaded with the rest of the Kaggle bundle and is not loaded. Distance in this project is the pair of states.

## Architecture

```mermaid
flowchart LR
  csv[Olist CSVs] --> etl[app.etl load]
  etl --> db[(SQLite or Postgres)]
  db --> api[FastAPI services]
  etl --> train[scripts/train_model.py]
  train --> model[late_delivery.joblib]
  model --> api
```

`app/etl` cleans types, drops duplicate keys and orphan rows, zero-pads zip prefixes to 5 digits, and stores money as integer cents. `is_late`, `actual_days`, `estimated_days`, and `purchase_month` are written once, from `app/domain.py`, so SQLite and Postgres do not each invent a date rule. Routers validate and call services. Services run the aggregations. `app/crud.py` loads a single order, customer, or seller.

Settings come from the environment: `DATABASE_URL` (default `sqlite:///./data/app.db`), `LOG_LEVEL`, `MODEL_PATH`, `METRICS_PATH`. See `.env.example`. Postgres uses `postgresql+psycopg://`.

Shell helpers: `scripts/run_dev.sh`, `scripts/seed_sample.sh`, `scripts/healthcheck.sh`, `scripts/download_data.sh`.

## Definitions

- **Revenue.** Sum of item prices, excluding `canceled` and `unavailable`. A category filter sums only matching items. An order is counted if it has at least one matching item.
- **Late.** Delivered calendar date is after the estimated calendar date. The estimate is always midnight in this dataset. Missing delivery timestamp means `is_late` is null. Delivery stats use status `delivered` only.
- **Seller review.** Mean of each order's mean review score. An order with two sellers gives the same order score to each. Canceled and unavailable orders are excluded.
- **Seller late rate.** Share of that seller's delivered orders with a known late flag. Null when the seller has no such orders.
- **Payments.** Sum of payment rows, which include freight. `share` is the share of value.
- **RFM.** Recency is days before the latest purchase in the filtered set, not before today. Frequency is 1–5 by order count. Monetary score is a quintile of spend, or 3 for everyone when spend does not vary. Segments, first match: champions (repeat, recent, high spend), loyal (repeat, relatively recent), at risk (repeat, stale), big spenders (one recent-enough high spend), recent (one recent order), hibernating (stale), need attention (the rest). The route description in `/docs` is the same text.

Category names are the published English translations, including the source typos `home_confort`, `costruction_tools_garden`, and `fashio_female_clothing`. `pc_gamer` and `portateis_cozinha_e_preparadores_de_alimentos` have no official translation and stay in Portuguese.

## Tests

```bash
make check
```

That runs ruff, mypy, and pytest. CI (`.github/workflows/ci.yml`) runs the same three on Ubuntu for every push and pull request. Tests use pytest and FastAPI's `TestClient` (an httpx client) against `data/sample`. They cover the ETL, each endpoint, validation errors, the calendar-late rule, and the committed model's holdout file. There is no Postgres service in CI. SQLite is the default, and the SQL that differs by dialect was avoided by storing the month and the late flag in the load step.

## Limitations

- Read-only. No authentication. Do not expose it as a multi-tenant service.
- `make demo` and `docker compose up` answer questions about 400 orders. Full-data aggregates require a local load.
- The sample over-represents repeat customers.
- The late-delivery model does not beat a shorter-promise baseline on ROC-AUC, and it loses to "always on time" on accuracy. It is a ranking score with a published holdout, not a production decision rule.
- State is the distance proxy. Zip-prefix coordinates from the geolocation file are not in the schema.
- Timestamps are naive, as published, with no timezone.
- Two Portuguese categories have no official English name. Translation typos are kept.

## License

Python code is [MIT](LICENSE). Files under `data/sample/` and `models/` are derived from the Olist dataset and are distributed under CC BY-NC-SA 4.0. See `data/sample/SOURCE.txt` and `models/SOURCE.txt`.
