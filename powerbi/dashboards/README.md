# Power BI — Grid Operations Dashboard

Power BI is the operations/BI layer for stakeholders who live in reporting
tools rather than the live React dashboard (ops managers, regional
directors). It's a separate consumer of the same data, not a replacement
for the real-time app.

## Data sources

1. **PostgreSQL (live operational data)** — native PostgreSQL connector
   pointed at the same database the FastAPI backend uses (or a read
   replica in production):
   - `meter_readings` — for consumption trend visuals
   - `alerts` — for an anomaly-frequency table/heatmap by region and severity
   - `forecasts` — for forecast-vs-actual tracking over time
2. **S3 data lake (historical)** — via the Amazon Athena connector, for
   longer-range trend analysis than Postgres retains.

## Suggested report pages

- **Overview**: KPI cards (total load, active alert count, forecast peak
  for next 24h), regional load bar chart, load trend line.
- **Anomalies**: alert volume by region/severity over time, table of recent
  alerts with drill-through to a meter's full reading history.
- **Forecast accuracy**: forecast vs. actual overlay per region, rolling
  MAE, to track model drift between Airflow retraining runs.

## Refresh strategy

Scheduled refresh every 15–30 minutes against Postgres for the Overview and
Anomalies pages; daily refresh against the Athena/S3 source for the
Forecast Accuracy page, aligned with the nightly Airflow retrain.

`.pbix` files are intentionally not checked into this repo (binary,
environment-specific credentials) — this README is the spec for building
one against a live database connection.
