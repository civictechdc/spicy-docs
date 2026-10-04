"""Joint publisher symbols, exclusion statuses, literal citations and source pins."""

import json
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import peace_action_2010 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts(monkeypatch):
    monkeypatch.setattr(reader, "PAGE_MEMBERS", {2: 2, 11: 1})
    members = []
    for page, count in reader.PAGE_MEMBERS.items():
        chamber = "House" if page == 2 else "Senate"
        for ordinal in range(count):
            members.append(
                {
                    "chamber": chamber,
                    "record": {
                        "member_name_text": f"Synthetic {page}-{ordinal}",
                        "state_text": "SOURCE STATE",
                        "district_text": "10." if page == 2 else None,
                        "party_text": "D",
                        "score_text": "14%",
                        "notes_text": "Literal source label",
                        "results": dict.fromkeys(
                            (str(i) for i in range(1, len(reader.ITEM_ROLLS[chamber]) + 1)), "globe"
                        ),
                    },
                    "evidence": {"source_label": "pdf-2010-content", "physical_page": page, "source_ordinal": ordinal},
                }
            )
    members[0]["record"]["results"].update({"1": "S", "2": "P", "3": "NV", "4": "*", "5": "radiation"})
    items = []
    for chamber, rolls in reader.ITEM_ROLLS.items():
        for ordinal, roll in enumerate(rolls, 1):
            page = 2 if chamber == "House" else 10 if ordinal <= 7 else 11
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "ordinal": ordinal,
                        "title": "Native amendment title",
                        "description_text": "Literal source paragraph",
                        "outcome_text": "Failed, 31-62.",
                        "roll_number_text": roll,
                        "native_roll_citation_text": "RC # " + roll,
                        "native_header_text": "Literal original item header",
                        "publisher_position_glyph": "radiation",
                        "bill_citation_text": "Named source act" if ordinal == 7 else None,
                        "item_date_text": None,
                    },
                    "evidence": {
                        "source_label": "pdf-2010-content",
                        "physical_page": page,
                        "source_ordinal": ordinal - 1 if page != 11 else ordinal - 8,
                    },
                }
            )
    return {
        "format_version": "peace-action-2010-qualified-source-facts/1",
        "sources": {"pdf-2010-content": {"sha256": reader.SOURCE_SHA256, "page_count": 14}},
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {
                    "methodology_text": "Joint publishers' literal missed-vote exclusion and Speaker legend",
                    "scope_text": "Source legend",
                },
                "evidence": {"source_label": "pdf-2010-content", "physical_page": p},
            }
            for p in (2, 3, 12, 10, 14)
        ],
    }


def harness(monkeypatch, data, *, changed=False, status=200):
    source = b"%PDF-native-synthetic-joint-2010-record"
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(source).hexdigest())
    data["sources"]["pdf-2010-content"]["sha256"] = reader.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    reads, retained = [], []

    def fetch(url):
        reads.append(url)
        return CapturedBodyResponse(
            url,
            url,
            status,
            "application/pdf",
            "2026-10-04T00:00:00Z",
            source + b"changed" if changed and len(reads) == 2 else source,
        )

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    return (
        reader.PeaceAction2010Reader(asset, retain),
        ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())}),
        reads,
        retained,
    )


def test_every_literal_symbol_and_district_punctuation_survives(monkeypatch):
    data = facts(monkeypatch)
    instance, context, reads, retained = harness(monkeypatch, data)
    tables = instance.acquire_scorecard(reader.EDITION, context).tables
    validate_scorecard_bundle(tables)
    assert reads == [reader.URL, reader.URL] and len(retained) == 1
    assert len(tables["scorecard_members"]) == len(tables["scorecard_member_ratings"]) == 3
    assert len(tables["scorecard_member_item_results"]) == 30
    assert tables["scorecard_members"][0]["district"] == "10."
    assert tables["scorecard_member_ratings"][0]["value_text"] == "14%"
    assert tables["scorecard_member_ratings"][0]["value_number"] == "14"
    glyphs = tables["scorecard_member_item_results"]
    assert {r["result_text"] for r in glyphs} == {"S", "P", "NV", "*", "radiation", "globe"}
    assert all(r["action_text"] is None for r in glyphs)
    assert all(r["weight_number"] is None for r in tables["scorecard_metric_items"])
    assert all(r["session_text"] is None and r["item_date_text"] is None for r in tables["scorecard_items"])
    reference = json.loads(tables["scorecard_items"][0]["references_json"])[0]
    assert reference["citation_text"] == "RC # 98" and reference["roll_number_text"] == "98"
    assert any(r["bill_citation_text"] == "Named source act" for r in tables["scorecard_items"])


def test_member_and_item_identities_are_stable_with_fresh_observations(monkeypatch):
    data = facts(monkeypatch)
    instance, context, *_ = harness(monkeypatch, data)
    first = instance.acquire_scorecard(reader.EDITION, context).tables
    second = instance.acquire_scorecard(reader.EDITION, context).tables
    assert first["scorecard_items"][0]["source_path"] != second["scorecard_items"][0]["source_path"]
    for table, field in [("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")]:
        assert [r[field] for r in first[table]] == [r[field] for r in second[table]]


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-member",
        "duplicate-member",
        "missing-result",
        "unknown-result",
        "missing-item",
        "wrong-roll",
        "wrong-page",
        "invented-date",
        "missing-legend",
    ],
)
def test_incomplete_or_changed_semantic_shape_refuses(monkeypatch, mutation):
    data = facts(monkeypatch)
    if mutation == "missing-member":
        data["members"].pop()
    elif mutation == "duplicate-member":
        data["members"][1]["record"] = data["members"][0]["record"].copy()
    elif mutation == "missing-result":
        data["members"][0]["record"]["results"].pop("1")
    elif mutation == "unknown-result":
        data["members"][0]["record"]["results"]["1"] = "yes"
    elif mutation == "missing-item":
        data["items"].pop()
    elif mutation == "wrong-roll":
        data["items"][0]["record"]["roll_number_text"] = "999"
    elif mutation == "wrong-page":
        data["members"][0]["evidence"]["physical_page"] = 14
    elif mutation == "invented-date":
        data["items"][0]["record"]["item_date_text"] = "2010-01-01"
    else:
        data["methodology"].pop()
    instance, context, *_ = harness(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        instance.acquire_scorecard(reader.EDITION, context)


def test_source_drift_or_http_failure_refuses(monkeypatch):
    data = facts(monkeypatch)
    instance, context, *_ = harness(monkeypatch, data, changed=True)
    with pytest.raises(ScorecardSourceError, match="source pin"):
        instance.acquire_scorecard(reader.EDITION, context)
    instance, context, *_ = harness(monkeypatch, data, status=404)
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        instance.acquire_scorecard(reader.EDITION, context)


def test_unretained_or_changed_observations_refuse(monkeypatch):
    data = facts(monkeypatch)
    instance, context, *_ = harness(monkeypatch, data)
    instance = reader.PeaceAction2010Reader(instance.qualified_observations + b"changed", instance.retain_observations)
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        instance.acquire_scorecard(reader.EDITION, context)
    with pytest.raises(ScorecardSourceError, match="private retention"):
        reader.acquire_scorecard(reader.EDITION, context)
