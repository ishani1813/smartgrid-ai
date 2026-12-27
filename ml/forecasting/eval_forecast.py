"""
Evaluate the trained LSTM forecaster against a naive seasonal baseline on
held-out validation windows, and print the numbers quoted in the README's
Results section.

Run after training (from ml/forecasting/):
    python train.py --region central --epochs 15
    python eval_forecast.py --region central
"""
import argparse
import json
import os

import numpy as np
import tensorflow as tf

from train import generate_synthetic_history, make_windows, LOOKBACK_HOURS, HORIZON_HOURS

ARTIFACT_DIR = os.path.join(os.path.dirname(__file__), "artifacts")


def naive_forecast(recent_24_mw: np.ndarray) -> np.ndarray:
    """Same logic as backend/app/ml/forecaster.py's _naive_forecast, so the
    comparison is against what the API actually falls back to."""
    avg = float(np.mean(recent_24_mw))
    hours = np.arange(HORIZON_HOURS)
    morning = np.exp(-((hours - 8) ** 2) / (2 * 2.5 ** 2))
    evening = np.exp(-((hours - 19) ** 2) / (2 * 3.0 ** 2))
    shape = 0.3 + 0.9 * morning + 1.2 * evening
    shape = shape / shape.mean()
    return avg * shape


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", default="central")
    args = parser.parse_args()

    model_path = os.path.join(ARTIFACT_DIR, f"forecaster_{args.region}.keras")
    meta_path = os.path.join(ARTIFACT_DIR, f"forecaster_{args.region}.meta.json")
    if not (os.path.exists(model_path) and os.path.exists(meta_path)):
        raise SystemExit(
            f"No trained model for region='{args.region}'. Run train.py first."
        )

    meta = json.load(open(meta_path))
    data_min, data_max = meta["data_min"], meta["data_max"]
    span = data_max - data_min

    # Rebuild the deterministic synthetic series used during training.
    # The temporal cutoff is applied to raw values before window creation;
    # validation targets are strictly later than the training period.
    df = generate_synthetic_history()
    values = df["load_mw"].values.astype("float32")
    split = int(len(values) * 0.85)
    scaled = (values - data_min) / span
    validation_series = scaled[split - LOOKBACK_HOURS:]
    X_val, y_val = make_windows(
        validation_series, LOOKBACK_HOURS, HORIZON_HOURS
    )
    X_val = X_val.reshape((*X_val.shape, 1))

    model = tf.keras.models.load_model(model_path)
    pred_scaled = model.predict(X_val, verbose=0)

    pred_mw = pred_scaled * span + data_min
    true_mw = y_val * span + data_min

    mae_lstm = float(np.mean(np.abs(pred_mw - true_mw)))
    mape_lstm = float(np.mean(np.abs((pred_mw - true_mw) / true_mw)) * 100)
    rmse_lstm = float(np.sqrt(np.mean((pred_mw - true_mw) ** 2)))

    X_val_mw = X_val.reshape(X_val.shape[0], X_val.shape[1]) * span + data_min
    naive_preds = np.array([naive_forecast(row[-24:]) for row in X_val_mw])

    mae_naive = float(np.mean(np.abs(naive_preds - true_mw)))
    mape_naive = float(np.mean(np.abs((naive_preds - true_mw) / true_mw)) * 100)
    rmse_naive = float(np.sqrt(np.mean((naive_preds - true_mw) ** 2)))

    print(f"Held-out validation windows: {len(X_val)}")
    print(f"LSTM   -> MAE: {mae_lstm:.2f} MW | MAPE: {mape_lstm:.2f}% | RMSE: {rmse_lstm:.2f} MW")
    print(f"Naive  -> MAE: {mae_naive:.2f} MW | MAPE: {mape_naive:.2f}% | RMSE: {rmse_naive:.2f} MW")
    print(f"Improvement over naive baseline: {100 * (1 - mae_lstm / mae_naive):.1f}% lower MAE")


if __name__ == "__main__":
    main()
