"""Web archive captures: archive hosts only, one run budget, exact byte ranges, and digests recomputed here.

The WARC members are written here with warcio's own writer, so each test states
the payload and the digests it expects rather than trusting a fixture to.
"""

import gzip
import io
import json

import httpx
import pytest
from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

from spicy_docs.sources.web_archive import (
    COMMON_CRAWL,
    ArchiveCandidate,
    WebArchiveAcquirer,
    WebArchiveError,
    cc_index_locator,
    cc_record_locator,
    parse_cc_index,
    parse_wayback_cdx,
    payload_sha1,
    read_warc_response,
    wayback_replay_locator,
    wayback_replay_original,
)
from spicy_docs.transport import retry
from spicy_docs.transport.byte_range import content_range
from spicy_docs.transport.http import RetryableHTTPStatusError

FILENAME = "crawl-data/CC-MAIN-2026-43/segments/1/warc/CC-MAIN-20261017050455-20261017080455-00576.warc.gz"
PAGE = b"<html><head><link rel='canonical' href='https://www.cbo.gov/publication/62720' /></head></html>"


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(retry.random, "uniform", lambda *_: 0)


def warc_member(payload=PAGE, *, target="https://www.cbo.gov/publication/62720", extra=None):
    """One gzip WARC response member as Common Crawl stores it: archived publisher headers, then the payload."""
    stream = io.BytesIO()
    writer = WARCWriter(stream, gzip=True)
    http = StatusAndHeaders("200 OK", [("Content-Type", "text/html"), ("x-datadome", "protected")], protocol="HTTP/1.1")
    headers = {"WARC-Payload-Digest": "sha1:" + payload_sha1(payload), **(extra or {})}
    record = writer.create_warc_record(
        target, "response", payload=io.BytesIO(payload), http_headers=http, warc_headers_dict=headers
    )
    writer.write_record(record)
    return stream.getvalue()


def candidate(member, *, digest=None, offset=1000):
    return ArchiveCandidate(
        operator=COMMON_CRAWL,
        original_url="https://www.cbo.gov/publication/62720",
        timestamp="20261017051839",
        status=200,
        mime="text/html",
        digest=digest or payload_sha1(PAGE),
        crawl_id="CC-MAIN-2026-43",
        filename=FILENAME,
        offset=offset,
        length=len(member),
        record_id="01a1484c-40cb-73ce-af0c-9c4367f65983",
    )


class Transport(httpx.MockTransport):
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        return next(self.responses)


def ranged(member, first, *, total=900_000_000, status=206, stated=None):
    last = first + len(member) - 1
    return httpx.Response(
        status,
        stream=httpx.ByteStream(member),
        headers={
            "content-type": "application/octet-stream",
            "content-range": stated or f"bytes {first}-{last}/{total}",
        },
    )


def acquirer(transport, max_requests=4):
    return WebArchiveAcquirer(max_requests=max_requests, min_request_interval_seconds=0, transport=transport)


# --- Content-Range: one reading shared by every ranged transfer ----------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("bytes 0-9/10", (0, 9, 10)),
        (" bytes 593181977-593194317/1073741824 ", (593181977, 593194317, 1073741824)),
        ("bytes 0-9/*", None),
        ("bytes */10", None),
        ("bytes 0-1,4-5/10", None),
        (None, None),
    ],
)
def test_content_range_reads_only_a_complete_numeric_range(value, expected):
    assert content_range(value) == expected


# --- locators: the archives, and nothing else --------------------------------------------------


def test_locators_name_only_the_archives_and_round_trip_a_wayback_replay():
    assert cc_index_locator("CC-MAIN-2026-43", "www.cbo.gov/publication/*") == (
        "https://index.commoncrawl.org/CC-MAIN-2026-43-index?url=www.cbo.gov/publication/*&output=json"
    )
    assert cc_index_locator("CC-MAIN-2026-43", "www.cbo.gov/publication/*", num_pages=True).endswith(
        "&showNumPages=true"
    )
    assert cc_record_locator(FILENAME) == "https://data.commoncrawl.org/" + FILENAME
    replay = wayback_replay_locator("20260917000000", "https://www.cbo.gov/system/files/2026-09/s4429.pdf")
    assert replay == "https://web.archive.org/web/20260917000000id_/https://www.cbo.gov/system/files/2026-09/s4429.pdf"
    assert wayback_replay_original(replay) == ("20260917000000", "https://www.cbo.gov/system/files/2026-09/s4429.pdf")
    assert wayback_replay_original("https://web.archive.org/web/20260917000000/https://x") is None
    for bad in ("../etc/passwd.warc.gz", "crawl-data/CC-MAIN-2026-43/../../x.warc.gz", "https://www.cbo.gov/x"):
        with pytest.raises(WebArchiveError):
            cc_record_locator(bad)


# --- index parsing -----------------------------------------------------------------------------


def test_cc_index_rows_keep_every_status_and_their_warc_location():
    lines = [
        {
            "url": "https://www.cbo.gov/publication/62720",
            "timestamp": "20261017051839",
            "status": "200",
            "mime": "text/html",
            "digest": "LMVQZWQMA5DI7UYCH2ATQ7ZTVHZC6CMU",
            "length": "12341",
            "offset": "593181977",
            "filename": FILENAME,
            "recordid": "r1",
        },
        {
            "url": "https://www.cbo.gov/publication/1",
            "timestamp": "20261017051840",
            "status": "403",
            "mime": "text/html",
            "digest": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            "length": "900",
            "offset": "1",
            "filename": FILENAME,
        },
    ]
    rows = parse_cc_index(b"\n".join(json.dumps(line).encode() for line in lines) + b"\n", crawl_id="CC-MAIN-2026-43")
    assert [(row.status, row.offset, row.length, row.crawl_id) for row in rows] == [
        (200, 593181977, 12341, "CC-MAIN-2026-43"),
        (403, 1, 900, "CC-MAIN-2026-43"),
    ]
    assert rows[0].byte_range == (593181977, 593181977 + 12341 - 1)
    with pytest.raises(WebArchiveError, match="no WARC location"):
        parse_cc_index(b'{"url": "u", "timestamp": "20261017051839"}', crawl_id="CC-MAIN-2026-43")


def test_wayback_cdx_rows_are_read_by_their_header_names():
    body = json.dumps(
        [
            ["urlkey", "timestamp", "original", "mimetype", "statuscode", "digest", "length"],
            [
                "gov,cbo)/system/files/2026-09/s4429.pdf",
                "20260917000000",
                "https://www.cbo.gov/system/files/2026-09/s4429.pdf",
                "application/pdf",
                "200",
                "ABCDEFGHABCDEFGHABCDEFGHABCDEFGH",
                "1000",
            ],
        ]
    ).encode()
    (row,) = parse_wayback_cdx(body)
    assert (row.operator, row.timestamp, row.status, row.filename) == ("Internet Archive", "20260917000000", 200, None)
    assert parse_wayback_cdx(b"") == ()


# --- WARC records: the payload digest is recomputed, never trusted ------------------------------


def test_a_warc_member_yields_the_stored_payload_and_the_archived_publisher_headers():
    record = read_warc_response(warc_member())
    assert record.payload == PAGE
    assert record.http_status == 200
    assert ("x-datadome", "protected") in record.publisher_headers
    assert record.target_uri == "https://www.cbo.gov/publication/62720"
    assert record.payload_digest == payload_sha1(PAGE)


def test_a_payload_that_differs_from_its_warc_digest_refuses():
    # warcio's writer states the true digest, so the stated one is replaced in the written bytes.
    written = gzip.decompress(warc_member()).replace(payload_sha1(PAGE).encode(), b"A" * 32)
    with pytest.raises(WebArchiveError, match="differs from WARC-Payload-Digest"):
        read_warc_response(gzip.compress(written))


def test_a_truncated_record_refuses():
    with pytest.raises(WebArchiveError, match="truncated"):
        read_warc_response(warc_member(extra={"WARC-Truncated": "length"}))


def test_bytes_that_are_not_a_warc_member_refuse():
    with pytest.raises(WebArchiveError):
        read_warc_response(b"not a warc")


# --- the acquirer: archive hosts, exact ranges, one budget -------------------------------------


def test_a_record_is_one_ranged_get_and_its_receipt_names_the_archive_coordinates():
    member = warc_member()
    transport = Transport(ranged(member, 1000))
    with acquirer(transport) as client:
        archived = client.acquire_cc_record(candidate(member))
    (call,) = transport.calls
    assert str(call.url) == "https://data.commoncrawl.org/" + FILENAME
    assert call.headers["Range"] == f"bytes=1000-{1000 + len(member) - 1}"
    assert call.headers["User-Agent"].startswith("spicy-docs-web-archive/")
    assert archived.capture.status_code == 206 and archived.capture.body == member
    fields = archived.receipt_fields(None)
    assert fields["authority"] == "archive" and fields["archive_operator"] == COMMON_CRAWL
    assert fields["original_publisher_url"] == "https://www.cbo.gov/publication/62720"
    assert (fields["crawl_id"], fields["warc_filename"], fields["warc_offset"], fields["warc_length"]) == (
        "CC-MAIN-2026-43",
        FILENAME,
        1000,
        len(member),
    )
    assert fields["index_digest"] == fields["payload_sha1"] == payload_sha1(PAGE)
    assert ["x-datadome", "protected"] in fields["archived_publisher_headers"]


@pytest.mark.parametrize(
    "answer",
    [
        lambda member: ranged(member, 1000, status=200),
        lambda member: ranged(member, 1000, stated="bytes 1001-2000/900000000"),
        lambda member: ranged(member, 1000, stated="bytes 0-9/*"),
        lambda member: ranged(member[:-1], 1000, stated=f"bytes 1000-{999 + len(member)}/900000000"),
    ],
    ids=["whole-file-200", "other-range", "unknown-total", "short-body"],
)
def test_an_answer_that_is_not_exactly_the_requested_range_refuses(answer):
    member = warc_member()
    with acquirer(Transport(answer(member))) as client, pytest.raises(WebArchiveError):
        client.acquire_cc_record(candidate(member))


def test_an_index_digest_that_differs_from_the_record_refuses():
    member = warc_member()
    with (
        acquirer(Transport(ranged(member, 1000))) as client,
        pytest.raises(WebArchiveError, match="index row's digest"),
    ):
        client.acquire_cc_record(candidate(member, digest="B" * 32))


def test_the_budget_bounds_the_acquirers_life_not_each_call():
    transport = Transport(
        *(httpx.Response(200, stream=httpx.ByteStream(b""), headers={"content-type": "text/x-ndjson"}) for _ in "abc")
    )
    with acquirer(transport, max_requests=2) as client:
        client.acquire_cc_index("CC-MAIN-2026-43", "www.cbo.gov/publication/*")
        client.acquire_cc_index("CC-MAIN-2026-42", "www.cbo.gov/publication/*")
        with pytest.raises(WebArchiveError, match="exhausted"):
            client.acquire_cc_index("CC-MAIN-2026-41", "www.cbo.gov/publication/*")
        assert (client.request_count, client.remaining_requests) == (2, 0)
    assert len(transport.calls) == 2


def test_a_wayback_503_spends_one_request_and_is_not_retried():
    transport = Transport(*(httpx.Response(503, stream=httpx.ByteStream(b"offline")) for _ in range(3)))
    with acquirer(transport, max_requests=3) as client:
        with pytest.raises(RetryableHTTPStatusError):
            client.acquire_wayback_cdx("cbo.gov/system/files/2026-")
        assert client.request_count == 1


def test_a_host_outside_the_archives_is_refused_before_any_request():
    transport = Transport()
    with acquirer(transport) as client, pytest.raises(WebArchiveError, match="outside the web archives"):
        client._get(
            "https://www.cbo.gov/publication/62720",
            media_types=("text/html",),
            parse=lambda response, _: response,
            max_bytes=1024,
            operation="test",
            max_attempts=1,
        )
    assert transport.calls == []
