"""AFGE grouped topics, source period differences and refusal behavior."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import afge_recent_pdf as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/afge_recent_pdf/facts.json"


def acquire(
    monkeypatch, *, change=None, source_change=None, status=200, retention_id=None, list_source=False, edition=None
):
    source = b"%PDF-1.7\nSynthetic grouped original only\n%%EOF"
    data = json.loads(FIXTURE.read_text())
    spec = deepcopy(reader.QUALIFIED_EDITIONS["2024"])
    spec.update(
        source_sha256=sha256(source).hexdigest(),
        pages=data["physical_page_count"],
        members=data["member_counts"],
        items=data["item_counts"],
        columns=data["action_column_counts"],
        member_pages=data["member_page_counts"],
        mapping={"House": [(1, 0), (1, 1), (3, 0)], "Senate": [(1, 0), (1, 1), (1, 2), (2, 0)]},
    )
    data["source_sha256"] = spec["source_sha256"]
    if change:
        change(data)
    body = json.dumps(data, ensure_ascii=False).encode()
    spec["observations_sha256"] = sha256(body).hexdigest()
    monkeypatch.setattr(reader, "QUALIFIED_EDITIONS", {"2024": spec})
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(
            url,
            url,
            status,
            "application/pdf",
            "2026-10-04T00:00:00Z",
            source_change(len(calls), source) if source_change else source,
        )

    def retain(document, observations, *, stage):
        retained.append((document, observations, stage))
        return {"observation_id": retention_id or str(uuid4())}

    adapter = reader.AFGERecentPDFReader(body, retain)
    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": str(uuid4())})
    if list_source:
        return adapter.list_scorecards(context), calls, retained
    return adapter.acquire_scorecard(edition or reader._edition("2024"), context), calls, retained


def test_complete_grouped_source_preserves_percentages_and_row_contexts(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["29%", "33%", "29%", "50%", "100%"]
    assert [r["value_number"] for r in result.tables["scorecard_member_ratings"]] == ["29", "33", "29", "50", "100"]
    members = result.tables["scorecard_members"]
    assert members[0]["district"] == "AL" and members[1]["district"] is None and members[1]["state"] == "RI"
    assert members[0]["publisher_member_key"] != members[2]["publisher_member_key"]
    assert all(r["identifiers_json"] == "[]" for r in members)


def test_three_nominations_share_topic_with_distinct_participations_and_cells(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    items = {r["item_id"]: r for r in result.tables["scorecard_items"]}
    nomination = items["Senate:1"]
    assert nomination["roll_number_text"] is None and nomination["bill_citation_text"] is None
    assert nomination["publisher_position_text"] is None
    refs = json.loads(nomination["references_json"])
    assert {r["citation_text"] for r in refs if r["kind"] == "nomination"} == {"PN11", "PN12", "PN13"}
    associations = [r for r in result.tables["scorecard_metric_items"] if r["item_id"] == "Senate:1"]
    assert [r["participation_id"] for r in associations] == ["Senate:1", "Senate:2", "Senate:3"]
    cells = [r for r in result.tables["scorecard_member_item_results"] if r["item_id"] == "Senate:1"]
    assert len(cells) == 6 and len({(r["publisher_member_key"], r["result_id"]) for r in cells}) == 6
    assert all(r["weight_number"] is None and r["counts_toward_metric"] is None for r in associations)


def test_described_action_absent_from_grid_has_no_invented_results(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    item = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:2")
    assert item["roll_number_text"] == "13"
    assert not any(r["item_id"] == "House:2" for r in result.tables["scorecard_metric_items"])
    assert not any(r["item_id"] == "House:2" for r in result.tables["scorecard_member_item_results"])
    senate = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "Senate:2")
    assert senate["roll_number_text"] is None
    assert any(r["roll_number_text"] == "55" for r in json.loads(senate["references_json"]) if r["kind"] == "roll_call")


def test_parentheses_and_cosponsorship_annotation_do_not_gain_official_meaning(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    first = result.tables["scorecard_member_item_results"][0]
    assert first["result_text"] == "(W)" and first["reason_text"] is None and first["action_text"] is None
    member = result.tables["scorecard_members"][2]
    note = json.loads(member["notes_text"])
    assert note["source_annotation_text"] == "*" and note["source_name_is_bold"] is True
    assert note["source_annotation_statements"]
    assert all(
        r["contribution_number"] is None and r["adjustment_text"] is None
        for r in result.tables["scorecard_member_item_results"]
    )


def test_congressional_priority_period_is_distinct_from_annual_vote_period(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    periods = json.loads(result.tables["scorecards"][0]["periods_json"])
    assert periods[0]["year_text"] == "2024" and periods[0]["session_text"] == "second session"
    assert periods[1]["year_text"] is None and periods[1]["session_text"] is None
    assert periods[1]["congress_text"] == "118th Congress"
    assert all(r["period_text"] == "2024" for r in result.tables["scorecard_metrics"])


def test_listing_selects_only_complete_qualified_edition(monkeypatch):
    result, calls, retained = acquire(monkeypatch, list_source=True)
    assert result == (reader._edition("2024"),) and len(calls) == 1 and not retained


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_refused_http_preserves_prior_scope(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [1, 2])
def test_changed_original_or_reread_refuses(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="complete reviewed original"):
        acquire(monkeypatch, source_change=lambda n, body: body + b"changed" if n == ordinal else body)


@pytest.mark.parametrize(
    "failure",
    [
        "member",
        "page",
        "cell",
        "null_cell",
        "glyph",
        "duplicate",
        "source_pin",
        "legend",
        "period",
        "item",
        "participation",
        "crosswalk",
        "bold",
        "missing_district_senate",
    ],
)
def test_incomplete_or_misbound_observations_refuse(monkeypatch, failure):
    def change(data):
        if failure == "member":
            data["members"].pop()
        elif failure == "page":
            data["member_page_counts"]["House"]["2"] = 3
        elif failure == "cell":
            del data["members"][0]["record"]["item_results"]["2"]
        elif failure in {"null_cell", "glyph"}:
            data["members"][0]["record"]["item_results"]["2"] = None if failure == "null_cell" else "NV"
        elif failure == "duplicate":
            data["members"][2]["evidence"] = deepcopy(data["members"][0]["evidence"])
        elif failure == "source_pin":
            data["source_sha256"] = "0" * 64
        elif failure == "legend":
            data["front"]["record"]["legend"][0]["meaning_text"] = "Official yea"
        elif failure == "period":
            data["front"]["record"]["session_text"] = "first session"
        elif failure == "item":
            data["items"].pop()
        elif failure == "participation":
            data["participations"].pop()
        elif failure == "crosswalk":
            data["participations"][0]["action_index"] = 1
        elif failure == "bold":
            data["members"][0]["record"]["name_is_bold"] = None
        else:
            data["members"][-1]["record"]["district_text"] = "01"

    with pytest.raises(ScorecardSourceError, match="pinned complete reviewed edition"):
        acquire(monkeypatch, change=change)


def test_private_retention_and_named_selection_required(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, retention_id="not-an-opaque-UUID")
    with pytest.raises(ScorecardSourceError, match="named edition"):
        acquire(monkeypatch, edition=replace(reader._edition("2024"), edition_id="2023"))
