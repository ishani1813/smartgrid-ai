import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ml" / "forecasting"))

from train import publish_model_artifacts


class FakeModel:
    def save(self, path):
        Path(path).write_bytes(b"complete-model-artifact")


def test_publish_model_artifacts_atomically_writes_model_and_metadata(tmp_path):
    metadata = {
        "region": "central",
        "data_min": 10.0,
        "data_max": 200.0,
    }

    model_path, meta_path = publish_model_artifacts(
        FakeModel(), metadata, str(tmp_path), "central"
    )

    assert Path(model_path).read_bytes() == b"complete-model-artifact"
    assert json.loads(Path(meta_path).read_text()) == metadata
    assert Path(meta_path).stat().st_mtime_ns >= Path(model_path).stat().st_mtime_ns
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "forecaster_central.keras",
        "forecaster_central.meta.json",
    ]


def test_publish_model_artifacts_replaces_previous_pair(tmp_path):
    model_path = tmp_path / "forecaster_east.keras"
    meta_path = tmp_path / "forecaster_east.meta.json"
    model_path.write_bytes(b"old-model")
    meta_path.write_text(json.dumps({"region": "east", "version": 1}))

    metadata = {"region": "east", "version": 2}
    publish_model_artifacts(FakeModel(), metadata, str(tmp_path), "east")

    assert model_path.read_bytes() == b"complete-model-artifact"
    assert json.loads(meta_path.read_text()) == metadata
    assert meta_path.stat().st_mtime_ns >= model_path.stat().st_mtime_ns
    assert len(list(tmp_path.iterdir())) == 2
