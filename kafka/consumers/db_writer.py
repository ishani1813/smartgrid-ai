"""
Stream-processing consumer.

Subscribes to `smart-meter-readings`, persists every reading to Postgres,
and runs a lightweight rolling z-score anomaly check per meter so obviously
abnormal usage is flagged the moment it arrives (sub-second), rather than
waiting for the batch/Airflow layer. Flagged readings are written to the
`alerts` table for the API and dashboard to surface immediately.

This mirrors a real streaming architecture where a fast, cheap detector runs
inline on the stream (this file) and a heavier, more accurate model
(ml/anomaly_detection/detector.py, run via Airflow) periodically re-scores
history and can recalibrate the online thresholds.
"""
import json
import os
import time
from collections import defaultdict, deque
from datetime import datetime

import psycopg2
from kafka import KafkaConsumer
from psycopg2.extras import execute_values

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://smartgrid:smartgrid@localhost:5432/smartgrid")
TOPIC = "smart-meter-readings"

ROLLING_WINDOW = 50          # readings kept per meter for the online baseline
MIN_SAMPLES_FOR_SCORING = 15
Z_SCORE_THRESHOLD = 3.0

BATCH_SIZE = 20
BATCH_FLUSH_SECONDS = 2.0


def connect_db(retries: int = 30, delay: float = 2.0):
    for attempt in range(retries):
        try:
            return psycopg2.connect(DATABASE_URL)
        except Exception as exc:  # noqa: BLE001 - db not ready yet
            print(f"[db-writer] Postgres not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Postgres after retries")


def build_consumer(retries: int = 30, delay: float = 2.0) -> KafkaConsumer:
    for attempt in range(retries):
        try:
            return KafkaConsumer(
                TOPIC,
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                value_deserializer=lambda v: json.loads(v.decode("utf-8")),
                key_deserializer=lambda k: k.decode("utf-8") if k else None,
                auto_offset_reset="latest",
                enable_auto_commit=True,
                group_id="db-writer",
            )
        except Exception as exc:  # noqa: BLE001 - broker not ready yet
            print(f"[db-writer] Kafka not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Kafka after retries")


def zscore(value: float, history: deque) -> float:
    if len(history) < MIN_SAMPLES_FOR_SCORING:
        return 0.0
    mean = sum(history) / len(history)
    variance = sum((x - mean) ** 2 for x in history) / len(history)
    std = variance ** 0.5
    if std == 0:
        return 0.0
    return (value - mean) / std


def main() -> None:
    conn = connect_db()
    conn.autocommit = True
    consumer = build_consumer()

    history_by_meter: dict[str, deque] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))
    reading_batch: list[tuple] = []
    last_flush = time.time()

    print(f"[db-writer] consuming '{TOPIC}' and writing to Postgres")

    with conn.cursor() as cur:
        for message in consumer:
            reading = message.value
            meter_id = reading["meter_id"]
            region = reading["region"]
            consumption = float(reading["consumption_kwh"])
            voltage = float(reading["voltage"])
            ts = reading["ts"]

            history = history_by_meter[meter_id]
            z = zscore(consumption, history)
            is_anomaly = abs(z) >= Z_SCORE_THRESHOLD
            history.append(consumption)

            reading_batch.append((meter_id, region, ts, consumption, voltage, is_anomaly))

            if is_anomaly:
                severity = "critical" if abs(z) >= 5 else "warning"
                cur.execute(
                    """
                    INSERT INTO alerts (meter_id, region, ts, consumption_kwh, z_score, severity, message)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        meter_id,
                        region,
                        ts,
                        consumption,
                        z,
                        severity,
                        f"{meter_id} in {region} reading {consumption:.2f} kWh "
                        f"is {abs(z):.1f} std devs from its rolling baseline",
                    ),
                )
                print(f"[db-writer] ALERT {severity.upper()} meter={meter_id} z={z:.2f} kwh={consumption:.2f}")

            now = time.time()
            if len(reading_batch) >= BATCH_SIZE or (now - last_flush) >= BATCH_FLUSH_SECONDS:
                if reading_batch:
                    execute_values(
                        cur,
                        """
                        INSERT INTO meter_readings
                            (meter_id, region, ts, consumption_kwh, voltage, is_anomaly)
                        VALUES %s
                        """,
                        reading_batch,
                    )
                    reading_batch.clear()
                last_flush = now


if __name__ == "__main__":
    main()
