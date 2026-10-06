"""Bounded invented printed-index observations and source/refusal boundaries."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import ADAPTER_PUBLISHERS, get_adapter
from spicy_docs.sources.scorecards import new_american_print as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7\nInvented selected index\n%%EOF"
MAGAZINE = b"%PDF-1.7\nInvented matching magazine\n%%EOF"


def test_factory_keeps_existing_publisher_identity():
    assert get_adapter("new_american_print") is reader
    assert ADAPTER_PUBLISHERS["new_american_print"] == "new_american"
    assert reader.EDITION.publisher_id == "new_american"


def fixture():
    chambers = {}
    for chamber, page in [("House", 2), ("Senate", 9)]:
        members = []
        for n in range(50):
            role = ": Speaker" if chamber == "House" and n == 0 else None
            district = str(n + 1) if chamber == "House" else None
            caption = (district + " " if district else "") + "Invented Same (I)" + (role or "")
            members.append(
                {
                    "source_path": f"PDF/page[{page}]/block[{n}]/line[1]",
                    "state_source_path": f"PDF/page[{page}]/block[{n}]/line[0]",
                    "state": "Invented State " + str(n),
                    "district": district,
                    "member_name": "Invented Same",
                    "party": "I",
                    "role": role,
                    "member_label": caption,
                    "ratings": ["" if n == 0 else "73", "55%"],
                    "results": ["+", "-", "?", "P", "+", "-", "+", "-", "?", "P"],
                }
            )
        items = []
        for ordinal in reader.ITEMS:
            text = f"Invented Action. On June 5, 2008 (Roll Call {ordinal}). We have assigned pluses to the “nays”."
            items.append(
                {
                    "ordinal": ordinal,
                    "title": "Invented Action.",
                    "description": text,
                    "description_parts": [{"text": text, "source_path": "PDF/page[1]/block[3]"}],
                    "source_paths": ["PDF/page[1]/block[3]"],
                    "rolls": [ordinal],
                    "dates": ["June 5, 2008"],
                    "position": "nays",
                    "bills": [],
                    "bill_paths": [],
                    "date_source_path": "PDF/page[1]/block[3]",
                    "roll_source_path": "PDF/page[1]/block[3]",
                    "position_source_path": "PDF/page[1]/block[3]",
                    "item_references": [],
                }
            )
        chambers[chamber] = {"members": members, "items": items}
    return {
        "source_sha256": sha256(PDF).hexdigest(),
        "corroboration_sha256": sha256(MAGAZINE).hexdigest(),
        "title": reader.EDITION.title,
        "publication_date_text": "October 27, 2008",
        "congress_text": "110",
        "session_text": None,
        "standalone_legal_imprint": None,
        "chambers": chambers,
        "contexts": [
            {
                "source": "imprint",
                "kind": "source-time imprint",
                "text": "Invented corporation, a wholly owned subsidiary of the named society.",
                "source_path": "PDF/page[7]/block[1]",
            },
            {
                "source": "index",
                "kind": "explicit vacant House district row",
                "source_path": "PDF/page[6]/block[14]/line[143]",
                "text": json.dumps(
                    {
                        "native_row_label": "\t11\t Vacant\t",
                        "chamber_text": "House",
                        "state_heading_text": "Ohio",
                        "rating_slots": ["", ""],
                        "result_slots": [""] * 10,
                    }
                ),
            },
        ],
    }


def pin(monkeypatch, data):
    body = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(reader, "FACTS_SHA256", sha256(body).hexdigest())
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(PDF).hexdigest())
    monkeypatch.setattr(reader, "IMPRINT_SHA256", sha256(MAGAZINE).hexdigest())
    monkeypatch.setattr(reader, "COUNTS", {"House": 50, "Senate": 50})
    monkeypatch.setattr(reader, "PAGE_COUNTS", {2: 50, 9: 50})
    return body


def context(*, change=None, policy="hash_only"):
    calls, captured = [], []

    def fetch(url):
        calls.append(url)
        response = {
            "requested_url": url,
            "resolved_url": url,
            "status_code": 200,
            "content_type": "application/pdf",
            "observed_at": "2026-10-05T00:00:00Z",
            "body": PDF if url == reader.SOURCE_URL else MAGAZINE,
        }
        if change is not None:
            change(response, len(calls))
        return CapturedBodyResponse(**response)

    def capture(response, **kwargs):
        captured.append(response)
        return {"capture_id": str(uuid4())}

    return ScorecardContext(fetch, capture, evidence_policy=policy), calls, captured


def acquire(monkeypatch, *, data=None, change=None, policy="hash_only", retain=None):
    body = pin(monkeypatch, fixture() if data is None else data)
    ctx, calls, captures = context(change=change, policy=policy)
    result = reader.PrintedFreedomIndexReader(
        body, retain or (lambda *a, **k: {"observation_id": str(uuid4())})
    ).acquire_scorecard(reader.EDITION, ctx)
    return result, calls, captures


@pytest.mark.parametrize("policy", ["hash_only", "metadata_only", "full"])
def test_named_print_scope_preserves_literal_results_scores_roles_and_unknowns(monkeypatch, policy):
    result, calls, captures = acquire(monkeypatch, policy=policy)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.SOURCE_URL, reader.IMPRINT_URL, reader.SOURCE_URL]
    assert len(captures) == 3
    members = result.tables["scorecard_members"]
    assert len(members) == 100 and len({m["publisher_member_key"] for m in members}) == 100
    assert {m["member_name"] for m in members} == {"Invented Same"}
    assert all(m["publisher_member_id"] is None for m in members)
    assert "Speaker" in members[0]["notes_text"]
    assert all(m["district"] is None for m in members[50:])
    assert len(result.tables["scorecard_member_item_results"]) == 1000
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"+", "-", "?", "P"}
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    ratings = result.tables["scorecard_member_ratings"]
    assert ratings[0]["value_text"] == "" and ratings[0]["value_number"] is None
    assert ratings[1]["value_text"] == "55%" and ratings[1]["value_number"] == "55"
    assert {m["period_text"] for m in result.tables["scorecard_metrics"]} == {"31-40", "1-40"}
    assert len(result.tables["scorecard_metric_items"]) == 20  # Cumulative votes 1-30 are not invented.
    assert all(i["session_text"] is None for i in result.tables["scorecard_items"])
    assert result.tables["scorecards"][0]["published_at_text"] == "October 27, 2008"
    assert not any("Invented matching magazine" in str(row) for rows in result.tables.values() for row in rows)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d.update(session_text="2"),
        lambda d: d.update(standalone_legal_imprint="Invented corporation"),
        lambda d: d["chambers"]["House"]["members"].pop(),
        lambda d: d["chambers"]["Senate"]["members"][1].update(
            source_path=d["chambers"]["Senate"]["members"][0]["source_path"]
        ),
        lambda d: d["chambers"]["House"]["members"][0]["results"].pop(),
        lambda d: d["chambers"]["House"]["members"][0]["results"].__setitem__(0, "Primitive"),
        lambda d: d["chambers"]["House"]["members"][0]["ratings"].__setitem__(0, "N/A"),
        lambda d: d["chambers"]["House"]["members"][0].update(role=None),
        lambda d: d["chambers"]["Senate"]["members"][0].update(district="1"),
        lambda d: d["chambers"]["House"]["items"][0].update(rolls=["999"]),
        lambda d: d["chambers"]["House"]["items"].reverse(),
        lambda d: d["contexts"].clear(),
    ],
)
def test_changed_semantics_refuse_even_with_a_rebound_synthetic_pin(monkeypatch, mutation):
    data = deepcopy(fixture())
    mutation(data)
    body = pin(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="complete reviewed edition"):
        reader._facts(body)


@pytest.mark.parametrize(
    "ordinal,field,value",
    [
        (1, "body", b"<html>error</html>"),
        (1, "status_code", 403),
        (2, "body", PDF),
        (2, "resolved_url", "https://thenewamerican.com/error.pdf"),
        (3, "body", PDF.replace(b"selected", b"changed")),
        (3, "content_type", "text/html"),
    ],
)
def test_original_imprint_and_reread_drift_refuse(monkeypatch, ordinal, field, value):
    def change(response, number):
        if number == ordinal:
            response[field] = value

    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, change=change)


def test_unreviewed_asset_and_edition_refuse_before_acquisition(monkeypatch):
    body = pin(monkeypatch, fixture())
    ctx, calls, _ = context()
    with pytest.raises(ScorecardSourceError, match="exact private"):
        reader.PrintedFreedomIndexReader(body + b" ", lambda: None).list_scorecards(ctx)
    with pytest.raises(ScorecardSourceError, match="named edition"):
        reader.acquire_scorecard(
            replace(reader.EDITION, edition_id="report:14"),
            ctx,
            qualified_observations=body,
            retain_observations=lambda: None,
        )
    assert not calls


def test_wrapped_resolution_occurrences_and_context_link_keep_literal_text_and_paths(monkeypatch):
    data = fixture()
    item = data["chambers"]["Senate"]["items"][0]
    citations = ["Senate \nConcurrent Resolution 70", "Sen-\nate Con. Res. 70"]
    first, position = item["description"].split("We have assigned", 1)
    first += "\n" + "; ".join(citations) + "; House vote #31.\n"
    position = "We have assigned" + position
    item["description"] = first + position
    item.update(
        bills=citations,
        bill_paths=["PDF/page[1]/block[3]"] * 2,
        item_references=[{"citation_text": "House vote #31", "source_path": "PDF/page[1]/block[3]"}],
        source_paths=["PDF/page[1]/block[3]", "PDF/page[3]/block[4]"],
        position_source_path="PDF/page[3]/block[4]",
    )
    item["description_parts"] = [
        {"text": first, "source_path": "PDF/page[1]/block[3]"},
        {"text": position, "source_path": "PDF/page[3]/block[4]"},
    ]
    result, _, _ = acquire(monkeypatch, data=data)
    row = next(
        r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate" and r["publisher_item_id"] == "31"
    )
    references = json.loads(row["references_json"])
    assert [r["citation_text"] for r in references] == [*citations, "House vote #31"]
    assert [r["kind"] for r in references] == ["bill_citation", "bill_citation", "publisher_item_citation"]
    assert all("PDF/page[1]/block[3]" in r["source_path"] for r in references)
    assert row["position_source_path"].endswith("PDF/page[3]/block[4]")


def test_wrapped_roll_locator_cites_numeric_block_and_refuses_label_only_block(monkeypatch):
    data = fixture()
    item = data["chambers"]["House"]["items"][-1]
    label = "Invented Action. On June 5, 2008 (Roll Call \n"
    digits = "681). We have assigned pluses to the “nays”."
    item.update(
        description=label + digits,
        rolls=["681"],
        description_parts=[
            {"text": label, "source_path": "PDF/page[5]/block[7]"},
            {"text": digits, "source_path": "PDF/page[5]/block[8]"},
        ],
        source_paths=["PDF/page[5]/block[7]", "PDF/page[5]/block[8]"],
        date_source_path="PDF/page[5]/block[7]",
        roll_source_path="PDF/page[5]/block[8]",
        position_source_path="PDF/page[5]/block[8]",
    )
    assert item["rolls"][0] not in label and item["rolls"][0] in digits
    result, _, _ = acquire(monkeypatch, data=data)
    narrative = next(r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == "print:House:40")
    assert json.loads(narrative["disclosure_status"])["literal_roll_source_path"] == "PDF/page[5]/block[8]"
    item["roll_source_path"] = "PDF/page[5]/block[7]"
    body = pin(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="complete reviewed edition"):
        reader._facts(body)


def test_vacant_district_preserves_native_caption_and_empty_slots_without_a_member(monkeypatch):
    data = fixture()
    result, _, _ = acquire(monkeypatch, data=data)
    vacancy = next(
        r
        for r in result.tables["scorecard_methodologies"]
        if r["disclosure_status"] == "explicit vacant House district row"
    )
    literal = json.loads(vacancy["methodology_text"])
    assert literal["native_row_label"] == "\t11\t Vacant\t"
    assert literal["rating_slots"] == ["", ""] and literal["result_slots"] == [""] * 10
    assert vacancy["source_path"].endswith("PDF/page[6]/block[14]/line[143]")
    assert len(result.tables["scorecard_members"]) == 100
    assert all(m["member_name"] != "Vacant" for m in result.tables["scorecard_members"])
    assert len(result.tables["scorecard_member_ratings"]) == 200
    assert len(result.tables["scorecard_member_item_results"]) == 1000
    data["contexts"].pop()
    body = pin(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="complete reviewed edition"):
        reader._facts(body)


def test_private_retention_refusal_does_not_echo_asset_or_path(monkeypatch):
    def refuse(*args, **kwargs):
        raise RuntimeError("private pathname and source bytes must stay private")

    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(monkeypatch, retain=refuse)
    assert "pathname" not in str(error.value)
