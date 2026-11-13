"""Bounded geocoder controls, exact release replay and source precision."""

import json
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.reading.evidence_zip import deterministic_zip_entry
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.census_geocoder import (
    BENCHMARK,
    VINTAGE,
    GeocoderAcquirer,
    GeocoderError,
    GeocoderSelection,
    lookup_record,
)
from spicy_docs.sources.census_geocoder_profile import GEOCODER_PROFILE, geocoder_scope, retained_page
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.captured import CapturedBodyResponse, attached_capture
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

NOW = datetime(2026, 11, 13, tzinfo=UTC)


def sample(kind="onelineaddress"):
    selection = GeocoderSelection(
        kind,
        BENCHMARK,
        VINTAGE,
        **(
            {"address": "2180 Milvia St, Berkeley, CA 94704"}
            if kind == "onelineaddress"
            else {"x": "-122.272950123456789", "y": "37.870020123456789"}
        ),
    )
    geo = {
        "Counties": [
            {"STATE": "06", "COUNTY": "001", "GEOID": "06001", "NAME": "Alameda County", "unknown": [None, "", 0]}
        ],
        "Census Blocks": [
            {"STATE": "06", "COUNTY": "001", "TRACT": "422400", "BLOCK": "1001", "GEOID": "060014224001001"}
        ],
    }
    original = {
        "benchmark": {"benchmarkName": BENCHMARK, "id": "2020"},
        "vintage": {"vintageName": VINTAGE, "id": "2020"},
    }
    if kind == "onelineaddress":
        original["address"] = {"address": selection.address}
        result = {
            "input": original,
            "addressMatches": [
                {
                    "matchedAddress": "SYNTHETIC ADDRESS",
                    "coordinates": {"x": -122.27295, "y": 37.87002},
                    "geographies": geo,
                }
            ],
        }
        raw = json.dumps({"result": result}).replace("-122.27295", "-122.272950123456789000").encode()
    else:
        result = {"input": original | {"location": {"x": -122.27295, "y": 37.87002}}, "geographies": geo}
        raw = (
            json.dumps({"result": result}).replace("-122.27295", selection.x).replace("37.87002", selection.y).encode()
        )
    capture = CapturedBodyResponse(selection.url, selection.url, 200, "application/json", NOW.isoformat(), raw)
    return selection, capture


def change(capture, fn):
    obj = json.loads(capture.body)
    fn(obj["result"])
    return replace(capture, body=json.dumps(obj).encode())


def publish(tmp_path, selection, capture):
    store = LocalSourceNativeBlobStore(tmp_path / "blobs")
    page = retained_page(selection, capture)
    result = SourceNativeReleasePublisher(GEOCODER_PROFILE, blob_store=store, clock=lambda: NOW).publish(
        [page],
        destination=tmp_path / "release",
        build=SourceNativeReleaseBuild(
            query_scope=geocoder_scope(selection, capture),
            producer=PRODUCER,
            started_at=NOW.isoformat().replace("+00:00", "Z"),
        ),
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(result.root),
        blob_source=store,
        profile=GEOCODER_PROFILE,
        expected_pin=result.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


@pytest.mark.parametrize("kind", ["onelineaddress", "coordinates"])
def test_exact_original_input_precision_codes_and_release_replay(tmp_path, kind):
    selection, capture = sample(kind)
    record = lookup_record(selection, capture)
    assert record["outcome"] == "matched"
    assert record["selection"]["x"] == selection.x
    assert record["candidates"][0]["x"] == ("-122.272950123456789000" if kind == "onelineaddress" else selection.x)
    assert record["response_json"].encode() == capture.body
    reader = publish(tmp_path, selection, capture)
    (item,) = reader.iter_records()
    assert item["record"] == record
    assert (
        reader.read_evidence(next(reader.iter_record_evidence())["evidenceBlobRef"])
        == retained_page(selection, capture).response_bytes
    )


@pytest.mark.parametrize("kind", ["onelineaddress", "coordinates"])
def test_native_empty_result_is_unmatched_not_source_absence(tmp_path, kind):
    selection, capture = sample(kind)
    capture = change(
        capture,
        lambda r: r.update(
            **({"addressMatches": []} if kind == "onelineaddress" else {"geographies": {"Counties": []}})
        ),
    )
    if kind == "coordinates":
        selection = replace(selection, x="-122.27295", y="37.87002")
        capture = change(capture, lambda r: r["input"].update(location={"x": -122.27295, "y": 37.87002}))
        capture = replace(capture, requested_url=selection.url, resolved_url=selection.url)
    reader = publish(tmp_path, selection, capture)
    (row,) = reader.iter_records()
    assert row["record"]["outcome"] == "unmatched"
    assert row["record"]["candidates"] == []


def test_ambiguous_candidates_survive_without_selecting_first(tmp_path):
    selection, capture = sample()
    capture = change(capture, lambda r: r["addressMatches"].append(deepcopy(r["addressMatches"][0])))
    (row,) = publish(tmp_path, selection, capture).iter_records()
    assert row["record"]["outcome"] == "ambiguous"
    assert len(row["record"]["candidates"]) == 2


@pytest.mark.parametrize("bad", [None, "", "not-a-coordinate", True, 181])
def test_coordinate_conversion_failures_remain_explicit(tmp_path, bad):
    selection, capture = sample()
    capture = change(capture, lambda r: r["addressMatches"][0]["coordinates"].update(x=bad))
    (row,) = publish(tmp_path, selection, capture).iter_records()
    assert row["record"]["outcome"] == "conversion_failed"
    assert row["record"]["candidates"] == []
    assert row["record"]["response_json"].encode() == capture.body


@pytest.mark.parametrize(
    "defect", ["benchmark", "vintage", "input", "missing", "integer-code", "no-geographies", "null-layer"]
)
def test_incomplete_mismatched_and_nonliteral_responses_refuse(defect):
    selection, capture = sample()

    def mutate(r):
        if defect in {"benchmark", "vintage"}:
            r["input"][defect][defect + "Name"] = "Current"
        elif defect == "input":
            r["input"]["address"]["address"] = "another address"
        elif defect == "missing":
            r.pop("addressMatches")
        elif defect == "integer-code":
            r["addressMatches"][0]["geographies"]["Counties"][0]["STATE"] = 6
        elif defect == "no-geographies":
            r["addressMatches"][0].pop("geographies")
        else:
            r["addressMatches"][0]["geographies"]["Counties"] = None

    actual = lookup_record(selection, change(capture, mutate))
    assert actual["outcome"] == "refused" and actual["reason"]
    assert actual["candidates"] == []


def test_duplicate_keys_and_html_are_refusals():
    selection, capture = sample()
    for raw in (b'{"result": {}, "result": {}}', b"<html>challenge</html>"):
        row = lookup_record(selection, replace(capture, body=raw))
        assert row["outcome"] == "refused" and row["response_json"].encode() == raw
    with pytest.raises(GeocoderError, match="URL"):
        lookup_record(selection, replace(capture, resolved_url="https://example.test"))


def test_coordinate_echo_rounding_is_not_silently_accepted():
    selection, capture = sample("coordinates")
    capture = change(capture, lambda r: r["input"]["location"].update(x=-122.27295))
    assert lookup_record(selection, capture)["outcome"] == "refused"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": "onelineaddress", "address": "94704"},
        {"kind": "addressbatch", "address": "1 Main St"},
        {"kind": "coordinates", "x": -122.2, "y": "37.0"},
        {"kind": "coordinates", "x": "NaN", "y": "37.0"},
        {"kind": "coordinates", "x": "181", "y": "37.0"},
    ],
)
def test_unsupported_inputs_never_dispatch(kwargs):
    with pytest.raises(GeocoderError):
        GeocoderSelection(benchmark=BENCHMARK, vintage=VINTAGE, **kwargs)
    with pytest.raises(GeocoderError):
        GeocoderSelection("coordinates", "Public_AR_Current", "Current_Current", x="0", y="0")


def test_acquirer_retains_complete_response_and_refusal():
    selection, capture = sample()
    for status in (200, 400):
        saved, sent = [], []

        def serve(request, *, sent=sent, status=status):
            sent.append(request)
            return httpx.Response(
                status, stream=httpx.ByteStream(capture.body), headers={"Content-Type": "application/json"}
            )

        with GeocoderAcquirer(transport=httpx.MockTransport(serve), clock=lambda: NOW) as client:
            if status == 200:
                record, actual = client.acquire(selection, retain=saved.append)
                assert record["outcome"] == "matched" and saved == [actual]
            else:
                with pytest.raises(GeocoderError) as error:
                    client.acquire(selection, retain=saved.append)
                assert attached_capture(error.value) is not None
                assert saved[0].body == capture.body
        assert len(sent) == 1


def test_changed_bundle_and_extra_member_refuse():
    selection, capture = sample()
    page = retained_page(selection, capture)
    with ZipFile(BytesIO(page.response_bytes)) as archive:
        members = [(i.filename, archive.read(i)) for i in archive.infolist()]
    for changed in ([(n, b"{}" if n == "response.json" else b) for n, b in members], members + [("extra", b"x")]):
        out = BytesIO()
        with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
            for name, body in changed:
                archive.writestr(deterministic_zip_entry(name), body)
        with pytest.raises(GeocoderError):
            GEOCODER_PROFILE.parse_page_response(out.getvalue())


def test_transport_failure_never_becomes_unmatched():
    from spicy_docs.transport.http import RetryableHTTPStatusError

    selection, _ = sample()
    saved = []
    with GeocoderAcquirer(transport=httpx.MockTransport(lambda request: httpx.Response(503))) as client:
        with pytest.raises(RetryableHTTPStatusError):
            client.acquire(selection, retain=saved.append)
        assert client.request_count == 1
    assert saved == []


def test_retained_http_refusal_replays_as_refused_outcome(tmp_path):
    selection, capture = sample()
    capture = replace(capture, status_code=400, body=b'{"errors":["unsupported request"]}')
    (row,) = publish(tmp_path, selection, capture).iter_records()
    assert row["record"]["outcome"] == "refused"
    assert row["record"]["reason"] == "http_status_400"
    assert row["record"]["candidates"] == []


def test_conflicting_geoid_components_refuse_assignment():
    selection, capture = sample()
    capture = change(capture, lambda r: r["addressMatches"][0]["geographies"]["Counties"][0].update(GEOID="06003"))
    row = lookup_record(selection, capture)
    assert row["outcome"] == "refused"
    assert "GEOID" in row["reason"]


def test_decimal_bounds_do_not_round_an_outside_value_to_the_boundary():
    with pytest.raises(GeocoderError, match="bounds"):
        GeocoderSelection("coordinates", BENCHMARK, VINTAGE, x="180.0000000000000000000000000001", y="0")
    selection, capture = sample()
    capture = replace(
        capture, body=capture.body.replace(b"-122.272950123456789000", b"180.0000000000000000000000000001")
    )
    assert lookup_record(selection, capture)["outcome"] == "conversion_failed"


@pytest.mark.parametrize("kind", ["onelineaddress", "coordinates"])
def test_multiple_territorial_memberships_remain_ambiguous(kind):
    selection, capture = sample(kind)
    if kind == "coordinates":
        selection = replace(selection, x="-122.27295", y="37.87002")
        capture = replace(capture, requested_url=selection.url, resolved_url=selection.url)

    def multiple(result):
        if kind == "coordinates":
            result["input"]["location"] = {"x": -122.27295, "y": 37.87002}
        obj = result["addressMatches"][0] if kind == "onelineaddress" else result
        obj["geographies"]["Counties"].append(deepcopy(obj["geographies"]["Counties"][0]))

    assert lookup_record(selection, change(capture, multiple))["outcome"] == "ambiguous"
