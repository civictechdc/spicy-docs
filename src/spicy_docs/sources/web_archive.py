"""Archived copies of publisher pages, found and fetched from public web archives and never from the publisher.

A publisher that walls its own pages (cbo.gov behind DataDome, ``sources/cbo.py``)
can still be read where a public archive captured it: Common Crawl's per-crawl
URL index names every capture's WARC file, offset and length, and one ranged GET
on ``data.commoncrawl.org`` returns that capture's gzip member -- the archive's
own bytes, retained as the original. For the Wayback Machine, an exact-URL,
single-day CDX index lookup names captures. A selected successful row permits
one raw ``id_`` replay. The bytes must match that row's payload digest; a
different capture, rewritten response or redirect is a refusal.

:class:`WebArchiveAcquirer` owns the archive-host allowlist, a fixed project
user agent and **one** request budget for its whole life: every capture chains
onto it (``reset_budget=False``), so ``max_requests`` bounds a run, not a call,
and retries are capped per call so a 503 cannot spend the rest of it.

Index reads are one prefix query per crawl (``www.cbo.gov/publication/*``),
never one per publication; a caller joins the rows to its own identities in
memory. ``cdx_toolkit`` was considered and not used: it issues its own
``requests`` calls, so its index responses would escape this budget, its
pacing and the retained index bytes a receipt's ``index_sha256`` names.
``warcio`` parses the WARC member. The payload's SHA-1 is recomputed here over
the stored payload bytes -- the bytes Common Crawl hashed, measured on
publications 62589 and 62720 -- and must equal both the record's
``WARC-Payload-Digest`` and the index row's ``digest``; those two are the
archive's statements about itself, so the recomputation (stdlib ``hashlib``,
not warcio) is the one independent check and their agreement is not a second.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING
from urllib.parse import urlencode, urlsplit

from spicy_docs.transport.captured import CapturedBodyResponse
from spicy_docs.transport.credentials import CredentialRefusedError
from spicy_docs.transport.source_acquirer import (
    SourceAcquirer,
    bare_media_type,
    check_byte_bound,
    check_final_url,
    check_payload,
    check_timing,
    utc_now,
)

if TYPE_CHECKING:
    import httpx

COMMON_CRAWL = "Common Crawl"
WAYBACK = "Wayback Machine"
CC_INDEX_HOST = "index.commoncrawl.org"
CC_DATA_HOST = "data.commoncrawl.org"
WAYBACK_HOST = "web.archive.org"
WAYBACK_CDX_URL = f"https://{WAYBACK_HOST}/cdx/search/cdx"
ARCHIVE_INTERVAL_SECONDS = 1.0
#: Every host this module may request. A locator naming any other host refuses before a request is made.
ARCHIVE_HOSTS = frozenset({CC_INDEX_HOST, CC_DATA_HOST, WAYBACK_HOST})
ARCHIVE_USER_AGENT = "spicy-docs-web-archive/1.0 (+https://github.com/civictechdc/spicy-docs)"

#: One crawl's index of www.cbo.gov/publication/* was 993,125 bytes on 2026-10-30; 32 MiB bounds any page.
MAX_INDEX_BYTES = 32 * 1024 * 1024
#: A WARC record is one capture; the largest CBO PDF records are a few MiB.
MAX_RECORD_BYTES = 64 * 1024 * 1024

INDEX_MEDIA_TYPES = ("text/x-ndjson", "application/x-ndjson", "application/json", "text/plain")
RECORD_MEDIA_TYPES = ("application/octet-stream", "binary/octet-stream", "application/gzip", "application/x-gzip")

_CRAWL_ID = re.compile(r"CC-MAIN-[0-9]{4}-[0-9]{2}")
_TIMESTAMP = re.compile(r"[0-9]{14}")
_DIGEST = re.compile(r"(?:sha1:)?([A-Z2-7]{32})")
_WARC_FILENAME = re.compile(r"crawl-data/CC-MAIN-[0-9]{4}-[0-9]{2}/[A-Za-z0-9._/-]+\.warc\.gz")
_WAYBACK_FIELDS = ("urlkey", "timestamp", "original", "mimetype", "statuscode", "digest", "length")
WAYBACK_RESPONSE_HEADERS = ("memento-datetime", "x-archive-orig-content-type", "x-archive-orig-last-modified")


class WebArchiveError(ValueError):
    """An archive's answer cannot establish an archived capture."""


class WebArchiveUnavailableError(WebArchiveError):
    def __init__(self, capture: CapturedBodyResponse) -> None:
        super().__init__(f"web archive answered HTTP {capture.status_code}")
        self.capture = capture


@dataclass(frozen=True, slots=True)
class ArchiveCandidate:
    """One archived capture as an archive's index lists it, every value as the index spelled it.

    ``digest`` is the index's base32 SHA-1 of the payload. ``length`` names
    the WARC record length, not the payload length. Common Crawl also states
    ``filename`` and ``offset`` to locate the record.
    """

    operator: str
    original_url: str
    timestamp: str
    status: int | None
    mime: str | None
    digest: str | None
    crawl_id: str | None = None
    filename: str | None = None
    offset: int | None = None
    length: int | None = None
    record_id: str | None = None

    @property
    def byte_range(self) -> tuple[int, int]:
        if self.offset is None or self.length is None:
            raise WebArchiveError("only a Common Crawl candidate has a byte range")
        return self.offset, self.offset + self.length - 1


def _archive_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in ARCHIVE_HOSTS or parts.fragment:
        raise WebArchiveError(f"refusing a request outside the web archives: {parts.hostname}")
    return url


def cc_index_locator(crawl_id: str, url_pattern: str, *, page: int | None = None, num_pages: bool = False) -> str:
    """One crawl's URL index for a prefix pattern (``www.cbo.gov/publication/*``), JSON lines."""
    if not _CRAWL_ID.fullmatch(crawl_id):
        raise WebArchiveError("crawl_id must be CC-MAIN-YYYY-WW")
    query: dict[str, str] = {"url": url_pattern, "output": "json"}
    if num_pages:
        query["showNumPages"] = "true"
    elif page is not None:
        if isinstance(page, bool) or not isinstance(page, int) or page < 0:
            raise WebArchiveError("page must be a nonnegative integer")
        query["page"] = str(page)
    return f"https://{CC_INDEX_HOST}/{crawl_id}-index?" + urlencode(query, safe="/*:")


def cc_record_locator(filename: str) -> str:
    if not isinstance(filename, str) or not _WARC_FILENAME.fullmatch(filename) or ".." in filename:
        raise WebArchiveError("Common Crawl filename is not a crawl-data WARC path")
    return f"https://{CC_DATA_HOST}/{filename}"


def _int(value: object) -> int | None:
    return int(value) if isinstance(value, str) and value.isascii() and value.isdecimal() else None


def _original_url(url: str, error_type: type[ValueError]) -> tuple[str, str]:
    try:
        parts = urlsplit(url)
    except ValueError as error:
        raise error_type("Wayback requires an exact public HTTP(S) URL") from error
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.netloc != parts.hostname
        or not parts.path.startswith("/")
        or any(c in url for c in "?#*\\")
        or any(c.isspace() or ord(c) < 32 for c in url)
    ):
        raise error_type("Wayback requires an exact public HTTP(S) URL without a query")
    return parts.hostname, parts.path


def wayback_time(timestamp: str, *, error_type: type[ValueError] = WebArchiveError) -> datetime:
    if not isinstance(timestamp, str) or not _TIMESTAMP.fullmatch(timestamp):
        raise error_type("Wayback requires a 14-digit capture timestamp")
    try:
        return datetime.strptime(timestamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError as error:
        raise error_type("Wayback capture timestamp is not a calendar instant") from error


def wayback_replay_url(original: str, timestamp: str, *, error_type: type[ValueError] = WebArchiveError) -> str:
    """Name one raw replay of the selected publisher URL and capture time."""
    _original_url(original, error_type)
    wayback_time(timestamp, error_type=error_type)
    return f"https://{WAYBACK_HOST}/web/{timestamp}id_/{original}"


def decode_archive_body(
    capture: CapturedBodyResponse, max_bytes: int, *, error_type: type[ValueError] = WebArchiveError
) -> bytes:
    """Decode one complete gzip member within the caller's bound; retain the served bytes separately."""
    body = check_payload(capture.body, max_bytes, label="Archived body", error_type=error_type)
    if capture.content_encoding == "identity":
        return body
    if capture.content_encoding != "gzip":
        raise error_type("Archived body uses unsupported content encoding")
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        body = decoder.decompress(body, max_bytes + 1)
    except zlib.error as error:
        raise error_type("Archived gzip body is malformed") from error
    if len(body) > max_bytes or decoder.unconsumed_tail:
        raise error_type("Archived decoded body exceeds its byte bound")
    if not decoder.eof or decoder.unused_data:
        raise error_type("Archived gzip body is incomplete or has trailing data")
    return body


@dataclass(frozen=True, slots=True)
class WaybackSelection:
    """One exact public URL on one UTC day; the CDX query is a capped discovery view."""

    original_url: str
    day: str
    limit: int = 20

    def __post_init__(self) -> None:
        if not isinstance(self.original_url, str):
            raise WebArchiveError("Wayback selection needs an exact public URL")
        _original_url(self.original_url, WebArchiveError)
        if not isinstance(self.day, str) or not re.fullmatch(r"[0-9]{8}", self.day):
            raise WebArchiveError("Wayback index day must be YYYYMMDD")
        try:
            date.fromisoformat(self.day)
        except ValueError as error:
            raise WebArchiveError("Wayback index day is not a calendar date") from error
        if type(self.limit) is not int or not 1 <= self.limit <= 100:
            raise WebArchiveError("Wayback index limit must be 1..100")

    @property
    def index_url(self) -> str:
        query = urlencode(
            {
                "url": self.original_url,
                "matchType": "exact",
                "from": self.day,
                "to": self.day,
                "output": "json",
                "limit": self.limit,
            }
        )
        return f"{WAYBACK_CDX_URL}?{query}"


def read_wayback_index(capture: CapturedBodyResponse, selection: WaybackSelection) -> IndexRead:
    """Read an exact retained CDX answer; refuse other URLs or out-of-scope rows."""
    _check_wayback_capture(capture, selection.index_url)
    if bare_media_type(capture.content_type) not in INDEX_MEDIA_TYPES:
        raise WebArchiveError("Wayback CDX content type does not name index data")
    try:
        rows = json.loads(capture.body)
    except ValueError as error:
        raise WebArchiveError("Wayback CDX answer is not JSON") from error
    if rows == []:
        return IndexRead((), capture)
    if not isinstance(rows, list) or rows[:1] != [list(_WAYBACK_FIELDS)] or len(rows) - 1 > selection.limit:
        raise WebArchiveError("Wayback CDX answer differs from the selected fields or limit")
    candidates = []
    for row in rows[1:]:
        if (
            not isinstance(row, list)
            or len(row) != len(_WAYBACK_FIELDS)
            or not all(isinstance(value, str) for value in row)
        ):
            raise WebArchiveError("Wayback CDX row differs from the stated fields")
        _, timestamp, original, mime, status, digest, length = row
        if (
            original != selection.original_url
            or not _TIMESTAMP.fullmatch(timestamp)
            or not timestamp.startswith(selection.day)
        ):
            raise WebArchiveError("Wayback CDX row differs from the selected URL or day")
        wayback_time(timestamp)
        candidates.append(
            ArchiveCandidate(
                operator=WAYBACK,
                original_url=original,
                timestamp=timestamp,
                status=_int(status),
                mime=mime,
                digest=digest,
                length=_int(length),
            )
        )
    return IndexRead(tuple(candidates), capture)


def _check_wayback_capture(
    capture: CapturedBodyResponse, url: str, error_type: type[ValueError] = WebArchiveError
) -> None:
    if capture.method != "GET" or capture.status_code != 200 or capture.requested_url != url:
        raise error_type("Wayback capture does not match the exact requested GET")
    check_final_url(
        capture.resolved_url,
        url,
        error_type=error_type,
        message="Wayback final URL differs from the exact requested capture",
    )


@dataclass(frozen=True, slots=True)
class WaybackCdxScope:
    """One exact file or the files immediately inside a publisher directory."""

    url: str
    media_type: str
    prefix: bool = False

    @property
    def index_url(self) -> str:
        host, path = _original_url(self.url, WebArchiveError)
        query = [("url", host + path), ("output", "json"), ("fl", "timestamp,original,digest"),
                 ("filter", "statuscode:200"), ("filter", f"mimetype:{self.media_type}")]  # fmt: skip
        if self.prefix:
            query.append(("matchType", "prefix"))
        return f"{WAYBACK_CDX_URL}?{urlencode(query)}"


@dataclass(frozen=True, slots=True)
class WaybackCdxCapture:
    original: str
    timestamp: str
    digest: str

    @property
    def captured_at(self) -> datetime:
        return wayback_time(self.timestamp)

    @property
    def replay_url(self) -> str:
        return wayback_replay_url(self.original, self.timestamp)


def newest_wayback_captures(
    body: bytes, scope: WaybackCdxScope, *, error_type: type[ValueError] = WebArchiveError
) -> dict[tuple[str, str], WaybackCdxCapture]:
    """Select the newest indexed capture per file from the filtered, retained CDX format."""
    host, path = _original_url(scope.url, error_type)
    try:
        rows = json.loads(body)
    except ValueError as error:
        raise error_type("Internet Archive CDX answer is not JSON") from error
    if not isinstance(rows, list) or (rows and rows[0] != ["timestamp", "original", "digest"]):
        raise error_type("Internet Archive CDX answer does not have the requested fields")
    newest: dict[tuple[str, str], WaybackCdxCapture] = {}
    for row in rows[1:]:
        try:
            if not isinstance(row, list) or len(row) != 3 or not all(isinstance(value, str) for value in row):
                raise ValueError("a CDX row must contain three strings")
            timestamp, original, digest = row
            wayback_time(timestamp)
            _bare_digest(digest, "Wayback CDX payload digest")
            original_host, original_path = _original_url(original, WebArchiveError)
            same_file = original_path == path
            if scope.prefix:
                tail = original_path.removeprefix(path)
                same_file = path.endswith("/") and tail != original_path and bool(tail) and "/" not in tail
            if original_host != host or not same_file:
                raise ValueError("Wayback CDX row lies outside the selected scope")
        except ValueError as error:
            raise error_type(f"Internet Archive CDX row is malformed: {error}") from error
        key = original_host, original_path
        prior = newest.get(key)
        if prior is None or timestamp > prior.timestamp:
            newest[key] = WaybackCdxCapture(original, timestamp, digest)
        elif timestamp == prior.timestamp and digest != prior.digest:
            raise error_type("Internet Archive CDX has conflicting digests for one file and capture time")
    return newest


class WaybackFallback:
    """Run-scoped archive rung on the source's own client, after its publisher ladder refuses."""

    def __init__(self, source: SourceAcquirer, *, interval_seconds: float = ARCHIVE_INTERVAL_SECONDS) -> None:
        check_timing(1.0, interval_seconds)
        self._source = source
        self._interval = interval_seconds
        self._last = 0.0
        self._indexes: dict[WaybackCdxScope, tuple[dict[tuple[str, str], WaybackCdxCapture], str] | None] = {}
        self.unavailable = False

    def _request[Result](
        self,
        url: str,
        *,
        parse: Callable[[CapturedBodyResponse, int], Result],
        media_types: tuple[str, ...],
        max_bytes: int,
        unavailable: Callable[[CapturedBodyResponse], Exception],
        context: dict[str, object],
        replay: bool = False,
        reset_budget: bool = True,
    ) -> tuple[Result, CapturedBodyResponse]:
        # The transport is optional for offline CDX/replay readers.
        from spicy_docs.transport.http import RetryableHTTPStatusError

        wait = self._last + self._interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return self._source.capture_validated(
                _archive_url(url),
                media_types=media_types,
                parse=parse,
                max_bytes=max_bytes,
                unavailable=unavailable,
                context={**context, "url": url},
                allow_gzip=replay,
                max_attempts=1,
                reset_budget=reset_budget,
            )
        except (ConnectionError, TimeoutError, RetryableHTTPStatusError, CredentialRefusedError):
            # A service-wide failure retires the Archive, but one bad row or absent file does not.
            self.unavailable = True
            raise
        finally:
            self._last = time.monotonic()

    def read[Result](
        self,
        url: str,
        *,
        scope: WaybackCdxScope,
        read: Callable[[bytes], Result],
        media_types: tuple[str, ...],
        max_bytes: int,
        unavailable: Callable[[CapturedBodyResponse], Exception],
        context: dict[str, object],
    ) -> tuple[Result, CapturedBodyResponse, WaybackCdxCapture, str] | None:
        """Return a verified replay and its index hash, or no indexed capture. Failed scopes stay unread."""
        if self.unavailable:
            return None
        error_type = self._source.error_type
        key = _original_url(url, error_type)
        new_index = scope not in self._indexes
        if new_index:
            self._indexes[scope] = None
            index_url = scope.index_url

            def parse_index(response: CapturedBodyResponse, _: int):
                _check_wayback_capture(response, index_url, error_type)
                return newest_wayback_captures(response.body, scope, error_type=error_type)

            captures, index = self._request(
                index_url,
                parse=parse_index,
                media_types=("application/json",),
                max_bytes=max_bytes,
                unavailable=unavailable,
                context={**context, "operation": "wayback-index"},
            )
            self._indexes[scope] = captures, index.sha256
        cached = self._indexes[scope]
        if cached is None or (row := cached[0].get(key)) is None:
            return None

        def parse_replay(response: CapturedBodyResponse, limit: int) -> Result:
            _prove_wayback_replay(response, row.replay_url, row.timestamp, row.digest, error_type)
            return read(decode_archive_body(response, limit, error_type=error_type))

        result, capture = self._request(
            row.replay_url,
            parse=parse_replay,
            media_types=media_types,
            max_bytes=max_bytes,
            unavailable=unavailable,
            context={**context, "original_url": url},
            replay=True,
            reset_budget=not new_index,
        )
        return result, capture, row, cached[1]


def parse_cc_num_pages(body: bytes) -> int:
    try:
        pages = json.loads(body)["pages"]
    except (ValueError, KeyError, TypeError) as error:
        raise WebArchiveError("Common Crawl showNumPages answer is not {'pages': N}") from error
    if isinstance(pages, bool) or not isinstance(pages, int) or pages < 0:
        raise WebArchiveError("Common Crawl showNumPages answer is not a page count")
    return pages


def parse_cc_index(body: bytes, *, crawl_id: str) -> tuple[ArchiveCandidate, ...]:
    """Every row of one Common Crawl index answer, in index order; a row without a WARC location refuses."""
    rows: list[ArchiveCandidate] = []
    for number, line in enumerate(body.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as error:
            raise WebArchiveError(f"Common Crawl index line {number} is not JSON") from error
        if not isinstance(row, dict):
            raise WebArchiveError(f"Common Crawl index line {number} is not an object")
        filename, offset, length = row.get("filename"), _int(row.get("offset")), _int(row.get("length"))
        if not isinstance(filename, str) or offset is None or not length:
            raise WebArchiveError(f"Common Crawl index line {number} states no WARC location")
        if not isinstance(row.get("url"), str) or not _TIMESTAMP.fullmatch(str(row.get("timestamp"))):
            raise WebArchiveError(f"Common Crawl index line {number} states no URL and timestamp")
        rows.append(
            ArchiveCandidate(
                operator=COMMON_CRAWL,
                original_url=row["url"],
                timestamp=row["timestamp"],
                status=_int(row.get("status")),
                mime=row.get("mime"),
                digest=row.get("digest"),
                crawl_id=crawl_id,
                filename=filename,
                offset=offset,
                length=length,
                record_id=row.get("recordid"),
            )
        )
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class WarcResponse:
    """The one ``response`` record a Common Crawl gzip member holds, its payload exactly as stored."""

    record_id: str
    target_uri: str
    warc_date: str
    payload_digest: str
    http_status: int
    publisher_headers: tuple[tuple[str, str], ...]
    payload: bytes


def payload_sha1(payload: bytes) -> str:
    """The base32 SHA-1 web archives state as a payload digest."""
    return base64.b32encode(hashlib.sha1(payload).digest()).decode("ascii")


def _bare_digest(value: str | None, label: str) -> str:
    match = _DIGEST.fullmatch(value or "")
    if match is None:
        raise WebArchiveError(f"{label} is not a base32 SHA-1")
    return match[1]


def read_warc_response(member: bytes) -> WarcResponse:
    """Parse one gzip WARC member with warcio; its recomputed payload SHA-1 must equal ``WARC-Payload-Digest``.

    The payload is the stored HTTP entity, before any content decoding: the
    bytes the archive hashed, and so the bytes a recomputation can check.
    """
    from warcio.archiveiterator import ArchiveIterator

    records = []
    try:
        for record in ArchiveIterator(io.BytesIO(member), check_digests=False):
            if record.rec_type != "response":
                raise WebArchiveError(f"WARC record is a {record.rec_type}, not a response")
            if record.rec_headers.get_header("WARC-Truncated"):
                # Common Crawl cuts payloads at its fetch limit; a cut PDF is not the publisher's document.
                raise WebArchiveError("WARC record payload is truncated")
            headers = record.http_headers
            records.append(
                WarcResponse(
                    record_id=record.rec_headers.get_header("WARC-Record-ID") or "",
                    target_uri=record.rec_headers.get_header("WARC-Target-URI") or "",
                    warc_date=record.rec_headers.get_header("WARC-Date") or "",
                    payload_digest=_bare_digest(
                        record.rec_headers.get_header("WARC-Payload-Digest"), "WARC-Payload-Digest"
                    ),
                    http_status=int(headers.get_statuscode()),
                    publisher_headers=tuple((name, value) for name, value in headers.headers),
                    payload=record.raw_stream.read(),
                )
            )
    except WebArchiveError:
        raise
    except Exception as error:  # warcio raises its own and stdlib errors on a malformed member
        raise WebArchiveError("Common Crawl record is not a readable WARC member") from error
    if len(records) != 1:
        raise WebArchiveError(f"Common Crawl record holds {len(records)} response records, not one")
    response = records[0]
    if payload_sha1(response.payload) != response.payload_digest:
        raise WebArchiveError("WARC payload SHA-1 differs from WARC-Payload-Digest")
    return response


@dataclass(frozen=True, slots=True)
class IndexRead:
    """One index answer: its rows and the retained capture a receipt's ``index_sha256`` names."""

    candidates: tuple[ArchiveCandidate, ...]
    capture: CapturedBodyResponse


def _wayback_replay_identity(
    selection: WaybackSelection, index: CapturedBodyResponse, candidate: ArchiveCandidate
) -> tuple[str, str, str]:
    if candidate not in read_wayback_index(index, selection).candidates:
        raise WebArchiveError("Wayback replay requires the selected row of an exact retained CDX answer")
    if candidate.status != 200 or not candidate.mime or candidate.mime in {"-", "warc/revisit"}:
        raise WebArchiveError("Wayback replay requires an indexed successful response with a media type")
    digest = _bare_digest(candidate.digest, "Wayback CDX payload digest")
    return wayback_replay_url(candidate.original_url, candidate.timestamp), candidate.mime, digest


@dataclass(frozen=True, slots=True)
class WaybackReplay:
    """One raw replay, checked against an exact CDX row and separately retained index response."""

    candidate: ArchiveCandidate
    capture: CapturedBodyResponse
    index: CapturedBodyResponse
    payload_digest: str

    def receipt_fields(self) -> dict[str, object]:
        return {
            "authority": "archive",
            "archive_operator": self.candidate.operator,
            "original_publisher_url": self.candidate.original_url,
            "archive_timestamp": self.candidate.timestamp,
            "index_url": self.index.requested_url,
            "index_sha256": self.index.sha256,
            "index_digest": self.candidate.digest,
            "payload_sha1": self.payload_digest,
            "warc_length": self.candidate.length,
            "archived_http_status": self.candidate.status,
        }


def read_wayback_replay(
    capture: CapturedBodyResponse, selection: WaybackSelection, index: CapturedBodyResponse, candidate: ArchiveCandidate
) -> WaybackReplay:
    """Prove a replay matches the indexed bytes, without interpreting the original document."""
    url, mime, digest = _wayback_replay_identity(selection, index, candidate)
    return _check_wayback_replay(capture, candidate, index, url, mime, digest)


def _check_wayback_replay(
    capture: CapturedBodyResponse,
    candidate: ArchiveCandidate,
    index: CapturedBodyResponse,
    url: str,
    mime: str,
    digest: str,
) -> WaybackReplay:
    if bare_media_type(capture.content_type) != mime:
        raise WebArchiveError("Wayback replay media type differs from the exact CDX row")
    actual = _prove_wayback_replay(capture, url, candidate.timestamp, digest, WebArchiveError)
    return WaybackReplay(candidate, capture, index, actual)


def _prove_wayback_replay(
    capture: CapturedBodyResponse, url: str, timestamp: str, digest: str, error_type: type[ValueError]
) -> str:
    _check_wayback_capture(capture, url, error_type)
    for name, value in capture.response_headers:
        if name.lower() == "memento-datetime":
            try:
                observed = parsedate_to_datetime(value)
            except ValueError as error:
                raise error_type("Wayback replay has an invalid Memento-Datetime") from error
            if observed.tzinfo is None or observed.astimezone(UTC).strftime("%Y%m%d%H%M%S") != timestamp:
                raise error_type("Wayback replay Memento-Datetime differs from the exact CDX row")
    actual = payload_sha1(capture.body)
    if actual != _bare_digest(digest, "Wayback CDX payload digest"):
        raise error_type("Wayback replay payload SHA-1 differs from the exact CDX row")
    return actual


@dataclass(frozen=True, slots=True)
class ArchivedRecord:
    """One archived capture fetched and verified: the archive's own bytes and the publisher response inside them."""

    candidate: ArchiveCandidate
    capture: CapturedBodyResponse
    response: WarcResponse

    def receipt_fields(self, index: CapturedBodyResponse | None) -> dict[str, object]:
        """What every archived capture's receipt records (ticket ss-7ovu's receipt rule).

        The requested and resolved URLs are the archive's, on the capture; the
        publisher's URL is ``original_publisher_url``. ``index`` is the retained
        index answer that listed this candidate.
        """
        candidate = self.candidate
        return {
            "authority": "archive",
            "archive_operator": candidate.operator,
            "original_publisher_url": self.response.target_uri or candidate.original_url,
            "archive_timestamp": candidate.timestamp,
            "index_url": None if index is None else index.requested_url,
            "index_sha256": None if index is None else index.sha256,
            "index_digest": candidate.digest,
            "payload_sha1": payload_sha1(self.response.payload),
            "crawl_id": candidate.crawl_id,
            "warc_filename": candidate.filename,
            "warc_offset": candidate.offset,
            "warc_length": candidate.length,
            "warc_record_id": self.response.record_id,
            "archived_http_status": self.response.http_status,
            "archived_publisher_headers": [list(pair) for pair in self.response.publisher_headers],
        }


class WebArchiveAcquirer(SourceAcquirer):
    """Keyless reads of the archives only, under one budget for the acquirer's whole life."""

    def __init__(
        self,
        *,
        max_requests: int,
        timeout_seconds: float = 120.0,
        min_request_interval_seconds: float = 2.0,
        max_index_bytes: int = MAX_INDEX_BYTES,
        max_record_bytes: int = MAX_RECORD_BYTES,
        index_attempts: int = 2,
        user_agent: str = ARCHIVE_USER_AGENT,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        check_timing(timeout_seconds, min_request_interval_seconds)
        check_byte_bound(max_index_bytes, "max_index_bytes", MAX_INDEX_BYTES)
        check_byte_bound(max_record_bytes, "max_record_bytes", MAX_RECORD_BYTES)
        self.max_index_bytes, self.max_record_bytes, self.index_attempts = (
            max_index_bytes,
            max_record_bytes,
            index_attempts,
        )
        super().__init__(
            max_requests=max_requests,
            timeout_seconds=timeout_seconds,
            min_request_interval_seconds=min_request_interval_seconds,
            user_agent=user_agent,
            label="web archive",
            error_type=WebArchiveError,
            context_key="web_archive_acquisition",
            transport=transport,
            clock=clock,
            keyless=True,
            response_header_names=WAYBACK_RESPONSE_HEADERS,
        )

    def _get[Result](
        self,
        url: str,
        *,
        media_types: tuple[str, ...],
        parse: Callable[[CapturedBodyResponse, int], Result],
        max_bytes: int,
        operation: str,
        max_attempts: int,
        byte_range: tuple[int, int] | None = None,
    ) -> tuple[Result, CapturedBodyResponse]:
        return self.capture_validated(
            _archive_url(url),
            media_types=media_types,
            parse=parse,
            max_bytes=max_bytes,
            unavailable=WebArchiveUnavailableError,
            context={"operation": operation, "url": url},
            reset_budget=False,
            max_attempts=max_attempts,
            byte_range=byte_range,
        )

    def acquire_cc_num_pages(self, crawl_id: str, url_pattern: str) -> tuple[int, CapturedBodyResponse]:
        return self._get(
            cc_index_locator(crawl_id, url_pattern, num_pages=True),
            media_types=INDEX_MEDIA_TYPES,
            parse=lambda response, _: parse_cc_num_pages(response.body),
            max_bytes=self.max_index_bytes,
            operation="cc-index-pages",
            max_attempts=self.index_attempts,
        )

    def acquire_cc_index(self, crawl_id: str, url_pattern: str, *, page: int | None = None) -> IndexRead:
        candidates, capture = self._get(
            cc_index_locator(crawl_id, url_pattern, page=page),
            media_types=INDEX_MEDIA_TYPES,
            parse=lambda response, _: parse_cc_index(response.body, crawl_id=crawl_id),
            max_bytes=self.max_index_bytes,
            operation="cc-index",
            max_attempts=self.index_attempts,
        )
        return IndexRead(candidates, capture)

    def acquire_cc_record(self, candidate: ArchiveCandidate) -> ArchivedRecord:
        """One ranged GET of a Common Crawl record; its recomputed payload SHA-1 must equal the index's digest."""
        if candidate.operator != COMMON_CRAWL or candidate.filename is None:
            raise WebArchiveError("only a Common Crawl candidate is fetched as a record")
        expected = _bare_digest(candidate.digest, "Common Crawl index digest")

        def parse(response: CapturedBodyResponse, _: int) -> WarcResponse:
            record = read_warc_response(response.body)
            if record.payload_digest != expected:
                raise WebArchiveError("WARC payload digest differs from the index row's digest")
            return record

        record, capture = self._get(
            cc_record_locator(candidate.filename),
            media_types=RECORD_MEDIA_TYPES,
            parse=parse,
            max_bytes=self.max_record_bytes,
            operation="cc-record",
            max_attempts=2,
            byte_range=candidate.byte_range,
        )
        return ArchivedRecord(candidate, capture, record)

    def acquire_wayback_index(self, selection: WaybackSelection) -> IndexRead:
        """Read one bounded exact-URL/day CDX answer; no page or date sweep."""
        result, _ = self._get(
            selection.index_url,
            media_types=INDEX_MEDIA_TYPES,
            parse=lambda capture, _: read_wayback_index(capture, selection),
            max_bytes=self.max_index_bytes,
            operation="wayback-index",
            max_attempts=self.index_attempts,
        )
        return result

    def acquire_wayback_replay(
        self, selection: WaybackSelection, index: CapturedBodyResponse, candidate: ArchiveCandidate
    ) -> WaybackReplay:
        """Fetch the exact indexed raw replay once; a redirect or rewritten body refuses."""
        url, mime, digest = _wayback_replay_identity(selection, index, candidate)
        result, _ = self._get(
            url,
            media_types=(mime,),
            parse=lambda capture, _: _check_wayback_replay(capture, candidate, index, url, mime, digest),
            max_bytes=self.max_record_bytes,
            operation="wayback-replay",
            max_attempts=1,
        )
        return result


__all__ = [
    "ARCHIVE_HOSTS",
    "ARCHIVE_INTERVAL_SECONDS",
    "ARCHIVE_USER_AGENT",
    "COMMON_CRAWL",
    "WAYBACK",
    "WAYBACK_RESPONSE_HEADERS",
    "ArchiveCandidate",
    "ArchivedRecord",
    "IndexRead",
    "WarcResponse",
    "WaybackCdxCapture",
    "WaybackCdxScope",
    "WaybackFallback",
    "WaybackReplay",
    "WaybackSelection",
    "WebArchiveAcquirer",
    "WebArchiveError",
    "WebArchiveUnavailableError",
    "cc_index_locator",
    "cc_record_locator",
    "decode_archive_body",
    "newest_wayback_captures",
    "parse_cc_index",
    "parse_cc_num_pages",
    "payload_sha1",
    "read_warc_response",
    "read_wayback_index",
    "read_wayback_replay",
    "wayback_replay_url",
]
