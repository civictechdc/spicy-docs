"""Tests for shared Reader contracts, TAR bounds/truncation, and PDF/XML visual-review audits."""

from __future__ import annotations

import gzip
import io
import tarfile
from types import SimpleNamespace

import pytest

from spicy_docs.reading.bounded_audit import inspect_pdf_bytes, inspect_xml_bytes
from spicy_docs.reading.tar_archive import (
    TarArchiveError,
    TarTruncatedError,
    inspect_tar_archive,
    read_tar_member,
)
from spicy_docs.sources.base import (
    AcquisitionReader,
    LocatorSpan,
    Reader,
    ReaderCursor,
    ReaderMetadata,
    SourceVersionIdentity,
)


def _tar_bytes(files: dict[str, bytes], *, gzipped: bool = False, extra_members=None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, payload in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(payload)
            info.mtime = 1700000000
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(payload))
        if extra_members:
            for info, payload in extra_members:
                tf.addfile(info, payload)
    raw = buf.getvalue()
    if not gzipped:
        return raw
    gz_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=gz_buf, mode="wb", mtime=0) as gz:
        gz.write(raw)
    return gz_buf.getvalue()


def _minimal_pdf(body_text: str = "Hello PDF") -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({body_text}) Tj ET".encode("latin-1")
    parts = [
        b"%PDF-1.4\n",
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
    ]
    offsets: list[int] = []
    blob = bytearray(parts[0])
    for obj in parts[1:]:
        offsets.append(len(blob))
        blob.extend(obj)
    xref_pos = len(blob)
    blob.extend(f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        blob.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    blob.extend(f"trailer << /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(blob)


def test_locator_span_enforces_byte_vs_text_vs_xpath_separation() -> None:
    raw = LocatorSpan(locator_kind="raw_bytes", uri="mem://doc.bin", byte_offset=10, byte_length=25)
    assert raw.to_dict()["byte_offset"] == 10
    txt = LocatorSpan(locator_kind="decoded_text", uri="mem://doc.txt", char_offset=0, char_length=12, encoding="utf-8")
    assert txt.to_dict()["char_length"] == 12
    xp = LocatorSpan(locator_kind="xml_xpath", uri="mem://doc.xml", source_xpath="/*[1]/*[2]")
    assert xp.to_dict()["source_xpath"] == "/*[1]/*[2]"
    pdf = LocatorSpan(locator_kind="pdf_page", uri="mem://doc.pdf", page_number=1, bbox=(0.0, 0.0, 1.0, 1.0))
    assert pdf.to_dict()["page_number"] == 1

    with pytest.raises(ValueError, match="char_offset"):
        LocatorSpan(locator_kind="raw_bytes", byte_offset=0, char_offset=5)
    with pytest.raises(ValueError, match="byte_offset"):
        LocatorSpan(locator_kind="decoded_text", byte_offset=0, char_offset=5)
    with pytest.raises(ValueError, match="raw byte offsets"):
        LocatorSpan(locator_kind="xml_xpath", source_xpath="/*[1]", byte_offset=12)
    with pytest.raises(ValueError, match="page_number"):
        LocatorSpan(locator_kind="pdf_page", page_number=0)


def test_reader_default_metadata_cursor_and_version_identity() -> None:
    class DemoReader(Reader):
        source_id = "demo-source"
        parser_version = "2"
        acquisition_mode = "paged_api"

        def __init__(self) -> None:
            super().__init__()
            self.request_scope = {"agency": "EPA"}
            self._cursor_state = ReaderCursor(cursor_kind="cursor", token="cur-2", etag='"v2"')
            self._version_identity = SourceVersionIdentity(
                source_id="demo-source", etag='"v2"', version_id="2026-11-01"
            )
            self.last_keys.append("item-1")
            self.failed_keys.append("item-2")

        def iter_records(self):
            yield {"id": "item-1"}

    reader = DemoReader()
    assert isinstance(reader, AcquisitionReader)
    meta = reader.reader_metadata()
    assert isinstance(meta, ReaderMetadata)
    assert meta.source_id == "demo-source"
    assert meta.cursor is not None and meta.cursor.token == "cur-2"
    assert meta.version_identity.etag == '"v2"'
    assert meta.findings and meta.findings[0].code == "READER-FAILED-KEYS"
    v_same = SourceVersionIdentity(source_id="demo-source", etag='"v2"')
    v_diff = SourceVersionIdentity(source_id="demo-source", etag='"v3"')
    assert meta.version_identity.matches(v_same) is True
    assert meta.version_identity.matches(v_diff) is False


def test_tar_archive_selective_inspection_safety_and_truncation() -> None:
    payload = _tar_bytes({"data/one.xml": b"<doc>1</doc>", "data/two.xml": b"<doc>2</doc>"}, gzipped=True)
    inspected = inspect_tar_archive(
        payload,
        max_bytes=1024 * 1024,
        max_entries=16,
        max_entry_bytes=1024 * 1024,
        max_total_bytes=1024 * 1024,
        keep=lambda name: name.endswith("one.xml"),
        collect_payloads=True,
    )
    assert inspected["compression"] == "gzip"
    assert inspected["skipped_count"] == 1
    assert inspected["payloads"] == {"data/one.xml": b"<doc>1</doc>"}
    assert read_tar_member(payload, "data/two.xml", max_bytes=1024 * 1024) == b"<doc>2</doc>"

    with pytest.raises(TarTruncatedError):
        inspect_tar_archive(payload[:-64], max_bytes=1024 * 1024)

    sym = tarfile.TarInfo("evil_link")
    sym.type = tarfile.SYMTYPE
    sym.linkname = "/etc/passwd"
    bad_sym = _tar_bytes({}, extra_members=[(sym, io.BytesIO(b""))])
    with pytest.raises(TarArchiveError, match="unsupported non-file entry"):
        inspect_tar_archive(bad_sym, max_bytes=1024 * 1024)

    traversal = tarfile.TarInfo("../escape.txt")
    traversal.size = 3
    bad_path = _tar_bytes({}, extra_members=[(traversal, io.BytesIO(b"abc"))])
    with pytest.raises(TarArchiveError, match="parent-traversal"):
        inspect_tar_archive(bad_path, max_bytes=1024 * 1024)


def test_bounded_xml_and_pdf_audits_preserve_identity_limits_and_truncation() -> None:
    xml_bytes = b"<root><section id='1'>Alpha text</section></root>"
    xml_insp, xml_audit = inspect_xml_bytes(
        xml_bytes,
        uri="mem://bill.xml",
        max_bytes=4096,
        max_elements=100,
        reviewed_at="2026-11-14T10:00:00Z",
    )
    assert xml_insp.outcome == "retained"
    assert xml_insp.element_count == 2
    assert xml_insp.sample_xpaths == ("/*[1]", "/*[1]/*[1]")
    assert xml_audit.rendition == "xml"
    assert xml_audit.locator.locator_kind == "xml_xpath"  # type: ignore[union-attr]
    assert xml_audit.text_sha256 is not None

    trunc_xml, _ = inspect_xml_bytes(b"<root><section>cut off", uri="mem://cut.xml", max_bytes=4096)
    assert trunc_xml.outcome == "incomplete"
    assert any(f.code == "XML-TRUNCATED" for f in trunc_xml.findings)

    pdf = _minimal_pdf("Section 1")
    fake_issue = SimpleNamespace(code="LOW-CONTRAST", message="Faint scan border on page 1")

    class FakeExtractor:
        def extract(self, source: bytes, *, media_type: str, pages=None):
            assert media_type == "application/pdf"
            return [
                SimpleNamespace(
                    metadata={"page": 1},
                    text="Section 1",
                    content=SimpleNamespace(observations=[SimpleNamespace(issues=[fake_issue])]),
                )
            ]

    pdf_insp, pdf_audit = inspect_pdf_bytes(
        pdf,
        uri="mem://doc.pdf",
        max_bytes=1024 * 1024,
        extractor=FakeExtractor(),
        max_pages=4,
        reviewed_at="2026-11-14T10:00:00Z",
    )
    assert pdf_insp.outcome == "retained"
    assert pdf_insp.pages_reviewed == (1,)
    assert pdf_audit.locator.locator_kind == "pdf_page"  # type: ignore[union-attr]
    assert any(f.code == "LOW-CONTRAST" for f in pdf_audit.findings)

    trunc_pdf, trunc_audit = inspect_pdf_bytes(pdf[:-12], uri="mem://cut.pdf", max_bytes=1024 * 1024)
    assert trunc_pdf.outcome == "incomplete"
    assert any(f.code == "PDF-TRUNCATED" for f in trunc_audit.findings)
