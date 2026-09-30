"""Distinct retained Word and archived native agency representations use the existing release lifecycle."""

import hashlib
import io
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from zipfile import ZipFile

import pytest
from rulespec_artifacts import LocalMemberSource, Producer

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.agency_reports.flat_opc import FlatOpcError, parse_word_flat_opc
from spicy_docs.sources.fec.agency_document_profile import (
    FEC_AGENCY_DOCUMENT_PROFILE,
    agency_document_scope,
    iter_retained_agency_documents,
)
from spicy_docs.sources.fec.agency_profile import FEC_AGENCY_REPORT_PROFILE
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.test_fec_agency_profile import FOIA_BODY

WORD = b"""<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage" xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><pkg:part pkg:name="/word/document.xml" pkg:contentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"><pkg:xmlData><w:document><w:body><w:p><w:r><w:t xml:space="preserve">  literal 01 </w:t><w:tab/><w:delText>deleted</w:delText><w:instrText> DATE </w:instrText></w:r></w:p></w:body></w:document></pkg:xmlData></pkg:part></pkg:package>"""
IMPLEMENTATION = "git+https://example.com/fixture@" + "a" * 40


def _scope(raw, format, **kwargs):
    return agency_document_scope(
        {
            "requestUrl": "https://www.foia.gov/2025-FOIASetFull.zip"
            if format == "foia-zip-member"
            else "https://www.fec.gov/report.xml",
            "observedAt": "2026-09-30T00:00:00Z",
            "responseSha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "byteSize": len(raw),
            "representation": "zip" if format == "foia-zip-member" else "opaque",
        },
        format=format,
        **kwargs,
    )


def _zip():
    out = io.BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr("other.xml", b"not the selected report")
        archive.writestr("fec-2025.xml", FOIA_BODY)
    return out.getvalue()


def test_word_preserves_every_xml_element_and_distinct_text_role():
    parsed = parse_word_flat_opc(WORD)
    nodes = list(ET.fromstring(WORD).iter())
    assert len(parsed["elements"]) == len(nodes)
    for node, record in zip(nodes, parsed["elements"], strict=True):
        assert (node.tag, node.attrib, node.text, node.tail) == (
            record["tag"],
            record["attributes"],
            record["text"],
            record["tail"],
        )
    assert [body["text"] for body in parsed["bodies"]] == ["  literal 01 ", None, "deleted", " DATE "]
    assert len(parsed["parts"]) == 1
    assert parsed["metadata"]["representation"] == "word-flat-opc"
    assert "fiscal_year" not in parsed["metadata"]


@pytest.mark.parametrize("damage", ["root", "name", "duplicate", "main", "entity", "elements", "bytes"])
def test_word_refuses_incomplete_or_unbounded_package(damage):
    raw, kwargs = WORD, {}
    if damage == "root":
        raw = FOIA_BODY
    elif damage == "name":
        raw = WORD.replace(b'pkg:name="/word/document.xml"', b'pkg:name=""')
    elif damage == "duplicate":
        raw = WORD.replace(
            b"</pkg:package>", WORD[WORD.index(b"<pkg:part ") : WORD.index(b"</pkg:package>")] + b"</pkg:package>"
        )
    elif damage == "main":
        raw = WORD.replace(b"wordprocessingml.document.main+xml", b"unknown+xml")
    elif damage == "entity":
        raw = b'<!DOCTYPE package [<!ENTITY x "bad">]>' + WORD
    elif damage == "elements":
        kwargs["max_elements"] = 2
    elif damage == "bytes":
        kwargs["max_bytes"] = 2
    with pytest.raises(FlatOpcError):
        parse_word_flat_opc(raw, **kwargs)


@pytest.mark.parametrize("format", ["word-flat-opc", "foia-zip-member"])
def test_distinct_document_release_replays_exact_original_and_all_records(tmp_path, format):
    raw = WORD if format == "word-flat-opc" else _zip()
    scope = _scope(
        raw,
        format,
        member={"ordinal": 1, "name": "fec-2025.xml"} if format == "foia-zip-member" else None,
        max_records_per_page=2,
    )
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
        FEC_AGENCY_DOCUMENT_PROFILE, blob_store=store, clock=lambda: datetime(2026, 9, 30, tzinfo=UTC)
    ).publish(
        iter_retained_agency_documents(scope, blob_source=store),
        build=SourceNativeReleaseBuild(query_scope=scope, producer=producer, started_at="2026-09-30T00:00:00Z"),
        destination=tmp_path / "release",
    )
    reader = SourceNativeReleaseReader(
        LocalMemberSource(release.root),
        blob_source=store,
        profile=FEC_AGENCY_DOCUMENT_PROFILE,
        expected_pin=release.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION}),
    )
    rows = list(reader.iter_records())
    assert [r["record"]["ordinal"] for r in rows] == list(range(len(rows)))
    assert b"".join(reader.iter_evidence(scope["capture"]["responseSha256"])) == raw
    assert rows[0]["schemaName"] == "fec-agency-document-record"
    if format == "foia-zip-member":
        report = rows[0]["record"]["record"]
        assert report["archive"] == {"sha256": scope["capture"]["responseSha256"], "member": scope["member"]}
        assert report["report"]["source"]["sha256"] == "sha256:" + hashlib.sha256(FOIA_BODY).hexdigest()
    else:
        assert len([r for r in rows if r["record"]["record"]["kind"] == "word-element"]) == len(
            list(ET.fromstring(WORD).iter())
        )


def test_old_native_profile_schema_is_unchanged():
    assert (
        FEC_AGENCY_REPORT_PROFILE.source_schema_digest()
        == "sha256:ce8ab20d96e1d4a99a3e012a5497159c568ada69842da239a2b987c3eb7df4d2"
    )


@pytest.mark.parametrize("damage", ["member", "bytes", "url", "representation"])
def test_archive_selection_refuses_wrong_identity_before_delivery(damage):
    raw = _zip()
    scope = _scope(raw, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    if damage == "member":
        scope["member"]["name"] = "wrong.xml"
    elif damage == "bytes":
        raw = raw[:-1]
    elif damage == "url":
        scope["capture"]["resolvedUrl"] = "https://unapproved.example/report.zip"
    elif damage == "representation":
        scope["capture"]["representation"] = "opaque"
    with pytest.raises(ValueError):
        list(
            FEC_AGENCY_DOCUMENT_PROFILE.parse_file_stream(
                io.BytesIO(raw),
                query_scope=scope,
                request_key="fec-agency://page/0",
                evidence_ref=scope["capture"]["responseSha256"],
                byte_size=scope["capture"]["byteSize"],
                media_type="application/octet-stream",
            )
        )
