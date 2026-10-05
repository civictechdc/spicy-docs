"""Shriver's explicit printed cohort, glyph identity, source context and refusals."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import shriver_2013 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.4 synthetic bounded source\n%%EOF"
FIXTURE = Path(__file__).parent / "fixtures/scorecards/shriver_2013/bounded-shape.json"


def facts():
    grids = []
    remaining = {"Senate": 2, "House": 7}
    for page in json.loads(FIXTURE.read_text())["page_layout"]:
        tables = []
        for t in page["tables"]:
            chamber = t["chamber"]
            members = []
            for n in range(1, t["rows"] + 1):
                blank = remaining[chamber] > 0
                if blank:
                    remaining[chamber] -= 1
                vacancy = page["physical_page"] == 13 and chamber == "House" and n == 1
                members.append(
                    {
                        "source_ordinal": n,
                        "member_name_text": "Vacant" if vacancy else "Repeated, Synthetic",
                        "district_text": str(n + 1) if chamber == "House" else None,
                        "party_text": "" if vacancy else "I",
                        "score_text": "" if blank else "94%",
                        "grade_text": "" if blank else "A+",
                        "poverty_rate_text": "N/A" if n == 1 else "13.2%",
                        "actions": ["●", "○", "–", ""] + ["●"] * 14,
                        "name_box": [1, 2, 3, 4],
                        "name_origin": [1, 2],
                        "source_action_evidence": [],
                    }
                )
            tables.append(
                {
                    "chamber_text": chamber,
                    "heading_text": "THE " + chamber.upper() + " VOTES",
                    "members": members,
                    "column_centers": list(range(18)),
                    "glyph_first_row_y": 12,
                    "glyph_row_step": 16.7,
                }
            )
        grids.append({"physical_page": page["physical_page"], "state_text": page["state_text"], "tables": tables})
    items = []
    for chamber in ("Senate", "House"):
        for n in range(1, 19):
            label = ("S." if chamber == "Senate" else "H.") + " " + str(n)
            prefix = "Synthetic issue: " + label + "."
            text = prefix + " S. Amdt. 4 to H.R. 152; repeated H.R. 152. Native source action description."
            items.append(
                {
                    "physical_page": 9 if chamber == "Senate" else 11,
                    "chamber_text": chamber,
                    "ordinal": n,
                    "issue_area_text": "Synthetic issue",
                    "native_vote_label_text": label,
                    "native_paragraphs": [{"native_text": text, "block": n, "source_spans": []}],
                    "full_description_text": text,
                    "publisher_label_end_offset": len(prefix),
                }
            )
    return {
        "format_version": "shriver-2013-qualified-visible-source-facts/1",
        "source_sha256": reader.SOURCE_SHA256,
        "physical_page_count": 77,
        "title_text": reader.TITLE,
        "year_text": "2013",
        "publisher_name_text": "Sargent Shriver National Center on Poverty Law",
        "grids": grids,
        "items": items,
        "method": {
            "physical_page": 8,
            "native_methodology_paragraphs": [
                {
                    "source_text": "Synthetic eligibility and equal-weight rule.",
                    "source_spans": [{"text": "Synthetic complete source method."}],
                }
            ]
            * 4,
            "grade_scale": [{"source_text": "Synthetic source grade band."}] * 7,
            "native_distribution_table": {"rows": [["Synthetic delegation context", "1"]]},
            "glyph_legend": [
                {"glyph_text": g, "meaning_text": m, "physical_page": 13, "meaning_box": [1, 2, 3, 4]}
                for g, m in [
                    ("●", "VOTED TO FIGHT POVERTY"),
                    ("○", "VOTED AGAINST FIGHTING POVERTY"),
                    ("–", "DID NOT VOTE"),
                ]
            ],
        },
        "source_contexts": [
            {
                "physical_page": n,
                "visible_text_spans": [
                    {"text": "Synthetic source attribution or complete context.", "box": [1, 2, 3, 4], "sequence": 1}
                ],
            }
            for n in range(1, 78)
        ],
        "source_cohort_reconciliation": {
            "method_house_denominator_text": "435",
            "method_graded_house_count_text": "427",
            "printed_house_rows": 434,
            "states": {"ALABAMA": {"labels": ["2", "3", "4", "5", "6", "7"], "gaps_within_printed_numeric_range": [1]}},
        },
        "visible_source_rule": "Synthetic original visible paint; no stale template text.",
    }


def acquire(monkeypatch, *, changes=None, statuses=None, bodies=None, suffix=b"", callback="valid", final_url=None):
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(PDF).hexdigest())
    data = facts()
    if changes:
        changes(data)
    asset = json.dumps(data).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls = []
    captures = []
    retained = []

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
        identifier = str(uuid4())
        captures.append(identifier)
        return {"capture_id": identifier}

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": "invalid" if callback == "invalid" else str(uuid4())}

    context = ScorecardContext(fetch, capture, max_requests=2)
    result = (
        reader.acquire_scorecard(reader.EDITION, context, qualified_observations=asset + suffix)
        if callback == "absent"
        else reader.Shriver2013Reader(asset + suffix, retain).acquire_scorecard(reader.EDITION, context)
    )
    return result, calls, captures, retained


def test_complete_printed_scope_percent_grade_and_context(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.SOURCE_URL] * 2 and len(set(captures)) == 2 and len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 534
    assert len(result.tables["scorecard_member_ratings"]) == 1068
    assert len(result.tables["scorecard_member_item_results"]) == 9612
    assert len(result.tables["scorecard_items"]) == len(result.tables["scorecard_metric_items"]) == 36
    assert len(result.tables["scorecard_metrics"]) == 4
    assert len({r["publisher_member_key"] for r in result.tables["scorecard_members"]}) == 534
    percent = [r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "94%"]
    assert len(percent) == 525 and all(r["value_number"] == "94" for r in percent)
    grade = [r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "A+"]
    assert len(grade) == 525 and all(r["value_number"] is None for r in grade)
    assert len([r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == ""]) == 18
    assert all(r["is_primary"] is None for r in result.tables["scorecard_metrics"])
    assert all(
        r[f] is None
        for r in result.tables["scorecard_items"]
        for f in ("roll_number_text", "congress_text", "session_text", "item_date_text", "publisher_position_text")
    )
    assert all(r["source_url"] == reader.SOURCE_URL for rows in result.tables.values() for r in rows)


def test_vacancy_poverty_rate_and_native_blank_not_official_action(monkeypatch):
    result, *_ = acquire(monkeypatch)
    members = result.tables["scorecard_members"]
    vacant = next(r for r in members if r["member_name"] == "Vacant")
    assert json.loads(vacant["notes_text"])["row_kind"] == "source-vacancy"
    assert json.loads(vacant["notes_text"])["poverty_rate_text"] == "N/A"
    assert all(r["publisher_member_id"] is r["identifiers_json"] is None for r in members)
    actions = result.tables["scorecard_member_item_results"]
    assert {r["result_text"] for r in actions} == reader.GLYPHS
    assert all(r["action_text"] is r["contribution_number"] is r["eligibility_text"] is None for r in actions)
    assert all(
        r["weight_number"] is None and r["weight_text"] == "Each vote is given equal weight."
        for r in result.tables["scorecard_metric_items"]
    )


def test_native_denominator_conflict_and_all_context_locators_survive(monkeypatch):
    result, *_ = acquire(monkeypatch)
    methods = {r["methodology_id"]: json.loads(r["methodology_text"]) for r in result.tables["scorecard_methodologies"]}
    cohort = methods["methodology"]["source_cohort_reconciliation"]
    assert cohort["method_house_denominator_text"] == "435" and cohort["printed_house_rows"] == 434
    assert cohort["states"]["ALABAMA"]["labels"] == ["2", "3", "4", "5", "6", "7"]
    assert len([k for k in methods if k.startswith("source-context:")]) == 77
    assert methods["source-context:77"]["physical_page"] == 77
    assert methods["item:House:18"]["native_paragraphs"][0]["native_text"].endswith("description.")


def test_citations_repeat_and_publisher_vote_label_is_not_a_bill(monkeypatch):
    result, *_ = acquire(monkeypatch)
    refs = json.loads(result.tables["scorecard_items"][0]["references_json"])
    assert [(r["kind"], r["citation_text"]) for r in refs] == [
        ("amendment", "S. Amdt. 4"),
        ("bill", "H.R. 152"),
        ("bill", "H.R. 152"),
    ]
    assert len({r["source_path"] for r in refs}) == 3
    item = {
        "full_description_text": "Budget: H. 640. H.J. Res. 59 passed Senate (S. 281).",
        "publisher_label_end_offset": 15,
    }
    refs = reader._references(item, "pdf:page=12", {"S.281"})
    assert [(r["kind"], r["citation_text"]) for r in refs] == [
        ("bill", "H.J. Res. 59"),
        ("publisher-vote-label", "S. 281"),
    ]


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["grids"].pop(),
        lambda d: d["grids"][0]["tables"][0]["members"].pop(),
        lambda d: d["grids"][0]["tables"][0]["members"][0]["actions"].pop(),
        lambda d: d["grids"][0]["tables"][0]["members"][0]["actions"].__setitem__(0, "YES"),
        lambda d: d["grids"][0]["tables"][0]["members"][0].__setitem__("grade_text", "A correlation null"),
        lambda d: d["grids"][0]["tables"][0]["members"][0].__setitem__("party_text", "UNKNOWN"),
        lambda d: d["items"].pop(),
        lambda d: d["items"][0]["native_paragraphs"].pop(),
        lambda d: d["source_contexts"].pop(),
        lambda d: d["method"]["native_methodology_paragraphs"].pop(),
        lambda d: d["method"]["glyph_legend"][0].__setitem__("glyph_text", "YES"),
        lambda d: d["source_cohort_reconciliation"].__setitem__("printed_house_rows", 435),
        lambda d: d.__setitem__("physical_page_count", 76),
        lambda d: d.__setitem__("unobserved_root_field", "drift"),
    ],
)
def test_complete_shape_refuses_whole_update(change):
    data = deepcopy(facts())
    change(data)
    with pytest.raises(ScorecardSourceError, match="omit or alter"):
        reader._facts(json.dumps(data).encode())


@pytest.mark.parametrize("statuses", [(404, 200), (200, 502)])
def test_transport_failure_never_becomes_empty(monkeypatch, statuses):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, statuses=statuses)


def test_source_bytes_asset_pin_and_final_url_drift_refuse(monkeypatch):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, bodies=[PDF, PDF + b"drift"])
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, suffix=b"\n")
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, final_url="https://example.org/source.pdf")


@pytest.mark.parametrize("callback", ["absent", "invalid"])
def test_observation_retention_required(monkeypatch, callback):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, callback=callback)


def test_unreviewed_editions_refuse_before_fetch():
    def no(*args, **kwargs):
        raise AssertionError("must refuse before source request")

    context = ScorecardContext(no, no)
    with pytest.raises(ScorecardSourceError, match="Unknown"):
        reader.acquire_scorecard(replace(reader.EDITION, edition_id="2012"), context)
    with pytest.raises(ScorecardSourceError, match="pinned private"):
        reader.acquire_scorecard(reader.EDITION, context)
