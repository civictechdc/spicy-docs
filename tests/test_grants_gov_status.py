"""Literal status, complete POST populations, immutable replay and refused partial searches."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.reading.paged_json import PagedJsonBudget
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.grants_gov_status import API, MAX_BYTES, StatusReader, StatusSelection, read_capture
from spicy_docs.sources.grants_gov_status_profile import GRANTS_GOV_STATUS_PROFILE, iter_retained_pages, status_scope
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.captured import CapturedBodyResponse, attached_capture
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER


def hit(native="001", status="posted", **extra):
    return {
        "id": native,
        "number": "EXAMPLE",
        "oppStatus": status,
        "docType": "forecast",
        "openDate": "",
        "closeDate": "rolling",
        "future": {"literal": [None, "00"]},
        **extra,
    }


def capture(selection, rows, *, total=None, offset=0, observed="2026-11-13T11:00:00Z", mutate=None):
    body = selection.body(offset)
    value = {
        "errorcode": 0,
        "data": {
            "searchParams": body.copy(),
            "hitCount": len(rows) if total is None else total,
            "startRecord": offset,
            "oppHits": rows,
            "errorMsgs": [],
        },
    }
    if mutate:
        mutate(value)
    return CapturedBodyResponse(
        API,
        API,
        200,
        "application/json",
        observed,
        json.dumps(value).encode(),
        method="POST",
        request_body=json.dumps(body).encode(),
    )


def publish(tmp, selection, captures):
    scope = status_scope(selection, captures)
    blobs = LocalSourceNativeBlobStore(tmp / "blobs")
    for item in captures:
        blobs.put_blob(item.sha256, item.byte_size, (item.body,))
    published = SourceNativeReleasePublisher(
        GRANTS_GOV_STATUS_PROFILE,
        blob_store=blobs,
        clock=lambda: datetime(2026, 11, 13, 12, tzinfo=UTC),
    ).publish(
        iter_retained_pages(scope, blob_source=blobs),
        destination=tmp / "release",
        build=SourceNativeReleaseBuild(query_scope=scope, producer=PRODUCER, started_at="2026-11-13T11:00:00Z"),
    )
    reader = SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        blob_source=blobs,
        profile=GRANTS_GOV_STATUS_PROFILE,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
        expected_pin=published.artifact.pin,
    )
    return reader


def test_complete_pages_literal_status_date_null_empty_unknown_and_exact_evidence(tmp_path):
    selection = StatusSelection("EXAMPLE", page_size=2)
    missing = hit("004")
    del missing["oppStatus"]
    rows = [hit("001", " future-status "), hit("002", ""), hit("003", None), missing]
    captures = [capture(selection, rows[:2], total=4), capture(selection, rows[2:], total=4, offset=2)]
    reader = publish(tmp_path, selection, captures)
    actual = sorted((item["record"] for item in reader.iter_records()), key=lambda r: r["raw"]["id"])
    assert [r["raw"] for r in actual] == rows
    assert [r["source_locator"]["json_pointer"] for r in actual] == ["/data/oppHits/0", "/data/oppHits/1"] * 2
    assert actual[-1]["source_locator"]["request_body"]["startRecordNum"] == 2
    assert reader.collection_outcome["publishedRecordCount"] == 4
    assert b"".join(reader.iter_evidence(captures[1].sha256)) == captures[1].body


def test_empty_is_observed_and_changed_or_omitted_status_does_not_replace_old_release(tmp_path):
    selection = StatusSelection("EXAMPLE")
    old = publish(tmp_path / "a", selection, [capture(selection, [hit()])])
    newer = publish(
        tmp_path / "b", selection, [capture(selection, [hit(status="closed")], observed="2026-11-13T11:01:00Z")]
    )
    empty = publish(tmp_path / "c", selection, [capture(selection, [], observed="2026-11-13T11:02:00Z")])
    assert next(old.iter_records())["record"]["raw"]["oppStatus"] == "posted"
    assert next(newer.iter_records())["record"]["raw"]["oppStatus"] == "closed"
    assert list(empty.iter_records()) == []
    assert empty.collection_outcome["publishedRecordCount"] == 0
    assert len({r.pin for r in (old, newer, empty)}) == 3


@pytest.mark.parametrize(
    "case",
    [
        "missing-page",
        "count-change",
        "duplicate-id",
        "bad-offset",
        "wrong-filter",
        "error-code",
        "missing-count",
        "short-page",
        "missing-list",
        "null-errors",
    ],
)
def test_incomplete_or_malformed_population_never_publishes(tmp_path, case):
    selection = StatusSelection("EXAMPLE", page_size=1)
    first = capture(selection, [hit()], total=2)
    second = capture(selection, [hit("002")], total=2, offset=1)
    if case == "missing-page":
        captures = [first]
    elif case == "count-change":
        captures = [first, capture(selection, [hit("002")], total=3, offset=1)]
    elif case == "duplicate-id":
        captures = [first, capture(selection, [hit()], total=2, offset=1)]
    else:
        raw = json.loads(second.body)
        if case == "bad-offset":
            raw["data"]["startRecord"] = 0
        elif case == "wrong-filter":
            raw["data"]["searchParams"]["oppNum"] = "OTHER"
        elif case == "error-code":
            raw["errorcode"] = 42
        elif case == "missing-count":
            del raw["data"]["hitCount"]
        elif case == "short-page":
            raw["data"]["oppHits"] = []
        elif case == "missing-list":
            del raw["data"]["oppHits"]
        elif case == "null-errors":
            raw["data"]["errorMsgs"] = None
        from dataclasses import replace

        captures = [first, replace(second, body=json.dumps(raw).encode())]
    with pytest.raises(ValueError):
        publish(tmp_path, selection, captures)
    assert not (tmp_path / "release").exists()


def test_shared_post_walk_and_failed_page_preserve_request_and_refused_body():
    selected = StatusSelection("EXAMPLE", page_size=1)
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        original = capture(selected, [hit(str(body["startRecordNum"] + 1))], total=2, offset=body["startRecordNum"])
        return httpx.Response(200, stream=httpx.ByteStream(original.body), headers={"Content-Type": "application/json"})

    with StatusReader(budget=PagedJsonBudget(2, MAX_BYTES, 10, 0), transport=httpx.MockTransport(respond)) as reader:
        pages = list(reader.read(selected, max_pages=2))
    assert len(pages) == 2 and [p["startRecordNum"] for p in requests] == [0, 1]
    assert read_capture(pages[-1].capture)["results"][0]["raw"]["id"] == "2"

    def fails(request):
        if json.loads(request.content)["startRecordNum"]:
            return httpx.Response(
                200, stream=httpx.ByteStream(b'{"errorcode":7,"data":{}}'), headers={"Content-Type": "application/json"}
            )
        return respond(request)

    with StatusReader(budget=PagedJsonBudget(2, MAX_BYTES, 10, 0), transport=httpx.MockTransport(fails)) as reader:
        partial = reader.read(selected, max_pages=2)
        assert next(partial).records[0]["id"] == "1"
        with pytest.raises(ValueError) as caught:
            next(partial)
    assert attached_capture(caught.value).body == b'{"errorcode":7,"data":{}}'
    assert json.loads(attached_capture(caught.value).request_body)["startRecordNum"] == 1


def test_wrong_route_and_noncontiguous_scope_refuse_before_network(tmp_path):
    selection = StatusSelection("EXAMPLE")
    with StatusReader(budget=PagedJsonBudget(1, MAX_BYTES, 10, 0)) as reader, pytest.raises(ValueError):
        reader.page(API + "/other", body=selection.body(), records_key=("data", "oppHits"))
    with pytest.raises(ValueError):
        status_scope(selection, [capture(selection, [], offset=10)])
