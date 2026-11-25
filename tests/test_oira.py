"""Offline tests for the RegInfo.gov OIRA EO 12866 bulk XML reader."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest

from spicy_docs.sources import oira
from spicy_docs.sources.oira import (
    CONCLUDED,
    DEFAULT_PAUSE_SECONDS,
    DEFAULT_USER_AGENT,
    MAX_FILE_BYTES,
    REPORT_LIST_URL,
    UNDER_REVIEW,
    AgencyEntry,
    OiraAccessRefusedError,
    OiraCapturedFile,
    OiraMeetingsReader,
    OiraReportIndex,
    OiraReviewsReader,
    OiraSourceError,
    OiraUnavailableError,
    list_report_files,
    parse_agency_list,
    parse_meetings_xml,
    parse_oira_date,
    parse_report_list,
    parse_reviews_xml,
    sha256_digest,
    xml_file_url,
)
from spicy_docs.transport.credentials import CredentialRefusedError

_REPORT_LIST_HTML = """
<html><body>
<a href="/public/do/XMLViewFileAction?f=REGINFO_RIN_DATA_202510.xml">agenda</a>
<a href="/public/do/XMLViewFileAction?f=AGY_AGENCY_LIST.xml">agencies</a>
<a href="/public/do/XMLViewFileAction?f=EO_RULE_COMPLETED_1981.xml">1981</a>
<a href="/public/do/XMLViewFileAction?f=EO_RULE_COMPLETED_2025.xml">2025</a>
<a href="/public/do/XMLViewFileAction?f=EO_RULE_COMPLETED_YTD.xml">ytd</a>
<a href="/public/do/XMLViewFileAction?f=EO_RULE_COMPLETED_30_DAYS.xml">30 days</a>
<a href="/public/do/XMLViewFileAction?f=EO_RULES_UNDER_REVIEW.xml">pending</a>
<a href="/public/do/XMLViewFileAction?f=EO_12866_Meeting_Data_Second_Half_2024.xml">m2</a>
<a href="/public/do/XMLViewFileAction?f=EO_12866_Meeting_Data_First_Half_2024.xml">m1</a>
</body></html>
"""

_AGENCIES_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<OIRA_DATA RUNDATE="2026-11-12">
<AGENCY><NAME>Office of Air and Radiation</NAME><ACRONYM>OAR</ACRONYM><AGENCY_CODE>2060</AGENCY_CODE></AGENCY>
<AGENCY><NAME>Agricultural Marketing Service</NAME><ACRONYM>AMS</ACRONYM><AGENCY_CODE>0581</AGENCY_CODE></AGENCY>
</OIRA_DATA>
"""

# Pre-2000 annual file: omits <?xml ...?> declaration and includes defunct agency codes (2527, 3039)
# absent from AGY_AGENCY_LIST.xml plus historical DECISION wording.
_REVIEWS_1981_XML = b"""<OIRA_DATA
xmlns:xsi="http://www.w3.org/2000/10/XMLSchema-instance">
<REGACT>
<AGENCY_CODE>2527</AGENCY_CODE>
<RIN>2527-AA01</RIN>
<TITLE>An Old
  Rule </TITLE>
<STAGE>Final Rule</STAGE>
<ECONOMICALLY_SIGNIFICANT>No</ECONOMICALLY_SIGNIFICANT>
<DATE_RECEIVED>1981-03-01</DATE_RECEIVED>
<LEGAL_DEADLINE>None</LEGAL_DEADLINE>
<DATE_COMPLETED>1981-04-30</DATE_COMPLETED>
<DECISION>Consistent w/no change</DECISION>
<DATE_PUBLISHED>1981-05-15</DATE_PUBLISHED>
</REGACT>
<REGACT>
<AGENCY_CODE>3039</AGENCY_CODE>
<RIN>3039-AA02</RIN>
<TITLE>Defunct Agency Action</TITLE>
<STAGE>Proposed Rule</STAGE>
<DATE_RECEIVED>1981-06-01</DATE_RECEIVED>
<DATE_COMPLETED>1981-07-01</DATE_COMPLETED>
<DECISION>Returned for Reconsideration</DECISION>
</REGACT>
</OIRA_DATA>
"""

_REVIEWS_2025_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<OIRA_DATA RUNDATE="2025-12-31">
<REGACT>
<AGENCY_CODE>2060</AGENCY_CODE>
<RIN>2060-AA01</RIN>
<TITLE>Modern Rule</TITLE>
<STAGE>Proposed Rule</STAGE>
<ECONOMICALLY_SIGNIFICANT>Yes</ECONOMICALLY_SIGNIFICANT>
<DATE_RECEIVED>2025-03-01</DATE_RECEIVED>
<LEGAL_DEADLINE>Statutory</LEGAL_DEADLINE>
<DATE_COMPLETED>2025-06-01</DATE_COMPLETED>
<DECISION>Consistent with Change</DECISION>
<DATE_PUBLISHED></DATE_PUBLISHED>
<MAJOR>Yes</MAJOR>
<UNFUNDED_MANDATES>No</UNFUNDED_MANDATES>
<TCJA>No</TCJA>
<FUTURE_POLICY_FLAG>Yes</FUTURE_POLICY_FLAG>
</REGACT>
</OIRA_DATA>
"""

# First record concluded in 2025 (already covered by EO_RULE_COMPLETED_2025.xml): must be dropped.
# Second record has whitespace-only <MAJOR> </MAJOR> as observed in live YTD exports.
_REVIEWS_YTD_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<OIRA_DATA RUNDATE="2026-01-05">
<REGACT>
<AGENCY_CODE>2060</AGENCY_CODE>
<RIN>2060-AA01</RIN>
<TITLE>Modern Rule</TITLE>
<STAGE>Proposed Rule</STAGE>
<DATE_RECEIVED>2025-03-01</DATE_RECEIVED>
<DATE_COMPLETED>2025-06-01</DATE_COMPLETED>
<DECISION>Consistent with Change</DECISION>
</REGACT>
<REGACT>
<AGENCY_CODE>2060</AGENCY_CODE>
<RIN>2060-AV12</RIN>
<TITLE>A New Rule</TITLE>
<STAGE>Final Rule</STAGE>
<DATE_RECEIVED>2025-12-20</DATE_RECEIVED>
<DATE_COMPLETED>2026-01-02</DATE_COMPLETED>
<DECISION>Withdrawn</DECISION>
<MAJOR> </MAJOR>
<TCJA>   </TCJA>
</REGACT>
</OIRA_DATA>
"""

# Live under-review rows include <EXPEDITED_REVIEW> and occasional <REVIEW_EXTENDED>.
_REVIEWS_PENDING_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<OIRA_DATA RUNDATE="2026-01-05">
<REGACT>
<AGENCY_CODE>2060</AGENCY_CODE>
<RIN>2060-AV99</RIN>
<TITLE>Pending Rule</TITLE>
<STAGE>Proposed Rule</STAGE>
<ECONOMICALLY_SIGNIFICANT>No</ECONOMICALLY_SIGNIFICANT>
<DATE_RECEIVED>2026-01-03</DATE_RECEIVED>
<LEGAL_DEADLINE>None</LEGAL_DEADLINE>
<EXPEDITED_REVIEW>Yes</EXPEDITED_REVIEW>
<REVIEW_EXTENDED>Yes</REVIEW_EXTENDED>
</REGACT>
</OIRA_DATA>
"""

# First-half 2024 omits MEETING_ID, uses Cp1252 encoding with real \x97 em-dash and \x92 apostrophe,
# and double-escapes HTML entities (&amp;#040; -> "(").
_MEETINGS_H1_XML = (
    b"<?xml version='1.0'  encoding='Cp1252' ?>\n"
    b"<RESULTS>\n"
    b"\t<ROW>\n"
    b"\t\t<RIN>0581-AE30</RIN>\n"
    b"\t\t<TITLE>Heavy-Duty Vehicles\x97Phase 3: Agency\x92s Standards</TITLE>\n"
    b"\t\t<AGENCYSUBAGENCYACRONYM>0581-USDA/AMS</AGENCYSUBAGENCYACRONYM>\n"
    b"\t\t<RULE_STAGE_DESC>Prerule Stage</RULE_STAGE_DESC>\n"
    b"\t\t<MEETINGDATETIME>08-MAY-24</MEETINGDATETIME>\n"
    b"\t\t<REQUESTOR>Ranchers &amp;#040;R-CALF&amp;#041; &amp;amp; Friends</REQUESTOR>\n"
    b"\t\t<REQUESTOR_NAME>Patty  Lovera</REQUESTOR_NAME>\n"
    b"\t\t<TYPE_CD>C</TYPE_CD>\n"
    b"\t\t<MEETING_TYPE>Completed</MEETING_TYPE>\n"
    b"\t\t<SUMMARY> </SUMMARY>\n"
    b"\t</ROW>\n"
    b"\t<ROW>\n"
    b"\t\t<RIN>0581-AE30</RIN>\n"
    b"\t\t<TITLE>Heavy-Duty Vehicles\x97Phase 3</TITLE>\n"
    b"\t\t<AGENCYSUBAGENCYACRONYM>0581-USDA/AMS</AGENCYSUBAGENCYACRONYM>\n"
    b"\t\t<RULE_STAGE_DESC>Prerule Stage</RULE_STAGE_DESC>\n"
    b"\t\t<MEETINGDATETIME>02-OCT-24</MEETINGDATETIME>\n"
    b"\t\t<REQUESTOR>Second Group</REQUESTOR>\n"
    b"\t\t<REQUESTOR_NAME>John Roe</REQUESTOR_NAME>\n"
    b"\t\t<TYPE_CD>C</TYPE_CD>\n"
    b"\t\t<MEETING_TYPE>Completed</MEETING_TYPE>\n"
    b"\t\t<SUMMARY></SUMMARY>\n"
    b"\t</ROW>\n"
    b"</RESULTS>\n"
)

_MEETINGS_H2_XML = b"""<?xml version='1.0'  encoding='Cp1252' ?>
<RESULTS>
	<ROW>
		<RIN>1018-BH58</RIN>
		<MEETING_ID>516723</MEETING_ID>
		<TITLE>Critical Habitat</TITLE>
		<AGENCYSUBAGENCYACRONYM>1018-DOI/FWS</AGENCYSUBAGENCYACRONYM>
		<RULE_STAGE_DESC>Proposed Rule Stage</RULE_STAGE_DESC>
		<MEETINGDATETIME>11-JUL-24</MEETINGDATETIME>
		<REQUESTOR>Center for Biological Diversity</REQUESTOR>
		<REQUESTOR_NAME>Stephanie Kurose</REQUESTOR_NAME>
		<TYPE_CD>N</TYPE_CD>
		<MEETING_TYPE>No Show</MEETING_TYPE>
		<SUMMARY>Discussed habitat.</SUMMARY>
	</ROW>
</RESULTS>
"""

_HTML_ERROR = b"\n\n\n<html lang='en'><head><title>Error</title></head><body>File not found</body></html>"

_FILES: dict[str, bytes] = {
    "AGY_AGENCY_LIST.xml": _AGENCIES_XML,
    "EO_RULE_COMPLETED_1981.xml": _REVIEWS_1981_XML,
    "EO_RULE_COMPLETED_2025.xml": _REVIEWS_2025_XML,
    "EO_RULE_COMPLETED_YTD.xml": _REVIEWS_YTD_XML,
    "EO_RULES_UNDER_REVIEW.xml": _REVIEWS_PENDING_XML,
    "EO_12866_Meeting_Data_First_Half_2024.xml": _MEETINGS_H1_XML,
    "EO_12866_Meeting_Data_Second_Half_2024.xml": _MEETINGS_H2_XML,
}


def _fixed_clock() -> datetime:
    return datetime(2026, 11, 25, 16, 0, 0, tzinfo=UTC)


def _url_map(files: dict[str, bytes] | None = None, report_html: str = _REPORT_LIST_HTML) -> dict[str, bytes]:
    source = _FILES if files is None else files
    mapping = {REPORT_LIST_URL: report_html.encode("utf-8")}
    for name, body in source.items():
        mapping[xml_file_url(name)] = body
    return mapping


def _make_fetcher(
    files: dict[str, bytes] | None = None,
    *,
    report_html: str = _REPORT_LIST_HTML,
) -> tuple[Callable[[str], bytes], list[str]]:
    mapping = _url_map(files, report_html=report_html)
    requested: list[str] = []

    def fetch(url: str) -> bytes:
        requested.append(url)
        return mapping.get(url, _HTML_ERROR)

    return fetch, requested


def _make_client(
    files: dict[str, bytes] | None = None,
    *,
    on_request: Callable[[httpx.Request], httpx.Response] | None = None,
) -> tuple[httpx.Client, list[httpx.Request]]:
    source = _FILES if files is None else files
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if on_request is not None:
            return on_request(request)
        if request.url.path.endswith("/XMLReportList"):
            return httpx.Response(200, text=_REPORT_LIST_HTML, headers={"Content-Type": "text/html"})
        name = request.url.params.get("f", "")
        body = source.get(name, _HTML_ERROR)
        ctype = "application/xml" if name in source else "text/html"
        return httpx.Response(200, content=body, headers={"Content-Type": ctype})

    return httpx.Client(transport=httpx.MockTransport(handler)), requests


# --------------------------------------------------------------------------- #
# Discovery & dates
# --------------------------------------------------------------------------- #


def test_list_report_files_discovers_exports_and_skips_30_days():
    index = list_report_files(_REPORT_LIST_HTML)
    assert isinstance(index, OiraReportIndex)
    assert index.agency_list == "AGY_AGENCY_LIST.xml"
    assert index.completed_years == (
        (1981, "EO_RULE_COMPLETED_1981.xml"),
        (2025, "EO_RULE_COMPLETED_2025.xml"),
    )
    assert index.completed_ytd == "EO_RULE_COMPLETED_YTD.xml"
    assert index.under_review == "EO_RULES_UNDER_REVIEW.xml"
    assert index.meeting_files == (
        "EO_12866_Meeting_Data_First_Half_2024.xml",
        "EO_12866_Meeting_Data_Second_Half_2024.xml",
    )
    selected = index.review_files()
    assert selected == (
        "EO_RULE_COMPLETED_1981.xml",
        "EO_RULE_COMPLETED_2025.xml",
        "EO_RULE_COMPLETED_YTD.xml",
        "EO_RULES_UNDER_REVIEW.xml",
    )
    assert "EO_RULE_COMPLETED_30_DAYS.xml" not in selected
    assert index.years_with_files() == frozenset({1981, 2025})


def test_parse_report_list_refuses_empty_or_error_pages():
    with pytest.raises(OiraUnavailableError, match="no OIRA EO 12866 export links"):
        parse_report_list(
            "<html><body><a href='/public/do/XMLViewFileAction?f=REGINFO_RIN_DATA_202510.xml'>x</a></body></html>"
        )

    with pytest.raises(OiraUnavailableError, match="error/block page"):
        list_report_files(b"<html><head><title>403 Forbidden</title></head><body>Access Denied</body></html>")

    incomplete = OiraReportIndex(
        agency_list="AGY_AGENCY_LIST.xml",
        completed_years=((2025, "EO_RULE_COMPLETED_2025.xml"),),
        completed_ytd=None,
        under_review="EO_RULES_UNDER_REVIEW.xml",
        meeting_files=(),
    )
    with pytest.raises(OiraUnavailableError, match="EO_RULE_COMPLETED_YTD.xml"):
        incomplete.review_files()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2025-08-11", "2025-08-11"),
        ("02-OCT-24", "2024-10-02"),
        ("08-MAY-24", "2024-05-08"),
        ("15-JAN-80", "1980-01-15"),
        ("31-DEC-99", "1999-12-31"),
        ("01-JAN-79", "2079-01-01"),
        ("01-JAN-00", "2000-01-01"),
        ("02-OCT-2024", "2024-10-02"),
        ("31-FEB-24", None),
        ("not-a-date", None),
        ("   ", None),
        (None, None),
    ],
)
def test_parse_oira_date_handles_iso_and_two_digit_year_pivot(raw, expected):
    assert parse_oira_date(raw) == expected


# --------------------------------------------------------------------------- #
# Reviews & meetings readers (offline injected fetch_bytes & replay)
# --------------------------------------------------------------------------- #


def test_reviews_reader_parses_all_quirks_dedups_ytd_and_captures_sha256():
    fetch, requested = _make_fetcher()
    captured: list[OiraCapturedFile] = []
    reader = OiraReviewsReader(fetch_bytes=fetch, on_capture=captured.append, clock=_fixed_clock)

    assert reader.pause_seconds == 0.0
    docs = list(reader.iter_records())

    assert [d["rin"] for d in docs] == ["2527-AA01", "3039-AA02", "2060-AA01", "2060-AV12", "2060-AV99"]
    assert xml_file_url("EO_RULE_COMPLETED_30_DAYS.xml") not in requested
    assert reader.file_counts == {
        "EO_RULE_COMPLETED_1981.xml": 2,
        "EO_RULE_COMPLETED_2025.xml": 1,
        "EO_RULE_COMPLETED_YTD.xml": 1,  # 2025 overlap row dropped
        "EO_RULES_UNDER_REVIEW.xml": 1,
    }
    assert reader.last_keys == [
        "EO_RULE_COMPLETED_1981.xml",
        "EO_RULE_COMPLETED_2025.xml",
        "EO_RULE_COMPLETED_YTD.xml",
        "EO_RULES_UNDER_REVIEW.xml",
    ]
    assert reader.failed_keys == []
    assert reader.agencies["2060"] == AgencyEntry("2060", "OAR", "Office of Air and Radiation")
    assert reader.agencies["2060"].as_tuple() == ("OAR", "Office of Air and Radiation")

    old_1, old_2, modern, ytd, pending = docs
    # Pre-2000 file without <?xml?>, defunct agency codes preserved, literal DECISION preserved.
    assert old_1["agency_number"] == "2527"
    assert old_1["agency_number"] not in reader.agencies
    assert old_1["title"] == "An Old Rule"
    assert old_1["decision"] == "Consistent w/no change"
    assert old_1["review_status"] == CONCLUDED and old_1["under_review"] is False
    assert old_1["flags"] == {}
    assert old_1["source_file"] == "EO_RULE_COMPLETED_1981.xml"
    assert old_1["source_sha256"] == sha256_digest(_REVIEWS_1981_XML)
    assert old_2["agency_number"] == "3039"

    # Unknown future flags captured dynamically alongside known flags.
    assert modern["published_date"] is None
    assert modern["flags"] == {
        "unfunded_mandates": "No",
        "tcja": "No",
        "future_policy_flag": "Yes",
    }

    # Whitespace-only <MAJOR> </MAJOR> and <TCJA>   </TCJA> normalized to None / omitted.
    assert ytd["major"] is None
    assert ytd["flags"] == {}
    assert ytd["concluded_date"] == "2026-01-02"
    assert ytd["source_sha256"] == sha256_digest(_REVIEWS_YTD_XML)

    # Under-review row preserves EXPEDITED_REVIEW and REVIEW_EXTENDED dynamically.
    assert pending["under_review"] is True
    assert pending["review_status"] == UNDER_REVIEW
    assert pending["concluded_date"] is None and pending["decision"] is None
    assert pending["review_extended"] == "Yes"
    assert pending["flags"] == {"expedited_review": "Yes", "review_extended": "Yes"}
    assert pending["source_sha256"] == sha256_digest(_REVIEWS_PENDING_XML)

    # on_capture recorded exact original bytes, SHA-256, URL, byte_size, and UTC timestamp.
    assert [c.file_name for c in captured] == [
        "AGY_AGENCY_LIST.xml",
        "EO_RULE_COMPLETED_1981.xml",
        "EO_RULE_COMPLETED_2025.xml",
        "EO_RULE_COMPLETED_YTD.xml",
        "EO_RULES_UNDER_REVIEW.xml",
    ]
    for cap in captured:
        expected_bytes = _FILES[cap.file_name]
        assert cap.raw_bytes == expected_bytes
        assert cap.byte_size == len(expected_bytes)
        assert cap.sha256 == "sha256:" + hashlib.sha256(expected_bytes).hexdigest()
        assert cap.url == xml_file_url(cap.file_name)
        assert cap.fetched_at == "2026-11-25T16:00:00Z"


def test_meetings_reader_decodes_cp1252_entities_missing_id_and_preserves_raw_sha256():
    fetch, _ = _make_fetcher()
    captured: list[OiraCapturedFile] = []
    reader = OiraMeetingsReader(fetch_bytes=fetch, on_capture=captured.append, clock=_fixed_clock)

    docs = list(reader.iter_records())
    assert len(docs) == 3

    first, second, third = docs
    assert first["meeting_id"] is None
    assert first["title"] == "Heavy-Duty Vehicles\u2014Phase 3: Agency\u2019s Standards"
    assert first["requestor_organization"] == "Ranchers (R-CALF) & Friends"
    assert first["requestor_name"] == "Patty Lovera"
    assert first["meeting_date"] == "2024-05-08"
    assert (first["agency_number"], first["agency_acronym"]) == ("0581", "USDA/AMS")
    assert first["type_code"] == "C"
    assert first["meeting_status"] == "Completed"
    assert first["summary"] is None
    assert first["source_file"] == "EO_12866_Meeting_Data_First_Half_2024.xml"
    # Hash pins exact original Cp1252 bytes, not UTF-8 transcoded bytes.
    assert first["source_sha256"] == sha256_digest(_MEETINGS_H1_XML)

    assert second["meeting_date"] == "2024-10-02"
    assert second["title"] == "Heavy-Duty Vehicles\u2014Phase 3"

    assert third["meeting_id"] == "516723"
    assert third["meeting_date"] == "2024-07-11"
    assert third["meeting_status"] == "No Show"
    assert third["type_code"] == "N"
    assert third["summary"] == "Discussed habitat."
    assert third["source_sha256"] == sha256_digest(_MEETINGS_H2_XML)

    h1_capture = next(c for c in captured if c.file_name == "EO_12866_Meeting_Data_First_Half_2024.xml")
    assert b"\x97" in h1_capture.raw_bytes
    assert h1_capture.sha256 == first["source_sha256"]


def test_offline_replay_functions_work_without_http_client():
    index = list_report_files(_REPORT_LIST_HTML)
    agencies = parse_agency_list(_AGENCIES_XML)
    assert agencies["0581"] == AgencyEntry("0581", "AMS", "Agricultural Marketing Service")

    ytd_rows = list(
        parse_reviews_xml(
            _REVIEWS_YTD_XML,
            source_file="EO_RULE_COMPLETED_YTD.xml",
            years_with_files=index.years_with_files(),
        )
    )
    assert [r["rin"] for r in ytd_rows] == ["2060-AV12"]
    assert ytd_rows[0]["source_sha256"] == sha256_digest(_REVIEWS_YTD_XML)

    meeting_rows = list(parse_meetings_xml(_MEETINGS_H1_XML, source_file="EO_12866_Meeting_Data_First_Half_2024.xml"))
    assert len(meeting_rows) == 2
    assert meeting_rows[0]["title"] == "Heavy-Duty Vehicles\u2014Phase 3: Agency\u2019s Standards"


def test_offline_import_does_not_load_httpx():
    code = (
        "import sys; "
        "import spicy_docs.sources.oira as o; "
        "assert 'httpx' not in sys.modules, 'httpx should be lazily imported'; "
        "idx = o.list_report_files('<a href=\"/public/do/XMLViewFileAction?f=EO_RULE_COMPLETED_2025.xml\">x</a>'); "
        "assert idx.completed_years == ((2025, 'EO_RULE_COMPLETED_2025.xml'),); "
        "assert 'httpx' not in sys.modules"
    )
    result = subprocess.run([sys.executable, "-c", code], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# --------------------------------------------------------------------------- #
# XML safety, HTML error pages, and agency-list degradation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("payload", "exc_type", "pattern"),
    [
        (_HTML_ERROR, OiraUnavailableError, "error/HTML page"),
        (b"<!DOCTYPE html><html><body>Missing</body></html>", OiraUnavailableError, "error/HTML page"),
        (b'{"error": "missing"}', OiraUnavailableError, "sniffed json"),
        (b"", OiraUnavailableError, "empty response body"),
        (
            b"<!DOCTYPE OIRA_DATA [<!ENTITY xxe 'boom'>]><OIRA_DATA><REGACT><TITLE>&xxe;</TITLE></REGACT></OIRA_DATA>",
            OiraSourceError,
            "DOCTYPE",
        ),
        (b'<?xml version="1.0"?><RESULTS><ROW/></RESULTS>', OiraSourceError, "expected XML root <OIRA_DATA>"),
        (b'<?xml version="1.0"?><OIRA_DATA><REGACT>', OiraSourceError, "malformed"),
    ],
)
def test_xml_validation_refuses_error_pages_dtds_and_wrong_roots(payload, exc_type, pattern):
    with pytest.raises(exc_type, match=pattern):
        list(parse_reviews_xml(payload, source_file="EO_RULE_COMPLETED_2025.xml"))


def test_meetings_xml_refuses_wrong_root_tag():
    with pytest.raises(OiraSourceError, match="expected XML root <RESULTS>"):
        list(parse_meetings_xml(_REVIEWS_2025_XML, source_file="EO_12866_Meeting_Data_First_Half_2024.xml"))


def test_missing_review_export_fails_and_records_failed_key():
    files = dict(_FILES)
    del files["EO_RULE_COMPLETED_2025.xml"]
    fetch, _ = _make_fetcher(files)
    captured: list[OiraCapturedFile] = []
    reader = OiraReviewsReader(fetch_bytes=fetch, on_capture=captured.append)

    with pytest.raises(OiraUnavailableError, match="EO_RULE_COMPLETED_2025.xml"):
        list(reader.iter_records())

    assert reader.failed_keys == ["EO_RULE_COMPLETED_2025.xml"]
    assert all(c.file_name != "EO_RULE_COMPLETED_2025.xml" for c in captured)


def test_agency_list_missing_degrades_gracefully():
    files = dict(_FILES)
    del files["AGY_AGENCY_LIST.xml"]
    fetch, _ = _make_fetcher(files)
    reader = OiraReviewsReader(fetch_bytes=fetch)

    docs = list(reader.iter_records())
    assert len(docs) == 5
    assert reader.agencies == {}


# --------------------------------------------------------------------------- #
# Live HTTP client behavior: User-Agent, 401/403 abort, 5xx/429 retries,
# MAX_FILE_BYTES streaming limit, host pinning, and pacing defaults
# --------------------------------------------------------------------------- #


def test_live_http_sends_user_agent_and_defaults_pause_seconds():
    client, requests = _make_client()
    sleeps: list[float] = []
    reader = OiraMeetingsReader(client=client, sleep=sleeps.append)

    assert reader.pause_seconds == DEFAULT_PAUSE_SECONDS
    docs = list(reader.iter_records())
    assert len(docs) == 3
    assert all(req.headers.get("user-agent") == DEFAULT_USER_AGENT for req in requests)
    # 1 report list + 1 agency list + 2 meeting files = 4 requests -> 3 inter-request pauses.
    assert sleeps == [DEFAULT_PAUSE_SECONDS, DEFAULT_PAUSE_SECONDS, DEFAULT_PAUSE_SECONDS]


@pytest.mark.parametrize("status_code", [401, 403])
def test_401_and_403_abort_immediately_without_retry_even_on_agency_list(status_code):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path.endswith("/XMLReportList"):
            return httpx.Response(200, text=_REPORT_LIST_HTML)
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(status_code, content=b"Access Denied")
        return httpx.Response(200, content=_FILES[request.url.params["f"]])

    client, _ = _make_client(on_request=handler)
    sleeps: list[float] = []
    reader = OiraReviewsReader(client=client, pause_seconds=0.0, sleep=sleeps.append)

    with pytest.raises(OiraAccessRefusedError) as exc_info:
        list(reader.iter_records())

    assert isinstance(exc_info.value, CredentialRefusedError)
    assert isinstance(exc_info.value, OiraUnavailableError)
    # Must abort on the first 401/403 attempt without retrying or continuing to review files.
    assert calls == [REPORT_LIST_URL, xml_file_url("AGY_AGENCY_LIST.xml")]
    assert sleeps == []


def test_transient_5xx_429_and_transport_errors_retry_up_to_4_attempts():
    attempts: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        key = request.url.params.get("f", "REPORT_LIST")
        attempts[key] = attempts.get(key, 0) + 1
        if key == "EO_12866_Meeting_Data_First_Half_2024.xml":
            if attempts[key] == 1:
                raise httpx.ConnectTimeout("timed out")
            if attempts[key] == 2:
                return httpx.Response(429, headers={"Retry-After": "3"})
            if attempts[key] == 3:
                return httpx.Response(503)
        if request.url.path.endswith("/XMLReportList"):
            return httpx.Response(200, text=_REPORT_LIST_HTML)
        return httpx.Response(200, content=_FILES[key])

    client, _ = _make_client(on_request=handler)
    sleeps: list[float] = []
    reader = OiraMeetingsReader(client=client, pause_seconds=0.0, sleep=sleeps.append)

    docs = list(reader.iter_records())
    assert len(docs) == 3
    assert attempts["EO_12866_Meeting_Data_First_Half_2024.xml"] == 4
    # Attempt 1 -> 1.0s, attempt 2 (Retry-After: 3) -> 3.0s, attempt 3 -> 4.0s.
    assert sleeps == [1.0, 3.0, 4.0]


def test_5xx_exhausts_after_4_attempts():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path.endswith("/XMLReportList"):
            return httpx.Response(200, text=_REPORT_LIST_HTML)
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(200, content=_AGENCIES_XML)
        attempts += 1
        return httpx.Response(502)

    client, _ = _make_client(on_request=handler)
    sleeps: list[float] = []
    reader = OiraMeetingsReader(client=client, pause_seconds=0.0, sleep=sleeps.append)

    with pytest.raises(OiraUnavailableError, match="failed after 4 attempt"):
        list(reader.iter_records())
    assert attempts == 4
    assert sleeps == [1.0, 2.0, 4.0]


def test_max_file_bytes_enforced_while_streaming_and_on_injected_fetch():
    chunks_yielded = 0

    class CountingStream(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal chunks_yielded
            for _ in range(10):
                chunks_yielded += 1
                yield b"x" * 1024

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/XMLReportList"):
            return httpx.Response(200, text=_REPORT_LIST_HTML)
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(200, content=_AGENCIES_XML)
        return httpx.Response(200, stream=CountingStream())

    client, _ = _make_client(on_request=handler)
    reader = OiraMeetingsReader(client=client, pause_seconds=0.0, max_file_bytes=2500)

    with pytest.raises(OiraUnavailableError, match="exceeds max_bytes"):
        list(reader.iter_records())
    # Streaming stopped on chunk 3 (3072 > 2500), never draining all 10 chunks.
    assert chunks_yielded == 3

    # Also enforced when Content-Length header alone exceeds max_file_bytes.
    def header_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(200, content=_AGENCIES_XML)
        return httpx.Response(200, headers={"Content-Length": "999999"}, content=b"<RESULTS/>")

    header_client, _ = _make_client(on_request=header_handler)
    with pytest.raises(OiraUnavailableError, match="Content-Length"):
        list(
            OiraMeetingsReader(
                client=header_client,
                pause_seconds=0.0,
                max_file_bytes=512,
                files=["EO_12866_Meeting_Data_First_Half_2024.xml"],
            ).iter_records()
        )

    # Also enforced on injected fetch_bytes results.
    assert MAX_FILE_BYTES == 32 * 1024 * 1024
    with pytest.raises(OiraUnavailableError, match="exceeds max_bytes"):
        list(
            OiraMeetingsReader(
                fetch_bytes=lambda url: _REPORT_LIST_HTML.encode() if url == REPORT_LIST_URL else b"x" * 1024,
                max_file_bytes=512,
                files=["EO_12866_Meeting_Data_First_Half_2024.xml"],
            ).iter_records()
        )


def test_redirect_to_disallowed_host_or_http_downgrade_is_refused():
    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(200, content=_AGENCIES_XML)
        return httpx.Response(
            302, headers={"Location": "https://evil.example/EO_12866_Meeting_Data_First_Half_2024.xml"}
        )

    client, _ = _make_client(on_request=handler)
    reader = OiraMeetingsReader(
        client=client,
        pause_seconds=0.0,
        files=["EO_12866_Meeting_Data_First_Half_2024.xml"],
    )

    with pytest.raises(OiraUnavailableError, match="left www.reginfo.gov"):
        list(reader.iter_records())
    assert seen_hosts == ["www.reginfo.gov", "www.reginfo.gov"]

    # Also verify HTTP downgrade on same host is refused.
    def downgrade_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(200, content=_AGENCIES_XML)
        return httpx.Response(302, headers={"Location": "http://www.reginfo.gov/public/do/XMLViewFileAction?f=x.xml"})

    client2, _ = _make_client(on_request=downgrade_handler)
    with pytest.raises(OiraUnavailableError, match="left www.reginfo.gov"):
        list(
            OiraMeetingsReader(
                client=client2,
                pause_seconds=0.0,
                files=["EO_12866_Meeting_Data_First_Half_2024.xml"],
            ).iter_records()
        )


def test_same_host_https_redirect_is_followed():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("f") == "AGY_AGENCY_LIST.xml":
            return httpx.Response(200, content=_AGENCIES_XML)
        if request.url.params.get("redirected") != "1":
            return httpx.Response(
                302,
                headers={
                    "Location": "/public/do/XMLViewFileAction?f=EO_12866_Meeting_Data_Second_Half_2024.xml&redirected=1"
                },
            )
        return httpx.Response(200, content=_MEETINGS_H2_XML)

    client, _ = _make_client(on_request=handler)
    reader = OiraMeetingsReader(
        client=client,
        pause_seconds=0.0,
        files=["EO_12866_Meeting_Data_Second_Half_2024.xml"],
    )
    docs = list(reader.iter_records())
    assert len(docs) == 1
    assert docs[0]["meeting_id"] == "516723"


def test_invalid_file_name_refused():
    with pytest.raises(OiraSourceError, match="invalid RegInfo.gov XML file name"):
        xml_file_url("../etc/passwd")
    with pytest.raises(OiraSourceError, match="invalid RegInfo.gov XML file name"):
        OiraReviewsReader(files=["bad/name.xml"])


def test_reader_accepts_prebuilt_index_and_resets_state_across_iterations():
    fetch, requested = _make_fetcher()
    index = list_report_files(_REPORT_LIST_HTML)
    reader = OiraReviewsReader(index=index, fetch_bytes=fetch, clock=_fixed_clock)

    first_run = list(reader.iter_records())
    assert REPORT_LIST_URL not in requested
    assert len(first_run) == 5

    second_run = list(reader.iter_records())
    assert len(second_run) == 5
    assert reader.file_counts == {
        "EO_RULE_COMPLETED_1981.xml": 2,
        "EO_RULE_COMPLETED_2025.xml": 1,
        "EO_RULE_COMPLETED_YTD.xml": 1,
        "EO_RULES_UNDER_REVIEW.xml": 1,
    }
    assert len(reader.last_keys) == 4


def test_module_exports_expected_symbols():
    assert oira.REPORT_LIST_URL == "https://www.reginfo.gov/public/do/XMLReportList"
    assert oira.XML_FILE_URL == "https://www.reginfo.gov/public/do/XMLViewFileAction?f={file_name}"
    assert oira.UNDER_REVIEW == "under_review"
    assert oira.CONCLUDED == "concluded"
    assert oira.DEFAULT_USER_AGENT == "spicy-docs-oira/1.0 (+https://github.com/mikewolfd/spicy-regs)"
    assert oira.MAX_FILE_BYTES == 32 * 1024 * 1024
