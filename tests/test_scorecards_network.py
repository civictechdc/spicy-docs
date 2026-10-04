"""Complete PDF shape, literal conflicts, original symbols and refusal boundaries."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import network
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in network.PAGE_MEMBERS.items():
        chamber = "Senate" if page == 3 else "House"
        for ordinal in range(count):
            members.append(
                {
                    "chamber": chamber,
                    "record": {
                        "member_name_text": f"Synthetic {page}-{ordinal}",
                        "state_text": "SYNTHETIC STATE",
                        "district_text": None,
                        "party_text": "D",
                        "score_text": "73%",
                        "notes_text": "Printed synthetic label",
                        "results": dict.fromkeys((str(i) for i in range(1, 8 if chamber == "Senate" else 11)), "+"),
                    },
                    "evidence": {"source_label": "pdf-2025-content", "physical_page": page, "source_ordinal": ordinal},
                }
            )
    items = []
    for chamber, identities in network.ITEM_IDENTITIES.items():
        for ordinal, (bill, roll, position, date) in enumerate(identities, 1):
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "ordinal": ordinal,
                        "title": f"Synthetic {chamber} item {ordinal}",
                        "description_text": "Synthetic original description",
                        "outcome_text": "Synthetic original outcome",
                        "bill_citation_text": bill,
                        "roll_number_text": roll,
                        "publisher_position_text": position,
                        "item_date_text": date,
                        "notes_text": "",
                    },
                    "evidence": {
                        "source_label": "pdf-2025-content",
                        "physical_page": 2 if chamber == "Senate" else 4,
                        "source_ordinal": ordinal - 1,
                    },
                }
            )
    return {
        "format_version": "network-2025-qualified-source-facts/1",
        "sources": {"pdf-2025-content": {"sha256": network.SOURCE_SHA256, "page_count": 9}},
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {"methodology_text": "Synthetic original legend", "scope_text": "explicit legend"},
                "evidence": {"physical_page": page},
            }
            for page in (1, 3, 6)
        ],
    }


def harness(monkeypatch, data):
    source = b"%PDF synthetic original NETWORK record"
    monkeypatch.setattr(network, "SOURCE_SHA256", sha256(source).hexdigest())
    data["sources"]["pdf-2025-content"]["sha256"] = network.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(network, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    index = (
        f'<html><head><link rel="canonical" href="{network.INDEX}"></head>'
        f'<body><h1></h1><h1>NETWORK’s 2025 Voting Record</h1><a href="{network.URL}">Download</a></body></html>'
    ).encode()
    reads, retained = [], []

    def fetch(url):
        reads.append(url)
        return CapturedBodyResponse(
            url,
            url,
            200,
            "text/html" if url == network.INDEX else "application/pdf",
            "2026-10-04T00:00:00Z",
            index if url == network.INDEX else source,
        )

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(fetch, lambda response, **kwargs: {"capture_id": str(uuid4())})
    return network.NETWORKReader(asset, retain), context, reads, retained


def test_every_published_rating_and_glyph_survives_without_score_or_vote_conversion(monkeypatch):
    data = facts()
    data["members"][0]["record"].update(score_text="N/A")
    data["members"][1]["record"].update(score_text="NV")
    data["members"][2]["record"]["results"].update({"1": "–", "2": "o", "3": "|"})
    reader, context, reads, retained = harness(monkeypatch, data)
    result = reader.acquire_scorecard(network.EDITION, context)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 546
    assert len(result.tables["scorecard_member_ratings"]) == 546
    assert len(result.tables["scorecard_member_item_results"]) == 5160
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == network.TOKENS
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"][:3]] == ["N/A", "NV", "73%"]
    assert all(r["value_number"] is None for r in result.tables["scorecard_member_ratings"][:2])
    assert all(r["weight_number"] is None and r["weight_text"] is None for r in result.tables["scorecard_metric_items"])
    assert reads == [network.INDEX, network.URL, network.URL, network.INDEX]
    assert len(retained) == 1


def test_source_identity_labels_and_only_explicit_district_are_preserved(monkeypatch):
    data = facts()
    data["members"][100]["record"].update(
        member_name_text="Moylan",
        state_text="GUAM",
        party_text="R",
        notes_text="Printed member label: Moylan (R–GU)",
        score_text="NV",
    )
    data["members"][101]["record"].update(
        member_name_text="Beyer",
        state_text="VIRGINIA",
        party_text="D",
        district_text="8",
        notes_text="Printed member label: Beyer (D–VA–8)",
    )
    reader, context, *_ = harness(monkeypatch, data)
    first = reader.acquire_scorecard(network.EDITION, context).tables
    second = reader.acquire_scorecard(network.EDITION, context).tables
    assert [(r["publisher_member_key"], r["member_name"]) for r in first["scorecard_members"]] == [
        (r["publisher_member_key"], r["member_name"]) for r in second["scorecard_members"]
    ]
    assert first["scorecard_members"][100]["notes_text"] == "Printed member label: Moylan (R–GU)"
    assert first["scorecard_members"][101]["district"] == "8"
    assert sum(r["district"] is not None for r in first["scorecard_members"]) == 1


def test_conflicting_source_dates_and_rolls_are_available_for_downstream_resolution(monkeypatch):
    data = facts()
    data["items"][2]["record"]["outcome_text"] = "Passed Senate on February 13, 2025, by Unanimous Consent"
    reader, context, *_ = harness(monkeypatch, data)
    rows = reader.acquire_scorecard(network.EDITION, context).tables
    assert rows["scorecard_items"][0]["item_date_text"] == "July 1, 2025"
    assert rows["scorecard_items"][2]["roll_number_text"] == "104"
    house_take_it_down = rows["scorecard_items"][10]
    assert house_take_it_down["item_date_text"] == "April 2025, 2025"
    assert any("by Unanimous Consent" in r["methodology_text"] for r in rows["scorecard_methodologies"])
    references = json.loads(house_take_it_down["references_json"])
    assert {r["citation_text"] for r in references} == {"S.146", "104"}
    assert all(r["session_text"] == "1st Session" for r in references)


@pytest.mark.parametrize(
    "change",
    [
        "missing_member",
        "duplicate_member",
        "wrong_chamber",
        "missing_glyph",
        "collapsed_glyph",
        "missing_item",
        "changed_roll",
        "repaired_date",
        "missing_legend",
    ],
)
def test_incomplete_or_repaired_qualified_facts_refuse(change):
    data = facts()
    if change == "missing_member":
        data["members"].pop()
    elif change == "duplicate_member":
        data["members"][1] = deepcopy(data["members"][0])
    elif change == "wrong_chamber":
        data["members"][0]["chamber"] = "House"
    elif change == "missing_glyph":
        data["members"][0]["record"]["results"].pop("1")
    elif change == "collapsed_glyph":
        data["members"][0]["record"]["results"]["1"] = "not_voting_or_inactive"
    elif change == "missing_item":
        data["items"].pop()
    elif change == "changed_roll":
        data["items"][2]["record"]["roll_number_text"] = None
    elif change == "repaired_date":
        data["items"][10]["record"]["item_date_text"] = "April 28, 2025"
    else:
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified 2025 PDF shape"):
        network._facts(data)


def test_source_link_drift_and_http_failure_refuse_without_a_new_snapshot(monkeypatch):
    reader, context, *_ = harness(monkeypatch, facts())
    accepted = reader.acquire_scorecard(network.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "text/html", "2026-10-04T00:00:00Z", b"login")
    with pytest.raises(ScorecardSourceError, match="no longer identifies"):
        reader.list_scorecards(context)
    with pytest.raises(ScorecardSourceError, match="no longer identifies"):
        reader.acquire_scorecard(network.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 404, "text/html", "2026-10-04T00:00:00Z", b"missing")
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(network.EDITION, context)
    assert accepted.tables["scorecard_snapshots"][0]["completeness_status"] == "complete"


def test_changed_pdf_end_refuses_complete_update_after_retaining_observation(monkeypatch):
    reader, context, _, retained = harness(monkeypatch, facts())
    original = context.fetch
    pdf_reads = 0

    def fetch(url):
        nonlocal pdf_reads
        response = original(url)
        if url == network.URL:
            pdf_reads += 1
            if pdf_reads == 2:
                return CapturedBodyResponse(url, url, 200, "application/pdf", response.observed_at, b"changed PDF")
        return response

    context.fetch = fetch
    with pytest.raises(ScorecardSourceError, match="changed during"):
        reader.acquire_scorecard(network.EDITION, context)
    assert len(retained) == 1
