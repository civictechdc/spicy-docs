"""House index discovery and native PTR source-risk checks against pinned originals."""

import hashlib
from pathlib import Path

import httpx
import pytest

from spicy_docs.reading import house_ptr
from spicy_docs.sources.house_disclosures import (
    DEFAULT_INDEX_YEARS,
    HouseDisclosureAcquirer,
    HouseDisclosureError,
    index_url,
    index_years,
    is_native_ptr_candidate,
    parse_index_tsv,
    parse_index_zip,
    parse_index_zips,
    report_url,
    select_ptr_rows,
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


def _index_zip(year: int, rows: list[bytes]) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{year}FD.txt", HEADER + b"".join(rows))
    return buf.getvalue()


def test_multi_year_index_years_and_parse_index_zips_cover_2008_through_2026():
    assert DEFAULT_INDEX_YEARS == tuple(range(2008, 2027))
    assert index_years() == DEFAULT_INDEX_YEARS
    assert index_years(start_year=2024, end_year=2026) == (2024, 2025, 2026)
    assert index_years([2008, 2025, 2026]) == (2008, 2025, 2026)

    for bad_kwargs in [
        {"years": []},
        {"years": [2025, 2025]},
        {"years": [2007]},
        {"start_year": 2026, "end_year": 2024},
    ]:
        with pytest.raises(HouseDisclosureError):
            index_years(**bad_kwargs)

    z2008 = _index_zip(2008, [b"\tSmith\tJane\t\tA\tCA01\t2008\t5/15/2008\t1000001\n"])
    z2025 = _index_zip(
        2025,
        [
            b"\tDoe\tJohn\t\tP\tNY01\t2025\t7/1/2025\t20030591\n",
            b"\tRoe\tPat\t\tB\tTX02\t2025\t7/2/2025\t10030592\n",
        ],
    )
    z2026 = _index_zip(2026, [b"\tLee\tKim\t\tP\tWA03\t2026\t1/15/2026\t20040001\n"])

    rows = parse_index_zips({2008: z2008, 2025: z2025, 2026: z2026})
    assert [(r.index_year, r.filing_type, r.doc_id) for r in rows] == [
        (2008, "A", "1000001"),
        (2025, "P", "20030591"),
        (2025, "B", "10030592"),
        (2026, "P", "20040001"),
    ]
    assert not is_native_ptr_candidate(rows[0])  # Form A scoped out
    assert not is_native_ptr_candidate(rows[2])  # Form B scoped out
    ptrs = select_ptr_rows(rows)
    assert [(r.index_year, r.doc_id) for r in ptrs] == [(2025, "20030591"), (2026, "20040001")]


def test_acquirer_supports_multi_year_index_and_ptr_budgets_and_refuses_forms_a_b():
    archives = {
        yr: _index_zip(
            yr,
            [
                f"\tFiler{yr}\tAlex\t\tP\tIL10\t{yr}\t7/1/{yr}\t{yr}001\n".encode(),
                f"\tAnnual{yr}\tSam\t\tA\tIL10\t{yr}\t5/15/{yr}\t{yr}002\n".encode(),
                f"\tNewFiler{yr}\tPat\t\tB\tIL10\t{yr}\t5/16/{yr}\t{yr}003\n".encode(),
            ],
        )
        for yr in range(2008, 2027)
    }
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        for yr, body in archives.items():
            if url == index_url(yr):
                return httpx.Response(200, headers={"content-type": "application/zip"}, stream=httpx.ByteStream(body))
        if url == report_url(2025, "20030591", ptr=True):
            return httpx.Response(
                200, headers={"content-type": "application/pdf"}, stream=httpx.ByteStream(original("20030591"))
            )
        if url == report_url(2025, "20030594", ptr=True):
            return httpx.Response(
                200, headers={"content-type": "application/pdf"}, stream=httpx.ByteStream(original("20030594"))
            )
        if url == report_url(2025, "20026590", ptr=True):
            return httpx.Response(
                200, headers={"content-type": "application/pdf"}, stream=httpx.ByteStream(original("20026590"))
            )
        return httpx.Response(404, stream=httpx.ByteStream(b"missing"))

    # Full 2008-2026 batch succeeds under single configurable budget (>2 pilot limit).
    with HouseDisclosureAcquirer(
        max_requests=25, min_request_interval_seconds=0, transport=httpx.MockTransport(handler)
    ) as acquirer:
        captures = acquirer.acquire_indexes(start_year=2008, end_year=2026)
        assert [c.year for c in captures] == list(range(2008, 2027))
        assert len(calls) == 19

        # Batch PTR acquisition >2 PDFs under lifted budget; blank ownership remains "" (never "Self").
        ptrs = acquirer.acquire_ptrs([(2025, "20030591"), (2025, "20030594"), (2025, "20026590")])
        assert [p.doc_id for p in ptrs] == ["20030591", "20030594", "20026590"]
        parsed_first = house_ptr.read_ptr_pdf(ptrs[0].capture.body, doc_id="20030591")
        assert parsed_first["transactions"][0]["owner_raw"] == ""

        # Forms A and B are explicitly refused before any HTTP request is made.
        annual_a = next(r for r in captures[0].rows if r.filing_type == "A")
        annual_b = next(r for r in captures[0].rows if r.filing_type == "B")
        before_calls = len(calls)
        with pytest.raises(HouseDisclosureError, match="outside native PTR scope"):
            acquirer.acquire_ptrs([annual_a])
        with pytest.raises(HouseDisclosureError, match="outside native PTR scope"):
            acquirer.acquire_ptrs([annual_b])
        assert len(calls) == before_calls

    # Tight max_requests budget still refuses cleanly when batch exceeds budget.
    with (
        HouseDisclosureAcquirer(
            max_requests=2, min_request_interval_seconds=0, transport=httpx.MockTransport(handler)
        ) as tight,
        pytest.raises(HouseDisclosureError, match="budget"),
    ):
        tight.acquire_indexes([2024, 2025, 2026])

    # Corrupt deflate payload inside ZIP raises HouseDisclosureError rather than raw zlib.error.
    corrupt_zip = bytearray(_index_zip(2025, [b"\tDoe\tJohn\t\tP\tNY01\t2025\t7/1/2025\t20030591\n"]))
    corrupt_zip[35] ^= 0xFF
    with pytest.raises(HouseDisclosureError, match="cannot be read"):
        parse_index_zip(bytes(corrupt_zip), year=2025)
