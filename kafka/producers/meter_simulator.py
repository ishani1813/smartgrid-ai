"""
Smart meter event simulator.

Publishes synthetic, realistic electricity-consumption readings for a fleet
of meters to the smart-meter-readings Kafka topic.
"""
import json
import math
import os
import random
import signal
import time
from threading import Event
from datetime import datetime, timezone

from kafka import KafkaProducer

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
NUM_METERS = int(os.getenv("NUM_METERS", "25"))
EMIT_INTERVAL_SECONDS = float(os.getenv("EMIT_INTERVAL_SECONDS", "1"))
TOPIC = "smart-meter-readings"
REGIONS = ["north", "south", "east", "west", "central"]
ANOMALY_PROBABILITY = 0.003


def kafka_connection_options() -> dict:
    """Build kafka-python TLS/SASL options; local development defaults to PLAINTEXT."""
    protocol = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT").upper()
    allowed = {"PLAINTEXT", "SSL", "SASL_PLAINTEXT", "SASL_SSL"}
    if protocol not in allowed:
        raise ValueError(f"Unsupported KAFKA_SECURITY_PROTOCOL: {protocol}")

    options = {"security_protocol": protocol}
    if protocol in {"SSL", "SASL_SSL"}:
        for env_name, option_name in (
            ("KAFKA_SSL_CA_LOCATION", "ssl_cafile"),
            ("KAFKA_SSL_CERT_LOCATION", "ssl_certfile"),
            ("KAFKA_SSL_KEY_LOCATION", "ssl_keyfile"),
        ):
            value = os.getenv(env_name)
            if value:
                options[option_name] = value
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


def base_load_kwh(hour_float: float, meter_baseline: float) -> float:
    """Two-peak daily curve: morning ramp + evening peak, low overnight."""
    morning = math.exp(-((hour_float - 8) ** 2) / (2 * 2.5 ** 2))
    evening = math.exp(-((hour_float - 19) ** 2) / (2 * 3.0 ** 2))
    shape = 0.3 + 0.9 * morning + 1.2 * evening
    return meter_baseline * shape


def make_reading(meter_id: str, region: str, meter_baseline: float) -> dict:
    now = datetime.now(timezone.utc)
    hour_float = now.hour + now.minute / 60
    consumption = base_load_kwh(hour_float, meter_baseline)
    consumption += random.gauss(0, meter_baseline * 0.08)

    if random.random() < ANOMALY_PROBABILITY:
        consumption *= random.uniform(3, 6)

    consumption = max(0.0, round(consumption, 3))
    voltage = round(random.gauss(230, 2.5), 2)
    return {
        "meter_id": meter_id,
        "region": region,
        "ts": now.isoformat(),
        "consumption_kwh": consumption,
        "voltage": voltage,
    }


def build_producer(retries: int = 30, delay: float = 2.0) -> KafkaProducer:
    """Kafka may still be starting up when this container boots, so retry."""
    connection_options = kafka_connection_options()
    for attempt in range(retries):
        try:
            return KafkaProducer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda k: k.encode("utf-8"),
                linger_ms=50,
                **connection_options,
            )
        except Exception as exc:  # noqa: BLE001 - broker not ready yet
            print(f"[meter-simulator] Kafka not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Kafka after retries")


def main() -> None:
    stop_event = Event()

    def request_shutdown(signum, _frame) -> None:
        print(f"[meter-simulator] received signal {signum}; stopping event production")
        stop_event.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    producer = build_producer()
    meters = [
        (f"MTR-{i:04d}", random.choice(REGIONS), random.uniform(1.5, 6.0))
        for i in range(NUM_METERS)
    ]
    print(f"[meter-simulator] streaming {NUM_METERS} meters -> topic '{TOPIC}'")
    try:
        while not stop_event.is_set():
            for meter_id, region, baseline in meters:
                if stop_event.is_set():
                    break
                producer.send(TOPIC, key=meter_id, value=make_reading(meter_id, region, baseline))
            producer.flush()
            stop_event.wait(EMIT_INTERVAL_SECONDS)
    finally:
        producer.close(timeout=10)
        print("[meter-simulator] shutdown complete")


if __name__ == "__main__":
    main()
