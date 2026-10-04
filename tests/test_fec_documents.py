"""Retained originals expose usable bodies without promising whole-query or visual completeness."""

import hashlib
import io
import json
from datetime import UTC, datetime
from importlib.metadata import version

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from rulespec_artifacts import LocalMemberSource, Producer

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.fec.document_profile import FEC_DOCUMENT_PROFILE, document_scope, iter_retained_documents
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore

IMPLEMENTATION = "git+https://example.com/fixture@" + "a" * 40


def _pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 20 700 Td (Exact 001 source text) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.add_blank_page(width=612, height=792)
    sink = io.BytesIO()
    writer.write(sink)
    return sink.getvalue()


def _scope(raw, format="pdf", **kwargs):
    return document_scope(
        {
            "requestUrl": "https://www.fec.gov/a.pdf"
            if format == "pdf"
            else "https://api.open.fec.gov/v1/filings/?page=1&per_page=1",
            "observedAt": "2026-09-30T00:00:00Z",
            "responseSha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "byteSize": len(raw),
            "representation": "opaque",
        },
        format=format,
        backend_version=version("pypdf") if format == "pdf" else None,
        api_mode="page" if format == "api-json" else None,
        **kwargs,
    )


def _parse(raw, scope):
    assert FEC_DOCUMENT_PROFILE.parse_file_stream is not None
    return [
        row["record"]
        for page in FEC_DOCUMENT_PROFILE.parse_file_stream(
            io.BytesIO(raw),
            query_scope=scope,
            request_key="fec-rows://page/0",
            evidence_ref=scope["capture"]["responseSha256"],
            byte_size=scope["capture"]["byteSize"],
            media_type="application/octet-stream",
        )
        for row in page["results"]
    ]


def test_pdf_body_release_preserves_text_empty_page_and_original(tmp_path):
    raw = _pdf()
    scope = _scope(raw, max_records_per_page=1)
    store = LocalSourceNativeBlobStore(tmp_path / "blobs")
    store.put_blob(scope["capture"]["responseSha256"], len(raw), [raw])
    producer = Producer(
        product="spicy-docs",
        implementation_id=IMPLEMENTATION,
        verifier_id="urn:spicy-regs:source-native-release-verifier",
        verifier_version="2.0",
        verifier_implementation_id=IMPLEMENTATION,
    )
    release = SourceNativeReleasePublisher(
        FEC_DOCUMENT_PROFILE, blob_store=store, clock=lambda: datetime(2026, 9, 30, tzinfo=UTC)
    ).publish(
        iter_retained_documents(scope, blob_source=store),
        build=SourceNativeReleaseBuild(query_scope=scope, producer=producer, started_at="2026-09-30T00:00:00Z"),
        destination=tmp_path / "release",
    )
    reader = SourceNativeReleaseReader(
        LocalMemberSource(release.root),
        blob_source=store,
        profile=FEC_DOCUMENT_PROFILE,
        expected_pin=release.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION}),
    )
    records = [row["record"]["record"] for row in reader.iter_records()]
    assert records[0]["page_count"] == 2
    assert [r["embedded_bodies"][0]["text"] for r in records[1:]] == ["Exact 001 source text", ""]
    assert [r["embedded_bodies"][0]["native_empty"] for r in records[1:]] == [False, True]
    assert all(r["embedded_bodies"][0]["visual_completeness"] == "unqualified" for r in records[1:])
    assert b"".join(reader.iter_evidence(scope["capture"]["responseSha256"])) == raw


def test_partial_api_response_keeps_literal_metadata_bodies_and_pagination():
    raw = b'{"results":[{"id":1,"body":"  literal body ","amount":1.2300,"pdf_url":"/a.pdf"}],"pagination":{"page":1,"pages":4,"count":4,"per_page":1}}'
    rows = _parse(raw, _scope(raw, "api-json"))
    fields = {row["field"]: row["value"] for row in rows if row["kind"] == "api-response-field"}
    assert "results" not in fields
    assert fields["pagination"]["pages"] == 4
    assert rows[-1]["metadata"] == {"id": 1, "amount": "1.2300", "pdf_url": "/a.pdf"}
    assert rows[-1]["embedded_bodies"][0]["text"] == "  literal body "
    assert rows[-1]["assets"][0]["url"] == "https://www.fec.gov/a.pdf"
    assert all(r["query_completeness"] == "not-asserted" for r in rows)


@pytest.mark.parametrize("damage", ["hash", "truncation", "backend", "non-pdf"])
def test_original_failure_never_becomes_empty_text(damage):
    raw = _pdf()
    scope = _scope(raw)
    if damage == "hash":
        raw = raw.replace(b"Exact", b"Other")
    elif damage == "truncation":
        raw = raw[:100]
        scope = _scope(raw)
    elif damage == "backend":
        scope["backend_version"] = "0.0.not-installed"
    else:
        raw = b"not a PDF"
        scope = _scope(raw)
    with pytest.raises((ValueError, RuntimeError)):
        _parse(raw, scope)


def test_page_refusal_remains_distinct_and_later_pages_survive(monkeypatch):
    from spicy_docs.extraction.pypdf import PdfPageError, PypdfDocument

    original = PypdfDocument.read_page

    def fail_first(self, page):
        if page == 1:
            raise PdfPageError(page, "source page could not be decoded")
        return original(self, page)

    monkeypatch.setattr(PypdfDocument, "read_page", fail_first)
    rows = _parse(_pdf(), _scope(_pdf()))
    assert rows[1]["embedded_bodies"][0]["status"] == "native-extraction-refused"
    assert "native_empty" not in rows[1]["embedded_bodies"][0]
    assert rows[2]["embedded_bodies"][0]["native_empty"] is True


def test_api_error_and_invalid_scope_refuse():
    raw = json.dumps({"error": "source refusal"}).encode()
    with pytest.raises(ValueError):
        _parse(raw, _scope(raw, "api-json"))
    with pytest.raises(ValueError):
        document_scope(_scope(_pdf())["capture"], format="pdf", backend_version="")


def test_api_raw_reference_keeps_unknown_fields_without_pagination_claim():
    raw = b'{"reference":["001",null,{},[]],"amount":1.2300}'
    scope = _scope(raw, "api-json")
    scope["api_mode"] = "raw"
    rows = _parse(raw, scope)
    assert [r["value"] for r in rows] == [["001", None, {}, []], "1.2300"]
    assert all(r["kind"] == "api-response-field" for r in rows)


def test_api_shape_refusal_keeps_every_field_without_claiming_complete_rows():
    raw = (
        b'{"results":[{"link_id":20260930000000000001,"amount":1.2300}],"pagination":{"page":1},"unknown":[null,"001"]}'
    )
    rows = _parse(raw, _scope(raw, "api-json"))
    fields = {row["field"]: row["value"] for row in rows if row["kind"] == "api-response-field"}
    assert fields == {
        "results": [{"link_id": "20260930000000000001", "amount": "1.2300"}],
        "pagination": {"page": 1},
        "unknown": [None, "001"],
    }
    refusals = [row for row in rows if row["kind"] == "api-response-shape-refusal"]
    assert len(refusals) == 1 and "page controls" in refusals[0]["reason"]
    assert not any(row["kind"] == "api-record-observation" for row in rows)
    assert all(row["query_completeness"] == "not-asserted" for row in rows)
