"""
Daily SmartGrid AI pipeline.

Each task reads its own input from PostgreSQL. Tasks do not exchange local
/tmp files, because Airflow workers may run in different containers/hosts.
The forecasting task supplies real hourly regional aggregates to train.py.

For trained models to be served by FastAPI, configure MODEL_ARTIFACTS_DIR
for both Airflow workers and the backend to point at the same persistent,
shared volume. A task-local filesystem is not sufficient.
"""
from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from airflow import DAG
from airflow.operators.python import PythonOperator

REGIONS = ["north", "south", "east", "west", "central"]
PROJECT_ROOT = Path(
    os.environ.get("SMARTGRID_AI_ROOT", str(Path(__file__).resolve().parents[2]))
)
TRAIN_SCRIPT = PROJECT_ROOT / "ml" / "forecasting" / "train.py"
ANOMALY_MODULE_DIR = PROJECT_ROOT / "ml" / "anomaly_detection"

default_args = {
    "owner": "smartgrid-ai",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}


def _read_recent_readings():
    import pandas as pd
    import psycopg2

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be configured for the Airflow worker.")

    with psycopg2.connect(database_url) as conn:
        df = pd.read_sql_query(
            """
            SELECT meter_id, region, ts, consumption_kwh, voltage
            FROM meter_readings
            WHERE ts >= NOW() - INTERVAL '14 days'
            ORDER BY ts
            """,
            conn,
        )
    if df.empty:
        raise ValueError("No meter readings were found in the last 14 days.")
    df["ts"] = pd.to_datetime(df["ts"], utc=True, errors="coerce")
    df["consumption_kwh"] = pd.to_numeric(df["consumption_kwh"], errors="coerce")
    df["voltage"] = pd.to_numeric(df["voltage"], errors="coerce")
    df = df.dropna(subset=["region", "ts", "consumption_kwh", "voltage"])
    df = df[(df["consumption_kwh"] >= 0) & df["voltage"].between(190, 260)]
    if df.empty:
        raise ValueError("No valid meter readings remain after data-quality filtering.")
    return df


def extract_recent_readings(**context):
    """Validate source availability and report extraction volume."""
    df = _read_recent_readings()
    print(
        f"[extract_recent_readings] extracted {len(df)} valid readings "
        f"across {df['region'].nunique()} regions"
    )


def clean_and_aggregate(**context):
    """Check that each configured region has enough hourly training history."""
    import pandas as pd

    df = _read_recent_readings()
    hourly = (
        df.set_index("ts")
        .groupby("region")["consumption_kwh"]
        .resample("1h")
        .sum()
        .div(1000.0)
        .rename("load_mw")
        .reset_index()
    )
    counts = hourly.groupby("region").size().to_dict()
    print(f"[clean_and_aggregate] hourly observations by region: {counts}")
    missing = [region for region in REGIONS if counts.get(region, 0) < 194]
    if missing:
        raise ValueError(
            "Insufficient hourly history (need at least 194 observations) "
            f"for regions: {missing}"
        )


def score_batch_anomalies(**context):
    """Fit regional Isolation Forests on recent valid readings and report flags."""
    df = _read_recent_readings()
    sys.path.insert(0, str(ANOMALY_MODULE_DIR))
    from detector import score_recent_readings

    scored = score_recent_readings(df)
    flagged = scored[scored["is_anomaly"]]
    print(
        f"[score_batch_anomalies] flagged {len(flagged)} of "
        f"{len(scored)} readings across {scored['region'].nunique()} regions"
    )


def retrain_forecasting_model(**context):
    """Train each regional model from fresh hourly aggregates in PostgreSQL."""
    import pandas as pd
    import psycopg2

    if not TRAIN_SCRIPT.is_file():
        raise FileNotFoundError(
            f"Training script not found at {TRAIN_SCRIPT}; set SMARTGRID_AI_ROOT."
        )
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be configured for the Airflow worker.")

    artifact_dir = Path(os.environ.get("MODEL_ARTIFACTS_DIR", "/app/model_artifacts"))
    artifact_dir.mkdir(parents=True, exist_ok=True)
    with psycopg2.connect(database_url) as conn:
        for region in REGIONS:
            hourly = pd.read_sql_query(
                """
                SELECT date_trunc('hour', ts) AS ts,
                       (SUM(consumption_kwh) / 1000.0)::double precision AS load_mw
                FROM meter_readings
                WHERE region = %s
                  AND ts >= NOW() - INTERVAL '14 days'
                  AND consumption_kwh >= 0
                  AND voltage BETWEEN 190 AND 260
                GROUP BY date_trunc('hour', ts)
                ORDER BY ts
                """,
                conn,
                params=(region,),
            )
            if hourly.empty:
                raise ValueError(f"No valid hourly readings available for region '{region}'.")
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".csv", prefix=f"smartgrid-{region}-", delete=True
            ) as csv_file:
                hourly.to_csv(csv_file.name, index=False)
                subprocess.run(
                    [
                        sys.executable,
                        str(TRAIN_SCRIPT),
                        "--region", region,
                        "--epochs", "15",
                        "--input-csv", csv_file.name,
                    ],
                    check=True,
                    cwd=str(PROJECT_ROOT),
                    env={**os.environ, "MODEL_ARTIFACTS_DIR": str(artifact_dir)},
                )


with DAG(
    dag_id="smartgrid_retrain_pipeline",
    description="Daily: validate readings, score anomalies, retrain regional demand forecasters",
    default_args=default_args,
    schedule="0 2 * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["smartgrid-ai", "ml", "forecasting"],
) as dag:
    extract = PythonOperator(
        task_id="extract_recent_readings",
        python_callable=extract_recent_readings,
    )
    clean = PythonOperator(
        task_id="clean_and_aggregate",
        python_callable=clean_and_aggregate,
    )
    score = PythonOperator(
        task_id="score_batch_anomalies",
        python_callable=score_batch_anomalies,
    )
    retrain = PythonOperator(
        task_id="retrain_forecasting_model",
        python_callable=retrain_forecasting_model,
    )
    extract >> clean >> [score, retrain]
