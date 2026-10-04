"""AFGE source contexts, compound actions and complete-rendition refusal."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.schemas.tables import json_column
from spicy_docs.sources.scorecards import afge
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards/afge"


def acquire(
    monkeypatch,
    *,
    change=None,
    source_change=None,
    status=200,
    retention_id=None,
    callback_error=False,
    edition=None,
    list_source=False,
):
    source = b"%PDF-1.7\nSynthetic original only\n%%EOF"
    data = json.loads((FIXTURES / "facts.json").read_text())
    specs = deepcopy(afge.PDFS)
    for chamber in specs:
        specs[chamber].update(sha256=sha256(source).hexdigest(), pages=2, members=data["member_counts"][chamber])
    data["source_sha256"] = {c.lower(): s["sha256"] for c, s in specs.items()}
    if change:
        change(data)
    body = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(afge, "PDFS", specs)
    monkeypatch.setattr(afge, "QUALIFIED_SHA256", sha256(body).hexdigest())
    tracker_facts = json.loads((FIXTURES / "tracker-facts.json").read_text())
    monkeypatch.setattr(afge, "TRACKER_FACTS_SHA256", sha256(json_column(tracker_facts).encode()).hexdigest())
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        if url == afge.INDEX:
            current = ('<a href="' + afge.TRACKER + '">2025 Voting Records</a>').encode()
            media = "text/html"
        elif url == afge.TRACKER:
            current = (FIXTURES / "tracker.html").read_bytes()
            media = "text/html"
        else:
            assert url in {s["url"] for s in specs.values()}
            current, media = source, "application/pdf"
        if source_change:
            current = source_change(len(calls), current)
        return CapturedBodyResponse(url, url, status, media, "2026-10-04T00:00:00Z", current)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private callback details must never appear in diagnostics")
        retained.append((document, observations, stage))
        return {"observation_id": retention_id or str(uuid4())}

    reader = afge.AFGEReader(body, retain)
    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": str(uuid4())})
    if list_source:
        return reader.list_scorecards(context), calls, retained
    return reader.acquire_scorecard(edition or afge.EDITION, context), calls, retained


def test_complete_originals_preserve_source_values_and_duplicate_row_contexts(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 6 and len(retained) == 2
    members = result.tables["scorecard_members"]
    duplicates = [r for r in members if r["member_name"] == "Avery Example"]
    assert len(duplicates) == 2 and duplicates[0]["publisher_member_key"] != duplicates[1]["publisher_member_key"]
    assert members[0]["district"] == "01"
    assert members[-2]["party"] == "E" and members[-2]["state"] == "New Hamshire"
    assert members[-2]["member_name"] == "Cécile Example"
    assert all(r["identifiers_json"] == "[]" and r["publisher_member_id"] is None for r in members)
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["40%", "0%", "40%", "40%", "20%"]
    assert [r["value_number"] for r in result.tables["scorecard_member_ratings"]] == ["40", "0", "40", "40", "20"]
    assert {r["value_unit_text"] for r in result.tables["scorecard_metrics"]} == {"%"}
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert all("observation=" in r["source_path"] for r in result.tables["scorecard_member_ratings"])


def test_compound_item_keeps_three_participations_and_separate_senate_cells(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    associations = [r for r in result.tables["scorecard_metric_items"] if r["item_id"] == "3"]
    assert [(r["metric_id"], r["participation_id"]) for r in associations] == [
        ("House", "House:2"),
        ("Senate", "Senate:2"),
        ("Senate", "Senate:4"),
    ]
    item = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "3")
    assert item["chamber_text"] == "House & Senate" and item["roll_number_text"] is None
    refs = [r for r in json.loads(item["references_json"]) if r["kind"] == "roll_call"]
    assert [(r["chamber_text"], r["roll_number_text"]) for r in refs] == [
        ("House", "70"),
        ("Senate", "00128"),
        ("Senate", "00133"),
    ]
    cells = [r for r in result.tables["scorecard_member_item_results"] if r["item_id"] == "3"]
    assert len(cells) == 7
    assert all(r["weight_number"] is None and r["counts_toward_metric"] is None for r in associations)


def test_star_is_action_cell_and_blank_remains_distinct(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    cells = result.tables["scorecard_member_item_results"]
    assert cells[0]["result_text"] == "*" and cells[6]["result_text"] == ""
    assert all(r["action_text"] is None and r["contribution_number"] is None for r in cells)
    assert all(r["reason_text"] is None and r["adjustment_text"] is None for r in cells)
    ratings = result.tables["scorecard_member_ratings"]
    assert ratings[0]["value_text"] == "40%" and "*" not in ratings[0]["value_text"]
    assert ratings[0]["notes_text"] == "Source individual absence note."


def test_nomination_does_not_gain_a_bill_and_amendment_occurrences_survive(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    items = {r["item_id"]: r for r in result.tables["scorecard_items"]}
    assert items["7"]["bill_citation_text"] is None and items["7"]["roll_number_text"] == "37"
    assert items["8"]["amendment_citation_text"] == "S. Amdt. 1466"
    assert {r["citation_text"] for r in json.loads(items["8"]["references_json"])} >= {
        "S. Amdt. 1466",
        "S. Amdt. 1717",
        "H. Con. Res. 14",
    }


def test_named_listing_is_bounded_to_qualified_rendition(monkeypatch):
    editions, calls, retained = acquire(monkeypatch, list_source=True)
    assert editions == (afge.EDITION,) and calls == [afge.INDEX] and retained == []


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_refused_source_never_becomes_empty_scope(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [2, 3, 5, 6])
def test_changed_original_or_reread_refuses_all_rows(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="reviewed complete original"):
        acquire(monkeypatch, source_change=lambda n, body: body + b"changed" if n == ordinal else body)


@pytest.mark.parametrize("token", [b"Senate Roll Call Vote 37", b"Oppose", b"2025.", b"Vote Name"])
def test_native_item_position_period_or_header_drift_refuses(monkeypatch, token):
    with pytest.raises(ScorecardSourceError, match="AFGE"):
        acquire(monkeypatch, source_change=lambda n, body: body.replace(token, b"changed", 1) if n == 4 else body)


@pytest.mark.parametrize("failure", ["member", "page", "cell", "null_cell", "unknown_glyph", "duplicate", "source_pin"])
def test_incomplete_or_unbound_semantic_facts_refuse(monkeypatch, failure):
    def change(data):
        if failure == "member":
            data["members"].pop()
        elif failure == "page":
            data["member_page_counts"]["House"]["2"] = 3
        elif failure == "cell":
            del data["members"][0]["record"]["item_results"]["2"]
        elif failure == "null_cell":
            data["members"][0]["record"]["item_results"]["2"] = None
        elif failure == "unknown_glyph":
            data["members"][0]["record"]["item_results"]["2"] = "Y"
        elif failure == "duplicate":
            data["members"][2]["evidence"] = deepcopy(data["members"][0]["evidence"])
        else:
            data["source_sha256"]["house"] = "0" * 64

    with pytest.raises(ScorecardSourceError, match="complete source grids"):
        acquire(monkeypatch, change=change)


def test_missing_observation_retention_and_wrong_named_edition_refuse(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, retention_id="not-an-opaque-UUID")
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, callback_error=True)
    with pytest.raises(ScorecardSourceError, match="named 2025"):
        acquire(monkeypatch, edition=replace(afge.EDITION, edition_id="2024"))
