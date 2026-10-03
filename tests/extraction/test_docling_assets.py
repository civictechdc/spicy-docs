"""Pinned Docling MLX artifact preparation without model downloads."""

import hashlib
import json

import pytest

from spicy_docs.extraction import DoclingVlmSettings


@pytest.fixture
def snapshot(monkeypatch, tmp_path):
    source = tmp_path / "snapshot"
    source.mkdir()
    (source / "config.json").write_text('{"model_type":"test"}\n')
    (source / "tokenizer_config.json").write_text('{"name":"test"}\n')
    (source / "processor_config.json").write_text(
        json.dumps(
            {
                "processor_class": "Qwen3VLProcessor",
                "image_processor": {
                    "image_processor_type": "Qwen3VLImageProcessor",
                    "patch_size": 16,
                },
            }
        )
        + "\n"
    )
    (source / "model.safetensors").write_bytes(b"tiny-model-weights")
    calls = []

    def fake_snapshot_download(**kwargs):
        calls.append(kwargs)
        return str(source)

    monkeypatch.setattr("huggingface_hub.snapshot_download", fake_snapshot_download)
    return source, calls


@pytest.mark.parametrize(
    "model,repo,revision",
    [
        ("ovisocr2", "mlx-community/OvisOCR2-8bit", "703d23a97d7e6474c7b53e991d6606362d10773f"),
        ("nuextract3", "numind/NuExtract3-mlx-4bits", "29c38269f94054282bf9ea97a20dfc6bb8bbefea"),
    ],
)
def test_prepare_assets_pins_revision_and_changes_only_prepared_copy(snapshot, tmp_path, model, repo, revision):
    source, calls = snapshot
    original = (source / "processor_config.json").read_bytes()
    settings = DoclingVlmSettings(model=model, artifacts_path=str(tmp_path / "artifacts"))
    identity = settings.prepare_artifacts(local_files_only=True)
    target = tmp_path / "artifacts" / repo.replace("/", "--")
    assert calls[0]["repo_id"] == repo and calls[0]["revision"] == revision
    assert calls[0]["local_files_only"] is True
    assert identity["repo_id"] == repo and identity["revision"] == revision
    assert identity["prepared_path"] == str(target)
    assert identity["files_sha256"]["model.safetensors"] == hashlib.sha256(b"tiny-model-weights").hexdigest()
    assert (target / "model.safetensors").is_symlink()
    prepared = json.loads((target / "processor_config.json").read_text())
    assert prepared["image_processor"]["image_processor_type"] == "Qwen2VLImageProcessor"
    assert prepared["image_processor"]["patch_size"] == 16
    assert (source / "processor_config.json").read_bytes() == original
    assert settings.prepare_artifacts(local_files_only=True)["files_sha256"] == identity["files_sha256"]


def test_prepare_assets_refuses_existing_mismatch_without_overwrite(snapshot, tmp_path):
    source, _ = snapshot
    settings = DoclingVlmSettings(model="ovisocr2", artifacts_path=str(tmp_path / "artifacts"))
    identity = settings.prepare_artifacts(local_files_only=True)
    target = tmp_path / "artifacts" / "mlx-community--OvisOCR2-8bit"
    (target / "processor_config.json").write_text("tampered")
    with pytest.raises(ValueError, match="differs from pinned snapshot"):
        settings.prepare_artifacts(local_files_only=True)
    assert (target / "processor_config.json").read_text() == "tampered"
    assert (source / "processor_config.json").exists()
    assert identity["files_sha256"]["processor_config.json"] != hashlib.sha256(b"tampered").hexdigest()


def test_prepare_assets_requires_explicit_path_and_exact_nested_processor(snapshot, tmp_path):
    with pytest.raises(ValueError, match="artifacts_path"):
        DoclingVlmSettings(model="nuextract3").prepare_artifacts(local_files_only=True)
    source, _ = snapshot
    (source / "processor_config.json").write_text('{"image_processor":{"image_processor_type":"unexpected"}}')
    settings = DoclingVlmSettings(model="nuextract3", artifacts_path=str(tmp_path / "artifacts"))
    with pytest.raises(ValueError, match="nested Qwen3VLImageProcessor"):
        settings.prepare_artifacts(local_files_only=True)
    assert not (tmp_path / "artifacts" / "numind--NuExtract3-mlx-4bits").exists()
