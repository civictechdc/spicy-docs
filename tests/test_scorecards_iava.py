"""IAVA's grade/point/status distinctions and complete source admission."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import iava
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members, indices = [], []
    by_chamber = {"House": [], "Senate": []}
    for page, count in iava.PAGE_MEMBERS.items():
        chamber = "House" if page < 24 else "Senate"
        for n in range(1, count + 1):
            r = {
                "state_text": "ALABAMA" if chamber == "House" else "AL",
                "district_text": str(n) if chamber == "House" else None,
                "member_name_text": f"Synthetic-{page}-{n}",
                "grade_text": "B",
                "cosponsor_points_text": "0",
                "vote_results": ["1", "0", "A", "*", "S"] + ["1"] * (8 if chamber == "House" else 4),
                "total_text": "10" if chamber == "House" else "8",
            }
            if page == 10 and n == 1:
                r.update(grade_text="A+", total_text="15", cosponsor_points_text="2")
            if page == 10 and n == 2:
                r.update(grade_text="S", total_text="S")
            if page in (17, 27) and n == 1:
                r.update(
                    state_text="MISSISSIPPI" if chamber == "House" else "MS",
                    district_text=None,
                    member_name_text="Wicker1" if chamber == "House" else "Wicker",
                    grade_text="INC",
                    total_text="INC",
                )
            raw = " ".join(
                [
                    p
                    for p in (
                        r["district_text"],
                        r["member_name_text"],
                        r["grade_text"],
                        r["cosponsor_points_text"],
                        *r["vote_results"],
                        r["total_text"],
                    )
                    if p is not None
                ]
            )
            if page == 26 and n == 1:
                raw = r["state_text"] + " " + raw
            entry = {
                "physical_page": page,
                "chamber_text": chamber,
                "row_ordinal": n,
                "record": r,
                "raw_authored_line": raw,
            }
            members.append(entry)
            by_chamber[chamber].append(entry)
    offsets = {"House": 0, "Senate": 0}
    for (page, chamber), count in iava.INDEX_COUNTS.items():
        for n in range(1, count + 1):
            grid = by_chamber[chamber][offsets[chamber]]["record"]
            offsets[chamber] += 1
            r = {
                "veteran_glyph_text": "★" if n == 1 else None,
                "last_name_text": "Wicker" if grid["member_name_text"] == "Wicker1" else grid["member_name_text"],
                "footnote_text": "1" if grid["member_name_text"] == "Wicker1" else None,
                "first_name_text": "Roger"
                if grid["member_name_text"].startswith("Wicker")
                else f"First-{offsets[chamber]}",
                "state_text": iava.STATE_CODES[grid["state_text"]] if chamber == "House" else grid["state_text"],
                "district_text": grid["district_text"],
                "grade_text": grid["grade_text"],
            }
            indices.append(
                {
                    "physical_page": page,
                    "chamber_text": chamber,
                    "row_ordinal": n,
                    "record": r,
                    "raw_authored_fields": [
                        r[f]
                        for f in [
                            "veteran_glyph_text",
                            "last_name_text",
                            "footnote_text",
                            "first_name_text",
                            "state_text",
                            "district_text",
                            "grade_text",
                        ]
                    ],
                }
            )
    items = []
    for chamber, pages in iava.ITEM_PAGES.items():
        for page, nums in pages.items():
            for n in nums:
                r = {
                    "ordinal": n,
                    "native_ordinal_text": str(n),
                    "title_text": f"Synthetic {chamber} {n}",
                    "native_title_text": f"Synthetic {chamber} {n}",
                    "publisher_position_text": "IAVA Action Opposed" if n == 10 else "IAVA Action Supported",
                    "item_date_text": "May 22, 2008",
                    "vote_year_text": "2008",
                    "chamber_text": chamber,
                    "roll_number_text": str(n),
                    "paragraph_pages": [page] + ([page + 1] if chamber == "House" and n in (8, 10) else []),
                    "native_paragraph_text": f"{n}. Synthetic {chamber} {n}\nIAVA Action Supported\nMay 22, 2008: 2008 {chamber} Vote #{n}\nLiteral source paragraph.",
                }
                items.append({"physical_page": page, "chamber_text": chamber, "record": r})
    contexts = [{"physical_page": p, "native_authored_text": f"Source context page{p}"} for p in range(1, 41)]
    contexts[36]["native_authored_text"] = (
        "Source context\n1 Roger Wicker, source footnote\nwith a preserved line wrap."
    )
    return {
        "format_version": "iava-2008-qualified-source-facts/1",
        "source_sha256": iava.SOURCE_SHA256,
        "source_page_count": 40,
        "members": members,
        "index_members": indices,
        "items": items,
        "context_pages": contexts,
    }


def acquire(monkeypatch, *, statuses=(200, 200), bodies=None, suffix=b"", retain=True):
    original = b"%PDF-1.7 synthetic bounded IAVA fixture\n%%EOF"
    monkeypatch.setattr(iava, "SOURCE_SHA256", sha256(original).hexdigest())
    data = facts()
    asset = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(iava, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, captures, retained = [], [], []

    def fetch(url):
        n = len(calls)
        calls.append(url)
        return CapturedBodyResponse(
            url,
            url,
            statuses[n],
            "application/pdf",
            "2026-10-04T00:00:00Z",
            bodies[n] if bodies is not None else original,
        )

    def capture(response, **kwargs):
        identity = str(uuid4())
        captures.append(identity)
        return {"capture_id": identity}

    def retention(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(fetch, capture)
    if retain:
        result = iava.IAVAReader(asset + suffix, retention).acquire_scorecard(iava.EDITION, context)
    else:
        result = iava.acquire_scorecard(iava.EDITION, context, qualified_observations=asset + suffix)
    return result, calls, captures, retained


def test_complete_report_keeps_grade_points_and_native_glyphs(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [iava.URL, iava.URL]
    assert len(set(captures)) == 2 and len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 549
    assert len(result.tables["scorecard_member_ratings"]) == 1098
    assert len(result.tables["scorecard_items"]) == 24
    assert len(result.tables["scorecard_member_item_results"]) == 7278
    assert len(result.tables["scorecard_metrics"]) == 4
    grade = next(
        r
        for r in result.tables["scorecard_member_ratings"]
        if r["metric_id"] == "House:grade" and r["value_text"] == "A+"
    )
    points = next(
        r
        for r in result.tables["scorecard_member_ratings"]
        if r["publisher_member_key"] == grade["publisher_member_key"] and r["metric_id"] == "House:points"
    )
    assert grade["value_number"] is None and points["value_text"] == points["value_number"] == "15"
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"1", "0", "2", "A", "*", "S"}
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    assert all(
        r["publisher_member_id"] is r["identifiers_json"] is r["party"] is None
        for r in result.tables["scorecard_members"]
    )
    assert all(r["source_url"] == iava.URL for rows in result.tables.values() for r in rows)


def test_partial_terms_chamber_change_blanks_and_star_survive(monkeypatch):
    result, _, _, _ = acquire(monkeypatch)
    wicker = [r for r in result.tables["scorecard_members"] if r["member_name"] == "Roger Wicker"]
    assert len(wicker) == 2 and {r["chamber_text"] for r in wicker} == {"House", "Senate"}
    assert all(r["district"] is None for r in wicker)
    house = next(r for r in wicker if r["chamber_text"] == "House")
    notes = json.loads(house["notes_text"])
    assert notes["native_grid_fields"]["member_name_text"] == "Wicker1"
    assert notes["native_index_fields"]["last_name_text"] == "Wicker"
    assert notes["native_index_fields"]["footnote_text"] == "1"
    assert "1 Roger Wicker," in notes["source_footnotes"][1]["native_text"]
    assert all(
        r["value_status_text"] == r["value_text"] == "INC" and r["value_number"] is None
        for r in result.tables["scorecard_member_ratings"]
        if r["publisher_member_key"] == house["publisher_member_key"]
    )
    assert any(
        json.loads(r["notes_text"])["native_index_fields"]["veteran_glyph_text"] == "★"
        for r in result.tables["scorecard_members"]
    )
    assert any(
        json.loads(r["notes_text"])["native_index_fields"]["veteran_glyph_text"] is None
        for r in result.tables["scorecard_members"]
    )
    assert any(r["value_text"] == r["value_status_text"] == "S" for r in result.tables["scorecard_member_ratings"])


def test_bonus_is_bill_participation_without_invented_roll_or_action(monkeypatch):
    result, _, _, _ = acquire(monkeypatch)
    bonus = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:cosponsor")
    assert bonus["bill_citation_text"] == "House bill 5740"
    assert bonus["roll_number_text"] is bonus["session_text"] is bonus["item_date_text"] is None
    rule = next(r for r in result.tables["scorecard_metric_items"] if r["item_id"] == bonus["item_id"])
    assert rule["weight_text"] == "two additional points" and rule["weight_number"] == "2"
    assert rule["contribution_rule_text"] == iava.BONUS_RULE
    cell = next(
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["item_id"] == bonus["item_id"] and r["result_text"] == "2"
    )
    assert cell["contribution_text"] == cell["contribution_number"] == "2" and cell["action_text"] is None
    vote = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:vote:10")
    assert vote["publisher_position_text"] == "IAVA Action Opposed"
    assert vote["session_text"] is vote["bill_citation_text"] is None
    narrative = next(r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == "item:House:10")
    assert narrative["source_path"].startswith("pdf:pages=8,9;")
    assert json.loads(narrative["methodology_text"])["paragraph_pages"] == [8, 9]


def test_wrong_inline_state_heading_refuses():
    data = facts()
    senate = next(r for r in data["members"] if r["chamber_text"] == "Senate")
    senate["raw_authored_line"] = "NY" + senate["raw_authored_line"][2:]
    with pytest.raises(ScorecardSourceError, match="complete qualified source shape"):
        iava._facts(data)


def test_source_first_name_disambiguates_partial_term_rows_exactly():
    grid = {
        "chamber_text": "House",
        "record": {"member_name_text": "Carson, Andre", "state_text": "INDIANA", "district_text": "7"},
    }
    indices = [
        {
            "chamber_text": "House",
            "record": {"last_name_text": "Carson", "first_name_text": first, "state_text": "IN", "district_text": "7"},
        }
        for first in ("Julia", "Andre")
    ]
    assert iava._index_matches(grid, indices) is indices[1]
    grid["record"]["member_name_text"] = "Carson, Andrew"
    with pytest.raises(ValueError):
        iava._index_matches(grid, indices)


def test_secondary_note_locators_are_stable_and_name_the_original_pdf(monkeypatch):
    left, _, _, _ = acquire(monkeypatch)
    right, _, _, _ = acquire(monkeypatch)
    a, b = left.tables["scorecard_members"][0], right.tables["scorecard_members"][0]
    assert a["source_path"] != b["source_path"]
    assert a["notes_text"] == b["notes_text"]
    notes = json.loads(a["notes_text"])
    assert ";source=iava:2008-original-report-pdf;" in notes["grid_source_path"]
    assert ";source=iava:2008-original-report-pdf;" in notes["index_source_path"]
    assert ";observation=" not in notes["grid_source_path"]


@pytest.mark.parametrize(
    "mutation",
    [
        "member",
        "index",
        "result",
        "glyph",
        "grade",
        "total",
        "district",
        "duplicate",
        "ambiguous-index",
        "index-grade",
        "star",
        "footnote",
        "raw-line",
        "context",
        "item",
        "item-order",
        "item-roll",
        "continuation",
    ],
)
def test_incomplete_or_inconsistent_source_shape_refuses(mutation):
    data = facts()
    if mutation == "member":
        data["members"].pop()
    elif mutation == "index":
        data["index_members"].pop()
    elif mutation == "result":
        data["members"][0]["record"]["vote_results"].pop()
    elif mutation == "glyph":
        data["members"][0]["record"]["vote_results"][0] = "Yea"
    elif mutation == "grade":
        data["members"][0]["record"]["grade_text"] = "100%"
    elif mutation == "total":
        data["members"][0]["record"]["total_text"] = "16"
    elif mutation == "district":
        data["members"][0]["record"]["district_text"] = None
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "ambiguous-index":
        data["index_members"][0]["record"]["last_name_text"] = "Unmatched source label"
    elif mutation == "index-grade":
        data["index_members"][0]["record"]["grade_text"] = "F"
    elif mutation == "star":
        data["index_members"][0]["record"]["veteran_glyph_text"] = "veteran"
    elif mutation == "footnote":
        data["index_members"][0]["record"]["footnote_text"] = "2"
    elif mutation == "raw-line":
        data["members"][0]["raw_authored_line"] += " 0"
    elif mutation == "context":
        data["context_pages"].pop()
    elif mutation == "item":
        data["items"].pop()
    elif mutation == "item-order":
        data["items"][0], data["items"][1] = data["items"][1], data["items"][0]
    elif mutation == "item-roll":
        data["items"][0]["record"]["roll_number_text"] = "200"
    else:
        data["items"][7]["record"]["paragraph_pages"] = [7]
    with pytest.raises(ScorecardSourceError, match="complete qualified source shape"):
        iava._facts(data)


@pytest.mark.parametrize("status", [404, 500])
def test_failed_reread_preserves_scope_by_refusing(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        acquire(monkeypatch, statuses=(200, status))


@pytest.mark.parametrize("body", [b"", b"<html>Challenge</html>", b"%PDF-1.7 cut", b"%PDF-1.7 changed\n%%EOF"])
def test_empty_challenge_truncation_and_changed_pdf_refuse(monkeypatch, body):
    original = b"%PDF-1.7 synthetic bounded IAVA fixture\n%%EOF"
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, bodies=(original, body))


def test_missing_or_changed_private_observation_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="reviewed private observations"):
        acquire(monkeypatch, retain=False)
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        acquire(monkeypatch, suffix=b" ")
