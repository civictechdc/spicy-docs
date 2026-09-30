"""The retained agency-report profile: pinned originals, complete parsed structures, ordered records, refusals."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from rulespec_artifacts import LocalBlobSource, LocalMemberSource, canonical_json_bytes

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.agency_reports.foia import FoiaReportError
from spicy_docs.sources.agency_reports.oversight import parse_oversight_report
from spicy_docs.sources.fec.agency_profile import (
    FEC_AGENCY_REPORT_PROFILE,
    agency_report_scope,
    iter_retained_agency_originals,
)
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

FIXTURES = Path(__file__).parent / "fixtures" / "agency_reports"
FOIA_ROOT = "http://leisp.usdoj.gov/niem/FoiaAnnualReport/exchange/1.03"
EXTENSION = "http://leisp.usdoj.gov/niem/FoiaAnnualReport/extension/1.03"
CORE = "http://niem.gov/niem/niem-core/2.0"
OVERSIGHT_URL = "https://www.oversight.gov/reports/evaluation-fecs-data-act-compliance"

FOIA_BODY = (
    f'<r:FoiaAnnualReport xmlns:r="{FOIA_ROOT}" xmlns:f="{EXTENSION}" xmlns:n="{CORE}">'
    f"<n:Organization><n:OrganizationName>FEC</n:OrganizationName></n:Organization>"
    f"<f:DocumentFiscalYearDate>2025</f:DocumentFiscalYearDate>"
    "<f:Requests><f:Received>970</f:Received><f:Processed>960</f:Processed></f:Requests>"
    "</r:FoiaAnnualReport>"
).encode()

OVERSIGHT_BODY = (
    b"<!doctype html><html><header><h1>Source title</h1></header><main>"
    b'<article class="node--type-report"><div class="field-values-list__content">'
    b'<div class="field field--name-field-report-date"><div class="title">Report Date</div><div>2026-09-01</div></div>'
    b'<div class="field field--name-body"><div class="title">Body</div><div>What the report says.</div></div>'
    b"</div></article>"
    b'<div class="view-report-recommendations"><table><tr><th>Recommendation</th></tr><tr><td>Fix it</td></tr></table></div>'
    b"</main></html>"
)


def _digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _capture(raw: bytes, url: str) -> dict:
    return {
        "requestUrl": url,
        "observedAt": "2026-09-29T01:00:00+00:00",
        "responseSha256": _digest(raw),
        "byteSize": len(raw),
        "representation": "opaque",
    }


def _store(tmp_path: Path, raw: bytes) -> LocalBlobSource:
    path = tmp_path / "sha256" / _digest(raw).removeprefix("sha256:")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return LocalBlobSource(tmp_path)


def _records(raw: bytes, scope, **stream_kwargs):
    pages = list(
        FEC_AGENCY_REPORT_PROFILE.parse_file_stream(
            BytesIO(raw),
            query_scope=scope,
            request_key="fec-agency://page/0",
            evidence_ref=scope["capture"]["responseSha256"],
            byte_size=scope["capture"]["byteSize"],
            media_type="application/octet-stream",
            **stream_kwargs,
        )
    )
    results = [row for page in pages for row in page["results"]]
    return pages, results


def test_a_foia_original_becomes_a_report_record_then_one_per_element(tmp_path):
    scope = agency_report_scope(_capture(FOIA_BODY, "https://www.fec.gov/files/foia-2025.xml"), format="foia-xml")
    pages, results = _records(FOIA_BODY, scope)
    assert pages[-1]["terminal"] and len(results) == 8  # report + 7 elements
    assert results[0]["record"]["kind"] == "foia-report"
    assert results[0]["record"]["report"]["metadata"]["fiscal_year"]["value"] == "2025"
    assert [r["record"]["kind"] for r in results[1:]] == ["foia-element"] * 7
    assert results[3]["record"]["element"]["text"] == "FEC"
    assert results[-1]["ordinal"] == 7 and results[-1]["format"] == "foia-xml"
    for ordinal, row in enumerate(results):
        assert row["id"] == f"{scope['capture']['responseSha256']}/{ordinal:020d}"
        FEC_AGENCY_REPORT_PROFILE.validate_record_scope(row, query_scope=scope, page_window=0)


def test_an_oversight_page_becomes_report_field_and_body_records(tmp_path):
    scope = agency_report_scope(_capture(OVERSIGHT_BODY, OVERSIGHT_URL), format="oversight-html")
    _, results = _records(OVERSIGHT_BODY, scope)
    kinds = [row["record"]["kind"] for row in results]
    assert kinds == ["oversight-report", "oversight-field", "oversight-field", "oversight-body", "oversight-body"]
    assert results[0]["record"]["report"]["metadata"]["title"] == "Source title"
    assert results[1]["record"]["field"]["native_field"] == "field-report-date"
    assert results[3]["record"]["body"]["kind"] == "report_description"
    assert results[4]["record"]["body"]["kind"] == "recommendations"
    assert results[4]["record"]["body"]["tables"][0]["rows"][1]["cells"][0]["text"] == "Fix it"


def test_the_scope_pins_one_retained_original_by_page(tmp_path):
    raw = FOIA_BODY
    scope = agency_report_scope(_capture(raw, "https://www.fec.gov/files/foia-2025.xml"), format="foia-xml")
    (page,) = iter_retained_agency_originals(scope, blob_source=_store(tmp_path, raw))
    assert page.request_key == "fec-agency://page/0" and page.blob_ref == scope["capture"]["responseSha256"]


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"format": "foia-json"}, "supported agency report format"),
        ({"format": "oversight-html"}, "public report page URL"),
        ({"format": "foia-xml", "max_records_per_page": 0}, "parsing bound"),
        ({"format": "foia-xml", "max_decoded_bytes": 0}, "parsing bound"),
    ],
)
def test_the_scope_refuses_unsupported_formats_urls_and_bounds(kwargs, match):
    url = "https://www.fec.gov/files/foia-2025.xml"
    with pytest.raises(ValueError, match=match):
        agency_report_scope(_capture(FOIA_BODY, url), **kwargs)


def test_the_oversight_capture_refuses_other_hosts_and_reprisals():
    for url in (
        "http://www.oversight.gov/reports/x",
        "https://oversight.gov/reports/x",
        "https://www.oversight.gov/other/x",
    ):
        with pytest.raises(ValueError, match="report"):
            agency_report_scope(_capture(OVERSIGHT_BODY, url), format="oversight-html")
    bad_repr = {**_capture(OVERSIGHT_BODY, OVERSIGHT_URL), "representation": "zip"}
    with pytest.raises(ValueError, match="opaque"):
        agency_report_scope(bad_repr, format="oversight-html")


def test_parsing_refuses_a_word_flat_opc_original_and_a_mismatched_stream():
    word = b'<?xml version="1.0"?><pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage"></pkg:package>'
    scope = agency_report_scope(_capture(word, "https://www.fec.gov/files/foia-2009.xml"), format="foia-xml")
    with pytest.raises(FoiaReportError, match="Word Flat OPC"):
        _records(word, scope)
    scope = agency_report_scope(_capture(FOIA_BODY, "https://www.fec.gov/files/foia-2025.xml"), format="foia-xml")
    with pytest.raises(ValueError, match="differs from its selected capture"):
        list(
            FEC_AGENCY_REPORT_PROFILE.parse_file_stream(
                BytesIO(FOIA_BODY),
                query_scope=scope,
                request_key="fec-agency://page/0",
                evidence_ref=scope["capture"]["responseSha256"],
                byte_size=scope["capture"]["byteSize"] + 1,
                media_type="application/octet-stream",
            )
        )


def test_pages_respect_the_record_bound():
    scope = agency_report_scope(
        _capture(FOIA_BODY, "https://www.fec.gov/files/foia-2025.xml"), format="foia-xml", max_records_per_page=3
    )
    pages, results = _records(FOIA_BODY, scope)
    assert [len(page["results"]) for page in pages] == [3, 3, 2]
    assert all(not page["terminal"] for page in pages[:-1]) and pages[-1]["terminal"]
    assert [row["ordinal"] for row in results] == list(range(8))


def test_the_retained_fixture_parses_end_to_end():
    raw = (FIXTURES / "foia-fec-2025.xml").read_bytes()
    scope = agency_report_scope(
        _capture(raw, "https://www.fec.gov/resources/cms-content/documents/FOIA_annual_report_fiscal_year_2025.xml"),
        format="foia-xml",
    )
    _, results = _records(raw, scope)
    assert results[0]["record"]["report"]["metadata"]["fiscal_year"]["value"] == "2025"
    assert sum(1 for row in results if row["record"]["kind"] == "foia-element") == len(results) - 1


def test_oversight_assets_remain_complete_separate_observations():
    raw = (FIXTURES / "oversight-data-act.html").read_bytes()
    scope = agency_report_scope(_capture(raw, OVERSIGHT_URL), format="oversight-html")
    _, rows = _records(raw, scope)
    native = parse_oversight_report(raw, url=OVERSIGHT_URL)
    assert native["assets"]
    assert [r["record"]["asset"] for r in rows if r["record"]["kind"] == "oversight-asset"] == native["assets"]
    assert [r["record"]["body"] for r in rows if r["record"]["kind"] == "oversight-body"] == native["bodies"]


@pytest.mark.parametrize(
    "facts",
    [
        {"contentLength": "not a length"},
        {"contentLength": "1", "contentEncoding": "identity"},
        {"etag": "x" * (2 * 1024**2)},
    ],
)
def test_oversight_capture_uses_the_shared_completeness_and_metadata_bounds(facts):
    with pytest.raises(ValueError):
        agency_report_scope({**_capture(OVERSIGHT_BODY, OVERSIGHT_URL), **facts}, format="oversight-html")


def test_oversized_input_refuses_before_opening_the_blob():
    with pytest.raises(ValueError, match="decoded byte bound"):
        agency_report_scope(_capture(OVERSIGHT_BODY, OVERSIGHT_URL), format="oversight-html", max_decoded_bytes=1)


@pytest.mark.parametrize("changed", [FOIA_BODY[:-1], FOIA_BODY.replace(b"2025", b"2024")])
def test_changed_bytes_refuse_even_when_the_stream_coordinates_match(changed):
    scope = agency_report_scope(_capture(FOIA_BODY, "https://www.fec.gov/files/foia.xml"), format="foia-xml")
    with pytest.raises(ValueError, match="bytes differ"):
        _records(changed, scope)


def _publish(tmp_path, raw, *, format="foia-xml", profile=FEC_AGENCY_REPORT_PROFILE, **options):
    url = OVERSIGHT_URL if format == "oversight-html" else "https://www.fec.gov/files/foia.xml"
    scope = agency_report_scope(_capture(raw, url), format=format, max_records_per_page=3, **options)
    output = LocalSourceNativeBlobStore(tmp_path / "output")
    release = SourceNativeReleasePublisher(
        profile, blob_store=output, clock=lambda: datetime(2026, 9, 30, tzinfo=UTC)
    ).publish(
        iter_retained_agency_originals(scope, blob_source=_store(tmp_path / "input", raw)),
        build=SourceNativeReleaseBuild(query_scope=scope, producer=PRODUCER, started_at="2026-09-29T00:00:00Z"),
        destination=tmp_path / "release",
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(release.root),
        blob_source=output,
        profile=profile,
        expected_pin=release.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


@pytest.mark.parametrize(
    "format,filename", [("foia-xml", "foia-fec-2025.xml"), ("oversight-html", "oversight-data-act.html")]
)
def test_complete_native_inputs_publish_and_replay_with_exact_evidence(tmp_path, format, filename):
    raw = (FIXTURES / filename).read_bytes()
    reader = _publish(tmp_path, raw, format=format)
    rows = [r["record"] for r in reader.iter_records()]
    scope = reader.collection_outcome["requestedScope"]
    _, expected = _records(raw, scope)
    assert rows == expected
    assert reader.collection_outcome["acquisitionEvidenceCount"] == 1
    assert reader.collection_outcome["failedRecordCount"] == 0
    assert b"".join(reader.iter_evidence(_digest(raw))) == raw


@pytest.mark.parametrize("damage", ["missing", "extra", "late-error"])
def test_replay_refusals_never_leave_a_partial_release(tmp_path, damage):
    calls = 0

    def parser(stream, **kwargs):
        nonlocal calls
        calls += 1
        for page in FEC_AGENCY_REPORT_PROFILE.parse_file_stream(stream, **kwargs):
            if calls == 2 and damage == "missing" and page["page"] == 1:
                return
            yield page
        if calls == 2 and damage == "extra":
            yield page
        if calls == 2 and damage == "late-error":
            raise ValueError("late parse refusal")

    with pytest.raises(ValueError):
        _publish(tmp_path, FOIA_BODY, profile=replace(FEC_AGENCY_REPORT_PROFILE, parse_file_stream=parser))
    assert calls == 2
    assert not (tmp_path / "release").exists()


def test_serialized_pages_and_records_respect_byte_bounds(tmp_path):
    from spicy_docs.sources.fec.agency_profile import MAX_PAGE_BYTES

    raw = FOIA_BODY.replace(
        b"</r:FoiaAnnualReport>", (b"<f:Extra>" + b"x" * 100000 + b"</f:Extra>") * 12 + b"</r:FoiaAnnualReport>"
    )
    scope = agency_report_scope(_capture(raw, "https://www.fec.gov/files/foia.xml"), format="foia-xml")
    pages, _ = _records(raw, scope)
    assert len(pages) > 1
    assert all(len(canonical_json_bytes(page)) <= MAX_PAGE_BYTES for page in pages)
    with pytest.raises(ValueError, match="record exceeds"):
        _publish(tmp_path, raw, max_record_bytes=4096)
    assert not (tmp_path / "release").exists()
