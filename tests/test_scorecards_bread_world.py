"""Bread's native glyphs, partial-Congress period and complete report admission."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import bread_world as bread
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in bread.PAGE_MEMBERS.items():
        chamber = "Senate" if page < 6 else "House"
        item_count = 10 if chamber == "Senate" else 13
        for i in range(count):
            record = {
                "member_name_text": f"Synthetic {page}-{i}",
                "state_text": "AK",
                "district_text": None if chamber == "Senate" else "AL",
                "party_text": "I",
                "score_text": "89%",
                "results": {str(n): "NA" if n == 1 else "+" if n == 2 else "-" for n in range(1, item_count + 1)},
            }
            region = "AK" if chamber == "Senate" else "AK-AL"
            members.append(
                {
                    "physical_page": page,
                    "chamber_text": chamber,
                    "row_ordinal": i + 1,
                    "record": record,
                    "raw_authored_line": f"{region} {record['member_name_text']} (I) "
                    + " ".join(record["results"].values())
                    + " 89%",
                }
            )
    items = []
    for chamber, pages in bread.ITEM_PAGES.items():
        for page, ordinals in pages.items():
            for ordinal in ordinals:
                items.append(
                    {
                        "physical_page": page,
                        "chamber_text": chamber,
                        "record": {
                            "ordinal": ordinal,
                            "title_text": f"Synthetic {chamber} {ordinal}",
                            "native_chart_header_text": "Amdt 960",
                            "native_paragraph_text": "Native literal paragraph\nincluding a source line break.",
                            "source_narrative_title_text": "The Synthetic Amendment",
                            "publisher_position_text": "Bread for the World opposed the amendment.",
                            "bill_citations": ["S.954", "S.954"],
                            "amendment_citations": ["#960"],
                            "outcome_text": "It failed 36-60.",
                        },
                    }
                )
    return {
        "format_version": "bread-world-qualified-source-facts/1",
        "source_sha256": bread.SOURCE_SHA256,
        "source_page_count": 20,
        "members": members,
        "items": items,
        "context_pages": [{"physical_page": p, "native_text": f"Source context {p}"} for p in [1, 2, 6, 7, 20]],
    }


def acquire(monkeypatch, *, statuses=(200, 200), bodies=None, retention=True, asset_suffix=b""):
    source = b"%PDF-1.7 synthetic bounded Bread fixture\n%%EOF"
    monkeypatch.setattr(bread, "SOURCE_SHA256", sha256(source).hexdigest())
    data = facts()
    asset = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(bread, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, captures, retained = [], [], []

    def fetch(url):
        index = len(calls)
        calls.append(url)
        body = bodies[index] if bodies is not None else source
        return CapturedBodyResponse(url, url, statuses[index], "application/pdf", "2026-10-04T00:00:00Z", body)

    def capture(response, **kwargs):
        identity = str(uuid4())
        captures.append(identity)
        return {"capture_id": identity}

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(fetch, capture)
    reader = bread.BreadWorldReader(asset + asset_suffix, retain if retention else None)
    return reader.acquire_scorecard(bread.EDITION, context), calls, captures, retained


def test_whole_source_keeps_literal_native_values_and_combined_na(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [bread.URL, bread.URL]
    assert len(captures) == len(set(captures)) == 2
    assert len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 539
    assert len(result.tables["scorecard_member_ratings"]) == 539
    assert len(result.tables["scorecard_member_item_results"]) == 6707
    assert len(result.tables["scorecard_items"]) == 23
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"89%"}
    assert {r["value_number"] for r in result.tables["scorecard_member_ratings"]} == {"89"}
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"+", "-", "N/A"}
    na = next(r for r in result.tables["scorecard_member_item_results"] if r["result_text"] == "N/A")
    assert na["reason_text"] == "not a member or did not vote"
    assert na["action_text"] is na["eligibility_text"] is None
    member = result.tables["scorecard_members"][0]
    assert " NA + - " in json.loads(member["notes_text"])["raw_authored_line"]
    house = next(r for r in result.tables["scorecard_members"] if r["chamber_text"] == "House")
    assert house["district"] == "AL"
    assert member["district"] is None
    assert house["publisher_member_id"] is house["identifiers_json"] is None
    item = result.tables["scorecard_items"][0]
    assert item["roll_number_text"] is item["session_text"] is item["item_date_text"] is None
    assert item["amendment_citation_text"] == "#960"
    assert [r["citation_text"] for r in json.loads(item["references_json"])] == ["S.954", "S.954", "#960"]
    participation = result.tables["scorecard_metric_items"][0]
    method = next(
        r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == participation["methodology_id"]
    )
    assert "\n" in json.loads(method["methodology_text"])["native_paragraph_text"]
    assert item["publisher_position_text"] == "Bread for the World opposed the amendment."
    assert result.tables["scorecards"][0]["timespan_text"] == "from January 2013 to July 2014"
    assert result.tables["scorecard_metrics"][0]["scale_text"] == bread.SCALE
    roles = json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])
    assert [r["role"] for r in roles] == ["primary", "corroboration"]


@pytest.mark.parametrize(
    "mutation",
    [
        "member",
        "at_large",
        "duplicate",
        "page",
        "row_ordinal",
        "raw_cell",
        "token",
        "grade",
        "overscore",
        "item",
        "item_order",
        "context",
        "position",
    ],
)
def test_incomplete_or_changed_source_shape_refuses(mutation):
    data = facts()
    if mutation == "member":
        data["members"].pop()
    elif mutation == "at_large":
        data["members"][100]["record"]["district_text"] = "00AL"
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "page":
        data["members"][0]["physical_page"] = 7
    elif mutation == "row_ordinal":
        data["members"][0]["row_ordinal"] = 2
    elif mutation == "raw_cell":
        data["members"][0]["raw_authored_line"] += " altered"
    elif mutation == "token":
        data["members"][0]["record"]["results"]["1"] = "not voting"
    elif mutation in {"grade", "overscore"}:
        data["members"][0]["record"]["score_text"] = "A+" if mutation == "grade" else "101%"
    elif mutation == "item":
        data["items"].pop()
    elif mutation == "item_order":
        data["items"][0], data["items"][1] = data["items"][1], data["items"][0]
    elif mutation == "context":
        data["context_pages"].pop()
    else:
        data["items"][0]["record"]["publisher_position_text"] = "Nay"
    with pytest.raises(ScorecardSourceError, match="complete qualified source shape"):
        bread._facts(data)


@pytest.mark.parametrize("status", [404, 500])
def test_failed_reread_refuses_instead_of_zero_source(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        acquire(monkeypatch, statuses=(200, status))


def test_empty_reread_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="empty"):
        acquire(monkeypatch, bodies=(b"%PDF-1.7 synthetic bounded Bread fixture\n%%EOF", b""))


def test_changed_complete_pdf_refuses_requalification(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="requalification"):
        acquire(monkeypatch, bodies=(b"%PDF-1.7 synthetic bounded Bread fixture\n%%EOF", b"%PDF-1.7 changed\n%%EOF"))


def test_changed_private_observations_refuse(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="observations.*changed|observation.*pin"):
        acquire(monkeypatch, asset_suffix=b" ")


def test_unreviewed_acquisition_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="reviewed private"):
        acquire(monkeypatch, retention=False)


def test_stable_source_keys_survive_fresh_observation_ids(monkeypatch):
    left, *_ = acquire(monkeypatch)
    right, *_ = acquire(monkeypatch)
    assert left.snapshot_id != right.snapshot_id
    for table, identity in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert [r[identity] for r in left.tables[table]] == [r[identity] for r in right.tables[table]]
