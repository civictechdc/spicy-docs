"""Synthetic public sheets verify NFIB's source-specific semantics and refusals."""

import csv
import io
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import nfib, quorum_public
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/nfib/synthetic.json").read_text())


def acquire(*, change=None, status=200, max_requests=12):
    data = deepcopy(fixture())
    if change:
        change(data)
    calls = []

    def fetch(url):
        calls.append(url)
        if url == nfib.INDEX:
            body = data["index"].encode()
            kind = "text/html"
        elif url == nfib.SCORECARD:
            body = data["wrapper"].encode()
            kind = "text/html"
        else:
            chamber = next(c for c, slug in data["slugs"].items() if slug in url)
            sheet = data[chamber]
            if "format=csv" in url:
                out = io.StringIO(newline="")
                writer = csv.writer(out)
                writer.writerows(sheet["csv"])
                body, kind = out.getvalue().encode(), "text/csv"
            else:
                native = deepcopy(sheet["json"])
                if len(calls) > 6:
                    native["updated"] = "2026-10-04T01:00:00Z"
                    native.update(data.get("reread_change", {}).get(chamber, {}))
                body, kind = json.dumps(native).encode(), "application/json"
        return CapturedBodyResponse(url, url, status, kind, "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, max_requests=max_requests)
    return nfib.acquire_scorecard(nfib.EDITION, context), calls


def test_literal_measurements_actions_and_complete_chamber_caches():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 12
    assert len(result.tables["scorecard_members"]) == 4
    assert len(result.tables["scorecard_metrics"]) == 8
    assert len(result.tables["scorecard_items"]) == 2
    assert len(result.tables["scorecard_member_item_results"]) == 4
    primary = {row["metric_id"] for row in result.tables["scorecard_metrics"] if row["is_primary"] == "true"}
    ratings = [r for r in result.tables["scorecard_member_ratings"] if r["metric_id"] in primary]
    assert [r["value_text"] for r in ratings] == ["100.0", None, "100.0", None]
    assert all(r["value_number"] in {"100.0", None} for r in ratings)
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"Support", None, "Delegate"}
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    assert all(r["publisher_position_text"] is None for r in result.tables["scorecard_items"])
    assert all(r["roll_number_text"] is None for r in result.tables["scorecard_items"])
    assert all(r["weight_number"] is None for r in result.tables["scorecard_metric_items"])
    assert len(result.tables["scorecard_metric_components"]) == 8
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    declared = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert declared["House"]["blank_primary_score_cells"] == 1
    assert all(r["district"] is None for r in result.tables["scorecard_members"] if r["chamber_text"] == "Senate")
    assert next(r for r in result.tables["scorecard_members"] if r["publisher_member_id"] == "4")["district"] == "AL"


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_errors_preserve_prior_scope(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


@pytest.mark.parametrize(
    "failure",
    [
        "truncated",
        "wrong_period",
        "award_rule",
        "missing_sheet",
        "untrusted_sheet",
        "row_count",
        "csv_eof",
        "csv_order",
        "unknown_enum",
        "enum_label",
        "context",
        "new_column",
        "sheet_name",
        "reread",
    ],
)
def test_incomplete_or_changed_source_refuses(failure):
    def change(data):
        sheet = data["Senate"]
        if failure == "truncated":
            data["index"] = data["index"].replace("</html>", "")
        elif failure == "wrong_period":
            data["index"] = data["index"].replace("119th", "118th")
        elif failure == "award_rule":
            data["index"] = data["index"].replace("70 percent", "75 percent")
        elif failure == "missing_sheet":
            data["wrapper"] = "<html><div id='senate-list'></div></html>"
        elif failure == "untrusted_sheet":
            data["wrapper"] = data["wrapper"].replace("www.quorum.us", "unrelated.example")
        elif failure == "row_count":
            sheet["json"]["row_count"] += 1
        elif failure == "csv_eof":
            sheet["csv"].pop()
        elif failure == "csv_order":
            sheet["csv"][1], sheet["csv"][2] = sheet["csv"][2], sheet["csv"][1]
        elif failure == "unknown_enum":
            sheet["json"]["columns"][-1]["data"]["1"] = 99
        elif failure == "enum_label":
            sheet["csv"][1][-1] = "Yea"
        elif failure == "context":
            sheet["json"]["row_data"][0]["name"] = "Unparsed Member"
            sheet["csv"][1][0] = "Unparsed Member"
        elif failure == "new_column":
            sheet["json"]["columns"][-1]["column_type"] = "new_scoring_type"
        elif failure == "sheet_name":
            sheet["json"]["name"] = sheet["csv"][0][0] = "How Congress Voted (House)"
        elif failure == "reread":
            data["reread_change"] = {"Senate": {"custom_rule": "changed"}}

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


def test_budget_refuses_instead_of_partial_snapshot():
    with pytest.raises(ScorecardSourceError, match="budget"):
        acquire(max_requests=11)


def test_unreviewed_edition_refuses():
    context = ScorecardContext(lambda url: None, lambda response, *, stage: {})
    with pytest.raises(ScorecardSourceError, match="reviewed"):
        nfib.acquire_scorecard(replace(nfib.EDITION, congress="118"), context)


def test_discovery_keeps_opaque_publisher_sheet_ids():
    data = fixture()
    assert quorum_public.json_url(data["slugs"]["Senate"]).endswith("?fetch_cache=true&archived=false")
