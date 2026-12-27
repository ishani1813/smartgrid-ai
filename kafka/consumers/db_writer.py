"""
Kafka-to-Postgres stream consumer.

Persists meter readings and generated anomaly alerts in one PostgreSQL
transaction. Kafka offsets are committed only after that transaction succeeds,
providing at-least-once delivery across consumer/database failures.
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
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://smartgrid:smartgrid@localhost:5432/smartgrid"
)
TOPIC = "smart-meter-readings"

ROLLING_WINDOW = 50
MIN_SAMPLES_FOR_SCORING = 15
Z_SCORE_THRESHOLD = 3.0
BATCH_SIZE = 20
BATCH_FLUSH_SECONDS = 2.0


def connect_db(retries: int = 30, delay: float = 2.0):
    for attempt in range(retries):
        try:
            return psycopg2.connect(DATABASE_URL)
        except psycopg2.OperationalError as exc:
            print(f"[db-writer] Postgres not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Postgres after retries")


def build_consumer(retries: int = 30, delay: float = 2.0) -> KafkaConsumer:
    for attempt in range(retries):
        try:
            return KafkaConsumer(
                TOPIC,
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                value_deserializer=lambda value: json.loads(value.decode("utf-8")),
                key_deserializer=lambda key: key.decode("utf-8") if key else None,
                auto_offset_reset="latest",
                enable_auto_commit=False,
                group_id="db-writer",
                max_poll_records=BATCH_SIZE,
            )
        except Exception as exc:  # noqa: BLE001 - broker may still be starting
            print(f"[db-writer] Kafka not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Kafka after retries")


def zscore(value: float, history: deque) -> float:
    if len(history) < MIN_SAMPLES_FOR_SCORING:
        return 0.0
    mean = sum(history) / len(history)
    variance = sum((sample - mean) ** 2 for sample in history) / len(history)
    std = variance ** 0.5
    return 0.0 if std == 0 else (value - mean) / std


def persist_batch(conn, consumer, reading_batch, alert_batch) -> None:
    """Persist the complete batch before acknowledging its Kafka offsets."""
    if not reading_batch:
        return

    try:
        with conn.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO meter_readings
                    (meter_id, region, ts, consumption_kwh, voltage, is_anomaly)
                VALUES %s
                """,
                reading_batch,
            )
            if alert_batch:
                execute_values(
                    cur,
                    """
                    INSERT INTO alerts
                        (meter_id, region, ts, consumption_kwh, z_score, severity, message)
                    VALUES %s
                    """,
                    alert_batch,
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    # If this fails after the DB commit, Kafka may redeliver the batch.
    # That is preferable to losing readings; this consumer uses at-least-once
    # semantics and downstream records should be deduplicated for strict
    # exactly-once effects.
    consumer.commit()
    reading_batch.clear()
    alert_batch.clear()


def main() -> None:
    conn = connect_db()
    consumer = build_consumer()

    history_by_meter: dict[str, deque] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))
    reading_batch = []
    alert_batch = []
    last_flush = time.monotonic()

    print(f"[db-writer] consuming '{TOPIC}' and writing transactionally to Postgres")

    try:
        while True:
            records = consumer.poll(timeout_ms=500, max_records=BATCH_SIZE)
            for partition_records in records.values():
                for message in partition_records:
                    reading = message.value
                    meter_id = reading["meter_id"]
                    region = reading["region"]
                    consumption = float(reading["consumption_kwh"])
                    voltage = float(reading["voltage"])
                    ts = reading["ts"]

                    history = history_by_meter[meter_id]
                    score = zscore(consumption, history)
                    is_anomaly = abs(score) >= Z_SCORE_THRESHOLD
                    history.append(consumption)

                    reading_batch.append(
                        (meter_id, region, ts, consumption, voltage, is_anomaly)
                    )

                    if is_anomaly:
                        severity = "critical" if abs(score) >= 5 else "warning"
                        alert_batch.append(
                            (
                                meter_id,
                                region,
                                ts,
                                consumption,
                                score,
                                severity,
                                f"{meter_id} in {region} reading {consumption:.2f} kWh "
                                f"is {abs(score):.1f} std devs from its rolling baseline",
                            )
                        )
                        print(
                            f"[db-writer] ALERT {severity.upper()} "
                            f"meter={meter_id} z={score:.2f} kwh={consumption:.2f}"
                        )

            now = time.monotonic()
            if reading_batch and (
                len(reading_batch) >= BATCH_SIZE
                or now - last_flush >= BATCH_FLUSH_SECONDS
            ):
                persist_batch(conn, consumer, reading_batch, alert_batch)
                last_flush = now
    finally:
        consumer.close()
        conn.close()


if __name__ == "__main__":
    main()
