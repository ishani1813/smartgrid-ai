"""
Loads the LSTM model produced by ml/forecasting/train.py and serves
next-24-hour demand forecasts.

Falls back to a naive seasonal-baseline forecast (same hour, previous day's
average) if no trained model artifact is present yet -- so the API is always
usable, even before the first training run has happened, and demos degrade
gracefully instead of throwing 500s.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import numpy as np

from app.config import settings

LOOKBACK_HOURS = 168
HORIZON_HOURS = 24


class Forecaster:
    def __init__(self, region: str):
        self.region = region
        self.model = None
        self.meta = None
        self._try_load()

    def _try_load(self) -> None:
        model_path = os.path.join(settings.model_artifacts_dir, f"forecaster_{self.region}.keras")
        meta_path = os.path.join(settings.model_artifacts_dir, f"forecaster_{self.region}.meta.json")

        if not (os.path.exists(model_path) and os.path.exists(meta_path)):
            return

        try:
            import tensorflow as tf
            self.model = tf.keras.models.load_model(model_path)
            with open(meta_path) as f:
                self.meta = json.load(f)
        except Exception as exc:  # noqa: BLE001
            print(f"[forecaster] failed to load model for {self.region}: {exc}")
            self.model = None

    @property
    def is_trained(self) -> bool:
        return self.model is not None and self.meta is not None

    def predict(self, recent_load_mw: list[float]) -> tuple[list[float], str]:
        """
        recent_load_mw: last LOOKBACK_HOURS hourly aggregate loads (MW),
        oldest first. Returns (predicted_mw for next HORIZON_HOURS, status).
        """
        if self.is_trained and len(recent_load_mw) >= LOOKBACK_HOURS:
            window = np.array(recent_load_mw[-LOOKBACK_HOURS:], dtype="float32")
            data_min, data_max = self.meta["data_min"], self.meta["data_max"]
            span = max(data_max - data_min, 1e-6)
            scaled = (window - data_min) / span
            x = scaled.reshape(1, LOOKBACK_HOURS, 1)
            pred_scaled = self.model.predict(x, verbose=0)[0]
            pred = pred_scaled * span + data_min
            return [float(v) for v in pred], "trained"

        return self._naive_forecast(recent_load_mw), "fallback"

    @staticmethod
    def _naive_forecast(recent_load_mw: list[float]) -> list[float]:
        """Seasonal-naive fallback: repeat the mean of the last 24h with a
        gentle daily double-peak shape, scaled to the recent average."""
        if recent_load_mw:
            avg = float(np.mean(recent_load_mw[-24:])) if len(recent_load_mw) >= 24 else float(np.mean(recent_load_mw))
        else:
            avg = 100.0

        hours = np.arange(HORIZON_HOURS)
        morning = np.exp(-((hours - 8) ** 2) / (2 * 2.5 ** 2))
        evening = np.exp(-((hours - 19) ** 2) / (2 * 3.0 ** 2))
        shape = 0.3 + 0.9 * morning + 1.2 * evening
        shape = shape / shape.mean()
        return [float(avg * s) for s in shape]


@lru_cache(maxsize=8)
def get_forecaster(region: str) -> Forecaster:
    return Forecaster(region)


def build_forecast_points(predicted_mw: list[float]) -> list[dict]:
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    points = []
    for i, val in enumerate(predicted_mw, start=1):
        points.append({
            "forecast_ts": now + timedelta(hours=i),
            "predicted_mw": round(val, 2),
        })
    return points
