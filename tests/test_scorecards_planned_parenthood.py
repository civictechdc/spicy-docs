"""Synthetic publisher shapes prove distinct Congress ratings and action archives."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import planned_parenthood as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

SCRIPT = "https://www.votervoice.net/UserSite/Scripts/Scorecard.Index?v=synthetic"
EDITION = reader.ScorecardEdition(
    "planned_parenthood", "4473-1848", reader.INDEX, "2025-2026 Regular Session (119th)", congress="119", chamber="both"
)
METHOD = (
    "<p>The Planned Parenthood Action Fund compiles a scorecard for voters.</p>"
    "<p>The Planned Parenthood Action Fund calculates a members' score during the current and preceding six sessions of Congress. Below are scores by individual Congress.</p>"
    "<p>Any recorded votes taken by the full House or Senate are eligible.</p>"
    "<p>For a member of Congress to earn a score of 100%, always vote with the publisher.</p>"
)


def acquire(
    *, change=None, drift=None, criteria_only=False, list_only=False, status=200, policy="hash_only", edition=None
):
    data = json.loads((Path(__file__).parent / "fixtures/scorecards/planned_parenthood/source.json").read_bytes())
    if change:
        change(data)
    calls, counts = [], Counter()
    bodies = {
        reader.INDEX: METHOD + '<script src="' + reader.PLUGIN + '"></script>',
        reader.PLUGIN: "siteRootUrl: 'https://www.votervoice.net/iframes/PPFA', defaultSrc: '/Scorecard'",
        reader.APP: 'api: { url: "/Api", key: "synthetic-public-header" }, associationIdName: "PPFA"; '
        '<script src="' + SCRIPT.removeprefix("https://www.votervoice.net") + '"></script>',
        SCRIPT: 'y=r("<td>N/A<\\/td>");"/Scorecards/"+n+"/Scorings"',
    }

    def fetch(url, *, method="GET", content=None, request_headers=None):
        calls.append((url, request_headers))
        counts[url] += 1
        assert method == "GET" and content is None
        assert request_headers == (
            {"Authorization": "synthetic-public-header", "Accept-Language": "en-US", "VV-Language": "en-US"}
            if url.startswith(reader.API)
            else None
        )
        if url in bodies:
            body, content_type = bodies[url].encode(), "text/html"
        else:
            if "/Governments?" in url:
                value = data["governments"]
            elif "/Scorecards?" in url:
                value = data["inactive_editions" if "active=false" in url else "editions"]
            elif url.endswith("/Scorings"):
                value = [] if "4473-307" in url else data["scorings"]
            else:
                value = data["details"][url.split("/Criteria/")[1].split("?")[0]]
            value = deepcopy(value)
            if drift:
                drift(url, counts[url], value)
            body, content_type = json.dumps(value).encode(), "application/json"
        return CapturedBodyResponse(url, url, status, content_type, "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(
        fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, fetch_request=fetch, evidence_policy=policy
    )
    selected = reader.PPFACriteriaReader() if criteria_only else reader.PPFAReader()
    if edition is None:
        edition = (
            replace(
                EDITION,
                edition_id="4473-307:criteria",
                congress="115",
                title="115th Congress (2017-2018)",
                is_current=False,
            )
            if criteria_only
            else EDITION
        )
    return (selected.list_scorecards(context) if list_only else selected.acquire_scorecard(edition, context)), calls


def test_rating_scope_preserves_source_values_and_amendments():
    result, _ = acquire()
    validate_scorecard_bundle(result.tables)
    assert "synthetic-public-header" not in json.dumps(result.tables)
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["100", "N/A", "0"]
    assert [r["value_number"] for r in result.tables["scorecard_member_ratings"]] == ["100", None, "0"]
    members = result.tables["scorecard_members"]
    assert members[0]["district"] == "001" and members[1]["party"] is None
    assert json.loads(members[0]["identifiers_json"])[1]["value"] == "101"
    items = result.tables["scorecard_items"]
    assert items[0]["amendment_citation_text"] == "H.Amdt. 255" and items[0]["bill_citation_text"] is None
    assert items[0]["publisher_position_text"] == "true"
    assert items[2]["publisher_position_text"].startswith("A vote AGAINST")
    assert items[3]["publisher_position_text"] is None
    assert len(result.tables["scorecard_member_item_results"]) == 9
    assert result.tables["scorecard_member_item_results"][2]["action_text"] == "Against"
    assert all(row["counts_toward_metric"] is None for row in result.tables["scorecard_member_item_results"])
    assert all(row["weight_number"] is None for row in result.tables["scorecard_metric_items"])
    assert result.tables["scorecard_metrics"][0]["period_text"] == EDITION.title
    assert "preceding six sessions" in result.tables["scorecard_methodologies"][0]["methodology_text"]


def test_archived_criterion_grid_has_no_invented_score_or_member_context():
    result, calls = acquire(criteria_only=True)
    validate_scorecard_bundle(result.tables)
    assert not any(url.endswith("/Scorings") for url, _ in calls)
    assert (
        result.tables["scorecard_metrics"]
        == result.tables["scorecard_member_ratings"]
        == result.tables["scorecard_metric_items"]
        == []
    )
    assert len(result.tables["scorecard_members"]) == len(result.tables["scorecard_member_item_results"]) == 3
    assert all(row["chamber_text"] is None and row["state"] is None for row in result.tables["scorecard_members"])
    assert all(
        row["metric_id"] is None and row["contribution_text"] is None
        for row in result.tables["scorecard_member_item_results"]
    )
    assert result.tables["scorecards"][0]["publisher_edition_key"] == "4473-307"


def test_inactive_catalog_preserved_and_unconfigured_editions_not_claimed():
    editions, _ = acquire(list_only=True)
    assert [e.congress for e in editions] == ["119", "115"]
    assert [e.is_current for e in editions] == [True, False]
    with pytest.raises(ScorecardSourceError, match="complete nonempty"):
        acquire(
            edition=replace(
                EDITION, edition_id="4473-307", congress="115", title="115th Congress (2017-2018)", is_current=False
            )
        )


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_read_refuses_entire_snapshot(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


@pytest.mark.parametrize(
    "failure",
    [
        "duplicate_member",
        "duplicate_item",
        "duplicate_factor",
        "unknown_factor",
        "missing_group_member",
        "duplicate_group_member",
        "wrong_attribution",
        "missing_effect",
        "unknown_office",
        "title_drift",
        "ambiguous_position",
    ],
)
def test_shape_or_population_inconsistency_refuses(failure):
    def change(d):
        if failure == "duplicate_member":
            d["scorings"].append(deepcopy(d["scorings"][0]))
        elif failure == "duplicate_item":
            d["editions"][0]["criteria"].append(deepcopy(d["editions"][0]["criteria"][0]))
        elif failure == "duplicate_factor":
            d["scorings"][0]["factors"].append(deepcopy(d["scorings"][0]["factors"][0]))
        elif failure == "unknown_factor":
            d["scorings"][0]["factors"][0]["criterionId"] = "M-4473-999"
        elif failure == "missing_group_member":
            d["details"]["M-4473-1"]["positions"][0]["officials"].pop()
        elif failure == "duplicate_group_member":
            d["details"]["M-4473-1"]["positions"][1]["officials"].append({"occupancyId": 1, "displayName": "Alpha"})
        elif failure == "wrong_attribution":
            d["details"]["M-4473-1"]["legislativeMotion"]["associationStance"]["associationName"] = "Other"
        elif failure == "missing_effect":
            d["scorings"][0]["factors"][0].pop("effect")
        elif failure == "unknown_office":
            d["scorings"][0]["official"]["office"]["electedBody"] = "State Senate"
        elif failure == "title_drift":
            d["details"]["M-4473-1"]["displayName"] += " changed"
        elif failure == "ambiguous_position":
            d["details"]["C-4473-3"]["explanationHtml"] += "<p>A vote FOR something else.</p>"

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


@pytest.mark.parametrize("kind", ["active", "inactive", "scorings", "criterion"])
def test_full_reread_detects_changed_native_content(kind):
    def drift(url, number, value):
        if number != 2:
            return
        if kind == "active" and "active=true" in url and "/Scorecards?" in url:
            value[0]["criteria"][0]["name"] += " changed"
        if kind == "inactive" and "active=false" in url:
            value[-1]["name"] = "113th Congress (2013-2014)"
        if kind == "scorings" and url.endswith("/Scorings"):
            value[0]["score"] = 99
        if kind == "criterion" and "/Criteria/M-4473-1?" in url:
            value["outcome"] = "Changed"

    with pytest.raises(ScorecardSourceError, match="changed during reread"):
        acquire(drift=drift)


def test_unadvertised_identity_and_full_evidence_refuse():
    with pytest.raises(ScorecardSourceError, match="not in the original"):
        acquire(edition=replace(EDITION, congress="118"))
    with pytest.raises(ScorecardSourceError, match="hash_only"):
        acquire(policy="full")
