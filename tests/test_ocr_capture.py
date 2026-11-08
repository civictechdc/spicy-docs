"""Capture must preserve literal outcomes and paid-request recovery without claiming accuracy."""

import gzip
import io
import json
from types import SimpleNamespace

import pymupdf
import pytest

from spicy_docs.transport.credentials import CredentialRefusedError
from tools.analysis import ocr_capture as capture
from tools.analysis import ocr_remote as remote


@pytest.mark.parametrize("returncode,angle", [(0, 270), (1, 0)])
def test_osd_rotation_remains_a_suggestion_with_its_confidence(monkeypatch, returncode, angle):
    from PIL import Image

    pixels = Image.new("RGB", (3, 2), "white")
    pixels.putpixel((0, 0), (0, 0, 0))
    stream = io.BytesIO()
    pixels.save(stream, format="PNG")
    raster = capture.Raster(stream.getvalue(), 3, 2)
    stdout = b"Rotate: 270\nOrientation confidence: 1.51\nScript: Greek\nScript confidence: 0.12\n"
    monkeypatch.setattr(
        capture.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=returncode, stdout=stdout, stderr=b"")
    )
    image, evidence = capture._orient(
        raster, {"binary": {"path": "tesseract"}, "osd_data": {"path": "osd.traineddata"}}
    )
    assert evidence["clockwise_degrees"] == angle
    assert evidence["orientation_suggestion_available"] is (returncode == 0)
    assert evidence["orientation_resolved"] is False
    assert evidence["orientation_confidence"] == 1.51
    assert evidence["script"] == "Greek" and evidence["script_confidence"] == 0.12
    with Image.open(io.BytesIO(image.data)) as result:
        expected = pixels.transpose(Image.Transpose.ROTATE_90) if angle else pixels
        assert result.size == expected.size and result.tobytes() == expected.tobytes()


def setup(tmp_path, provider="openai"):
    original = tmp_path / "original.pdf"
    with pymupdf.open() as document:
        for label in ("First amount -1,234.50", "Second amount 0.00"):
            document.new_page(width=240, height=120).insert_text((12, 30), label)
        document.save(original)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "scope": "unreviewed capture",
                "sources": [{"id": "source", "original": remote.pin(original), "physical_pages": 2, "pages": [1, 2]}],
            }
        )
    )
    config = {
        "provider": provider,
        "model": "test-model",
        "mode": "single",
        "prompt": "Transcribe literally",
        "schema": None,
        "generation": {},
        "detail": "original",
        "service_tier": "flex",
    }
    output = tmp_path / "capture"
    capture.prepare(manifest, output, configuration=config, dpi=72, min_free_bytes=1)
    return original, output


class Client:
    def __init__(self, provider="openai", failure=None):
        self.provider, self.calls, self.failure = provider, [], failure
        self.last_metadata = {"status_code": 200}

    def generate(self, model, body):
        self.calls.append(body)
        if self.failure:
            raise self.failure
        text = "literal -1,234.50; blank remains blank"
        if self.provider == "gemini":
            return {"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": text}]}}]}
        return {
            "status": "completed",
            "service_tier": "flex",
            "output": [
                {
                    "type": "message",
                    "status": "completed",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": text}],
                }
            ],
        }


def test_cli_request_bound_refuses_before_submission_and_allows_explicit_recovery(tmp_path, monkeypatch):
    _, initial = setup(tmp_path)
    # The CLI keeps its default 8 GiB disk reserve; report ample space so the host's
    # free disk (low on CI runners after installing every extra) cannot decide this test.
    monkeypatch.setattr(capture.shutil, "disk_usage", lambda path: SimpleNamespace(free=2**63))
    configuration = tmp_path / "configuration.json"
    configuration.write_text(json.dumps(json.loads((initial / "plan.json").read_text())["configuration"]))
    for name, bound in (("too-small", 1), ("recovered", 32 * 1024**2)):
        output = tmp_path / name
        assert (
            capture.main(
                [
                    "prepare",
                    str(tmp_path / "manifest.json"),
                    str(output),
                    "--configuration",
                    str(configuration),
                    "--dpi",
                    "72",
                    "--max-request-bytes",
                    str(bound),
                ]
            )
            == 0
        )
        client = Client()
        if bound == 1:
            with pytest.raises(ValueError, match="max_request_bytes"):
                capture.run(output, client)
            assert not client.calls and not list(output.glob("request-intent-*.json"))
        else:
            assert capture.run(output, client)["status"] == "observed_unqualified"
            assert len(client.calls) == 2


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_capture_keeps_exact_inputs_and_reuses_without_source_or_network(tmp_path, provider):
    original, output = setup(tmp_path, provider)
    client = Client(provider)
    result = capture.run(output, client)
    assert result["status"] == "observed_unqualified"
    assert result["qualified_pages"] == 0
    assert len(client.calls) == 2
    for i, body in enumerate(client.calls):
        assert json.loads(gzip.decompress((output / f"request-{i:05}.json.gz").read_bytes())) == body
        observation = json.loads((output / f"observation-{i:05}.json").read_bytes())
        assert observation["text"] == "literal -1,234.50; blank remains blank"
        assert observation["model_geometry"] is None
        assert "inlineData" not in json.dumps(observation) and "image_url" not in json.dumps(observation)
    original.rename(original.with_suffix(".moved"))
    assert capture.run(output, Client(provider, AssertionError("No new request allowed"))) == result


def test_capture_refuses_changed_compressed_request_before_network(tmp_path):
    _, output = setup(tmp_path)
    capture.run(output, Client())
    (output / "request-00000.json.gz").write_bytes(gzip.compress(b"{}"))
    client = Client()
    with pytest.raises(ValueError, match="changed"):
        capture.run(output, client)
    assert not client.calls


def test_capture_refuses_changed_source_before_first_request(tmp_path):
    original, output = setup(tmp_path)
    original.write_bytes(b"not the pinned PDF")
    client = Client()
    with pytest.raises(ValueError, match="changed"):
        capture.run(output, client)
    assert not client.calls


def test_capture_preserves_unknown_submission_and_never_retries_it(tmp_path):
    _, output = setup(tmp_path)
    client = Client(failure=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        capture.run(output, client)
    assert len(client.calls) == 1 and (output / "request-intent-00000.json").exists()
    resumed = Client()
    with pytest.raises(ValueError, match="unresolved"):
        capture.run(output, resumed)
    assert not resumed.calls


def test_capture_aborts_and_remembers_credential_refusal(tmp_path):
    _, output = setup(tmp_path)
    with pytest.raises(CredentialRefusedError):
        capture.run(output, Client(failure=CredentialRefusedError("refused")))
    resumed = Client()
    with pytest.raises(CredentialRefusedError):
        capture.run(output, resumed)
    assert not resumed.calls
    assert json.loads((output / "response-00000.json").read_bytes())["error"]["type"] == "CredentialRefusedError"


def test_capture_does_not_finish_remaining_pages_after_a_provider_failure(tmp_path):
    _, output = setup(tmp_path)
    result = capture.run(output, Client(failure=RuntimeError("capacity")))
    assert result["status"] == "incomplete"
    assert result["expected_pages"] == 2 and len(result["pages"]) == 1
    assert result["states"] == {"provider_failed": 1}
    assert not (output / "request-intent-00001.json").exists()
    resumed = Client()
    assert capture.run(output, resumed) == result
    assert not resumed.calls


def test_capture_rejects_model_truncation_separately_from_transport_failure(tmp_path):
    _, output = setup(tmp_path)

    class Truncated(Client):
        def generate(self, model, body):
            result = super().generate(model, body)
            result["status"] = "incomplete"
            return result

    result = capture.run(output, Truncated())
    assert result["states"] == {"recognition_failed": 1}
    assert "response" in json.loads((output / "response-00000.json").read_bytes())
    assert result["qualified_pages"] == 0


@pytest.mark.parametrize("field,value", [("qualified_pages", 2), ("status", "qualified"), ("expected_pages", 10)])
def test_capture_refuses_tampered_completion_claims(tmp_path, field, value):
    _, output = setup(tmp_path)
    capture.run(output, Client())
    path = output / "completion.json"
    result = json.loads(path.read_bytes())
    result[field] = value
    path.write_text(json.dumps(result))
    with pytest.raises(ValueError, match="completion differs"):
        capture.run(output, Client(failure=AssertionError("No new paid request")))


def test_failed_recognition_does_not_copy_request_image_into_observation(tmp_path):
    _, output = setup(tmp_path)

    class Refused(Client):
        def generate(self, model, body):
            result = super().generate(model, body)
            result["output"][0]["content"] = [{"type": "refusal", "refusal": "declined"}]
            return result

    result = capture.run(output, Refused())
    assert result["states"] == {"recognition_failed": 1}
    assert (output / "observation-00000.json").stat().st_size < 2000
    assert "base64" not in (output / "observation-00000.json").read_text()


@pytest.mark.parametrize("interrupted_name", ["page-00000.json", "page-pin-00000.json", "observation-pin-00000.json"])
def test_capture_recovers_unsealed_local_writes_without_duplicate_model_calls(tmp_path, monkeypatch, interrupted_name):
    _, output = setup(tmp_path)
    write = remote.write_bytes

    def interrupted(path, payload):
        if path.name == interrupted_name:
            raise KeyboardInterrupt()
        return write(path, payload)

    client = Client()
    monkeypatch.setattr(remote, "write_bytes", interrupted)
    with pytest.raises(KeyboardInterrupt):
        capture.run(output, client)
    monkeypatch.setattr(remote, "write_bytes", write)
    assert capture.run(output, client)["status"] == "observed_unqualified"
    assert len(client.calls) == 2


@pytest.mark.parametrize("keep", ["response", "observation", "observation_seal", "completion"])
def test_capture_never_repeats_a_paid_request_with_a_fragmented_journal(tmp_path, keep):
    _, output = setup(tmp_path)
    capture.run(output, Client())
    for prefix in ("request-intent", "response-pin"):
        (output / f"{prefix}-00000.json").unlink()
    if keep != "response":
        (output / "response-00000.json").unlink()
    if keep != "observation":
        (output / "observation-00000.json").unlink()
    if keep not in {"observation_seal", "observation"}:
        (output / "observation-pin-00000.json").unlink()
    if keep != "completion":
        (output / "completion.json").unlink()
    client = Client()
    with pytest.raises(ValueError, match="unresolved|lost"):
        capture.run(output, client)
    assert not client.calls
