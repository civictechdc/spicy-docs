"""SAM native cells, member identity, paging, and refusal controls."""

import csv
import io
import json
from datetime import date
from zipfile import ZipFile

import httpx
import pytest

from spicy_docs.reading.paged_json import PagedJsonBudget, PagedJsonSourceError
from spicy_docs.sources.sam_notices import SamExclusionsReader, SamOpportunitiesReader, opportunities_url
from spicy_docs.sources.sam_public import (
    REQUIRED,
    SamPublicError,
    csv_records,
    download_url,
    exclusion_records,
    exclusions_listing,
    file_date,
    validate_public_url,
)
from spicy_docs.transport.credentials import CredentialRefusedError


def csv_body(*, rows=None, header=None):
    header = header or sorted(REQUIRED["exclusions"])
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(header)
    for row in (
        rows
        if rows is not None
        else [
            {
                "SAM Number": "S4NATIVE",
                "Name": 'Quoted "Name",\nnext line',
                "Additional Comments": "PII data has been masked from view",
            }
        ]
    ):
        writer.writerow([row.get(column, "") for column in header])
    return text.getvalue().encode()


def zipped(body, member="SAM_Exclusions_Public_Extract_V2_26316.CSV"):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr(member, body)
    return stream.getvalue()


def test_literal_csv_keeps_empty_cells_unknown_columns_multiline_and_duplicate_ids():
    header = sorted(REQUIRED["exclusions"]) + ["Publisher Extension"]
    body = csv_body(
        header=header,
        rows=[
            {"SAM Number": "S4", "Name": 'one, "two"\nthree'},
            {"SAM Number": "S4", "Publisher Extension": "literal"},
        ],
    )
    rows = list(csv_records(io.BytesIO(body), kind="exclusions"))
    assert [row["native_id"] for row in rows] == ["S4", "S4"]
    assert rows[0]["fields"]["Name"] == 'one, "two"\nthree'
    assert rows[0]["fields"]["Unique Entity ID"] == ""
    assert rows[1]["fields"]["Publisher Extension"] == "literal"
    assert (rows[0]["line_start"], rows[0]["line_end"], rows[1]["line_start"]) == (2, 3, 4)


def test_dated_exclusions_zip_checks_exact_member_and_complete_eof():
    body = zipped(csv_body())
    rows = list(
        exclusion_records(io.BytesIO(body), filename="SAM_Exclusions_Public_Extract_V2_26316.ZIP", byte_size=len(body))
    )
    assert rows[0]["snapshot_date"] == "2026-11-12"
    assert rows[0]["member_sha256"].startswith("sha256:")
    bad = zipped(csv_body(), "SAM_Exclusions_Public_Extract_V2_26315.CSV")
    with pytest.raises(SamPublicError, match="member differs"):
        list(
            exclusion_records(
                io.BytesIO(bad), filename="SAM_Exclusions_Public_Extract_V2_26316.ZIP", byte_size=len(bad)
            )
        )
    with pytest.raises(ValueError):
        list(
            exclusion_records(
                io.BytesIO(body[:-12]), filename="SAM_Exclusions_Public_Extract_V2_26316.ZIP", byte_size=len(body) - 12
            )
        )


@pytest.mark.parametrize(
    "body",
    [
        b"bad,header\n1,2\n",
        csv_body(header=["SAM Number", "SAM Number"]),
        csv_body(rows=[{"SAM Number": ""}]),
        csv_body() + b"extra,column\n",
        csv_body().replace(b"Quoted", b"\xff"),
    ],
)
def test_schema_identity_width_and_encoding_changes_refuse(body):
    with pytest.raises(SamPublicError):
        list(csv_records(io.BytesIO(body), kind="exclusions"))


def test_row_bound_and_valid_empty_are_distinct():
    assert list(csv_records(io.BytesIO(csv_body(rows=[])), kind="exclusions")) == []
    with pytest.raises(SamPublicError, match="max_rows"):
        list(
            csv_records(
                io.BytesIO(csv_body(rows=[{"SAM Number": "A"}, {"SAM Number": "B"}])), kind="exclusions", max_rows=1
            )
        )


def test_listing_filename_calendar_and_only_public_routes():
    name = "SAM_Exclusions_Public_Extract_V2_26316.ZIP"
    result = exclusions_listing(
        {"_embedded": {"customS3ObjectSummaryList": [{"displayKey": name, "privacy": "Public"}]}}
    )
    assert result[0]["snapshot_date"] == "2026-11-12"
    assert validate_public_url(result[0]["url"]) == download_url("exclusions", name)
    assert file_date("SAM_Exclusions_Public_Extract_V2_24060.ZIP") == "2024-02-29"
    for bad in ["SAM_Exclusions_Public_Extract_V2_26366.ZIP", "SAM_Exclusions_Public_Extract_V2_26000.ZIP"]:
        with pytest.raises(ValueError):
            file_date(bad)
    for url in [
        "https://evil.test/a.zip",
        "https://sam.gov/api/prod/fileextractservices/v1/api/download/Entity/a.zip?privacy=Public",
        "https://falextracts.s3.amazonaws.com/Sensitive/file.zip",
    ]:
        with pytest.raises(SamPublicError):
            validate_public_url(url)


URL = opportunities_url(posted_from=date(2026, 11, 1), posted_to=date(2026, 11, 7), organization_code="047", limit=2)
KEY = "testing-SAM-credential-0123456"


def reader(responses, cls=SamOpportunitiesReader):
    calls = []

    def answer(request):
        calls.append(request)
        assert request.headers["X-Api-Key"] == KEY
        assert KEY not in str(request.url)
        response = responses[len(calls) - 1]
        return httpx.Response(
            response if isinstance(response, int) else 200,
            headers={"Content-Type": "application/json"},
            stream=httpx.ByteStream(
                json.dumps(response if isinstance(response, dict) else {"error": "denied"}).encode()
            ),
        )

    return cls(budget=PagedJsonBudget(5, 1024**2, 10, 0), api_key=KEY, transport=httpx.MockTransport(answer)), calls


def page(offset, ids, total=3, limit=2):
    return {
        "offset": offset,
        "limit": limit,
        "totalRecords": total,
        "opportunitiesData": [{"noticeId": i} for i in ids],
    }


def test_notice_offset_is_page_index_and_all_pages_reconcile():
    r, calls = reader([page(0, ["a", "b"]), page(1, ["c"])])
    with r:
        pages = list(r.opportunities(URL))
    assert [request.url.params["offset"] for request in calls] == ["0", "1"]
    assert sum(len(p.records) for p in pages) == 3


@pytest.mark.parametrize(
    "responses",
    [
        [page(0, ["a", "b"]), page(1, ["b"])],
        [page(0, ["a", "b"]), page(1, ["c"], total=4)],
        [page(0, ["a"])],
        [page(0, ["a", "b"]), page(0, ["c"])],
        [page(0, [], total=1)],
    ],
)
def test_notice_changed_count_duplicates_short_or_wrong_page_refuse(responses):
    r, _ = reader(responses)
    with r, pytest.raises(PagedJsonSourceError):
        list(r.opportunities(URL))


def test_notice_zero_is_observed_empty_and_page_budget_refuses():
    r, _ = reader([page(0, [], total=0)])
    with r:
        pages = list(r.opportunities(URL))
        assert pages[0].records == ()
    r, calls = reader([page(0, ["a", "b"], total=100)])
    with r, pytest.raises(PagedJsonSourceError, match="budget"):
        list(r.opportunities(URL, max_pages=2))
    assert len(calls) == 1


@pytest.mark.parametrize("status", [401, 403])
def test_notice_auth_refusal_aborts_after_one_request(status):
    r, calls = reader([status])
    with r, pytest.raises(CredentialRefusedError):
        list(r.opportunities(URL))
    assert len(calls) == 1


def test_exclusions_api_inherits_its_own_result_cap():
    r, calls = reader([{"totalRecords": 10001, "excludedEntity": [{"exclusionDetails": {}}]}], SamExclusionsReader)
    with r, pytest.raises(PagedJsonSourceError, match="10,000|10000|reach"):
        list(r.exclusions("https://api.sam.gov/entity-information/v4/exclusions?size=10&page=0"))
    assert len(calls) == 1
