"""Synthetic PDF facts exercise source periods, literal glyphs and snapshot refusal."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import nfib_pdf as nfib
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture(edition):
    return json.loads((Path(__file__).parent / "fixtures/scorecards/nfib_pdf" / (edition + ".json")).read_text())


def acquire(
    monkeypatch,
    edition="118-final",
    *,
    change=None,
    source_change=None,
    status=200,
    callback_error=False,
    observation_id=None,
    policy="hash_only",
    list_source=False,
):
    data = deepcopy(fixture(edition))
    if change:
        change(data)
    source = b"%PDF-1.7\nSynthetic source only\n%%EOF"
    data["source_sha256"] = sha256(source).hexdigest()
    body = json.dumps(data).encode()
    spec = dict(nfib.SPECS[edition])
    spec.update(
        source_sha256=data["source_sha256"],
        qualified_sha256=sha256(body).hexdigest(),
        member_counts={"House": 3, "Senate": 1},
        item_counts=fixture(edition)["item_counts"],
        page_counts={8: 3, 30: 1},
    )
    monkeypatch.setitem(nfib.SPECS, edition, spec)
    calls, retained = [], []

    def fetch(url):
        assert url == spec["url"]
        calls.append(url)
        current = source_change(len(calls), source) if source_change else source
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", current)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private body and credential must never appear in diagnostics")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    reader = nfib.NFIBPDFReader(body, retain)
    if list_source:
        return reader.list_scorecards(context), calls, retained
    result = reader.acquire_scorecard(nfib.EDITIONS[edition], context)
    return result, calls, retained


@pytest.mark.parametrize("edition", ["119-pre-election", "118-final"])
def test_complete_named_pdf_preserves_literal_metrics_and_member_context(monkeypatch, edition):
    result, calls, retained = acquire(monkeypatch, edition)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    assert result.scorecard_id == "nfib:" + edition
    assert result.tables["scorecards"][0]["edition_label_text"] == nfib.SPECS[edition]["label"]
    assert result.tables["scorecards"][0]["timespan_text"] == nfib.SPECS[edition]["period"]
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["-", "12#", "100", "N/A", "N/A", "0", "75", "88#"]
    assert [r["value_number"] for r in ratings] == [None, None, "100", None, None, "0", "75", None]
    assert {r["value_unit_text"] for r in result.tables["scorecard_metrics"]} == {"%"}
    assert all("observation=" in r["source_path"] for r in ratings)
    members = result.tables["scorecard_members"]
    assert all(
        r["party"] is None and r["publisher_member_id"] is None and r["identifiers_json"] == "[]" for r in members
    )
    assert members[0]["district"] == "AL" and members[0]["member_name"] == "Avery, Q."
    assert members[-1]["district"] is None and json.loads(members[-1]["notes_text"])["publisher_row_text"] == "1"
    assert json.loads(members[1]["notes_text"])["guardian_award"] is False  # no score-threshold invention
    assert json.loads(members[0]["notes_text"])["member_footnotes_text"] == "*"
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_metric_items"]
    )
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_final_vote_glyphs_nomination_and_amendment_references(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    results = result.tables["scorecard_member_item_results"]
    assert len(results) == 33 and {r["result_text"] for r in results} == {"Y", "N", "?", "S", "I"}
    assert all(r["action_text"] is None and r["contribution_number"] is None for r in results)
    assert all(r["roll_number_text"] is None for r in result.tables["scorecard_items"])
    nomination = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "Senate:6")
    assert nomination["bill_citation_text"] is None and nomination["references_json"] == "[]"
    assert nomination["publisher_position_text"] == "NFIB opposed synthetic nomination."
    amendment = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:2")
    assert amendment["amendment_citation_text"] == "S.Amdt. 456"
    assert {v["kind"] for v in json.loads(amendment["references_json"])} == {"bill", "amendment"}


def test_pre_election_has_no_invented_item_results_and_source_zero_padded_ids(monkeypatch):
    result, _, _ = acquire(monkeypatch, "119-pre-election")
    assert result.tables["scorecard_member_item_results"] == []
    assert [r["publisher_item_id"] for r in result.tables["scorecard_items"]] == ["01", "02", "01"]


@pytest.mark.parametrize("edition", ["119-pre-election", "118-final"])
def test_named_edition_listing_verifies_source(monkeypatch, edition):
    editions, calls, retained = acquire(monkeypatch, edition, list_source=True)
    assert editions == (nfib.EDITIONS[edition],) and len(calls) == 1 and retained == []


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_pdf_does_not_become_empty_scope(monkeypatch, status):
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
        "missing_item",
        "duplicate_item",
        "missing_glyph",
        "unknown_glyph",
        "senate_speaker_glyph",
        "senate_district",
        "invented_roll",
        "wrong_edition",
        "wrong_period",
        "uncertain_front",
        "wrong_page",
        "missing_private_digest",
        "wrong_target",
        "unexpected_results",
        "altered_source_count",
    ],
)
def test_incomplete_or_unsupported_fact_shape_refuses(monkeypatch, failure):
    edition = "119-pre-election" if failure == "unexpected_results" else "118-final"

    def change(data):
        member, item, front = data["members"][0], data["items"][0], data["front"]["record"]
        if failure == "missing_member":
            data["members"].pop()
        elif failure == "duplicate_member":
            data["members"][1] = deepcopy(member)
        elif failure == "missing_item":
            data["items"].pop()
        elif failure == "duplicate_item":
            data["items"][1] = deepcopy(item)
        elif failure == "missing_glyph":
            member["record"]["item_results"].pop("1")
        elif failure == "unknown_glyph":
            member["record"]["item_results"]["1"] = "+"
        elif failure == "senate_speaker_glyph":
            data["members"][-1]["record"]["item_results"]["1"] = "S"
        elif failure == "senate_district":
            data["members"][-1]["record"]["district_text"] = "1"
        elif failure == "invented_roll":
            item["record"]["roll_number_text"] = "1"
        elif failure == "wrong_edition":
            data["edition_key"] = "119-pre-election"
        elif failure == "wrong_period":
            front["period_text"] = "2024"
        elif failure == "uncertain_front":
            front["uncertainties"] = ["Unreadable source"]
        elif failure == "wrong_page":
            member["evidence"]["physical_pages"] = [7]
        elif failure == "missing_private_digest":
            member["evidence"]["outcome_sha256"] = "unknown"
        elif failure == "wrong_target":
            front["senate_item_target_codes"][-1] = "Y"
        elif failure == "unexpected_results":
            member["record"]["item_results"] = {"01": "Y"}
        elif failure == "altered_source_count":
            data["member_counts"]["House"] = 2

    with pytest.raises(ScorecardSourceError, match="complete reviewed|configured reviewed"):
        acquire(monkeypatch, edition, change=change)


@pytest.mark.parametrize("identifier", ["not-a-uuid", str(uuid4()).upper()])
def test_private_retention_requires_opaque_identity(monkeypatch, identifier):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, observation_id=identifier)


def test_private_callback_error_is_scrubbed(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(monkeypatch, callback_error=True)
    assert "Private body" not in str(error.value)


def test_reader_refuses_cross_edition_and_unqualified_assets():
    context = ScorecardContext(lambda url: None, lambda response, *, stage: {})
    with pytest.raises(ScorecardSourceError, match="pinned reviewed"):
        nfib.acquire_scorecard(nfib.EDITIONS["118-final"], context)
    with pytest.raises(ScorecardSourceError, match="exact reviewed"):
        nfib.acquire_scorecard(replace(nfib.EDITIONS["118-final"], year="2024"), context)
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        nfib.NFIBPDFReader(json.dumps(fixture("118-final")).encode(), lambda *a, **k: {}).list_scorecards(context)
    with pytest.raises(ScorecardSourceError, match="named edition"):
        nfib.NFIBPDFReader(b"{}", lambda *a, **k: {}).list_scorecards(context)
