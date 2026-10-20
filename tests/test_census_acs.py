"""ACS cells and geography membership survive capture, release and exact offline replay."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.reading.evidence_zip import deterministic_zip_entry
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.census_acs import AcsAcquirer, AcsError, AcsSelection, county_records
from spicy_docs.sources.census_acs_profile import ACS5_COUNTY_PROFILE, acs_scope, retained_page
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.captured import CapturedBodyResponse, attached_capture
from spicy_docs.transport.credentials import CredentialRefusedError
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

NOW = datetime(2026, 10, 20, tzinfo=UTC)
KEY = "nonsecretTestKey123"


def inputs(selection=None, *, reverse_last=False):
    """Deliberately synthetic values, including a controlled MOE and a missing estimate."""
    selection = selection or AcsSelection(2024, "10")
    captures = []
    for group in selection.groups:
        fields = {
            v: {
                "group": group,
                "label": "Synthetic " + v,
                "predicateType": "string" if v.endswith("A") else "int",
                "future_field": ["retained", None],
            }
            for v in selection.variables
            if v.startswith(group + "_")
        }
        captures.append(capture(selection.metadata_url(group), {"variables": fields}))
    for chunk in selection.chunks:
        header = ["NAME", "GEO_ID", *chunk, "state", "county"]
        rows = []
        for county, name in [("001", "Kent County"), ("003", "New Castle County"), ("005", "Sussex County")]:
            values = {v: None if v.endswith("A") else "000123" for v in chunk}
            if "B01003_001M" in values:
                values.update(B01003_001M="-555555555", B01003_001MA="*****")
            if "B19013_001E" in values and county == "005":
                values.update(B19013_001E="-999999999", B19013_001EA="N")
            rows.append([name + ", Delaware", "0500000US10" + county, *[values[v] for v in chunk], "10", county])
        if reverse_last and chunk == selection.chunks[-1]:
            rows.reverse()
        captures.append(capture(selection.data_url(chunk), [header, *rows]))
    return selection, captures


def capture(url, value):
    return CapturedBodyResponse(url, url, 200, "application/json", NOW.isoformat(), json.dumps(value).encode())


def mutate(captures, fn, index=-1):
    changed = list(captures)
    value = json.loads(changed[index].body)
    fn(value)
    changed[index] = replace(changed[index], body=json.dumps(value).encode())
    return changed


def publish(tmp_path, selection, captures):
    page = retained_page(selection, captures)
    blob_store = LocalSourceNativeBlobStore(tmp_path / "blobs")
    result = SourceNativeReleasePublisher(ACS5_COUNTY_PROFILE, blob_store=blob_store, clock=lambda: NOW).publish(
        [page],
        destination=tmp_path / "release",
        build=SourceNativeReleaseBuild(
            query_scope=acs_scope(selection, captures),
            producer=PRODUCER,
            started_at=NOW.isoformat().replace("+00:00", "Z"),
        ),
    )
    reader = SourceNativeReleaseReader(
        LocalMemberSource(result.root),
        blob_source=blob_store,
        profile=ACS5_COUNTY_PROFILE,
        expected_pin=result.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )
    return page, reader


def test_capture_publish_read_and_exact_evidence_replay(tmp_path):
    selection, captured = inputs()
    by_url = {c.requested_url: c for c in captured}
    sent = []
    retained = []

    def serve(request):
        assert request.url.params["key"] == KEY
        url = str(request.url.copy_remove_param("key"))
        # HTTPX normalizes wildcard escaping; compare parsed query semantics.
        source = next(
            c
            for key, c in by_url.items()
            if httpx.URL(key).path == httpx.URL(url).path and httpx.URL(key).params == httpx.URL(url).params
        )
        sent.append(url)
        return httpx.Response(200, stream=httpx.ByteStream(source.body), headers={"Content-Type": "application/json"})

    with AcsAcquirer(api_key=KEY, transport=httpx.MockTransport(serve), clock=lambda: NOW) as client:
        actual = client.acquire(selection, retain=retained.append)
        assert client.request_count == 3
    assert len(sent) == len(retained) == 3
    assert all(KEY not in repr(c) and KEY not in c.requested_url and KEY not in c.resolved_url for c in actual)
    page, reader = publish(tmp_path, selection, actual)
    rows = sorted(reader.iter_records(), key=lambda row: row["sourceRecordId"])
    assert [r["sourceRecordId"] for r in rows] == ["2024:10:001", "2024:10:003", "2024:10:005"]
    first, _, last = [r["record"] for r in rows]
    assert first["values"]["B01003_001E"] == "000123"
    assert first["values"]["B01003_001M"] == "-555555555"
    assert first["values"]["B01003_001MA"] == "*****"
    assert first["values"]["B19013_001EA"] is None
    assert last["values"]["B19013_001E"] == "-999999999"
    assert last["values"]["B19013_001EA"] == "N"
    assert first["variables"]["B01003_001E"]["future_field"] == ["retained", None]
    assert first["value_sources"]["B01003_001E"]["row_index"] == 1
    assert first["value_sources"]["B01003_001E"]["column_index"] == 2
    evidence = reader.record_evidence("2024:10:005")
    raw = reader.read_evidence(evidence["evidenceBlobRef"])
    assert raw == page.response_bytes
    with ZipFile(BytesIO(raw)) as archive:
        assert [archive.read(f"responses/{i}.json") for i in range(len(actual))] == [c.body for c in actual]


def test_split_requests_join_reordered_rows_by_geography_and_refuse_missing_county():
    selection = AcsSelection(2024, "10", tuple(f"B01001_{i:03}E" for i in range(1, 51)))
    _, captured = inputs(selection, reverse_last=True)
    assert [len(chunk) for chunk in selection.chunks] == [48, 2]
    rows = county_records(selection, captured)
    assert [r["county"] for r in rows] == ["001", "003", "005"]
    assert rows[0]["value_sources"]["B01001_049E"]["row_index"] == 3
    assert all(len(r["values"]) == 50 for r in rows)
    with pytest.raises(AcsError, match="membership"):
        county_records(selection, mutate(captured, lambda value: value.pop()))


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t[0].append(t[0][0]),
        lambda t: t[1].pop(),
        lambda t: t[1].__setitem__(2, 123),
        lambda t: t.append(t[1]),
        lambda t: t[1].__setitem__(-1, "1"),
        lambda t: t[1].__setitem__(-2, "11"),
        lambda t: t[1].__setitem__(1, "0500000US10009"),
        lambda t: t.clear(),
    ],
)
def test_malformed_shape_identity_and_nonliteral_cells_refuse(change):
    selection, captured = inputs()
    with pytest.raises(AcsError):
        county_records(selection, mutate(captured, change))


def test_missing_metadata_and_changed_capture_selection_refuse():
    selection, captured = inputs()
    with pytest.raises(AcsError, match="metadata"):
        county_records(selection, mutate(captured, lambda t: t["variables"].pop("B01003_001E"), 0))
    with pytest.raises(AcsError, match="URL"):
        county_records(
            selection,
            [replace(captured[0], requested_url=captured[0].requested_url.replace("2024", "2023")), *captured[1:]],
        )


def test_requested_empty_replays_without_source_absence_claim(tmp_path):
    selection, captured = inputs()
    captured = mutate(captured, lambda value: value.__delitem__(slice(1, None)))
    _, reader = publish(tmp_path, selection, captured)
    assert list(reader.iter_records()) == []
    assert ACS5_COUNTY_PROFILE.source_state_scope == "observed-crawl"


@pytest.mark.parametrize("mutation", ["bytes", "missing", "extra"])
def test_retained_bundle_refuses_changed_missing_or_extra_members(mutation):
    selection, captured = inputs()
    page = retained_page(selection, captured)
    with ZipFile(BytesIO(page.response_bytes)) as archive:
        members = [(i.filename, archive.read(i)) for i in archive.infolist()]
    if mutation == "bytes":
        name, body = members[-1]
        members[-1] = (name, body.replace(b"000123", b"000124"))
    elif mutation == "missing":
        members.pop()
    else:
        members.append(("responses/extra.json", b"{}"))
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, body in members:
            archive.writestr(deterministic_zip_entry(name), body)
    with pytest.raises(AcsError):
        ACS5_COUNTY_PROFILE.parse_page_response(output.getvalue())


@pytest.mark.parametrize(
    "status,body,media",
    [
        (401, b"refused", "text/plain"),
        (403, b"refused", "text/plain"),
        (200, KEY.encode(), "application/json"),
        (400, KEY.encode(), "application/json"),
        (404, KEY.encode(), "application/json"),
        (410, KEY.encode(), "application/json"),
        (200, b"<html>Invalid Key</html>", "text/html"),
    ],
)
def test_refusal_or_echo_retains_no_secret(status, body, media):
    with (
        AcsAcquirer(
            api_key=KEY,
            max_requests=1,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": media})
            ),
        ) as reader,
        pytest.raises((AcsError, CredentialRefusedError)) as raised,
    ):
        reader.acquire(AcsSelection(2024, "10"), retain=lambda capture: pytest.fail("unexpected success"))
    assert KEY not in str(raised.value)
    if status in (401, 403) or body == KEY.encode():
        assert attached_capture(raised.value) is None
        assert getattr(getattr(raised.value, "refused_response", None), "response_bytes", None) is None
    else:
        assert attached_capture(raised.value).body == body


def test_missing_credential_refuses_before_transport_and_budget_stops_partial_set():
    with pytest.raises(CredentialRefusedError):
        AcsAcquirer(api_key="", transport=httpx.MockTransport(lambda _: pytest.fail("network")))
    selection, captured = inputs()
    retained = []
    with (
        AcsAcquirer(
            api_key=KEY,
            max_requests=1,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200, stream=httpx.ByteStream(captured[0].body), headers={"content-type": "application/json"}
                )
            ),
        ) as reader,
        pytest.raises(AcsError, match="budget"),
    ):
        reader.acquire(selection, retain=retained.append)
    assert len(retained) == 1
