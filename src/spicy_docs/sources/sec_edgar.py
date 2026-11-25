"""Literal SEC submissions and companyfacts JSON with bounded, declared access.

Official API shapes suffice for this scope. See docs/sources/sec-edgar.md for
the qualified EdgarTools revision and why its analytical selection is not used.
No ticker resolution, XBRL context reconstruction or amendment replacement.
"""

from __future__ import annotations

import re
import stat
import zlib
from collections.abc import Iterable, Iterator
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile, ZipInfo

from spicy_docs.reading.json_input import load_bounded_json
from spicy_docs.sources.sec_comments.acquisition import _checked_agent, declared_user_agent
from spicy_docs.transport.source_acquirer import SourceAcquirer, check_byte_bound, check_request_count, check_timing

MAX_BYTES = 32 * 1024 * 1024
DEFAULT_BULK_MAX_MEMBER_BYTES = 128 * 1024 * 1024
DEFAULT_BULK_MAX_ENTRIES = 2_000_000
DEFAULT_BULK_MAX_NODES = 8_000_000
BASE = "https://data.sec.gov"
SUBMISSIONS_BULK_URL = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
COMPANYFACTS_BULK_URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
_SUBMISSIONS_MEMBER = re.compile(r"CIK([0-9]{10})(?:-submissions-[0-9]+)?\.json")
_COMPANYFACTS_MEMBER = re.compile(r"CIK([0-9]{10})\.json")


class EdgarError(ValueError):
    """An unresolved SEC request or malformed publisher observation."""


def cik(value: str | int) -> str:
    text = str(value)
    if not re.fullmatch(r"[0-9]{1,10}", text) or int(text) == 0:
        raise EdgarError("SEC issuer requires a numeric CIK, not a ticker")
    return text.zfill(10)


def accession(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", value):
        raise EdgarError("SEC accession has an invalid shape")
    return value


def iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise EdgarError("SEC date must be YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as error:
        raise EdgarError("SEC date is invalid") from error
    return value


def submissions_url(issuer, continuation=None):
    issuer = cik(issuer)
    if continuation is None:
        return f"{BASE}/submissions/CIK{issuer}.json"
    if not isinstance(continuation, str) or not re.fullmatch(rf"CIK{issuer}-submissions-[0-9]+\.json", continuation):
        raise EdgarError("SEC continuation must belong to the selected CIK")
    return f"{BASE}/submissions/{continuation}"


def companyfacts_url(issuer):
    return f"{BASE}/api/xbrl/companyfacts/CIK{cik(issuer)}.json"


def filing_url(issuer, number, document=None):
    root = f"https://www.sec.gov/Archives/edgar/data/{int(cik(issuer))}/{accession(number).replace('-', '')}/"
    if document is None:
        return root + number + "-index.html"
    # Insider forms can name a publisher stylesheet directory (xslF345X05/...).
    if (
        not isinstance(document, str)
        or not document
        or re.search(r"[\\?#%]", document)
        or any(part in {"", ".", ".."} for part in document.split("/"))
    ):
        raise EdgarError("SEC primary document must be a safe relative path")
    return root + quote(document, safe="/.-_")


def read_json(body: bytes, *, max_bytes: int = MAX_BYTES, max_nodes: int = 4_000_000):
    value = load_bounded_json(
        body,
        source="SEC EDGAR",
        error_type=EdgarError,
        number_policy="decimal",
        max_bytes=max_bytes,
        max_nodes=max_nodes,
    )
    if not isinstance(value, dict):
        raise EdgarError("SEC EDGAR response must be an object")
    return value


@dataclass(frozen=True)
class SubmissionPage:
    metadata: dict
    rows: tuple[dict, ...]
    continuations: tuple[dict, ...]


def read_submissions(
    body: bytes,
    issuer,
    *,
    continuation: str | None = None,
    max_bytes: int = MAX_BYTES,
    max_nodes: int = 4_000_000,
) -> SubmissionPage:
    """Read all compact columns, including unknown ones; unequal arrays refuse."""
    issuer = cik(issuer)
    submissions_url(issuer, continuation)
    value = read_json(body, max_bytes=max_bytes, max_nodes=max_nodes)
    if continuation is None:
        if cik(value.get("cik", "")) != issuer or not isinstance(value.get("name"), str):
            raise EdgarError("SEC submissions issuer identity differs")
        filings = value.get("filings")
        if not isinstance(filings, dict) or not isinstance(filings.get("files"), list):
            raise EdgarError("SEC submissions lacks continuation inventory")
        columns, files = filings.get("recent"), filings["files"]
        metadata = {key: item for key, item in value.items() if key != "filings"}
        metadata["filings_metadata"] = {key: item for key, item in filings.items() if key not in {"recent", "files"}}
    else:
        columns, files, metadata = value, [], {}
    if (
        not isinstance(columns, dict)
        or not {"accessionNumber", "filingDate", "reportDate", "form", "primaryDocument"} <= columns.keys()
    ):
        raise EdgarError("SEC submissions missing required compact columns")
    if any(not isinstance(values, list) for values in columns.values()) or len({len(v) for v in columns.values()}) != 1:
        raise EdgarError("SEC submissions column lengths differ")
    rows = tuple(dict(zip(columns, values, strict=True)) for values in zip(*columns.values(), strict=True))
    seen = set()
    for row in rows:
        number = accession(row["accessionNumber"])
        if number in seen:
            raise EdgarError("SEC submissions repeats an accession within a page")
        seen.add(number)
        iso_date(row["filingDate"])
        if row["reportDate"] not in {None, ""}:
            iso_date(row["reportDate"])
        if not isinstance(row["form"], str) or not row["form"]:
            raise EdgarError("SEC submission lacks its form")
        if row["primaryDocument"] not in {None, ""}:
            filing_url(issuer, number, row["primaryDocument"])
    names = set()
    for file in files:
        if not isinstance(file, dict):
            raise EdgarError("SEC continuation descriptor must be an object")
        if not isinstance(file.get("name"), str):
            raise EdgarError("SEC continuation lacks its filename")
        submissions_url(issuer, file["name"])
        if file["name"] in names:
            raise EdgarError("SEC continuation repeats its filename")
        names.add(file["name"])
        if type(file.get("filingCount")) is not int or file["filingCount"] < 0:
            raise EdgarError("SEC continuation lacks its filing count")
        if iso_date(file.get("filingFrom")) > iso_date(file.get("filingTo")):
            raise EdgarError("SEC continuation date bounds are reversed")
    return SubmissionPage(metadata, rows, tuple(files))


def read_companyfacts(
    body: bytes,
    issuer,
    *,
    max_bytes: int = MAX_BYTES,
    max_nodes: int = 4_000_000,
) -> dict:
    value = read_json(body, max_bytes=max_bytes, max_nodes=max_nodes)
    if (
        cik(value.get("cik", "")) != cik(issuer)
        or not isinstance(value.get("entityName"), str)
        or not isinstance(value.get("facts"), dict)
    ):
        raise EdgarError("SEC companyfacts issuer or expected shape differs")
    return value


def fact_observations(value: dict, concepts=None):
    """Yield every selected observation with its exact API JSON pointer and unit."""

    def escape(part):
        return part.replace("~", "~0").replace("/", "~1")

    if concepts is None:
        selected = []
        for taxonomy, tax in value["facts"].items():
            if not isinstance(tax, dict):
                raise EdgarError("SEC taxonomy must be an object")
            for concept in tax:
                selected.append((taxonomy, concept))
        concepts = selected

    for taxonomy, concept in concepts:
        tax = value["facts"].get(taxonomy, {})
        if not isinstance(tax, dict):
            raise EdgarError("SEC taxonomy must be an object")
        if concept not in tax:
            continue
        data = tax[concept]
        if not isinstance(data, dict) or not isinstance(data.get("units"), dict):
            raise EdgarError("SEC concept lacks unit arrays")
        for unit, rows in data["units"].items():
            if not unit or not isinstance(rows, list):
                raise EdgarError("SEC unit observations must be an array")
            for index, row in enumerate(rows):
                if not isinstance(row, dict) or not {"val", "accn", "end", "filed", "form"} <= row.keys():
                    raise EdgarError("SEC fact lacks identity, value or period")
                accession(row["accn"])
                iso_date(row["filed"])
                iso_date(row["end"])
                if "start" in row and row["start"] is not None and iso_date(row["start"]) > row["end"]:
                    raise EdgarError("SEC fact period is reversed")
                if row["val"] is not None and (type(row["val"]) not in {int, Decimal}):
                    raise EdgarError("SEC fact value must be numeric or explicit null")
                if not isinstance(row["form"], str) or not row["form"]:
                    raise EdgarError("SEC fact lacks its form")
                pointer = (
                    "/facts/" + "/".join(map(escape, (taxonomy, concept))) + "/units/" + escape(unit) + f"/{index}"
                )
                yield taxonomy, concept, unit, data.get("label"), data.get("description"), row, pointer


@dataclass(frozen=True, slots=True)
class BulkSubmissionMember:
    """One parsed member streamed from SEC bulk ``submissions.zip``."""

    member_name: str
    issuer_cik: str
    continuation: str | None
    byte_size: int
    page: SubmissionPage


@dataclass(frozen=True, slots=True)
class BulkCompanyFactsMember:
    """One parsed member streamed from SEC bulk ``companyfacts.zip``."""

    member_name: str
    issuer_cik: str
    byte_size: int
    companyfacts: dict


def _check_positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise EdgarError(f"{name} must be a positive integer")
    return value


def _open_bulk_zip_source(source: Path | str | BinaryIO | bytes):
    if isinstance(source, (str, Path)):
        return open(source, "rb")
    if isinstance(source, (bytes, bytearray)):
        if not source:
            raise EdgarError("SEC bulk ZIP payload is empty")
        return nullcontext(BytesIO(bytes(source)))
    if not hasattr(source, "read") or not hasattr(source, "seekable") or not source.seekable():
        raise EdgarError("SEC bulk ZIP source must be a path, bytes, or seekable binary stream")
    return nullcontext(source)


def _validate_bulk_zip_entries(
    archive: ZipFile,
    *,
    kind: str,
    max_entries: int,
    max_member_bytes: int,
) -> list[tuple[ZipInfo, str, str | None]]:
    from zipfile import ZIP_DEFLATED, ZIP_STORED

    infos = archive.infolist()
    if len(infos) > max_entries:
        raise EdgarError("SEC bulk ZIP exceeds max_entries")
    pattern = _SUBMISSIONS_MEMBER if kind == "submissions" else _COMPANYFACTS_MEMBER
    seen: set[str] = set()
    validated: list[tuple[ZipInfo, str, str | None]] = []
    for info in infos:
        if info.is_dir() or info.filename.endswith("/"):
            raise EdgarError("SEC bulk ZIP contains unexpected directory entry")
        if info.flag_bits & 1:
            raise EdgarError("SEC bulk ZIP contains encrypted entry")
        if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise EdgarError("SEC bulk ZIP uses unsupported compression method")
        mode = stat.S_IFMT(info.external_attr >> 16)
        if mode not in (0, stat.S_IFREG):
            raise EdgarError("SEC bulk ZIP contains non-regular entry")
        if "/" in info.filename or "\\" in info.filename or "\x00" in info.filename:
            raise EdgarError("SEC bulk ZIP contains nested or unsafe entry path")
        match = pattern.fullmatch(info.filename)
        if match is None:
            raise EdgarError(f"SEC bulk ZIP contains unexpected entry {info.filename!r}")
        issuer_cik = cik(match.group(1))
        if info.filename in seen:
            raise EdgarError("SEC bulk ZIP repeats an entry name")
        seen.add(info.filename)
        if info.file_size > max_member_bytes:
            raise EdgarError("SEC bulk ZIP member exceeds max_member_bytes")
        continuation = info.filename if kind == "submissions" and "-submissions-" in info.filename else None
        validated.append((info, issuer_cik, continuation))
    return validated


def _iter_bulk_zip_bytes(
    source: Path | str | BinaryIO | bytes,
    *,
    kind: str,
    ciks: Iterable[str | int] | None,
    max_member_bytes: int,
    max_entries: int,
    max_nodes: int,
) -> Iterator[tuple[str, str, str | None, bytes]]:
    _check_positive_int(max_member_bytes, "max_member_bytes")
    _check_positive_int(max_entries, "max_entries")
    _check_positive_int(max_nodes, "max_nodes")
    selected_ciks = None if ciks is None else {cik(item) for item in ciks}
    try:
        with _open_bulk_zip_source(source) as stream, ZipFile(stream, "r") as archive:
            entries = _validate_bulk_zip_entries(
                archive,
                kind=kind,
                max_entries=max_entries,
                max_member_bytes=max_member_bytes,
            )
            for info, issuer_cik, continuation in entries:
                if selected_ciks is not None and issuer_cik not in selected_ciks:
                    continue
                with archive.open(info, "r") as member_stream:
                    data = member_stream.read(max_member_bytes + 1)
                if len(data) > max_member_bytes:
                    raise EdgarError("SEC bulk ZIP member exceeds max_member_bytes")
                if len(data) != info.file_size:
                    raise EdgarError("SEC bulk ZIP member size differs from header")
                yield info.filename, issuer_cik, continuation, data
    except EdgarError:
        raise
    except (BadZipFile, zlib.error, EOFError, RuntimeError, OSError) as error:
        raise EdgarError(f"SEC bulk ZIP cannot be read: {error}") from error


def iter_submissions_zip(
    source: Path | str | BinaryIO | bytes,
    *,
    ciks: Iterable[str | int] | None = None,
    max_member_bytes: int = DEFAULT_BULK_MAX_MEMBER_BYTES,
    max_entries: int = DEFAULT_BULK_MAX_ENTRIES,
    max_nodes: int = DEFAULT_BULK_MAX_NODES,
) -> Iterator[BulkSubmissionMember]:
    """Stream ``CIK*.json`` members one-by-one from SEC bulk ``submissions.zip`` without loading the archive."""
    for member_name, issuer_cik, continuation, data in _iter_bulk_zip_bytes(
        source,
        kind="submissions",
        ciks=ciks,
        max_member_bytes=max_member_bytes,
        max_entries=max_entries,
        max_nodes=max_nodes,
    ):
        page = read_submissions(
            data,
            issuer_cik,
            continuation=continuation,
            max_bytes=max_member_bytes,
            max_nodes=max_nodes,
        )
        yield BulkSubmissionMember(
            member_name=member_name,
            issuer_cik=issuer_cik,
            continuation=continuation,
            byte_size=len(data),
            page=page,
        )


def iter_companyfacts_zip(
    source: Path | str | BinaryIO | bytes,
    *,
    ciks: Iterable[str | int] | None = None,
    max_member_bytes: int = DEFAULT_BULK_MAX_MEMBER_BYTES,
    max_entries: int = DEFAULT_BULK_MAX_ENTRIES,
    max_nodes: int = DEFAULT_BULK_MAX_NODES,
) -> Iterator[BulkCompanyFactsMember]:
    """Stream ``CIK*.json`` members one-by-one from SEC bulk ``companyfacts.zip`` without loading the archive."""
    for member_name, issuer_cik, _continuation, data in _iter_bulk_zip_bytes(
        source,
        kind="companyfacts",
        ciks=ciks,
        max_member_bytes=max_member_bytes,
        max_entries=max_entries,
        max_nodes=max_nodes,
    ):
        facts = read_companyfacts(
            data,
            issuer_cik,
            max_bytes=max_member_bytes,
            max_nodes=max_nodes,
        )
        yield BulkCompanyFactsMember(
            member_name=member_name,
            issuer_cik=issuer_cik,
            byte_size=len(data),
            companyfacts=facts,
        )


class EdgarAcquirer(SourceAcquirer):
    """Sequential declared SEC access; no wall recovery and no hidden retries."""

    def __init__(
        self,
        *,
        contact_email=None,
        max_requests=16,
        max_bytes=MAX_BYTES,
        min_request_interval_seconds=0.5,
        timeout_seconds=60,
        transport=None,
    ):
        check_request_count(max_requests)
        check_byte_bound(max_bytes, "max_bytes", MAX_BYTES)
        check_timing(timeout_seconds, min_request_interval_seconds)
        if min_request_interval_seconds < 0.5:
            raise EdgarError("SEC EDGAR requires at least 0.5 seconds between requests")
        agent = (
            declared_user_agent(contact_email)
            .replace("sec-comments", "sec-edgar")
            .replace("SEC rulemaking comments", "SEC EDGAR")
        )
        _checked_agent(agent, live=transport is None)
        self.max_bytes = max_bytes
        super().__init__(
            max_requests=max_requests,
            timeout_seconds=timeout_seconds,
            min_request_interval_seconds=min_request_interval_seconds,
            user_agent=agent,
            label="SEC EDGAR",
            error_type=EdgarError,
            context_key="sec_edgar_acquisition",
            transport=transport,
            keyless=True,
        )

    def acquire(self, issuer, *, kind="submissions", continuation=None):
        if kind not in {"submissions", "companyfacts"} or (kind != "submissions" and continuation is not None):
            raise EdgarError("Unsupported SEC EDGAR route")
        url = submissions_url(issuer, continuation) if kind == "submissions" else companyfacts_url(issuer)

        def parse(capture, _limit):
            if capture.resolved_url != url:
                raise EdgarError("SEC final URL differs from its selected locator")
            return (
                read_submissions(capture.body, issuer, continuation=continuation)
                if kind == "submissions"
                else read_companyfacts(capture.body, issuer)
            )

        return self.capture_validated(
            url,
            media_types=("application/json",),
            parse=parse,
            max_bytes=self.max_bytes,
            unavailable=lambda response: EdgarError(
                f"SEC EDGAR HTTP {response.status_code}; request remains unresolved"
            ),
            context={"cik": cik(issuer), "kind": kind, "continuation": continuation},
            reset_budget=False,
            max_attempts=1,
        )
