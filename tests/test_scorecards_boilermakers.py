"""Bounded synthetic Reporter facts test source fidelity and refusal boundaries."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import boilermakers as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture(identifier):
    path = Path(__file__).parent / "fixtures/scorecards/boilermakers" / (identifier + ".json")
    return json.loads(path.read_text())


def acquire(
    monkeypatch,
    identifier="1997-jan-aug-corrected",
    *,
    change=None,
    source_change=None,
    failed_issue=None,
    status=200,
    policy="hash_only",
    callback_error=False,
    observation_id=None,
    listing=False,
    edition_change=None,
):
    data = deepcopy(fixture(identifier))
    source = b"%PDF-1.7\nSynthetic Reporter source only\n%%EOF"
    spec = deepcopy(reader.SPECS[identifier])
    for value in data["sources"].values():
        value["sha256"] = sha256(source).hexdigest()
    spec.update(
        sources=deepcopy(data["sources"]),
        member_counts=deepcopy(data["member_counts"]),
        item_counts=deepcopy(data["item_counts"]),
        page_counts=deepcopy(data["member_page_counts"]),
        roll_numbers={chamber: values[:2] for chamber, values in spec["roll_numbers"].items()},
        glyph_counts=dict(
            Counter(
                "source-blank" if v is None else v
                for e in data["members"]
                for v in e["record"]["item_results"].values()
            )
        ),
    )
    if change:
        change(data)
    body = json.dumps(data).encode()
    spec["qualified_sha256"] = sha256(body).hexdigest()
    monkeypatch.setitem(reader.SPECS, identifier, spec)
    calls, retained = [], []

    def fetch(url):
        issue = next(k for k, v in spec["sources"].items() if v["url"] == url)
        calls.append(issue)
        current = source_change(len(calls), source) if source_change else source
        result_status = status if failed_issue is None or failed_issue == issue else 200
        return CapturedBodyResponse(url, url, result_status, "application/pdf", "2026-10-04T00:00:00Z", current)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private observations and credentials must not appear in errors")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    adapter = reader.BoilermakersPDFReader(body, retain)
    if listing:
        return adapter.list_scorecards(context), calls, retained
    edition = reader._edition(identifier)
    if edition_change:
        edition = edition_change(edition)
    result = adapter.acquire_scorecard(edition, context)
    return result, calls, retained


@pytest.mark.parametrize("identifier", list(reader.SPECS))
def test_complete_named_printed_rendition_has_exact_source_periods(monkeypatch, identifier):
    result, calls, retained = acquire(monkeypatch, identifier)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 * len(reader.SPECS[identifier]["sources"]) and len(retained) == 1
    assert result.scorecard_id == "boilermakers:" + identifier
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert result.tables["scorecards"][0]["timespan_text"] == reader.SPECS[identifier]["period"]
    assert all(r["congress_text"] is None and r["session_text"] is None for r in result.tables["scorecard_items"])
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
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_published_correction_is_required_and_attributed_to_its_own_original(monkeypatch):
    result, calls, _ = acquire(monkeypatch)
    assert calls == ["v37n2", "v37n3", "v37n2", "v37n3"]
    corrected = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Jones")
    assert corrected["party"] == "R"
    assert result.tables["scorecard_members"][0]["party"] is None
    assert corrected["source_url"] == reader.SPECS["1997-jan-aug-corrected"]["sources"]["v37n3"]["url"]
    assert corrected["source_path"].startswith("pdf:pages=8;observation=")
    correction_ratings = [
        r
        for r in result.tables["scorecard_member_ratings"]
        if r["publisher_member_key"] == corrected["publisher_member_key"]
    ]
    assert {r["capture_id"] for r in correction_ratings} == {corrected["capture_id"]}
    snapshot = result.tables["scorecard_snapshots"][0]
    assert json.loads(snapshot["source_declared_counts_json"])["source_roster_gaps"]
    roles = json.loads(snapshot["capture_roles_json"])
    assert any(r["role"] == "primary" and r["field_groups"] == ["members:v37n3"] for r in roles)


def test_source_typos_unknown_glyphs_and_dash_values_survive(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    assert result.tables["scorecard_members"][0]["district"] == "42th"
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings[:4]] == ["94%", "72%", "—", "—"]
    assert [r["value_number"] for r in ratings[:4]] == ["94", "72", None, None]
    unknown = [r for r in result.tables["scorecard_member_item_results"] if r["result_text"] in {"V", "S"}]
    assert unknown and all(r["reason_text"] is None for r in unknown)


def test_1998_missing_result_legend_remains_undisclosed(monkeypatch):
    result, _, _ = acquire(monkeypatch, "1998-jan-sep")
    assert all(r["reason_text"] is None for r in result.tables["scorecard_member_item_results"])
    periods = {
        r["chamber_text"]: r["period_text"]
        for r in result.tables["scorecard_metrics"]
        if r["metric_id"].endswith(":lifetime")
    }
    assert periods == {
        "House": "Percentage Right Over Lifetime In Office",
        "Senate": "Percentage of Correct Votes Over Lifetime In Office",
    }
    assert [r["roll_number_text"] for r in result.tables["scorecard_items"]] == ["78", "83", "17", "141"]


def test_2001_annual_only_and_user_directed_missing_spelling(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2001")
    assert len(result.tables["scorecard_metrics"]) == 2
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "N/A"
    assert json.loads(result.tables["scorecard_members"][0]["notes_text"])["original_annual_value_text"] == "NA"
    assert result.tables["scorecard_members"][-1]["party"] == "INDEPENDENTS"
    assert result.tables["scorecard_member_ratings"][1]["value_text"] is None
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"R", "NV", "*", None}
    vacant = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Vacant")
    blank_cells = [
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == vacant["publisher_member_key"]
    ]
    assert len(blank_cells) == 2
    assert all(r["result_text"] is None and r["reason_text"] is None and r["action_text"] is None for r in blank_cells)
    assert (
        json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])["glyph_counts"][
            "source-blank"
        ]
        == 2
    )


def test_multiple_actions_same_bill_and_literal_amendment_are_distinct(monkeypatch):
    result, _, _ = acquire(monkeypatch, "2001")
    items = result.tables["scorecard_items"]
    assert len({r["item_id"] for r in items}) == 4
    assert {r["bill_citation_text"] for r in items} == {"H.R. 10"}
    assert items[-1]["amendment_citation_text"] == "No. 2202"
    assert json.loads(items[-1]["references_json"])[-1]["citation_text"] == "No. 2202"


@pytest.mark.parametrize("identifier", list(reader.SPECS))
def test_listing_verifies_every_configured_original(monkeypatch, identifier):
    editions, calls, retained = acquire(monkeypatch, identifier, listing=True)
    assert editions == (reader._edition(identifier),)
    assert calls == list(reader.SPECS[identifier]["sources"]) and not retained


@pytest.mark.parametrize("status", [403, 404, 429, 500])
@pytest.mark.parametrize("issue", ["v37n2", "v37n3"])
def test_original_failure_does_not_become_empty_or_partial_rendition(monkeypatch, status, issue):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, failed_issue=issue, status=status)


@pytest.mark.parametrize("ordinal", [1, 2, 3, 4])
def test_either_original_or_either_reread_drift_refuses(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        acquire(monkeypatch, source_change=lambda n, source: source + b"changed" if n == ordinal else source)


@pytest.mark.parametrize("listing", [False, True])
def test_full_byte_redistribution_requires_established_rights(monkeypatch, listing):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        acquire(monkeypatch, policy="full", listing=listing)


def test_exact_edition_required_and_no_congress_invention(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="exact configured"):
        acquire(monkeypatch, edition_change=lambda edition: replace(edition, congress="105"))


@pytest.mark.parametrize("value", ["bad", "00000000-0000-0000-0000-000000000000"])
def test_private_observation_identity_must_be_opaque_uuid4(monkeypatch, value):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, observation_id=value)


def test_private_callback_error_is_scrubbed(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(monkeypatch, callback_error=True)
    assert "credentials" not in str(error.value) and "Private observations" not in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        "missing_member",
        "duplicate_member",
        "missing_item",
        "duplicate_item",
        "missing_cell",
        "invented_glyph",
        "invented_roll",
        "senate_district",
        "unexpected_lifetime",
        "missing_source",
        "wrong_page",
        "wrong_digest",
        "uncertain",
        "wrong_period",
        "changed_roster_gaps",
        "missing_legend",
        "blank_name",
    ],
)
def test_changed_incomplete_or_unsupported_fact_shape_refuses(monkeypatch, failure):
    identifier = "2001" if failure == "unexpected_lifetime" else "1997-jan-aug-corrected"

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
            member["record"]["item_results"].pop("1")
        elif failure == "invented_glyph":
            member["record"]["item_results"]["1"] = "+"
        elif failure == "invented_roll":
            item["record"]["roll_number_text"] = "999"
        elif failure == "senate_district":
            next(e for e in data["members"] if e["chamber"] == "Senate")["record"]["district_text"] = "1st"
        elif failure == "unexpected_lifetime":
            member["record"]["lifetime_value_text"] = "99%"
        elif failure == "missing_source":
            data["sources"].pop("v37n3")
        elif failure == "wrong_page":
            member["evidence"]["physical_pages"] = [999]
        elif failure == "wrong_digest":
            member["evidence"]["outcome_sha256"] = "private-location"
        elif failure == "uncertain":
            data["uncertainties"] = ["Unresolved cell"]
        elif failure == "wrong_period":
            data["front"]["record"]["period_text"] = "Entire Congress"
        elif failure == "changed_roster_gaps":
            data["source_roster_gaps"] = []
        elif failure == "missing_legend":
            data["front"]["record"]["house_result_legend"] = []
        elif failure == "blank_name":
            member["record"]["member_name_text"] = ""

    with pytest.raises(ScorecardSourceError, match="complete reviewed printed"):
        acquire(monkeypatch, identifier, change=change)
