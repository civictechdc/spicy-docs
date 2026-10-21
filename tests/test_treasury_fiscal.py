"""Treasury literals, selection and complete page evidence survive ordinary publication."""

import json
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource, MemberNotFoundError

from spicy_docs.reading.paged_json import DeclaredCountChanged, PagedJsonBudget
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.treasury_fiscal import FiscalDataError, FiscalDataReader, FiscalDataSelection, read_capture
from spicy_docs.sources.treasury_fiscal_profile import TREASURY_FISCAL_PROFILE, fiscal_scope, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.captured import CapturedBodyResponse
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

NOW = datetime(2026, 10, 20, tzinfo=UTC)
SELECTION = FiscalDataSelection("mts_table_1", "2026-09-30", 1)
BUDGET = PagedJsonBudget(4, 65536, 5, 0)


def row(index, **changes):
    return {
        "record_date": "2026-09-30",
        "record_fiscal_year": "2026",
        "classification_id": str(index),
        "parent_id": "null" if index == 1 else "1",
        "classification_desc": "FY 2025" if index == 1 else "September",
        "sequence_number_cd": "1" if index == 1 else "1.10",
        "src_line_nbr": str(index),
        "table_nbr": "1",
        "current_month_gross_rcpt_amt": "null" if index == 1 else "000123.40",
        "current_month_gross_outly_amt": None if index == 1 else "150.50",
        "future_literal": "left untouched",
        **changes,
    }


def page(rows, *, total, next_page=None, size=1):
    fields = set(row(1)) | {key for item in rows for key in item}
    return {
        "data": rows,
        "meta": {
            "count": len(rows),
            "total-count": total,
            "total-pages": (total + size - 1) // size,
            "labels": {key: key for key in fields},
            "dataTypes": {key: "STRING" for key in fields},
            "dataFormats": {key: "String" for key in fields},
        },
        "links": {"next": f"&page%5Bnumber%5D={next_page}&page%5Bsize%5D={size}" if next_page else None},
    }


def capture(value, number=1, selection=SELECTION):
    url = selection.url(number)
    return CapturedBodyResponse(url, url, 200, "application/json", NOW.isoformat(), json.dumps(value).encode())


def publish(tmp_path, selection, captures, *, scope=None):
    blobs = LocalSourceNativeBlobStore(tmp_path / "blobs")
    for item in captures:
        blobs.put_blob(item.sha256, item.byte_size, [item.body])
    scope = scope or fiscal_scope(selection, captures)
    result = SourceNativeReleasePublisher(TREASURY_FISCAL_PROFILE, blob_store=blobs, clock=lambda: NOW).publish(
        iter_retained_pages(scope, blob_source=blobs),
        destination=tmp_path / "release",
        build=SourceNativeReleaseBuild(
            query_scope=scope, producer=PRODUCER, started_at=NOW.isoformat().replace("+00:00", "Z")
        ),
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(result.root),
        blob_source=blobs,
        profile=TREASURY_FISCAL_PROFILE,
        expected_pin=result.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


def test_two_pages_preserve_filters_literals_and_exact_release_replay(tmp_path):
    bodies = [page([row(1)], total=2, next_page=2), page([row(2)], total=2)]
    sent = []

    def serve(request):
        sent.append(request)
        return httpx.Response(
            200,
            stream=httpx.ByteStream(json.dumps(bodies[len(sent) - 1]).encode()),
            headers={"content-type": "application/json"},
        )

    with FiscalDataReader(budget=BUDGET, transport=httpx.MockTransport(serve), clock=lambda: NOW) as client:
        captured = [item.capture for item in client.read(SELECTION)]
    for index, request in enumerate(sent, 1):
        assert request.url.params.multi_items() == [
            ("filter", "record_date:eq:2026-09-30"),
            ("page[size]", "1"),
            ("sort", "src_line_nbr"),
            ("page[number]", str(index)),
        ]
        assert "authorization" not in request.headers and "x-api-key" not in request.headers
    reader = publish(tmp_path, SELECTION, captured)
    records = list(reader.iter_records())
    assert {r["sourceRecordId"] for r in records} == {"mts_table_1:2026-09-30:1", "mts_table_1:2026-09-30:2"}
    actual = {r["record"]["raw"]["classification_id"]: r["record"] for r in records}
    assert actual["1"]["raw"] == row(1)
    assert actual["2"]["raw"] == row(2)
    assert actual["2"]["field_metadata"] == {
        key: bodies[1]["meta"][key] for key in ("labels", "dataTypes", "dataFormats")
    }
    assert actual["2"]["source_locator"]["json_pointer"] == "/data/0"
    assert actual["2"]["source_locator"]["observed_at"] == captured[1].observed_at
    for record in records:
        index = int(record["record"]["raw"]["classification_id"]) - 1
        evidence = reader.record_evidence(record["sourceRecordId"])
        assert reader.read_evidence(evidence["evidenceBlobRef"]) == captured[index].body


@pytest.mark.parametrize(
    "fragment",
    [
        "https://evil.test/?page[number]=2",
        "&page[number]=1&page[size]=1",
        "&page[number]=3&page[size]=1",
        "&page[number]=2&page[size]=2",
        "&page[number]=2&page[number]=2",
        "&page[number]=2&page[size]=1&filter=record_date:eq:1900-01-01",
    ],
)
def test_malformed_or_selection_changing_continuation_refuses(fragment):
    value = page([row(1)], total=2, next_page=2)
    value["links"]["next"] = fragment
    with pytest.raises(FiscalDataError):
        read_capture(capture(value))


@pytest.mark.parametrize(
    "url",
    [
        SELECTION.url().replace("api.fiscaldata.treasury.gov", "example.org"),
        SELECTION.url().replace("/mts_table_1", "/mts_table_9"),
        SELECTION.url() + "&page[number]=1",
        SELECTION.url() + "&api_key=unwanted",
        SELECTION.url().replace("record_date%3Aeq%3A", "record_date%3Agte%3A"),
    ],
)
def test_unapproved_request_refuses_before_transport(url):
    with (
        FiscalDataReader(budget=BUDGET, transport=httpx.MockTransport(lambda _: pytest.fail("network"))) as client,
        pytest.raises(FiscalDataError),
    ):
        client.page(url, records_key="data")


@pytest.mark.parametrize(
    "change",
    [
        lambda v: v["data"][0].update(record_date="2025-09-30"),
        lambda v: v["data"][0].update(current_month_gross_rcpt_amt=123),
        lambda v: v["data"][0].update(table_nbr="2"),
        lambda v: v["meta"]["labels"].pop("classification_id"),
        lambda v: v["meta"].update(count=0),
        lambda v: v["links"].clear(),
    ],
)
def test_wrong_scope_shape_metadata_or_count_refuses(change):
    value = page([row(1)], total=1)
    change(value)
    with pytest.raises(FiscalDataError):
        read_capture(capture(value))


def test_inherited_traversal_refuses_changed_count():
    bodies = iter([page([row(1)], total=2, next_page=2), page([row(2)], total=3, next_page=3)])
    with (
        FiscalDataReader(
            budget=BUDGET,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    stream=httpx.ByteStream(json.dumps(next(bodies)).encode()),
                    headers={"content-type": "application/json"},
                )
            ),
        ) as client,
        pytest.raises(DeclaredCountChanged),
    ):
        list(client.read(SELECTION))


def test_requested_empty_has_a_verified_release_without_absence_claim(tmp_path):
    reader = publish(tmp_path, SELECTION, [capture(page([], total=0))])
    assert list(reader.iter_records()) == []
    assert TREASURY_FISCAL_PROFILE.source_state_scope == "observed-crawl"


@pytest.mark.parametrize("change", ["omitted", "digest", "order"])
def test_publication_refuses_incomplete_changed_or_repeated_membership(tmp_path, change):
    captures = [capture(page([row(1)], total=2, next_page=2)), capture(page([row(2)], total=2), 2)]
    scope = fiscal_scope(SELECTION, captures)
    if change == "omitted":
        captures.pop()
        scope = fiscal_scope(SELECTION, captures)
    elif change == "digest":
        scope["captures"][-1]["response_sha256"] = "sha256:" + "0" * 64
    else:
        captures[-1] = capture(page([row(1, classification_id="2")], total=2), 2)
        scope = fiscal_scope(SELECTION, captures)
    with pytest.raises((ValueError, MemberNotFoundError)):
        publish(tmp_path, SELECTION, captures, scope=scope)
    assert not (tmp_path / "release").exists()


def test_revised_issue_remains_literal_and_different_identity():
    first = capture(page([row(2)], total=1))
    revised = replace(first, body=first.body.replace(b"000123.40", b"000125.40"))
    assert read_capture(first)["results"][0]["raw"]["current_month_gross_rcpt_amt"] == "000123.40"
    assert read_capture(revised)["results"][0]["raw"]["current_month_gross_rcpt_amt"] == "000125.40"
    assert (
        read_capture(first)["results"][0]["source_locator"]["response_sha256"]
        != read_capture(revised)["results"][0]["source_locator"]["response_sha256"]
    )


DEBT_SELECTION = FiscalDataSelection("debt_to_penny", "2026-09-30", 1)


def debt_row(**changes):
    return {
        "record_date": "2026-09-30",
        "tot_pub_debt_out_amt": "35000000000000.00",
        "debt_held_public_amt": "28000000000000.00",
        "intragov_hold_amt": "7000000000000.00",
        **changes,
    }


def test_debt_to_penny_rows_publish_literally(tmp_path):
    reader = publish(tmp_path, DEBT_SELECTION, [capture(page([debt_row()], total=1), selection=DEBT_SELECTION)])
    assert [item["record"]["raw"] for item in reader.iter_records()] == [debt_row()]


def test_mts_table_2_qualifies_with_its_literal_rows(tmp_path):
    selection = FiscalDataSelection("mts_table_2", "2026-09-30", 1)
    rows = [row(1, table_nbr="2")]
    reader = publish(tmp_path, selection, [capture(page(rows, total=1), selection=selection)])
    assert [item["record"]["raw"] for item in reader.iter_records()] == rows


def test_selection_and_budget_bounds_refuse():
    with pytest.raises(FiscalDataError):
        FiscalDataSelection("mts_table_1", "2026-02-30", 1)
    with pytest.raises(FiscalDataError):
        FiscalDataSelection("unknown_dataset", "2026-09-30", 1)
    with pytest.raises(FiscalDataError):
        FiscalDataSelection("mts_table_1", "2026-09-30", 0)
    with pytest.raises(FiscalDataError):
        FiscalDataReader(budget=PagedJsonBudget(1, 2 * 1024 * 1024 + 1, 5, 0))
    with pytest.raises(FiscalDataError):
        FiscalDataReader(budget=PagedJsonBudget(65, 65536, 5, 0))
    with FiscalDataReader(budget=BUDGET) as reader, pytest.raises(FiscalDataError):
        reader.read(SELECTION, max_pages=0)
