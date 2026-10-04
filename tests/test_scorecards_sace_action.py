"""Invented bounded facts test the source's grouping, native labels and refusal rules."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import sace_action as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture(identifier):
    return json.loads((Path(__file__).parent / "fixtures/scorecards/sace_action" / (identifier + ".json")).read_text())


def acquire(
    monkeypatch,
    identifier="2012",
    *,
    change=None,
    response_change=None,
    status=200,
    policy="hash_only",
    listing=False,
    retention_error=False,
    observation_id=None,
    edition_change=None,
):
    data = deepcopy(fixture(identifier))
    source = b"%PDF-1.7\nSynthetic SACE source only\n%%EOF"
    data["source"]["sha256"] = sha256(source).hexdigest()
    spec = deepcopy(reader.SPECS[identifier])
    spec.update(
        {
            k: deepcopy(data[k])
            for k in [
                "source",
                "member_counts",
                "members_by_page",
                "item_ids",
                "glyph_counts",
                "scored_votes_by_chamber",
                "source_headers",
            ]
        }
    )
    if change:
        change(data)
    body = json.dumps(data).encode()
    spec["qualified_sha256"] = sha256(body).hexdigest()
    monkeypatch.setitem(reader.SPECS, identifier, spec)
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        content = response_change(len(calls), source) if response_change else source
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", content)

    def retain(document, observations, *, stage):
        if retention_error:
            raise ValueError("Private evidence and credentials may not appear in errors")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    adapter = reader.SACEPDFReader(body, retain)
    if listing:
        return adapter.list_scorecards(context), calls, retained
    edition = reader._edition(identifier)
    if edition_change:
        edition = edition_change(edition)
    result = adapter.acquire_scorecard(edition, context)
    return result, calls, retained


@pytest.mark.parametrize("identifier", list(reader.SPECS))
def test_complete_named_regional_rendition_has_exact_original_scope(monkeypatch, identifier):
    result, calls, retained = acquire(monkeypatch, identifier)
    validate_scorecard_bundle(result.tables)
    assert result.scorecard_id == "sace_action:" + identifier
    assert len(calls) == 2 and len(retained) == 1
    card = result.tables["scorecards"][0]
    assert card["congress_text"] == reader.SPECS[identifier]["congress"]
    assert card["session_text"] == reader.SPECS[identifier]["session"]
    assert card["timespan_text"] == reader.SPECS[identifier]["period"]
    assert len(result.tables["scorecard_member_item_results"]) == 6
    assert all(r["is_primary"] is None for r in result.tables["scorecard_metrics"])
    assert all(
        r["publisher_member_id"] is None and r["identifiers_json"] == "[]" for r in result.tables["scorecard_members"]
    )
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_metric_items"]
    )
    assert all(
        r["action_text"] is None and r["contribution_number"] is None
        for r in result.tables["scorecard_member_item_results"]
    )


def test_all_source_blank_cells_survive_with_null_results_and_reasons(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    vacant = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Vacant")
    cells = [
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == vacant["publisher_member_key"]
    ]
    assert len(cells) == 2 and all(r["result_text"] is None and r["reason_text"] is None for r in cells)
    declared = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert declared["glyph_counts"]["source-blank"] == 2


def test_footnote_markers_hyphens_party_codes_and_na_native_columns(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2007")
    member = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Case-Split")
    assert member["party"] == "R" and member["district"] == "FL01"
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["75%*", None, "N/A"]
    assert all(r["value_number"] is None for r in result.tables["scorecard_member_ratings"])
    unknown = next(r for r in result.tables["scorecard_member_item_results"] if r["result_text"] == "no vote*")
    assert unknown["reason_text"] is None
    notes = json.loads(result.tables["scorecard_members"][-1]["notes_text"])
    assert notes["original_value_text"] == "NA"
    footnote = next(
        r for r in result.tables["scorecard_methodologies"] if "Synthetic source identifies" in r["methodology_text"]
    )
    assert footnote["source_path"].startswith("pdf:pages=1;observation=")


def test_double_counted_group_keeps_one_source_item_and_one_cell(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2009-2010")
    grouped = next(r for r in result.tables["scorecard_items"] if r["publisher_item_id"] == "3 & 4")
    assert grouped["roll_number_text"] == "77"
    assert grouped["item_id"].endswith("3%20%26%204")
    assert sum(r["item_id"] == grouped["item_id"] for r in result.tables["scorecard_member_item_results"]) == 2
    method = next(
        r
        for r in result.tables["scorecard_methodologies"]
        if '"source_weighting_phrase":"double counting"' in r["methodology_text"]
    )
    assert '"source_item_label_text":"Vote #3 & 4"' in method["methodology_text"]
    declared = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert (
        declared["source_scored_votes_by_chamber"]["House"] == 3 and len(declared["item_ids_by_chamber"]["House"]) == 2
    )


def test_combined_narrative_with_two_distinct_columns_keeps_two_actions(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2008")
    grouped = [r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate"]
    assert {r["publisher_item_id"] for r in grouped} == {"5 & 6"}
    assert len({r["item_id"] for r in grouped}) == 2 and {r["roll_number_text"] for r in grouped} == {"77", "78"}


def test_repeated_table_label_does_not_collapse_distinct_source_occurrences(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2011")
    items = [r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate"]
    assert {r["publisher_item_id"] for r in items} == {"2", "3"}
    assert all("Vote #2" in r["title"] for r in items)
    assert len({r["item_id"] for r in items}) == 2
    member = next(r for r in result.tables["scorecard_members"] if r["chamber_text"] == "Senate")
    assert (
        len(
            [
                r
                for r in result.tables["scorecard_member_item_results"]
                if r["publisher_member_key"] == member["publisher_member_key"]
            ]
        )
        == 2
    )


@pytest.mark.parametrize("identifier", list(reader.SPECS))
def test_listing_verifies_configured_original(monkeypatch, identifier):
    editions, calls, retained = acquire(monkeypatch, identifier, listing=True)
    assert editions == (reader._edition(identifier),) and len(calls) == 1 and not retained


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_unavailable_original_never_becomes_zero_records(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [1, 2])
def test_changed_initial_or_reread_refuses(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        acquire(monkeypatch, response_change=lambda n, source: source + b"changed" if n == ordinal else source)


@pytest.mark.parametrize("listing", [False, True])
def test_full_byte_retention_requires_established_rights(monkeypatch, listing):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        acquire(monkeypatch, policy="full", listing=listing)


def test_exact_edition_required_and_no_inferred_congress(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="exact configured"):
        acquire(monkeypatch, edition_change=lambda edition: replace(edition, congress="113"))


@pytest.mark.parametrize("identifier", ["bad", "00000000-0000-0000-0000-000000000000"])
def test_private_observation_identifier_must_be_uuid4(monkeypatch, identifier):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, observation_id=identifier)


def test_private_callback_error_is_scrubbed(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(monkeypatch, retention_error=True)
    assert "credentials" not in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        "missing_member",
        "duplicate_member",
        "missing_item",
        "duplicate_item",
        "missing_cell",
        "missing_blank_cell",
        "invented_glyph",
        "invented_blank_marker",
        "wrong_column_label",
        "wrong_column_number",
        "wrong_period",
        "wrong_congress",
        "wrong_session",
        "wrong_region",
        "wrong_page",
        "wrong_evidence_digest",
        "uncertain",
        "wrong_roll_shape",
        "senate_district",
        "blank_name",
        "blank_footnote",
        "wrong_source",
        "wrong_scored_count",
        "invented_weighting",
    ],
)
def test_changed_incomplete_or_unsupported_source_fact_shape_refuses(monkeypatch, failure):
    def change(data):
        member = data["members"][0]
        item = data["items"][0]
        if failure == "missing_member":
            data["members"].pop()
        elif failure == "duplicate_member":
            data["members"][1] = deepcopy(member)
        elif failure == "missing_item":
            data["items"].pop()
        elif failure == "duplicate_item":
            data["items"][1] = deepcopy(item)
        elif failure == "missing_cell":
            member["record"]["item_results"].pop()
        elif failure == "missing_blank_cell":
            data["members"][1]["record"]["item_results"].pop()
        elif failure == "invented_glyph":
            member["record"]["item_results"][0]["result_text"] = "+"
        elif failure == "invented_blank_marker":
            data["members"][1]["record"]["item_results"][0]["result_text"] = "source-blank"
        elif failure == "wrong_column_label":
            member["record"]["item_results"][0]["source_column_label_text"] = "Vote #999"
        elif failure == "wrong_column_number":
            member["record"]["item_results"][0]["source_column_number_text"] = "999"
        elif failure == "wrong_period":
            data["front"]["record"]["period_text"] = "Lifetime"
        elif failure == "wrong_congress":
            data["front"]["record"]["congress_text"] = "113"
        elif failure == "wrong_session":
            data["front"]["record"]["session_text"] = "9"
        elif failure == "wrong_region":
            member["record"]["state_text"] = "New York"
        elif failure == "wrong_page":
            member["evidence"]["physical_pages"] = [999]
        elif failure == "wrong_evidence_digest":
            member["evidence"]["outcome_sha256"] = "private-location"
        elif failure == "uncertain":
            data["uncertainties"] = ["Unreadable cell"]
        elif failure == "wrong_roll_shape":
            item["record"]["roll_number_text"] = "zero"
        elif failure == "senate_district":
            data["members"][-1]["record"]["district_text"] = "FL01"
        elif failure == "blank_name":
            member["record"]["member_name_text"] = ""
        elif failure == "blank_footnote":
            data["footnotes"][0]["text"] = ""
        elif failure == "wrong_source":
            data["source"]["url"] = "https://example.org/mirror.pdf"
        elif failure == "wrong_scored_count":
            data["scored_votes_by_chamber"]["House"] = 999
        elif failure == "invented_weighting":
            item["record"]["source_weighting_phrase"] = "double counting"

    with pytest.raises(ScorecardSourceError, match="complete reviewed regional"):
        acquire(monkeypatch, change=change)
