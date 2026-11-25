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
from spicy_docs.sources.census_acs import MAX_BYTES, AcsAcquirer, AcsError, AcsSelection, acs_records, county_records
from spicy_docs.sources.census_acs_profile import (
    ACS5_CONGRESSIONAL_DISTRICT_PROFILE,
    ACS5_COUNTY_PROFILE,
    acs_scope,
    retained_page,
)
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


def publish(tmp_path, selection, captures, *, profile=ACS5_COUNTY_PROFILE):
    page = retained_page(selection, captures)
    blob_store = LocalSourceNativeBlobStore(tmp_path / "blobs")
    result = SourceNativeReleasePublisher(profile, blob_store=blob_store, clock=lambda: NOW).publish(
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
        profile=profile,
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
        captured_err = attached_capture(raised.value)
        assert captured_err is not None
        assert captured_err.body == body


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


def _cd_inputs(selection, rows_spec, *, session_prefix="5001900US", reverse_last=False):
    captures = []
    for group in selection.groups:
        fields = {
            v: {
                "group": group,
                "label": "Synthetic " + v,
                "predicateType": "string" if v.endswith("A") else "int",
            }
            for v in selection.variables
            if v.startswith(group + "_")
        }
        captures.append(capture(selection.metadata_url(group), {"variables": fields}))
    for chunk in selection.chunks:
        header = ["NAME", "GEO_ID", *chunk, "state", "congressional district"]
        rows = []
        for state, cd, name, overrides in rows_spec:
            values = {v: None if v.endswith("A") else "000500" for v in chunk}
            values.update({k: v for k, v in overrides.items() if k in values})
            rows.append([name, f"{session_prefix}{state}{cd}", *[values[v] for v in chunk], state, cd])
        if reverse_last and chunk == selection.chunks[-1]:
            rows.reverse()
        captures.append(capture(selection.data_url(chunk), [header, *rows]))
    return captures


def test_selection_validates_nationwide_and_geography():
    county_de = AcsSelection(2024, "10")
    assert county_de.geography == "county"
    assert "for=county:*&in=state:10" in county_de.data_url(county_de.chunks[0])

    nation_cd = AcsSelection(2024, "*", geography="congressional district")
    assert "for=congressional%20district:*&in=state:*" in nation_cd.data_url(nation_cd.chunks[0])

    for bad_state in ("1", "DE", "**", ""):
        with pytest.raises(AcsError, match="state"):
            AcsSelection(2024, bad_state)
    with pytest.raises(AcsError, match="geography"):
        AcsSelection(2024, "*", geography="tract")


def test_nationwide_counties_exceeding_1001_rows_and_byte_bounds(tmp_path):
    assert MAX_BYTES == 5 * 1024 * 1024
    selection = AcsSelection(2024, "*")
    captures = []
    for group in selection.groups:
        fields = {
            v: {"group": group, "label": "Synthetic " + v, "predicateType": "string" if v.endswith("A") else "int"}
            for v in selection.variables
            if v.startswith(group + "_")
        }
        captures.append(capture(selection.metadata_url(group), {"variables": fields}))
    chunk = selection.chunks[0]
    header = ["NAME", "GEO_ID", *chunk, "state", "county"]
    # 1,200 counties across multiple states (exceeding single-state 1,001 bound and >1 MiB with padding).
    rows = []
    for idx in range(1200):
        state = f"{(idx // 30) + 1:02d}"
        county = f"{(idx % 30) + 1:03d}"
        name = f"Synthetic County {county} {'x' * 900}, State {state}"
        vals = [None if v.endswith("A") else "000123" for v in chunk]
        rows.append([name, f"0500000US{state}{county}", *vals, state, county])
    data_cap = capture(selection.data_url(chunk), [header, *rows])
    assert 1024 * 1024 < data_cap.byte_size < MAX_BYTES
    captures.append(data_cap)

    _, reader = publish(tmp_path, selection, captures)
    published = list(reader.iter_records())
    assert len(published) == 1200
    assert {r["record"]["state"] for r in published[:31]} == {"01", "02"}

    # Single-state selection still refuses > 1,001 rows.
    single_state = AcsSelection(2024, "01")
    with pytest.raises(AcsError, match="bounded"):
        county_records(
            single_state,
            [
                *[
                    capture(single_state.metadata_url(g), json.loads(c.body))
                    for g, c in zip(single_state.groups, captures[:2], strict=True)
                ],
                capture(single_state.data_url(single_state.chunks[0]), [header, *rows[:1001]]),
            ],
        )

    # Nationwide response exceeding MAX_BYTES refuses.
    oversized = replace(data_cap, body=data_cap.body + b" " * (MAX_BYTES - len(data_cap.body) + 1))
    with pytest.raises(AcsError, match="exceeds"):
        county_records(selection, [*captures[:-1], oversized])


def test_congressional_districts_nationwide_and_vintage_geoid_prefixes(tmp_path):
    # Live Census ACS5 CD probe established 5001900US for 2024 (119th) and 5001800US for 2023 (118th),
    # plus "00" at-large, "98" DC/PR non-voting, and "ZZ" undefined districts with sentinels.
    selection = AcsSelection(2024, "*", geography="congressional district")
    spec = [
        ("01", "01", "Congressional District 1 (119th Congress), Alabama", {"B01003_001E": "735406"}),
        (
            "09",
            "ZZ",
            "Congressional Districts not defined (119th Congress), Connecticut",
            {
                "B01003_001E": "0",
                "B19013_001E": "-666666666",
                "B19013_001EA": "-",
                "B19013_001M": "-222222222",
                "B19013_001MA": "**",
            },
        ),
        ("10", "00", "Congressional District (at Large) (119th Congress), Delaware", {"B01003_001E": "1021191"}),
        ("11", "98", "Delegate District (at Large) (119th Congress), District of Columbia", {"B01003_001E": "681294"}),
        ("72", "98", "Resident Commissioner District (at Large) (119th Congress), Puerto Rico", {}),
    ]
    captures = _cd_inputs(selection, spec, session_prefix="5001900US")
    _, reader = publish(tmp_path, selection, captures, profile=ACS5_CONGRESSIONAL_DISTRICT_PROFILE)
    rows = sorted(reader.iter_records(), key=lambda row: row["sourceRecordId"])
    assert [r["sourceRecordId"] for r in rows] == [
        "2024:01:01",
        "2024:09:ZZ",
        "2024:10:00",
        "2024:11:98",
        "2024:72:98",
    ]
    ct_zz = rows[1]["record"]
    assert ct_zz["congressional_district"] == "ZZ"
    assert ct_zz["geo_id"] == "5001900US09ZZ"
    assert ct_zz["values"]["B19013_001E"] == "-666666666"
    assert ct_zz["values"]["B19013_001MA"] == "**"

    # 2023 vintage with 118th Congress GEO_ID prefix (5001800US) also validates.
    sel_2023 = AcsSelection(2023, "10", geography="congressional district")
    caps_2023 = _cd_inputs(
        sel_2023,
        [("10", "00", "Congressional District (at Large) (118th Congress), Delaware", {"B01003_001E": "1005872"})],
        session_prefix="5001800US",
    )
    recs_2023 = acs_records(sel_2023, caps_2023)
    assert recs_2023[0]["geo_id"] == "5001800US1000"

    # county_records refuses CD selections; county profile refuses CD bundles and vice versa.
    with pytest.raises(AcsError, match="county_records"):
        county_records(selection, captures)
    cd_page = retained_page(selection, captures)
    with pytest.raises(AcsError, match="geography"):
        ACS5_COUNTY_PROFILE.parse_page_response(cd_page.response_bytes)
    county_sel, county_caps = inputs()
    county_page = retained_page(county_sel, county_caps)
    with pytest.raises(AcsError, match="geography"):
        ACS5_CONGRESSIONAL_DISTRICT_PROFILE.parse_page_response(county_page.response_bytes)


def test_congressional_district_split_join_and_geoid_guards():
    vars_50 = tuple(f"B01001_{i:03}E" for i in range(1, 51))
    selection = AcsSelection(2024, "*", vars_50, geography="congressional district")
    spec = [
        ("10", "00", "Congressional District (at Large) (119th Congress), Delaware", {}),
        ("11", "98", "Delegate District (at Large) (119th Congress), District of Columbia", {}),
        ("09", "ZZ", "Congressional Districts not defined (119th Congress), Connecticut", {}),
    ]
    captures = _cd_inputs(selection, spec, session_prefix="5001900US", reverse_last=True)
    rows = acs_records(selection, captures)
    assert [(r["state"], r["congressional_district"]) for r in rows] == [("10", "00"), ("11", "98"), ("09", "ZZ")]
    assert rows[0]["value_sources"]["B01001_049E"]["row_index"] == 3

    # Mixed Congress session prefixes within one response refuse.
    with pytest.raises(AcsError, match="mixes"):
        acs_records(
            selection,
            mutate(captures, lambda t: t[1].__setitem__(1, "5001800US" + t[1][-2] + t[1][-1])),
        )
    # Invalid GEO_ID prefix or wrong district code refuses.
    with pytest.raises(AcsError, match="GEO_ID"):
        acs_records(
            selection,
            mutate(captures, lambda t: t[1].__setitem__(1, "0500000US1000")),
        )
    with pytest.raises(AcsError, match="two-character"):
        acs_records(
            selection,
            mutate(captures, lambda t: t[1].__setitem__(-1, "0")),
        )
    # Missing district in split chunk refuses.
    with pytest.raises(AcsError, match="membership"):
        acs_records(selection, mutate(captures, lambda t: t.pop()))


def test_legacy_county_manifest_without_geography_field_still_parses():
    selection, captures = inputs()
    page = retained_page(selection, captures)
    with ZipFile(BytesIO(page.response_bytes)) as archive:
        members = [(i.filename, archive.read(i)) for i in archive.infolist()]
    manifest = json.loads(members[0][1])
    manifest["selection"].pop("geography")
    members[0] = ("manifest.json", json.dumps(manifest).encode())
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, body in members:
            archive.writestr(deterministic_zip_entry(name), body)
    parsed = ACS5_COUNTY_PROFILE.parse_page_response(output.getvalue())
    assert len(parsed["results"]) == 3
