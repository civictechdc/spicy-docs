"""Literal EO history and scoped acquisition through the ordinary FR publisher."""

from __future__ import annotations

import hashlib
import json
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from spicy_docs.cli.source_native import main
from spicy_docs.schemas.federal_register import project_federal_register_document
from spicy_docs.sources.federal_register.native import (
    FederalRegisterPage,
    FederalRegisterSourceError,
    classify_document,
    federal_register_documents_url,
    federal_register_query_scope,
    federal_register_records_included,
    federal_register_request_window,
    iter_federal_register_pages,
    parse_page_response,
)
from spicy_docs.sources.federal_register.profile import FEDERAL_REGISTER_PROFILE
from spicy_docs.sources.federal_register.replay import replay
from tests.releases.fixtures import _build, _completed_at
from tests.source_fixtures import federal_response
from tests.test_replay_federal_register_release import (
    IMPLEMENTATION_ID,
    _publish_source_release,
    _release_reader,
    _release_records,
    _replay_started_at,
)
from tests.test_source_native_cli import FIXED_NOW, _publish_args, _verify_args

FIXTURE = Path(__file__).parent / "fixtures/federal_register_documents/fr-eo-history-2026-10-20.json"
HISTORY = json.loads(FIXTURE.read_bytes())["results"]
SCOPE = {
    "publishedFrom": "2025-01-28",
    "publishedThrough": "2025-01-28",
    "presidentialDocumentType": "executive_order",
}


def test_original_history_and_public_columns_preserve_literal_source() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == (
        "8194cb920755dda41dfe3212420b2cae9c66f51435f8fed09742b46f8f0c3a84"
    )
    for record in HISTORY:
        assert classify_document(record) == record
        projected = project_federal_register_document(record)
        assert json.loads(projected["president_json"]) == record["president"]
        for name in ("disposition_notes", "executive_order_notes"):
            assert projected[name] == record[name]
    biden = next(record for record in HISTORY if record["document_number"] == "2021-01924")
    assert "EO EO 13836" in biden["executive_order_notes"]
    assert "\r\nRevoked by: EO 14148" in biden["executive_order_notes"]


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"president": None, "disposition_notes": None},
        {"president": {}, "disposition_notes": "", "executive_order_notes": ""},
    ],
)
def test_missing_null_and_empty_remain_source_facts(fields: dict) -> None:
    record = {"document_number": "2025-00001", "publication_date": "2025-01-28", **fields}
    assert classify_document(record) == record
    projected = project_federal_register_document(record)
    assert projected["president_json"] == (json.dumps(fields["president"]) if "president" in fields else None)
    assert projected["disposition_notes"] == fields.get("disposition_notes")


@pytest.mark.parametrize(
    "fields",
    [
        {"president": []},
        {"president": {"identifier": 1}},
        {"president": {"new": "field"}},
        {"disposition_notes": []},
        {"executive_order_notes": False},
    ],
)
def test_unobserved_field_shapes_refuse(fields: dict) -> None:
    with pytest.raises(FederalRegisterSourceError):
        classify_document({"document_number": "2025-00001", "publication_date": "2025-01-28", **fields})


@pytest.mark.parametrize("kind", [None, "", "proclamation", ["executive_order"]])
def test_only_explicit_supported_predicate_is_admitted(kind: object) -> None:
    with pytest.raises(FederalRegisterSourceError):
        federal_register_query_scope({**SCOPE, "presidentialDocumentType": kind})


def test_scoped_cap_split_empty_window_and_cursor_replay(tmp_path: Path) -> None:
    """Synthetic pagination around an original record exercises the normal whole release."""
    scope = {**SCOPE, "publishedFrom": "2025-01-27"}
    left_scope = {**scope, "publishedThrough": "2025-01-27"}
    initial = federal_register_documents_url(scope)
    left = federal_register_documents_url(left_scope)
    right = federal_register_documents_url(SCOPE)
    cursor = right.replace("/documents.json?", "/documents?") + "&format=json&page=2&search_after_cursor=opaque"
    record = next(record for record in HISTORY if record["document_number"] == "2025-01901")
    second = {**record, "document_number": "2025-synthetic-second"}
    responses = {
        initial: federal_response(count=10000, total_pages=10),
        left: (FIXTURE.parent / "fr-eo-empty-2026-10-20.json").read_bytes(),
        right: federal_response(record, next_page_url=cursor, count=2, total_pages=2),
        cursor: federal_response(second, count=2, total_pages=2),
    }
    pages = list(iter_federal_register_pages(responses.__getitem__, query_scope=scope))
    assert [page.request_key for page in pages] == [initial, left, right, cursor] * 2
    for page in pages:
        params = parse_qs(urlparse(page.request_key).query)
        assert params["conditions[type][]"] == ["PRESDOCU"]
        assert params["conditions[presidential_document_type][]"] == ["executive_order"]
    root, blobs = _publish_source_release(tmp_path, responses, query_scope=scope)
    summary = replay(
        release_root=root,
        blob_store=blobs,
        destination=tmp_path / "replayed",
        implementation_id=IMPLEMENTATION_ID,
        clock=_replay_started_at,
    )
    assert summary["publishedRecordCount"] == 2
    expected = {f"{row['document_number']}@{row['publication_date']}": row for row in (record, second)}
    assert _release_records(root, blobs) == _release_records(tmp_path / "replayed", blobs) == expected


@pytest.mark.parametrize("change", ["predicate", "date", "field"])
def test_cursor_drift_refuses_before_following(change: str) -> None:
    initial = federal_register_documents_url(SCOPE)
    cursor = initial + "&page=2"
    cursor = cursor.replace(
        {"predicate": "executive_order", "date": "2025-01-28", "field": "=president"}[change],
        {"predicate": "proclamation", "date": "2025-01-29", "field": "=unknown"}[change],
    )
    calls = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        return federal_response(next_page_url=cursor, count=1, total_pages=2)

    with pytest.raises(FederalRegisterSourceError, match="cursor changed"):
        list(iter_federal_register_pages(fetch, query_scope=SCOPE))
    assert calls == [initial]


def test_empty_wrong_scope_refuses_publication(tmp_path: Path) -> None:
    from spicy_docs.source_native import SourceNativeReleasePublisher
    from spicy_docs.storage.blobs import LocalSourceNativeBlobStore

    unfiltered = {key: value for key, value in SCOPE.items() if key != "presidentialDocumentType"}
    page = FederalRegisterPage(
        0, 0, federal_register_documents_url(unfiltered), None, federal_response(count=0, total_pages=1)
    )
    with pytest.raises(FederalRegisterSourceError, match="selected presidential scope"):
        SourceNativeReleasePublisher(
            FEDERAL_REGISTER_PROFILE, blob_store=LocalSourceNativeBlobStore(tmp_path / "blobs"), clock=_completed_at
        ).publish([page], build=_build(query_scope=SCOPE), destination=tmp_path / "release")
    assert not (tmp_path / "release").exists()


@pytest.mark.parametrize("changes", [{"type": "Notice"}, {"subtype": "Proclamation"}, {"subtype": None}])
def test_wrong_subtype_is_a_literal_record_failure(tmp_path: Path, changes: dict) -> None:
    record = {**HISTORY[0], **changes}
    initial = federal_register_documents_url(SCOPE)
    with pytest.raises(FederalRegisterSourceError, match="not an executive order"):
        FEDERAL_REGISTER_PROFILE.validate_record_scope(
            record, query_scope=SCOPE, page_window=federal_register_request_window(initial)
        )
    root, blobs = _publish_source_release(tmp_path, {initial: federal_response(record)}, query_scope=SCOPE)
    reader = _release_reader(root, blobs)
    assert list(reader.iter_records()) == []
    failures = list(reader.iter_failures())
    assert len(failures) == 1
    assert failures[0]["failure"]["reasonCode"] == "source.record-unclassifiable"


def test_cli_routes_the_explicit_scope_and_refuses_other_sources(tmp_path: Path) -> None:
    record = {**HISTORY[0], "publication_date": "2026-08-25"}
    destination = tmp_path / "release"
    output, errors, calls = StringIO(), StringIO(), []

    def fetch(url: str) -> bytes:
        calls.append(url)
        return federal_response(record)

    args = [*_publish_args(destination, "federal-register"), "--presidential-document-type", "executive_order"]
    assert main(args, fetch=fetch, clock=lambda: FIXED_NOW, stdout=output, stderr=errors) == 0
    assert not errors.getvalue()
    assert all(parse_qs(urlparse(url).query)["conditions[type][]"] == ["PRESDOCU"] for url in calls)
    assert (
        main(
            _verify_args(destination, "federal-register", json.loads(output.getvalue())),
            stdout=StringIO(),
            stderr=StringIO(),
        )
        == 0
    )
    bad_args = [
        *_publish_args(tmp_path / "wrong-source", "regulations-documents"),
        "--presidential-document-type",
        "executive_order",
    ]
    assert main(bad_args, stdout=StringIO(), stderr=errors) == 1
    assert "only valid for Federal Register" in errors.getvalue()


def test_scope_context_includes_predicate() -> None:
    window = federal_register_request_window(federal_register_documents_url(SCOPE))
    assert window.presidential_document_type == "executive_order"


def test_actual_publisher_cursor_and_empty_shape() -> None:
    scope = {**SCOPE, "publishedFrom": "2025-01-01", "publishedThrough": "2025-12-31"}
    response = parse_page_response((FIXTURE.parent / "fr-eo-cursor-2026-10-20.json").read_bytes())
    window = federal_register_request_window(federal_register_documents_url(scope, per_page=1))
    assert federal_register_records_included(response, query_scope=scope, page_window=window)
    assert response["count"] == 239  # This one-page observation is not a complete inventory.
    for record in response["results"]:
        assert classify_document(record) == record
    empty = parse_page_response((FIXTURE.parent / "fr-eo-empty-2026-10-20.json").read_bytes())
    assert (empty["results"], empty["total_pages"], empty["next_page_url"]) == ([], 1, None)
