"""Source fidelity, exact selected-list admission and ordinary signed-redirect transport."""

import hashlib
import io
import json
from datetime import UTC, datetime
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.ofac import (
    EXPORT_BASE,
    NAMESPACE,
    OfacError,
    acquire_snapshot,
    ofac_scope,
    snapshot_records,
    validate_download_url,
)
from spicy_docs.sources.ofac_profile import OFAC_PROFILE, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.download import BoundedAcquirer, HttpRefusal
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER


def _entity(identifier="001", extra=""):
    return (
        f'<entity id="{identifier}"><generalInfo><identityId>009</identityId></generalInfo>'
        '<names><name id="1"> Alias </name><name id="2">Alias</name></names>'
        '<addresses><address id="3"><translations><translation/></translations></address></addresses>'
        '<identityDocuments><identityDocument id="4"><documentNumber>0001</documentNumber></identityDocument>'
        '<identityDocument id="5"><documentNumber/></identityDocument></identityDocuments>'
        '<relationships><relationship id="6"><relatedEntity entityId="002">Literal name</relatedEntity>'
        '<type refId="7">owned by</type></relationship></relationships>'
        f"{extra}</entity>"
    )


def _xml(entities=None, *, selected="consolidated", extra="", filters=""):
    ref, label = ("91512", "Consolidated List") if selected == "consolidated" else ("1550", "SDN List")
    return (
        f'<sanctionsData xmlns="{NAMESPACE}" xmlns:q="urn:q"><publicationInfo>'
        "<dataAsOf>2026-10-15T00:00:00</dataAsOf><filters><sanctionsLists>"
        f'<sanctionsList refId="{ref}">{label}</sanctionsList></sanctionsLists>{filters}</filters></publicationInfo>'
        '<referenceValues><referenceValue refId="7"><type>Relationship</type><value>owned by</value>'
        '</referenceValue></referenceValues><featureTypes><featureType id="12">Literal</featureType></featureTypes>'
        f'<entities marker="kept">{_entity() if entities is None else entities}</entities>{extra}</sanctionsData>'
    ).encode()


def _zip(xml, selected="consolidated", member=None):
    target = io.BytesIO()
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(member or ("CONS" if selected == "consolidated" else "SDN") + "_ENHANCED.XML", xml)
    return target.getvalue()


def _scope(raw, selected="consolidated"):
    return ofac_scope(
        {
            "request_url": EXPORT_BASE + ("CONS" if selected == "consolidated" else "SDN") + "_ENHANCED.ZIP",
            "response_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "observed_at": "2026-10-20T18:00:00Z",
            "byte_size": len(raw),
        },
        selected,
    )


def _publish(tmp, raw, selected="consolidated"):
    scope = _scope(raw, selected)
    blobs = LocalSourceNativeBlobStore(tmp / "blobs")
    blobs.put_blob(scope["capture"]["response_sha256"], len(raw), (raw,))
    published = SourceNativeReleasePublisher(
        OFAC_PROFILE, blob_store=blobs, clock=lambda: datetime(2026, 10, 20, 19, tzinfo=UTC)
    ).publish(
        iter_retained_pages(scope, blob_source=blobs),
        build=SourceNativeReleaseBuild(query_scope=scope, producer=PRODUCER, started_at="2026-10-20T18:00:00Z"),
        destination=tmp / "release",
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        blob_source=blobs,
        profile=OFAC_PROFILE,
        expected_pin=published.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


def _children(element, name):
    return [item for item in element["content"] if isinstance(item, dict) and item["name"] == f"{{{NAMESPACE}}}{name}"]


def test_full_release_preserves_order_unknowns_dictionaries_sparse_fields_and_namespace_context(tmp_path, monkeypatch):
    from spicy_docs.sources import ofac_profile

    monkeypatch.setattr(ofac_profile, "MAX_PAGE_RECORDS", 1)
    raw = _zip(
        _xml(
            _entity(extra='<future xmlns:q="urn:local" q:type="q:literal"> before <q:unknown/> after &amp; </future>')
            + _entity("002"),
            extra="<unknownRoot><empty/></unknownRoot>",
        )
    )
    direct = list(snapshot_records(io.BytesIO(raw), scope=_scope(raw)))
    reader = _publish(tmp_path, raw)
    rows = [wrapped["record"] for wrapped in reader.iter_records()]
    assert rows == direct
    assert [r["kind"] for r in rows] == [
        "root",
        "metadata",
        "metadata",
        "metadata",
        "container",
        "entity",
        "entity",
        "metadata",
    ]
    assert rows[0]["element"]["namespace_declarations"] == [["", NAMESPACE], ["q", "urn:q"]]
    entity = rows[5]
    assert (entity["entity_id"], entity["identity_id"]) == ("001", "009")
    names = _children(_children(entity["element"], "names")[0], "name")
    assert [item["content"] for item in names] == [[" Alias "], ["Alias"]]
    future = _children(entity["element"], "future")[0]
    assert future["namespace_declarations"] == [["q", "urn:local"]]
    assert future["attributes"] == [["{urn:local}type", "q:literal"]]
    assert future["content"][0] == " before " and future["content"][-1] == " after & "
    assert future["content"][1]["name"] == "{urn:local}unknown"
    assert entity["source_locator"]["source_xpath"] == "/*[1]/*[4]/*[1]"
    assert rows[4]["element"]["attributes"] == [["marker", "kept"]]
    assert rows[4]["element"]["content"] == []
    assert b"".join(reader.iter_evidence(_scope(raw)["capture"]["response_sha256"])) == raw
    assert reader.collection_outcome["acquisitionEvidenceCount"] == 1
    assert len(list(reader.iter_record_evidence())) == len(rows)


@pytest.mark.parametrize(
    "xml",
    [
        _xml()[:-15],
        _xml().replace(NAMESPACE.encode(), b"urn:wrong"),
        b'<!DOCTYPE sanctionsData [<!ENTITY x "bad">]>' + _xml(),
        _xml(selected="sdn"),
        _xml(filters="<sanctionsPrograms/>"),
        _xml().replace(b"<referenceValues>", b"<other>").replace(b"</referenceValues>", b"</other>"),
        _xml().replace(b"<identityId>009</identityId>", b"<identityId/>"),
        _xml(extra="<entities/>"),
        _xml() + b"trailing",
    ],
)
def test_wrong_scope_missing_identity_and_late_malformed_refuse_atomically(tmp_path, xml):
    with pytest.raises(ValueError):
        _publish(tmp_path, _zip(xml))
    assert not (tmp_path / "release").exists()


def test_empty_list_and_different_list_capture_remain_distinct(tmp_path):
    a = _publish(tmp_path / "a", _zip(_xml("")))
    b = _publish(tmp_path / "b", _zip(_xml("", selected="sdn"), "sdn"), "sdn")
    rows_a, rows_b = [x["record"] for x in a.iter_records()], [x["record"] for x in b.iter_records()]
    assert all(row["kind"] != "entity" for row in rows_a + rows_b)
    assert rows_a[0]["id"] != rows_b[0]["id"]
    assert {row["selected_list"] for row in rows_a} == {"consolidated"}
    assert {row["selected_list"] for row in rows_b} == {"sdn"}


def test_original_member_binding_and_record_bounds(tmp_path, monkeypatch):
    from spicy_docs.sources import ofac

    raw = _zip(_xml(), member="wrong.xml")
    with pytest.raises(OfacError, match="missing"):
        list(snapshot_records(io.BytesIO(raw), scope=_scope(raw)))
    raw = _zip(_xml())
    with pytest.raises(OfacError, match="original differs"):
        list(
            OFAC_PROFILE.parse_file_stream(
                io.BytesIO(raw),
                query_scope=_scope(raw),
                request_key="ofac://snapshot/page/0",
                evidence_ref="sha256:" + "f" * 64,
                byte_size=len(raw),
                media_type="application/zip",
            )
        )
    monkeypatch.setattr(ofac, "MAX_RECORD_TEXT", 40)
    with pytest.raises(OfacError, match="bound"):
        _publish(tmp_path, raw)
    assert not (tmp_path / "release").exists()


def test_normal_signed_redirect_is_validated_and_secret_not_retained(tmp_path):
    raw = _zip(_xml())
    url = EXPORT_BASE + "CONS_ENHANCED.ZIP"
    signed = (
        "https://wc2h-sls-prod-public-published.s3.us-gov-west-1.amazonaws.com/Published/a/CONS_ENHANCED.ZIP"
        "?X-Amz-Signature=secret-signature&X-Amz-Credential=secret-credential"
    )
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return (
            httpx.Response(302, headers={"location": signed})
            if len(calls) == 1
            else httpx.Response(200, headers={"content-type": "application/zip"}, content=raw)
        )

    with BoundedAcquirer(
        validate_url=lambda value: validate_download_url(value, selected_list="consolidated"),
        min_interval=0,
        max_requests=2,
        transport=httpx.MockTransport(handle),
    ) as client:
        result = acquire_snapshot(client, "consolidated", store=tmp_path)
    assert calls == [url, signed]
    assert result["sha256"] == _scope(raw)["capture"]["response_sha256"]
    assert "secret" not in json.dumps(result) and "?" not in result["response"]["resolved_url"]
    for invalid in (signed.replace("CONS_", "SDN_"), signed.replace(".amazonaws.com", ".example.com")):
        with pytest.raises(OfacError):
            validate_download_url(invalid, selected_list="consolidated")


@pytest.mark.parametrize("status", [401, 403])
def test_credentials_refuse_without_fallback_or_original(tmp_path, status):
    with (
        BoundedAcquirer(
            validate_url=lambda value: validate_download_url(value, selected_list="sdn"),
            min_interval=0,
            transport=httpx.MockTransport(lambda _: httpx.Response(status)),
        ) as client,
        pytest.raises(HttpRefusal),
    ):
        acquire_snapshot(client, "sdn", store=tmp_path)
    assert not any(path.is_file() for path in tmp_path.rglob("*"))
