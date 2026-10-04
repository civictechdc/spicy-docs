"""Fictional Defenders facts exercise native values and whole-snapshot refusals."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import defenders_action as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


@pytest.fixture
def configured(monkeypatch):
    data = json.loads((Path(__file__).parent / "fixtures/scorecards/defenders_action/synthetic.json").read_text())
    source = b"%PDF-1.7\nEntire fictional source\n%%EOF"
    spec = deepcopy(reader.SPECS[data["edition_key"]])
    spec.update(
        page_count=6,
        member_counts={"House": 2, "Senate": 1},
        item_counts={"House": 2, "Senate": 2},
        page_members=deepcopy(data["page_members"]),
        glyph_counts=dict(Counter(g for m in data["members"] for g in m["record"]["item_results"])),
    )
    spec["source_sha256"] = data["source_sha256"] = sha256(source).hexdigest()
    monkeypatch.setitem(reader.SPECS, data["edition_key"], spec)
    return data, spec, source


def acquire(
    configured,
    *,
    change=None,
    source_change=None,
    status=200,
    policy="hash_only",
    callback=None,
    max_requests=2,
    listing=False,
    edition_change=None,
):
    original, spec, source = configured
    data = deepcopy(original)
    if change:
        change(data)
    body = json.dumps(data).encode()
    spec["qualified_sha256"] = sha256(body).hexdigest()
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        raw = source_change(len(calls), source) if source_change else source
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", raw)

    def retain(document, observations, *, stage):
        retained.append((document, observations, stage))
        return callback(document, observations, stage=stage) if callback else {"observation_id": str(uuid4())}

    context = ScorecardContext(
        fetch,
        lambda response, *, stage: {"capture_id": str(uuid4())},
        evidence_policy=policy,
        max_requests=max_requests,
    )
    adapter = reader.DefendersActionPDFReader(body, retain)
    if listing:
        return adapter.list_scorecards(context), calls, retained
    edition = reader._edition(data["edition_key"])
    if edition_change:
        edition = edition_change(edition)
    return adapter.acquire_scorecard(edition, context), calls, retained


def test_literal_native_ratings_cells_unknowns_and_source_notes(configured):
    result, calls, retained = acquire(configured)
    validate_scorecard_bundle(result.tables)
    ratings = result.tables["scorecard_member_ratings"]
    assert [(x["value_text"], x["value_number"], x["value_status_text"]) for x in ratings] == [
        ("19%", "19", None),
        ("N/A", None, None),
        ("Incomplete", None, "Incomplete"),
    ]
    assert json.loads(ratings[1]["notes_text"])["native_value_text"] == "NA"
    cells = result.tables["scorecard_member_item_results"]
    assert [x["result_text"] for x in cells] == ["+", "-", "N/A", "?", "NV", None]
    assert cells[2]["reason_text"] == "Fictional Not In Office"
    assert json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])["legend"][5]["code_text"] == "NA"
    assert cells[3]["reason_text"] is None and cells[-1]["reason_text"] is None
    assert all(
        x["action_text"] is None and x["eligibility_text"] is None and x["contribution_number"] is None for x in cells
    )
    assert all(x["is_primary"] is None for x in result.tables["scorecard_metrics"])
    assert all(
        x["weight_number"] is None and x["counts_toward_metric"] is None
        for x in result.tables["scorecard_metric_items"]
    )
    assert len(calls) == 2 and len(retained) == 1


def test_exact_source_identity_missing_district_and_repeated_bill_actions(configured):
    result, _, _ = acquire(configured)
    members = result.tables["scorecard_members"]
    assert members[0]["member_name"] == "Jon L.. Example"
    assert members[1]["district"] is None and members[2]["party"] == "I"
    assert all(x["publisher_member_id"] is None and x["identifiers_json"] == "[]" for x in members)
    items = result.tables["scorecard_items"]
    assert items[0]["item_date_text"] == "November 3. 2099" and items[0]["roll_number_text"] == "303"
    assert items[0]["title"].endswith(" ")
    assert items[2]["bill_citation_text"] == items[3]["bill_citation_text"] == "H.R. 9901"
    assert items[2]["item_id"] != items[3]["item_id"]
    assert json.loads(items[2]["references_json"])[1]["citation_text"] == "Roll Call No.168"
    assert all(x["session_text"] is None and x["publisher_position_text"] is None for x in items)
    assert result.tables["scorecards"][0]["session_text"] is None
    metrics = {row["chamber_text"]: row for row in result.tables["scorecard_metrics"]}
    assert "pdf:page[5]" in metrics["House"]["source_path"]
    assert "pdf:page[4]" in metrics["Senate"]["source_path"]


def test_distinct_grid_legend_remains_explicit_and_controls_native_meaning(configured):
    def change(data):
        method = data["methodology"]
        method["grid_legend"] = deepcopy(method["legend"])
        method["grid_legend"][0]["meaning_text"] = "Fictional Voted With Us"
        method.update(grid_legend_text="Fictional original compact legend", grid_legend_page=4)

    result, _, _ = acquire(configured, change=change)
    method = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert method["legend"][0]["meaning_text"] == "Fictional Voted For Conservation"
    assert method["grid_legend"][0]["meaning_text"] == "Fictional Voted With Us"
    assert result.tables["scorecard_member_item_results"][0]["reason_text"] == "Fictional Voted With Us"


def test_session_is_copied_only_when_original_cover_states_it(configured, monkeypatch):
    data, spec, _ = configured
    original = deepcopy(reader.SPECS["2005"])
    spec.update({k: original[k] for k in ["url", "title", "year", "period", "session", "session_label"]})
    data.update(edition_key="2005", source_url=spec["url"])
    monkeypatch.setitem(reader.SPECS, "2005", spec)
    result, _, _ = acquire(configured)
    assert result.tables["scorecards"][0]["session_text"] == "1st Session"
    assert all(row["session_text"] == "1st Session" for row in result.tables["scorecard_items"])


def test_source_spelling_does_not_depend_on_snapshot_or_capture_ids(configured):
    first, _, _ = acquire(configured)
    second, _, _ = acquire(configured)
    for table, field in [("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")]:
        assert [x[field] for x in first.tables[table]] == [x[field] for x in second.tables[table]]
    assert first.snapshot_id != second.snapshot_id


@pytest.mark.parametrize(
    "change",
    [
        lambda x: x["members"].pop(),
        lambda x: x["items"].pop(),
        lambda x: x["members"][0]["record"]["item_results"].pop(),
        lambda x: x["members"][0].update(row_ordinal=2),
        lambda x: x["members"][0].update(physical_page=3),
        lambda x: x["members"][1].update(record=deepcopy(x["members"][0]["record"]), chamber_text="Senate"),
        lambda x: x["items"][1].update(ordinal=1),
        lambda x: x["items"][0].update(roll_number_text="304"),
        lambda x: x["items"][2].update(bill_citations=[]),
        lambda x: x["items"][0].update(item_date_text="November 4, 2099"),
        lambda x: x["members"][0]["record"].update(value_text="A+"),
        lambda x: x["members"][0]["record"]["item_results"].__setitem__(0, "Yea"),
        lambda x: x.update(source_page_count=7),
        lambda x: x.update(combined_source_facts_sha256="changed"),
        lambda x: x["methodology"].update(native_metric_label="CALCULATED SCORE"),
    ],
)
def test_partial_or_changed_shape_refuses_whole_snapshot(configured, change):
    with pytest.raises(ScorecardSourceError, match="complete reviewed printed"):
        acquire(configured, change=change)


@pytest.mark.parametrize("status", [404, 403, 502])
def test_http_failure_is_never_zero_scorecards(configured, status):
    with pytest.raises(ScorecardSourceError):
        acquire(configured, status=status)


def test_byte_identical_reread_and_shared_budget_required(configured):
    with pytest.raises(ScorecardSourceError, match="reviewed original PDF"):
        acquire(configured, source_change=lambda n, source: source if n == 1 else source.replace(b"Entire", b"Change"))
    with pytest.raises(ScorecardSourceError):
        acquire(configured, max_requests=1)


@pytest.mark.parametrize("policy", ["hash_only", "metadata_only"])
def test_private_retention_and_allowed_public_policy(configured, policy):
    result, _, _ = acquire(configured, policy=policy)
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == policy
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        acquire(configured, policy="full")


@pytest.mark.parametrize("identifier", ["private-path", "00000000-0000-1000-8000-000000000001"])
def test_private_retention_requires_opaque_uuid4(configured, identifier):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(configured, callback=lambda *args, **kwargs: {"observation_id": identifier})


def test_named_listing_and_edition_substitution_refusal(configured):
    editions, calls, retained = acquire(configured, listing=True)
    assert [x.edition_id for x in editions] == ["2005-2006"] and len(calls) == 1 and not retained
    with pytest.raises(ScorecardSourceError, match="exact configured named edition"):
        acquire(configured, edition_change=lambda x: replace(x, source_url=x.source_url + "?altered"))


def test_qualified_asset_pin_cannot_be_replaced(configured):
    data, spec, _ = configured
    body = json.dumps(data).encode()
    spec["qualified_sha256"] = "0" * 64
    with pytest.raises(ScorecardSourceError, match="complete reviewed printed"):
        reader._qualified(body, data["edition_key"], spec)
