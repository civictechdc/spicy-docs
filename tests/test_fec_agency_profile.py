"""The retained agency-report profile: pinned originals, complete parsed structures, ordered records, refusals."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

import pytest
from rulespec_artifacts import LocalBlobSource

from spicy_docs.sources.agency_reports.foia import FoiaReportError
from spicy_docs.sources.fec.agency_profile import (
    FEC_AGENCY_REPORT_PROFILE,
    agency_report_scope,
    iter_retained_agency_originals,
)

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
            media_type="text/xml" if scope["format"] == "foia-xml" else "text/html",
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
                media_type="text/xml",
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
