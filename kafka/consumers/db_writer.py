"""
Kafka-to-Postgres stream consumer.

Persists meter readings and generated anomaly alerts in one PostgreSQL
transaction. Kafka offsets are committed only after that transaction succeeds,
providing at-least-once delivery across consumer/database failures.
"""
import json
import os
import signal
import time
from threading import Event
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


def kafka_connection_options() -> dict:
    """Build kafka-python security options from environment configuration.

    PLAINTEXT remains the local Compose default. Production deployments can
    use TLS or SASL_SSL with PLAIN/SCRAM credentials supplied as a Secret.
    """
    protocol = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT").upper()
    allowed = {"PLAINTEXT", "SSL", "SASL_PLAINTEXT", "SASL_SSL"}
    if protocol not in allowed:
        raise ValueError(f"Unsupported KAFKA_SECURITY_PROTOCOL: {protocol}")

    options = {"security_protocol": protocol}
    if protocol in {"SSL", "SASL_SSL"}:
        ca_file = os.getenv("KAFKA_SSL_CA_LOCATION")
        cert_file = os.getenv("KAFKA_SSL_CERT_LOCATION")
        key_file = os.getenv("KAFKA_SSL_KEY_LOCATION")
        if ca_file:
            options["ssl_cafile"] = ca_file
        if cert_file:
            options["ssl_certfile"] = cert_file
        if key_file:
            options["ssl_keyfile"] = key_file
        key_password = os.getenv("KAFKA_SSL_KEY_PASSWORD")
        if key_password:
            options["ssl_password"] = key_password

    if protocol in {"SASL_PLAINTEXT", "SASL_SSL"}:
        mechanism = os.getenv("KAFKA_SASL_MECHANISM", "SCRAM-SHA-512").upper()
        if mechanism not in {"PLAIN", "SCRAM-SHA-256", "SCRAM-SHA-512"}:
            raise ValueError(
                "KAFKA_SASL_MECHANISM must be PLAIN, SCRAM-SHA-256, or SCRAM-SHA-512"
            )
        username = os.getenv("KAFKA_SASL_USERNAME")
        password = os.getenv("KAFKA_SASL_PASSWORD")
        if not username or not password:
            raise ValueError(
                "KAFKA_SASL_USERNAME and KAFKA_SASL_PASSWORD are required "
                "when SASL is enabled"
            )
        options.update(
            sasl_mechanism=mechanism,
            sasl_plain_username=username,
            sasl_plain_password=password,
        )
    return options


def connect_db(retries: int = 30, delay: float = 2.0):
    for attempt in range(retries):
        try:
            return psycopg2.connect(DATABASE_URL)
        except psycopg2.OperationalError as exc:
            print(f"[db-writer] Postgres not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Postgres after retries")


def build_consumer(retries: int = 30, delay: float = 2.0) -> KafkaConsumer:
    connection_options = kafka_connection_options()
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
                **connection_options,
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
    stop_event = Event()

    def request_shutdown(signum, _frame) -> None:
        print(f"[db-writer] received signal {signum}; draining pending records")
        stop_event.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    conn = None
    consumer = None
    try:
        conn = connect_db()
        consumer = build_consumer()

        history_by_meter: dict[str, deque] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))
        reading_batch = []
        alert_batch = []
        last_flush = time.monotonic()

        print(f"[db-writer] consuming '{TOPIC}' and writing transactionally to Postgres")

        while not stop_event.is_set():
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

        if reading_batch:
            persist_batch(conn, consumer, reading_batch, alert_batch)
        print("[db-writer] shutdown complete")
    finally:
        if consumer is not None:
            consumer.close()
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
