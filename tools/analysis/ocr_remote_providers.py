"""Provider-specific batch formats behind the shared OCR qualification lifecycle."""

import hashlib
import json
import re

from spicy_docs.extraction._structured import _strict_json


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _custom_id(metadata):
    return hashlib.sha256(encoded(metadata)).hexdigest()


class GeminiBatch:
    terminal = frozenset(
        {"BATCH_STATE_SUCCEEDED", "BATCH_STATE_FAILED", "BATCH_STATE_CANCELLED", "BATCH_STATE_EXPIRED"}
    )
    pending = frozenset({"BATCH_STATE_UNSPECIFIED", "BATCH_STATE_PENDING", "BATCH_STATE_RUNNING"})
    success = "BATCH_STATE_SUCCEEDED"
    suffix = "json"

    def input_bytes(self, display_name, requests):
        return encoded({"batch": {"displayName": display_name, "inputConfig": {"requests": {"requests": requests}}}})

    def requests(self, data):
        return _strict_json(data)["batch"]["inputConfig"]["requests"]["requests"]

    def name(self, operation):
        name = operation.get("name", "")
        if not isinstance(name, str) or not re.fullmatch(r"batches/[A-Za-z0-9_-]+", name):
            raise ValueError("Provider did not return a valid batch operation name")
        return name

    def state(self, operation):
        return operation.get("metadata", {}).get("state")

    def validate(self, operation, job, plan, submission):
        metadata = operation.get("metadata", {})
        if (
            self.name(operation) != submission["name"]
            or metadata.get("displayName") != job["display_name"]
            or metadata.get("model") != "models/" + plan["configuration"]["model"]
            or str(metadata.get("batchStats", {}).get("requestCount")) != str(len(job["keys"]))
        ):
            raise ValueError("Existing job differs from the prepared batch identity or request count")

    def submit(self, client, job, plan, data, upload=None):
        return client.submit_batch(plan["configuration"]["model"], _strict_json(data))

    def results(self, operation, job, expected, client, capture):
        output = operation.get("response", operation.get("metadata", {}).get("output", {}))
        items = output.get("inlinedResponses", {}).get("inlinedResponses", [])
        if output.get("responsesFile"):
            raise ValueError("Prepared inline batch unexpectedly returned a file result")
        if not isinstance(items, list):
            raise TypeError("Provider returned malformed batch results")
        found = {}
        for item in items:
            metadata = item.get("metadata", {})
            key = metadata.get("key")
            if key not in job["keys"] or key in found or metadata != expected[key]:
                raise ValueError("Batch response has an unknown, duplicated or changed request identity")
            if ("response" in item) == ("error" in item):
                raise ValueError("Batch item requires exactly one response or error")
            found[key] = item
        return found


class OpenAIBatch:
    terminal = frozenset({"completed", "failed", "expired", "cancelled"})
    pending = frozenset({"validating", "in_progress", "finalizing", "cancelling"})
    success = "completed"
    suffix = "jsonl"

    def input_bytes(self, display_name, requests):
        return b"".join(
            encoded(
                {
                    "custom_id": _custom_id(item["metadata"]),
                    "method": "POST",
                    "url": "/v1/responses",
                    "body": item["request"],
                }
            )
            + b"\n"
            for item in requests
        )

    def requests(self, data):
        return [
            {"custom_id": item["custom_id"], "request": item["body"]}
            for line in data.splitlines()
            if line.strip()
            for item in [_strict_json(line)]
        ]

    def name(self, operation):
        name = operation.get("id", "")
        if not isinstance(name, str) or not re.fullmatch(r"batch_[A-Za-z0-9_-]+", name):
            raise ValueError("Provider did not return a valid batch operation id")
        return name

    def state(self, operation):
        return operation.get("status")

    def validate(self, operation, job, plan, submission):
        if (
            self.name(operation) != submission["name"]
            or operation.get("endpoint") != "/v1/responses"
            or operation.get("completion_window") != "24h"
            or operation.get("input_file_id") != submission["file_id"]
            or operation.get("metadata") != self.metadata(job)
        ):
            raise ValueError("Existing job differs from the prepared batch identity")
        # The provider initializes counts to zero while validating the input file.
        counts = operation.get("request_counts", {})
        if (
            self.state(operation) in self.terminal
            and self.state(operation) != "failed"
            and counts.get("total") != len(job["keys"])
        ):
            raise ValueError("Provider request count differs from the prepared batch")

    def metadata(self, job):
        return {"display_name": job["display_name"], "input_sha256": job["input"]["sha256"]}

    def submit(self, client, job, plan, data, upload=None):
        return client.submit_batch(upload["file_id"], self.metadata(job))

    def results(self, operation, job, expected, client, capture):
        ids = {_custom_id(expected[key]): key for key in job["keys"]}
        found = {}
        for field in ("output_file_id", "error_file_id"):
            name = operation.get(field)
            if not name:
                continue
            data = client.file_content(name)
            capture(name, data)  # Preserve even malformed, duplicated or unrecognized output.
            for line in data.splitlines():
                if not line.strip():
                    continue
                item = _strict_json(line)
                key = ids.get(item.get("custom_id"))
                if key is None or key in found:
                    raise ValueError("Batch response has an unknown or duplicated request identity")
                response, error = item.get("response"), item.get("error")
                if (response is None) == (error is None):
                    raise ValueError("Batch item requires exactly one response or error")
                if error is not None:
                    found[key] = {"error": error}
                elif not isinstance(response, dict) or response.get("status_code") != 200:
                    found[key] = {"error": response}
                elif not isinstance(response.get("body"), dict):
                    raise ValueError("Batch response has no response body")
                else:
                    found[key] = {
                        "response": response["body"],
                        "transport": {"status_code": response["status_code"], "request_id": response.get("request_id")},
                    }
        return found


def protocol(plan):
    return {"gemini": GeminiBatch, "openai": OpenAIBatch}[plan["provider"]]()
