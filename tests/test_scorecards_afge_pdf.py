"""Annual AFGE literal scores, native conflicts and complete-source refusals."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import afge_pdf as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/afge_pdf/facts.json"


def acquire(
    monkeypatch, *, change=None, source_change=None, status=200, retention_id=None, list_source=False, edition=None
):
    source = b"%PDF-1.7\nSynthetic annual original only\n%%EOF"
    data = json.loads(FIXTURE.read_text())
    spec = deepcopy(reader.QUALIFIED_EDITIONS["2015"])
    spec.update(
        source_sha256=sha256(source).hexdigest(),
        pages=data["physical_page_count"],
        members=data["member_counts"],
        items=data["item_counts"],
        member_pages=data["member_page_counts"],
    )
    data["source_sha256"] = spec["source_sha256"]
    if change:
        change(data)
    body = json.dumps(data, ensure_ascii=False).encode()
    spec["observations_sha256"] = sha256(body).hexdigest()
    monkeypatch.setattr(reader, "QUALIFIED_EDITIONS", {"2015": spec})
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        current = source_change(len(calls), source) if source_change else source
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", current)

    def retain(document, observations, *, stage):
        retained.append((document, observations, stage))
        return {"observation_id": retention_id or str(uuid4())}

    adapter = reader.AFGEPDFReader(body, retain)
    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": str(uuid4())})
    if list_source:
        return adapter.list_scorecards(context), calls, retained
    return adapter.acquire_scorecard(edition or reader._edition("2015"), context), calls, retained


def test_complete_annual_grid_preserves_bare_scores_and_native_identities(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    members = result.tables["scorecard_members"]
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["29", "0", "29", "50", "100"]
    assert [r["value_number"] for r in result.tables["scorecard_member_ratings"]] == ["29", "0", "29", "50", "100"]
    assert all(
        r["value_unit_text"] == "%" and r["name"] == "AFGE Score (%)" for r in result.tables["scorecard_metrics"]
    )
    assert members[0]["district"] == "AL" and members[1]["district"] == "01"
    duplicates = [m for m in members if m["member_name"] == "Avery Example"]
    assert len(duplicates) == 2 and duplicates[0]["publisher_member_key"] != duplicates[1]["publisher_member_key"]
    assert members[-2]["party"] == "I" and members[-2]["district"] is None
    assert all(r["identifiers_json"] == "[]" for r in members)
    assert result.tables["scorecards"][0]["congress_text"] == "114th Congress"
    assert result.tables["scorecards"][0]["session_text"] == "first session"


def test_published_legend_and_member_notes_do_not_invent_official_actions(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    cells = result.tables["scorecard_member_item_results"]
    assert [(r["result_text"], r["reason_text"]) for r in cells[:3]] == [
        ("R", "Voted With AFGE"),
        ("?", "Did Not Vote"),
        ("I", "Not In Office"),
    ]
    assert all(
        r["action_text"] is None and r["eligibility_text"] is None and r["contribution_number"] is None for r in cells
    )
    assert all(
        r["counts_toward_metric"] is None and r["weight_number"] is None
        for r in result.tables["scorecard_metric_items"]
    )
    note = json.loads(result.tables["scorecard_members"][1]["notes_text"])
    assert note == {"source_end_note_text": "1", "meaning_text": "Member assumed office during the year."}


def test_conflicting_bill_citations_and_two_actions_on_one_bill_survive(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    items = {r["item_id"]: r for r in result.tables["scorecard_items"]}
    assert items["House:1"]["bill_citation_text"] is None
    refs = json.loads(items["House:1"]["references_json"])
    assert {r["citation_text"] for r in refs if r["kind"] == "bill"} == {"H.R. 2146", "H.R. 4126"}
    assert items["House:2"]["bill_citation_text"] == "H.R. 2146"
    assert items["House:1"]["roll_number_text"] != items["House:2"]["roll_number_text"]
    assert items["House:3"]["amendment_citation_text"] == "H. Amdt. 12"
    assert items["Senate:1"]["amendment_citation_text"] is None
    assert {r["citation_text"] for r in json.loads(items["Senate:1"]["references_json"])} >= {
        "S.Con.Res.665",
        "S.Con.Res. 11",
    }
    assert items["House:1"]["publisher_item_id"] == "1."
    roll = next(r for r in refs if r["kind"] == "roll_call")
    assert (roll["congress_text"], roll["session_text"], roll["chamber_text"]) == ("114", "1", "House")


def test_listing_is_only_the_qualified_named_edition(monkeypatch):
    result, calls, retained = acquire(monkeypatch, list_source=True)
    assert result == (reader._edition("2015"),) and len(calls) == 1 and retained == []


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_refusals_preserve_prior_scope(monkeypatch, status):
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
        "unknown_glyph",
        "duplicate",
        "source_pin",
        "legend",
        "unit",
        "period",
        "item",
        "citation",
        "note",
    ],
)
def test_incomplete_or_unbound_semantic_facts_refuse(monkeypatch, failure):
    def change(data):
        if failure == "member":
            data["members"].pop()
        elif failure == "page":
            data["member_page_counts"]["House"]["2"] = 3
        elif failure == "cell":
            del data["members"][0]["record"]["item_results"]["2"]
        elif failure in {"null_cell", "unknown_glyph"}:
            data["members"][0]["record"]["item_results"]["2"] = None if failure == "null_cell" else "Y"
        elif failure == "duplicate":
            data["members"][2]["evidence"] = deepcopy(data["members"][0]["evidence"])
        elif failure == "source_pin":
            data["source_sha256"] = "0" * 64
        elif failure == "legend":
            data["front"]["record"]["legend"][0]["meaning_text"] = "Official yea"
        elif failure == "unit":
            data["front"]["record"]["score_unit_text"] = None
        elif failure == "period":
            data["front"]["record"]["session_text"] = "second session"
        elif failure == "item":
            data["items"].pop()
        elif failure == "citation":
            data["items"][0]["record"]["bill_citations"].append("H.R. 9999")
        else:
            data["members"][0]["record"]["end_notes_text"] = "2"

    with pytest.raises(ScorecardSourceError, match="pinned complete reviewed edition"):
        acquire(monkeypatch, change=change)


def test_invalid_private_retention_and_wrong_edition_refuse(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, retention_id="not-an-opaque-UUID")
    with pytest.raises(ScorecardSourceError, match="named edition"):
        acquire(monkeypatch, edition=replace(reader._edition("2015"), edition_id="2014"))
