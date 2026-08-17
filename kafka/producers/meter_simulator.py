"""
Smart meter event simulator.

Publishes synthetic, realistic electricity-consumption readings for a fleet
of meters to the `smart-meter-readings` Kafka topic. Consumption follows a
daily seasonal curve (low overnight, peaks in morning + evening) plus noise,
and occasionally injects a demand spike to exercise downstream anomaly
detection.

In production this process is replaced by real AMI (Advanced Metering
Infrastructure) telemetry, an MQTT bridge, or a utility's meter data
management (MDM) system feed. The topic contract stays the same, so nothing
downstream needs to change.
"""
import json
import math
import os
import random
import time
from datetime import datetime, timezone

from kafka import KafkaProducer

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
NUM_METERS = int(os.getenv("NUM_METERS", "25"))
EMIT_INTERVAL_SECONDS = float(os.getenv("EMIT_INTERVAL_SECONDS", "1"))
TOPIC = "smart-meter-readings"
REGIONS = ["north", "south", "east", "west", "central"]

ANOMALY_PROBABILITY = 0.003  # ~0.3% of readings simulate a fault/spike


def build_producer(retries: int = 30, delay: float = 2.0) -> KafkaProducer:
    """Kafka may still be starting up when this container boots, so retry."""
    for attempt in range(retries):
        try:
            return KafkaProducer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda k: k.encode("utf-8"),
                linger_ms=50,
            )
        except Exception as exc:  # noqa: BLE001 - broker not ready yet
            print(f"[meter-simulator] Kafka not ready ({exc}); retry {attempt + 1}/{retries}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Kafka after retries")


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
        consumption *= random.uniform(3, 6)  # simulated spike / fault

    consumption = max(0.0, round(consumption, 3))
    voltage = round(random.gauss(230, 2.5), 2)

    return {
        "meter_id": meter_id,
        "region": region,
        "ts": now.isoformat(),
        "consumption_kwh": consumption,
        "voltage": voltage,
    }


def main() -> None:
    producer = build_producer()
    meters = [
        (f"MTR-{i:04d}", random.choice(REGIONS), random.uniform(1.5, 6.0))
        for i in range(NUM_METERS)
    ]
    print(f"[meter-simulator] streaming {NUM_METERS} meters -> topic '{TOPIC}'")

    while True:
        for meter_id, region, baseline in meters:
            reading = make_reading(meter_id, region, baseline)
            producer.send(TOPIC, key=meter_id, value=reading)
        producer.flush()
        time.sleep(EMIT_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
