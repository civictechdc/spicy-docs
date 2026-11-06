"""Official House CSV observations retain hierarchy, repeated rows and literal values."""

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.house_disbursements import (
    HouseDisbursementsAcquirer,
    HouseDisbursementsBudget,
    HouseDisbursementsSourceError,
    HouseDisbursementsUnavailableError,
    parse_house_disbursements_csv,
)
from spicy_docs.transport.captured import attached_capture
from spicy_docs.transport.credentials import CredentialRefusedError
from spicy_docs.transport.http import RetryableHTTPStatusError

FIXTURES = Path(__file__).parent / "fixtures" / "house_disbursements"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text())
NOW = datetime(2026, 11, 5, 18, 0, tzinfo=UTC)
URL = PROVENANCE["2026-q2-detail.csv"]["url"]


def original(name):
    return (FIXTURES / name).read_bytes()


def response(status, body=b"", **headers):
    return httpx.Response(status, stream=httpx.ByteStream(body), headers=headers)


def parsed(name):
    return parse_house_disbursements_csv(
        original(name), kind="detail" if "detail" in name else "summary", encoding=PROVENANCE[name]["encoding"]
    )


def sample(name, label):
    """Map a manually reviewed original record to its exact-byte fixture excerpt."""
    source_number = PROVENANCE[name]["sample_source_records"][label]
    coordinate = next(c for c in PROVENANCE[name]["coordinates"] if c["source_record_number"] == source_number)
    return next(r for r in parsed(name).iter_records() if r["record_number"] == coordinate["fixture_record_number"])


@pytest.mark.parametrize("name", [name for name, pin in PROVENANCE.items() if not pin["expected_refusal"]])
def test_official_excerpt_identity_row_membership_and_header_padding(name):
    body = original(name)
    result = parsed(name)
    pin = PROVENANCE[name]
    assert result.source_sha256 == pin["fixture_sha256"] == "sha256:" + hashlib.sha256(body).hexdigest()
    assert result.byte_size == len(body)
    assert result.encoding == pin["encoding"]
    assert len(result.rows) == len(pin["coordinates"])
    assert result.header[-1].endswith(" ")
    assert result.columns[-1] == ("AMOUNT" if "detail" in name else "QTD AMOUNT")
    records = list(result.iter_records())
    assert [r["record_number"] for r in records] == list(range(2, len(records) + 2))
    assert all(r["source_sha256"] == result.source_sha256 for r in records)
    assert all(r["line_start"] == r["line_end"] == r["record_number"] for r in records)


def test_layout_comes_from_header_not_report_year():
    assert parsed("2016-q1-detail.csv").layout == "detail-original"
    assert parsed("2022-q4-detail.csv").layout == "detail-identifiers"
    assert parsed("2026-q2-detail.csv").layout == "detail-identifiers"
    assert parsed("2016-q1-summary.csv").layout == "summary"


def test_source_identifiers_blanks_signs_and_unusual_dates_survive():
    first = sample("2026-q2-detail.csv", "first")["values"]
    assert first["ORGANIZATION CODE"] == "21SH203"
    assert first["FISCAL YEAR OR LEGISLATIVE YEAR"] == "LY2026"
    assert first["VENDOR ID"] == "33707"
    assert first["AMOUNT"] == "835.71"
    assert sample("2026-q2-detail.csv", "vendor_code")["values"]["VENDOR ID"] == "MEMFL18FRC"
    assert sample("2022-q4-detail.csv", "vendor_code")["values"]["VENDOR ID"] == "MEMTX27CLM"
    subtotal = sample("2026-q2-detail.csv", "subtotal")["values"]
    assert subtotal["SORT SEQUENCE"] == "SUBTOTAL"
    assert subtotal["DOCUMENT"] == subtotal["VENDOR ID"] == "   "
    total = sample("2026-q2-detail.csv", "organization_total")["values"]
    assert total["SORT SEQUENCE"] == "GRAND TOTAL FOR ORGANIZATION"
    assert sample("2026-q2-detail.csv", "negative")["values"]["AMOUNT"] == "-242.16"
    assert sample("2026-q2-detail.csv", "zero")["values"]["AMOUNT"] == "0"
    assert sample("2026-q2-detail.csv", "unusual_year")["values"]["PERFORM START DT"] == "14-MAR-0026"
    assert sample("2026-q2-detail.csv", "older_transaction_date")["values"]["TRANSACTION DATE"] == "19-Dec-24"


@pytest.mark.parametrize("name", ["2016-q1-detail.csv", "2022-q4-detail.csv", "2026-q2-detail.csv"])
def test_identical_publisher_rows_remain_separate_observations(name):
    first, second = sample(name, "duplicate_first"), sample(name, "duplicate_second")
    assert first["values"] == second["values"]
    assert first["record_number"] != second["record_number"]


def test_summary_keeps_both_amounts_and_totals():
    rows = list(parsed("2026-q2-summary.csv").iter_records())
    assert rows[0]["values"] == {
        "ORGANIZATION": "2026 OFFICE OF THE SPEAKER",
        "PROGRAM": "OFFICIAL EXPENSES - LEADERSHIP",
        "DESCRIPTION": "SUPPLIES AND MATERIALS",
        "YTD AMOUNT": "34998.78",
        "QTD AMOUNT": "3274.25",
    }
    assert rows[1]["values"]["DESCRIPTION"] == "OFFICIAL EXPENSES - LEADERSHIP TOTALS:"
    negative = sample("2026-q2-summary.csv", "negative")["values"]
    assert (negative["YTD AMOUNT"], negative["QTD AMOUNT"]) == ("-12.21", "-21.94")
    fiscal = sample("2016-q1-summary.csv", "zero")["values"]
    assert (fiscal["YTD AMOUNT"], fiscal["QTD AMOUNT"]) == ("2101558.18", "0")


def test_legacy_encoding_is_explicit_and_lossless():
    assert sample("2016-q1-detail.csv", "nonascii")["values"]["VENDOR NAME"] == "CITI PCARD-MILOS DELI & CAFÉ"
    with pytest.raises(HouseDisbursementsSourceError, match="not valid utf-8-sig"):
        parse_house_disbursements_csv(original("2016-q1-detail.csv"), kind="detail")


def test_2019_padding_leading_zero_identifiers_and_four_digit_years_survive():
    first = sample("2019-q1-detail.csv", "first")["values"]
    assert first["DOCUMENT"] == "01087620"
    assert first["TRANSACTION DATE"] == "28-FEB-2019"
    assert first["AMOUNT"].endswith(" ")
    assert "GUTIÉRREZ" in sample("2019-q1-detail.csv", "nonascii")["values"]["ORGANIZATION"]
    assert sample("2019-q1-summary.csv", "first")["values"]["QTD AMOUNT"].endswith(" ")


def test_2021_trailing_empty_field_is_retained_but_misaligned_original_refuses():
    body = original("2021-q1-detail.csv")
    assert "sha256:" + hashlib.sha256(body).hexdigest() == PROVENANCE["2021-q1-detail.csv"]["fixture_sha256"]
    with pytest.raises(HouseDisbursementsSourceError, match="nonempty unnamed trailing field"):
        parse_house_disbursements_csv(body, kind="detail")
    # The last fixture record is the independently reviewed malformed source
    # row 92784. This smaller excerpt establishes the ordinary padded shape.
    normal_excerpt = b"".join(body.splitlines(keepends=True)[:-1])
    result = parse_house_disbursements_csv(normal_excerpt, kind="detail")
    assert result.layout == "detail-original-trailing-empty"
    assert result.header[-1] == ""
    assert result.columns[-1] == "AMOUNT"
    assert all(len(row.cells) == 13 and row.cells[-1] == "" for row in result.rows)
    assert all(row["unnamed_fields"] == ("",) for row in result.iter_records())
    assert all("" not in row["values"] for row in result.iter_records())


def summary_csv(*rows):
    """Synthetic edge cases, distinct from the pinned publisher excerpts."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["ORGANIZATION", "PROGRAM", "DESCRIPTION", "YTD AMOUNT", "QTD AMOUNT"])
    writer.writerows(rows)
    return stream.getvalue().encode()


def test_csv_quotes_newlines_bom_and_literal_empty_values():
    body = b"\xef\xbb\xbf" + summary_csv(["Office, A", "", 'Text "quoted"\r\ncontinued', "0001.20", "   "])
    result = parse_house_disbursements_csv(body, kind="summary")
    record = next(result.iter_records())
    assert (record["record_number"], record["line_start"], record["line_end"]) == (2, 2, 3)
    assert record["values"] == {
        "ORGANIZATION": "Office, A",
        "PROGRAM": "",
        "DESCRIPTION": 'Text "quoted"\r\ncontinued',
        "YTD AMOUNT": "0001.20",
        "QTD AMOUNT": "   ",
    }


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html><title>Access denied</title></html>",
        summary_csv(),
        summary_csv(["Office", "Program", "Description", "1", "2"]) + b"\n",
        summary_csv(["Office", "Program", "Description", "1"]),
        summary_csv(["Office", "Program", "Description", "1", "2", "extra"]),
        summary_csv(["Office", "Program", "Description", "1", "2"]) + b'"unterminated',
        summary_csv(["Office", "Program", "Description", "1", "2"]).replace(b"YTD AMOUNT", b"QTD AMOUNT"),
        summary_csv(["Office", "Program", "Description", "1", "2"]).replace(b"YTD AMOUNT", b"FUTURE AMOUNT"),
        summary_csv(["Office", "Program", "Description", "1", "2"]) + b"\x00",
        summary_csv(["Office", "Program", "Description", "1", "2"]) + b"\xff",
    ],
)
def test_bad_shapes_encodings_and_incomplete_records_refuse_whole_file(body):
    with pytest.raises(HouseDisbursementsSourceError):
        parse_house_disbursements_csv(body, kind="summary")


def test_wrong_kind_and_bounds_refuse():
    body = original("2026-q2-detail.csv")
    for options in ({"kind": "summary"}, {"kind": "detail", "max_bytes": 1}, {"kind": "detail", "max_rows": 1}):
        with pytest.raises(ValueError):
            parse_house_disbursements_csv(body, **options)
    for kwargs in ({"max_rows": 0}, {"max_rows": True}, {"max_bytes": 0}, {"max_requests": 0}):
        with pytest.raises(ValueError):
            HouseDisbursementsBudget(**kwargs)


def test_acquisition_retains_exact_response_and_replays_offline():
    body = original("2026-q2-detail.csv")
    sent = []

    def serve(request):
        sent.append((request.method, str(request.url)))
        return response(200, body, **{"Content-Type": "text/csv; charset=UTF-8"})

    with HouseDisbursementsAcquirer(transport=httpx.MockTransport(serve), clock=lambda: NOW) as client:
        result, capture = client.acquire_csv(URL, kind="detail")
        assert client.request_count == 1
    assert sent == [("GET", URL)]
    assert capture.body == body
    assert capture.observed_at == "2026-11-05T18:00:00Z"
    assert result.source_sha256 == capture.sha256
    assert result == parse_house_disbursements_csv(capture.body, kind="detail")


@pytest.mark.parametrize("status", [401, 403, 404, 410, 502])
def test_http_failure_never_becomes_empty_success(status):
    transport = httpx.MockTransport(lambda request: response(status, b"refused"))
    expected = (
        CredentialRefusedError
        if status in (401, 403)
        else (HouseDisbursementsUnavailableError if status in (404, 410) else RetryableHTTPStatusError)
    )
    with HouseDisbursementsAcquirer(transport=transport, budget=HouseDisbursementsBudget(max_requests=1)) as client:
        with pytest.raises(expected) as refusal:
            client.acquire_csv(URL, kind="detail")
        assert client.request_count == 1
    assert refusal.value.house_disbursements_acquisition["kind"] == "detail"


@pytest.mark.parametrize("media_type", ["text/html", "text/csv"])
def test_challenge_page_retains_refusal_capture(media_type):
    body = b"<html><title>Access denied</title></html>"
    transport = httpx.MockTransport(lambda request: response(200, body, **{"Content-Type": media_type}))
    with (
        HouseDisbursementsAcquirer(transport=transport) as client,
        pytest.raises(HouseDisbursementsSourceError) as refusal,
    ):
        client.acquire_csv(URL, kind="detail")
    assert attached_capture(refusal.value).body == body


@pytest.mark.parametrize(
    "url",
    [
        "http://www.house.gov/sites/default/files/example.csv",
        "https://example.org/sites/default/files/example.csv",
        "https://www.house.gov.evil.example/sites/default/files/example.csv",
        "https://www.house.gov/sites/default/files/example.csv?api_key=secret",
        "https://www.house.gov/sites/default/files/example.csv#other",
        "https://www.house.gov/sites/default/files/../example.csv",
        "https://www.house.gov/sites/default/files/%2e%2e/example.csv",
        "https://www.house.gov/sites/default/files/example.pdf",
    ],
)
def test_nonofficial_or_ambiguous_urls_refuse_before_dispatch(url):
    def unexpected(request):
        pytest.fail("invalid URL dispatched")

    with HouseDisbursementsAcquirer(transport=httpx.MockTransport(unexpected)) as client:
        with pytest.raises(HouseDisbursementsSourceError):
            client.acquire_csv(url, kind="detail")
        assert client.request_count == 0


def test_redirect_to_another_csv_cannot_change_selection():
    def serve(request):
        if str(request.url) == URL:
            return response(302, Location="https://www.house.gov/sites/default/files/other.csv")
        return response(200, original("2026-q2-detail.csv"), **{"Content-Type": "text/csv"})

    with (
        HouseDisbursementsAcquirer(transport=httpx.MockTransport(serve)) as client,
        pytest.raises(HouseDisbursementsSourceError, match="HTTP 302"),
    ):
        client.acquire_csv(URL, kind="detail")
