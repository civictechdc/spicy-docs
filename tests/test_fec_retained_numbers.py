"""FEC identifiers retain exact digits across the artifact JSON number boundary."""

import hashlib
import io
from decimal import Decimal

from spicy_docs.sources.fec.document_profile import FEC_DOCUMENT_PROFILE, document_scope
from spicy_docs.sources.fec.retained import decimal_strings


def test_exact_numbers_preserve_safe_integers_booleans_and_decimal_scale():
    native = {
        "safe": [-(2**53 - 1), 0, 2**53 - 1],
        "large": [-(2**53), 2**53, 20260930000000000001],
        "nested": {"amount": Decimal("1.2300"), "flags": [True, False, None]},
    }
    result = decimal_strings(native)
    assert result == {
        "safe": [-(2**53 - 1), 0, 2**53 - 1],
        "large": ["-9007199254740992", "9007199254740992", "20260930000000000001"],
        "nested": {"amount": "1.2300", "flags": [True, False, None]},
    }
    assert all(type(value) is int for value in result["safe"])
    assert type(result["nested"]["flags"][0]) is bool
    assert native["large"][2] == 20260930000000000001


def test_api_response_with_large_identifiers_passes_artifact_validation():
    raw = b'{"results":[{"link_id":20260930000000000001,"is_individual":true,"amount":1.2300}],"pagination":{"page":1,"pages":1,"count":1,"per_page":1}}'
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    scope = document_scope(
        {
            "requestUrl": "https://api.open.fec.gov/v1/schedules/schedule_c/?page=1&per_page=1",
            "observedAt": "2026-09-30T00:00:00Z",
            "responseSha256": digest,
            "byteSize": len(raw),
            "representation": "opaque",
        },
        format="api-json",
        api_mode="page",
    )
    assert FEC_DOCUMENT_PROFILE.parse_file_stream is not None
    pages = list(
        FEC_DOCUMENT_PROFILE.parse_file_stream(
            io.BytesIO(raw),
            query_scope=scope,
            request_key="fec-rows://page/0",
            evidence_ref=digest,
            byte_size=len(raw),
            media_type="application/octet-stream",
        )
    )
    assert pages[-1]["terminal"]
    records = [row["record"] for page in pages for row in page["results"]]
    fields = {row["field"]: row["value"] for row in records if row["kind"] == "api-response-field"}
    assert fields["results"] == [{"link_id": "20260930000000000001", "is_individual": True, "amount": "1.2300"}]
    observation = next(row for row in records if row["kind"] == "api-record-observation")
    assert observation["metadata"]["link_id"] == "20260930000000000001"
    assert observation["query_completeness"] == "not-asserted"
