"""Synthetic NAM facts prove literal source scope, footnotes and full-snapshot refusal."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import nam
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/nam/113-2014.json").read_text())


def acquire(
    monkeypatch,
    *,
    change=None,
    source_change=None,
    status=200,
    policy="hash_only",
    callback_error=False,
    observation_id=None,
    listing=False,
):
    data = deepcopy(fixture())
    if change:
        change(data)
    source = b"%PDF-1.7\nSynthetic original source only\n%%EOF"
    data["source_sha256"] = sha256(source).hexdigest()
    body = json.dumps(data).encode()
    spec = dict(nam.SPECS["113-2014"])
    spec.update(
        source_sha256=data["source_sha256"],
        qualified_sha256=sha256(body).hexdigest(),
        member_counts={"House": 3, "Senate": 1},
        item_counts={"House": 7, "Senate": 2},
        page_counts={8: 3, 26: 1},
    )
    monkeypatch.setitem(nam.SPECS, "113-2014", spec)
    calls, retained = [], []

    def fetch(url):
        assert url == spec["url"]
        calls.append(url)
        content = source_change(len(calls), source) if source_change else source
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", content)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private original bytes and secret must never appear in diagnostics")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    reader = nam.NAMPDFReader(body, retain)
    if listing:
        return reader.list_scorecards(context), calls, retained
    return reader.acquire_scorecard(nam._edition("113-2014"), context), calls, retained


def test_complete_original_preserves_percent_award_vacancy_and_period(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    assert result.scorecard_id == "nam:113-2014"
    edition = result.tables["scorecards"][0]
    assert edition["edition_label_text"] == "113TH CONGRESS"
    assert edition["timespan_text"] == "113th Congress (2013–2014)"
    assert edition["published_at_text"] == "October 2014"
    members = result.tables["scorecard_members"]
    vacant = members[2]
    assert vacant["member_name"] == "Vacant" and vacant["party"] is None
    assert all(r["identifiers_json"] == "[]" and r["publisher_member_id"] is None for r in members)
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["96%", "•", "0%", None, None, None, "22%", None]
    assert [r["value_number"] for r in ratings] == ["96", None, "0", None, None, None, "22", None]
    assert all("observation=" in r["source_path"] for r in ratings)
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_action_cells_are_publisher_judgments_and_procedural_marker_is_literal(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    results = result.tables["scorecard_member_item_results"]
    assert len(results) == 23 and {r["result_text"] for r in results} == {"+", "-", "?", "x", "P", "S", "**", None}
    assert all(r["action_text"] is None and r["contribution_number"] is None for r in results)
    special = next(r for r in results if r["result_text"] == "**")
    assert special["reason_text"] == "**Synthetic procedural opposition although the cast vote agreed."
    vacant_key = result.tables["scorecard_members"][2]["publisher_member_key"]
    vacant_cells = [r for r in results if r["publisher_member_key"] == vacant_key]
    assert len(vacant_cells) == 7
    assert {r["item_id"] for r in vacant_cells} == {"House:" + str(n) for n in range(1, 8)}
    assert all(
        r["result_text"] is None
        and r["action_text"] is None
        and r["reason_text"] is None
        and r["eligibility_text"] is None
        for r in vacant_cells
    )


def test_public_laws_and_target_spellings_remain_separate_source_facts(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    items = result.tables["scorecard_items"]
    first = next(r for r in items if r["item_id"] == "House:1")
    assert first["bill_citation_text"] == "H.R. 123" and first["roll_number_text"] == "101"
    assert first["publisher_position_text"] == "Yes."
    assert [(r["kind"], r["citation_text"]) for r in json.loads(first["references_json"])] == [
        ("bill", "H.R. 123"),
        ("public_law", "P.L. 113-121"),
    ]
    amendment = next(r for r in items if r["item_id"] == "House:2")
    assert amendment["bill_citation_text"] is None and amendment["amendment_citation_text"] == "H.Amdt. 456"
    participation = next(r for r in result.tables["scorecard_metric_items"] if r["item_id"] == "House:1")
    assert participation["publisher_position_text"] == "Y" and participation["weight_number"] is None
    assert all(r["counts_toward_metric"] == "true" for r in result.tables["scorecard_metric_items"])


def test_ids_are_stable_across_private_observation_and_capture_id_changes(monkeypatch):
    first, _, _ = acquire(monkeypatch)
    second, _, _ = acquire(monkeypatch)
    for table, field in [
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_items", "item_id"),
        ("scorecard_metrics", "metric_id"),
    ]:
        assert [r[field] for r in first.tables[table]] == [r[field] for r in second.tables[table]]


def test_listing_reads_exact_original(monkeypatch):
    editions, calls, retained = acquire(monkeypatch, listing=True)
    assert editions == (nam._edition("113-2014"),) and len(calls) == 1 and retained == []


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_original_does_not_become_empty_edition(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("ordinal", [1, 2])
def test_original_and_reread_drift_refuse(monkeypatch, ordinal):
    with pytest.raises(ScorecardSourceError, match="reviewed archived original"):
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
        "invented_vacant_score",
        "invented_vacant_action",
        "senate_speaker",
        "senate_district",
        "wrong_period",
        "wrong_label",
        "wrong_publication",
        "wrong_page",
        "missing_private_pin",
        "missing_legend",
        "wrong_target",
        "public_law_as_bill",
        "no_procedural_footnote",
        "wrong_source_count",
    ],
)
def test_partial_or_changed_source_shape_refuses(monkeypatch, failure):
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
        elif failure == "missing_cell":
            member["record"]["item_results"].pop("1")
        elif failure == "unknown_cell":
            member["record"]["item_results"]["1"] = "Y"
        elif failure == "invented_vacant_score":
            data["members"][2]["record"]["value_text"] = "0%"
        elif failure == "invented_vacant_action":
            data["members"][2]["record"]["item_results"]["1"] = "x"
        elif failure == "senate_speaker":
            data["members"][-1]["record"]["item_results"]["1"] = "S"
        elif failure == "senate_district":
            data["members"][-1]["record"]["district_text"] = "1"
        elif failure == "wrong_period":
            front["period_text"] = "2014"
        elif failure == "wrong_label":
            front["edition_label_text"] = "Final 113th"
        elif failure == "wrong_publication":
            front["publication_text"] = "December 2014"
        elif failure == "wrong_page":
            member["evidence"]["physical_pages"] = [7]
        elif failure == "missing_private_pin":
            member["evidence"]["outcome_sha256"] = "unknown"
        elif failure == "missing_legend":
            front["legends"]["House"].pop("x")
        elif failure == "wrong_target":
            front["publisher_positions"]["House"][0] = "N"
        elif failure == "public_law_as_bill":
            item["record"]["bill_citations"] = ["P.L. 113-121"]
        elif failure == "no_procedural_footnote":
            front["page_footnotes"] = {}
        elif failure == "wrong_source_count":
            data["member_counts"]["House"] = 2

    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        acquire(monkeypatch, change=change)


@pytest.mark.parametrize("identifier", ["private-location", str(uuid4()).upper()])
def test_private_retention_requires_opaque_identity(monkeypatch, identifier):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, observation_id=identifier)


def test_private_callback_errors_are_scrubbed(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(monkeypatch, callback_error=True)
    assert "Private original" not in str(error.value)


@pytest.mark.parametrize("listing", [False, True])
def test_full_public_bytes_refuse_without_redistribution_rights(monkeypatch, listing):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        acquire(monkeypatch, policy="full", listing=listing)


def test_cross_edition_and_unqualified_inputs_refuse():
    context = ScorecardContext(lambda url: None, lambda response, *, stage: {})
    with pytest.raises(ScorecardSourceError, match="pinned reviewed"):
        nam.acquire_scorecard(nam._edition("113-2014"), context)
    with pytest.raises(ScorecardSourceError, match="exact reviewed"):
        nam.acquire_scorecard(replace(nam._edition("113-2014"), year="2015"), context)
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        nam.NAMPDFReader(json.dumps(fixture()).encode(), lambda *a, **k: {}).list_scorecards(context)
    with pytest.raises(ScorecardSourceError, match="named edition"):
        nam.NAMPDFReader(b"{}", lambda *a, **k: {}).list_scorecards(context)
