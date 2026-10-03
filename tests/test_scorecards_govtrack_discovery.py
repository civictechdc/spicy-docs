"""Synthetic mixed-format discovery inputs cannot leak secondary rating rows."""

import hashlib
import json
from dataclasses import replace

import httpx
import pytest

from spicy_docs.sources.scorecards.govtrack_discovery import (
    DEFAULT_COMMIT,
    GovTrackDiscoveryAcquirer,
    GovTrackDiscoveryError,
    commit_url,
    metadata_url,
    parse_metadata,
    parse_retained,
    parse_tree,
    tree_url,
)
from spicy_docs.transport.captured import CapturedBodyResponse
from spicy_docs.transport.credentials import CredentialRefusedError

TREE_SHA = "a" * 40
PATH = "scorecards/Example.yaml"
HEADER = b"""name: Example Rights Group
abbrev: ERG
homepage: https://example.org/
link: https://example.org/scorecard
updated: 2019-08-15
based-on: based on votes in the 116th Congress
type: percent
"""


def response(body, path=PATH, status=200):
    url = (
        commit_url(DEFAULT_COMMIT)
        if path == "commit"
        else tree_url(TREE_SHA)
        if path == "tree"
        else metadata_url(DEFAULT_COMMIT, path)
    )
    return CapturedBodyResponse(
        url,
        url,
        status,
        "application/json" if path in {"commit", "tree"} else "text/plain",
        "2026-10-03T20:00:00Z",
        body,
    )


def entry(body, path=PATH):
    return {
        "path": path,
        "sha": hashlib.sha1(b"blob " + str(len(body)).encode() + b"\0" + body).hexdigest(),
        "size": len(body),
        "type": "blob",
        "mode": "100644",
    }


def captures(body=None):
    body = body if body is not None else HEADER + b"...\n412601,99,PRIVATE_RATING_NOTE\n"
    tree = {"sha": TREE_SHA, "truncated": False, "tree": [entry(body)]}
    return {
        "commit": response(json.dumps({"sha": DEFAULT_COMMIT, "tree": {"sha": TREE_SHA}}).encode(), "commit"),
        "tree": response(json.dumps(tree).encode(), "tree"),
        PATH: response(body),
    }


def test_boundary_literal_dates_and_source_pins_without_any_rating_fields():
    (lead,) = parse_retained(captures(), commit=DEFAULT_COMMIT)
    fields = lead.to_dict()
    assert fields["updated_text"] == "2019-08-15"
    assert fields["observed_at"] == "2026-10-03T20:00:00Z"
    assert fields["metadata_line_end"] == 7
    assert fields["repository_path"] == PATH
    assert fields["repository_blob_sha1"] == entry(captures()[PATH].body)["sha"]
    assert fields["capture_sha256"] == captures()[PATH].sha256
    assert "PRIVATE_RATING_NOTE" not in json.dumps(fields)
    assert not {"ratings", "published_at", "published_at_text", "member_id", "score"} & fields.keys()


def test_csv_tail_is_not_decoded_as_yaml_or_utf8():
    (lead,) = parse_retained(captures(HEADER + b"...\r\n\xff\x00name: INJECTED\n"), commit=DEFAULT_COMMIT)
    assert lead.name == "Example Rights Group"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        HEADER,
        HEADER + b"  ...\n",
        HEADER.replace(b"name: Example Rights Group\n", b""),
        HEADER.replace(b"link: https://example.org/scorecard", b"link: ~"),
        HEADER + b"name: Duplicate\n...\n",
        HEADER + b"ratings: [99]\n...\n",
        HEADER.replace(b"abbrev: ERG", b"abbrev: [ERG]") + b"...\n",
    ],
)
def test_missing_or_ambiguous_metadata_refuses_whole_input(body):
    with pytest.raises(GovTrackDiscoveryError):
        parse_retained(captures(body), commit=DEFAULT_COMMIT)


@pytest.mark.parametrize(
    "url",
    [
        "relative/path",
        "javascript:alert(1)",
        "https://user:secret@example.org/",
        "https://example.org:bad/",
        "https://www.govtrack.us/scorecards",
        "https://example.org/one two",
        "https://example.org/\n",
    ],
)
def test_nonoriginal_or_ambiguous_urls_refuse(url):
    body = HEADER.replace(b"https://example.org/scorecard", json.dumps(url).encode()) + b"...\n"
    with pytest.raises(GovTrackDiscoveryError, match="URL|link"):
        parse_retained(captures(body), commit=DEFAULT_COMMIT)


def test_ids_stable_across_ratings_import_dates_and_commit_observation():
    (first,) = parse_retained(captures(), commit=DEFAULT_COMMIT)
    (changed,) = parse_retained(
        captures(HEADER.replace(b"2019-08-15", b"2020-01-01") + b"...\n999,0,x\n"), commit=DEFAULT_COMMIT
    )
    assert first.discovery_id == changed.discovery_id
    assert first.capture_sha256 != changed.capture_sha256


@pytest.mark.parametrize("change", [{"truncated": True}, {"tree": []}, {"sha": "0" * 40}])
def test_tree_incompleteness_is_not_empty_success(change):
    original = captures()["tree"]
    value = json.loads(original.body) | change
    with pytest.raises(GovTrackDiscoveryError):
        parse_tree(replace(original, body=json.dumps(value).encode()), commit=DEFAULT_COMMIT, tree_sha=TREE_SHA)


def test_tree_membership_hash_size_and_redirect_refuse():
    original = captures()
    for broken in [
        {"tree": original["tree"]},
        original | {PATH: replace(original[PATH], body=original[PATH].body + b"x")},
        original | {PATH: replace(original[PATH], resolved_url="https://example.org/error")},
        original | {"scorecards/Extra.yaml": original[PATH]},
    ]:
        with pytest.raises(GovTrackDiscoveryError):
            parse_retained(broken, commit=DEFAULT_COMMIT)


def test_git_pin_and_path_boundaries():
    for path in ["scorecards/../x.yaml", "scorecards/nested/x.yaml", "scorecards/x.yaml?key=x", "lint.py"]:
        with pytest.raises(GovTrackDiscoveryError):
            metadata_url(DEFAULT_COMMIT, path)
    with pytest.raises(GovTrackDiscoveryError):
        tree_url("main")


def test_bounded_keyless_acquisition_and_private_retention_callback():
    data = captures()
    requests, retained = [], {}

    def serve(request):
        requests.append(str(request.url))
        match = next(c for c in data.values() if c.requested_url == str(request.url))
        return httpx.Response(200, stream=httpx.ByteStream(match.body), headers={"content-type": match.content_type})

    with GovTrackDiscoveryAcquirer(transport=httpx.MockTransport(serve)) as client:
        leads = client.acquire(retain=lambda key, value: retained.__setitem__(key, value))
    assert len(leads) == 1
    assert requests == [commit_url(DEFAULT_COMMIT), tree_url(TREE_SHA), metadata_url(DEFAULT_COMMIT, PATH)]
    assert set(retained) == set(data)


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_refusal_aborts_before_following_files_without_empty_result(status):
    body = captures()[PATH].body
    second_path = "scorecards/Second.yaml"
    tree = {"sha": TREE_SHA, "truncated": False, "tree": [entry(body), entry(body, second_path)]}
    requests = []

    def serve(request):
        url = str(request.url)
        requests.append(url)
        if "/git/commits/" in url:
            return httpx.Response(
                200, stream=httpx.ByteStream(captures()["commit"].body), headers={"content-type": "application/json"}
            )
        if "api.github.com" in url:
            return httpx.Response(
                200, stream=httpx.ByteStream(json.dumps(tree).encode()), headers={"content-type": "application/json"}
            )
        return httpx.Response(status, stream=httpx.ByteStream(b"refused"), headers={"content-type": "text/plain"})

    with (
        GovTrackDiscoveryAcquirer(transport=httpx.MockTransport(serve), max_requests=3) as client,
        pytest.raises((GovTrackDiscoveryError, CredentialRefusedError, httpx.HTTPStatusError)),
    ):
        client.acquire(retain=lambda *_: None)
    assert metadata_url(DEFAULT_COMMIT, second_path) not in requests


def test_literal_metadata_parser_checks_whole_git_blob_even_though_csv_is_ignored():
    body = HEADER + b"...\n1,99,note\n"
    with pytest.raises(GovTrackDiscoveryError, match="blob"):
        parse_metadata(response(body), commit=DEFAULT_COMMIT, entry=entry(HEADER + b"...\n1,0,note\n"))
