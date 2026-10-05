"""DMI visible-source counts, incomplete values, source context, and refusal boundaries."""

import json
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import drum_major_2005 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7 bounded synthetic source\n%%EOF"


def facts():
    def span(text):
        return {"native_text": text, "display_text": text, "origin": [1, 2], "bbox": [1, 2, 3, 4], "font": "Synthetic"}

    pages = []
    for number, side, printed, chamber, count in reader.PAGE_LAYOUT:
        headers = [
            {
                "title_text": f"Synthetic title {n}",
                "citation_text": "SA 12 to SCR 18"
                if n == 1 and chamber == "Senate"
                else "H.RES.653"
                if n == 5 and chamber == "House"
                else f"HR {n}",
                "preferred_position_text": "YES" if n == 1 else "NO",
                "native_spans": {
                    "title": [span("Synthetic")],
                    "citation": [span("Synthetic")],
                    "position": [span("Synthetic")],
                },
            }
            for n in range(1, 9)
        ]
        members = []
        for ordinal in range(1, count + 1):
            glyphs = ["✓", "✗", "—", ""] + ["✓"] * 4
            members.append(
                {
                    "ordinal": ordinal,
                    "native_member_cell_text": "Repeated Source Name (I)\t",
                    "member_name_text": "Repeated Source Name",
                    "party_text": "I",
                    "state_text": "VT",
                    "result_glyph_texts": glyphs,
                    "score_text": "INC." if ordinal == 1 else "38",
                    "grade_text": "INC" if ordinal == 1 else "",
                    "native_cells": [
                        {
                            "authored_text": "Synthetic cell",
                            "fonts": ["Synthetic"],
                            "character_boxes": [],
                            "glyph_ids": [],
                        }
                        for _ in range(12)
                    ],
                }
            )
        pages.append(
            {
                "physical_page": number,
                "side": side,
                "printed_page": printed,
                "chamber_text": chamber,
                "native_range_heading": "[SYNTHETIC: VT–VT]",
                "member_column_heading_text": "SENATOR" if chamber == "Senate" else "CONGRESSPERSON",
                "score_column_heading_text": "SCORE",
                "grade_column_heading_text": "GRADE",
                "items": headers,
                "members": members,
            }
        )
    narratives = []
    for p in range(5, 16):
        narratives.append(
            {
                "physical_page": (p + 4) // 2,
                "side": "right" if p % 2 else "left",
                "printed_page": p,
                "title_text": f"Synthetic explanation {p}",
                "native_citation_text": "S 1932 / H.RES. 653",
                "citation_spans": [span("S 1932 / H.RES. 653")],
                "publisher_position_label_text": "The Middle Class Opposes",
                "native_event_spans": [span("Introduced 2005; concluded 2006; no single roll date.")],
                "native_spans": [span("Synthetic explanation."), span("Synthetic expert quotation and continuation.")],
                "image_factual_metadata": {
                    "title_text": f"Synthetic explanation {p}",
                    "citation_text": "S 1932 / H.RES. 653",
                    "publisher_position_label_text": "The Middle Class Opposes",
                    "uncertainties": [],
                },
            }
        )
    items = []
    for chamber, sourcepages in reader.NARRATIVE_LINKS.items():
        page = next(p for p in pages if p["chamber_text"] == chamber)
        for ordinal, printed in enumerate(sourcepages, 1):
            narrative = next(n for n in narratives if n["printed_page"] == printed)
            items.append(
                {
                    "chamber_text": chamber,
                    "ordinal": ordinal,
                    "first_grid_header": page["items"][ordinal - 1],
                    "overview_header": {"title_text": "Synthetic overview spelling", "citation_text": "[S 1932]"},
                    "narrative_printed_page": printed,
                    "narrative_title_text": narrative["title_text"],
                    "narrative_citation_text": narrative["image_factual_metadata"]["citation_text"],
                }
            )
    return {
        "format_version": "drum-major-2005-qualified-visible-source-facts/1",
        "source_sha256": reader.SOURCE_SHA256,
        "physical_page_count": 21,
        "title_text": reader.TITLE,
        "year_text": "2005",
        "publisher_name_text": "Drum Major Institute for Public Policy",
        "pages": pages,
        "items": items,
        "narratives": narratives,
        "method": {
            "native_methodology_paragraphs": [{"native_text": "Synthetic method with distinct published thresholds."}]
            * 3,
            "grade_legend": [{"grade_text": "A", "score_text": "90+"}] * 5,
            "item_headers": [{"title_text": "Synthetic header"}] * 16,
            "aggregate_item_ratings": [{"subject_text": "Senate Democrats", "value_text": "95%", "grade_text": "A"}]
            * 48,
            "aggregate_grade_distributions": [{"subject_text": "House", "label_text": "FAILED", "value_text": "58%"}]
            * 12,
        },
        "source_contexts": [
            {
                "physical_page": p,
                "side": side,
                "printed_page": None,
                "native_spans": [span("Synthetic full native continuation.")],
            }
            for p in range(2, 22)
            for side in ("left", "right")
            if not 17 <= p * 2 - 4 + (side == "right") <= 32 and (p, side) != (21, "right")
        ],
        "visible_source_rule": {
            "first_senate_page": "Later opaque paint covers earlier text; use reviewed visible grid.",
            "glyph_display": {
                "source_font": "MonotypeSorts",
                "U+0013": "✓",
                "U+0017": "✗",
                "basis": "Original rendered method legend and original glyph IDs/occurrence pixels; not an official action conversion",
            },
            "paragraphs": "Synthetic complete context.",
        },
        "observation_differences": [],
    }


def acquire(monkeypatch, *, statuses=None, bodies=None, final_url=None, suffix=b"", callback="valid", changes=None):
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
            "2026-10-04T00:00:00Z",
            bodies[n] if bodies else PDF,
        )

    def capture(response, **kwargs):
        identifier = str(uuid4())
        captures.append(identifier)
        return {"capture_id": identifier}

    def retain(source, body, **kwargs):
        retained.append(body)
        return {"observation_id": "not-uuid" if callback == "invalid" else str(uuid4())}

    context = ScorecardContext(fetch, capture, max_requests=2)
    adapter = reader.DrumMajor2005Reader(asset + suffix, retain if callback != "absent" else None)
    return adapter.acquire_scorecard(reader.EDITION, context), calls, captures, retained


def test_complete_distinct_native_metrics_and_positional_member_occurrences(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.SOURCE_URL] * 2 and len(set(captures)) == 2 and len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 535
    assert len(result.tables["scorecard_member_ratings"]) == 1070
    assert len(result.tables["scorecard_member_item_results"]) == 4280
    assert len(result.tables["scorecard_items"]) == len(result.tables["scorecard_metric_items"]) == 16
    assert len(result.tables["scorecard_metrics"]) == 4
    assert len({m["publisher_member_key"] for m in result.tables["scorecard_members"]}) == 535
    assert all(m["member_name"] == "Repeated Source Name" for m in result.tables["scorecard_members"])
    assert all(
        m["is_primary"] is m["value_unit_text"] is m["scale_text"] is None for m in result.tables["scorecard_metrics"]
    )
    card = result.tables["scorecards"][0]
    assert card["year_text"] == "2005" and card["congress_text"] is card["session_text"] is None
    assert card["published_at_text"] is None
    assert all(r["source_url"] == reader.SOURCE_URL for rows in result.tables.values() for r in rows)


def test_score_and_grade_incomplete_spellings_and_true_blanks_survive(monkeypatch):
    result, *_ = acquire(monkeypatch)
    rows = result.tables["scorecard_member_ratings"]
    inc = [r for r in rows if r["value_text"].startswith("INC")]
    assert {r["value_text"] for r in inc} == {"INC", "INC."}
    assert all(r["value_number"] is None and r["value_status_text"] == r["value_text"] for r in inc)
    blank = [r for r in rows if r["value_text"] == ""]
    assert blank and all(r["value_number"] is r["value_status_text"] is None for r in blank)
    assert all(r["value_number"] == "38" for r in rows if r["value_text"] == "38")


def test_glyph_judgments_keep_literal_values_without_official_actions(monkeypatch):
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
            "reason_text",
        )
    )
    assert all(
        m[f] is None
        for m in result.tables["scorecard_members"]
        for f in ("district", "publisher_member_id", "identifiers_json", "eligibility_text")
    )


def test_explanations_aggregates_and_repeated_citations_are_source_context(monkeypatch):
    result, *_ = acquire(monkeypatch)
    methods = {m["methodology_id"]: json.loads(m["methodology_text"]) for m in result.tables["scorecard_methodologies"]}
    assert len(methods["how-this-works"]["native_methodology"]["aggregate_item_ratings"]) == 48
    assert methods["source-context:19:left"]["native_spans"][0]["display_text"] == "Synthetic full native continuation."
    item = result.tables["scorecard_items"][0]
    assert item["amendment_citation_text"] == "SA 12 to SCR 18" and item["bill_citation_text"] is None
    assert len(json.loads(item["references_json"])) == 5
    assert all(
        i[f] is None
        for i in result.tables["scorecard_items"]
        for f in ("congress_text", "session_text", "roll_number_text", "item_date_text")
    )
    native = methods["item:Senate:1"]["original_narrative"]
    assert native["native_spans"][1]["display_text"] == "Synthetic expert quotation and continuation."
    assert native["native_event_spans"][0]["display_text"] == "Introduced 2005; concluded 2006; no single roll date."
    assert not result.tables["scorecard_metric_components"]


@pytest.mark.parametrize("statuses", ([404, 200], [200, 503], [200, 403]))
def test_http_failure_or_failed_reread_refuses_whole_source(monkeypatch, statuses):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, statuses=statuses)


@pytest.mark.parametrize("bodies", ([b"", PDF], [PDF, b""], [b"<html>challenge</html>", PDF], [PDF, PDF + b"changed"]))
def test_empty_error_or_changed_source_is_never_an_empty_snapshot(monkeypatch, bodies):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, bodies=bodies)


def test_wrong_resolved_archive_is_refused(monkeypatch):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, final_url=reader.SOURCE_URL.replace("20060822204435", "20060822204436"))


@pytest.mark.parametrize("callback", ("absent", "invalid"))
def test_qualified_asset_requires_private_opaque_retention(monkeypatch, callback):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, callback=callback)


def test_asset_bytes_must_match_reviewed_pin(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        acquire(monkeypatch, suffix=b" ")


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["pages"][0]["members"].pop(),
        lambda d: d["pages"][0]["members"][0]["result_glyph_texts"].pop(),
        lambda d: d["pages"][0]["members"][0]["result_glyph_texts"].__setitem__(0, "YEA"),
        lambda d: d.__setitem__("year_text", "2004"),
        lambda d: d["pages"].reverse(),
        lambda d: d["narratives"].pop(),
        lambda d: d["source_contexts"].pop(),
        lambda d: d["method"]["aggregate_item_ratings"].pop(),
        lambda d: d["items"][0].__setitem__("narrative_printed_page", 6),
        lambda d: d["narratives"][0]["image_factual_metadata"]["uncertainties"].append("uncertain"),
    ],
)
def test_requalified_incomplete_or_uncertain_shapes_still_refuse(monkeypatch, change):
    with pytest.raises(ScorecardSourceError, match="source shape"):
        acquire(monkeypatch, changes=change)


def test_unknown_edition_does_not_relabel_2007():
    with pytest.raises(ScorecardSourceError, match="Unknown DMI"):
        reader.acquire_scorecard(replace(reader.EDITION, year="2007"), None)


def test_named_discovery_proves_original_bytes_without_guessing_archive(monkeypatch):
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(PDF).hexdigest())
    context = ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", PDF),
        lambda response, **kw: {"capture_id": str(uuid4())},
    )
    assert reader.list_scorecards(context) == [reader.EDITION]
    refused = ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 404, "text/plain", "2026-10-04T00:00:00Z", b"not found"),
        lambda response, **kw: {"capture_id": str(uuid4())},
    )
    with pytest.raises(ScorecardSourceError):
        reader.list_scorecards(refused)


def test_repeated_source_with_new_opaque_ids_keeps_positional_keys(monkeypatch):
    first, *_ = acquire(monkeypatch)
    second, *_ = acquire(monkeypatch)
    assert first.snapshot_id != second.snapshot_id
    assert [m["publisher_member_key"] for m in first.tables["scorecard_members"]] == [
        m["publisher_member_key"] for m in second.tables["scorecard_members"]
    ]
    assert [r["value_text"] for r in first.tables["scorecard_member_ratings"]] == [
        r["value_text"] for r in second.tables["scorecard_member_ratings"]
    ]


def test_different_repeated_native_header_spellings_are_not_overwritten(monkeypatch):
    def change(data):
        data["pages"][1]["items"][1]["title_text"] = "Synthetic title with additional native word"

    result, *_ = acquire(monkeypatch, changes=change)
    item = next(i for i in result.tables["scorecard_items"] if i["item_id"] == "Senate:2")
    assert item["title"] == "Synthetic title 2"
    method = next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "item:Senate:2")
    occurrences = json.loads(method["methodology_text"])["grid_header_occurrences"]
    assert occurrences[0]["header"]["title_text"] == "Synthetic title 2"
    assert occurrences[1]["header"]["title_text"] == "Synthetic title with additional native word"


def test_conflicting_native_assessment_label_does_not_move_source_grid_item(monkeypatch):
    def change(data):
        narrative = next(n for n in data["narratives"] if n["printed_page"] == 13)
        narrative["image_factual_metadata"]["chamber_assessments"] = [{"subject_text": "HOUSE", "grade_text": "D"}]
        narrative["native_spans"].append(
            {
                "native_text": "Synthetic Senate sentence beside HOUSE heading.",
                "display_text": "Synthetic Senate sentence beside HOUSE heading.",
            }
        )

    result, *_ = acquire(monkeypatch, changes=change)
    item = next(i for i in result.tables["scorecard_items"] if i["item_id"] == "Senate:7")
    assert item["chamber_text"] == "Senate"
    method = next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "item:Senate:7")
    narrative = json.loads(method["methodology_text"])["original_narrative"]
    assert narrative["image_factual_metadata"]["chamber_assessments"][0]["subject_text"] == "HOUSE"
    assert narrative["native_spans"][-1]["display_text"] == "Synthetic Senate sentence beside HOUSE heading."
