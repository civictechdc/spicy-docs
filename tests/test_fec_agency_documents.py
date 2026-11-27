"""Distinct retained Word and archived native agency representations use the existing release lifecycle."""

import contextlib
import hashlib
import io
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from zipfile import ZipFile

import pytest
from rulespec_artifacts import LocalMemberSource, Producer, canonical_json_bytes

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.agency_reports.flat_opc import FlatOpcError, parse_word_flat_opc
from spicy_docs.sources.fec import delimited
from spicy_docs.sources.fec.agency_document_profile import (
    FEC_AGENCY_DOCUMENT_PROFILE,
    agency_document_scope,
    iter_retained_agency_documents,
)
from spicy_docs.sources.fec.agency_profile import FEC_AGENCY_REPORT_PROFILE
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.test_fec_agency_profile import FIXTURES, FOIA_BODY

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


def _zip_members(members):
    out = io.BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in members:
            archive.writestr(name, data)
    return out.getvalue()


class _CountingStore:
    """Serve fixed original bytes and count opens and bytes read."""

    def __init__(self, raw):
        self.raw = raw
        self.opens = 0
        self.bytes_read = 0

    @contextlib.contextmanager
    def open(self, blob_ref):
        self.opens += 1
        store = self

        class _Stream(io.BytesIO):
            def read(self, size=-1):
                chunk = super().read(size)
                store.bytes_read += len(chunk)
                return chunk

        yield _Stream(self.raw)


def _parse_pages(stream, scope):
    return list(
        FEC_AGENCY_DOCUMENT_PROFILE.parse_file_stream(
            stream,
            query_scope=scope,
            request_key="fec-agency://page/0",
            evidence_ref=scope["capture"]["responseSha256"],
            byte_size=scope["capture"]["byteSize"],
            media_type="application/octet-stream",
        )
    )


def test_multi_member_agency_zip_uses_held_spool_once_with_identical_records(monkeypatch):
    """A multi-member agency ZIP is opened, inspected, and hashed once per verified session with byte-identical output."""
    foia_2010 = (FIXTURES / "foia-fec-2010.xml").read_bytes()
    foia_2025 = (FIXTURES / "foia-fec-2025.xml").read_bytes()
    raw = _zip_members([("other.xml", b"unselected-member"), ("fec-2010.xml", foia_2010), ("fec-2025.xml", foia_2025)])
    scope_2010 = _scope(raw, "foia-zip-member", member={"ordinal": 1, "name": "fec-2010.xml"})
    scope_2025 = _scope(raw, "foia-zip-member", member={"ordinal": 2, "name": "fec-2025.xml"})
    expected_2010 = _parse_pages(io.BytesIO(raw), scope_2010)
    expected_2025 = _parse_pages(io.BytesIO(raw), scope_2025)

    store = _CountingStore(raw)
    rechecks = []
    inspections = []
    full_zip_hashes = 0
    real_verify = delimited._verify_original
    real_inspect = delimited.inspect_archive_stream
    real_sha256 = hashlib.sha256

    class _CountingSha256:
        def __init__(self, data=b"", **kwargs):
            self._inner = real_sha256(data, **kwargs)
            self._size = len(data)

        def update(self, data):
            self._inner.update(data)
            self._size += len(data)

        def hexdigest(self):
            nonlocal full_zip_hashes
            if self._size == len(raw):
                full_zip_hashes += 1
            return self._inner.hexdigest()

        def digest(self):
            nonlocal full_zip_hashes
            if self._size == len(raw):
                full_zip_hashes += 1
            return self._inner.digest()

    monkeypatch.setattr(delimited, "_verify_original", lambda *a, **kw: rechecks.append(True) or real_verify(*a, **kw))
    monkeypatch.setattr(
        delimited, "inspect_archive_stream", lambda *a, **kw: inspections.append(True) or real_inspect(*a, **kw)
    )
    monkeypatch.setattr(hashlib, "sha256", _CountingSha256)

    with delimited.verified_archive_session():
        held = delimited.held_original(store, scope_2010["capture"]["responseSha256"], len(raw))
        got_2010 = _parse_pages(held, scope_2010)
        held_again = delimited.held_original(store, scope_2025["capture"]["responseSha256"], len(raw))
        assert held_again is held
        got_2025 = _parse_pages(held_again, scope_2025)
        got_2010_repeat = _parse_pages(
            delimited.held_original(store, scope_2010["capture"]["responseSha256"], len(raw)), scope_2010
        )
        assert not held.closed

    assert held.closed
    assert store.opens == 1
    assert store.bytes_read == len(raw)
    assert rechecks == []
    assert len(inspections) == 1
    assert full_zip_hashes == 1
    assert canonical_json_bytes(got_2010) == canonical_json_bytes(expected_2010)
    assert canonical_json_bytes(got_2025) == canonical_json_bytes(expected_2025)
    assert canonical_json_bytes(got_2010_repeat) == canonical_json_bytes(expected_2010)


def test_held_spool_replaces_and_closes_across_multiple_agency_zips(monkeypatch):
    """Switching to a second agency ZIP closes the prior spool, and exiting the session closes the last."""
    first = _zip_members([("fec-1.xml", FOIA_BODY)])
    second = _zip_members([("other.xml", b"extra"), ("fec-2.xml", FOIA_BODY)])
    scope_first = _scope(first, "foia-zip-member", member={"ordinal": 0, "name": "fec-1.xml"})
    scope_second = _scope(second, "foia-zip-member", member={"ordinal": 1, "name": "fec-2.xml"})
    store_first, store_second = _CountingStore(first), _CountingStore(second)
    rechecks = []
    real_verify = delimited._verify_original
    monkeypatch.setattr(delimited, "_verify_original", lambda *a, **kw: rechecks.append(True) or real_verify(*a, **kw))

    with delimited.verified_archive_session():
        spool_first = delimited.held_original(store_first, scope_first["capture"]["responseSha256"], len(first))
        assert _parse_pages(spool_first, scope_first)
        spool_second = delimited.held_original(store_second, scope_second["capture"]["responseSha256"], len(second))
        assert spool_first.closed and not spool_second.closed
        assert _parse_pages(spool_second, scope_second)
    assert spool_second.closed
    assert store_first.opens == 1 and store_second.opens == 1 and rechecks == []


def test_untrusted_stream_in_session_still_verifies_and_refuses_tamper(monkeypatch):
    """Holding one spool never grants trust to a separate stream or a mismatched capture pin."""
    raw = _zip_members([("other.xml", b"aaaa"), ("fec-2025.xml", FOIA_BODY)])
    same_size_tampered = _zip_members([("other.xml", b"bbbb"), ("fec-2025.xml", FOIA_BODY)])
    assert len(raw) == len(same_size_tampered)
    scope = _scope(raw, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    tampered_scope = _scope(same_size_tampered, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    rechecks = []
    real_verify = delimited._verify_original
    monkeypatch.setattr(delimited, "_verify_original", lambda *a, **kw: rechecks.append(True) or real_verify(*a, **kw))

    with delimited.verified_archive_session():
        held = delimited.held_original(_CountingStore(raw), scope["capture"]["responseSha256"], len(raw))
        # Untrusted BytesIO with identical bytes is still verified before and after.
        assert _parse_pages(io.BytesIO(raw), scope)
        assert len(rechecks) == 2
        # Same-length tampered ZIP claiming raw's digest refuses.
        with pytest.raises(ValueError, match="digest"):
            _parse_pages(io.BytesIO(same_size_tampered), scope)
        # Reusing raw's held spool under a different capture digest refuses.
        with pytest.raises(ValueError, match="digest"):
            _parse_pages(held, tampered_scope)


def test_outside_session_refuses_same_length_tampered_zip():
    """Outside a verified archive session, a same-length valid ZIP with different bytes still refuses."""
    raw = _zip_members([("other.xml", b"aaaa"), ("fec-2025.xml", FOIA_BODY)])
    same_size_tampered = _zip_members([("other.xml", b"bbbb"), ("fec-2025.xml", FOIA_BODY)])
    assert len(raw) == len(same_size_tampered)
    scope = _scope(raw, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    with pytest.raises(ValueError, match="digest"):
        _parse_pages(io.BytesIO(same_size_tampered), scope)


@pytest.mark.parametrize("in_session", [False, True])
def test_mid_read_mutation_of_untrusted_stream_refuses_before_yielding(monkeypatch, in_session):
    """Mutating an untrusted seekable stream during member extraction refuses before any page is yielded."""
    raw = _zip_members([("other.xml", b"aaaa"), ("fec-2025.xml", FOIA_BODY)])
    scope = _scope(raw, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    stream = io.BytesIO(raw)
    real_selected = delimited.selected_stream

    @contextlib.contextmanager
    def mutating_selected(*args, **kwargs):
        with real_selected(*args, **kwargs) as (member_stream, member, digest):
            # Flip the last byte after extraction opens so post-read verification must catch it.
            class _MutatingMember:
                def read(self, size=-1):
                    data = member_stream.read(size)
                    stream.seek(-1, 2)
                    stream.write(bytes([raw[-1] ^ 1]))
                    return data

            yield _MutatingMember(), member, digest

    monkeypatch.setattr(delimited, "selected_stream", mutating_selected)
    ctx = delimited.verified_archive_session() if in_session else contextlib.nullcontext()
    yielded = []
    with ctx, pytest.raises(ValueError, match="digest"):
        yielded.extend(
            FEC_AGENCY_DOCUMENT_PROFILE.parse_file_stream(
                stream,
                query_scope=scope,
                request_key="fec-agency://page/0",
                evidence_ref=scope["capture"]["responseSha256"],
                byte_size=scope["capture"]["byteSize"],
                media_type="application/octet-stream",
            )
        )
    assert yielded == []


def test_held_spool_refuses_corrupt_unselected_member_crc():
    """Holding a verified spool still enforces whole-archive CRC checks over unselected members."""
    raw = _zip_members([("other.xml", b"unselected-body"), ("fec-2025.xml", FOIA_BODY)])
    corrupt = raw.replace(b"unselected-body", b"tampered---body", 1)
    assert corrupt != raw and len(corrupt) == len(raw)
    scope = _scope(corrupt, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    with delimited.verified_archive_session():
        held = delimited.held_original(_CountingStore(corrupt), scope["capture"]["responseSha256"], len(corrupt))
        with pytest.raises(ValueError, match="CRC"):
            _parse_pages(held, scope)


@pytest.mark.parametrize("in_session", [False, True])
def test_nonseekable_agency_zip_stream_parses_and_refuses_damage(in_session):
    """Non-seekable ZIP streams spool boundedly, match seekable output, and refuse length or digest changes."""

    class _Nonseekable(io.BytesIO):
        def seekable(self):
            return False

        def seek(self, *args):
            raise io.UnsupportedOperation()

        def read(self, size=-1):
            return super().read(min(size, 17) if size >= 0 else 17)

    raw = _zip_members([("other.xml", b"aaaa"), ("fec-2025.xml", FOIA_BODY)])
    same_size_tampered = _zip_members([("other.xml", b"bbbb"), ("fec-2025.xml", FOIA_BODY)])
    scope = _scope(raw, "foia-zip-member", member={"ordinal": 1, "name": "fec-2025.xml"})
    expected = _parse_pages(io.BytesIO(raw), scope)
    ctx = delimited.verified_archive_session() if in_session else contextlib.nullcontext()
    with ctx:
        assert canonical_json_bytes(_parse_pages(_Nonseekable(raw), scope)) == canonical_json_bytes(expected)
        for bad in (raw[:-1], raw + b"x", same_size_tampered):
            with pytest.raises(ValueError):
                _parse_pages(_Nonseekable(bad), scope)


def test_word_flat_opc_refuses_tampered_bytes_and_reuses_held_spool():
    """Word Flat OPC refuses modified bytes before parsing and matches output through a held spool."""
    scope = _scope(WORD, "word-flat-opc")
    expected = _parse_pages(io.BytesIO(WORD), scope)
    same_size_tampered = WORD.replace(b"literal 01", b"literal 02")
    assert len(same_size_tampered) == len(WORD)
    for bad in (WORD[:-1], WORD + b" ", same_size_tampered):
        with pytest.raises(ValueError, match="bytes differ"):
            _parse_pages(io.BytesIO(bad), scope)
    store = _CountingStore(WORD)
    with delimited.verified_archive_session():
        held = delimited.held_original(store, scope["capture"]["responseSha256"], len(WORD))
        assert canonical_json_bytes(_parse_pages(held, scope)) == canonical_json_bytes(expected)
        with pytest.raises(ValueError, match="bytes differ"):
            _parse_pages(io.BytesIO(same_size_tampered), scope)
    assert store.opens == 1
