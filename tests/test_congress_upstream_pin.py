"""Pinned LibraryOfCongress/api.congress.gov upstream digests, issue boundaries, and drift checks."""

from __future__ import annotations

import base64
import copy
import json
import subprocess
from typing import Any, cast

import pytest

from spicy_docs.reading.paged_json import PagedJsonSourceError
from spicy_docs.sources.congress.bill_children import BILL_CHILD_ROUTES
from spicy_docs.sources.congress.listing import LIST_ROUTES, hearing_detail_event_id, list_route_url
from spicy_docs.sources.congress.upstream_pin import (
    CONGRESS_API_CHANGELOG_BLOB_SHA,
    CONGRESS_API_CHANGELOG_COMMIT_SHA,
    CONGRESS_API_UPSTREAM_REPO,
    CongressUpstreamPinError,
    check_live_upstream_pin,
    extract_new_changelog_sections,
    fetch_github_contents_json,
    load_upstream_pin,
    main,
    validate_upstream_pin,
)


def test_packaged_upstream_pin_matches_reviewed_digests_and_issues() -> None:
    pin = load_upstream_pin()
    assert pin["repo"] == CONGRESS_API_UPSTREAM_REPO
    assert pin["changelog"]["blob_sha"] == CONGRESS_API_CHANGELOG_BLOB_SHA
    assert pin["changelog"]["blob_sha"] == "dc22db035ba18c3d4603555c0dbf0b93b93d259f"
    assert pin["changelog"]["latest_commit_sha"] == CONGRESS_API_CHANGELOG_COMMIT_SHA
    assert pin["changelog"]["bytes"] == 83837

    by_number = {item["number"]: item for item in pin["reviewed_issues"]}
    assert {435, 171, 176, 364, 190, 182, 159} <= set(by_number)
    # #435: House >= 115th, Senate >= 116th, LC* pre-API transcript eventIds.
    assert "115" in by_number[435]["impact"] and "116" in by_number[435]["impact"]
    assert "LC*" in by_number[435]["impact"]
    # #171: documented /v3/hearing/{congress}/{chamber} route, reported freshness misses, generic Meeting type.
    assert "/v3/hearing/{congress}/{chamber}" in by_number[171]["impact"]
    assert "Reported cases" in by_number[171]["impact"]
    assert "Meeting" in by_number[171]["impact"]
    # #176: open Senate business/markup meetings can omit meetingDocuments and relatedItems.bills.
    assert "can omit meetingDocuments and relatedItems.bills" in by_number[176]["impact"]
    # #364: reverse bill -> committee_meetings endpoint absent while meetings already list bills in relatedItems.
    assert "committee_meetings" in by_number[364]["impact"]
    assert "relatedItems" in by_number[364]["impact"]
    assert "committee_meetings" not in BILL_CHILD_ROUTES.values()
    assert "committeeMeetings" not in BILL_CHILD_ROUTES
    # #190: conferee meetings can omit committees.
    assert "committees" in by_number[190]["impact"]
    # #182: requests structured amendment/vote data while Committee Amendment / Committee Recorded Vote
    # already appear as meetingDocuments attachment types.
    assert "structured" in by_number[182]["impact"].lower()
    assert "Committee Amendment" in by_number[182]["impact"]
    assert "Committee Recorded Vote" in by_number[182]["impact"]
    # #159: upcoming-week filter absent and committee-meeting date windows filter updateDate.
    assert "updateDate" in by_number[159]["impact"]


def test_lc_transcript_identifiers_and_decimal_meeting_ids_follow_issue_435_contract() -> None:
    record_lc = {
        "congress": 108,
        "jacketNumber": 14734,
        "associatedMeeting": {"eventId": "LC14734"},
    }
    with pytest.raises(PagedJsonSourceError, match="decimal identifier"):
        hearing_detail_event_id([record_lc], congress=108, jacket=14734)

    for invalid_event_id in ("LC14734", 0, -1, True):
        with pytest.raises(PagedJsonSourceError):
            list_route_url(
                LIST_ROUTES["committee-meeting-detail"],
                congress=119,
                chamber="senate",
                event_id=cast(Any, invalid_event_id),
            )

    record_decimal = {
        "congress": 119,
        "jacketNumber": 64431,
        "associatedMeeting": {"eventId": "119565"},
    }
    assert hearing_detail_event_id([record_decimal], congress=119, jacket="064431") == "119565"
    assert hearing_detail_event_id([{"congress": 119, "jacketNumber": 64431}], congress=119, jacket=64431) is None


@pytest.mark.parametrize(
    ("mutator", "match"),
    [
        (lambda p: p.update(repo="invalid"), "owner/name"),
        (lambda p: p["changelog"].update(blob_sha="not-a-sha"), "blob_sha"),
        (lambda p: p["changelog"].update(bytes=True), "positive integer"),
        (lambda p: p["changelog"].update(latest_heading="UPCOMING"), "start with '# '"),
        (lambda p: p["docs"]["Documentation/CommitteeEndpoint.md"].update(bytes=False), "invalid doc bytes"),
        (lambda p: p["reviewed_issues"][0].update(number=True), "positive integer number"),
        (lambda p: p["reviewed_issues"].append(copy.deepcopy(p["reviewed_issues"][0])), "repeats issue"),
        (lambda p: p["reviewed_issues"][0].update(affected_routes=["nonexistent-route"]), "unknown LIST_ROUTES"),
        (lambda p: p["reviewed_issues"][0].update(state="draft"), "state must be"),
    ],
)
def test_validate_upstream_pin_refuses_planted_schema_faults(mutator, match: str) -> None:
    pin = copy.deepcopy(load_upstream_pin())
    mutator(pin)
    with pytest.raises(CongressUpstreamPinError, match=match):
        validate_upstream_pin(pin)


def test_offline_cli_makes_no_network_calls_and_reports_pinned_sha(monkeypatch, capsys) -> None:
    def forbid(*_args, **_kwargs):
        raise AssertionError("offline mode must not invoke subprocess/gh")

    monkeypatch.setattr(subprocess, "check_output", forbid)
    for argv in ([], ["--offline"]):
        assert main(argv) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["changelog_blob_sha"] == CONGRESS_API_CHANGELOG_BLOB_SHA
        assert 364 in payload["reviewed_issues"]


def test_live_check_detects_unchanged_changelog_and_endpoint_doc_drift(monkeypatch, capsys) -> None:
    pin = load_upstream_pin()
    responses = {
        f"repos/{pin['repo']}/contents/ChangeLog.md": {"sha": pin["changelog"]["blob_sha"]},
        **{f"repos/{pin['repo']}/contents/{doc}": {"sha": meta["blob_sha"]} for doc, meta in pin["docs"].items()},
    }
    unchanged = check_live_upstream_pin(pin, fetch=responses.__getitem__)
    assert unchanged == {"repo": pin["repo"], "up_to_date": True, "drifted": []}

    # Endpoint-doc-only drift still fails live check with exit status 2.
    doc_drifted = dict(responses)
    doc_drifted[f"repos/{pin['repo']}/contents/Documentation/CommitteeMeetingEndpoint.md"] = {"sha": "a" * 40}
    monkeypatch.setattr(
        "spicy_docs.sources.congress.upstream_pin.fetch_github_contents_json",
        doc_drifted.__getitem__,
    )
    assert main(["--live"]) == 2
    live_out = json.loads(capsys.readouterr().out)
    assert live_out["up_to_date"] is False
    assert [item["path"] for item in live_out["drifted"]] == ["Documentation/CommitteeMeetingEndpoint.md"]


def test_live_changelog_drift_extracts_prepended_sections_and_flags_missing_heading() -> None:
    pin = load_upstream_pin()
    known = pin["changelog"]["latest_heading"]
    markdown = f"# 2026-12-01 Release\n- Added field\n\n{known}\n- Existing\n"
    encoded = base64.b64encode(markdown.encode("utf-8")).decode("ascii")
    responses = {
        f"repos/{pin['repo']}/contents/ChangeLog.md": {"sha": "b" * 40, "content": encoded},
        **{f"repos/{pin['repo']}/contents/{doc}": {"sha": meta["blob_sha"]} for doc, meta in pin["docs"].items()},
    }
    status = check_live_upstream_pin(pin, fetch=responses.__getitem__)
    assert status["up_to_date"] is False
    (change,) = status["drifted"]
    assert change["known_heading_found"] is True
    assert change["new_sections"] == ["# 2026-12-01 Release\n- Added field\n"]

    sections, found = extract_new_changelog_sections("# Completely Rewritten\n- Item\n", known)
    assert found is False
    assert sections == ["# Completely Rewritten\n- Item"]


def test_fetch_github_contents_json_propagates_timeout_and_malformed_json(monkeypatch) -> None:
    def raise_timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["gh", "api", "x"], timeout=30)

    monkeypatch.setattr(subprocess, "check_output", raise_timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        fetch_github_contents_json("repos/LibraryOfCongress/api.congress.gov/contents/ChangeLog.md")

    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_k: "not-json")
    with pytest.raises(CongressUpstreamPinError, match="invalid JSON"):
        fetch_github_contents_json("repos/LibraryOfCongress/api.congress.gov/contents/ChangeLog.md")
