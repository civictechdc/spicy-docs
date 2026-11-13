"""House index discovery and native PTR source-risk checks against pinned originals."""

import hashlib
from pathlib import Path

import httpx
import pytest

from spicy_docs.reading import house_ptr
from spicy_docs.sources.house_disclosures import (
    HouseDisclosureAcquirer,
    HouseDisclosureError,
    index_url,
    parse_index_tsv,
    parse_index_zip,
    report_url,
)
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures" / "house_disclosures"
HEADER = b"Prefix\tLast\tFirst\tSuffix\tFilingType\tStateDst\tYear\tFilingDate\tDocID\n"


def original(doc):
    return (FIXTURES / (doc + ".pdf")).read_bytes()


def changed_header_name(replacement):
    """Planted mutation of the real original; never a publisher-source fixture."""
    import pymupdf

    with pymupdf.open(stream=original("20030591"), filetype="pdf") as document:
        page = document[0]
        span = next(
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
            if span["text"] == "Hon. Bradley S. Schneider"
        )
        page.add_redact_annot(span["bbox"])
        page.apply_redactions()
        if replacement is not None:
            page.insert_text(span["origin"], replacement, fontname="tiro", fontsize=span["size"])
        return document.tobytes()


@pytest.mark.parametrize(
    "doc,name,district",
    [
        ("20030591", "Hon. Bradley S. Schneider", "IL10"),
        ("20030594", "Hon. Bradley S. Schneider", "IL10"),
        ("20030924", "Hon. Marjorie Taylor Greene", "GA14"),
        ("20026590", "Hon. Nancy Pelosi", "CA11"),
    ],
)
def test_original_native_header_and_signature_names_are_qualified(doc, name, district):
    result = house_ptr.read_ptr_pdf(original(doc), doc_id=doc)
    assert result["status"] == "native_layout"
    assert result["filer_name_raw"] == result["signature_name_raw"] == name
    assert result["state_district_raw"] == district


@pytest.mark.parametrize("replacement", [None, "Status:"])
def test_missing_native_name_never_consumes_the_next_field(replacement):
    result = house_ptr.read_ptr_pdf(changed_header_name(replacement), doc_id="20030591")
    assert result["status"] == "refused" and not result["transactions"]
    assert "native_filer_name_missing_or_ambiguous" in result["reason"]
    assert result["filer_name_raw"] is None
    assert result["signature_name_raw"] == "Hon. Bradley S. Schneider"
    assert "Status:" in result["pages"][0]["native_text"]


def test_native_header_signature_contradiction_preserves_the_wrong_source_name():
    result = house_ptr.read_ptr_pdf(changed_header_name("Hon. Other Person"), doc_id="20030591")
    assert result["status"] == "refused" and not result["transactions"]
    assert result["reason"] == "native_header_signature_name_mismatch"
    assert result["filer_name_raw"] == "Hon. Other Person"
    assert result["signature_name_raw"] == "Hon. Bradley S. Schneider"
    # Rewriting text-stream order at the actual native coordinates still reads
    # the supported original format; newline-based consumption cannot do this.
    same = house_ptr.read_ptr_pdf(changed_header_name("Hon. Bradley S. Schneider"), doc_id="20030591")
    assert same["status"] == "native_layout" and len(same["transactions"]) == 1


def test_duplicate_native_name_label_is_not_resolved_by_picking_one():
    import pymupdf

    with pymupdf.open(stream=original("20030591"), filetype="pdf") as document:
        document[0].insert_text((21.75, 243), "Name: Hon. Other Person", fontname="tiro", fontsize=9.75)
        body = document.tobytes()
    result = house_ptr.read_ptr_pdf(body, doc_id="20030591")
    assert result["filer_name_raw"] is None
    assert result["status"] == "refused" and not result["transactions"]
    assert "native_filer_name_missing_or_ambiguous" in result["reason"]


def test_index_retains_every_category_literal_cells_and_physical_locators():
    rows = parse_index_zip((FIXTURES / "2025FD.zip").read_bytes(), year=2025)
    assert len(rows) == 2935  # This exact immutable retained snapshot, not a live coverage claim.
    assert {row.filing_type for row in rows} == set("ACDEGHOPTWX B".replace(" ", ""))
    assert sum(row.filing_type == "P" for row in rows) == 515
    original = next(row for row in rows if row.doc_id == "20030591")
    assert original.last == "Schneider" and original.filing_date_raw == "7/1/2025"
    assert original.url == report_url(2025, "20030591", ptr=True)
    assert dict(original.raw_cells)["DocID"] == "20030591"
    annual = next(row for row in rows if row.doc_id == "10077643")
    assert annual.filing_type == "O" and "/financial-pdfs/" in annual.url
    assert original.source_line > 1


def test_index_empty_success_is_distinct_from_malformed_or_inconsistent_rows():
    assert parse_index_tsv(HEADER, year=2025) == ()
    for bad in [
        b"",
        HEADER.replace(b"DocID", b"Other"),
        HEADER + b"short\trow\n",
        HEADER + b"\tDoe\tJ\t\tP\tNY01\t2024\t1/1/2025\t2001\n",
        HEADER + b"\tDoe\tJ\t\tP\tNY01\t2025\t1/1/2025\t../file\n",
    ]:
        with pytest.raises(HouseDisclosureError):
            parse_index_tsv(bad, year=2025)
    row = b"\tDoe\tJ\t\tP\tNY01\t2025\t1/1/2025\t2001\n"
    duplicate = parse_index_tsv(HEADER + row + row, year=2025)
    assert [item.source_line for item in duplicate] == [2, 3]
    assert duplicate[0].doc_id == duplicate[1].doc_id


def test_blank_owner_and_original_amended_dates_and_native_ids_survive():
    before = house_ptr.read_ptr_pdf(original("20030591"), doc_id="20030591")
    after = house_ptr.read_ptr_pdf(original("20030594"), doc_id="20030594")
    assert before["status"] == after["status"] == "native_layout"
    first, second = before["transactions"][0], after["transactions"][0]
    assert first["owner_raw"] == second["owner_raw"] == ""
    assert first["transaction_date_raw"] == "06/09/2024"
    assert second["transaction_date_raw"] == "06/09/2025"
    assert first["native_transaction_id"] == ""
    assert second["native_transaction_id"] == "2000140313"
    assert first["filing_status_raw"] == "New" and second["filing_status_raw"] == "Amended"
    assert first["amount_raw"] == second["amount_raw"] == "$1,001 - $15,000"
    assert before["source_sha256"] == "sha256:" + hashlib.sha256(original("20030591")).hexdigest()
    assert before["model"] is None and before["backend_version"]


def test_native_reader_keeps_cross_page_description_and_ranged_amounts():
    result = house_ptr.read_ptr_pdf(original("20026590"), doc_id="20026590")
    assert result["status"] == "native_layout" and len(result["transactions"]) == 9
    row = result["transactions"][5]
    assert row["page_number"] == 1 and row["page_end"] == 2
    assert "strike price of $80" in row["details_raw"]
    assert [fragment["page_number"] for fragment in row["fragments"]] == [1, 2]
    assert row["amount_raw"] == "$250,001 -\n$500,000"
    assert all(row["owner_raw"] == "SP" for row in result["transactions"])


def test_scan_and_wrong_identity_refuse_without_becoming_empty_transactions():
    scan = house_ptr.read_ptr_pdf(original("8220747"), doc_id="8220747")
    assert scan["status"] == "refused" and "image_page:1" in scan["reason"]
    assert scan["page_count"] == 2 and len(scan["pages"]) == 2 and scan["transactions"] == []
    wrong = house_ptr.read_ptr_pdf(original("20030591"), doc_id="20030594")
    assert wrong["status"] == "refused" and "filing_id_mismatch" in wrong["reason"]
    bounded = house_ptr.read_ptr_pdf(original("20026590"), doc_id="20026590", max_pages=1)
    assert bounded["reason"] == "page_budget_exceeded" and not bounded["transactions"]


def test_unread_transaction_cell_cannot_silently_remove_a_row(monkeypatch):
    read = house_ptr.display_words

    def missing_date(page):
        return [word for word in read(page) if word["text"] != "06/09/2024"]

    monkeypatch.setattr(house_ptr, "display_words", missing_date)
    result = house_ptr.read_ptr_pdf(original("20030591"), doc_id="20030591")
    assert result["status"] == "refused" and not result["transactions"]


def test_acquisition_uses_direct_exact_get_and_refuses_error_shape_and_status():
    calls = []

    def response(request):
        calls.append((request.method, str(request.url)))
        return httpx.Response(
            200,
            stream=httpx.ByteStream((FIXTURES / "2025FD.zip").read_bytes()),
            headers={"content-type": "application/zip"},
        )

    with HouseDisclosureAcquirer(transport=httpx.MockTransport(response)) as acquirer:
        rows, capture = acquirer.acquire_index(year=2025)
    assert len(rows) == 2935 and capture.sha256.startswith("sha256:")
    assert calls == [("GET", index_url(2025))]
    for status, content, media in [
        (200, b"<html>challenge</html>", "text/html"),
        (404, b"missing", "application/pdf"),
        (403, b"denied", "text/html"),
        (200, b"%PDF-1.7 incomplete", "application/pdf"),
    ]:
        with (
            HouseDisclosureAcquirer(
                transport=httpx.MockTransport(
                    lambda request, status=status, content=content, media=media: httpx.Response(
                        status, stream=httpx.ByteStream(content), headers={"content-type": media}
                    )
                )
            ) as acquirer,
            pytest.raises((ValueError, CredentialRefusedError)),
        ):
            acquirer.acquire_ptr(year=2025, doc_id="20030591")
