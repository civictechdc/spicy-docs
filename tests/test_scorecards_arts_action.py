"""Synthetic reviewed facts keep pictogram tiers and non-roll-call indicators intact."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import arts_action as arts
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/arts_action/synthetic.json").read_text())


def acquire(
    monkeypatch,
    *,
    change=None,
    source_change=None,
    status=200,
    callback_error=False,
    observation_id=None,
    policy="hash_only",
):
    data = deepcopy(fixture())
    if change:
        change(data)
    pdf = b"%PDF-1.7\nSynthetic source facts only\n%%EOF"
    data["source_sha256"] = sha256(pdf).hexdigest()
    body = json.dumps(data).encode()
    monkeypatch.setattr(arts, "SOURCE_SHA256", data["source_sha256"])
    monkeypatch.setattr(arts, "QUALIFIED_SHA256", sha256(body).hexdigest())
    monkeypatch.setattr(arts, "MEMBER_COUNTS", {"House": 3, "Senate": 1})
    monkeypatch.setattr(arts, "ITEM_COUNTS", {"House": 1, "Senate": 1})
    monkeypatch.setattr(arts, "POSITIVE_COUNTS", {"House": 1, "Senate": 1})
    monkeypatch.setattr(arts, "PAGE_COUNTS", {5: 3, 21: 1})
    calls, retained = [], []

    def fetch(url):
        assert url == arts.PDF
        calls.append(url)
        source = source_change(len(calls), pdf) if source_change else pdf
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", source)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private body or path must not appear in public diagnostics")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    result = arts.ArtsAction2026Reader(body, retain).acquire_scorecard(arts.EDITION, context)
    return result, calls, retained


def test_published_tiers_blank_na_and_literal_glyphs(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["double thumbs up", "N/A", None, "single thumbs up"]
    assert all(r["value_number"] is None for r in ratings)
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"✓", "x", "Ø", "o"}
    assert all(
        r["action_text"] is None and r["contribution_number"] is None
        for r in result.tables["scorecard_member_item_results"]
    )
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_metric_items"]
    )
    assert all("observation=" in r["source_path"] for r in ratings)
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    assert all(
        r["publisher_member_id"] is None and r["identifiers_json"] == "[]" for r in result.tables["scorecard_members"]
    )


def test_mixed_historical_roll_and_unanimous_bill_actions(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    house = next(r for r in result.tables["scorecard_items"] if r["chamber_text"] == "House")
    senate = next(r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate")
    assert house["congress_text"] == "118" and house["roll_number_text"] == "570"
    assert senate["congress_text"] is None and senate["roll_number_text"] is None
    assert senate["bill_citation_text"] == "S. 1"
    assert {r["kind"] for r in json.loads(senate["references_json"])} == {"bill"}
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert any("freshman" in r["methodology_text"] for r in result.tables["scorecard_methodologies"])
    assert next(r for r in result.tables["scorecard_members"] if r["chamber_text"] == "Senate")["district"] is None


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_pdf_preserves_prior_scope(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [1, 2])
def test_original_or_reread_source_drift_refuses(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        acquire(monkeypatch, source_change=lambda n, body: body + b"changed" if n == ordinal else body)


@pytest.mark.parametrize(
    "failure",
    [
        "missing_member",
        "duplicate_member",
        "missing_item",
        "duplicate_item",
        "missing_cell",
        "unknown_cell",
        "numeric_grade",
        "wrong_positive_count",
        "wrong_page",
        "source_id",
        "leadership_missing",
        "leadership_uncertain",
        "invented_senate_roll",
        "invented_congress",
        "missing_private_digest",
    ],
)
def test_incomplete_or_unsupported_reviewed_facts_refuse(monkeypatch, failure):
    def change(data):
        member = data["members"][0]
        item = data["items"][1]
        if failure == "missing_member":
            data["members"].pop()
        elif failure == "duplicate_member":
            data["members"][1] = deepcopy(member)
        elif failure == "missing_item":
            data["items"].pop()
        elif failure == "duplicate_item":
            data["items"][1] = deepcopy(data["items"][0])
        elif failure == "missing_cell":
            member["record"]["item_results"].clear()
        elif failure == "unknown_cell":
            member["record"]["item_results"]["1"] = "+"
        elif failure == "numeric_grade":
            member["record"]["published_rating"] = "100%"
        elif failure == "wrong_positive_count":
            member["record"]["published_rating"] = None
        elif failure == "wrong_page":
            member["evidence"]["physical_page"] = 19
        elif failure == "source_id":
            member["record"]["party_text"] = "unknown"
        elif failure == "leadership_missing":
            data["leadership"].pop()
        elif failure == "leadership_uncertain":
            data["leadership"][0]["record"]["uncertainties"] = ["Unreadable"]
        elif failure == "invented_senate_roll":
            item["record"]["roll_number_text"] = "42"
        elif failure == "invented_congress":
            item["record"]["congress_text"] = "119"
        elif failure == "missing_private_digest":
            member["evidence"]["outcome_sha256"] = "unknown"

    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        acquire(monkeypatch, change=change)


@pytest.mark.parametrize("identifier", ["not-a-uuid", str(uuid4()).upper()])
def test_private_retention_requires_opaque_identity(monkeypatch, identifier):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, observation_id=identifier)


def test_private_callback_error_is_scrubbed(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(monkeypatch, callback_error=True)
    assert "Private body" not in str(error.value)


def test_reader_requires_pinned_facts_and_exact_edition():
    context = ScorecardContext(lambda url: None, lambda response, *, stage: {})
    with pytest.raises(ScorecardSourceError, match="pinned reviewed"):
        arts.acquire_scorecard(arts.EDITION, context)
    with pytest.raises(ScorecardSourceError, match="reviewed 2026"):
        arts.acquire_scorecard(replace(arts.EDITION, year="2024"), context)
