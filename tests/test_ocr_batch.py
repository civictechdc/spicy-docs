"""Batch qualification retains asynchronous failures and replays ordinary extraction semantics."""

import copy
import hashlib
import json
from pathlib import Path

import httpx
import pymupdf
import pytest

from spicy_docs.extraction import DefaultReader, ExtractionError
from spicy_docs.extraction.gemini import Gemini, GeminiClient
from spicy_docs.transport.credentials import CredentialRefusedError
from tools.analysis.ocr_remote import attach, collect, prepare, submit


def response(text):
    return {"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": text}]}}]}


@pytest.fixture
def planned(tmp_path):
    with pymupdf.open() as pdf:
        for value in ("1.00", "2.00"):
            pdf.new_page(width=200, height=100).insert_text((20, 40), value)
        source = pdf.tobytes()
    path = tmp_path / "source.pdf"
    path.write_bytes(source)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "scope": "Synthetic batch lifecycle and exact declared amount phrases only",
                "cases": [
                    {
                        "id": "money",
                        "source": path.name,
                        "sha256": hashlib.sha256(source).hexdigest(),
                        "media_type": "application/pdf",
                        "split": "development",
                        "review": "Constructed fixture",
                        "whole_document": True,
                        "pages": [{"page": 1, "required": ["1.00"]}, {"page": 2, "required": ["2.00"]}],
                    }
                ],
            }
        )
    )
    output = tmp_path / "batch"
    result = prepare(manifest, output, model="test-model", prompt="Read the amounts", dpi=72)
    assert result["model_calls"] == 0 and result["requests"] == 2
    return manifest, output


class Provider:
    def __init__(self, *, state="BATCH_STATE_SUCCEEDED", change=None):
        self.submitted, self.polls = [], []
        self.state, self.change = state, change

    def submit_batch(self, model, body):
        self.submitted.append((model, copy.deepcopy(body)))
        return {"name": "batches/example", "metadata": {"state": "BATCH_STATE_PENDING"}}

    def get_batch(self, name):
        self.polls.append(name)
        model, body = self.submitted[0]
        requests = body["batch"]["inputConfig"]["requests"]["requests"]
        items = [
            {"metadata": item["metadata"], "response": response(f"{index + 1}.00")}
            for index, item in enumerate(requests)
        ]
        if self.change:
            self.change(items)
        result = {
            "name": name,
            "metadata": {
                "state": self.state,
                "model": "models/" + model,
                "displayName": body["batch"]["displayName"],
                "batchStats": {"requestCount": str(len(requests))},
            },
        }
        if self.state == "BATCH_STATE_SUCCEEDED":
            result.update(done=True, response={"inlinedResponses": {"inlinedResponses": items}})
        elif self.state == "BATCH_STATE_FAILED":
            result.update(done=True, error={"code": 13, "message": "provider job failed"})
        return result


@pytest.mark.parametrize("structured", [False, True])
def test_prepared_request_is_exactly_the_ordinary_recognizer_request(planned, structured):
    manifest, _ = planned
    source = (manifest.parent / "source.pdf").read_bytes()
    schema = {"type": "object", "properties": {"amount": {"type": "string"}}, "required": ["amount"]}

    class RecordingClient:
        def generate(self, model, body):
            self.body = body
            return response('{"amount":"1.00"}' if structured else "1.00")

    client = RecordingClient()
    engine = Gemini(
        client,
        model="test-model",
        mode="structured" if structured else "single",
        prompt="Read amounts",
        outcome_schema=schema if structured else None,
    )
    with DefaultReader(dpi=72).open(source, "application/pdf") as document:
        raster = document.page(1).render()
        prepared = engine.prepare_request(raster)
        assert not hasattr(client, "body")
        observation = engine.recognize(raster)
    assert prepared == client.body == observation.raw["calls"][0]["request"]


def test_pending_resume_never_resubmits_and_out_of_order_results_use_exact_keys(planned):
    _, output = planned
    client = Provider(state="BATCH_STATE_RUNNING", change=lambda items: items.reverse())
    assert submit(output, client)["status"] == "submitted"
    assert submit(output, client)["status"] == "submitted"
    pending = collect(output, client)
    assert pending["status"] == "pending" and pending["returned_responses"] == 0
    assert not list(output.glob("qualification-*"))
    client.state = "BATCH_STATE_SUCCEEDED"
    result = collect(output, client)
    assert result["status"] == "passed" and result["returned_responses"] == 2
    assert len(client.submitted) == 1 and len(client.polls) == 2
    report = json.loads(Path(result["qualification"]["path"]).read_text())
    assert report["passed"] and report["backend"] == "gemini-batch"
    evidence = json.loads((output / next(output.glob("qualification-*")).name / "money.json").read_text())
    assert [page["content"]["observations"][0]["raw"]["calls"][0]["response"] for page in evidence["pages"]] == [
        response("1.00"),
        response("2.00"),
    ]


@pytest.mark.parametrize(
    "change,counts",
    [
        (lambda items: items.pop(), (1, 0, 1)),
        (
            lambda items: items.__setitem__(
                0, {"metadata": items[0]["metadata"], "error": {"code": 429, "message": "busy"}}
            ),
            (1, 1, 0),
        ),
        (lambda items: items[0]["response"]["candidates"][0].update(finishReason="MAX_TOKENS"), (2, 0, 0)),
        (lambda items: items[0]["response"]["candidates"][0]["content"]["parts"][0].update(text="9.00"), (2, 0, 0)),
    ],
)
def test_partial_error_truncation_and_wrong_answer_never_qualify(planned, change, counts):
    _, output = planned
    client = Provider(change=change)
    submit(output, client)
    result = collect(output, client)
    assert result["status"] == "failed"
    assert tuple(result[key] for key in ("returned_responses", "returned_errors", "missing_results")) == counts
    assert result["new_submissions"] == 0 and len(client.submitted) == 1
    assert len(list(output.glob("poll-*.json"))) == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda items: items.append(copy.deepcopy(items[0])),
        lambda items: items[0]["metadata"].update(key="foreign-page"),
        lambda items: items[0]["metadata"].update(request_sha256="0" * 64),
        lambda items: items[0].update(error={"code": 13}),
    ],
)
def test_identity_conflicts_refuse_but_retain_the_actual_operation(planned, change):
    _, output = planned
    client = Provider(change=change)
    submit(output, client)
    with pytest.raises(ValueError, match="identity|exactly one"):
        collect(output, client)
    assert len(list(output.glob("poll-*.json"))) == 1
    assert not list(output.glob("qualification-*"))


def test_global_failure_remains_missing_output_not_an_empty_success(planned):
    _, output = planned
    client = Provider(state="BATCH_STATE_FAILED")
    submit(output, client)
    result = collect(output, client)
    assert result["status"] == "failed" and result["missing_results"] == 2
    assert result["returned_responses"] == result["returned_errors"] == 0


def test_ambiguous_submission_requires_explicit_verified_attachment(planned):
    _, output = planned

    class LostReply(Provider):
        def submit_batch(self, model, body):
            super().submit_batch(model, body)
            raise ExtractionError("response lost after submission")

    client = LostReply()
    with pytest.raises(ExtractionError, match="lost"):
        submit(output, client)
    with pytest.raises(ValueError, match="unresolved"):
        submit(output, client)
    assert len(client.submitted) == 1
    attach(output, client, 0, "batches/example")
    assert submit(output, client)["status"] == "submitted"
    assert collect(output, client)["status"] == "passed"
    assert len(client.submitted) == 1
    assert (output / "submission-error-00000.json").exists()


def test_changed_prepared_request_is_refused_before_submission(planned):
    _, output = planned
    path = output / "batch-00000.json"
    path.write_bytes(path.read_bytes() + b" ")
    client = Provider()
    with pytest.raises(ValueError, match="changed"):
        submit(output, client)
    assert client.submitted == []


@pytest.mark.parametrize("operation", ["submit", "get", "cancel"])
def test_batch_transport_reuses_credential_refusal_and_scrubbing(operation):
    key = "secret-batch-key-123456"
    calls = []

    def answer(request):
        calls.append(request)
        return httpx.Response(403, text=f"{key} https://example.test/?api_key=unrelated-secret")

    with (
        httpx.Client(transport=httpx.MockTransport(answer)) as http,
        GeminiClient(api_key=key, http_client=http) as client,
        pytest.raises(CredentialRefusedError) as caught,
    ):
        if operation == "submit":
            client.submit_batch("test-model", {"batch": {}})
        elif operation == "get":
            client.get_batch("batches/example")
        else:
            client.cancel_batch("batches/example")
    assert len(calls) == 1
    assert key not in caught.value.details and "unrelated-secret" not in caught.value.details
    assert calls[0].url.host == "generativelanguage.googleapis.com"


@pytest.mark.parametrize("name", ["../files/secret", "https://example.test/job", "batches/a?key=secret"])
def test_remote_job_names_cannot_redirect_the_client(name):
    with GeminiClient(api_key="secret-batch-key") as client, pytest.raises(ValueError, match="batch name"):
        client.get_batch(name)


def openai_response(text):
    return {
        "status": "completed",
        "service_tier": "flex",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": text}],
            }
        ],
    }


class OpenAIProvider:
    def __init__(self, *, state="completed", change=None, lost_upload=False, lost_submission=False):
        self.state, self.change = state, change
        self.uploads, self.submitted, self.polls, self.downloads = [], [], [], []
        self.lost_upload, self.lost_submission = lost_upload, lost_submission

    def upload_batch(self, data):
        self.uploads.append(data)
        if self.lost_upload:
            raise ExtractionError("upload reply lost")
        return {"id": "file-input"}

    def submit_batch(self, file_id, metadata):
        self.submitted.append((file_id, metadata))
        if self.lost_submission:
            raise ExtractionError("batch reply lost")
        return self.operation("batch_example")

    def operation(self, name):
        return {
            "id": name,
            "status": self.state,
            "endpoint": "/v1/responses",
            "completion_window": "24h",
            "input_file_id": self.submitted[0][0],
            "metadata": self.submitted[0][1],
            "request_counts": {"total": 2},
            "output_file_id": "file-output" if self.state == "completed" else None,
        }

    def get_batch(self, name):
        self.polls.append(name)
        return self.operation(name)

    def file_content(self, name):
        self.downloads.append(name)
        if name == "file-input":
            return self.uploads[0]
        requests = [json.loads(line) for line in self.uploads[0].splitlines()]
        items = [
            {
                "custom_id": item["custom_id"],
                "response": {"status_code": 200, "request_id": f"request-{i}", "body": openai_response(f"{i + 1}.00")},
                "error": None,
            }
            for i, item in enumerate(requests)
        ]
        if self.change:
            self.change(items)
        return b"".join(json.dumps(item).encode() + b"\n" for item in reversed(items))


def openai_plan(planned, *, mode="batch"):
    manifest, old = planned
    output = old.parent / "openai"
    prepare(manifest, output, provider="openai", execution_mode=mode, model="test-model", prompt="Read", dpi=72)
    return output


def test_openai_upload_submit_pending_collect_and_cache_never_repeat_inference(planned):
    output = openai_plan(planned)
    client = OpenAIProvider(state="in_progress")
    submit(output, client)
    submit(output, client)
    assert len(client.uploads) == len(client.submitted) == 1
    assert collect(output, client)["status"] == "pending"
    client.state = "completed"
    result = collect(output, client)
    assert result["status"] == "passed" and result["returned_responses"] == 2
    assert collect(output, client) == result
    assert len(client.polls) == 2 and client.downloads == ["file-output"]


@pytest.mark.parametrize(
    "change,counts",
    [
        (lambda items: items.pop(), (1, 0, 1)),
        (lambda items: items[0].update(response=None, error={"code": "batch_expired"}), (1, 1, 0)),
        (lambda items: items[0]["response"].update(status_code=429), (1, 1, 0)),
        (lambda items: items[0]["response"]["body"].update(status="incomplete"), (2, 0, 0)),
        (lambda items: items[0]["response"]["body"]["output"][0]["content"][0].update(text="9.00"), (2, 0, 0)),
    ],
)
def test_openai_failed_expired_incomplete_and_wrong_responses_are_not_empty_success(planned, change, counts):
    output, client = openai_plan(planned), OpenAIProvider(change=change)
    submit(output, client)
    result = collect(output, client)
    assert result["status"] == "failed"
    assert tuple(result[k] for k in ("returned_responses", "returned_errors", "missing_results")) == counts
    assert list(output.glob("result-*.jsonl"))


@pytest.mark.parametrize(
    "change",
    [
        lambda items: items.append(items[0]),
        lambda items: items[0].update(custom_id="foreign"),
        lambda items: items[0].update(error={"code": "conflict"}),
    ],
)
def test_openai_identity_conflicts_retain_files_and_refuse(planned, change):
    output, client = openai_plan(planned), OpenAIProvider(change=change)
    submit(output, client)
    with pytest.raises(ValueError, match="identity|exactly one"):
        collect(output, client)
    assert list(output.glob("result-*.jsonl")) and not (output / "completion.json").exists()


@pytest.mark.parametrize("lost", ["upload", "submission"])
def test_openai_uncertain_remote_writes_require_verified_attachment(planned, lost):
    output = openai_plan(planned)
    client = OpenAIProvider(lost_upload=lost == "upload", lost_submission=lost == "submission")
    with pytest.raises(ExtractionError, match="lost"):
        submit(output, client)
    with pytest.raises(ValueError, match="unresolved"):
        submit(output, client)
    if lost == "upload":
        attach(output, client, 0, "file-input", file=True)
        client.lost_upload = False
        submit(output, client)
    else:
        attach(output, client, 0, "batch_example")
    assert collect(output, client)["status"] == "passed"
    assert len(client.uploads) == len(client.submitted) == 1


@pytest.mark.parametrize("provider", ["gemini", "openai"])
@pytest.mark.parametrize("mode", ["standard", "flex"])
def test_online_modes_use_frozen_requests_and_resume_without_repeat(planned, provider, mode):
    from tools.analysis.ocr_remote import run

    manifest, old = planned
    output = old.parent / "online"
    prepare(manifest, output, provider=provider, execution_mode=mode, model="test-model", prompt="Read", dpi=72)
    calls = []

    class Online:
        def generate(self, model, body):
            calls.append(copy.deepcopy(body))
            field = "service_tier" if provider == "openai" else "serviceTier"
            assert body[field] == ("flex" if mode == "flex" else "default" if provider == "openai" else "standard")
            return (openai_response if provider == "openai" else response)(f"{len(calls)}.00")

    result = run(output, Online())
    assert result["status"] == "passed"
    assert run(output, Online()) == result and len(calls) == 2


def test_flex_capacity_refusal_is_retained_without_standard_fallback(planned):
    from tools.analysis.ocr_remote import run

    output = openai_plan(planned, mode="flex")
    calls = []

    class Busy:
        def generate(self, model, body):
            calls.append(body)
            raise ExtractionError("OpenAI HTTP 429", details={"error": "resource_unavailable"})

    result = run(output, Busy())
    assert result["status"] == "failed" and result["returned_errors"] == 2
    assert all(body["service_tier"] == "flex" for body in calls)
    assert run(output, Busy()) == result and len(calls) == 2


@pytest.mark.parametrize("command", ["remote", "batch"])
def test_official_command_dispatches_and_prepares_without_credentials(planned, command, capsys):
    from tools.analysis.ocr_qualification import main

    manifest, old = planned
    output = old.parent / "command-output"
    assert (
        main(
            [
                command,
                "prepare",
                str(manifest),
                str(output),
                "--provider",
                "openai",
                "--model",
                "test-model",
                "--execution-mode",
                "flex",
                "--dpi",
                "72",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "prepared"
    plan = json.loads((output / "plan.json").read_bytes())
    assert plan["provider"] == "openai" and plan["execution_mode"] == "flex"


def test_poll_transport_failure_is_retained_and_does_not_submit_again(planned):
    _, output = planned

    class Failure(Provider):
        def get_batch(self, name):
            raise ExtractionError("HTTP 503", details="busy")

    client = Failure()
    submit(output, client)
    with pytest.raises(ExtractionError, match="503"):
        collect(output, client)
    assert len(client.submitted) == 1 and list(output.glob("poll-error-*.json"))
    assert not (output / "completion.json").exists()


def test_online_resume_and_completed_cache_reject_swapped_response_receipts(planned):
    from tools.analysis.ocr_remote import run

    output = openai_plan(planned, mode="flex")

    class Online:
        def __init__(self):
            self.calls = 0

        def generate(self, model, body):
            self.calls += 1
            return openai_response(f"{self.calls}.00")

    client = Online()
    assert run(output, client)["status"] == "passed"
    first, second = output / "response-pin-00000.json", output / "response-pin-00001.json"
    first.write_bytes(second.read_bytes())
    with pytest.raises(ValueError, match="response path"):
        run(output, client)
    assert client.calls == 2


def test_online_resume_rejects_response_content_bound_to_a_different_request(planned):
    from tools.analysis.ocr_remote import pin, run

    output = openai_plan(planned, mode="flex")

    class Online:
        def __init__(self):
            self.calls = 0

        def generate(self, model, body):
            self.calls += 1
            if self.calls == 2:
                raise KeyboardInterrupt
            return openai_response("1.00")

    client = Online()
    with pytest.raises(KeyboardInterrupt):
        run(output, client)
    path = output / "response-00000.json"
    content = json.loads(path.read_bytes())
    content["request"]["request_sha256"] = "0" * 64
    path.write_text(json.dumps(content))
    (output / "response-pin-00000.json").write_text(json.dumps(pin(path)))
    with pytest.raises(ValueError, match="response identity"):
        run(output, client)
    assert client.calls == 2
