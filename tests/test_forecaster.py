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
def test_forecaster_reloads_model_when_artifacts_change(tmp_path, monkeypatch):
    import json
    import sys
    import types

    model_path = tmp_path / "forecaster_central.keras"
    meta_path = tmp_path / "forecaster_central.meta.json"
    model_path.write_bytes(b"model-v1")
    meta_path.write_text(json.dumps({
        "region": "central", "data_min": 0.0, "data_max": 200.0
    }))
    monkeypatch.setenv("MODEL_ARTIFACTS_DIR", str(tmp_path))

    class FakeModel:
        def predict(self, values, verbose=0):
            return np.ones((1, HORIZON_HOURS), dtype="float32") * 0.5

    loaded = []
    fake_tf = types.SimpleNamespace(
        keras=types.SimpleNamespace(
            models=types.SimpleNamespace(
                load_model=lambda path: loaded.append(path) or FakeModel()
            )
        )
    )
    monkeypatch.setitem(sys.modules, "tensorflow", fake_tf)

    from app.config import Settings
    import app.ml.forecaster as forecaster_module
    forecaster_module.settings = Settings()

    forecaster = Forecaster("central")
    assert forecaster.is_trained
    assert len(loaded) == 1

    # A later model + metadata pair represents a new successful training run.
    model_path.write_bytes(b"model-v2")
    meta_path.write_text(json.dumps({
        "region": "central", "data_min": 10.0, "data_max": 210.0
    }))
    import os
    os.utime(model_path, ns=(model_path.stat().st_atime_ns, model_path.stat().st_mtime_ns + 2_000_000))
    os.utime(meta_path, ns=(meta_path.stat().st_atime_ns, model_path.stat().st_mtime_ns + 4_000_000))

    predictions, status = forecaster.predict([100.0] * 168)
    assert status == "trained"
    assert len(predictions) == HORIZON_HOURS
    assert len(loaded) == 2



def test_forecaster_syncs_committed_s3_artifact_pair(tmp_path, monkeypatch):
    import io
    import json
    import sys
    import types

    monkeypatch.setenv("MODEL_ARTIFACTS_DIR", str(tmp_path))
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_BUCKET", "smartgrid-test")
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_PREFIX", "models")
    manifest = {
        "region": "central",
        "version": "v2",
        "model_key": "models/central/v2/model.keras",
        "metadata_key": "models/central/v2/model.meta.json",
    }
    downloads = {
        manifest["model_key"]: b"model-v2",
        manifest["metadata_key"]: json.dumps({
            "region": "central", "data_min": 0.0, "data_max": 200.0
        }).encode(),
    }

    class FakeS3:
        def get_object(self, **kwargs):
            return {"Body": io.BytesIO(json.dumps(manifest).encode())}

        def download_file(self, bucket, key, destination):
            with open(destination, "wb") as output:
                output.write(downloads[key])

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda name: FakeS3()))
    from app.config import Settings
    import app.ml.forecaster as forecaster_module
    forecaster_module.settings = Settings()

    forecaster = Forecaster("central")
    assert (tmp_path / "forecaster_central.keras").read_bytes() == b"model-v2"
    metadata = json.loads((tmp_path / "forecaster_central.meta.json").read_text())
    assert metadata["region"] == "central"
    assert forecaster._s3_version == "v2"


def test_forecaster_keeps_existing_artifacts_when_s3_pair_download_fails(tmp_path, monkeypatch):
    import io
    import json
    import sys
    import types

    model_path = tmp_path / "forecaster_central.keras"
    meta_path = tmp_path / "forecaster_central.meta.json"
    model_path.write_bytes(b"known-good")
    meta_path.write_text(json.dumps({"region": "central"}))
    monkeypatch.setenv("MODEL_ARTIFACTS_DIR", str(tmp_path))
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_BUCKET", "smartgrid-test")

    class FakeS3:
        def get_object(self, **kwargs):
            manifest = {
                "region": "central", "version": "v3",
                "model_key": "model.keras", "metadata_key": "metadata.json",
            }
            return {"Body": io.BytesIO(json.dumps(manifest).encode())}

        def download_file(self, bucket, key, destination):
            if key == "metadata.json":
                raise RuntimeError("simulated metadata download failure")
            with open(destination, "wb") as output:
                output.write(b"uncommitted-new-model")

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda name: FakeS3()))
    from app.config import Settings
    import app.ml.forecaster as forecaster_module
    forecaster_module.settings = Settings()

    forecaster = Forecaster("central")
    assert model_path.read_bytes() == b"known-good"
    assert meta_path.read_text() == json.dumps({"region": "central"})
    assert forecaster._s3_version is None
