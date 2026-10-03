"""Gemini recognition contract: multiturn history retains images, thought signatures, prompts and raw calls;
invalid or blocked responses are refused with every call kept; credentials are scrubbed before truncation and
401/403 abort without retry.
"""

import base64
import copy
import json
from io import BytesIO

import httpx
import jsonschema
import pytest
from PIL import Image

from spicy_docs.extraction import Box, ExtractionError, Raster
from spicy_docs.extraction.gemini import Gemini, GeminiClient
from spicy_docs.transport.credentials import CredentialRefusedError


def raster():
    out = BytesIO()
    Image.new("RGB", (20, 100), "white").save(out, format="PNG")
    return Raster(out.getvalue(), 20, 100)


def response(text, signature="opaque-signature"):
    return {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "role": "model",
                    "parts": [
                        {"text": text, "thoughtSignature": signature},
                    ],
                },
            }
        ],
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2},
    }


class Client:
    def __init__(self, final=None):
        self.requests = []
        self.final = (
            final if final is not None else {"blocks": [{"region_id": "S2", "text": "1500.00"}], "uncertainties": []}
        )

    def generate(self, model, body):
        self.requests.append(copy.deepcopy(body))
        text = json.dumps(self.final) if "responseJsonSchema" in body["generationConfig"] else "provisional observation"
        return response(text, f"signature-{len(self.requests)}")


def test_multiturn_preserves_history_images_signatures_raw_outputs_and_source_ids():
    client, image = Client(), raster()
    result = Gemini(client, mode="multiturn").recognize(image)
    assert result.text == "1500.00"
    assert len(client.requests) == 5
    assert len(result.images) == 4
    history = client.requests[-1]["contents"]
    assert len(history) == 9
    assert [history[i]["parts"][0]["thoughtSignature"] for i in [1, 3, 5, 7]] == [f"signature-{i}" for i in range(1, 5)]
    assert base64.b64decode(history[0]["parts"][0]["inlineData"]["data"]) == image.data
    assert history[-1]["parts"][0] == history[0]["parts"][0]
    assert result.blocks[0].box is None
    assert result.blocks[0].inspected_region == Box(0, 0.3, 1, 0.7)
    schema = client.requests[-1]["generationConfig"]["responseJsonSchema"]
    assert schema["properties"]["blocks"]["items"]["properties"]["region_id"]["enum"] == ["P", "S1", "S2", "S3"]
    assert result.raw["calls"][-1]["request"] == client.requests[-1]
    assert result.raw["calls"][0]["response"]["usageMetadata"]["promptTokenCount"] == 7


def test_single_keeps_html_attributes_and_empty_text_is_not_an_error():
    class Single:
        def generate(self, model, body):
            return response('<input value="1500.00"/>')

    result = Gemini(Single()).recognize(raster())
    assert result.text == '<input value="1500.00"/>'
    assert len(result.raw["calls"]) == 1

    class Empty:
        def generate(self, model, body):
            return response("")

    assert Gemini(Empty()).recognize(raster()).text == ""


def test_multiturn_blank_control_keeps_uncertainties_and_all_calls():
    result = Gemini(Client({"blocks": [], "uncertainties": ["No legible body"]}), mode="multiturn").recognize(raster())
    assert result.text == "" and not result.blocks
    assert result.raw["final"]["uncertainties"] == ["No legible body"]
    assert len(result.raw["calls"]) == 5


def test_multiturn_prompts_are_injected_and_retained():
    client = Client()
    result = Gemini(
        client,
        mode="multiturn",
        overview_prompt="overview-test",
        summary_prompt="summary-test",
        final_prompt="final-test",
    ).recognize(raster())
    assert client.requests[0]["contents"][0]["parts"][-1]["text"] == "overview-test"
    assert client.requests[1]["contents"][-1]["parts"][-1]["text"] == "Image S1. summary-test"
    assert client.requests[-1]["contents"][-1]["parts"][-1]["text"] == "final-test"
    assert result.configuration["prompts"]["final"] == "final-test"


@pytest.mark.parametrize(
    "final",
    [
        {},
        {"blocks": [{"region_id": "invented", "text": "x"}], "uncertainties": []},
        {"blocks": [{"region_id": "P", "text": 15}], "uncertainties": []},
        {"blocks": [], "uncertainties": [], "extra": True},
    ],
)
def test_invalid_final_is_retained_and_refused(final):
    with pytest.raises(ExtractionError, match="invalid structure") as error:
        Gemini(Client(final), mode="multiturn").recognize(raster())
    assert len(error.value.details["calls"]) == 5
    assert error.value.details["calls"][-1]["response"]


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"candidates": []},
        {"candidates": None},
        {"candidates": [None]},
        {"candidates": [{"finishReason": "MAX_TOKENS"}]},
        {"candidates": [{"finishReason": "STOP", "content": None}]},
        {"candidates": [{"finishReason": "STOP", "content": {"parts": [None]}}]},
    ],
)
def test_blocked_or_truncated_results_are_not_successful_blank_pages(raw):
    class Bad:
        def generate(self, model, body):
            return raw

    with pytest.raises(ExtractionError) as error:
        Gemini(Bad()).recognize(raster())
    assert error.value.details["calls"][0]["response"] == raw


def test_client_uses_header_scrubs_before_truncation_and_keeps_injected_client_open():
    key = "long-test-secret-that-must-not-appear"

    def serve(request):
        assert request.headers["x-goog-api-key"] == key
        assert key not in str(request.url)
        return httpx.Response(500, text=f"api_key=other-secret {key}")

    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        with GeminiClient(api_key=key, http_client=http) as client, pytest.raises(ExtractionError) as error:
            client.generate("gemini-test", {})
        assert not http.is_closed
    assert key not in error.value.details
    assert "other-secret" not in error.value.details

    def failure(request):
        raise httpx.ReadTimeout(key + "x" * 900, request=request)

    with httpx.Client(transport=httpx.MockTransport(failure)) as http:
        with pytest.raises(ExtractionError) as error:
            GeminiClient(api_key=key, http_client=http).generate("gemini-test", {})
        assert key not in str(error.value)
        assert str(error.value).startswith("<redacted>")


@pytest.mark.parametrize("status", [401, 403])
def test_credential_refusal_aborts_without_retry(status):
    calls = []

    def serve(request):
        calls.append(request)
        return httpx.Response(status, json={"error": "refused"})

    with httpx.Client(transport=httpx.MockTransport(serve)) as http, pytest.raises(CredentialRefusedError):
        GeminiClient(api_key="test-key-long", http_client=http).generate("gemini-test", {})
    assert len(calls) == 1


def test_response_size_bound_and_strip_coverage():
    with (
        httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="x" * 20))) as http,
        pytest.raises(ExtractionError, match="max_response_bytes"),
    ):
        GeminiClient(api_key="test-key-long", http_client=http, max_response_bytes=10).generate("gemini-test", {})
    with pytest.raises(ValueError, match="without gaps"):
        Gemini(Client(), mode="multiturn", strips=(Box(0, 0, 1, 0.2), Box(0, 0.4, 1, 1)))


OUTCOME_SCHEMA = {
    "type": "object",
    "properties": {
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "member": {"type": "string"},
                    "values": {"type": "array", "items": {"type": ["string", "null"]}, "minItems": 4, "maxItems": 4},
                },
                "required": ["member", "values"],
                "additionalProperties": False,
            },
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["rows", "notes"],
    "additionalProperties": False,
}
OUTCOME = {"rows": [{"member": "Synthetic Member", "values": ["94%", "✓", "", None]}], "notes": []}


def structured(client, **kwargs):
    return Gemini(
        client,
        mode="structured",
        prompt="Copy exact visible fields; preserve blank and unknown.",
        outcome_schema=OUTCOME_SCHEMA,
        **kwargs,
    )


def test_structured_page_validates_literal_outcome_and_retains_request_schema_settings_and_render():
    client, image = Client(OUTCOME), raster()
    schema, generation = copy.deepcopy(OUTCOME_SCHEMA), {"temperature": 0, "maxOutputTokens": 1234}
    backend = Gemini(
        client, mode="structured", outcome_schema=schema, prompt="Copy literal cells.", generation=generation
    )
    assert isinstance(schema["properties"], dict)
    schema["properties"].clear()
    generation["temperature"] = 1
    result = backend.recognize(image)
    assert len(client.requests) == 1
    request = client.requests[0]
    assert request["generationConfig"]["responseMimeType"] == "application/json"
    assert request["generationConfig"]["responseJsonSchema"] == OUTCOME_SCHEMA
    assert request["generationConfig"]["temperature"] == 0
    assert result.configuration["generation"] == request["generationConfig"]
    assert result.configuration["outcome_schema"] == OUTCOME_SCHEMA
    assert result.configuration["prompts"] == {"structured": "Copy literal cells."}
    assert result.raw["outcome"] == OUTCOME
    assert result.text == json.dumps(OUTCOME)
    assert result.raw["calls"][0]["response"]["usageMetadata"]["promptTokenCount"] == 7
    assert base64.b64decode(request["contents"][0]["parts"][0]["inlineData"]["data"]) == image.data
    assert result.images == (image,)
    assert result.tables == () and result.blocks == ()  # A schema does not invent cell geometry or relationships.


@pytest.mark.parametrize(
    "outcome",
    [
        {},
        {"rows": [{"member": "Synthetic", "values": ["94%", "✓", ""]}], "notes": []},
        {"rows": [{"member": "Synthetic", "values": [94, "✓", "", None]}], "notes": []},
        {"rows": [], "notes": [], "inferred": "not allowed"},
    ],
)
def test_structured_schema_failure_keeps_complete_provider_answer_and_input(outcome):
    client = Client(outcome)
    with pytest.raises(ExtractionError, match="outcome_schema") as caught:
        structured(client).recognize(raster())
    details = caught.value.details
    assert details["configuration"]["outcome_schema"] == OUTCOME_SCHEMA
    assert len(details["calls"]) == 1
    assert details["calls"][0]["response"] == response(json.dumps(outcome), "signature-1")
    assert details["calls"][0]["request"]["contents"][0]["parts"][0]["inlineData"]["data"]


@pytest.mark.parametrize(
    "text",
    [
        '{"rows": [], "rows": [], "notes": []}',
        '{"rows": [{"member":"A","member":"B","values":["","","",null]}], "notes": []}',
        '{"rows": [], "notes": []',
        '```json\n{"rows":[],"notes":[]}\n```',
        '{"value": NaN}',
        '{"value": Infinity}',
        '{"value": 1e999}',
        '{"rows": [{"values": [1e999]}]}',
    ],
)
def test_structured_refuses_duplicate_malformed_fenced_and_nonfinite_json(text):
    class Raw:
        def generate(self, model, body):
            return response(text)

    with pytest.raises(ExtractionError) as caught:
        structured(Raw()).recognize(raster())
    assert caught.value.details["calls"][0]["response"]["candidates"][0]["content"]["parts"][0]["text"] == text


@pytest.mark.parametrize("number", ["1e999", "-1e999", "NaN", "Infinity"])
def test_structured_refuses_nonfinite_numbers_even_when_schema_allows_numbers(number):
    class Raw:
        def generate(self, model, body):
            return response('{"values": [' + number + "]}")

    schema = {"type": "object", "properties": {"values": {"type": "array", "items": {"type": "number"}}}}
    with pytest.raises(ExtractionError, match="invalid JSON"):
        Gemini(Raw(), mode="structured", outcome_schema=schema, prompt="Copy values.").recognize(raster())


@pytest.mark.parametrize("finish", ["MAX_TOKENS", "SAFETY", "RECITATION", None])
def test_structured_requires_stop_even_when_json_matches_schema(finish):
    class Blocked:
        def generate(self, model, body):
            raw = response(json.dumps(OUTCOME))
            raw["candidates"][0]["finishReason"] = finish
            return raw

    with pytest.raises(ExtractionError, match="blocked, ambiguous or incomplete") as caught:
        structured(Blocked()).recognize(raster())
    assert caught.value.details["calls"][0]["response"]["candidates"][0]["finishReason"] == finish


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mode": "structured", "outcome_schema": OUTCOME_SCHEMA},
        {"mode": "structured", "prompt": "Read"},
        {"mode": "single", "outcome_schema": OUTCOME_SCHEMA},
        {"mode": "structured", "prompt": "Read", "outcome_schema": {"type": "not-a-type"}},
        {"mode": "structured", "prompt": "Read", "outcome_schema": {"$ref": "https://example.test/schema"}},
    ],
)
def test_structured_invalid_configuration_refuses_before_provider_call(kwargs):
    client = Client()
    with pytest.raises((ValueError, jsonschema.exceptions.SchemaError)):
        Gemini(client, **kwargs)
    assert client.requests == []


def test_structured_local_reference_validates_without_remote_schema_access():
    schema = {
        "$defs": {"literal": {"type": "string"}},
        "type": "object",
        "properties": {"value": {"$ref": "#/$defs/literal"}},
        "required": ["value"],
    }
    client = Client({"value": "A+"})
    result = Gemini(client, mode="structured", outcome_schema=schema, prompt="Read literal.").recognize(raster())
    assert result.raw["outcome"] == {"value": "A+"}
    schema["properties"]["value"]["$ref"] = "#/$defs/missing"
    calls_before = len(client.requests)
    with pytest.raises(ValueError, match="unresolved local reference"):
        Gemini(client, mode="structured", outcome_schema=schema, prompt="Read literal.")
    assert len(client.requests) == calls_before


def test_structured_composes_with_existing_document_extractor_without_fabricated_tables():
    from spicy_docs.extraction import DocumentExtractor, FullPage

    image = raster()
    pages = list(DocumentExtractor(FullPage(structured(Client(OUTCOME)))).extract(image.data, media_type="image/png"))
    assert len(pages) == 1 and pages[0].metadata["page"] == 1
    assert pages[0].content.observations[0].raw["outcome"] == OUTCOME
    assert pages[0].content.observations[0].images[0].data == image.data
    assert pages[0].tables == ()


def test_client_refuses_duplicate_wire_json_without_losing_raw_diagnostic():
    raw = '{"candidates":[],"candidates":[]}'
    with (
        httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=raw))) as http,
        pytest.raises(ExtractionError, match="invalid JSON") as caught,
    ):
        GeminiClient(api_key="test-key-long", http_client=http).generate("gemini-test", {})
    assert caught.value.details == raw


def test_structured_additional_images_retain_exact_request_bytes_regions_and_order():
    from spicy_docs.extraction.pages import crop

    client, image = Client(OUTCOME), raster()
    detail = crop(image, Box(0, 0.2, 1, 0.5))
    result = structured(client).recognize(image, additional_images=(detail,))
    assert result.raw["outcome"] == OUTCOME
    assert result.images == (image, detail)
    parts = client.requests[0]["contents"][0]["parts"]
    assert [base64.b64decode(part["inlineData"]["data"]) for part in parts[:-1]] == [image.data, detail.data]
    assert result.raw["calls"][0]["request"] == client.requests[0]
    assert parts[-1]["text"] == "Copy exact visible fields; preserve blank and unknown."
    assert result.configuration["input_images"][1]["box"] == [0, 0.2, 1, 0.5]
    assert result.configuration["input_images"][1]["pixels"] == [20, 30]
    assert result.tables == () and result.blocks == ()


def test_structured_additional_images_are_retained_when_outcome_refuses():
    from spicy_docs.extraction.pages import crop

    image = raster()
    detail = crop(image, Box(0, 0.4, 1, 1))
    with pytest.raises(ExtractionError, match="outcome_schema") as caught:
        structured(Client({})).recognize(image, additional_images=(detail,))
    evidence = caught.value.details
    parts = evidence["calls"][0]["request"]["contents"][0]["parts"]
    assert base64.b64decode(parts[1]["inlineData"]["data"]) == detail.data
    assert evidence["configuration"]["input_images"][1]["box"] == [0, 0.4, 1, 1]
    assert evidence["calls"][0]["response"]


@pytest.mark.parametrize("mode", ["single", "multiturn"])
def test_additional_images_require_structured_mode_before_call(mode):
    client = Client()
    with pytest.raises(ValueError, match="structured mode"):
        Gemini(client, mode=mode).recognize(raster(), additional_images=(raster(),))
    assert client.requests == []


@pytest.mark.parametrize(
    "additional",
    [
        None,
        "image",
        iter(()),
        (object(),),
        (Raster(b"", 1, 1),),
        (Raster(b"x", 0, 1),),
        (Raster(b"x", 1, 1, media_type="text/plain"),),
    ],
)
def test_invalid_additional_images_refuse_before_call(additional):
    client = Client(OUTCOME)
    with pytest.raises(ValueError, match="additional_images"):
        structured(client).recognize(raster(), additional_images=additional)
    assert client.requests == []


def test_additional_images_have_finite_count_and_default_call_is_unchanged():
    client, image = Client(OUTCOME), raster()
    result = structured(client).recognize(image, additional_images=(image,) * 7)
    assert len(result.images) == 8
    assert len(client.requests[0]["contents"][0]["parts"]) == 9
    with pytest.raises(ValueError, match="at most seven"):
        structured(client).recognize(image, additional_images=(image,) * 8)
    assert len(client.requests) == 1
    ordinary = structured(Client(OUTCOME)).recognize(image)
    assert ordinary.images == (image,)
    assert "input_images" not in ordinary.configuration
