"""Synthetic API fixtures check original scope, missing actions and refusals."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import farm_bureau as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def sources():
    data = {
        reader.HOME: b'<div id="copy"><h3>FB Advocacy Congressional Voting Record</h3><p>Publisher overview.</p></div>',
        reader.METHOD: (
            b'<div id="copy"><p>Recorded floor votes only were considered.</p></div>'
            b'<div id="state-select"><strong>Key</strong><p>Voted with the preferred position</p>'
            b"<p>Voted against the preferred position</p><p>Did not vote</p>"
            b'<label>Filter by State:</label><select id="state"></select></div>'
        ),
        reader.CLIENT: b"synthetic original client scope",
        reader.CATALOG: {},
    }
    for n, roll in enumerate(reader.VOTES):
        identity = str(n + 10)
        data[reader.CATALOG][identity] = {
            "id": identity,
            "number": "",
            "title": "Synthetic key vote " + roll,
            "rollCall": roll,
            "description": "Synthetic publisher rationale.",
            "session": "1",
            "chamber": "senate",
            "resolution": "P.N. 42" if n == 0 else "H.R. 1",
            "position": "approve",
            "meeting": "115",
            "date": 1512413220,
        }
        timestamp = reader.VOTES[roll][0]
        url = reader.ARCHIVE + timestamp + "id_/" + reader.APP + "api/scorecard/115/senate/1/" + roll
        members = {}
        for member in range(100):
            key = f"A{member:06}"
            row = {
                "id": key,
                "first_name": "Synthetic",
                "middle_name": None,
                "last_name": str(member),
                "party": "R",
                "state": "TN",
                "district": False,
                "photoUrl": "http://bioguide.congress.gov/bioguide/photo/A/" + key + ".jpg",
            }
            if member > 1:
                row["standing"] = {roll: "Not Voting" if member == 2 else "Yes"}
            if member == 1:
                row["photoUrl"] = "https://publisher.example/photo.jpg"
            members[key] = row
        data[url] = members
    return data


def body(value):
    return value if isinstance(value, bytes) else json.dumps(value).encode()


def context(monkeypatch, data, *, change_reread=False, status=200, empty=False):
    pins = {url: sha256(body(value)).hexdigest() for url, value in data.items()}
    monkeypatch.setattr(reader, "PINS", {url: pins[url] for url in reader.PINS})
    monkeypatch.setattr(
        reader,
        "VOTES",
        {
            roll: (
                timestamp,
                pins[reader.ARCHIVE + timestamp + "id_/" + reader.APP + "api/scorecard/115/senate/1/" + roll],
            )
            for roll, (timestamp, _) in reader.VOTES.items()
        },
    )
    visits = {}

    def fetch(url):
        visits[url] = visits.get(url, 0) + 1
        value = body(deepcopy(data[url]))
        if empty:
            value = b""
        elif change_reread and visits[url] == 2:
            value += b" "
        return CapturedBodyResponse(url, url, status, "application/json", "2026-10-05T00:00:00Z", value)

    return ScorecardContext(fetch, lambda response, **kwargs: {"capture_id": str(uuid4())})


def test_complete_native_action_tables_keep_blank_standing_distinct(monkeypatch):
    result = reader.acquire_scorecard(reader.EDITION, context(monkeypatch, sources()))
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 100
    actions = result.tables["scorecard_member_item_results"]
    assert len(actions) == 400
    assert sum(row["action_text"] is None for row in actions) == 8
    assert sum(row["action_text"] == "Not Voting" for row in actions) == 4
    assert all(row["result_text"] is None and row["metric_id"] is None for row in actions)
    assert not result.tables["scorecard_member_ratings"] and not result.tables["scorecard_metrics"]
    by_member = {r["publisher_member_key"]: r for r in result.tables["scorecard_members"]}
    assert by_member["A000001"]["identifiers_json"] == "[]"
    assert json.loads(by_member["A000002"]["identifiers_json"]) == [{"scheme": "bioguide", "value": "A000002"}]
    assert by_member["A000002"]["district"] == "false"
    identity = json.loads(by_member["A000002"]["notes_text"])["native_identity"]
    assert identity["middle_name"] is None and identity["district"] is False
    assert identity["first_name"] == "Synthetic" and identity["last_name"] == "2"
    assert identity["photoUrl"].endswith("/A000002.jpg")
    methods = result.tables["scorecard_methodologies"]
    legend = next(row for row in methods if row["methodology_id"] == "native-action-key-and-filter")
    assert legend["source_path"].endswith("#state-select")
    assert "Did not vote" in json.loads(legend["methodology_text"])["text"]
    item_contexts = [
        json.loads(row["methodology_text"])["native_item"] for row in methods if "rationale" in row["methodology_id"]
    ]
    assert len(item_contexts) == 4 and all(row["number"] == "" for row in item_contexts)
    nominations = [
        r for r in result.tables["scorecard_items"] if json.loads(r["references_json"])[0]["kind"] == "nomination"
    ]
    assert len(nominations) == 1 and nominations[0]["bill_citation_text"] is None
    assert nominations[0]["roll_number_text"] == "111"
    assert len(result.capture_ids) == 13


@pytest.mark.parametrize("status,empty", [(404, False), (502, False), (200, True)])
def test_failed_or_empty_source_refuses(monkeypatch, status, empty):
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(reader.EDITION, context(monkeypatch, sources(), status=status, empty=empty))


def test_changed_original_reread_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="rendition changed"):
        reader.acquire_scorecard(reader.EDITION, context(monkeypatch, sources(), change_reread=True))


def test_missing_source_action_key_refuses_even_with_new_fixture_pin(monkeypatch):
    data = sources()
    data[reader.METHOD] = b'<div id="copy">Synthetic methodology.</div>'
    with pytest.raises(ScorecardSourceError, match="legend"):
        reader.acquire_scorecard(reader.EDITION, context(monkeypatch, data))


@pytest.mark.parametrize(
    "mutation", ["missing-member", "wrong-standing", "changed-cohort", "missing-vote", "wrong-period", "duplicate-roll"]
)
def test_source_shape_drift_refuses_even_with_explicit_new_fixture_pin(monkeypatch, mutation):
    data = sources()
    vote_urls = [url for url in data if "/api/scorecard/" in url]
    if mutation == "missing-member":
        del data[vote_urls[0]]["A000003"]
    elif mutation == "wrong-standing":
        data[vote_urls[0]]["A000003"]["standing"] = {"not-the-selected-roll": "Yes"}
    elif mutation == "changed-cohort":
        data[vote_urls[1]]["A000003"]["party"] = "D"
    elif mutation == "missing-vote":
        del data[reader.CATALOG]["10"]
    elif mutation == "wrong-period":
        data[reader.CATALOG]["10"]["session"] = "2"
    elif mutation == "duplicate-roll":
        data[reader.CATALOG]["11"]["rollCall"] = "111"
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(reader.EDITION, context(monkeypatch, data))


def test_unknown_edition_refuses_before_acquisition(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="named original"):
        reader.acquire_scorecard(None, context(monkeypatch, sources()))
