"""Real public Form 278e replay, lawful route controls and explicit interpretation refusals."""

from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.executive_disclosures import (
    DisclosureUnavailable,
    ExecutiveDisclosureAcquirer,
    ExecutiveDisclosureError,
    UnsupportedDisclosure,
    public_filing_url,
    read_part6,
)
from spicy_docs.transport.captured import attached_capture

FIXTURE = Path(__file__).parent / "fixtures/executive_disclosures/harris-2024.pdf"
URL = "https://bidenwhitehouse.archives.gov/wp-content/uploads/2024/05/Harris-Kamala-D.-2024-Annual-278.pdf"


def test_real_public_report_keeps_ranges_blank_slots_and_native_period():
    pytest.importorskip("pymupdf")
    result = read_part6(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2023)
    assert result.source_sha256 == "sha256:e5e9308b0443d0a7f96348172f795e76b3f433f09c0b016446562fd33af70089"
    assert len(result.pages) == 1 and result.pages[0]["page"] == 8
    assert len(result.rows) == 20 and sum(row["blank_slot"] for row in result.rows) == 15
    row = result.rows[0]
    assert row["value_raw"] == "$50,001 - $100,000" and row["income_amount_raw"] == "$201 - $1,000"
    assert row["description_raw"] == "(Self) U.S. bank #1 (cash)"
    trust = result.rows[3]
    assert trust["row_number_raw"] == "4." and not trust["blank_slot"]
    assert trust["value_raw"] == "" and trust["income_amount_raw"] == "" and trust["eif_raw"] == "No"
    assert "Kamala D. Harris" in result.pages[0]["page_text"]


@pytest.mark.parametrize("section", ["Part 2", "278-T", "Part 7: Transactions"])
def test_unsupported_sections_never_return_empty_facts(section):
    with pytest.raises(UnsupportedDisclosure, match="only Form 278e Part 6"):
        read_part6(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2023, section=section)


def test_filename_year_cannot_replace_native_reporting_year():
    pytest.importorskip("pymupdf")
    with pytest.raises(ExecutiveDisclosureError, match="native report year differs"):
        read_part6(FIXTURE.read_bytes(), filer_name="Kamala D. Harris", report_year=2024)


def test_wrong_person_is_refused():
    pytest.importorskip("pymupdf")
    with pytest.raises(ExecutiveDisclosureError, match="filer identity"):
        read_part6(FIXTURE.read_bytes(), filer_name="Another Official", report_year=2023)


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
        assert attached_capture(caught.value).status_code == 410
        assert attached_capture(caught.value).body == b"gone"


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
