"""Source occurrence identities, literal blank cells, End Notes and atomic refusal."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import afge_noted_pdf as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/afge_noted_pdf/facts.json"


def acquire(
    monkeypatch, *, change=None, source_change=None, status=200, list_source=False, edition=None, retention_id=None
):
    source = b"%PDF-1.7\nSynthetic noted original only\n%%EOF"
    data = json.loads(FIXTURE.read_text())
    spec = deepcopy(reader.QUALIFIED_EDITIONS["2023"])
    spec.update(
        source_sha256=sha256(source).hexdigest(),
        pages=data["physical_page_count"],
        members=data["member_counts"],
        topics=data["topic_counts"],
        notes=data["note_counts"],
        columns=data["action_column_counts"],
        member_pages=data["member_page_counts"],
        mapping={"House": [(1, 0), (1, 1), (2, 0)], "Senate": [(1, 0)]},
        source_asserted_links={"Senate:1": spec["source_asserted_links"]["Senate:7"]},
    )
    data["source_sha256"] = spec["source_sha256"]
    if change:
        change(data)
    body = json.dumps(data, ensure_ascii=False).encode()
    spec["observations_sha256"] = sha256(body).hexdigest()
    monkeypatch.setattr(reader, "QUALIFIED_EDITIONS", {"2023": spec})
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

    adapter = reader.AFGENotedPDFReader(body, retain)
    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": str(uuid4())})
    if list_source:
        return adapter.list_scorecards(context), calls, retained
    return adapter.acquire_scorecard(edition or reader._edition("2023"), context), calls, retained


def test_complete_source_keeps_bare_scores_and_duplicate_printed_contexts(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["94", "0", "94", "100", "50"]
    assert all(r["value_unit_text"] == "%" for r in result.tables["scorecard_metrics"])
    members = result.tables["scorecard_members"]
    assert members[0]["member_name"] == members[2]["member_name"] == "José Minor"
    assert members[0]["publisher_member_key"] != members[2]["publisher_member_key"]
    assert members[-1]["party"] == "E" and all(r["identifiers_json"] == "[]" for r in members)


def test_duplicate_publisher_topic_numbers_keep_distinct_occurrence_ids(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    house = [r for r in result.tables["scorecard_items"] if r["chamber_text"] == "House"]
    assert [r["publisher_item_id"] for r in house] == ["1.", "1."]
    assert [r["item_id"] for r in house] == ["House:topic:1", "House:topic:2"]
    assert house[0]["roll_number_text"] is None and house[0]["bill_citation_text"] is None
    assert {r["citation_text"] for r in json.loads(house[0]["references_json"]) if r["kind"] == "bill"} == {
        "H.R. 1",
        "H.R. 2",
    }
    participations = [r for r in result.tables["scorecard_metric_items"] if r["item_id"] == house[0]["item_id"]]
    assert [r["participation_id"] for r in participations] == ["House:1", "House:2"]


def test_blank_differs_from_absence_and_ineligibility_without_inferred_actions(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    cells = result.tables["scorecard_member_item_results"]
    blank = next(r for r in cells if r["result_text"] == "")
    assert blank["reason_text"] is None and blank["action_text"] is None
    assert next(r for r in cells if r["result_text"] == "?")["reason_text"] == "Did Not Vote"
    assert next(r for r in cells if r["result_text"] == "I")["reason_text"] == "Not In Office or Not Eligible to Vote"
    assert all(
        r["contribution_number"] is None and r["eligibility_text"] is None and r["adjustment_text"] is None
        for r in cells
    )


def test_end_notes_link_literal_reference_without_correcting_names_or_allocating_credit(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    note = json.loads(result.tables["scorecard_members"][0]["notes_text"])
    assert note["source_end_notes_reference_text"] == "2"
    assert note["source_end_note"]["source_note_number_text"] == "2."
    assert "Representative Typho" in note["source_end_note"]["source_note_text"]
    assert "/end_notes/0/record" in note["source_end_note"]["source_path"]
    assert ";observation=" not in note["source_end_note"]["source_path"]
    assert (
        result.tables["scorecard_members"][0]["notes_text"]
        == result.tables["scorecard_member_ratings"][0]["notes_text"]
    )
    assert all(r["adjustment_text"] is None for r in result.tables["scorecard_member_item_results"])


def test_explicit_named_grid_roll_does_not_invent_prose_roll_or_nomination_id(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    item = next(r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate")
    assert item["roll_number_text"] is None and item["bill_citation_text"] is None
    refs = json.loads(item["references_json"])
    assert len(refs) == 1 and refs[0]["roll_number_text"] == "184" and refs[0]["occurrence_id"] == "grid:1"


def test_ungridded_source_action_has_reference_without_fabricated_cell(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    item = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:topic:2")
    assert any(r["roll_number_text"] == "14" for r in json.loads(item["references_json"]) if r["kind"] == "roll_call")
    assert len([r for r in result.tables["scorecard_metric_items"] if r["item_id"] == item["item_id"]]) == 1


def test_list_selects_pinned_source_only(monkeypatch):
    editions, calls, retained = acquire(monkeypatch, list_source=True)
    assert editions == (reader._edition("2023"),) and len(calls) == 1 and not retained


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_unavailable_response_refuses_whole_scope(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [1, 2])
def test_changed_source_and_reread_refuse(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="complete reviewed original"):
        acquire(monkeypatch, source_change=lambda n, body: body + b"changed" if n == ordinal else body)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["members"].pop(),
        lambda d: d["topics"].pop(),
        lambda d: d["end_notes"].pop(),
        lambda d: d["members"][0]["record"].update(end_notes_text="99"),
        lambda d: d["members"][0]["record"].update(end_notes_text=None),
        lambda d: d["members"][0]["record"].update(score_text="94%"),
        lambda d: d["members"][0]["record"]["item_results"].update({"1": None}),
        lambda d: d["members"][0]["record"]["item_results"].pop("1"),
        lambda d: d["front"]["record"]["legend"][0].update(meaning_text="Opposed"),
        lambda d: d["topics"][1].update(source_topic_ordinal=1),
        lambda d: d["participations"][0].update(source_topic_ordinal=2),
        lambda d: d["participations"][0].update(roll_number_text="999"),
        lambda d: d["topics"][2]["record"]["actions"][0].update(title_text="Different nominee"),
        lambda d: d["members"][0]["evidence"].update(physical_pages=[10]),
    ],
)
def test_incomplete_or_semantically_changed_qualified_facts_refuse(monkeypatch, change):
    with pytest.raises(ScorecardSourceError, match="pinned complete reviewed edition"):
        acquire(monkeypatch, change=change)


def test_wrong_selected_edition_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="selection differs"):
        acquire(monkeypatch, edition=replace(reader._edition("2023"), edition_id="2022"))


def test_missing_observation_retention_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retention"):
        reader.acquire_scorecard(reader._edition("2023"), None)


def test_invalid_retention_receipt_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, retention_id="invalid")


def conflict_acquire(monkeypatch, wrong_roll=...):
    specs = deepcopy(reader.QUALIFIED_EDITIONS)
    title = "The Omnibus Funding Bill Roll Call Vote #412"
    specs["2023"]["source_asserted_links"]["Senate:7"] = {
        "title": title,
        "column_title": "Omnibus (421)",
        "prose_roll_number_text": "#412",
    }
    monkeypatch.setattr(reader, "QUALIFIED_EDITIONS", specs)

    def change(data):
        topic = data["topics"][2]["record"]
        topic["source_narrative_text"] = "Nomination source topic " + title + " January 1, 2023."
        topic["actions"][0]["title_text"] = title
        topic["actions"][0]["roll_number_text"] = "#412" if wrong_roll is ... else wrong_roll
        data["column_titles"]["Senate"][0] = "Omnibus (421)"
        data["participations"][-1].update(roll_number_text="421", column_title_text="Omnibus (421)")

    return acquire(monkeypatch, change=change)


def test_scoped_source_roll_conflict_keeps_both_original_occurrences(monkeypatch):
    result, _, _ = conflict_acquire(monkeypatch)
    item = next(r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate")
    assert item["roll_number_text"] == "412"
    refs = json.loads(item["references_json"])
    assert [(r["occurrence_id"], r["roll_number_text"]) for r in refs] == [("action:0", "412"), ("grid:1", "421")]
    assert refs[0]["citation_text"] == "#412" and refs[1]["citation_text"] == "Omnibus (421)"


@pytest.mark.parametrize("roll", ["#413", None])
def test_reviewed_title_does_not_allow_an_unreviewed_prose_roll(monkeypatch, roll):
    with pytest.raises(ScorecardSourceError, match="pinned complete reviewed edition"):
        conflict_acquire(monkeypatch, wrong_roll=roll)


def test_literal_sa_citation_is_amendment_without_inventing_a_canonical_scheme(monkeypatch):
    def change(data):
        data["topics"][0]["record"]["source_narrative_text"] += " SA 5185."

    result, _, _ = acquire(monkeypatch, change=change)
    item = result.tables["scorecard_items"][0]
    refs = json.loads(item["references_json"])
    amendment = next(r for r in refs if r["citation_text"] == "SA 5185")
    assert amendment["kind"] == "amendment" and amendment["amendment_citation_text"] == "SA 5185"
    assert item["amendment_citation_text"] == "SA 5185"
    assert not any("S.Amdt." in r["citation_text"] for r in refs)


def test_source_leading_zero_district_is_not_converted(monkeypatch):
    result, _, _ = acquire(monkeypatch, change=lambda data: data["members"][1]["record"].update(district_text="01"))
    assert result.tables["scorecard_members"][1]["district"] == "01"
