"""UAW admission, literal agreement cells, vacancy and source-only identifiers."""

import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import uaw
from spicy_docs.sources.scorecards.common import (
    ScorecardContext,
    ScorecardSourceError,
    SourceDocument,
    validate_scorecard_bundle,
)
from spicy_docs.transport.captured import CapturedBodyResponse

HTML = Path(__file__).parent / "fixtures/scorecards/uaw/senate-2019.html"
PDF = b"%PDF-1.7 bounded synthetic original\n%%EOF"
STATES = [
    "AK",
    "AL",
    "AR",
    "AZ",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "IA",
    "ID",
    "IL",
    "IN",
    "KS",
    "KY",
    "LA",
    "MA",
    "MD",
    "ME",
    "MI",
    "MN",
    "MO",
    "MS",
    "MT",
    "NC",
    "ND",
    "NE",
    "NH",
    "NI",
    "NM",
    "NV",
    "NY",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VA",
    "VT",
    "WA",
    "WI",
    "WV",
    "WY",
]


def facts():
    members, headings, offset = [], [], 0
    for page, count in uaw.PAGE_MEMBERS.items():
        page_states = STATES[offset : offset + count // 2]
        offset += count // 2
        for state in page_states:
            headings.append({"physical_page": page, "state_text": state})
            for n in (1, 2):
                name = "Vacant" if state == "GA" and n == 1 else f"Synthetic {state} {n}"
                values = [None] * 9 if name == "Vacant" else ["+", "–", "X", "I"] + ["+"] * 5
                value = None if name == "Vacant" else "44"
                raw = name if name == "Vacant" else " ".join([name, *map(str, values), str(value)])
                members.append(
                    {
                        "physical_page": page,
                        "row_ordinal": sum(m["physical_page"] == page for m in members) + 1,
                        "record": {
                            "state_text": state,
                            "member_name_text": name,
                            "value_text": value,
                            "result_cells": values,
                        },
                        "raw_authored_line": raw,
                    }
                )
    return {
        "format_version": "uaw-senate-2019-source-facts/1",
        "source_sha256": uaw.SOURCE_SHA256,
        "source_page_count": 6,
        "members": members,
        "state_headings": headings,
        "positions": [uaw.POSITIONS] * 6,
        "items": [{"ordinal_text": str(n), "title_text": f"Synthetic native footer title {n}"} for n in range(1, 10)],
        "context_pages": [
            {
                "physical_page": p,
                "native_authored_text": f"Source page {p}\n+ For UAW\n– Against UAW\nX Absent\nI Not eligible",
            }
            for p in range(1, 7)
        ],
    }


def acquire(
    monkeypatch, *, statuses=None, bodies=None, final_url=None, asset_suffix=b"", retain=True, bad_receipt=False
):
    monkeypatch.setattr(uaw, "SOURCE_SHA256", sha256(PDF).hexdigest())
    data = facts()
    asset = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(uaw, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, captures, retained = [], [], []
    original_html = HTML.read_bytes()

    def fetch(url):
        n = len(calls)
        calls.append(url)
        return CapturedBodyResponse(
            url,
            final_url or url,
            statuses[n] if statuses else 200,
            "application/pdf" if url == uaw.PDF_URL else "text/html",
            "2026-10-04T00:00:00Z",
            bodies[n] if bodies else PDF if url == uaw.PDF_URL else original_html,
        )

    def capture(response, **kwargs):
        identity = str(uuid4())
        captures.append(identity)
        return {"capture_id": identity}

    def retention(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": "not-a-uuid" if bad_receipt else str(uuid4())}

    context = ScorecardContext(fetch, capture)
    if retain:
        result = uaw.UAWReader(asset + asset_suffix, retention).acquire_scorecard(uaw.EDITION, context)
    else:
        result = uaw.acquire_scorecard(uaw.EDITION, context, qualified_observations=asset)
    return result, calls, captures, retained


def document(body):
    return SourceDocument(
        str(uuid4()), CapturedBodyResponse(uaw.PAGE_URL, uaw.PAGE_URL, 200, "text/html", "2026-10-04T00:00:00Z", body)
    )


def test_complete_edition_literal_scores_and_all_source_cells(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [uaw.PAGE_URL, uaw.PDF_URL, uaw.PAGE_URL, uaw.PDF_URL]
    assert len(set(captures)) == 4 and len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 100
    assert len(result.tables["scorecard_member_ratings"]) == 99
    assert len(result.tables["scorecard_member_item_results"]) == 900
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"+", "–", "X", "I", None}
    assert all(r["value_text"] == r["value_number"] == "44" for r in result.tables["scorecard_member_ratings"])
    assert all(
        r["action_text"] is r["contribution_number"] is r["eligibility_text"] is None
        for r in result.tables["scorecard_member_item_results"]
    )
    assert all(
        r["identifiers_json"] is r["publisher_member_id"] is r["party"] is r["district"] is None
        for r in result.tables["scorecard_members"]
    )
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert result.tables["scorecards"][0]["year_text"] == "2019"
    assert result.tables["scorecards"][0]["source_url"] == uaw.PDF_URL


def test_sole_numeric_column_does_not_invent_a_primary_metric_designation(monkeypatch):
    result, *_ = acquire(monkeypatch)
    metric = result.tables["scorecard_metrics"][0]
    assert metric["name"] == uaw.VALUE_NAME
    assert metric["value_unit_text"] == "Percentage"
    assert metric["chamber_text"] == "Senate"
    assert metric["is_primary"] is None


def test_vacancy_is_preserved_with_blank_score_and_nine_blank_cells(monkeypatch):
    result, *_ = acquire(monkeypatch)
    vacant = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Vacant")
    assert vacant["state"] == "GA" and vacant["eligibility_text"] is None
    assert json.loads(vacant["notes_text"])["native_grid_fields"]["value_text"] is None
    assert not any(
        r["publisher_member_key"] == vacant["publisher_member_key"] for r in result.tables["scorecard_member_ratings"]
    )
    cells = [
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == vacant["publisher_member_key"]
    ]
    assert len(cells) == 9 and all(r["result_text"] is None for r in cells)


def test_native_state_and_names_are_not_corrected(monkeypatch):
    result, *_ = acquire(monkeypatch)
    native = [r for r in result.tables["scorecard_members"] if r["state"] == "NI"]
    assert len(native) == 2
    assert all("NI" in r["publisher_member_key"] and r["member_name"].startswith("Synthetic NI") for r in native)
    assert not any(r["state"] == "NJ" for r in result.tables["scorecard_members"])


def test_items_keep_pdf_titles_and_distinct_html_narratives(monkeypatch):
    result, *_ = acquire(monkeypatch)
    items = result.tables["scorecard_items"]
    assert [r["publisher_item_id"] for r in items] == list(map(str, range(1, 10)))
    assert [r["publisher_position_text"] for r in items] == uaw.POSITIONS
    assert all(r["item_kind_text"] == "SENATE VOTES" and r["position_basis"] == "explicit" for r in items)
    assert all(
        r["roll_number_text"]
        is r["bill_citation_text"]
        is r["congress_text"]
        is r["session_text"]
        is r["item_date_text"]
        is None
        for r in items
    )
    assert all(r["references_json"] == "[]" for r in items)
    narratives = [r for r in result.tables["scorecard_methodologies"] if r["methodology_id"].startswith("item:")]
    assert len(narratives) == 9 and all(r["source_url"] == uaw.PAGE_URL for r in narratives)
    assert (
        "No bill or roll-call identifier is stated." in json.loads(narratives[7]["methodology_text"])["paragraph_text"]
    )
    assert items[7]["title"] != json.loads(narratives[7]["methodology_text"])["heading_text"]
    assert all(
        r["weight_text"] is r["weight_number"] is r["contribution_rule_text"] is None
        for r in result.tables["scorecard_metric_items"]
    )


def test_fresh_observations_leave_literal_member_fields_stable(monkeypatch):
    left, *_ = acquire(monkeypatch)
    right, *_ = acquire(monkeypatch)
    for a, b in zip(left.tables["scorecard_members"], right.tables["scorecard_members"], strict=True):
        assert a["publisher_member_key"] == b["publisher_member_key"] and a["notes_text"] == b["notes_text"]
        assert a["source_path"] != b["source_path"] and a["capture_id"] != b["capture_id"]
    roles = json.loads(left.tables["scorecard_snapshots"][0]["capture_roles_json"])
    assert Counter(r["role"] for r in roles) == {"primary": 2, "corroboration": 2}


@pytest.mark.parametrize("slot", [0, 1, 2, 3])
def test_each_failed_source_refuses(monkeypatch, slot):
    statuses = [200] * 4
    statuses[slot] = 404
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        acquire(monkeypatch, statuses=statuses)


@pytest.mark.parametrize("slot", [0, 1, 2, 3])
def test_empty_source_is_not_zero_scorecards(monkeypatch, slot):
    bodies = [HTML.read_bytes(), PDF, HTML.read_bytes(), PDF]
    bodies[slot] = b""
    with pytest.raises(ScorecardSourceError, match="empty"):
        acquire(monkeypatch, bodies=bodies)


def test_changed_pdf_refuses_even_on_stable_reread(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="requalification"):
        acquire(monkeypatch, bodies=[HTML.read_bytes(), PDF + b" ", HTML.read_bytes(), PDF + b" "])


def test_changed_narrative_reread_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(
            monkeypatch,
            bodies=[
                HTML.read_bytes(),
                PDF,
                HTML.read_bytes().replace(b"Source supports", b"Changed publisher supports"),
                PDF,
            ],
        )


@pytest.mark.parametrize("suffix", [b" ", b"\n"])
def test_changed_private_asset_refuses(monkeypatch, suffix):
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        acquire(monkeypatch, asset_suffix=suffix)


def test_missing_private_retention_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained independently qualified"):
        acquire(monkeypatch, retain=False)


def test_invalid_private_observation_id_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, bad_receipt=True)


@pytest.mark.parametrize(
    "mutation",
    [
        "member",
        "page",
        "state",
        "duplicate",
        "result",
        "blank-named-cell",
        "vacancy-score",
        "vacancy-result",
        "vacancy-name",
        "raw-line",
        "item",
        "position",
        "heading",
        "contexts",
    ],
)
def test_missing_or_invalid_qualified_shape_refuses(mutation):
    data = deepcopy(facts())
    if mutation == "member":
        data["members"].pop()
    elif mutation == "page":
        data["members"][0]["physical_page"] = 6
    elif mutation == "state":
        data["members"][0]["record"]["state_text"] = "AKX"
    elif mutation == "duplicate":
        data["members"][1]["record"] = dict(data["members"][0]["record"])
    elif mutation == "result":
        data["members"][0]["record"]["result_cells"].pop()
    elif mutation == "blank-named-cell":
        data["members"][0]["record"]["result_cells"][0] = None
    elif mutation == "vacancy-score":
        next(r["record"] for r in data["members"] if r["record"]["member_name_text"] == "Vacant")["value_text"] = "0"
    elif mutation == "vacancy-result":
        next(r["record"] for r in data["members"] if r["record"]["member_name_text"] == "Vacant")["result_cells"][0] = (
            "I"
        )
    elif mutation == "vacancy-name":
        next(r["record"] for r in data["members"] if r["record"]["member_name_text"] == "Vacant")[
            "member_name_text"
        ] = "Unknown member"
    elif mutation == "raw-line":
        data["members"][0]["raw_authored_line"] = "Wrong source row"
    elif mutation == "item":
        data["items"].pop()
    elif mutation == "position":
        data["positions"][0] = list(reversed(uaw.POSITIONS))
    elif mutation == "heading":
        data["state_headings"].pop()
    elif mutation == "contexts":
        data["context_pages"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified source shape"):
        uaw._facts(data)


@pytest.mark.parametrize(
    "replacement",
    [
        ("KEY VOTES IN 2019", "KEY VOTES IN 2020"),
        ("US SENATE", "US HOUSE"),
        ("1. SYNTHETIC", "2. SYNTHETIC"),
        ("senate-vote-record-2019.pdf", "senate-vote-record-2020.pdf"),
        ("<p><strong>9.", "<aside><strong>9."),
    ],
)
def test_original_html_shape_drift_refuses(replacement):
    body = HTML.read_bytes().replace(replacement[0].encode(), replacement[1].encode())
    with pytest.raises(ScorecardSourceError):
        uaw._page_facts(document(body))


def test_listing_proves_original_link_without_claiming_other_editions():
    calls = []

    def fetch(url):
        calls.append(url)
        return document(HTML.read_bytes()).response

    context = ScorecardContext(fetch, lambda *args, **kwargs: {"capture_id": str(uuid4())})
    assert uaw.list_scorecards(context) == (uaw.EDITION,) and calls == [uaw.PAGE_URL]
