"""Replay exact capture bytes; never infer source accuracy from recognizer parity."""

import base64
import copy
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.extraction import Box, ExtractionError, Raster
from spicy_docs.reading.ocr_observations import (
    apply_reviewed_observation_fields,
    retained_capture_observation,
)

FIXTURE = Path(__file__).parent / "fixtures/ocr_capture_openai"


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def pin(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


@pytest.fixture
def case():
    provenance = json.loads((FIXTURE / "provenance.json").read_bytes())
    files = {
        "plan_bytes": "plan.json",
        "page_bytes": "page-00000.json",
        "request_gzip": "request-00000.json.gz",
        "response_bytes": "response-00000.json",
        "observation_bytes": "observation-00000.json",
    }
    result = {key: (FIXTURE / filename).read_bytes() for key, filename in files.items()}
    for key, filename in files.items():
        expected = provenance["files"][filename]
        assert pin(result[key]) == {**expected, "sha256": expected["sha256"].removeprefix("sha256:")}
    body = json.loads(gzip.decompress(result["request_gzip"]))
    image = base64.b64decode(body["input"][0]["content"][0]["image_url"].split(",", 1)[1], validate=True)
    size = json.loads(result["page_bytes"])["image"]
    return {**result, "image": Raster(image, size["width"], size["height"]), "binding": provenance["binding"]}


def reseal(case, *, plan=None, page=None, answer=None, observation=None, request=None):
    """Repin synthetic copies to reach internal checks, without changing fixtures."""
    page = copy.deepcopy(page if page is not None else json.loads(case["page_bytes"]))
    answer = copy.deepcopy(answer if answer is not None else json.loads(case["response_bytes"]))
    observation = copy.deepcopy(observation if observation is not None else json.loads(case["observation_bytes"]))
    if plan is not None:
        case["plan_bytes"] = encoded(plan)
        case["binding"]["plan"] = pin(case["plan_bytes"])
        page["plan_sha256"] = answer["request"]["plan_sha256"] = pin(case["plan_bytes"])["sha256"]
    if request is not None:
        case["request_gzip"] = gzip.compress(request, mtime=0)
        page["request"] = pin(case["request_gzip"])
        page["request_sha256"] = answer["request"]["request_sha256"] = pin(request)["sha256"]
    case["page_bytes"], case["response_bytes"] = encoded(page), encoded(answer)
    observation["page"], observation["response"] = pin(case["page_bytes"]), pin(case["response_bytes"])
    case["observation_bytes"] = encoded(observation)
    case["binding"]["observation"] = pin(case["observation_bytes"])


def replace_outcome(case, outcome):
    observation = json.loads(case["observation_bytes"])
    answer = json.loads(case["response_bytes"])
    text = encoded(outcome).decode()
    observation.update(text=text, outcome=outcome)
    message = next(item for item in answer["response"]["output"] if item["type"] == "message")
    message["content"] = [{"type": "output_text", "text": text}]
    reseal(case, answer=answer, observation=observation)


def test_actual_flex_capture_replays_without_network_or_source_qualification(case, monkeypatch):
    from spicy_docs.extraction.openai import OpenAIClient

    def no_client(*args, **kwargs):
        pytest.fail("Offline replay must not create a remote client")

    monkeypatch.setattr(OpenAIClient, "__init__", no_client)
    before = copy.deepcopy(case)
    outcome, configuration = retained_capture_observation(**case)
    original = json.loads(case["observation_bytes"])
    assert outcome == original["outcome"] and configuration == original["configuration"]
    assert configuration["service_tier"] == "flex"
    assert original["status"] == "observed_unqualified" and original["model_geometry"] is None
    # Known raw defects remain raw. Source-reviewed corrections are a separate step.
    assert outcome["tables"][1]["rows"][0]["cells"][2] == "0803100006"
    assert case == before


@pytest.mark.parametrize("field", ["plan_bytes", "page_bytes", "request_gzip", "response_bytes", "observation_bytes"])
def test_changed_selected_bytes_refuse(case, field):
    case[field] += b" "
    with pytest.raises(ValueError, match="selected bytes"):
        retained_capture_observation(**case)


@pytest.mark.parametrize(
    "key,value", [("source_id", "different-source"), ("source_sha256", "0" * 64), ("source_byte_size", 1), ("page", 48)]
)
def test_selected_original_and_page_must_match(case, key, value):
    case["binding"][key] = value
    with pytest.raises(ValueError, match="source|page|request"):
        retained_capture_observation(**case)


@pytest.mark.parametrize("change", ["duplicate_source", "missing_page", "duplicate_page", "physical_pages"])
def test_plan_membership_is_explicit_and_unique(case, change):
    plan = json.loads(case["plan_bytes"])
    if change == "duplicate_source":
        plan["sources"].append(copy.deepcopy(plan["sources"][0]))
    elif change == "missing_page":
        plan["sources"][0]["pages"].remove(49)
    elif change == "duplicate_page":
        plan["sources"][0]["pages"].append(49)
    else:
        plan["sources"][0]["physical_pages"] = 48
    reseal(case, plan=plan)
    with pytest.raises(ValueError, match="source"):
        retained_capture_observation(**case)


@pytest.mark.parametrize("key", ["key", "plan_sha256", "request_sha256"])
def test_response_cannot_be_borrowed_from_another_request(case, key):
    answer = json.loads(case["response_bytes"])
    answer["request"][key] = "different"
    reseal(case, answer=answer)
    with pytest.raises(ValueError, match="another request"):
        retained_capture_observation(**case)


@pytest.mark.parametrize(
    "key,value",
    [
        ("model", "different-model"),
        ("prompt", "Different task"),
        ("detail", "high"),
        ("service_tier", "default"),
        ("generation", {"max_output_tokens": 100}),
        ("schema", {"type": "object"}),
    ],
)
def test_plan_configuration_must_reproduce_actual_request(case, key, value):
    plan = json.loads(case["plan_bytes"])
    plan["configuration"][key] = value
    reseal(case, plan=plan)
    with pytest.raises(ValueError, match="configuration/image"):
        retained_capture_observation(**case)


@pytest.mark.parametrize("store", [True, 0])
def test_request_cannot_add_or_change_the_type_of_an_option(case, store):
    body = json.loads(gzip.decompress(case["request_gzip"]))
    body["store"] = store
    reseal(case, request=encoded(body))
    with pytest.raises(ValueError, match="configuration/image"):
        retained_capture_observation(**case)


@pytest.mark.parametrize("change", ["data", "width", "box", "media_type"])
def test_image_is_actual_complete_png_not_a_claimed_shape(case, change):
    image = case["image"]
    args = {
        "data": image.data,
        "width": image.width,
        "height": image.height,
        "box": image.box,
        "media_type": image.media_type,
    }
    args[change] = {"data": image.data + b"wrong", "width": 12, "box": Box(0, 0, 0.5, 1), "media_type": "image/jpeg"}[
        change
    ]
    case["image"] = Raster(**args)
    with pytest.raises(ValueError, match="image|PNG"):
        retained_capture_observation(**case)


def test_compressed_request_read_has_a_caller_bound(case, monkeypatch):
    reseal(case, request=b" " * 100_000)
    calls = []
    original = gzip.GzipFile.read

    def read(stream, size=-1):
        calls.append(size)
        return original(stream, size)

    monkeypatch.setattr(gzip.GzipFile, "read", read)
    with pytest.raises(ValueError, match="decoded request exceeds"):
        retained_capture_observation(**case, max_request_bytes=1024)
    assert calls == [1025]


@pytest.mark.parametrize("limit", [0, -1, True])
def test_invalid_request_bound_refuses(case, limit):
    with pytest.raises(ValueError, match="positive request bounds"):
        retained_capture_observation(**case, max_request_bytes=limit)


@pytest.mark.parametrize(
    "failure", ["provider_error", "http_error", "refusal", "incomplete", "schema", "duplicate_json"]
)
def test_failed_or_invalid_responses_never_become_empty_success(case, failure):
    answer = json.loads(case["response_bytes"])
    if failure == "provider_error":
        answer.pop("response")
        answer["error"] = {"type": "CredentialRefusedError", "message": "refused"}
    elif failure == "http_error":
        answer["transport"]["status_code"] = 403
    elif failure == "incomplete":
        answer["response"]["status"] = "incomplete"
    else:
        message = next(item for item in answer["response"]["output"] if item["type"] == "message")
        message["content"] = (
            [{"type": "refusal", "refusal": "Cannot read this page"}]
            if failure == "refusal"
            else [{"type": "output_text", "text": "{}" if failure == "schema" else '{"x":1,"x":2}'}]
        )
    reseal(case, answer=answer)
    with pytest.raises((ValueError, ExtractionError)):
        retained_capture_observation(**case)


@pytest.mark.parametrize("change", ["value", "text", "config", "config_number_type", "status", "geometry", "issues"])
def test_observation_must_equal_actual_response_and_remain_unqualified(case, change):
    observation = json.loads(case["observation_bytes"])
    if change == "value":
        observation["outcome"]["tables"][0]["rows"][0]["cells"][1] = "4,945,319.08"
    elif change == "text":
        observation["text"] += " "
    elif change == "config":
        observation["configuration"]["detail"] = "high"
    elif change == "config_number_type":
        observation["configuration"]["generation"]["max_output_tokens"] = 32768.0
    elif change == "status":
        observation["status"] = "qualified"
    elif change == "geometry":
        observation["model_geometry"] = {"x0": 0, "y0": 0, "x1": 1, "y1": 1}
    else:
        observation["issues"] = ["unresolved"]
    reseal(case, observation=observation)
    with pytest.raises(ValueError, match="observation differs"):
        retained_capture_observation(**case)


def test_matching_uncertainties_and_unreadable_cells_remain_explicit(case):
    outcome = json.loads(case["observation_bytes"])["outcome"]
    outcome["uncertainties"] = ["Unreadable voucher"]
    outcome["tables"][1]["rows"][0]["cells"][2] = None
    replace_outcome(case, outcome)
    replayed, _ = retained_capture_observation(**case)
    assert replayed == outcome and replayed["tables"][1]["rows"][0]["cells"][2] is None
    assert json.loads(case["observation_bytes"])["status"] == "observed_unqualified"


def test_manual_correction_stays_separate_and_leaves_raw_observation_exact(case):
    outcome, _ = retained_capture_observation(**case)
    before = copy.deepcopy(outcome)
    binding = {"result_sha256": case["binding"]["observation"]["sha256"], "page": 49}
    # Synthetic declaration tests the existing helper's boundary, not review authority.
    rule = {
        **binding,
        "method": "manual_review",
        "reason": "Test of separate exact-field correction",
        "review_evidence": [{"sha256": "sha256:" + "1" * 64}],
        "edits": [{"path": ["tables", 1, "rows", 0, "cells", 2], "before": "0803100006", "after": "08031000006"}],
    }
    normalized, audit = apply_reviewed_observation_fields(outcome, binding=binding, corrections=[rule])
    assert outcome == before and audit == [rule]
    assert normalized["tables"][1]["rows"][0]["cells"][2] == "08031000006"
    binding["page"] = 50
    with pytest.raises(ValueError, match="binding"):
        apply_reviewed_observation_fields(outcome, binding=binding, corrections=[rule])
