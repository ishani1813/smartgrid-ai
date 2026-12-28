"""
Loads the LSTM model produced by ml/forecasting/train.py and serves
next-24-hour demand forecasts.

A forecaster checks artifact timestamps on each prediction, so long-running
API workers can pick up a newly published model from shared persistent storage
without requiring a pod restart. Missing or invalid artifacts retain the
last successfully loaded model, or use the seasonal fallback on first load.
"""
from __future__ import annotations

import json
import os
import tempfile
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
        self._artifact_signature = None
        self._s3_version = None
        self._sync_from_s3()
        self._try_load()

    def _sync_from_s3(self) -> None:
        """Download the latest published S3 artifact pair, if configured."""
        bucket = os.environ.get("MODEL_ARTIFACTS_S3_BUCKET")
        if not bucket:
            return
        prefix = os.environ.get("MODEL_ARTIFACTS_S3_PREFIX", "smartgrid/model-artifacts").strip("/")
        manifest_key = f"{prefix}/{self.region}/latest.json"
        try:
            import boto3

            s3 = boto3.client("s3")
            response = s3.get_object(Bucket=bucket, Key=manifest_key)
            manifest = json.loads(response["Body"].read().decode("utf-8"))
            version = manifest.get("version")
            if manifest.get("region") != self.region or not version:
                raise ValueError("S3 model manifest is invalid or belongs to another region")
            if version == self._s3_version:
                return
            model_key = manifest["model_key"]
            metadata_key = manifest["metadata_key"]
            os.makedirs(settings.model_artifacts_dir, exist_ok=True)
            model_fd, model_tmp = tempfile.mkstemp(
                prefix=f".{self.region}.", suffix=".keras", dir=settings.model_artifacts_dir
            )
            os.close(model_fd)
            meta_fd, meta_tmp = tempfile.mkstemp(
                prefix=f".{self.region}.", suffix=".meta.json", dir=settings.model_artifacts_dir
            )
            os.close(meta_fd)
            try:
                s3.download_file(bucket, model_key, model_tmp)
                s3.download_file(bucket, metadata_key, meta_tmp)
                # Publish metadata last, matching the local artifact protocol.
                os.replace(model_tmp, os.path.join(settings.model_artifacts_dir, f"forecaster_{self.region}.keras"))
                os.replace(meta_tmp, os.path.join(settings.model_artifacts_dir, f"forecaster_{self.region}.meta.json"))
                self._s3_version = version
            finally:
                for path in (model_tmp, meta_tmp):
                    if os.path.exists(path):
                        os.unlink(path)
        except Exception as exc:  # noqa: BLE001
            # Keep the last known-good local model when S3 is unavailable.
            print(f"[forecaster] S3 artifact sync failed for {self.region}: {exc}")

    def _try_load(self) -> None:
        self._sync_from_s3()
        model_path = os.path.join(settings.model_artifacts_dir, f"forecaster_{self.region}.keras")
        meta_path = os.path.join(settings.model_artifacts_dir, f"forecaster_{self.region}.meta.json")

        try:
            model_stat = os.stat(model_path)
            meta_stat = os.stat(meta_path)
        except FileNotFoundError:
            return

        # train.py publishes metadata last. Do not observe a model file before
        # its matching metadata has been atomically published.
        if meta_stat.st_mtime_ns < model_stat.st_mtime_ns:
            return

        signature = (
            model_stat.st_mtime_ns, model_stat.st_size,
            meta_stat.st_mtime_ns, meta_stat.st_size,
        )
        if signature == self._artifact_signature:
            return

        try:
            import tensorflow as tf
            model = tf.keras.models.load_model(model_path)
            with open(meta_path, encoding="utf-8") as f:
                metadata = json.load(f)
            if metadata.get("region") != self.region:
                raise ValueError("Model metadata region does not match requested region")
        except Exception as exc:  # noqa: BLE001
            # Keep serving the last known-good model if a new artifact is bad.
            print(f"[forecaster] failed to load model for {self.region}: {exc}")
            return

        self.model = model
        self.meta = metadata
        self._artifact_signature = signature

    @property
    def is_trained(self) -> bool:
        return self.model is not None and self.meta is not None

    def predict(self, recent_load_mw: list[float]) -> tuple[list[float], str]:
        """
        recent_load_mw: last LOOKBACK_HOURS hourly aggregate loads (MW),
        oldest first. Returns (predicted_mw for next HORIZON_HOURS, status).
        """
        self._try_load()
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
