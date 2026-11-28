"""Real public Form 278e multi-part replay, cover reading, route controls and explicit refusals."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.executive_disclosures import (
    DEFAULT_USER_AGENT,
    LAYOUT_PROFILES,
    MAX_BYTES,
    MAX_PAGES,
    PARSER_REVISION,
    ROUTE_A_HOSTS,
    ROUTE_B_HOSTS,
    CoverMetadata,
    DisclosureUnavailable,
    ExecutiveDisclosureAcquirer,
    ExecutiveDisclosureError,
    UnsupportedDisclosure,
    get_layout_profile,
    oge_public_level12_url,
    public_archive_url,
    public_filing_url,
    read_excel_278e,
    read_form278e_cover,
    read_part6,
)
from spicy_docs.transport.captured import attached_capture

FIXTURE = Path(__file__).parent / "fixtures/executive_disclosures/harris-2024.pdf"
URL = "https://bidenwhitehouse.archives.gov/wp-content/uploads/2024/05/Harris-Kamala-D.-2024-Annual-278.pdf"
ROUTE_B_EXTAPPS_URL = (
    "https://extapps2.oge.gov/201/Presiden.nsf/PAS+Index/0123456789abcdef0123456789abcdef/$FILE/Cabinet-Annual-278e.pdf"
)
ROUTE_B_OGE_URL = "https://www.oge.gov/web/oge.nsf/0/0123456789abcdef0123456789abcdef/$FILE/Level1-Annual-278e.pdf"


# ---------------------------------------------------------------------------
# Existing backward-compatibility Part 6 & route control tests
# ---------------------------------------------------------------------------


def test_real_public_report_keeps_ranges_blank_slots_and_native_period():
    pytest.importorskip("pymupdf")
    result = read_part6(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2023)
    assert result.source_sha256 == "sha256:e5e9308b0443d0a7f96348172f795e76b3f433f09c0b016446562fd33af70089"
    assert result.parser_revision == PARSER_REVISION
    assert len(result.pages) == 1 and result.pages[0]["page"] == 8
    assert len(result.rows) == 20 and sum(row["blank_slot"] for row in result.rows) == 15
    row = result.rows[0]
    assert row["value_raw"] == "$50,001 - $100,000" and row["income_amount_raw"] == "$201 - $1,000"
    assert row["description_raw"] == "(Self) U.S. bank #1 (cash)"
    trust = result.rows[3]
    assert trust["row_number_raw"] == "4." and not trust["blank_slot"]
    assert trust["value_raw"] == "" and trust["income_amount_raw"] == "" and trust["eif_raw"] == "No"
    assert "Kamala D. Harris" in result.pages[0]["page_text"]
    identity = json.loads(result.pages[0]["filer_identity_json"])
    assert identity["section"]["label_raw"] == "Filer's Name"
    assert identity["section"]["value_raw"] == "Kamala D. Harris"
    assert identity["cover"]["fields"] == [
        {"label_raw": "Last Name", "value_raw": "Harris"},
        {"label_raw": "First Name", "value_raw": "Kamala"},
        {"label_raw": "MI", "value_raw": "D."},
    ]


@pytest.mark.parametrize("section", ["Part 2", "278-T", "Part 7: Transactions"])
def test_unsupported_sections_never_return_empty_facts(section):
    with pytest.raises(UnsupportedDisclosure, match="only Form 278e Part 6"):
        read_part6(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2023, section=section)


def test_filename_year_cannot_replace_native_reporting_year():
    pytest.importorskip("pymupdf")
    with pytest.raises(ExecutiveDisclosureError, match="native report year differs"):
        read_part6(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2024)


@pytest.mark.parametrize("name", ["Another Official", "Self", "Harris", "Kamala D Harris", "kamala D. Harris"])
def test_wrong_person_is_refused(name):
    pytest.importorskip("pymupdf")
    with pytest.raises(ExecutiveDisclosureError, match="filer identity") as caught:
        read_part6(FIXTURE.read_bytes(), filer_name=name, report_year=2023)
    assert "native Filer's Name='Kamala D. Harris'" in str(caught.value)
    assert f"declared={name!r}" in str(caught.value)


def test_changed_table_heading_refuses_instead_of_partial_success():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        page = doc[7]
        for box in page.search_for("Income Amount"):
            page.add_redact_annot(box)
        page.apply_redactions()
        changed = doc.tobytes()
    with pytest.raises(UnsupportedDisclosure, match="complete ruled Part 6 table"):
        read_part6(changed, filer_name="Kamala D. Harris", report_year=2023)


def test_amendment_requires_explicit_reconciliation():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        doc.new_page().insert_text((50, 50), "Amendment: Correction to Part 6")
        changed = doc.tobytes()
    with pytest.raises(UnsupportedDisclosure, match="amendment requires"):
        read_part6(changed, filer_name="Kamala D. Harris", report_year=2023)


@pytest.mark.parametrize(
    "url",
    [
        "https://extapps2.oge.gov/201/Presiden.nsf/201%20Request?OpenForm",
        "https://www.oge.gov/report.pdf",
        URL + "?token=example",
        URL.replace("https:", "http:"),
        URL.replace("Harris-Kamala-D.", "../Harris-Kamala-D."),
    ],
)
def test_form201_attestations_and_other_routes_refuse_before_network(url):
    with pytest.raises(ExecutiveDisclosureError, match="publicly posted"):
        public_filing_url(url)


def test_acquirer_keeps_exact_bytes_and_absence_capture():
    body = FIXTURE.read_bytes()
    with ExecutiveDisclosureAcquirer(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, stream=httpx.ByteStream(body), headers={"Content-Type": "application/pdf"}
            )
        )
    ) as acquirer:
        assert acquirer.acquire_pdf(URL).body == body
    with ExecutiveDisclosureAcquirer(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(410, stream=httpx.ByteStream(b"gone"), headers={"Content-Type": "text/html"})
        )
    ) as acquirer:
        with pytest.raises(DisclosureUnavailable) as caught:
            acquirer.acquire_pdf(URL)
        capture = attached_capture(caught.value)
        assert capture is not None
        assert capture.status_code == 410
        assert capture.body == b"gone"


def test_success_shaped_challenge_is_not_pdf():
    with (
        ExecutiveDisclosureAcquirer(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    stream=httpx.ByteStream(b"<html>Access form</html>"),
                    headers={"Content-Type": "application/pdf"},
                )
            )
        ) as acquirer,
        pytest.raises(ExecutiveDisclosureError),
    ):
        acquirer.acquire_pdf(URL)


@pytest.mark.parametrize("status", [401, 403])
def test_access_refusal_aborts_without_retry(status):
    from spicy_docs.transport.credentials import CredentialRefusedError

    requests = []

    def answer(request):
        requests.append(request)
        return httpx.Response(status, stream=httpx.ByteStream(b"access refused"), headers={"Content-Type": "text/html"})

    with (
        ExecutiveDisclosureAcquirer(transport=httpx.MockTransport(answer)) as acquirer,
        pytest.raises(CredentialRefusedError),
    ):
        acquirer.acquire_pdf(URL)
    assert len(requests) == 1


def test_only_name_whitespace_is_normalized_and_native_label_is_preserved():
    pytest.importorskip("pymupdf")
    result = read_part6(FIXTURE.read_bytes(), filer_name="  Kamala\tD.\nHarris  ", report_year=2023)
    assert json.loads(result.pages[0]["filer_identity_json"])["section"]["value_raw"] == "Kamala D. Harris"


def _replace_original_text(page_number: int, old: str, new: str) -> bytes:
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as document:
        page = document[page_number - 1]
        boxes = page.search_for(old)
        assert len(boxes) == 1
        box = boxes[0]
        page.add_redact_annot(box)
        page.apply_redactions(images=0, graphics=0)
        if new:
            page.insert_text((box.x0, box.y1 - 2), new, fontsize=9)
        return document.tobytes(garbage=4, deflate=True)


@pytest.mark.parametrize(
    "old,new,reason",
    [
        ("Filer's Name", "", "Filer's Name field is missing or ambiguous"),
        ("Kamala D. Harris", "Filer's Name", "complete ruled Part 6 table"),
    ],
)
def test_missing_or_ambiguous_native_name_label_refuses(old, new, reason):
    body = _replace_original_text(8, old, new)
    # Duplicate label text also makes PyMuPDF's table header ambiguous, so that
    # malformed shape refuses before a native value can be selected.
    with pytest.raises(ExecutiveDisclosureError, match=reason):
        read_part6(body, filer_name="Kamala D. Harris", report_year=2023)


def test_cover_and_section_native_spelling_disagreement_refuses():
    body = _replace_original_text(1, "Harris", "Harriz")
    with pytest.raises(ExecutiveDisclosureError, match="cover/Part 6 filer identity differs") as caught:
        read_part6(body, filer_name="Kamala D. Harris", report_year=2023)
    assert "Harriz" in str(caught.value) and "Kamala D. Harris" in str(caught.value)


# ---------------------------------------------------------------------------
# Slice 1: Multi-host Route A allowlist & opt-in Route B controls
# ---------------------------------------------------------------------------


def test_bounds_and_host_allowlists_match_blueprint():
    assert MAX_BYTES == 64 * 1024**2
    assert MAX_PAGES == 512
    assert {"bidenwhitehouse.archives.gov", "trumpwhitehouse.archives.gov", "whitehouse.gov"} <= ROUTE_A_HOSTS
    assert {"extapps2.oge.gov", "oge.gov"} <= ROUTE_B_HOSTS


@pytest.mark.parametrize(
    "url",
    [
        "https://bidenwhitehouse.archives.gov/wp-content/uploads/2024/05/Harris-Kamala-D.-2024-Annual-278.pdf",
        "https://trumpwhitehouse.archives.gov/wp-content/uploads/2020/05/Pence-Michael-R.-2020-Annual-278.pdf",
        "https://whitehouse.gov/wp-content/uploads/2025/05/Official-2025-Annual-278.pdf",
        "https://www.whitehouse.gov/wp-content/uploads/2025/05/Official%202025%20Annual.PDF",
    ],
)
def test_route_a_allows_verified_zero_attestation_wh_hosts(url):
    assert public_archive_url(url) == url
    assert public_filing_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://whitehouse.gov/wp-content/uploads/2025/05/%2e%2e/secret.pdf",
        "https://trumpwhitehouse.archives.gov/wp-content/uploads/2020/05/file.html",
        "https://whitehouse.gov/wp-content/uploads/2025/05/file.pdf#page=1",
        "https://example.com/wp-content/uploads/2024/05/Harris.pdf",
        ROUTE_B_EXTAPPS_URL,
        ROUTE_B_OGE_URL,
    ],
)
def test_route_a_rejects_traversal_non_pdf_and_non_wh_hosts(url):
    with pytest.raises(ExecutiveDisclosureError, match="publicly posted"):
        public_archive_url(url)


@pytest.mark.parametrize("url", [ROUTE_B_EXTAPPS_URL, ROUTE_B_OGE_URL])
def test_route_b_url_validator_accepts_direct_level12_attachments(url):
    assert oge_public_level12_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://extapps2.oge.gov/201/Presiden.nsf/201%20Request?OpenForm",
        "https://extapps2.oge.gov/201/Presiden.nsf/201%20Request/0123456789abcdef0123456789abcdef/$FILE/Form201.pdf",
        "https://extapps2.oge.gov/201/Presiden.nsf/PAS+Index/0123456789abcdef0123456789abcdef/$FILE/Report.pdf?OpenDocument",
        "https://www.oge.gov/report.pdf",
        "http://extapps2.oge.gov/201/Presiden.nsf/PAS+Index/0123456789abcdef0123456789abcdef/$FILE/Report.pdf",
        "https://www.oge.gov/web/oge.nsf/0/0123456789abcdef0123456789abcdef/$FILE/..%2fsecret.pdf",
        "https://www.oge.gov/web/oge.nsf/login/0123456789abcdef0123456789abcdef/$FILE/Report.pdf",
        URL,
    ],
)
def test_route_b_always_hard_refuses_form201_and_non_attachment_urls(url):
    with pytest.raises(ExecutiveDisclosureError):
        oge_public_level12_url(url)


@pytest.mark.parametrize("url", [ROUTE_B_EXTAPPS_URL, ROUTE_B_OGE_URL])
def test_route_b_defaults_to_off_and_refuses_before_network(url):
    requests: list[httpx.Request] = []

    def fail_if_called(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise AssertionError("network must not be called when accepted_terms=False")

    with ExecutiveDisclosureAcquirer(transport=httpx.MockTransport(fail_if_called)) as acquirer:
        assert acquirer.accepted_terms is False
        with pytest.raises(ExecutiveDisclosureError, match="accepted_terms=True"):
            acquirer.acquire_pdf(url)
        with pytest.raises(ExecutiveDisclosureError, match="accepted_terms=True"):
            acquirer.acquire_oge_level12_pdf(url)
    assert requests == []


def test_route_b_with_accepted_terms_acquires_valid_pdf_and_sends_user_agent():
    body = FIXTURE.read_bytes()
    seen_agents: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen_agents.append(request.headers["user-agent"])
        return httpx.Response(200, stream=httpx.ByteStream(body), headers={"Content-Type": "application/pdf"})

    with ExecutiveDisclosureAcquirer(
        accepted_terms=True,
        max_requests=2,
        min_request_interval_seconds=0,
        transport=httpx.MockTransport(answer),
    ) as acquirer:
        assert acquirer.accepted_terms is True
        cap1 = acquirer.acquire_oge_level12_pdf(ROUTE_B_EXTAPPS_URL)
        cap2 = acquirer.acquire_pdf(ROUTE_B_OGE_URL)
        assert cap1.body == body and cap2.body == body
        with pytest.raises(ExecutiveDisclosureError):
            acquirer.acquire_pdf(URL)  # 3rd request exceeds max_requests=2
    assert seen_agents == [DEFAULT_USER_AGENT, DEFAULT_USER_AGENT]


@pytest.mark.parametrize(
    "content_type,payload,expected_match",
    [
        (
            "text/html",
            b"<html><body>Please verify you are human<div class='cf-turnstile'></div></body></html>",
            "CAPTCHA or bot-challenge",
        ),
        (
            "application/pdf",
            b"<html><title>Just a moment...</title><script>g-recaptcha</script></html>",
            "CAPTCHA or bot-challenge",
        ),
        (
            "text/html",
            b"<html><body><h1>OGE Form 201 Request</h1><p>I agree to the terms</p></body></html>",
            "Form 201 or terms-attestation",
        ),
        (
            "application/pdf",
            b"<html><body>The Ethics in Government Act prohibits unlawful use prohibition</body></html>",
            "Form 201 or terms-attestation",
        ),
        (
            "text/html",
            b"<html><body><h2>Sign In</h2><input type='password' name='pw'/></body></html>",
            "login or access-denied",
        ),
    ],
)
def test_route_b_refuses_captcha_form201_and_login_pages_with_retained_capture(content_type, payload, expected_match):
    with ExecutiveDisclosureAcquirer(
        accepted_terms=True,
        min_request_interval_seconds=0,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                stream=httpx.ByteStream(payload),
                headers={"Content-Type": content_type},
            )
        ),
    ) as acquirer:
        with pytest.raises(ExecutiveDisclosureError, match=expected_match) as caught:
            acquirer.acquire_oge_level12_pdf(ROUTE_B_EXTAPPS_URL)
        captured = attached_capture(caught.value)
        assert captured is not None
        assert captured.body == payload


def test_acquirer_validates_request_budget_and_user_agent():
    with pytest.raises(ExecutiveDisclosureError, match="at most"):
        ExecutiveDisclosureAcquirer(max_requests=999)
    with pytest.raises(ValueError, match="positive integer"):
        ExecutiveDisclosureAcquirer(max_requests=0)
    with pytest.raises(ExecutiveDisclosureError, match="User-Agent"):
        ExecutiveDisclosureAcquirer(user_agent="bad\r\nheader")
    with pytest.raises(ExecutiveDisclosureError, match="boolean"):
        ExecutiveDisclosureAcquirer(accepted_terms="yes")  # ty: ignore[invalid-argument-type]


# ---------------------------------------------------------------------------
# Slice 1: Deterministic Native Cover Reader (`read_form278e_cover`)
# ---------------------------------------------------------------------------


def test_cover_reader_extracts_real_harris_2024_metadata():
    pytest.importorskip("pymupdf")
    cover = read_form278e_cover(FIXTURE.read_bytes())
    assert cover.status == "readable"
    assert cover.reason is None
    assert cover.cover_page == 1
    assert cover.filer_last == "Harris"
    assert cover.filer_first == "Kamala"
    assert cover.filer_mi == "D."
    assert cover.filer_name == "Kamala D. Harris"
    assert cover.position_raw == "Vice President of the United States of America"
    assert cover.agency_raw == ""
    assert cover.report_type == "Annual"
    assert cover.report_year == 2023
    assert cover.report_period_raw == "2023"
    assert cover.appointment_or_termination_date_raw == "January 20, 2021"
    assert cover.oge_digital_sig_date == "2024-05-15"
    assert cover.form_revision is not None and "Nov. 2021" in cover.form_revision
    assert cover.cover_fields == (
        {"label_raw": "Last Name", "value_raw": "Harris"},
        {"label_raw": "First Name", "value_raw": "Kamala"},
        {"label_raw": "MI", "value_raw": "D."},
    )


def _build_synthetic_cover_pdf(
    *,
    report_type: str = "New Entrant",
    report_year: str = "",
    appt_date: str = "January 20, 2025",
    last: str = "Doe",
    first: str = "Jane",
    mi: str = "A.",
    position: str = "Secretary of Commerce",
    agency: str = "Department of Commerce",
    revision: str = "OGE Form 278e (Updated Nov. 2021) (Expires 11/30/24)",
    sig_block: str = "Digitally signed by REVIEWER\nDate: 2025.02.10 09:00:00 -05'00'",
) -> bytes:
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page(width=792, height=612)
    page.insert_text((36, 36), revision, fontsize=9)

    # Ruled Table 0: Report Type / Year / Appointment Date
    t0_rows = [
        ("Report Type:", report_type),
        ("Year (Annual Report only):", report_year),
        ("Date of Appointment/Termination:", appt_date),
    ]
    x0, x1, x2 = 36, 220, 380
    y = 50
    for label, value in t0_rows:
        page.draw_rect(pymupdf.Rect(x0, y, x1, y + 18))
        page.draw_rect(pymupdf.Rect(x1, y, x2, y + 18))
        page.insert_text((x0 + 4, y + 13), label, fontsize=8)
        if value:
            page.insert_text((x1 + 4, y + 13), value, fontsize=8)
        y += 18

    # Ruled Table 1: Last Name | First Name | MI | Position | Agency
    cols = [36, 150, 260, 310, 540, 750]
    headers = ("Last Name", "First Name", "MI", "Position", "Agency")
    values = (last, first, mi, position, agency)
    y = 140
    for idx, text in enumerate(headers):
        page.draw_rect(pymupdf.Rect(cols[idx], y, cols[idx + 1], y + 18))
        page.insert_text((cols[idx] + 4, y + 13), text, fontsize=8)
    y += 18
    for idx, text in enumerate(values):
        page.draw_rect(pymupdf.Rect(cols[idx], y, cols[idx + 1], y + 18))
        if text:
            page.insert_text((cols[idx] + 4, y + 13), text, fontsize=8)

    if sig_block:
        page.insert_text((36, 260), sig_block, fontsize=8)

    body = doc.tobytes()
    doc.close()
    return body


@pytest.mark.parametrize("report_type", ["New Entrant", "Nominee", "Termination", "Amendment"])
def test_cover_reader_handles_non_annual_report_types(report_type):
    body = _build_synthetic_cover_pdf(report_type=report_type, report_year="")
    cover = read_form278e_cover(body)
    assert cover.status == "readable"
    assert cover.report_type == report_type
    assert cover.report_year is None
    assert cover.report_period_raw == "January 20, 2025"
    assert cover.filer_name == "Jane A. Doe"
    assert cover.position_raw == "Secretary of Commerce"
    assert cover.agency_raw == "Department of Commerce"
    assert cover.oge_digital_sig_date == "2025-02-10"


def test_cover_reader_returns_unreadable_on_cid_corrupted_cover():
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    # Mirror Harris-2021 p1 CID-corrupted glyph burst alongside digital signature.
    garbled = "(;1T\x1eEDEH-.A1T\x1bCEHST\x18\x06T\x05\x04\x03\x02\x01\x0e\x0f\x10\x11\x12\x13\x14\x15"
    page.insert_text((50, 50), garbled, fontsize=9)
    page.insert_text((50, 120), "Digitally signed by EMORY ROUNDS\nDate: 2021.05.18 14:21:25 -04'00'", fontsize=9)
    body = doc.tobytes()
    doc.close()

    cover = read_form278e_cover(body)
    assert cover.status == "unreadable"
    assert cover.reason == "cid_corrupted_cover_text"
    assert cover.filer_name is None
    assert cover.oge_digital_sig_date == "2021-05-18"


def test_cover_reader_returns_unreadable_on_image_only_cover():
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page(width=792, height=612)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
    pix.clear_with(255)
    page.insert_image(pymupdf.Rect(10, 10, 780, 600), pixmap=pix)
    page.insert_text((50, 500), "Digitally signed by EMORY ROUNDS\nDate: 2021.05.17 15:20:44 -04'00'", fontsize=9)
    body = doc.tobytes()
    doc.close()

    cover = read_form278e_cover(body)
    assert cover.status == "unreadable"
    assert cover.reason == "image_only_or_missing_cover_text"
    assert cover.filer_name is None
    assert cover.oge_digital_sig_date == "2021-05-17"


def test_cover_reader_returns_partial_when_annual_year_missing():
    body = _build_synthetic_cover_pdf(report_type="Annual", report_year="")
    cover = read_form278e_cover(body)
    assert cover.status == "partial"
    assert cover.reason == "missing_annual_report_year"
    assert cover.filer_name == "Jane A. Doe"


def test_cover_reader_refuses_form_278t():
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "OGE Form 278-T Periodic Transaction Report", fontsize=10)
    body = doc.tobytes()
    doc.close()
    with pytest.raises(UnsupportedDisclosure, match="278-T"):
        read_form278e_cover(body)


# ---------------------------------------------------------------------------
# Slice 1: Layout Registry & Full Multi-Part Excel 278e Parser (`read_excel_278e`)
# ---------------------------------------------------------------------------


def test_layout_registry_keeps_integrity_profiles_unsupported():
    assert get_layout_profile("excel_278e").supported is True
    assert LAYOUT_PROFILES["integrity_278e"].supported is False
    assert LAYOUT_PROFILES["integrity_278t"].supported is False

    body = FIXTURE.read_bytes()
    for profile in ("integrity_278e", "integrity_278t", "unknown_profile"):
        with pytest.raises(UnsupportedDisclosure):
            read_excel_278e(body, filer_name="Kamala D. Harris", report_year=2023, layout_profile=profile)


def test_real_harris_2024_multipart_extracts_parts_2_5_6_7_and_endnotes():
    pytest.importorskip("pymupdf")
    result = read_excel_278e(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2023)

    assert result.source_sha256 == "sha256:e5e9308b0443d0a7f96348172f795e76b3f433f09c0b016446562fd33af70089"
    assert result.parser_revision == PARSER_REVISION
    assert result.layout_profile == "excel_278e"
    assert result.form_revision == "Updated Nov. 2021"
    assert result.cover.status == "readable"
    assert len(result.pages) == 10

    # Asset/income counts across Parts 2, 5, 6
    populated = result.populated_rows
    assert len(populated) == 60
    part2_rows = [row for row in populated if row["section_code"] == "part2"]
    part5_rows = [row for row in populated if row["section_code"] == "part5"]
    part6_rows = [row for row in populated if row["section_code"] == "part6"]
    assert len(part2_rows) == 17
    assert len(part5_rows) == 38
    assert len(part6_rows) == 5

    # Part 2 7-column split Income Amount coalescing (bands col 5 + exact royalties col 6)
    line5 = next(row for row in part2_rows if row["row_number_raw"] == "5")
    assert line5["income_type_raw"] == "royalties"
    assert line5["income_amount_raw"] == "$234.13"
    assert line5["income_exact_raw"] == "$234.13"
    assert len(json.loads(line5["raw_cells_json"])) == 7

    line9 = next(row for row in part2_rows if row["row_number_raw"] == "9")
    assert line9["income_type_raw"] == "royalties"
    assert line9["income_amount_raw"] == "$8,254"
    assert line9["income_exact_raw"] == "$8,254"

    line1_1 = next(row for row in part2_rows if row["row_number_raw"] == "1.1")
    assert line1_1["value_raw"] == "$15,001 - $50,000"
    assert line1_1["income_amount_raw"] == "None (or less than $201)"
    assert line1_1["income_exact_raw"] == ""

    # Part 2 in-table Endnote captured cleanly rather than crashing row validation
    assert len(result.endnotes) == 1
    assert result.endnotes[0]["section_code"] == "part2"
    assert result.endnotes[0]["page"] == 3
    assert result.endnotes[0]["text_raw"].startswith("Endnote for Lines 5 & 9:")
    page3 = next(page for page in result.pages if page["page"] == 3)
    assert len(page3["endnotes"]) == 1
    assert json.loads(page3["endnotes_json"])[0]["text_raw"] == result.endnotes[0]["text_raw"]

    # Part 5 spans pages 6 & 7 and keeps 2 unnumbered trailing blank slots on page 7
    part5_all = [row for row in result.rows if row["section_code"] == "part5"]
    assert len(part5_all) == 40
    assert sum(row["blank_slot"] for row in part5_all) == 2

    # Part 7 transactions across pages 9..14 with per-page 1..20 restarts and unique page-scoped keys
    populated_txns = result.populated_transactions
    assert len(populated_txns) == 103
    assert len(result.transactions) == 120  # 103 populated + 17 unnumbered blank slots on p14
    assert len(populated) + len(populated_txns) == 163

    txn_keys = [txn["row_key"] for txn in populated_txns]
    assert len(txn_keys) == len(set(txn_keys)) == 103
    p9_r1 = next(txn for txn in populated_txns if txn["page"] == 9 and txn["row_number_raw"] == "1.")
    p10_r1 = next(txn for txn in populated_txns if txn["page"] == 10 and txn["row_number_raw"] == "1.")
    assert p9_r1["row_key"] == "part7:p9:1"
    assert p10_r1["row_key"] == "part7:p10:1"
    assert p9_r1["description_raw"] != p10_r1["description_raw"]
    assert p9_r1["transaction_type_raw"] == "sale"
    assert p9_r1["transaction_date_raw"] == "02/23/2023"
    assert p9_r1["amount_raw"] == "$1,001 - $15,000"


def _make_july2020_with_continuations() -> bytes:
    """Mutate Harris-2024 in memory to Updated July 2020 and omit revision banners on continuation pages."""
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        for page_index in range(1, len(doc)):
            page = doc[page_index]
            boxes = page.search_for("OGE Form 278e (Updated Nov. 2021) (Expires 11/30/24)")
            if not boxes:
                continue
            for box in boxes:
                page.add_redact_annot(box, fill=None)
            page.apply_redactions(images=0, graphics=0)
            # Omit revision banner on continuation pages (p7 Part 5 cont; p10..p14 Part 7 cont)
            if page_index + 1 not in {7, 10, 11, 12, 13, 14}:
                page.insert_text(
                    (20, 22),
                    "OGE Form 278e (Updated July 2020) (Expires 12/31/21)",
                    fontsize=7,
                )
        return doc.tobytes(garbage=4, deflate=True)


def test_updated_july_2020_and_continuation_pages_without_revision_header():
    body = _make_july2020_with_continuations()
    result = read_excel_278e(body, filer_name="Kamala D. Harris", report_year=2023)
    assert result.form_revision == "Updated July 2020"
    assert len(result.populated_rows) == 60
    assert len(result.populated_transactions) == 103
    inherited = {page["page"]: page["revision_inherited"] for page in result.pages}
    assert inherited == {
        3: False,
        6: False,
        7: True,
        8: False,
        9: False,
        10: True,
        11: True,
        12: True,
        13: True,
        14: True,
    }


def test_first_section_page_missing_revision_header_refuses():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        page = doc[7]  # Part 6 (only page of Part 6)
        for box in page.search_for("OGE Form 278e (Updated Nov. 2021) (Expires 11/30/24)"):
            page.add_redact_annot(box)
        page.apply_redactions(images=0, graphics=0)
        changed = doc.tobytes(garbage=4, deflate=True)
    with pytest.raises(UnsupportedDisclosure, match="omits OGE Form 278e revision banner"):
        read_excel_278e(changed, filer_name="Kamala D. Harris", report_year=2023, sections=("part6",))


def test_unreviewed_form_revision_refuses():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        page = doc[7]
        boxes = page.search_for("OGE Form 278e (Updated Nov. 2021) (Expires 11/30/24)")
        assert len(boxes) == 1
        page.add_redact_annot(boxes[0], fill=None)
        page.apply_redactions(images=0, graphics=0)
        page.insert_text((20, 22), "OGE Form 278e (Updated Jan. 2015)", fontsize=7)
        changed = doc.tobytes(garbage=4, deflate=True)
    with pytest.raises(UnsupportedDisclosure, match="differs from supported excel_278e revisions"):
        read_excel_278e(changed, filer_name="Kamala D. Harris", report_year=2023, sections=("part6",))


def test_part2_both_band_and_exact_subcolumns_populated_refuses():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        page = doc[2]  # Part 2 p3
        # Line 5 has empty col 5 and "$234.13" in col 6; inject a band into col 5 at the same row y.
        royalty_box = page.search_for("$234.13")[0]
        band_box = page.search_for("None (or less than $201)")[0]
        page.insert_text((band_box.x0, royalty_box.y1 - 1), "$201 - $1,000", fontsize=8)
        changed = doc.tobytes(garbage=4, deflate=True)
    with pytest.raises(UnsupportedDisclosure, match="ambiguous split Part 2 Income Amount"):
        read_excel_278e(changed, filer_name="Kamala D. Harris", report_year=2023, sections=("part2",))


def test_same_page_duplicate_part7_row_label_refuses():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        page = doc[8]  # Part 7 p9
        boxes = page.search_for("2.")
        assert boxes
        box = boxes[0]
        page.add_redact_annot(box)
        page.apply_redactions(images=0, graphics=0)
        page.insert_text((box.x0, box.y1 - 2), "1.", fontsize=8)
        changed = doc.tobytes(garbage=4, deflate=True)
    with pytest.raises(UnsupportedDisclosure, match="duplicate Part 7 row labels on page 9"):
        read_excel_278e(changed, filer_name="Kamala D. Harris", report_year=2023, sections=("part7",))


def test_non_annual_report_type_supported_without_annual_year():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as doc:
        page = doc[0]
        annual_box = page.search_for("Annual")[0]
        year_box = page.search_for("2023")[0]
        page.add_redact_annot(annual_box)
        page.add_redact_annot(year_box)
        page.apply_redactions(images=0, graphics=0)
        page.insert_text((annual_box.x0, annual_box.y1 - 2), "New Entrant", fontsize=9)
        changed = doc.tobytes(garbage=4, deflate=True)

    cover = read_form278e_cover(changed)
    assert cover.status == "readable"
    assert cover.report_type == "New Entrant"
    assert cover.report_year is None

    result = read_excel_278e(changed, filer_name="Kamala D. Harris", sections=("part6",))
    assert len(result.populated_rows) == 5
    with pytest.raises(UnsupportedDisclosure, match="report type 'New Entrant'"):
        read_part6(changed, filer_name="Kamala D. Harris", report_year=2023)


def test_scanned_cover_refuses_without_override_and_succeeds_with_reviewed_override():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as src:
        scanned = pymupdf.open()
        cover_page = scanned.new_page(width=792, height=612)
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
        pix.clear_with(255)
        cover_page.insert_image(pymupdf.Rect(10, 10, 780, 600), pixmap=pix)
        scanned.insert_pdf(src, from_page=1, to_page=len(src) - 1)
        body = scanned.tobytes()
        scanned.close()

    assert read_form278e_cover(body).status == "unreadable"
    with pytest.raises(UnsupportedDisclosure, match="scanned_or_unreadable_text_layer_ocr_paused"):
        read_excel_278e(body, filer_name="Kamala D. Harris", report_year=2023)

    override = CoverMetadata(
        status="readable",
        reason=None,
        cover_page=1,
        filer_last="Harris",
        filer_first="Kamala",
        filer_mi="D.",
        filer_name="Kamala D. Harris",
        position_raw="Vice President of the United States of America",
        agency_raw="",
        report_type="Annual",
        report_year=2023,
        report_period_raw="2023",
        appointment_or_termination_date_raw="January 20, 2021",
        form_revision="OGE Form 278e (Updated Nov. 2021)",
        oge_digital_sig_date="2024-05-15",
        cover_fields=(
            {"label_raw": "Last Name", "value_raw": "Harris"},
            {"label_raw": "First Name", "value_raw": "Kamala"},
            {"label_raw": "MI", "value_raw": "D."},
        ),
    )
    result = read_excel_278e(body, filer_name="Kamala D. Harris", report_year=2023, cover_override=override)
    assert len(result.populated_rows) == 60
    assert len(result.populated_transactions) == 103
    identity = json.loads(result.pages[0]["filer_identity_json"])
    assert identity["cover"]["source"] == "override"

    # Strict identity check still holds under cover_override
    with pytest.raises(ExecutiveDisclosureError, match="filer identity differs"):
        read_excel_278e(body, filer_name="Wrong Official", report_year=2023, cover_override=override)


def test_cid_corrupted_interior_or_wholly_scanned_or_unrelated_pdf_refuses_zero_ocr():
    pymupdf = pytest.importorskip("pymupdf")

    # 1. Wholly scanned/image-only PDF
    doc = pymupdf.open()
    page = doc.new_page(width=792, height=612)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
    pix.clear_with(255)
    page.insert_image(pymupdf.Rect(10, 10, 780, 600), pixmap=pix)
    scanned_only = doc.tobytes()
    doc.close()
    with pytest.raises(UnsupportedDisclosure, match="scanned_or_unreadable_text_layer_ocr_paused"):
        read_excel_278e(scanned_only, filer_name="Kamala D. Harris", report_year=2023)

    # 2. Unrelated native PDF
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "Quarterly Budget Memorandum - Not a Financial Disclosure", fontsize=11)
    unrelated = doc.tobytes()
    doc.close()
    with pytest.raises(UnsupportedDisclosure, match="scanned_or_unreadable_text_layer_ocr_paused"):
        read_excel_278e(unrelated, filer_name="Kamala D. Harris", report_year=2023)

    # 3. CID-corrupted attached page refuses even if cover_override is passed (protects INVARIANT 6)
    with pymupdf.open(FIXTURE) as src:
        corrupted = pymupdf.open()
        bad_page = corrupted.new_page()
        bad_page.insert_text((50, 50), "\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0e\x0f\x10garbled", fontsize=9)
        corrupted.insert_pdf(src)
        corrupted_bytes = corrupted.tobytes()
        corrupted.close()

    override = read_form278e_cover(FIXTURE.read_bytes())
    with pytest.raises(UnsupportedDisclosure, match="CID-corrupted text layer on page 1"):
        read_excel_278e(corrupted_bytes, filer_name="Kamala D. Harris", report_year=2023, cover_override=override)


# ---------------------------------------------------------------------------
# Review regression tests (W1-W4 & NIT)
# ---------------------------------------------------------------------------


def test_read_part6_preserves_filing_wide_uniqueness_while_read_excel_278e_keys_by_page():
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(FIXTURE) as src:
        duplicated = pymupdf.open()
        duplicated.insert_pdf(src, from_page=0, to_page=7)  # p1..p8 (Part 6 on p8)
        duplicated.insert_pdf(src, from_page=7, to_page=7)  # duplicate Part 6 on p9
        body = duplicated.tobytes()
        duplicated.close()

    with pytest.raises(UnsupportedDisclosure, match="duplicate Part 6 row labels require review"):
        read_part6(body, filer_name="Kamala D. Harris", report_year=2023)

    result = read_excel_278e(body, filer_name="Kamala D. Harris", report_year=2023, sections=("part6",))
    assert len(result.pages) == 2
    assert [page["page"] for page in result.pages] == [8, 9]
    populated = result.populated_rows
    assert len(populated) == 10
    keys = [row["row_key"] for row in populated]
    assert len(keys) == len(set(keys)) == 10
    assert "part6:p8:1" in keys and "part6:p9:1" in keys


@pytest.mark.parametrize(
    "cover_page,status,expected_match",
    [
        (0, "readable", "cover_page must be an integer between 1"),
        (999, "readable", "cover_page must be an integer between 1"),
        (True, "readable", "cover_page must be an integer between 1"),
        (1, "unreadable", "status='readable'"),
        (1, "partial", "status='readable'"),
    ],
)
def test_cover_override_rejects_invalid_cover_page_and_non_readable_status(cover_page, status, expected_match):
    pytest.importorskip("pymupdf")
    bad_override = CoverMetadata(
        status=status,
        reason=None,
        cover_page=cover_page,
        filer_last="Harris",
        filer_first="Kamala",
        filer_mi="D.",
        filer_name="Kamala D. Harris",
        position_raw="Vice President of the United States of America",
        agency_raw="",
        report_type="Annual",
        report_year=2023,
        report_period_raw="2023",
        appointment_or_termination_date_raw="January 20, 2021",
        form_revision="OGE Form 278e (Updated Nov. 2021)",
        oge_digital_sig_date="2024-05-15",
        cover_fields=(),
    )
    with pytest.raises(ExecutiveDisclosureError, match=expected_match):
        read_excel_278e(
            FIXTURE.read_bytes(),
            filer_name="Kamala D. Harris",
            report_year=2023,
            cover_override=bad_override,
        )


@pytest.mark.parametrize(
    "validator,url",
    [
        (
            public_archive_url,
            "https://bidenwhitehouse.archives.gov/wp-content/uploads/2024/05/%252e%252e%252fsecret.pdf",
        ),
        (
            public_filing_url,
            "https://whitehouse.gov/wp-content/uploads/2025/05/%252e%252e%252fsecret.pdf",
        ),
        (
            oge_public_level12_url,
            "https://extapps2.oge.gov/201/Presiden.nsf/PAS+Index/0123456789abcdef0123456789abcdef/$FILE/%252e%252e%252fsecret.pdf",
        ),
        (
            oge_public_level12_url,
            "https://www.oge.gov/web/oge.nsf/0/0123456789abcdef0123456789abcdef/$FILE/%252e%252e%252fsecret.pdf",
        ),
    ],
)
def test_double_encoded_url_traversal_is_refused_on_route_a_and_route_b(validator, url):
    with pytest.raises(ExecutiveDisclosureError):
        validator(url)


def test_http_302_redirect_surfaces_status_code_and_pdf_challenge_does_not_double_wrap():
    redirect_html = b"<html><body>Moved to <a href='https://evil.example/login'>here</a></body></html>"
    with ExecutiveDisclosureAcquirer(
        accepted_terms=True,
        min_request_interval_seconds=0,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                302,
                stream=httpx.ByteStream(redirect_html),
                headers={"Content-Type": "text/html", "Location": "https://evil.example/login"},
            )
        ),
    ) as acquirer:
        with pytest.raises(ExecutiveDisclosureError, match="HTTP 302") as caught:
            acquirer.acquire_oge_level12_pdf(ROUTE_B_EXTAPPS_URL)
        assert "HTML document instead of a PDF" not in str(caught.value)
        captured = attached_capture(caught.value)
        assert captured is not None
        assert captured.status_code == 302
        assert captured.body == redirect_html

    captcha_body = b"<html><title>Just a moment...</title><script>g-recaptcha</script></html>"
    with ExecutiveDisclosureAcquirer(
        accepted_terms=True,
        min_request_interval_seconds=0,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                stream=httpx.ByteStream(captcha_body),
                headers={"Content-Type": "application/pdf"},
            )
        ),
    ) as acquirer:
        with pytest.raises(ExecutiveDisclosureError, match="CAPTCHA or bot-challenge") as caught:
            acquirer.acquire_oge_level12_pdf(ROUTE_B_EXTAPPS_URL)
        assert caught.value.__cause__ is None
        captured = attached_capture(caught.value)
        assert captured is not None
        assert captured.body == captcha_body


def test_cover_reader_handles_blank_middle_initial():
    body = _build_synthetic_cover_pdf(report_type="Annual", report_year="2024", last="Doe", first="Jane", mi="")
    cover = read_form278e_cover(body)
    assert cover.status == "readable"
    assert cover.filer_first == "Jane"
    assert cover.filer_mi == ""
    assert cover.filer_last == "Doe"
    assert cover.filer_name == "Jane Doe"


def test_require_all_sections_enforces_complete_presence():
    pymupdf = pytest.importorskip("pymupdf")
    full = read_excel_278e(
        FIXTURE.read_bytes(),
        filer_name="Kamala D. Harris",
        report_year=2023,
        require_all_sections=True,
    )
    assert len(full.pages) == 10

    with pymupdf.open(FIXTURE) as src:
        without_part6 = pymupdf.open()
        without_part6.insert_pdf(src, from_page=0, to_page=6)
        without_part6.insert_pdf(src, from_page=8, to_page=len(src) - 1)
        body = without_part6.tobytes()
        without_part6.close()

    with pytest.raises(UnsupportedDisclosure, match="required Form 278e sections absent: part6"):
        read_excel_278e(
            body,
            filer_name="Kamala D. Harris",
            report_year=2023,
            require_all_sections=True,
        )


def test_route_b_allows_login_substring_inside_pdf_filename_but_refuses_login_path_segments():
    surname_url = (
        "https://extapps2.oge.gov/201/Presiden.nsf/PAS+Index/"
        "0123456789abcdef0123456789abcdef/$FILE/Blogin-Jane-2024-278e.pdf"
    )
    assert oge_public_level12_url(surname_url) == surname_url

    signin_segment_url = "https://www.oge.gov/web/oge.nsf/signin/0123456789abcdef0123456789abcdef/$FILE/Report.pdf"
    with pytest.raises(ExecutiveDisclosureError, match="always refused"):
        oge_public_level12_url(signin_segment_url)
