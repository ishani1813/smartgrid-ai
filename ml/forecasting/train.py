"""
Train an LSTM electricity-demand forecasting model from real hourly readings
or a deterministic synthetic history for local demonstrations.

Usage:
    python train.py --region central --epochs 15
    python train.py --region central --input-csv /path/to/hourly.csv
"""
import argparse
import json
import os
import uuid

import numpy as np
import pandas as pd

ARTIFACT_DIR = os.environ.get(
    "MODEL_ARTIFACTS_DIR",
    os.path.join(os.path.dirname(__file__), "artifacts"),
)
LOOKBACK_HOURS = 168
HORIZON_HOURS = 24


def generate_synthetic_history(hours: int = 24 * 90, seed: int = 7) -> pd.DataFrame:
    """Synthetic stand-in for real historical smart-meter aggregates."""
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range(
        end=pd.Timestamp("2025-01-01 00:00:00", tz="UTC"),
        periods=hours,
        freq="h",
    )
    hour_of_day = timestamps.hour.values
    day_of_week = timestamps.dayofweek.values
    morning = np.exp(-((hour_of_day - 8) ** 2) / (2 * 2.5 ** 2))
    evening = np.exp(-((hour_of_day - 19) ** 2) / (2 * 3.0 ** 2))
    daily_shape = 0.3 + 0.9 * morning + 1.2 * evening
    weekend_factor = np.where(day_of_week >= 5, 0.85, 1.0)
    seasonal_drift = 1.0 + 0.15 * np.sin(np.linspace(0, 3 * np.pi, hours))
    noise = rng.normal(0, 0.05, hours)
    load = 120.0 * daily_shape * weekend_factor * seasonal_drift * (1 + noise)
    return pd.DataFrame({"ts": timestamps, "load_mw": load})


def make_windows(series: np.ndarray, lookback: int, horizon: int):
    X, y = [], []
    for start in range(len(series) - lookback - horizon + 1):
        X.append(series[start:start + lookback])
        y.append(series[start + lookback:start + lookback + horizon])
    return np.asarray(X), np.asarray(y)


def build_model(lookback: int, horizon: int):
    import tensorflow as tf
    from tensorflow.keras import layers, models

    model = models.Sequential([
        layers.Input(shape=(lookback, 1)),
        layers.LSTM(64, return_sequences=True),
        layers.LSTM(32),
        layers.Dense(64, activation="relu"),
        layers.Dense(horizon),
    ])
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss="mse", metrics=["mae"])
    return model


def publish_model_artifacts(model, metadata: dict, artifact_dir: str, region: str) -> tuple[str, str]:
    """Atomically publish a complete model/metadata pair for serving workers.

    The model is replaced first and metadata last. The serving process treats
    metadata newer than the model as the publication-complete marker.
    """
    import tempfile

    os.makedirs(artifact_dir, exist_ok=True)
    model_path = os.path.join(artifact_dir, f"forecaster_{region}.keras")
    meta_path = os.path.join(artifact_dir, f"forecaster_{region}.meta.json")

    model_fd, temporary_model_path = tempfile.mkstemp(
        prefix=f".forecaster_{region}.", suffix=".keras", dir=artifact_dir
    )
    os.close(model_fd)
    os.unlink(temporary_model_path)
    temporary_meta_path = None

    try:
        model.save(temporary_model_path)
        os.replace(temporary_model_path, model_path)

        meta_fd, temporary_meta_path = tempfile.mkstemp(
            prefix=f".forecaster_{region}.", suffix=".meta.json", dir=artifact_dir
        )
        with os.fdopen(meta_fd, "w", encoding="utf-8") as meta_file:
            json.dump(metadata, meta_file, indent=2)
            meta_file.flush()
            os.fsync(meta_file.fileno())
        os.replace(temporary_meta_path, meta_path)
        temporary_meta_path = None
    finally:
        for path in (temporary_model_path, temporary_meta_path):
            if path and os.path.exists(path):
                os.unlink(path)

    # Optional S3 distribution: upload immutable versioned objects first, then
    # update latest.json as the publication pointer. boto3 uses the default
    # AWS credential provider chain (for example, the MWAA execution role).
    bucket = os.environ.get("MODEL_ARTIFACTS_S3_BUCKET")
    if bucket:
        import boto3

        prefix = os.environ.get("MODEL_ARTIFACTS_S3_PREFIX", "smartgrid/model-artifacts").strip("/")
        version = uuid.uuid4().hex
        model_key = f"{prefix}/{region}/{version}/forecaster_{region}.keras"
        metadata_key = f"{prefix}/{region}/{version}/forecaster_{region}.meta.json"
        s3 = boto3.client("s3")
        s3.upload_file(model_path, bucket, model_key)
        s3.upload_file(meta_path, bucket, metadata_key)
        manifest = {
            "region": region,
            "version": version,
            "model_key": model_key,
            "metadata_key": metadata_key,
        }
        s3.put_object(
            Bucket=bucket,
            Key=f"{prefix}/{region}/latest.json",
            Body=json.dumps(manifest).encode("utf-8"),
            ContentType="application/json",
        )
        print(f"[train] published S3 model version {version} for region={region}")

    return model_path, meta_path


def load_history(input_csv: str | None, region: str) -> pd.DataFrame:
    if not input_csv:
        print(f"[train] using deterministic synthetic history for region='{region}'")
        return generate_synthetic_history()

    df = pd.read_csv(input_csv)
    required = {"ts", "load_mw"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Input CSV is missing required columns: {sorted(missing)}")
    df["ts"] = pd.to_datetime(df["ts"], utc=True, errors="coerce")
    df["load_mw"] = pd.to_numeric(df["load_mw"], errors="coerce")
    df = df.dropna(subset=["ts", "load_mw"]).sort_values("ts")
    df = df[df["load_mw"] >= 0].drop_duplicates(subset=["ts"], keep="last")
    if df.empty:
        raise ValueError(f"No valid hourly readings supplied for region '{region}'.")
    return df[["ts", "load_mw"]]


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the demand forecasting LSTM")
    parser.add_argument("--region", default="central")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--input-csv", help="CSV containing timestamp column ts and hourly load_mw")
    args = parser.parse_args()

    if args.epochs < 1 or args.batch_size < 1:
        raise ValueError("epochs and batch-size must both be positive")

    df = load_history(args.input_csv, args.region)
    values = df["load_mw"].to_numpy(dtype="float32")
    minimum_history = LOOKBACK_HOURS + HORIZON_HOURS + 2
    if len(values) < minimum_history:
        raise ValueError(
            f"Region '{args.region}' has {len(values)} hourly observations; "
            f"at least {minimum_history} are required."
        )

    # Split raw time series before fitting preprocessing or creating windows.
    split = int(len(values) * 0.85)
    train_values = values[:split]
    data_min, data_max = float(train_values.min()), float(train_values.max())
    span = data_max - data_min
    if span <= 0:
        raise ValueError("Training history must contain more than one distinct load value.")

    scaled = (values - data_min) / span
    X_train, y_train = make_windows(scaled[:split], LOOKBACK_HOURS, HORIZON_HOURS)
    validation_series = scaled[split - LOOKBACK_HOURS:]
    X_val, y_val = make_windows(validation_series, LOOKBACK_HOURS, HORIZON_HOURS)
    if not len(X_train) or not len(X_val):
        raise ValueError("Not enough history to create train and validation windows.")
    X_train = X_train.reshape((*X_train.shape, 1))
    X_val = X_val.reshape((*X_val.shape, 1))
    print(f"[train] {len(X_train)} train windows, {len(X_val)} validation windows")

    os.makedirs(ARTIFACT_DIR, exist_ok=True)
    model = build_model(LOOKBACK_HOURS, HORIZON_HOURS)
    model.fit(
        X_train, y_train, validation_data=(X_val, y_val),
        epochs=args.epochs, batch_size=args.batch_size, verbose=2,
    )

    metadata = {
        "region": args.region,
        "lookback_hours": LOOKBACK_HOURS,
        "horizon_hours": HORIZON_HOURS,
        "data_min": data_min,
        "data_max": data_max,
        "training_samples": len(X_train),
        "validation_samples": len(X_val),
        "history_start": df["ts"].min().isoformat(),
        "history_end": df["ts"].max().isoformat(),
        "source": "database" if args.input_csv else "synthetic",
    }
    model_path, meta_path = publish_model_artifacts(
        model, metadata, ARTIFACT_DIR, args.region
    )
    print(f"[train] atomically published model -> {model_path}")
    print(f"[train] atomically published metadata -> {meta_path}")


if __name__ == "__main__":
    main()
