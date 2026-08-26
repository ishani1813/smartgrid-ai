"""
Demo-mode data generator.

The real pipeline (kafka/producers/meter_simulator.py -> Kafka ->
kafka/consumers/db_writer.py -> Postgres) needs Kafka + Zookeeper running
continuously, which no free hosting tier supports well: free web services
sleep when idle, and a sleeping consumer means a stalled stream. For a
hosted demo, this module reproduces the exact same load-curve simulation
and rolling z-score alerting as the real pipeline, but as a background
thread inside the FastAPI process that writes straight to Postgres --
same math, same thresholds, no message broker.

This is intentionally the ONLY thing this repo fakes for the hosted demo.
Everything else (the LSTM forecaster, the IsolationForest detector, the
FastAPI routes, the copilot) is the same code whether you run this via
`docker compose up` locally or as the deployed demo.

Only runs when DEMO_MODE=true (see app/config.py). Local docker-compose
does not set this, so local dev is unaffected and still exercises the
real Kafka path.
"""
from __future__ import annotations

import math
import random
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from app.database import get_connection

REGIONS = ["north", "south", "east", "west", "central"]
NUM_METERS = 25
TICK_SECONDS = 3.0

ROLLING_WINDOW = 50
MIN_SAMPLES_FOR_SCORING = 15
Z_SCORE_THRESHOLD = 3.0
ANOMALY_PROBABILITY = 0.01  # higher than the real simulator's 0.003 so a
# demo visitor sees an alert within a minute or two instead of waiting
# ~50 minutes for the same odds as the local/full-fidelity simulator.


def _base_load_kwh(hour_float: float, meter_baseline: float) -> float:
    """Same two-peak daily curve as kafka/producers/meter_simulator.py."""
    morning = math.exp(-((hour_float - 8) ** 2) / (2 * 2.5 ** 2))
    evening = math.exp(-((hour_float - 19) ** 2) / (2 * 3.0 ** 2))
    shape = 0.3 + 0.9 * morning + 1.2 * evening
    return meter_baseline * shape


def _zscore(value: float, history: deque) -> float:
    """Same rolling z-score as kafka/consumers/db_writer.py."""
    if len(history) < MIN_SAMPLES_FOR_SCORING:
        return 0.0
    mean = sum(history) / len(history)
    variance = sum((x - mean) ** 2 for x in history) / len(history)
    std = variance ** 0.5
    if std == 0:
        return 0.0
    return (value - mean) / std


def _run_loop() -> None:
    rng = random.Random(7)
    meters = [
        (f"MTR-{i:04d}", rng.choice(REGIONS), rng.uniform(1.5, 6.0))
        for i in range(NUM_METERS)
    ]
    history_by_meter: dict[str, deque] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))

    print(f"[demo-seed] starting -- simulating {NUM_METERS} meters, no Kafka required")

    while True:
        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    now = datetime.now(timezone.utc)
                    hour_float = now.hour + now.minute / 60

                    for meter_id, region, baseline in meters:
                        consumption = _base_load_kwh(hour_float, baseline)
                        consumption += rng.gauss(0, baseline * 0.08)
                        if rng.random() < ANOMALY_PROBABILITY:
                            consumption *= rng.uniform(3, 6)
                        consumption = max(0.0, round(consumption, 3))
                        voltage = round(rng.gauss(230, 2.5), 2)

                        history = history_by_meter[meter_id]
                        z = _zscore(consumption, history)
                        is_anomaly = abs(z) >= Z_SCORE_THRESHOLD
                        history.append(consumption)

                        cur.execute(
                            """
                            INSERT INTO meter_readings
                                (meter_id, region, ts, consumption_kwh, voltage, is_anomaly)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (meter_id, region, now, consumption, voltage, is_anomaly),
                        )

                        if is_anomaly:
                            severity = "critical" if abs(z) >= 5 else "warning"
                            cur.execute(
                                """
                                INSERT INTO alerts
                                    (meter_id, region, ts, consumption_kwh, z_score, severity, message)
                                VALUES (%s, %s, %s, %s, %s, %s, %s)
                                """,
                                (
                                    meter_id, region, now, consumption, z, severity,
                                    f"{meter_id} in {region} reading {consumption:.2f} kWh "
                                    f"is {abs(z):.1f} std devs from its rolling baseline",
                                ),
                            )
                            print(f"[demo-seed] ALERT {severity.upper()} meter={meter_id} z={z:.2f}")
        except Exception as exc:  # noqa: BLE001 -- keep the loop alive across transient DB hiccups
            print(f"[demo-seed] tick failed, will retry: {exc}")

        time.sleep(TICK_SECONDS)


def start_demo_seed() -> None:
    thread = threading.Thread(target=_run_loop, name="demo-seed", daemon=True)
    thread.start()
