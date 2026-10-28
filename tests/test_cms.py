"""Real CMS shapes exercise the ordinary capture, publication and replay boundary."""

import copy
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource, MemberNotFoundError

from spicy_docs.reading.paged_json import PagedJsonBudget
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.cms import CATALOG_URL, CmsError, CmsReader, cms_selection, page_url, resolve_release
from spicy_docs.sources.cms_profile import CMS_PROFILE, cms_profile_for_policy, cms_scope, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.captured import CapturedBodyResponse
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

FIXTURES = json.loads((Path(__file__).parent / "fixtures/cms-drug-spending.json").read_text())
NOW = datetime(2026, 10, 20, tzinfo=UTC)
BUDGET = PagedJsonBudget(4, 65536, 5, 0)


def capture(url, value):
    return CapturedBodyResponse(url, url, 200, "application/json", NOW.isoformat(), json.dumps(value).encode())


def fixture(number=0, *, empty=False):
    item = copy.deepcopy(FIXTURES[number])
    catalog = {
        "conformsTo": {"identifier": "https://resources.data.gov/dcat-us/3.0.0"},
        "datasetSeries": [item["series"]],
        "dataset": [item["dataset"]],
    }
    selected = resolve_release(catalog, series_title=item["series"]["title"])
    rows = [] if empty else item["rows"]
    controls = [
        capture(CATALOG_URL, catalog),
        capture(selected["dictionary_url"], item["dictionary"]),
        capture(selected["api_url"] + "/stats", {"found_rows": len(rows), "total_rows": len(rows)}),
    ]
    selection = cms_selection(*controls, series_title=item["series"]["title"])
    pages = [capture(page_url(selection, size=1, offset=i), [row]) for i, row in enumerate(rows)]
    if empty:
        pages = [capture(page_url(selection, size=1), [])]
    return selection, controls, pages


def publish(tmp_path, selection, controls, pages, *, scope=None, profile=CMS_PROFILE):
    blobs = LocalSourceNativeBlobStore(tmp_path / "blobs")
    for c in [*controls, *pages]:
        blobs.put_blob(c.sha256, c.byte_size, [c.body])
    scope = scope or cms_scope(selection, controls, pages)
    published = SourceNativeReleasePublisher(profile, blob_store=blobs, clock=lambda: NOW).publish(
        iter_retained_pages(scope, blob_source=blobs),
        destination=tmp_path / "release",
        build=SourceNativeReleaseBuild(
            query_scope=scope, producer=PRODUCER, started_at=NOW.isoformat().replace("+00:00", "Z")
        ),
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        blob_source=blobs,
        profile=profile,
        expected_pin=published.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


@pytest.mark.parametrize("number", [0, 1], ids=["part-d", "medicaid"])
def test_explicit_historical_policy_preserves_admitted_identity(tmp_path, number):
    selection, controls, pages = fixture(number)
    reader = publish(tmp_path, selection, controls, pages, profile=cms_profile_for_policy("1.0"))
    assert reader.collection_outcome["acquisitionPolicyVersion"] == "1.0"
    assert [r["record"]["raw"] for r in reader.iter_records()] == FIXTURES[number]["rows"]
    with pytest.raises(ValueError, match="policy version"):
        SourceNativeReleaseReader(
            LocalMemberSource(tmp_path / "release"),
            blob_source=LocalSourceNativeBlobStore(tmp_path / "blobs", create=False),
            profile=CMS_PROFILE,
            expected_pin=reader.pin,
            accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
        )


def test_historical_policy_rejects_part_b_and_unknown_version():
    selection, controls, pages = fixture(2)
    scope = cms_scope(selection, controls, pages)
    with pytest.raises(CmsError, match="does not include Part B"):
        cms_profile_for_policy("1.0").acquisition_policy(scope)
    with pytest.raises(CmsError, match="Unsupported"):
        cms_profile_for_policy("1.2")


@pytest.mark.parametrize("number", [0, 1, 2], ids=["part-d", "medicaid", "part-b"])
def test_real_shapes_use_versioned_offset_walk_and_exact_release_replay(tmp_path, number):
    selection, controls, pages = fixture(number)
    sent = []

    def serve(request):
        sent.append(str(request.url))
        return httpx.Response(
            200, stream=httpx.ByteStream(pages[len(sent) - 1].body), headers={"content-type": "application/json"}
        )

    with CmsReader(selection, budget=BUDGET, transport=httpx.MockTransport(serve), clock=lambda: NOW) as client:
        actual = [p.capture for p in client.read(size=1)]
    assert sent == [p.requested_url for p in pages]
    reader = publish(tmp_path, selection, controls, actual)
    records = list(reader.iter_records())
    by_ordinal = {r["record"]["source_locator"]["ordinal"]: r for r in records}
    assert [by_ordinal[i]["record"]["raw"] for i in range(2)] == FIXTURES[number]["rows"]
    assert all(r["record"]["selection"] == selection for r in records)
    assert by_ordinal[1]["record"]["source_locator"] == {
        "request_url": pages[1].requested_url,
        "response_sha256": pages[1].sha256,
        "observed_at": actual[1].observed_at,
        "json_pointer": "/0",
        "ordinal": 1,
    }
    assert {r["sourceRecordId"] for r in records} == {
        f"cms:{selection['api_url'].split('/')[-2]}:{i}" for i in range(2)
    }
    for original in controls + pages:
        assert reader.read_evidence(original.sha256) == original.body
    # Actual dictionary gaps are retained, never used to discard source cells.
    names = {f["name"] for f in FIXTURES[number]["dictionary"]["data"]["fields"]}
    if number < 2:
        assert set(by_ordinal[0]["record"]["raw"]) - names
    else:
        assert by_ordinal[0]["record"]["raw"]["HCPCS_Cd"] == "90371"
        assert "Mftr_Name" not in by_ordinal[0]["record"]["raw"]


@pytest.mark.parametrize(
    "change", ["missing-series", "missing-release", "ambiguous-api", "foreign-api", "wrong-dictionary"]
)
def test_catalog_selection_refuses_missing_ambiguous_or_foreign_distribution(change):
    selection, controls, _ = fixture()
    value = json.loads(controls[0].body)
    if change == "missing-series":
        value["datasetSeries"] = []
    elif change == "missing-release":
        value["dataset"] = []
    else:
        distributions = value["dataset"][0]["distribution"]
        selected = next(d for d in distributions if d.get("accessURL") == selection["api_url"])
        if change == "ambiguous-api":
            distributions.append(copy.deepcopy(selected))
        elif change == "foreign-api":
            selected["accessURL"] = "https://example.org/data"
        else:
            selected["describedBy"]["downloadURL"] = selection["series_id"].replace("/data", "/dictionary")
    with pytest.raises(CmsError):
        resolve_release(value, series_title=selection["series_title"])


@pytest.mark.parametrize(
    "change",
    [
        "last-list",
        "describedBy-list",
        "temporal-not-dict",
        "temporal-not-list",
        "temporal-missing-startDate",
        "modified-int",
    ],
)
def test_wrong_typed_catalog_nodes_refuse(change):
    selection, controls, _ = fixture()
    value = json.loads(controls[0].body)
    if change == "last-list":
        value["datasetSeries"][0]["last"] = []
    elif change == "describedBy-list":
        for d in value["dataset"][0]["distribution"]:
            if d.get("accessURL") == selection["api_url"]:
                d["describedBy"] = []
    elif change == "temporal-not-dict":
        value["dataset"][0]["temporal"] = [7]
    elif change == "temporal-not-list":
        value["dataset"][0]["temporal"] = {"startDate": "2026-01-01"}
    elif change == "temporal-missing-startDate":
        value["dataset"][0]["temporal"] = [{}]
    else:
        value["dataset"][0]["modified"] = 20261020
    with pytest.raises(CmsError):
        resolve_release(value, series_title=selection["series_title"])


@pytest.mark.parametrize(
    "change",
    ["foreign", "filter", "duplicate-offset", "repeated-page", "missing-control", "wrong-count", "wrong-catalog"],
)
def test_wrong_request_or_incomplete_retained_membership_refuses(tmp_path, change):
    selection, controls, pages = fixture()
    if change in {"foreign", "filter", "duplicate-offset"}:
        url = page_url(selection, size=1)
        url = (
            url.replace("data.cms.gov", "example.org")
            if change == "foreign"
            else url + ("&filter=hidden" if change == "filter" else "&offset=0")
        )
        with (
            CmsReader(
                selection, budget=BUDGET, transport=httpx.MockTransport(lambda _: pytest.fail("dispatch"))
            ) as client,
            pytest.raises(CmsError),
        ):
            client.page(url, records_key="data")
        return
    if change == "repeated-page":
        pages[-1] = pages[0]
    elif change == "missing-control":
        controls.pop()
    elif change == "wrong-count":
        controls[-1] = capture(selection["api_url"] + "/stats", {"found_rows": 1, "total_rows": 1})
    else:
        value = json.loads(controls[0].body)
        value["dataset"][0]["modified"] = "2020-01-01"
        controls[0] = capture(CATALOG_URL, value)
        selection["catalog_sha256"] = controls[0].sha256
    with pytest.raises(ValueError):
        publish(tmp_path, selection, controls, pages)
    assert not (tmp_path / "release").exists()


@pytest.mark.parametrize("value", [[], [{"amount": 12}], {"data": []}, [{"amount": "x"}] * 2])
def test_wrong_page_shape_short_page_or_numeric_coercion_refuses(value):
    selection, _, _ = fixture()
    with (
        CmsReader(
            selection,
            budget=BUDGET,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    stream=httpx.ByteStream(json.dumps(value).encode()),
                    headers={"content-type": "application/json"},
                )
            ),
        ) as client,
        pytest.raises(CmsError),
    ):
        list(client.read(size=1))


def test_requested_empty_and_changed_retained_bytes(tmp_path):
    selection, controls, pages = fixture(empty=True)
    assert list(publish(tmp_path / "empty", selection, controls, pages).iter_records()) == []
    scope = cms_scope(selection, controls, pages)
    changed = replace(pages[0], body=b"[ ]")
    with pytest.raises(MemberNotFoundError):
        publish(tmp_path / "changed", selection, controls, [changed], scope=scope)
    assert not (tmp_path / "changed/release").exists()


@pytest.mark.parametrize("number,missing", [(0, "Mftr_Name"), (1, "Tot_Mftr"), (2, "HCPCS_Cd")])
def test_program_specific_dictionary_identity_refuses(tmp_path, number, missing):
    from spicy_docs.sources.cms import read_control

    selection, controls, _ = fixture(number)
    dictionary = json.loads(controls[1].body)
    dictionary["data"]["fields"] = [field for field in dictionary["data"]["fields"] if field["name"] != missing]
    with pytest.raises(CmsError, match="identity fields"):
        read_control(json.dumps(dictionary).encode(), "dictionary", selection)
