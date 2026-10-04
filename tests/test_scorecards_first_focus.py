"""Synthetic tier renditions exercise literal source shapes and complete-scope refusal."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import first_focus as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture(edition):
    return json.loads((Path(__file__).parent / "fixtures/scorecards/first_focus" / (edition + ".json")).read_text())


def acquire(
    monkeypatch,
    edition="2026",
    *,
    change=None,
    source_change=None,
    status=200,
    callback_error=False,
    observation_id=None,
    list_source=False,
):
    data = deepcopy(fixture(edition))
    if change:
        change(data)
    source = b"%PDF-1.7\nSynthetic source only\n%%EOF"
    data["source_sha256"] = sha256(source).hexdigest()
    body = json.dumps(data).encode()
    spec = dict(reader.SPECS[edition])
    spec.update(
        source_sha256=data["source_sha256"],
        qualified_sha256=sha256(body).hexdigest(),
        member_counts=fixture(edition)["member_counts"],
        tier_counts=fixture(edition)["tier_counts"],
        item_counts=fixture(edition)["item_counts"],
        item_page_counts={9: 1, 15: 3 if edition == "2026" else 2},
    )
    monkeypatch.setitem(reader.SPECS, edition, spec)
    calls, retained = [], []

    def fetch(url):
        assert url == spec["url"]
        calls.append(url)
        current = source_change(len(calls), source) if source_change else source
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", current)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private model output and credentials must stay private")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex})
    selected = reader.FirstFocusPDFReader(body, retain)
    if list_source:
        return selected.list_scorecards(context), calls, retained
    return selected.acquire_scorecard(reader.EDITIONS[edition], context), calls, retained


@pytest.mark.parametrize("edition", ["2026", "2025"])
def test_complete_named_tier_scope_has_no_invented_scores_or_member_grid(monkeypatch, edition):
    result, calls, retained = acquire(monkeypatch, edition)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    assert result.scorecard_id == "first_focus:" + edition
    assert result.tables["scorecards"][0]["session_text"] == (None if edition == "2026" else "1")
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["CHAMPIONS", "DEFENDERS"]
    assert all(r["value_number"] is None for r in ratings)
    assert result.tables["scorecard_member_item_results"] == []
    assert len(result.tables["scorecard_metrics"]) == 1
    assert result.tables["scorecard_metrics"][0]["value_unit_text"] == "tier"
    members = result.tables["scorecard_members"]
    assert members[0]["district"] == ("At Large" if edition == "2026" else None)
    assert members[1]["district"] is None
    assert all(m["publisher_member_id"] is None and m["identifiers_json"] == "[]" for m in members)
    assert all("observation=" in r["source_path"] for r in ratings)
    methods = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert methods["all_member_ratings_disclosed"] is False and methods["member_item_grid_disclosed"] is False
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_metric_items"]
    )
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_mixed_position_untitled_item_and_duplicate_citations_survive(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    items = result.tables["scorecard_items"]
    assert items[0]["publisher_position_text"] == "MIXED"
    assert items[0]["roll_number_text"] == "42" and items[0]["session_text"] == "2"
    assert items[0]["bill_citation_text"] == "HB1" and items[0]["amendment_citation_text"] is None
    duplicates = [i for i in items if i["bill_citation_text"] == "H.R.E.S. 81"]
    assert len(duplicates) == 2 and len({i["item_id"] for i in duplicates}) == 2
    untitled = next(i for i in items if i["title"] is None)
    assert untitled["bill_citation_text"] is None and untitled["references_json"] == "[]"
    assert untitled["roll_number_text"] is None and untitled["publisher_item_id"] is None


def test_monitor_position_is_literal_and_not_support(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2025")
    assert result.tables["scorecard_items"][1]["publisher_position_text"] == "MONITOR"


@pytest.mark.parametrize("edition", ["2026", "2025"])
def test_listing_is_named_and_source_verified(monkeypatch, edition):
    editions, calls, retained = acquire(monkeypatch, edition, list_source=True)
    assert editions == (reader.EDITIONS[edition],) and len(calls) == 1 and not retained


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_failure_refuses_without_empty_snapshot(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [1, 2])
def test_original_or_reread_drift_refuses(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        acquire(monkeypatch, source_change=lambda n, body: body + b"changed" if n == ordinal else body)


@pytest.mark.parametrize(
    "failure",
    [
        "missing_member",
        "duplicate_member",
        "wrong_tier",
        "invented_numeric_scope",
        "missing_item",
        "duplicate_occurrence",
        "invented_bill_roll",
        "invented_untitled_citation",
        "missing_position",
        "wrong_period",
        "wrong_edition",
        "senate_district",
        "invalid_evidence",
    ],
)
def test_incomplete_or_invented_semantic_facts_refuse(monkeypatch, failure):
    def change(data):
        if failure == "missing_member":
            data["members"].pop()
        elif failure == "duplicate_member":
            data["members"][1] = deepcopy(data["members"][0])
        elif failure == "wrong_tier":
            data["members"][1]["record"]["tier_text"] = "A+"
        elif failure == "invented_numeric_scope":
            data["front"]["record"]["all_member_ratings_disclosed"] = True
        elif failure == "missing_item":
            data["items"].pop()
        elif failure == "duplicate_occurrence":
            data["items"][2]["source_ordinal_on_page"] = 0
        elif failure == "invented_bill_roll":
            data["items"][1]["record"]["roll_number_text"] = "7"
        elif failure == "invented_untitled_citation":
            data["items"][-1]["record"]["bill_citations"] = ["H.R. 1234"]
        elif failure == "missing_position":
            data["items"][0]["record"]["publisher_position_text"] = ""
        elif failure == "wrong_period":
            data["front"]["record"]["period_text"] = "Unknown"
        elif failure == "wrong_edition":
            data["edition_key"] = "2025"
        elif failure == "senate_district":
            data["members"][1]["record"]["district_text"] = "1"
        elif failure == "invalid_evidence":
            data["members"][0]["evidence"]["physical_pages"] = [99]

    with pytest.raises(ScorecardSourceError, match="complete reviewed|qualification pin|configured reviewed"):
        acquire(monkeypatch, change=change)


def test_private_retention_required_and_error_scrubbed(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="not retained privately") as exc:
        acquire(monkeypatch, callback_error=True)
    assert "credentials" not in str(exc.value)
    with pytest.raises(ScorecardSourceError, match="private observation retention"):
        reader.acquire_scorecard(reader.EDITIONS["2026"], None)


def test_observation_identity_is_opaque_and_canonical(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="not retained privately"):
        acquire(monkeypatch, observation_id="/private/model-output.json")


def test_wrong_edition_configuration_or_pin_refuses():
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        reader._qualified(b"{}", "2026", reader.SPECS["2026"])
    with pytest.raises(ScorecardSourceError, match="reviewed named"):
        reader._spec("2024")
    configured = reader.FirstFocusPDFReader(json.dumps({"edition_key": "2026"}).encode(), lambda *a: {})
    with pytest.raises(ScorecardSourceError, match="configured reviewed"):
        configured.acquire_scorecard(replace(reader.EDITIONS["2026"], congress="118"), None)
