import json
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ml", "forecasting"))

from train import publish_model_artifacts


class FakeModel:
    def save(self, path):
        with open(path, "wb") as output:
            output.write(b"trained-model")


class FakeS3:
    def __init__(self, fail_key=None):
        self.calls = []
        self.fail_key = fail_key

    def upload_file(self, filename, bucket, key):
        self.calls.append(("upload", key))
        if key == self.fail_key:
            raise RuntimeError("simulated S3 upload failure")

    def put_object(self, **kwargs):
        self.calls.append(("manifest", kwargs["Key"]))
        self.manifest = json.loads(kwargs["Body"].decode("utf-8"))


def test_s3_manifest_is_published_after_both_artifact_uploads(tmp_path, monkeypatch):
    fake_s3 = FakeS3()
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_BUCKET", "smartgrid-test")
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_PREFIX", "models")
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda name: fake_s3))

    model_path, metadata_path = publish_model_artifacts(
        FakeModel(), {"region": "central"}, str(tmp_path), "central"
    )

    assert os.path.exists(model_path)
    assert os.path.exists(metadata_path)
    assert [call[0] for call in fake_s3.calls] == ["upload", "upload", "manifest"]
    assert fake_s3.manifest["region"] == "central"
    assert fake_s3.manifest["model_key"].startswith("models/central/")
    assert fake_s3.manifest["metadata_key"].startswith("models/central/")
    assert fake_s3.manifest["version"] in fake_s3.manifest["model_key"]


def test_s3_manifest_is_not_updated_if_artifact_upload_fails(tmp_path, monkeypatch):
    fake_s3 = FakeS3(fail_key="models/central/fixed/forecaster_central.meta.json")
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_BUCKET", "smartgrid-test")
    monkeypatch.setenv("MODEL_ARTIFACTS_S3_PREFIX", "models")
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda name: fake_s3))

    # UUID is patched so the failing metadata key is deterministic.
    monkeypatch.setattr("train.uuid.uuid4", lambda: types.SimpleNamespace(hex="fixed"))
    import pytest
    with pytest.raises(RuntimeError, match="simulated S3 upload failure"):
        publish_model_artifacts(
            FakeModel(), {"region": "central"}, str(tmp_path), "central"
        )

    assert len(fake_s3.calls) == 2
    assert all(call[0] == "upload" for call in fake_s3.calls)
