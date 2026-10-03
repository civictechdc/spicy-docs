"""Synthetic HRC facts test admission; production source bytes remain private."""

from __future__ import annotations

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import hrc
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.sources.scorecards.hrc_outcomes import HOUSE_ITEMS, RATING_PERIODS, SENATE_ITEMS
from spicy_docs.transport.captured import CapturedBodyResponse


def _facts():
    data: dict = {
        name: [] for name in ("members", "items", "notes", "result_definitions", "scoring_notes", "vacant_seats")
    }
    data.update(format_version="hrc-qualified-118/1", source_sha256="", qualification_receipts=[])

    def add(group, record, chamber, page):
        data[group].append(
            {
                "chamber": chamber,
                "record": record,
                "evidence": {
                    "physical_page": page,
                    "outcome_path": "private/unchanged.json",
                    "outcome_sha256": "1" * 64,
                    "observation_sha256": "2" * 64,
                    "json_pointer": f"/{group}/{len(data[group])}",
                    "schema_version": "hrc-118-source-facts/3",
                },
            }
        )

    counts = {
        4: 40,
        5: 40,
        6: 20,
        **dict(zip(range(10, 27), (26, 31, 29, 29, 27, 27, 27, 27, 25, 28, 28, 28, 27, 30, 27, 18, 6), strict=True)),
    }
    for page, count in counts.items():
        chamber, items = ("Senate", SENATE_ITEMS) if page < 10 else ("House", HOUSE_ITEMS)
        for number in range(count):
            add(
                "members",
                {
                    "member_name_text": f"Synthetic {page} {number}",
                    "party_text": "(D)",
                    "state_text": "SOURCE STATE",
                    "district_text": str(number + 1) if chamber == "House" else None,
                    "footnote_markers": ["1"] if number == 0 else [],
                    "ratings": [{"period_text": period, "value_text": "100"} for period in RATING_PERIODS],
                    "item_results": [{"item_key": item, "result_text": "○"} for item in items],
                },
                chamber,
                page,
            )
    for chamber, items, page, note_count in (("Senate", SENATE_ITEMS, 3, 7), ("House", HOUSE_ITEMS, 7, 24)):
        for item in items:
            add(
                "items",
                {
                    "item_key": item,
                    "category_text": None,
                    "title_text": f"Synthetic item {item}",
                    "description_text": "PRIVATE NARRATIVE MUST NOT LEAK INTO PUBLIC CAPTURE",
                    "publisher_target_text": "Source supports this action.",
                    "date_text": None,
                    "congress_text": "118th Congress",
                    "session_text": None,
                    "roll_number_text": None,
                    "bill_citations": ["H.R. 1"],
                    "amendment_citations": [],
                },
                chamber,
                page,
            )
        for number in range(1, note_count + 1):
            add(
                "notes",
                {"marker_text": str(number), "text": f"Literal note {chamber} {number}."},
                chamber,
                6 if chamber == "Senate" else 26,
            )
        for glyph in ("●", "○", "⊗", "P", "^") if chamber == "Senate" else ("●", "○", "⊗", "P"):
            add(
                "result_definitions",
                {"result_text": glyph, "meaning_text": "House Score" if glyph == "^" else "Literal legend meaning"},
                chamber,
                6 if chamber == "Senate" else 26,
            )
    add("scoring_notes", "Literal delegate scoring note.", "House", 26)
    add(
        "vacant_seats",
        {
            "label_text": "Vacant",
            "state_text": "NEW JERSEY",
            "district_text": "9",
            "footnote_markers": ["11"],
            "ratings": [{"period_text": p, "value_text": "N/A"} for p in RATING_PERIODS],
            "item_results": [{"item_key": item, "result_text": None} for item in HOUSE_ITEMS],
        },
        "House",
        19,
    )
    data["members"][0]["record"]["ratings"][1]["value_text"] = "100^"
    data["members"][100]["record"]["ratings"][2]["value_text"] = "NA"
    data["members"][101]["record"]["ratings"][2]["value_text"] = "N/A"
    return data


@pytest.fixture
def fixture(monkeypatch):
    source = b"%PDF-synthetic HRC fixture\n%%EOF"
    monkeypatch.setattr(hrc, "SOURCE_SHA256", sha256(source).hexdigest())
    data = _facts()
    data["source_sha256"] = hrc.SOURCE_SHA256

    def pin(value):
        body = json.dumps(value, ensure_ascii=False).encode()
        monkeypatch.setattr(hrc, "QUALIFIED_SHA256", sha256(body).hexdigest())
        return body

    body = pin(data)
    public_captures, private_retention = [], []

    def capture(response, **kwargs):
        public_captures.append(response)
        return {"capture_id": str(uuid4())}

    def retain(document, exact_bytes, **kwargs):
        private_retention.append((document, exact_bytes))
        return {"observation_id": str(uuid4())}

    def context(*, payload=source, status=200, policy="hash_only"):
        return ScorecardContext(
            fetch=lambda url: CapturedBodyResponse(
                url, url, status, "application/pdf", "2026-10-03T00:00:00Z", payload
            ),
            capture=capture,
            evidence_policy=policy,
        )

    return data, body, pin, context, retain, public_captures, private_retention


def test_complete_source_mapping_preserves_literals_and_vacancy_disposition(fixture):
    _, body, _, context, retain, public, private = fixture
    result = hrc.HRCReader(body, retain).acquire_scorecard(hrc.EDITION, context())
    assert hrc.HRCReader(body, retain).parser_version == hrc.parser_version
    tables = result.tables
    assert {
        name: len(tables[name])
        for name in (
            "scorecard_members",
            "scorecard_member_ratings",
            "scorecard_member_item_results",
            "scorecard_items",
        )
    } == {
        "scorecard_members": 540,
        "scorecard_member_ratings": 1620,
        "scorecard_member_item_results": 19540,
        "scorecard_items": 56,
    }
    assert not any(r["member_name"] == "Vacant" for r in tables["scorecard_members"])
    by_value = {r["value_text"]: r for r in tables["scorecard_member_ratings"]}
    assert "NA" not in by_value
    assert by_value["N/A"]["value_number"] is None
    assert by_value["100^"]["value_number"] is None
    assert by_value["100^"]["metric_id"] == "House:117th%20SCORE"
    assert by_value["100^"]["notes_text"] == "House Score"
    assert all(r["value_unit_text"] is None for r in tables["scorecard_metrics"])
    assert all(r["period_text"] is None for r in tables["scorecard_members"])
    assert all(
        r["metric_id"] is None and r["participation_id"] is None for r in tables["scorecard_member_item_results"]
    )
    assert tables["scorecard_metric_items"] == []
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert "non-member disposition" in result.completeness_rule
    assert len(public) == len(private) == 1
    assert private[0][1] == body and public[0].body != body
    assert json.loads(private[0][1])["members"][100]["record"]["ratings"][2]["value_text"] == "NA"
    normalized = next(
        row
        for row in tables["scorecard_member_ratings"]
        if row["publisher_member_key"] == tables["scorecard_members"][100]["publisher_member_key"]
        and row["metric_id"] == "House:116th%20SCORE"
    )
    assert normalized["value_text"] == "N/A" and normalized["value_number"] is None
    assert json.loads(private[0][1])["vacant_seats"][0]["record"]["item_results"][0]["result_text"] is None
    rendered = json.dumps(tables)
    assert "PRIVATE NARRATIVE" not in rendered and "private/unchanged.json" not in rendered


def test_metadata_only_locators_are_opaque_not_content_hashes(fixture):
    _, body, _, context, retain, _, _ = fixture
    result = hrc.HRCReader(body, retain).acquire_scorecard(hrc.EDITION, context(policy="metadata_only"))
    rendered = json.dumps(result.tables)
    assert hrc.SOURCE_SHA256 not in rendered and hrc.QUALIFIED_SHA256 not in rendered
    location = result.tables["scorecard_members"][0]["source_path"]
    assert isinstance(location, str) and "observation=" in location


@pytest.mark.parametrize(
    "status,payload,match", [(404, b"missing", "HTTP 404"), (200, b"", "empty"), (200, b"changed PDF", "differs")]
)
def test_failed_or_changed_source_refuses_before_retention(fixture, status, payload, match):
    _, body, _, context, retain, public, private = fixture
    with pytest.raises(ScorecardSourceError, match=match):
        hrc.HRCReader(body, retain).acquire_scorecard(hrc.EDITION, context(payload=payload, status=status))
    assert len(public) == 1 and private == []


def test_unqualified_observation_bytes_refuse_before_fetch(fixture):
    _, body, _, context, retain, public, private = fixture
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        hrc.HRCReader(body + b" ", retain).acquire_scorecard(hrc.EDITION, context())
    assert public == private == []


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_member",
        "missing_state",
        "missing_district",
        "duplicate_result",
        "missing_note",
        "vacancy_vote",
        "ordinary_blank",
    ],
)
def test_complete_scope_validation_is_stronger_than_crop_shape(fixture, mutation):
    data, _, pin, context, retain, public, _ = fixture
    bad = deepcopy(data)
    if mutation == "missing_member":
        bad["members"].pop()
    elif mutation == "missing_state":
        bad["members"][0]["record"]["state_text"] = None
    elif mutation == "missing_district":
        bad["members"][100]["record"]["district_text"] = None
    elif mutation == "duplicate_result":
        bad["members"][0]["record"]["item_results"][0]["item_key"] = "B"
    elif mutation == "missing_note":
        bad["notes"].pop()
    elif mutation == "vacancy_vote":
        bad["vacant_seats"][0]["record"]["item_results"][0]["result_text"] = "N/A"
    else:
        bad["members"][0]["record"]["item_results"][0]["result_text"] = None
    with pytest.raises(ScorecardSourceError, match="incomplete or inconsistent"):
        hrc.HRCReader(pin(bad), retain).acquire_scorecard(hrc.EDITION, context())
    assert public == []


@pytest.mark.parametrize("receipt", [{}, {"observation_id": "private/path"}, {"observation_id": "1" * 64}])
def test_private_retention_requires_opaque_uuid(fixture, receipt):
    _, body, _, context, _, _, _ = fixture
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        hrc.HRCReader(body, lambda *args, **kwargs: receipt).acquire_scorecard(hrc.EDITION, context())


def test_private_retention_failure_does_not_echo_private_text(fixture):
    _, body, _, context, _, _, _ = fixture

    def failed(*args, **kwargs):
        raise RuntimeError("PRIVATE CREDENTIAL source body")

    with pytest.raises(ScorecardSourceError) as caught:
        hrc.HRCReader(body, failed).acquire_scorecard(hrc.EDITION, context())
    assert "PRIVATE" not in str(caught.value) and caught.value.__suppress_context__


def test_module_requires_explicit_retained_observations(fixture):
    from spicy_docs.sources.scorecards import get_adapter

    assert get_adapter("hrc") is hrc
    _, _, _, context, _, public, _ = fixture
    with pytest.raises(ScorecardSourceError, match="pinned observations"):
        hrc.acquire_scorecard(hrc.EDITION, context())
    assert public == []


def test_list_scope_is_only_supported_closed_edition(fixture):
    _, _, _, context, _, _, _ = fixture
    body = f'<a href="{hrc.PDF}">118th Congress</a>'.encode()
    assert hrc.list_scorecards(context(payload=body)) == (hrc.EDITION,)
    assert not hrc.EDITION.is_current
    with pytest.raises(ScorecardSourceError, match="index no longer"):
        hrc.list_scorecards(context(payload=b"<html>new unsupported edition</html>"))
