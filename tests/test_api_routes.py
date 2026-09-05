"""
API-level integration tests for the FastAPI routes in app/routers/.

Before this file, the test suite only covered the ML logic directly
(test_anomaly_detector.py, test_forecaster.py) -- none of the actual HTTP
routes (readings, alerts, forecast, copilot) had any coverage. These tests
run against a real Postgres database (same schema as
infrastructure/docker/postgres/init.sql), seeding real rows and hitting the
routes through FastAPI's TestClient, rather than mocking the DB layer.

Requires: a Postgres instance reachable at DATABASE_URL (see
infrastructure/docker/postgres/init.sql for the schema) with GEMINI_API_KEY
unset, so the copilot "not configured" path is exercised deterministically.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database import get_connection
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_tables():
    """Truncate before each test so tests don't see each other's rows."""
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("TRUNCATE meter_readings, alerts, forecasts RESTART IDENTITY")
    yield


def _insert_reading(meter_id, region, ts, kwh, voltage=230.0, is_anomaly=False):
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO meter_readings (meter_id, region, ts, consumption_kwh, voltage, is_anomaly)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (meter_id, region, ts, kwh, voltage, is_anomaly),
        )


def _insert_alert(meter_id, region, ts, kwh, z_score, severity, message):
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO alerts (meter_id, region, ts, consumption_kwh, z_score, severity, message)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (meter_id, region, ts, kwh, z_score, severity, message),
        )


def test_health():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_live_readings_returns_seeded_rows():
    now = datetime.now(timezone.utc)
    _insert_reading("M-001", "north", now, 12.5)
    _insert_reading("M-002", "south", now, 8.3)

    resp = client.get("/api/readings/live")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    meter_ids = {r["meter_id"] for r in body}
    assert meter_ids == {"M-001", "M-002"}


def test_live_readings_filters_by_region():
    now = datetime.now(timezone.utc)
    _insert_reading("M-001", "north", now, 12.5)
    _insert_reading("M-002", "south", now, 8.3)

    resp = client.get("/api/readings/live", params={"region": "north"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["region"] == "north"


def test_readings_summary_aggregates_latest_per_meter():
    now = datetime.now(timezone.utc)
    # Two readings for the same meter -- summary should use only the latest.
    _insert_reading("M-001", "north", now - timedelta(minutes=5), 10.0)
    _insert_reading("M-001", "north", now, 15.0)
    _insert_reading("M-002", "north", now, 5.0)

    resp = client.get("/api/readings/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["region"] == "north"
    # 15.0 (latest M-001) + 5.0 (M-002) = 20.0, not 10.0 + 15.0 + 5.0
    assert body[0]["total_kwh"] == 20.0


def test_timeseries_groups_by_minute():
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    _insert_reading("M-001", "north", now, 10.0)
    _insert_reading("M-002", "north", now, 5.0)

    resp = client.get("/api/readings/timeseries", params={"minutes": 60})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["total_kwh"] == 15.0


def test_alerts_list_and_severity_filter():
    now = datetime.now(timezone.utc)
    _insert_alert("M-001", "north", now, 40.0, 4.2, "high", "Spike detected")
    _insert_alert("M-002", "south", now, 35.0, 3.1, "medium", "Elevated reading")

    all_resp = client.get("/api/alerts")
    assert all_resp.status_code == 200
    assert len(all_resp.json()) == 2

    filtered_resp = client.get("/api/alerts", params={"severity": "high"})
    assert filtered_resp.status_code == 200
    assert len(filtered_resp.json()) == 1
    assert filtered_resp.json()[0]["severity"] == "high"


def test_forecast_uses_fallback_when_no_trained_model():
    """No model artifact exists in this test environment, so this exercises
    the naive-baseline fallback path -- and confirms it degrades gracefully
    rather than erroring when there's no history yet either."""
    resp = client.get("/api/forecast", params={"region": "central"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_status"] == "fallback"
    assert body["region"] == "central"
    assert len(body["points"]) > 0


def test_forecast_with_seeded_history():
    now = datetime.now(timezone.utc)
    for h in range(24):
        _insert_reading("M-001", "central", now - timedelta(hours=h), 100.0)

    resp = client.get("/api/forecast", params={"region": "central"})
    assert resp.status_code == 200
    assert resp.json()["model_status"] == "fallback"  # still no trained artifact


def test_copilot_returns_503_when_no_api_key_configured():
    """GEMINI_API_KEY must be unset in the test environment for this to be
    deterministic -- confirms the app fails helpfully, not with a raw
    exception, when the LLM isn't configured."""
    resp = client.post("/api/copilot/chat", json={"question": "What's the load in the north region?"})
    assert resp.status_code == 503
    assert "GEMINI_API_KEY" in resp.json()["detail"]
    assert "/api/readings/summary" in resp.json()["detail"]  # points to raw data as a fallback
