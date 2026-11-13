"""FARA source evidence, exact replay, changed success shape and duplicate preservation."""

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.source_native import (
    SourceNativeReleaseBuild,
    SourceNativeReleasePublisher,
    SourceNativeReleaseReader,
    verify_source_native_release,
)
from spicy_docs.sources.fara import HEADERS, FaraError, document_url, export_url, fara_scope, read_export
from spicy_docs.sources.fara_profile import FARA_PROFILE, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER


def original(rows, kind="Registrants", headers=None):
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(headers or HEADERS[kind])
    writer.writerows(rows)
    body = io.BytesIO()
    with ZipFile(body, "w") as archive:
        archive.writestr(f"FARA_All_{kind}.csv", text.getvalue().encode("cp1252"))
    return body.getvalue()


def scope_for(body, kind="Registrants", numbers=("0012",)):
    return fara_scope(
        {
            "request_url": export_url(kind, "csv"),
            "response_sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
            "byte_size": len(body),
            "observed_at": "2026-11-13T10:00:00Z",
        },
        kind,
        numbers,
    )


def publish(tmp_path, body, scope):
    blobs = LocalSourceNativeBlobStore(tmp_path / "blobs")
    blobs.put_blob(scope["capture"]["response_sha256"], len(body), (body,))
    result = SourceNativeReleasePublisher(
        FARA_PROFILE, blob_store=blobs, clock=lambda: datetime(2026, 11, 13, 11, tzinfo=UTC)
    ).publish(
        iter_retained_pages(scope, blob_source=blobs),
        destination=tmp_path / "release",
        build=SourceNativeReleaseBuild(query_scope=scope, producer=PRODUCER, started_at="2026-11-13T10:30:00Z"),
    )
    verify_source_native_release(
        result.artifact, LocalMemberSource(result.root), profile=FARA_PROFILE, blob_source=blobs
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(result.root),
        blob_source=blobs,
        profile=FARA_PROFILE,
        expected_pin=result.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


def test_literals_duplicates_empty_and_offline_replay(tmp_path):
    row = ["0012", "01/01/2010", "", " Agent’s\nname ", "", "", "", "", "", ""]
    body = original([row, ["99", *row[1:]], row])
    scope = scope_for(body)
    direct = read_export(body, scope=scope)
    assert (direct["scanned"], direct["selected"], direct["omitted"]) == (3, 2, 1)
    assert [r["ordinal"] for r in direct["rows"]] == [0, 2]
    assert direct["rows"][0]["fields"]["Name"] == " Agent’s\nname "
    assert direct["rows"][0]["source_locator"]["line_start"] == 2
    assert direct["rows"][0]["source_locator"]["line_end"] == 3
    reader = publish(tmp_path, body, scope)
    records = list(reader.iter_records())
    assert [r["record"] for r in records] == direct["rows"]
    assert len({r["sourceRecordId"] for r in records}) == 2
    assert b"".join(reader.iter_evidence(scope["capture"]["response_sha256"])) == body


def test_observed_empty_is_an_admitted_selected_cohort(tmp_path):
    body = original([])
    reader = publish(tmp_path, body, scope_for(body))
    assert list(reader.iter_records()) == []
    assert reader.collection_outcome["publishedRecordCount"] == 0


@pytest.mark.parametrize("body", [original([["0012"]]), original([], headers=["changed"]), b"<html>challenge</html>"])
def test_changed_or_refused_success_shape_never_publishes(tmp_path, body):
    with pytest.raises(ValueError):
        publish(tmp_path, body, scope_for(body))
    assert not (tmp_path / "release").exists()


def test_digest_and_production_document_identity():
    body = original([])
    with pytest.raises(FaraError, match="digest"):
        read_export(body + b"x", scope=scope_for(body))
    for url in (
        "https://efileqa.fara.gov/docs/12-A.pdf",
        "https://efile.fara.gov/docs/13-A.pdf",
        "https://efile.fara.gov/docs/12-A.pdf?token=secret",
    ):
        with pytest.raises(FaraError):
            document_url(url, "12")


def xml_original(xml):
    body = io.BytesIO()
    with ZipFile(body, "w") as archive:
        archive.writestr("FARA_All_Registrants.xml", xml)
    raw = body.getvalue()
    scope = scope_for(raw)
    scope["capture"]["request_url"] = export_url("Registrants")
    return raw, scope


def test_publisher_ansi_xml_absent_empty_unknown_fields_and_replay(tmp_path):
    xml = (
        '<?xml version="1.0"?>\n<REGISTRANTS><ROW><Registration_Number>0012</Registration_Number>'
        "<Name> Agent’s name </Name><Business_Name/><Future_Field>kept</Future_Field>"
        "</ROW></REGISTRANTS>"
    ).encode("cp1252")
    body, scope = xml_original(xml)
    result = read_export(body, scope=scope)
    row = result["rows"][0]
    assert row["fields"]["Business Name"] == ""
    assert row["fields"]["Termination Date"] is None
    assert row["native_fields"]["Future_Field"] == "kept"
    assert row["fields"]["Name"] == " Agent’s name "
    assert row["source_locator"]["source_xpath"] == "/*[1]/*[1]"
    assert [r["record"] for r in publish(tmp_path, body, scope).iter_records()] == [row]


@pytest.mark.parametrize(
    "xml",
    [
        b'<?xml version="1.0"?><CHALLENGE/>',
        b'<?xml version="1.0"?><!DOCTYPE REGISTRANTS [<!ENTITY x "bad">]><REGISTRANTS/>',
        (
            b'<?xml version="1.0"?><REGISTRANTS><ROW><Registration_Number>0012</Registration_Number>'
            b"<Name>A</Name><Name>B</Name></ROW></REGISTRANTS>"
        ),
        b'<?xml version="1.0"?><REGISTRANTS><ROW>',
    ],
)
def test_xml_change_or_ambiguous_shape_never_publishes(tmp_path, xml):
    body, scope = xml_original(xml)
    with pytest.raises(ValueError):
        publish(tmp_path, body, scope)
    assert not (tmp_path / "release").exists()


def test_exact_retained_production_excerpt_shapes(tmp_path):
    from spicy_docs.sources.fara import XML_ROOTS

    fixture = json.loads((Path(__file__).parent / "fixtures/fara/production-excerpts.json").read_text())
    for index, item in enumerate(fixture["records"]):
        kind = item["kind"]
        xml = (
            f'<?xml version="1.0"?><{XML_ROOTS[kind]}>' + item["original_xml_fragment"] + f"</{XML_ROOTS[kind]}>"
        ).encode("cp1252")
        body = io.BytesIO()
        with ZipFile(body, "w") as archive:
            archive.writestr(f"FARA_All_{kind}.xml", xml)
        raw = body.getvalue()
        scope = scope_for(raw, kind, [item["registration_number"]])
        scope["capture"]["request_url"] = export_url(kind)
        reader = publish(tmp_path / str(index), raw, scope)
        rows = list(reader.iter_records())
        assert len(rows) == 1 and rows[0]["record"]["fields"]["Registration Number"] == item["registration_number"]
