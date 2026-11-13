"""Web archive captures: archive hosts only, one run budget, exact byte ranges, and digests recomputed here.

The WARC members are written here with warcio's own writer, so each test states
the payload and the digests it expects rather than trusting a fixture to.
"""

import gzip
import io
import json
from dataclasses import replace

import httpx
import pytest
from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

from spicy_docs.sources.web_archive import (
    COMMON_CRAWL,
    ArchiveCandidate,
    WaybackSelection,
    WebArchiveAcquirer,
    WebArchiveError,
    cc_index_locator,
    cc_record_locator,
    decode_archive_body,
    parse_cc_index,
    payload_sha1,
    read_warc_response,
)
from spicy_docs.transport import retry
from spicy_docs.transport.byte_range import content_range
from spicy_docs.transport.captured import CapturedBodyResponse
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


def test_locators_name_only_the_common_crawl_hosts():
    assert cc_index_locator("CC-MAIN-2026-43", "www.cbo.gov/publication/*") == (
        "https://index.commoncrawl.org/CC-MAIN-2026-43-index?url=www.cbo.gov/publication/*&output=json"
    )
    assert cc_index_locator("CC-MAIN-2026-43", "www.cbo.gov/publication/*", num_pages=True).endswith(
        "&showNumPages=true"
    )
    assert cc_record_locator(FILENAME) == "https://data.commoncrawl.org/" + FILENAME
    for bad in ("../etc/passwd.warc.gz", "crawl-data/CC-MAIN-2026-43/../../x.warc.gz", "https://www.cbo.gov/x"):
        with pytest.raises(WebArchiveError):
            cc_record_locator(bad)


WAYBACK_SELECTION = WaybackSelection("https://www.govinfo.gov/content/pkg/CRPT-119hrpt455.zip", "20260127", limit=5)
WAYBACK_BODY = b"PK\x03\x04exact archived payload"
WAYBACK_TIMESTAMP = "20260127142143"


@pytest.mark.parametrize("change", [lambda data: data[:-1], lambda data: data + gzip.compress(b"other")])
def test_wayback_gzip_requires_a_complete_single_member(change):
    body = b"<source>" + b"x" * 256 + b"</source>"
    original = CapturedBodyResponse("a", "a", 200, "text/xml", "2026-11-01T00:00:00Z", gzip.compress(body), "gzip")
    assert decode_archive_body(original, len(body)) == body
    with pytest.raises(WebArchiveError, match="decoded body exceeds"):
        decode_archive_body(original, len(body) - 1)
    with pytest.raises(WebArchiveError, match="incomplete or has trailing data"):
        decode_archive_body(replace(original, body=change(original.body)), len(body))


def wayback_index(*, original=WAYBACK_SELECTION.original_url, timestamp=WAYBACK_TIMESTAMP):
    # Shape of the retained 2026-11-07 CDX response; replace the payload with a small independent witness.
    body = json.dumps(
        [
            ["urlkey", "timestamp", "original", "mimetype", "statuscode", "digest", "length"],
            [
                "gov,govinfo)/content/pkg/crpt-119hrpt455.zip",
                timestamp,
                original,
                "application/zip",
                "200",
                payload_sha1(WAYBACK_BODY),
                "360613",
            ],
        ]
    ).encode()
    return httpx.Response(200, stream=httpx.ByteStream(body), headers={"content-type": "application/json"})


def wayback_payload(*, body=WAYBACK_BODY, memento="Tue, 27 Jan 2026 14:21:43 GMT"):
    return httpx.Response(
        200,
        stream=httpx.ByteStream(body),
        headers={
            "content-type": "application/zip",
            "memento-datetime": memento,
            "x-archive-orig-last-modified": "Tue, 27 Jan 2026 13:30:36 GMT",
        },
    )


def test_wayback_exact_index_replay_preserves_distinct_archive_and_retrieval_facts():
    transport = Transport(wayback_index(), wayback_payload())
    with acquirer(transport, max_requests=2) as client:
        index = client.acquire_wayback_index(WAYBACK_SELECTION)
        (row,) = index.candidates
        replay = client.acquire_wayback_replay(WAYBACK_SELECTION, index.capture, row)
    assert [str(call.url) for call in transport.calls] == [
        (
            "https://web.archive.org/cdx/search/cdx?url=https%3A%2F%2Fwww.govinfo.gov%2Fcontent%2Fpkg%2F"
            "CRPT-119hrpt455.zip&matchType=exact&from=20260127&to=20260127&output=json&limit=5"
        ),
        "https://web.archive.org/web/20260127142143id_/https://www.govinfo.gov/content/pkg/CRPT-119hrpt455.zip",
    ]
    assert replay.capture.body == WAYBACK_BODY
    fields = replay.receipt_fields()
    assert fields["authority"] == "archive" and fields["archive_operator"] == "Wayback Machine"
    assert fields["original_publisher_url"] == WAYBACK_SELECTION.original_url
    assert fields["archive_timestamp"] == WAYBACK_TIMESTAMP and fields["index_sha256"] == index.capture.sha256
    assert fields["index_digest"] == fields["payload_sha1"] == payload_sha1(WAYBACK_BODY)
    assert dict(replay.capture.response_headers)["x-archive-orig-last-modified"] == "Tue, 27 Jan 2026 13:30:36 GMT"
    assert "last_modified" not in fields


@pytest.mark.parametrize(
    ("body", "memento"),
    [
        (b"PK\x03\x04a different archived payload", "Tue, 27 Jan 2026 14:21:43 GMT"),
        (WAYBACK_BODY, "Tue, 27 Jan 2026 14:21:42 GMT"),
    ],
    ids=["other-bytes", "other-memento"],
)
def test_wayback_replay_refuses_other_bytes_or_capture_with_bounded_evidence(body, memento):
    transport = Transport(wayback_index(), wayback_payload(body=body, memento=memento))
    with acquirer(transport, max_requests=2) as client:
        index = client.acquire_wayback_index(WAYBACK_SELECTION)
        with pytest.raises(WebArchiveError, match="differs from the exact CDX row") as refusal:
            client.acquire_wayback_replay(WAYBACK_SELECTION, index.capture, index.candidates[0])
    assert len(transport.calls) == 2
    assert refusal.value.capture.body == body


def test_wayback_will_not_fetch_unindexed_or_out_of_scope_replay():
    transport = Transport(wayback_index(), wayback_index(timestamp="20260128142143"))
    with acquirer(transport, max_requests=2) as client:
        index = client.acquire_wayback_index(WAYBACK_SELECTION)
        with pytest.raises(WebArchiveError, match="requires the selected row"):
            client.acquire_wayback_replay(
                WAYBACK_SELECTION, index.capture, replace(index.candidates[0], timestamp="20260127142142")
            )
        assert len(transport.calls) == 1
        with pytest.raises(WebArchiveError, match="differs from the selected URL or day"):
            client.acquire_wayback_index(WAYBACK_SELECTION)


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


def test_an_index_5xx_spends_at_most_index_attempts_of_the_run_budget():
    transport = Transport(*(httpx.Response(504, stream=httpx.ByteStream(b"timeout")) for _ in range(3)))
    with acquirer(transport, max_requests=3) as client:
        with pytest.raises(RetryableHTTPStatusError):
            client.acquire_cc_index("CC-MAIN-2026-43", "www.cbo.gov/publication/*")
        assert (client.request_count, client.remaining_requests) == (2, 1)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.cbo.gov/publication/62720",
        "https://web.archive.org.example/web/20260917000000id_/https://www.cbo.gov/publication/62720",
        "https://user@web.archive.org/web/20260917000000id_/https://www.cbo.gov/publication/62720",
        "http://data.commoncrawl.org/" + FILENAME,
    ],
)
def test_a_host_outside_the_archives_is_refused_before_any_request(url):
    transport = Transport()
    with acquirer(transport) as client, pytest.raises(WebArchiveError, match="outside the web archives"):
        client._get(
            url,
            media_types=("text/html",),
            parse=lambda response, _: response,
            max_bytes=1024,
            operation="test",
            max_attempts=1,
        )
    assert transport.calls == []
