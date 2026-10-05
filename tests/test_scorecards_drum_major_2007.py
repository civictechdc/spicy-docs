"""DMI 2007 complete scope, percent/grade/glyph fidelity and refusal boundaries."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from typing import Any
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import drum_major_2007 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7 bounded synthetic original\n%%EOF"


def facts():
    def span(text):
        return {"native_text": text, "display_text": text, "font": "Synthetic", "box": [1, 2, 3, 4]}

    def citation(n):
        return f"S.AMDT. {n} TO S. 42" if n in (10, 16) else f"H.R. {n}"

    narratives = [
        {
            "physical_page": n,
            "printed_page": n - 2,
            "title_text": f"Synthetic item {n}",
            "citation_text": citation(n),
            "publisher_position_label_text": "The Middle Class Supports:",
            "title_spans": [span("Synthetic title")],
            "citation_spans": [span(citation(n))],
            "position_spans": [span("Synthetic position.")],
            "native_event_spans": [span("INTRODUCED: 02.03.2007; different subsequent action date.")],
            "native_assessment_spans": [span("HOUSE: 63% B; separate party percentages.")],
            "native_spans": [
                span("Synthetic complete explanation."),
                span("Synthetic expert quotation and continuation."),
            ],
        }
        for n in range(8, 21)
    ]
    method_headers = [
        {
            "chamber_text": chamber,
            "ordinal": ordinal,
            "title_text": f"Synthetic overview {page}",
            "citation_text": "[" + citation(page) + "]",
        }
        for chamber, pages in reader.NARRATIVE_LINKS.items()
        for ordinal, page in enumerate(reversed(pages), 1)
    ]
    pages: list[dict[str, Any]] = []
    for number, printed, chamber, count in reader.PAGE_LAYOUT:
        headers = [
            {
                "title_text": f"Synthetic grid {n}",
                "citation_text": citation(n),
                "issue_area_text": "Synthetic consumer and employment issue",
                "preferred_position_text": "YES",
                "native_preferred_position_encoded_text": "yes",
            }
            for n in reader.NARRATIVE_LINKS[chamber]
        ]
        members = [
            {
                "ordinal": n,
                "native_member_cell_text": "Repeated, Example (I)",
                "member_name_text": "Repeated, Example",
                "party_text": "I",
                "state_text": "VT",
                "result_glyph_texts": ["👍", "👎", "–", ""] + ["👍"] * 6,
                "score_text": "INC." if n == 1 else "11%",
                "grade_text": "INC" if n == 1 else "A+",
                "native_cells": [
                    {"authored_text": "Synthetic cell", "fonts": ["Synthetic"], "character_boxes": [], "glyph_ids": []}
                    for _ in range(14)
                ],
            }
            for n in range(1, count + 1)
        ]
        pages.append(
            {
                "physical_page": number,
                "printed_page": printed,
                "chamber_text": chamber,
                "native_range_heading": "[SYNTHETIC: VT–VT]",
                "score_column_heading_text": "SCORE",
                "grade_column_heading_text": "GRADE",
                "issue_area_heading_text": "Issue Area",
                "items": headers,
                "members": members,
                "native_grid_context_spans": [span("Synthetic complete grid header and legend.")],
            }
        )
    items = []
    for chamber, links in reader.NARRATIVE_LINKS.items():
        first = next(p for p in pages if p["chamber_text"] == chamber)
        for ordinal, number in enumerate(links, 1):
            narrative = next(n for n in narratives if n["physical_page"] == number)
            overview = next(
                h
                for h in method_headers
                if h["chamber_text"] == chamber and h["citation_text"] == "[" + citation(number) + "]"
            )
            items.append(
                {
                    "chamber_text": chamber,
                    "ordinal": ordinal,
                    "narrative_physical_page": number,
                    "narrative_printed_page": number - 2,
                    "first_grid_header": first["items"][ordinal - 1],
                    "overview_header": overview,
                    "narrative_title_text": narrative["title_text"],
                    "narrative_citation_text": narrative["citation_text"],
                }
            )
    return {
        "format_version": "drum-major-2007-qualified-visible-source-facts/1",
        "source_sha256": reader.SOURCE_SHA256,
        "physical_page_count": 40,
        "title_text": reader.TITLE,
        "year_text": "2007",
        "publisher_name_text": "Drum Major Institute for Public Policy",
        "pages": pages,
        "items": items,
        "narratives": narratives,
        "method": {
            "native_methodology_paragraphs": [
                {
                    "native_text": "Synthetic original encoded comparison C/D.",
                    "display_text": "Synthetic visible comparison thumbs.",
                    "source_spans": [span("Synthetic method.")],
                }
            ]
            * 4,
            "grade_legend": [
                {"grade_text": g, "score_text": "100" if g == "A+" else "40+"} for g in ("A+", "A", "B", "C", "D", "F")
            ],
            "item_headers": method_headers,
            "aggregate_item_ratings": [
                {
                    "chamber_text": "House",
                    "subject_text": "House Democrats",
                    "item_ordinal": 1,
                    "value_text": "63%",
                    "grade_text": "B",
                }
            ]
            * 60,
            "aggregate_grade_distributions": [
                {"subject_text": "House Republicans", "grade_category_text": "RECEVIED A “D”", "value_text": "<1%"}
            ]
            * 30,
        },
        "source_contexts": [
            {
                "physical_page": n,
                "native_spans": [span("Synthetic complete original context, including a later continuation.")],
            }
            for n in range(1, 41)
            if not 22 <= n <= 37
        ],
        "visible_source_rule": {
            "glyph_display": {
                "source_font": "Wingdings",
                "C": "👍",
                "D": "👎",
                "basis": "Original rendered legend and glyph occurrences; publisher comparison rather than official action",
            },
            "font_basis": "Synthetic exact font and paint evidence.",
        },
        "observation_differences": [],
        "grid_observation_review": {"review": "Synthetic separate native/image evidence."},
    }


def acquire(monkeypatch, *, changes=None, statuses=None, bodies=None, final_url=None, suffix=b"", callback="valid"):
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(PDF).hexdigest())
    data = facts()
    if changes:
        changes(data)
    asset = json.dumps(data).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, captures, retained = [], [], []

    def fetch(url):
        n = len(calls)
        calls.append(url)
        return CapturedBodyResponse(
            url,
            final_url or url,
            statuses[n] if statuses else 200,
            "application/pdf",
            "2026-10-05T00:00:00Z",
            bodies[n] if bodies else PDF,
        )

    def capture(response, **kwargs):
        identity = str(uuid4())
        captures.append(identity)
        return {"capture_id": identity}

    def retain(source, body, **kwargs):
        retained.append(body)
        return {"observation_id": "invalid" if callback == "invalid" else str(uuid4())}

    context = ScorecardContext(fetch, capture, max_requests=2)
    adapter = reader.DrumMajor2007Reader(asset + suffix, retain)
    result = (
        reader.acquire_scorecard(reader.EDITION, context, qualified_observations=asset + suffix)
        if callback == "absent"
        else adapter.acquire_scorecard(reader.EDITION, context)
    )
    return result, calls, captures, retained


def test_complete_original_occurrences_percent_and_grade_remain_independent(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.SOURCE_URL] * 2 and len(set(captures)) == 2 and len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 535
    assert len(result.tables["scorecard_member_ratings"]) == 1070
    assert len(result.tables["scorecard_member_item_results"]) == 5350
    assert len(result.tables["scorecard_items"]) == len(result.tables["scorecard_metric_items"]) == 20
    assert len({m["publisher_member_key"] for m in result.tables["scorecard_members"]}) == 535
    assert all(m["member_name"] == "Repeated, Example" for m in result.tables["scorecard_members"])
    numeric = [r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "11%"]
    assert numeric and all(r["value_number"] == "11" for r in numeric)
    grades = [r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "A+"]
    assert grades and all(r["value_number"] is None for r in grades)
    assert all(m["is_primary"] is m["scale_text"] is None for m in result.tables["scorecard_metrics"])
    assert {m["value_unit_text"] for m in result.tables["scorecard_metrics"]} == {None, "%"}
    assert all(
        m[f] is None
        for m in result.tables["scorecard_members"]
        for f in ("district", "publisher_member_id", "identifiers_json", "eligibility_text")
    )
    card = result.tables["scorecards"][0]
    assert (
        card["year_text"] == "2007"
        and card["congress_text"] is card["session_text"] is card["published_at_text"] is None
    )


def test_incomplete_spellings_and_true_blank_native_cells_survive(monkeypatch):
    def changes(d):
        d["pages"][0]["members"][1]["score_text"] = ""
        d["pages"][0]["members"][1]["grade_text"] = ""

    result, *_ = acquire(monkeypatch, changes=changes)
    inc = [r for r in result.tables["scorecard_member_ratings"] if r["value_text"].startswith("INC")]
    assert {r["value_text"] for r in inc} == {"INC", "INC."}
    assert all(r["value_number"] is None and r["value_status_text"] == r["value_text"] for r in inc)
    blank = [r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == ""]
    assert len(blank) == 2 and all(r["value_number"] is r["value_status_text"] is None for r in blank)


def test_thumbs_and_dash_keep_source_judgments_without_official_actions(monkeypatch):
    result, *_ = acquire(monkeypatch)
    rows = result.tables["scorecard_member_item_results"]
    assert {r["result_text"] for r in rows} == reader.GLYPHS
    assert all(
        r[f] is None
        for r in rows
        for f in (
            "action_text",
            "metric_id",
            "contribution_text",
            "contribution_number",
            "eligibility_text",
            "counts_toward_metric",
            "adjustment_text",
            "reason_text",
        )
    )
    assert all(
        i[f] is None
        for i in result.tables["scorecard_items"]
        for f in ("congress_text", "session_text", "roll_number_text", "item_date_text")
    )


def test_overview_order_different_from_grid_and_native_context_survives(monkeypatch):
    result, *_ = acquire(monkeypatch)
    item = result.tables["scorecard_items"][0]
    refs = json.loads(item["references_json"])
    overview = next(r for r in refs if r["occurrence_id"] == "overview")
    assert "/item_headers/Senate/10" in overview["source_path"]
    assert item["amendment_citation_text"] == "S.AMDT. 16 TO S. 42" and item["bill_citation_text"] is None
    methods = {m["methodology_id"]: json.loads(m["methodology_text"]) for m in result.tables["scorecard_methodologies"]}
    context = methods["item:Senate:1"]
    assert context["original_narrative"]["publisher_position_label_text"] == "The Middle Class Supports:"
    assert context["original_narrative"]["native_spans"][-1]["display_text"].endswith("continuation.")
    assert context["grid_header_occurrences"][0]["header"]["native_preferred_position_encoded_text"] == "yes"
    assert (
        context["grid_header_occurrences"][0]["header"]["issue_area_text"] == "Synthetic consumer and employment issue"
    )
    assert methods["source-context:40"]["native_spans"][0]["display_text"].endswith("continuation.")
    method = methods["how-this-works"]["native_methodology"]
    assert method["grade_legend"][0]["grade_text"] == "A+"
    assert method["aggregate_grade_distributions"][0]["value_text"] == "<1%"
    assert "RECEVIED" in method["aggregate_grade_distributions"][0]["grade_category_text"]
    assert all(r["source_url"] == reader.SOURCE_URL for rows in result.tables.values() for r in rows)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["pages"].pop(),
        lambda d: d["pages"][0]["members"].pop(),
        lambda d: d["pages"][0]["members"][0]["result_glyph_texts"].pop(),
        lambda d: d["pages"][0]["members"][0]["result_glyph_texts"].__setitem__(0, "YEA"),
        lambda d: d["pages"][0]["members"][0].__setitem__("score_text", "11 points"),
        lambda d: d["pages"][0]["members"][0].__setitem__("grade_text", "A-"),
        lambda d: d["pages"][0]["members"][0].__setitem__("party_text", "UNKNOWN"),
        lambda d: d["pages"][0]["members"][0]["native_cells"].pop(),
        lambda d: d["pages"][0]["items"][0].__setitem__("issue_area_text", ""),
        lambda d: d["pages"][0]["items"][0].__setitem__("preferred_position_text", "WITH"),
        lambda d: d["pages"].reverse(),
        lambda d: d["narratives"].pop(),
        lambda d: d["source_contexts"].pop(),
        lambda d: d["method"]["aggregate_item_ratings"].pop(),
        lambda d: d["method"]["aggregate_grade_distributions"].pop(),
        lambda d: d["method"]["native_methodology_paragraphs"].pop(),
        lambda d: d["items"][0].__setitem__("narrative_physical_page", 17),
        lambda d: d.__setitem__("year_text", "2005"),
        lambda d: d.__setitem__("unobserved_root_field", "new"),
    ],
)
def test_complete_original_shape_drift_refuses_entire_update(change):
    data = deepcopy(facts())
    change(data)
    with pytest.raises(ScorecardSourceError, match="omit or alter"):
        reader._facts(json.dumps(data).encode())


@pytest.mark.parametrize("statuses", [(404, 200), (200, 502)])
def test_http_failure_on_original_or_reread_is_not_empty_success(monkeypatch, statuses):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, statuses=statuses)


def test_changed_original_reread_or_asset_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, bodies=[PDF, PDF + b"new source"])
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, suffix=b"\n")
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, final_url="https://example.com/scorecard.pdf")


@pytest.mark.parametrize("callback", ["absent", "invalid"])
def test_private_retention_is_required_and_returns_valid_identity(monkeypatch, callback):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, callback=callback)


def test_unreviewed_edition_and_missing_assets_refuse():
    def unavailable(*args, **kwargs):
        raise AssertionError("Invalid selection must refuse before acquisition")

    context = ScorecardContext(unavailable, unavailable)
    with pytest.raises(ScorecardSourceError, match="Unknown"):
        reader.acquire_scorecard(replace(reader.EDITION, edition_id="2005-original-pdf"), context)
    with pytest.raises(ScorecardSourceError, match="pinned private"):
        reader.acquire_scorecard(reader.EDITION, context)
