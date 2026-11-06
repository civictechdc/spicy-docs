"""Responses recognition retains exact image requests, refusals, schemas and tier evidence."""

import base64
import copy
import json

import httpx
import pytest

from spicy_docs.extraction import ExtractionError, Raster
from spicy_docs.extraction.gemini import Gemini, GeminiClient
from spicy_docs.extraction.openai import OpenAI, OpenAIClient
from spicy_docs.transport.credentials import CredentialRefusedError


def response(text):
    return {
        "id": "resp_example",
        "status": "completed",
        "service_tier": "flex",
        "usage": {"input_tokens": 20, "output_tokens": 7},
        "output": [
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            },
        ],
    }


class Client:
    def __init__(self, raw):
        self.raw, self.requests = raw, []

    def generate(self, model, body):
        self.requests.append(copy.deepcopy(body))
        return copy.deepcopy(self.raw)


SCHEMA = {
    "type": "object",
    "properties": {"amount": {"type": "string"}},
    "required": ["amount"],
    "additionalProperties": False,
}


@pytest.mark.parametrize("structured", [False, True])
def test_same_request_for_online_and_preparation_preserves_schema_image_usage_and_tier(structured):
    client = Client(response('{"amount":"-1.00"}' if structured else "-1.00"))
    backend = OpenAI(
        client,
        model="test-model",
        mode="structured" if structured else "single",
        prompt="Transcribe literal values",
        outcome_schema=SCHEMA if structured else None,
        service_tier="flex",
        generation={"reasoning": {"effort": "medium"}},
    )
    raster = Raster(b"same-image", 20, 10)
    prepared = backend.prepare_request(raster)
    assert not client.requests
    result = backend.recognize(raster)
    assert prepared == client.requests[0] == result.raw["calls"][0]["request"]
    assert prepared["service_tier"] == "flex" and prepared["store"] is False
    assert base64.b64decode(prepared["input"][0]["content"][0]["image_url"].split(",")[1]) == raster.data
    assert result.images == (raster,)
    assert result.raw["calls"][0]["response"]["usage"]["input_tokens"] == 20
    if structured:
        assert result.raw["outcome"] == {"amount": "-1.00"}
        assert prepared["text"]["format"]["strict"] is True
        assert prepared["text"]["format"]["schema"] == SCHEMA


@pytest.mark.parametrize(
    "change",
    [
        lambda raw: raw.update(status="incomplete", incomplete_details={"reason": "max_output_tokens"}),
        lambda raw: raw.update(error={"code": "server_error"}),
        lambda raw: raw["output"][1]["content"].__setitem__(0, {"type": "refusal", "refusal": "no"}),
        lambda raw: raw["output"].append(copy.deepcopy(raw["output"][1])),
        lambda raw: raw["output"].append({"type": "function_call"}),
        lambda raw: raw["output"][1].update(status="in_progress"),
        lambda raw: raw.update(output=[]),
    ],
)
def test_refusals_truncation_and_ambiguous_output_remain_failed_observations(change):
    raw = response("1.00")
    change(raw)
    with pytest.raises(ExtractionError) as caught:
        OpenAI(Client(raw), model="test-model").recognize(Raster(b"image", 20, 10))
    assert caught.value.details["calls"][0]["response"] == raw


@pytest.mark.parametrize("text", ['{"amount":1}', '{"amount":"1","amount":"2"}', '{"amount":"1","extra":true}'])
def test_invalid_structured_outcomes_do_not_pass(text):
    with pytest.raises(ExtractionError, match="outcome_schema"):
        OpenAI(Client(response(text)), model="test", mode="structured", prompt="Read", outcome_schema=SCHEMA).recognize(
            Raster(b"image", 1, 1)
        )


@pytest.mark.parametrize("factory,body", [(GeminiClient, {}), (OpenAIClient, {"model": "test"})])
@pytest.mark.parametrize("status", [401, 403, 429, 503])
def test_common_transport_keeps_refusal_scrubs_both_passes_and_does_not_retry(factory, body, status):
    key, calls = "real-test-secret-abcdefg", []

    def serve(request):
        calls.append(request)
        return httpx.Response(status, text=key + " api_key=unrelated-secret")

    with (
        httpx.Client(transport=httpx.MockTransport(serve)) as http,
        pytest.raises(CredentialRefusedError if status in {401, 403} else ExtractionError) as caught,
    ):
        factory(api_key=key, http_client=http).generate("test", body)
    assert len(calls) == 1
    assert key not in caught.value.details and "unrelated-secret" not in caught.value.details


def test_openai_batch_transport_uses_files_responses_and_bounded_downloads():
    calls = []

    def serve(request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer test-secret-key"
        assert request.url.host == "api.openai.com"
        if request.url.path.endswith("/content"):
            return httpx.Response(200, content=b'{"custom_id":"one"}\n')
        return httpx.Response(200, json={"id": "file-example" if request.url.path == "/v1/files" else "batch_example"})

    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        client = OpenAIClient(api_key="test-secret-key", http_client=http)
        client.upload_batch(b'{"custom_id":"one"}\n')
        assert b'name="purpose"' in calls[0].content and b"batch" in calls[0].content
        client.submit_batch("file-example", {"input_sha256": "abc"})
        assert json.loads(calls[1].content)["endpoint"] == "/v1/responses"
        assert client.file_content("file-example") == b'{"custom_id":"one"}\n'
        client.get_batch("batch_example")
        client.cancel_batch("batch_example")
        client.max_response_bytes = 2
        with pytest.raises(ExtractionError, match="max_response_bytes"):
            client.file_content("file-example")


@pytest.mark.parametrize("name", ["../files/secret", "https://other.test/", "batch_a?key=secret"])
def test_openai_remote_identity_cannot_redirect(name):
    with OpenAIClient(api_key="test-secret-key") as client, pytest.raises(ValueError):
        client.get_batch(name)


def test_gemini_flex_is_top_level_for_every_multiturn_request():
    calls = []

    class Engine:
        def generate(self, model, body):
            calls.append(copy.deepcopy(body))
            text = '{"blocks": [], "uncertainties": []}' if len(calls) == 5 else "seen"
            return {"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": text}]}}]}

    from io import BytesIO

    from PIL import Image

    image = BytesIO()
    Image.new("RGB", (20, 100), "white").save(image, format="PNG")
    Gemini(Engine(), mode="multiturn", service_tier="flex").recognize(Raster(image.getvalue(), 20, 100))
    assert len(calls) == 5 and all(body["serviceTier"] == "flex" for body in calls)
    assert all("serviceTier" not in body["generationConfig"] for body in calls)


@pytest.mark.parametrize("broken", ["oversize", "read_error"])
def test_known_credential_refusal_still_aborts_when_its_body_cannot_be_read(broken):
    class BrokenBody(httpx.SyncByteStream):
        def __iter__(self):
            yield b"partial"
            raise httpx.ReadError("body disconnected")

    def serve(request):
        return (
            httpx.Response(403, content=b"x" * 100)
            if broken == "oversize"
            else httpx.Response(403, stream=BrokenBody())
        )

    with httpx.Client(transport=httpx.MockTransport(serve)) as http, pytest.raises(CredentialRefusedError) as caught:
        OpenAIClient(api_key="test-secret-key", http_client=http, max_response_bytes=16).generate(
            "test", {"model": "test"}
        )
    assert "403" in str(caught.value)


@pytest.mark.parametrize("status", [200, 400, 403])
@pytest.mark.parametrize("jsonl", [False, True])
def test_json_escaped_credentials_are_redacted_before_retention(status, jsonl):
    key = "secret-test-key"
    raw = b'{"message":"\\u0073ecret-test-key api_key=other-secret"}' + (b"\n{}\n" if jsonl else b"")
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, content=raw))) as http:
        client = OpenAIClient(api_key=key, http_client=http)
        if status == 200:
            saved = client.file_content("file-example") if jsonl else client.generate("test", {"model": "test"})
        else:
            with pytest.raises(CredentialRefusedError if status == 403 else ExtractionError) as caught:
                client.file_content("file-example") if jsonl else client.generate("test", {"model": "test"})
            saved = caught.value.details
    rendered = saved.decode() if isinstance(saved, bytes) else json.dumps(saved)
    assert key not in rendered and "other-secret" not in rendered and "u0073ecret" not in rendered
