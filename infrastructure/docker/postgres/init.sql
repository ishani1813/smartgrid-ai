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
