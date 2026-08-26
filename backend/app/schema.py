"""
Idempotent schema bootstrap.

Local docker-compose mounts infrastructure/docker/postgres/init.sql into
Postgres's docker-entrypoint-initdb.d/, so the schema is created before the
backend ever connects. A hosted Postgres (Render, etc.) has no equivalent
mount point, so the backend creates its own schema on startup if it's
missing. Every statement is IF NOT EXISTS, so this is a no-op against a
database that's already initialized -- safe to run on every boot, local or
hosted.

Kept as one literal copy of infrastructure/docker/postgres/init.sql rather
than a shared import so the two stay independently readable; if you change
one, change both.
"""
from app.database import get_connection

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meter_readings (
    id              BIGSERIAL PRIMARY KEY,
    meter_id        VARCHAR(32)      NOT NULL,
    region          VARCHAR(32)      NOT NULL,
    ts              TIMESTAMPTZ      NOT NULL,
    consumption_kwh DOUBLE PRECISION NOT NULL,
    voltage         DOUBLE PRECISION NOT NULL,
    is_anomaly      BOOLEAN          NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_meter_readings_ts ON meter_readings (ts DESC);
CREATE INDEX IF NOT EXISTS idx_meter_readings_meter_id ON meter_readings (meter_id);

CREATE TABLE IF NOT EXISTS alerts (
    id              BIGSERIAL PRIMARY KEY,
    meter_id        VARCHAR(32)      NOT NULL,
    region          VARCHAR(32)      NOT NULL,
    ts              TIMESTAMPTZ      NOT NULL,
    consumption_kwh DOUBLE PRECISION NOT NULL,
    z_score         DOUBLE PRECISION NOT NULL,
    severity        VARCHAR(16)      NOT NULL,
    message         TEXT             NOT NULL,
    created_at      TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts (ts DESC);

CREATE TABLE IF NOT EXISTS forecasts (
    id              BIGSERIAL PRIMARY KEY,
    region          VARCHAR(32)      NOT NULL,
    generated_at    TIMESTAMPTZ      NOT NULL DEFAULT now(),
    horizon_hour    INT              NOT NULL,
    forecast_ts     TIMESTAMPTZ      NOT NULL,
    predicted_kwh   DOUBLE PRECISION NOT NULL
);
"""


def ensure_schema() -> None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
