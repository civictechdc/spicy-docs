"""Pinned API observations paginate records without duplicating their full array."""

import hashlib
import json
from io import BytesIO

import pytest
from rulespec_artifacts import canonical_json_bytes

from spicy_docs.sources.fec.document_profile import FEC_DOCUMENT_PROFILE, document_scope
from spicy_docs.sources.fec.row_profile import MAX_PAGE_BYTES


@pytest.mark.parametrize("mode,field,count", [("page", "results", 120), ("docs", "docs", 120), ("legal", "murs", 20)])
def test_large_response_is_split_into_bounded_record_observations(mode, field, count):
    # Every entry fits a page; their complete array deliberately does not.
    entries = [{"id": i, "text": "x" * (70_000 if mode == "legal" else 10_000)} for i in range(count)]
    value = {field: entries, "publisher_note": "literal"}
    if mode == "page":
        value["pagination"] = {"page": 1, "pages": 1, "count": count, "per_page": count}
    elif mode == "legal":
        value["total_murs"] = count
    raw = json.dumps(value).encode()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    scope = document_scope(
        {
            "requestUrl": "https://api.open.fec.gov/v1/example/?page=1",
            "responseSha256": digest,
            "byteSize": len(raw),
            "observedAt": "2026-10-03T00:00:00Z",
            "representation": "opaque",
        },
        format="api-json",
        api_mode=mode,
        max_records_per_page=7,
    )
    assert len(raw) > MAX_PAGE_BYTES
    pages = list(
        FEC_DOCUMENT_PROFILE.parse_file_stream(
            BytesIO(raw),
            query_scope=scope,
            request_key="fec-rows://page/0",
            evidence_ref=digest,
            byte_size=len(raw),
            media_type="application/octet-stream",
        )
    )
    assert len(pages) > 1
    assert all(len(canonical_json_bytes(page)) <= MAX_PAGE_BYTES for page in pages)
    records = [row["record"] for page in pages for row in page["results"]]
    observations = [row for row in records if row["kind"] == "api-record-observation"]
    controls = {row["field"]: row["value"] for row in records if row["kind"] == "api-response-field"}
    assert len(observations) == count
    assert field not in controls
    assert controls == {name: item for name, item in value.items() if name != field}
    assert [row["source"]["pointer"] for row in observations] == [f"/{field}/{i}" for i in range(count)]
    assert all(row["source"]["sha256"] == digest for row in observations)
    assert [row["embedded_bodies"][0]["text"] for row in observations] == [row["text"] for row in entries]
