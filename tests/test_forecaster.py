import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import numpy as np
import pytest

from app.ml.forecaster import Forecaster, HORIZON_HOURS, build_forecast_points


def test_fallback_forecast_used_when_no_model_artifact(tmp_path, monkeypatch):
    # Point at an empty directory so no trained model can be found.
    monkeypatch.setenv("MODEL_ARTIFACTS_DIR", str(tmp_path))
    from app.config import Settings
    import app.ml.forecaster as forecaster_module
    forecaster_module.settings = Settings()

    f = Forecaster("nonexistent-region")
    assert f.is_trained is False

    preds, status = f.predict([100.0] * 24)
    assert status == "fallback"
    assert len(preds) == HORIZON_HOURS
    assert all(p >= 0 for p in preds)


def test_fallback_forecast_with_no_history_still_returns_values(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_ARTIFACTS_DIR", str(tmp_path))
    from app.config import Settings
    import app.ml.forecaster as forecaster_module
    forecaster_module.settings = Settings()

    f = Forecaster("no-history-region")
    preds, status = f.predict([])
    assert status == "fallback"
    assert len(preds) == HORIZON_HOURS


def test_build_forecast_points_shapes_output():
    points = build_forecast_points([10.0, 20.0, 30.0])
    assert len(points) == 3
    assert all("forecast_ts" in p and "predicted_mw" in p for p in points)
    # timestamps should be strictly increasing
    timestamps = [p["forecast_ts"] for p in points]
    assert timestamps == sorted(timestamps)
