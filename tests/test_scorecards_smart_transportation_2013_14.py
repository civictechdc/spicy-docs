"""Synthetic literal source cells and whole-rendition refusal boundaries."""

import json
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import smart_transportation_2013_14 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7 bounded synthetic chamber original\n%%EOF"


def facts(chamber):
    headers, members, items = [], [], []
    for page, count in reader.PAGE_COUNTS[chamber].items():
        headers.append(
            {
                "physical_page": page,
                "publisher_name_text": "SMART Transportation Division" if page == 1 else "",
                "period_heading_texts": reader.PERIOD_HEADERS[chamber] if page == 1 else [],
                "ordered_roll_headers": reader.ROLL_HEADERS[chamber],
                "cosponsorship_header_text": "Cosponsor 3040" if chamber == "House" else "",
                "score_header_texts": reader.SCORE_HEADERS,
                "other_source_texts": ["State", "Member", "Party", "Notes"],
            }
        )
        for ordinal in range(1, count + 1):
            row = {
                "state_text": "AA",
                "district_text": str(ordinal) if chamber == "House" else "",
                "member_name_text": f"Synthetic {page}/{ordinal}",
                "party_text": "R",
                "roll_result_cells": ["R", "W", "nv", ""] + ["R"] * (len(reader.ROLL_HEADERS[chamber]) - 4),
                "cosponsorship_cell_text": "CS" if chamber == "House" and ordinal == 1 else "",
                "congress_score_text": "82",
                "since_2011_score_text": "NEW",
                "notes_text": "A synthetic native note.",
            }
            if page == 1 and ordinal == 1:
                row["congress_score_text"] = "#" if chamber == "Senate" else "*"
                if chamber == "House":
                    row["roll_result_cells"][0] = "*"
            if page == 1 and ordinal == 2 and chamber == "House":
                row.update(
                    member_name_text="VACANT",
                    party_text="",
                    roll_result_cells=[""] * 11,
                    cosponsorship_cell_text="",
                    congress_score_text="",
                    since_2011_score_text="",
                    notes_text="VACANT",
                )
            members.append({"physical_page": page, "row_ordinal": ordinal, "record": row})
    for n, header in enumerate(reader.ROLL_HEADERS[chamber], 1):
        narrative = None if chamber == "House" else f"RCV#{header[4:]}: A synthetic source narrative."
        bill, amendment = None, None
        if chamber == "Senate" and n in (7, 8):
            bill = "H.R. 5021"
            amendment = "S Amendment 3584" if n == 7 else None
            assert narrative is not None
            narrative += " " + bill + (", " + amendment if amendment else "")
        if chamber == "Senate" and n == 2:
            bill = "S601"
            assert narrative is not None
            narrative += " " + bill + " -- A source misspelling: Clouture."
        items.append(
            {
                "ordinal": n,
                "header_text": header,
                "roll_number_text": header[4:],
                "item_kind_text": "RCV",
                "session_text": "1" if n <= 6 else "2",
                "year_text": "2013" if n <= 6 else "2014",
                "narrative_text": narrative,
                "bill_citation_text": bill,
                "amendment_citation_text": amendment,
            }
        )
    if chamber == "House":
        items.append(
            {
                "ordinal": 12,
                "header_text": "Cosponsor 3040",
                "roll_number_text": None,
                "item_kind_text": "Cosponsor",
                "session_text": None,
                "year_text": None,
                "narrative_text": None,
                "bill_citation_text": None,
                "amendment_citation_text": None,
            }
        )
    legend = (
        "Scorecard Guide and Codes\nR signifies a synthetic publisher assessment\nblank is a source observation"
        if chamber == "Senate"
        else None
    )
    context_pages = (
        [
            {
                "physical_page": n,
                "native_text": "\n".join(i["narrative_text"] for i in items) + "\n" + legend
                if n == 5
                else (" " if n == 6 else "A synthetic native grid context"),
            }
            for n in range(1, 7)
        ]
        if chamber == "Senate"
        else []
    )
    return {
        "format_version": "smart-td-2013-14-qualified-source-facts/1",
        "source_sha256": sha256(PDF).hexdigest(),
        "source_page_count": 15 if chamber == "House" else 6,
        "chamber_text": chamber,
        "publisher_name_text": "SMART Transportation Division",
        "header_period_texts": reader.PERIOD_HEADERS[chamber],
        "score_header_texts": reader.SCORE_HEADERS,
        "grid_page_counts": reader.PAGE_COUNTS[chamber],
        "page_header_occurrences": headers,
        "members": members,
        "items": items,
        "roll_glyph_counts": dict(Counter(v for m in members for v in m["record"]["roll_result_cells"])),
        "cosponsorship_glyph_counts": dict(Counter(m["record"]["cosponsorship_cell_text"] for m in members))
        if chamber == "House"
        else {},
        "context_pages": context_pages,
        "source_legend_text": legend,
        "visually_blank_pages": [6] if chamber == "Senate" else [],
    }


def context(chamber, bodies=None, *, status=200, resolved_url=None, requests=2):
    sequence = iter(bodies or [PDF, PDF])
    return ScorecardContext(
        lambda url: CapturedBodyResponse(
            url, resolved_url or url, status, "application/pdf", "2026-10-04T00:00:00Z", next(sequence)
        ),
        lambda response, stage: {"capture_id": str(uuid4())},
        max_requests=requests,
    )


def candidate(monkeypatch, chamber, data=None):
    data = facts(chamber) if data is None else data
    monkeypatch.setitem(reader.SOURCE_SHA256, chamber, sha256(PDF).hexdigest())
    body = json.dumps(data).encode()
    monkeypatch.setitem(reader.QUALIFIED_SHA256, chamber, sha256(body).hexdigest())
    cls = (
        reader.SMARTTransportationHouse201314Reader
        if chamber == "House"
        else reader.SMARTTransportationSenate201314Reader
    )
    return cls(body, lambda source, body, stage: {"observation_id": str(uuid4())})


@pytest.mark.parametrize(
    "chamber,member_count,item_count,result_count", [("House", 435, 12, 5220), ("Senate", 100, 8, 800)]
)
def test_complete_source_cells_without_invented_scoring_or_identity(
    monkeypatch, chamber, member_count, item_count, result_count
):
    result = candidate(monkeypatch, chamber).acquire_scorecard(reader.EDITIONS[chamber], context(chamber))
    t = result.tables
    validate_scorecard_bundle(t)
    assert len(t["scorecard_members"]) == member_count and len(t["scorecard_items"]) == item_count
    assert (
        len(t["scorecard_member_ratings"]) == 2 * member_count
        and len(t["scorecard_member_item_results"]) == result_count
    )
    assert len(t["scorecard_metrics"]) == 2 and all(
        m["is_primary"] is None and m["value_unit_text"] is None and m["scale_text"] is None
        for m in t["scorecard_metrics"]
    )
    assert t["scorecard_metric_items"] == t["scorecard_metric_components"] == []
    assert all(
        r["action_text"] is None
        and r["metric_id"] is None
        and r["eligibility_text"] is None
        and r["counts_toward_metric"] is None
        for r in t["scorecard_member_item_results"]
    )
    assert all(
        m["publisher_member_id"] is None and m["identifiers_json"] is None and m["eligibility_text"] is None
        for m in t["scorecard_members"]
    )
    assert all(
        i["publisher_position_text"] is None and i["position_basis"] is None and i["item_date_text"] is None
        for i in t["scorecard_items"]
    )
    assert t["scorecards"][0]["year_text"] is None and t["scorecards"][0]["congress_text"] == "113"
    assert all(r["source_url"] == reader.SOURCE_URLS[chamber] for rows in t.values() for r in rows)
    assert [r["role"] for r in json.loads(t["scorecard_snapshots"][0]["capture_roles_json"])] == [
        "primary",
        "corroboration",
    ]


def test_house_blank_vacancy_star_and_cosponsor_are_literal(monkeypatch):
    t = candidate(monkeypatch, "House").acquire_scorecard(reader.EDITIONS["House"], context("House")).tables
    assert (
        t["scorecard_member_ratings"][0]["value_text"] == t["scorecard_member_ratings"][0]["value_status_text"] == "*"
    )
    assert t["scorecard_member_ratings"][0]["value_number"] is None
    assert (
        t["scorecard_member_ratings"][1]["value_text"] == "NEW"
        and t["scorecard_member_ratings"][1]["value_status_text"] == "NEW"
    )
    vacancy = t["scorecard_members"][1]
    assert vacancy["member_name"] == "VACANT" and vacancy["party"] == "" and vacancy["district"] == "2"
    ratings = [r for r in t["scorecard_member_ratings"] if r["publisher_member_key"] == vacancy["publisher_member_key"]]
    assert all(
        r["value_text"] == "" and r["value_number"] is None and json.loads(r["notes_text"])["native_empty_cell"]
        for r in ratings
    )
    assert t["scorecard_member_item_results"][11]["result_text"] == "CS"
    assert (
        t["scorecard_items"][11]["item_kind_text"] == "Cosponsor"
        and t["scorecard_items"][11]["roll_number_text"] is None
    )
    assert (
        t["scorecard_items"][11]["bill_citation_text"] is None
        and json.loads(t["scorecard_items"][11]["references_json"]) == []
    )
    assert len(t["scorecard_methodologies"]) == 1


def test_senate_exact_narratives_citations_repeated_bill_and_status(monkeypatch):
    t = candidate(monkeypatch, "Senate").acquire_scorecard(reader.EDITIONS["Senate"], context("Senate")).tables
    assert (
        t["scorecard_member_ratings"][0]["value_text"] == t["scorecard_member_ratings"][0]["value_status_text"] == "#"
    )
    assert t["scorecard_member_ratings"][0]["value_number"] is None
    assert t["scorecard_items"][1]["bill_citation_text"] == "S601"
    methods = {r["methodology_id"]: r["methodology_text"] for r in t["scorecard_methodologies"]}
    assert "Clouture" in methods["item:column:2"]
    assert len(t["scorecard_methodologies"]) == 10
    a, b = t["scorecard_items"][6:8]
    assert a["bill_citation_text"] == b["bill_citation_text"] == "H.R. 5021" and a["item_id"] != b["item_id"]
    assert a["amendment_citation_text"] == "S Amendment 3584"
    refs = json.loads(a["references_json"])
    assert [r["citation_text"] for r in refs] == ["H.R. 5021", "S Amendment 3584"]
    assert all("pdf:page=5;" in r["source_path"] for r in refs)
    assert all(m["district"] is None for m in t["scorecard_members"])


@pytest.mark.parametrize("chamber", ["House", "Senate"])
def test_stable_source_keys_fresh_evidence_and_observations(monkeypatch, chamber):
    r = candidate(monkeypatch, chamber)
    a = r.acquire_scorecard(reader.EDITIONS[chamber], context(chamber)).tables
    b = r.acquire_scorecard(reader.EDITIONS[chamber], context(chamber)).tables
    assert a["scorecard_snapshots"][0]["capture_ids_json"] != b["scorecard_snapshots"][0]["capture_ids_json"]
    assert a["scorecard_members"][0]["source_path"] != b["scorecard_members"][0]["source_path"]
    for table, field in (
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_items", "item_id"),
        ("scorecard_metrics", "metric_id"),
    ):
        assert [r[field] for r in a[table]] == [r[field] for r in b[table]]


@pytest.mark.parametrize(
    "mutation",
    [
        "lost-member",
        "lost-cell",
        "lost-header",
        "changed-period",
        "wrong-row-order",
        "unknown-glyph",
        "lowercase-cosponsor",
        "fabricated-house-bill",
        "changed-cell-count",
        "unknown-party",
        "lost-item",
    ],
)
def test_incomplete_or_changed_house_source_shape_refuses(mutation):
    data = facts("House")
    data["source_sha256"] = reader.SOURCE_SHA256["House"]
    if mutation == "lost-member":
        data["members"].pop()
    elif mutation == "lost-cell":
        data["members"][0]["record"]["roll_result_cells"].pop()
    elif mutation == "lost-header":
        data["page_header_occurrences"].pop()
    elif mutation == "changed-period":
        data["header_period_texts"] = ["A guessed annual score"]
    elif mutation == "wrong-row-order":
        data["members"][0]["row_ordinal"] = 2
    elif mutation == "unknown-glyph":
        data["members"][0]["record"]["roll_result_cells"][0] = "Yea"
    elif mutation == "lowercase-cosponsor":
        data["members"][0]["record"]["cosponsorship_cell_text"] = "cs"
    elif mutation == "fabricated-house-bill":
        data["items"][-1]["bill_citation_text"] = "H.R. 3040"
    elif mutation == "changed-cell-count":
        data["roll_glyph_counts"]["R"] += 1
    elif mutation == "unknown-party":
        data["members"][0]["record"]["party_text"] = "I"
    elif mutation == "lost-item":
        data["items"].pop()
    with pytest.raises(ScorecardSourceError, match="complete original chamber shape"):
        reader._facts(json.dumps(data).encode(), "House")


@pytest.mark.parametrize(
    "mutation",
    ["lost-native-page", "changed-legend", "wrong-item-narrative", "wrong-citation", "fake-cosponsor", "fake-district"],
)
def test_changed_senate_original_shape_refuses(mutation):
    data = facts("Senate")
    data["source_sha256"] = reader.SOURCE_SHA256["Senate"]
    if mutation == "lost-native-page":
        data["context_pages"].pop()
    elif mutation == "changed-legend":
        data["source_legend_text"] += "A guessed meaning for #"
    elif mutation == "wrong-item-narrative":
        data["items"][0]["narrative_text"] = "Invented narrative"
    elif mutation == "wrong-citation":
        data["items"][1]["bill_citation_text"] = "S. 601"
    elif mutation == "fake-cosponsor":
        data["members"][0]["record"]["cosponsorship_cell_text"] = "CS"
    elif mutation == "fake-district":
        data["members"][0]["record"]["district_text"] = "AL"
    with pytest.raises(ScorecardSourceError):
        reader._facts(json.dumps(data).encode(), "Senate")


@pytest.mark.parametrize("body", [b"", b"<html>challenge</html>", PDF[:-5], PDF + b"changed"])
def test_original_hash_or_pdf_drift_refuses(monkeypatch, body):
    r = candidate(monkeypatch, "House")
    with pytest.raises(ScorecardSourceError):
        r.acquire_scorecard(reader.EDITIONS["House"], context("House", [body, body]))


def test_stable_reread_and_request_bound_are_required(monkeypatch):
    r = candidate(monkeypatch, "House")
    with pytest.raises(ScorecardSourceError):
        r.acquire_scorecard(reader.EDITIONS["House"], context("House", [PDF, PDF + b"different"]))
    with pytest.raises(ScorecardSourceError):
        r.acquire_scorecard(reader.EDITIONS["House"], context("House", requests=1))


@pytest.mark.parametrize("status", [404, 403, 500])
def test_http_failure_is_not_empty_success(monkeypatch, status):
    with pytest.raises(ScorecardSourceError):
        candidate(monkeypatch, "Senate").acquire_scorecard(reader.EDITIONS["Senate"], context("Senate", status=status))


def test_wrong_source_custody_and_cross_chamber_asset_refuse(monkeypatch):
    r = candidate(monkeypatch, "Senate")
    with pytest.raises(ScorecardSourceError):
        r.acquire_scorecard(reader.EDITIONS["Senate"], context("Senate", resolved_url=reader.SOURCE_URLS["House"]))
    with pytest.raises(ScorecardSourceError):
        r.acquire_scorecard(reader.EDITIONS["House"], context("House"))


@pytest.mark.parametrize(
    "retained", [{}, {"observation_id": "not-opaque"}, {"observation_id": str(uuid4()).replace("-", "")}]
)
def test_private_retention_is_required_and_opaque(monkeypatch, retained):
    r = candidate(monkeypatch, "Senate")
    r = replace(r, retain_observations=lambda source, body, stage: retained)
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        r.acquire_scorecard(reader.EDITIONS["Senate"], context("Senate"))


def test_asset_pins_refuse_semantic_change(monkeypatch):
    r = candidate(monkeypatch, "Senate")
    r = replace(r, qualified_observations=r.qualified_observations + b" ")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        r.acquire_scorecard(reader.EDITIONS["Senate"], context("Senate"))


def test_named_list_checks_original_and_unknown_editions_refuse(monkeypatch):
    r = candidate(monkeypatch, "House")
    assert r.list_scorecards(context("House", [PDF])) == [reader.EDITIONS["House"]]
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(replace(reader.EDITIONS["House"], edition_id="guessed"), context("House"))
    with pytest.raises(ScorecardSourceError, match="private observations"):
        reader.acquire_scorecard(reader.EDITIONS["House"], context("House"))
