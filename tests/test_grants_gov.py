"""Literal snapshot records, bounded source release replay and refusal before publication."""

import hashlib
import io
from dataclasses import replace
from datetime import UTC, datetime
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.reading.xml import iter_xml_stream
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.grants_gov import (
    EXPORT_BASE,
    NAMESPACE,
    GrantsGovError,
    acquire_snapshot,
    grants_scope,
    snapshot_records,
)
from spicy_docs.sources.grants_gov_profile import GRANTS_GOV_PROFILE, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

MEMBER = "GrantsDBExtract20261020v2.xml"


def _record(identifier="001", *, forecast=False, extra=""):
    kind = "Forecast" if forecast else "Synopsis"
    return (
        f"<Opportunity{kind}Detail_1_0><OpportunityID>{identifier}</OpportunityID>"
        f"<LastUpdatedDate>10192026</LastUpdatedDate>{extra}</Opportunity{kind}Detail_1_0>"
    )


def _xml(records):
    return f'<Grants xmlns="{NAMESPACE}">{records}</Grants>'.encode()


def _zip(xml):
    target = io.BytesIO()
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(MEMBER, xml)
    return target.getvalue()


def _scope(raw):
    return grants_scope(
        {
            "request_url": EXPORT_BASE + MEMBER.replace(".xml", ".zip"),
            "response_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "observed_at": "2026-10-20T10:00:00Z",
            "byte_size": len(raw),
        },
        "2026-10-20",
    )


def _publish(tmp, raw, *, profile=GRANTS_GOV_PROFILE):
    scope = _scope(raw)
    blobs = LocalSourceNativeBlobStore(tmp / "blobs")
    blobs.put_blob(scope["capture"]["response_sha256"], len(raw), (raw,))
    published = SourceNativeReleasePublisher(
        profile, blob_store=blobs, clock=lambda: datetime(2026, 10, 20, 12, tzinfo=UTC)
    ).publish(
        iter_retained_pages(scope, blob_source=blobs),
        build=SourceNativeReleaseBuild(query_scope=scope, producer=PRODUCER, started_at="2026-10-20T11:00:00Z"),
        destination=tmp / "release",
    )
    reader = SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        blob_source=blobs,
        profile=profile,
        expected_pin=published.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )
    return reader


def test_exact_literal_fields_repeats_missing_empty_and_source_release(tmp_path, monkeypatch):
    from spicy_docs.sources import grants_gov_profile

    monkeypatch.setattr(grants_gov_profile, "MAX_PAGE_RECORDS", 1)
    extra = (
        "<Version>Synopsis 7</Version><EligibleApplicants>00</EligibleApplicants>"
        "<EligibleApplicants>25</EligibleApplicants><CFDANumbers>01.001</CFDANumbers>"
        "<CloseDateExplanation> Rolling; see notice </CloseDateExplanation>"
        "<AwardCeiling>none</AwardCeiling><Description>&amp;lt;b&amp;gt;A &amp; B</Description>"
        '<FutureField key="literal">  unknown  </FutureField><Empty/>'
    )
    raw = _zip(_xml(_record(extra=extra) + _record("002", forecast=True, extra="<Version/>")))
    direct = list(snapshot_records(io.BytesIO(raw), scope=_scope(raw)))
    reader = _publish(tmp_path, raw)
    rows = sorted((item["record"] for item in reader.iter_records()), key=lambda row: row["ordinal"])
    assert rows == direct
    assert [row["notice_type"] for row in rows] == ["synopsis", "forecast"]
    assert [row["opportunity_id"] for row in rows] == ["001", "002"]
    assert [row["version"] for row in rows] == ["Synopsis 7", ""]
    fields = rows[0]["fields"]
    assert [(f["tag"].split("}")[-1], f["text"]) for f in fields][2:] == [
        ("Version", "Synopsis 7"),
        ("EligibleApplicants", "00"),
        ("EligibleApplicants", "25"),
        ("CFDANumbers", "01.001"),
        ("CloseDateExplanation", " Rolling; see notice "),
        ("AwardCeiling", "none"),
        ("Description", "&lt;b&gt;A & B"),
        ("FutureField", "  unknown  "),
        ("Empty", ""),
    ]
    assert fields[-2]["attributes"] == {"key": "literal"}
    assert fields[-1]["source_xpath"] == "/*[1]/*[1]/*[11]"
    assert rows[1]["source_locator"]["source_xpath"] == "/*[1]/*[2]"
    assert (
        rows[0]["source_locator"]["member_sha256"]
        == "sha256:"
        + hashlib.sha256(_xml(_record(extra=extra) + _record("002", forecast=True, extra="<Version/>"))).hexdigest()
    )
    assert b"".join(reader.iter_evidence(_scope(raw)["capture"]["response_sha256"])) == raw
    assert reader.collection_outcome["acquisitionEvidenceCount"] == 1


def test_missing_version_and_two_revisions_remain_separate_releases(tmp_path):
    first = _publish(tmp_path / "a", _zip(_xml(_record(extra="<AwardFloor>00100</AwardFloor>"))))
    second = _publish(
        tmp_path / "b", _zip(_xml(_record(extra="<Version>Synopsis 2</Version><AwardFloor>00200</AwardFloor>")))
    )
    (a,) = first.iter_records()
    (b,) = second.iter_records()
    assert a["sourceRecordId"] == b["sourceRecordId"] == "grants-gov:synopsis:001"
    assert a["record"]["version"] is None
    assert b["record"]["version"] == "Synopsis 2"
    assert a["record"]["source_locator"]["response_sha256"] != b["record"]["source_locator"]["response_sha256"]


@pytest.mark.parametrize(
    "xml",
    [
        _xml(_record())[:-9],
        _xml(_record()).replace(NAMESPACE.encode(), b"urn:wrong"),
        b'<!DOCTYPE Grants [<!ENTITY x "bad">]>' + _xml(_record(extra="<Description>&x;</Description>")),
        _xml(_record(extra="<Description><b>nested</b></Description>")),
        _xml(_record(extra="<OpportunityID>002</OpportunityID>")),
        _xml(_record() + _record()),
        _xml(_record()) + b"trailing",
    ],
)
def test_malformed_ambiguous_or_duplicate_snapshot_never_publishes(tmp_path, xml):
    with pytest.raises(ValueError):
        _publish(tmp_path, _zip(xml))
    assert not (tmp_path / "release").exists()


def test_xml_stream_read_bound_character_bound_and_late_failure():
    class TinyReads(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 64 * 1024
            return super().read(min(size, 17))

    events = []
    kwargs = {
        "start": lambda tag, attrs: events.append(tag),
        "end": lambda tag: None,
        "data": lambda text: None,
        "max_bytes": 200_000,
        "error_type": GrantsGovError,
        "label": "fixture",
    }
    stream = TinyReads(_xml(_record(extra="<Description>" + "x" * 70_000 + "</Description>")))
    list(iter_xml_stream(stream, **kwargs))
    assert not stream.closed and events[-1] == f"{{{NAMESPACE}}}Description"
    with pytest.raises(GrantsGovError, match="max_bytes"):
        list(iter_xml_stream(TinyReads(b"<r>" + b"x" * 30 + b"</r>"), **(kwargs | {"max_bytes": 20})))
    with pytest.raises(GrantsGovError, match="malformed"):
        list(iter_xml_stream(TinyReads(b"<r><x/></r>garbage"), **kwargs))


def test_acquisition_delegates_exact_selection_to_maintained_downloader(tmp_path):
    class Acquirer:
        def download(self, url, **kwargs):
            return url, kwargs

    url, arguments = acquire_snapshot(Acquirer(), "2026-10-20", store=tmp_path, expected_size=78308885, etag='"pinned"')
    assert url == EXPORT_BASE + MEMBER.replace(".xml", ".zip")
    assert arguments["expected_size"] == 78308885 and arguments["etag"] == '"pinned"'
    with pytest.raises(GrantsGovError):
        acquire_snapshot(Acquirer(), "2026-02-30", store=tmp_path, expected_size=1, etag='"pinned"')


def test_selected_member_and_original_binding_refuse(tmp_path):
    raw = _zip(_xml(_record()))
    scope = _scope(raw)
    with pytest.raises(GrantsGovError, match="original differs"):
        list(
            GRANTS_GOV_PROFILE.parse_file_stream(
                io.BytesIO(raw),
                query_scope=scope,
                request_key="grants-gov://snapshot/page/0",
                evidence_ref="sha256:" + "f" * 64,
                byte_size=len(raw),
                media_type="application/zip",
            )
        )
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("wrong.xml", _xml(_record()))
    wrong = buffer.getvalue()
    with pytest.raises(GrantsGovError, match="missing"):
        list(snapshot_records(io.BytesIO(wrong), scope=_scope(wrong)))


def test_empty_snapshot_is_observed_empty_not_withdrawal(tmp_path):
    reader = _publish(tmp_path, _zip(_xml("")))
    assert list(reader.iter_records()) == []


def test_late_malformed_page_refuses_after_prior_records_and_closes_parser(tmp_path, monkeypatch):
    from spicy_docs.sources import grants_gov_profile

    monkeypatch.setattr(grants_gov_profile, "MAX_PAGE_RECORDS", 1)
    pages = []
    closed = []

    def parser(stream, **kwargs):
        try:
            for page in GRANTS_GOV_PROFILE.parse_file_stream(stream, **kwargs):
                pages.append(page["page"])
                yield page
        finally:
            closed.append(True)

    xml = _xml(_record("001") + _record("002", extra="<Description>" + "x" * 80_000 + "</Description>"))
    with pytest.raises(GrantsGovError, match="malformed"):
        _publish(tmp_path, _zip(xml[:-9]), profile=replace(GRANTS_GOV_PROFILE, parse_file_stream=parser))
    assert pages == [0] and closed == [True]
    assert not (tmp_path / "release").exists()


def test_record_field_text_and_depth_bombs_refuse(tmp_path, monkeypatch):
    from spicy_docs.sources import grants_gov

    monkeypatch.setattr(grants_gov, "MAX_RECORDS", 2)
    with pytest.raises(GrantsGovError, match="max_records"):
        _publish(tmp_path, _zip(_xml(_record("001") + _record("002") + _record("003"))))

    monkeypatch.setattr(grants_gov, "MAX_FIELDS", 1)
    with pytest.raises(GrantsGovError, match="max_fields"):
        _publish(tmp_path, _zip(_xml(_record(extra="<Description>x</Description><Title>t</Title>"))))

    monkeypatch.setattr(grants_gov, "MAX_FIELDS", 100)
    monkeypatch.setattr(grants_gov, "MAX_RECORD_TEXT", 5)
    with pytest.raises(GrantsGovError, match="text bound"):
        _publish(tmp_path, _zip(_xml(_record(extra="<Description>" + "x" * 10 + "</Description>"))))

    stray = (
        "<OpportunitySynopsisDetail_1_0>stray<OpportunityID>001</OpportunityID>"
        "<LastUpdatedDate>10192026</LastUpdatedDate></OpportunitySynopsisDetail_1_0>"
    )
    with pytest.raises(GrantsGovError, match="outside a field"):
        _publish(tmp_path, _zip(_xml(stray)))
