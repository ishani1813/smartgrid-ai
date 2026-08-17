"""
SmartGrid AI - daily batch pipeline.

This is the orchestration layer referenced in the architecture diagram
(AIRFLOW -> Cleaning / Features / Retraining -> TENSORFLOW). It runs nightly
against the accumulated day's readings (Postgres in this local setup; an S3
data lake table in the cloud deployment) and:

  1. extract_recent_readings   - pull the last N days of meter readings
  2. clean_and_aggregate       - resample to hourly regional load, handle
                                  gaps/outlier meters before they poison
                                  training data
  3. score_batch_anomalies     - run the heavier IsolationForest pass
                                  (ml/anomaly_detection/detector.py) that
                                  the streaming z-score check is too cheap
                                  to catch
  4. retrain_forecasting_model - re-run ml/forecasting/train.py per region
                                  so the model keeps up with drifting demand
                                  patterns, and hot-swaps the artifact the
                                  FastAPI backend loads

Each task is intentionally a thin wrapper that shells out to the same
scripts used for local development (ml/forecasting/train.py,
ml/anomaly_detection/detector.py), so "what Airflow runs in prod" and "what
a developer runs on their laptop" never drift apart.
"""
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

REGIONS = ["north", "south", "east", "west", "central"]

default_args = {
    "owner": "smartgrid-ai",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}


def extract_recent_readings(**context):
    """Pull last 14 days of readings from Postgres into a staging DataFrame.
    In the cloud deployment this instead reads Parquet partitions from the
    S3 data lake (see infrastructure/aws/README.md)."""
    import pandas as pd
    import psycopg2
    import os

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    df = pd.read_sql(
        """
        SELECT meter_id, region, ts, consumption_kwh, voltage
        FROM meter_readings
        WHERE ts >= now() - interval '14 days'
        """,
        conn,
    )
    staging_path = "/tmp/smartgrid_readings_raw.parquet"
    df.to_parquet(staging_path)
    context["ti"].xcom_push(key="staging_path", value=staging_path)


def clean_and_aggregate(**context):
    import pandas as pd

    staging_path = context["ti"].xcom_pull(key="staging_path")
    df = pd.read_parquet(staging_path)

    # drop obviously bad rows (negative consumption, out-of-band voltage)
    df = df[(df["consumption_kwh"] >= 0) & df["voltage"].between(190, 260)]

    hourly = (
        df.set_index("ts")
        .groupby("region")
        .resample("1h")["consumption_kwh"]
        .sum()
        .reset_index()
    )
    clean_path = "/tmp/smartgrid_readings_hourly.parquet"
    hourly.to_parquet(clean_path)
    context["ti"].xcom_push(key="clean_path", value=clean_path)


def score_batch_anomalies(**context):
    import sys
    import pandas as pd

    sys.path.append("/opt/airflow/dags/../../ml/anomaly_detection")
    from detector import score_recent_readings  # noqa: E402

    staging_path = context["ti"].xcom_pull(key="staging_path")
    df = pd.read_parquet(staging_path)
    scored = score_recent_readings(df)
    flagged = scored[scored["is_anomaly"]]
    print(f"[score_batch_anomalies] flagged {len(flagged)} readings across regions")


def retrain_forecasting_model(**context):
    import subprocess

    for region in REGIONS:
        subprocess.run(
            ["python", "/opt/airflow/dags/../../ml/forecasting/train.py",
             "--region", region, "--epochs", "15"],
            check=True,
        )


with DAG(
    dag_id="smartgrid_retrain_pipeline",
    description="Daily: clean readings, score anomalies, retrain demand forecaster",
    default_args=default_args,
    schedule="0 2 * * *",   # 02:00 daily
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["smartgrid-ai", "ml", "forecasting"],
) as dag:

    t1 = PythonOperator(task_id="extract_recent_readings", python_callable=extract_recent_readings)
    t2 = PythonOperator(task_id="clean_and_aggregate", python_callable=clean_and_aggregate)
    t3 = PythonOperator(task_id="score_batch_anomalies", python_callable=score_batch_anomalies)
    t4 = PythonOperator(task_id="retrain_forecasting_model", python_callable=retrain_forecasting_model)

    t1 >> t2 >> [t3, t4]
