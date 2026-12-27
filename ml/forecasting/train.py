"""
Train an LSTM electricity-demand forecasting model.

Pipeline:
  1. Build (or load) hourly aggregate consumption history for a region.
  2. Scale it and window it into (168-hour lookback -> 24-hour horizon) samples,
     i.e. "given the last 7 days, predict the next 24 hours."
  3. Train a small stacked-LSTM regressor.
  4. Save the model + scaler to ml/forecasting/artifacts/ so the FastAPI
     backend (backend/app/ml/forecaster.py) can load it at request time.

In production this script is what Airflow's `retrain_forecasting_model` task
(see airflow/dags/retrain_pipeline_dag.py) runs on a schedule against real
aggregated consumption pulled from the S3 data lake / Postgres, instead of
the synthetic generator below.

Usage:
    python train.py --region central --epochs 15
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

ARTIFACT_DIR = os.path.join(os.path.dirname(__file__), "artifacts")
LOOKBACK_HOURS = 168   # 7 days of history
HORIZON_HOURS = 24     # forecast next 24 hours


def generate_synthetic_history(hours: int = 24 * 90, seed: int = 7) -> pd.DataFrame:
    """
    Synthetic stand-in for real historical smart-meter aggregates.
    Encodes: daily double-peak shape, weekday/weekend effect, slow seasonal
    drift, and gaussian noise -- enough structure for an LSTM to learn a
    non-trivial, demonstrable pattern.
    """
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range(end=pd.Timestamp("2025-01-01 00:00:00", tz="UTC"), periods=hours, freq="h")

    hour_of_day = timestamps.hour.values
    day_of_week = timestamps.dayofweek.values

    morning = np.exp(-((hour_of_day - 8) ** 2) / (2 * 2.5 ** 2))
    evening = np.exp(-((hour_of_day - 19) ** 2) / (2 * 3.0 ** 2))
    daily_shape = 0.3 + 0.9 * morning + 1.2 * evening

    weekend_factor = np.where(day_of_week >= 5, 0.85, 1.0)
    seasonal_drift = 1.0 + 0.15 * np.sin(np.linspace(0, 3 * np.pi, hours))
    noise = rng.normal(0, 0.05, hours)

    base_mw = 120.0  # base regional load in MW
    load = base_mw * daily_shape * weekend_factor * seasonal_drift * (1 + noise)

    return pd.DataFrame({"ts": timestamps, "load_mw": load})


def make_windows(series: np.ndarray, lookback: int, horizon: int):
    X, y = [], []
    for start in range(len(series) - lookback - horizon + 1):
        X.append(series[start:start + lookback])
        y.append(series[start + lookback:start + lookback + horizon])
    return np.array(X), np.array(y)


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the demand forecasting LSTM")
    parser.add_argument("--region", default="central")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()

    os.makedirs(ARTIFACT_DIR, exist_ok=True)

    print(f"[train] generating synthetic history for region='{args.region}'")
    df = generate_synthetic_history()
    values = df["load_mw"].values.astype("float32")

    # Split the raw time series before fitting the scaler or creating windows.
    # This prevents future validation values from influencing training
    # preprocessing and ensures no training target crosses the temporal cutoff.
    split = int(len(values) * 0.85)
    train_values = values[:split]
    data_min, data_max = float(train_values.min()), float(train_values.max())
    span = data_max - data_min
    if span <= 0:
        raise ValueError("Training history must contain more than one distinct load value.")

    scaled = (values - data_min) / span
    X_train, y_train = make_windows(
        scaled[:split], LOOKBACK_HOURS, HORIZON_HOURS
    )
    # Validation inputs may use the immediately preceding training history,
    # but every validation target begins at or after the cutoff.
    validation_series = scaled[split - LOOKBACK_HOURS:]
    X_val, y_val = make_windows(
        validation_series, LOOKBACK_HOURS, HORIZON_HOURS
    )
    X_train = X_train.reshape((*X_train.shape, 1))
    X_val = X_val.reshape((*X_val.shape, 1))
    if not len(X_train) or not len(X_val):
        raise ValueError("Not enough history to create train and validation windows.")
    print(f"[train] {len(X_train)} train windows, {len(X_val)} val windows")

    model = build_model(LOOKBACK_HOURS, HORIZON_HOURS)
    model.fit(
        X_train, y_train,
        validation_data=(X_val, y_val),
        epochs=args.epochs,
        batch_size=args.batch_size,
        verbose=2,
    )

    model_path = os.path.join(ARTIFACT_DIR, f"forecaster_{args.region}.keras")
    model.save(model_path)

    meta = {
        "region": args.region,
        "lookback_hours": LOOKBACK_HOURS,
        "horizon_hours": HORIZON_HOURS,
        "data_min": data_min,
        "data_max": data_max,
    }
    meta_path = os.path.join(ARTIFACT_DIR, f"forecaster_{args.region}.meta.json")
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"[train] saved model  -> {model_path}")
    print(f"[train] saved meta   -> {meta_path}")


if __name__ == "__main__":
    main()
