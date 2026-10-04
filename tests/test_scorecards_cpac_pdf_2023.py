"""Synthetic immutable PDF facts; original publisher/model bytes stay private."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import cpac_pdf_2023 as cpac
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/cpac_pdf_2023/synthetic.json").read_text())


def prepared(monkeypatch, data=None):
    pdf = b"%PDF-1.7\nSynthetic data only; no publisher bytes.\n%%EOF"
    data = deepcopy(data or fixture())
    data["source_sha256"] = sha256(pdf).hexdigest()
    qualified = json.dumps(data).encode()
    monkeypatch.setattr(cpac, "SOURCE_SHA256", data["source_sha256"])
    monkeypatch.setattr(cpac, "QUALIFIED_SHA256", sha256(qualified).hexdigest())
    monkeypatch.setattr(cpac, "MEMBER_COUNTS", {"Senate": 1, "House": 1})
    monkeypatch.setattr(cpac, "ITEM_COUNTS", {"Senate": 1, "House": 1})
    monkeypatch.setattr(cpac, "PAGE_COUNTS", {8: 1, 23: 1})
    return pdf, qualified


def acquire(
    monkeypatch,
    *,
    data=None,
    change=None,
    status=200,
    policy="hash_only",
    observation_id=None,
    callback_error=False,
    max_bytes=1000,
):
    pdf, qualified = prepared(monkeypatch, data)
    calls, captures, retained = [], [], []

    def fetch(url):
        assert url == cpac.PDF
        calls.append(url)
        body = change(len(calls), pdf) if change else pdf
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", body)

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": uuid4().hex}

    def retain(document, body, *, stage):
        if callback_error:
            raise ValueError("private bytes and path must not be exposed")
        retained.append((document, body, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, capture, evidence_policy=policy, max_bytes=max_bytes)
    reader = cpac.CPAC2023Reader(qualified, retain)
    return reader.acquire_scorecard(cpac.EDITION, context), calls, captures, retained


def test_complete_published_metrics_grid_and_literal_positions(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == len(captures) == 2
    assert len(retained) == 1
    assert {r["metric_id"] for r in result.tables["scorecard_metrics"]} == {
        "annual:rating",
        "prior:2022:rating",
        "lifetime:rating",
    }
    assert len(result.tables["scorecard_member_ratings"]) == 6
    ratings = {r["value_text"]: r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["94%"]["value_number"] == "94"
    assert ratings["N/A"]["value_number"] is None
    assert all("observation=" in r["source_path"] for r in result.tables["scorecard_member_ratings"])
    assert {r["item_id"] for r in result.tables["scorecard_items"]} == {"House:17", "Senate:17"}
    assert {r["publisher_position_text"] for r in result.tables["scorecard_items"]} == {
        "supported this amendment",
        "opposed this bill",
    }
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"+", "x"}
    assert all(
        r["action_text"] is None and r["contribution_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_member_item_results"]
    )
    assert all(r["weight_number"] is None for r in result.tables["scorecard_metric_items"])
    assert all(r["metric_id"] == "annual:rating" for r in result.tables["scorecard_metric_items"])
    assert all(
        r["district"] is None and r["publisher_member_id"] is None and r["identifiers_json"] == "[]"
        for r in result.tables["scorecard_members"]
    )
    item = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:17")
    assert item["bill_citation_text"] == "H.R. 918"
    assert item["amendment_citation_text"] == "Example Amd."
    assert item["item_date_text"] is None
    assert {r["kind"] for r in json.loads(item["references_json"])} == {"roll_call", "bill", "amendment"}
    snapshot = result.tables["scorecard_snapshots"][0]
    assert snapshot["completeness_status"] == "complete"
    assert snapshot["evidence_policy"] == "hash_only"
    counts = json.loads(snapshot["source_declared_counts_json"])
    assert counts["members_by_chamber"] == {"Senate": 1, "House": 1}
    assert counts["source_na_ratings"] == 1
    assert counts["source_absent_item_dates"] == [{"physical_page": 55, "chamber": "House", "roll": "17"}]
    assert cpac.EDITION.is_current is False


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_failure_refuses_without_empty_snapshot(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("observation_number", [1, 2])
def test_original_and_reread_must_match_qualified_source(monkeypatch, observation_number):
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        acquire(monkeypatch, change=lambda n, body: body + b"changed" if n == observation_number else body)


@pytest.mark.parametrize(
    "failure",
    [
        "member_missing",
        "member_duplicate",
        "member_context",
        "unreadable_rating",
        "changed_metric",
        "result_missing",
        "unreadable_result",
        "wrong_official_action",
        "item_missing",
        "item_duplicate",
        "item_context",
        "result_evidence_missing",
        "result_evidence_duplicate",
        "result_evidence_page",
        "evidence_hash",
        "page_count",
        "introduced_formula",
        "wrong_session",
        "result_counts",
    ],
)
def test_qualified_facts_require_complete_source_scope(monkeypatch, failure):
    data = fixture()
    member, item = data["members"][0], data["items"][0]
    if failure == "member_missing":
        data["members"].pop()
    elif failure == "member_duplicate":
        data["members"].append(deepcopy(member))
    elif failure == "member_context":
        member["chamber"] = "House"
    elif failure == "unreadable_rating":
        member["record"]["ratings"]["2023"] = None
    elif failure == "changed_metric":
        member["record"]["ratings"]["new"] = "0%"
    elif failure == "result_missing":
        member["record"]["item_results"] = {}
    elif failure in {"unreadable_result", "wrong_official_action"}:
        member["record"]["item_results"]["17"] = None if failure == "unreadable_result" else "Yea"
    elif failure == "item_missing":
        data["items"].pop()
    elif failure == "item_duplicate":
        data["items"].append(deepcopy(item))
    elif failure == "item_context":
        item["record"]["chamber_text"] = "Unknown"
    elif failure == "result_evidence_missing":
        member["result_evidence"] = []
    elif failure == "result_evidence_duplicate":
        member["result_evidence"].append(deepcopy(member["result_evidence"][0]))
    elif failure == "result_evidence_page":
        member["result_evidence"][0]["physical_page"] = 74
    elif failure == "evidence_hash":
        item["evidence"]["outcome_sha256"] = "not a hash"
    elif failure == "page_count":
        data["member_page_counts"]["8"] = 0
    elif failure == "introduced_formula":
        data["front"]["record"]["item_weight_formula_text"] = "1 point per vote"
    elif failure == "wrong_session":
        data["front"]["record"]["session_text"] = "SECOND SESSION"
    elif failure == "result_counts":
        data["result_counts"] = {"+": 2}
    _, qualified = prepared(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="incomplete or inconsistent"):
        cpac._qualified(qualified)


def test_private_observations_cannot_be_omitted_or_replaced(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="reviewed observations"):
        cpac.acquire_scorecard(cpac.EDITION, ScorecardContext(lambda url: None, lambda response: {}))
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        cpac._qualified(b"{}")
    with pytest.raises(ScorecardSourceError, match="privately"):
        acquire(monkeypatch, observation_id="not-uuid4")
    with pytest.raises(ScorecardSourceError, match="privately") as error:
        acquire(monkeypatch, callback_error=True)
    assert "private bytes" not in str(error.value)


def test_reader_requires_explicit_source_byte_bound(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="byte bound"):
        acquire(monkeypatch, max_bytes=1)


def test_source_member_identity_is_stable_when_record_order_changes(monkeypatch):
    first, *_ = acquire(monkeypatch)
    data = fixture()
    data["members"].reverse()
    data["items"].reverse()
    second, *_ = acquire(monkeypatch, data=data)
    assert {r["publisher_member_key"] for r in first.tables["scorecard_members"]} == {
        r["publisher_member_key"] for r in second.tables["scorecard_members"]
    }
    assert {r["item_id"] for r in first.tables["scorecard_items"]} == {
        r["item_id"] for r in second.tables["scorecard_items"]
    }
    assert first.snapshot_id != second.snapshot_id


def test_wrong_edition_refuses(monkeypatch):
    _, qualified = prepared(monkeypatch)
    context = ScorecardContext(lambda url: None, lambda response: {})
    with pytest.raises(ScorecardSourceError, match="2023"):
        cpac.CPAC2023Reader(qualified, lambda *args: {}).acquire_scorecard(
            replace(cpac.EDITION, edition_id="2024"), context
        )


def test_list_qualifies_original_pdf(monkeypatch):
    pdf, _ = prepared(monkeypatch)
    context = ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", pdf),
        lambda response, stage: {"capture_id": uuid4().hex},
    )
    assert cpac.list_scorecards(context) == (cpac.EDITION,)
