"""AFT's metric-free native judgments, custody, completeness and literal citations."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import aft
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7 bounded synthetic source\n%%EOF"


def facts():
    members = []
    glyph_counts = Counter()
    for page, count in aft.PAGE_COUNTS.items():
        chamber = "Senate" if page == 7 else "House"
        for number in range(1, count + 1):
            cells = (
                (["I"] * 9 if number == 1 else ["R", "W", "X", "I"] + ["R"] * 5)
                if chamber == "Senate"
                else ["R", "W", "X", "I", "P", "S"] + ["R"] * 4
            )
            record = {
                "chamber_text": chamber,
                "state_text": "Synthetic State",
                "member_name_text": "Repeated Source Name" if number < 3 else f"Synthetic {number}",
                "party_text": "I" if number == 1 else "D",
                "result_cells": cells,
            }
            glyph_counts.update(cells)
            members.append(
                {
                    "physical_page": page,
                    "row_ordinal": number,
                    "column_ordinal": 1,
                    "record": record,
                    "native_member_text": record["member_name_text"] + " (" + record["party_text"] + ")\t",
                    "native_result_text": "\t".join(cells),
                }
            )
    items = []
    for chamber, count, page in (("House", 10, 2), ("Senate", 9, 6)):
        for n in range(1, count + 1):
            lines = ["Synthetic bounded narrative."]
            citations = []
            if n in (2, 3):
                lines = ["H.R. 123", "H.R. 123"]
                text = "\n".join(lines)
                citations = [
                    {
                        "bill_citation_text": "H.R. 123",
                        "physical_page": page,
                        "fragment_ordinal": n,
                        "character_start": offset,
                        "character_end": offset + 8,
                    }
                    for offset in (0, 9)
                ]
                assert text[9:17] == "H.R. 123"
            items.append(
                {
                    "chamber_text": chamber,
                    "ordinal_text": str(n),
                    "title_text": f"Synthetic header {n}",
                    "publisher_position_text": "N" if chamber == "Senate" and n == 6 else "Y",
                    "narrative_heading_text": f"{n}. Synthetic explanatory heading:",
                    "narrative_fragments": [
                        {
                            "physical_page": page,
                            "fragment_ordinal": n,
                            "native_lines": lines,
                            "native_title_parts": [f"{n}. Synthetic explanatory heading:"],
                            "native_bbox": [1, 2, 3, 4],
                        }
                    ],
                    "citation_occurrences": citations,
                }
            )
    return {
        "format_version": "aft-111-qualified-source-facts/1",
        "source_sha256": aft.SOURCE_SHA256,
        "source_page_count": 7,
        "congress_text": "111",
        "timespan_text": "2009-10",
        "prepared_date_text": "august 2010",
        "members": members,
        "items": items,
        "context_pages": [
            {
                "physical_page": n,
                "native_authored_text": "Synthetic native context\nVOTE KEY:\nR agrees; W disagrees; X no yea or nay; I ineligible; P present; S Speaker discretion.",
            }
            for n in range(1, 8)
        ],
        "cover_methodology_text": "Synthetic bounded period and party context.",
        "state_heading_case_basis": "Native authored case; no official crosswalk.",
        "result_glyph_counts": dict(glyph_counts),
    }


def acquire(
    monkeypatch, *, statuses=None, bodies=None, final_url=None, asset_suffix=b"", retention=True, bad_receipt=False
):
    monkeypatch.setattr(aft, "SOURCE_SHA256", sha256(PDF).hexdigest())
    asset = json.dumps(facts()).encode()
    monkeypatch.setattr(aft, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, captures, retained = [], [], []

    def fetch(url):
        number = len(calls)
        calls.append(url)
        return CapturedBodyResponse(
            url,
            final_url or url,
            statuses[number] if statuses else 200,
            "application/pdf",
            "2026-10-04T00:00:00Z",
            bodies[number] if bodies else PDF,
        )

    def capture(response, **kwargs):
        identifier = str(uuid4())
        captures.append(identifier)
        return {"capture_id": identifier}

    def retain(source, body, **kwargs):
        retained.append(body)
        return {"observation_id": "not-a-uuid" if bad_receipt else str(uuid4())}

    context = ScorecardContext(fetch, capture)
    result = aft.acquire_scorecard(
        aft.EDITION,
        context,
        qualified_observations=asset + asset_suffix,
        retain_observations=retain if retention else None,
    )
    return result, calls, captures, retained


def test_complete_metric_free_native_grid_and_source_period(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [aft.SOURCE_URL] * 2 and len(set(captures)) == 2 and len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 555
    assert len(result.tables["scorecard_member_item_results"]) == 5443
    assert len(result.tables["scorecard_items"]) == 19
    assert not result.tables["scorecard_metrics"]
    assert not result.tables["scorecard_member_ratings"]
    assert not result.tables["scorecard_metric_items"]
    assert not result.tables["scorecard_metric_components"]
    card = result.tables["scorecards"][0]
    assert card["congress_text"] == "111" and card["timespan_text"] == "2009-10"
    assert card["year_text"] is card["session_text"] is card["published_at_text"] is None
    method = next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "source-cover")
    assert json.loads(method["methodology_text"])["original_publisher_url"] == aft.ORIGINAL_URL
    assert all(row["source_url"] == aft.SOURCE_URL for rows in result.tables.values() for row in rows)


def test_native_results_do_not_invent_scores_eligibility_or_official_actions(monkeypatch):
    result, *_ = acquire(monkeypatch)
    rows = result.tables["scorecard_member_item_results"]
    assert {r["result_text"] for r in rows} == aft.GLYPHS
    assert all(
        all(
            r[f] is None
            for f in (
                "action_text",
                "metric_id",
                "participation_id",
                "contribution_text",
                "contribution_number",
                "eligibility_text",
                "counts_toward_metric",
                "adjustment_text",
                "reason_text",
            )
        )
        for r in rows
    )
    former = next(m for m in result.tables["scorecard_members"] if m["chamber_text"] == "Senate")
    assert [r["result_text"] for r in rows if r["publisher_member_key"] == former["publisher_member_key"]] == ["I"] * 9
    assert former["eligibility_text"] is None and former["party"] == "I"


def test_occurrence_keys_preserve_repeated_names_and_actions_on_same_bill(monkeypatch):
    first, *_ = acquire(monkeypatch)
    second, *_ = acquire(monkeypatch)
    members = first.tables["scorecard_members"]
    assert len({m["publisher_member_key"] for m in members}) == len(members)
    assert [m["publisher_member_key"] for m in members] == [
        m["publisher_member_key"] for m in second.tables["scorecard_members"]
    ]
    assert all(m["publisher_member_id"] is m["identifiers_json"] is m["district"] is None for m in members)
    repeated = [i for i in first.tables["scorecard_items"] if i["bill_citation_text"] == "H.R. 123"]
    assert len(repeated) == 4 and len({i["item_id"] for i in repeated}) == 4
    for item in repeated:
        refs = json.loads(item["references_json"])
        assert [r["bill_citation_text"] for r in refs] == ["H.R. 123"] * 2
        assert refs[0]["source_path"] != refs[1]["source_path"]
    assert all(
        i["session_text"] is i["congress_text"] is i["roll_number_text"] is i["item_date_text"] is None
        for i in repeated
    )


@pytest.mark.parametrize("statuses", [(404, 200), (200, 404), (500, 200), (200, 500)])
def test_failed_capture_is_not_an_empty_scope(monkeypatch, statuses):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, statuses=statuses)


@pytest.mark.parametrize(
    "bodies", [(b"", PDF), (PDF, b""), (b"<html>challenge</html>", PDF), (PDF, PDF[:-5]), (PDF, PDF + b" ")]
)
def test_incomplete_or_changed_original_refuses(monkeypatch, bodies):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, bodies=bodies)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"retention": False},
        {"bad_receipt": True},
        {"asset_suffix": b" "},
        {"final_url": "https://example.org/other.pdf"},
    ],
)
def test_private_retention_pin_and_final_source_identity_are_required(monkeypatch, kwargs):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, **kwargs)


@pytest.mark.parametrize(
    "mutation",
    [
        "lost-member",
        "lost-cell",
        "unknown-glyph",
        "altered-raw-cell",
        "duplicate-row",
        "wrong-chamber",
        "wrong-party",
        "empty-name",
        "lost-page",
        "wrong-source",
        "wrong-period",
        "wrong-congress",
        "wrong-preparation",
        "lost-item",
        "duplicate-item",
        "wrong-position",
        "lost-fragment",
        "changed-citation",
        "empty-cover",
        "altered-count",
    ],
)
def test_semantic_shape_failures_refuse_complete_scope(mutation):
    data = deepcopy(facts())
    if mutation == "lost-member":
        data["members"].pop()
    elif mutation == "lost-cell":
        data["members"][0]["record"]["result_cells"].pop()
    elif mutation == "unknown-glyph":
        data["members"][0]["record"]["result_cells"][0] = "?"
    elif mutation == "altered-raw-cell":
        data["members"][0]["native_result_text"] = "W " * 10
    elif mutation == "duplicate-row":
        data["members"][1]["row_ordinal"] = 1
    elif mutation == "wrong-chamber":
        data["members"][0]["record"]["chamber_text"] = "Senate"
    elif mutation == "wrong-party":
        data["members"][0]["record"]["party_text"] = "Unknown"
    elif mutation == "empty-name":
        data["members"][0]["record"]["member_name_text"] = ""
    elif mutation == "lost-page":
        data["context_pages"].pop()
    elif mutation == "wrong-source":
        data["source_sha256"] = "0" * 64
    elif mutation == "wrong-period":
        data["timespan_text"] = "2010"
    elif mutation == "wrong-congress":
        data["congress_text"] = "112"
    elif mutation == "wrong-preparation":
        data["prepared_date_text"] = "august 2011"
    elif mutation == "lost-item":
        data["items"].pop()
    elif mutation == "duplicate-item":
        data["items"][1]["ordinal_text"] = "1"
    elif mutation == "wrong-position":
        data["items"][0]["publisher_position_text"] = "?"
    elif mutation == "lost-fragment":
        data["items"][0]["narrative_fragments"] = []
    elif mutation == "changed-citation":
        data["items"][1]["citation_occurrences"][0]["bill_citation_text"] = "H.R. 124"
    elif mutation == "empty-cover":
        data["cover_methodology_text"] = ""
    elif mutation == "altered-count":
        data["result_glyph_counts"]["I"] += 1
    with pytest.raises(ScorecardSourceError):
        aft._facts(json.dumps(data).encode())


def test_unknown_annual_edition_does_not_inherit_congress_period():
    with pytest.raises(ScorecardSourceError, match="Unknown AFT"):
        aft.acquire_scorecard(replace(aft.EDITION, year="2010"), None)


@pytest.mark.parametrize("status", [200, 404])
def test_named_edition_discovery_requires_successful_complete_original(monkeypatch, status):
    monkeypatch.setattr(aft, "SOURCE_SHA256", sha256(PDF).hexdigest())
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", PDF)

    context = ScorecardContext(fetch, lambda *args, **kwargs: {"capture_id": str(uuid4())})
    if status == 200:
        assert aft.list_scorecards(context) == [aft.EDITION]
    else:
        with pytest.raises(ScorecardSourceError):
            aft.list_scorecards(context)
    assert calls == [aft.SOURCE_URL]
