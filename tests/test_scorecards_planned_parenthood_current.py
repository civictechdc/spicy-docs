"""Current profile scope retains native office percentages, nulls and source grids."""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import planned_parenthood as publisher
from spicy_docs.sources.scorecards import planned_parenthood_current as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

SCRIPT = "https://www.votervoice.net/UserSite/Scripts/Scorecard.Index?v=synthetic"
METHOD = (
    "<p>The Planned Parenthood Action Fund compiles a scorecard.</p>"
    "<p>The Planned Parenthood Action Fund calculates a members' score during the current and preceding six sessions of Congress.</p>"
    "<p>Any recorded votes taken by the full House or Senate are eligible.</p>"
    "<p>For a member of Congress to earn a score of 100%, always vote with the publisher.</p>"
)


def acquire(*, change=None, drift=None):
    data = json.loads((Path(__file__).parent / "fixtures/scorecards/planned_parenthood/current.json").read_bytes())
    if change:
        change(data)
    calls, counts = [], Counter()
    bodies = {
        publisher.INDEX: METHOD + '<script src="' + publisher.PLUGIN + '"></script>',
        publisher.PLUGIN: "siteRootUrl: 'https://www.votervoice.net/iframes/PPFA', defaultSrc: '/Scorecard'",
        publisher.APP: 'api: { url: "/Api", key: "synthetic-public-header" }, associationIdName: "PPFA"; '
        '<script src="' + SCRIPT.removeprefix("https://www.votervoice.net") + '"></script>',
        SCRIPT: 'y=r("<td>N/A<\\/td>");"/Scorecards/"+n+"/Scorings";u.score!==i&&u.score!==null;l.html(u.score+"%")',
    }

    def fetch(url, *, method="GET", content=None, request_headers=None):
        calls.append(url)
        counts[url] += 1
        assert method == "GET" and content is None
        assert request_headers == (
            {"Authorization": "synthetic-public-header", "Accept-Language": "en-US", "VV-Language": "en-US"}
            if url.startswith(publisher.API)
            else None
        )
        if url in bodies:
            body, kind = bodies[url].encode(), "text/html"
        else:
            if "/Governments?" in url:
                value = data["governments"]
            elif "/Governments/USA/Officials?" in url:
                value = data["roster"]
            elif "/Scorecards?" in url:
                value = data["inactive_editions" if "active=false" in url else "editions"]
            elif "/Politicians/" in url:
                value = data["profiles"][url.split("/Politicians/")[1].split("?")[0]]
            else:
                value = data["details"][url.split("/Criteria/")[1].split("?")[0]]
            value = deepcopy(value)
            if drift:
                drift(url, counts[url], value)
            body, kind = json.dumps(value).encode(), "application/json"
        return CapturedBodyResponse(url, url, 200, kind, "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, fetch_request=fetch)
    return reader.PPFACurrentReader().acquire_scorecard(reader.EDITION, context), calls


def test_native_office_percentage_differs_from_politician_score_and_null_stays_null():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert "synthetic-public-header" not in json.dumps(result.tables)
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["35%", None, None]
    assert [r["value_number"] for r in ratings] == ["35", None, None]
    assert json.loads(ratings[0]["notes_text"])["politician_score"] == 99
    assert json.loads(ratings[1]["notes_text"])["profile_offices_empty"] is True
    assert len(result.tables["scorecard_members"]) == 3
    assert not any("/Politicians/999?" in url for url in calls)
    assert result.tables["scorecard_metrics"][0]["period_text"] == reader.PERIOD
    period = json.loads(result.tables["scorecard_metrics"][0]["periods_json"])[0]
    assert period["source_path"].startswith("capture:" + result.tables["scorecards"][0]["capture_id"] + "#p[")
    assert result.tables["scorecard_metrics"][0]["value_unit_text"] == "%"
    actions = result.tables["scorecard_member_item_results"]
    assert len(actions) == 3 and actions[0]["result_text"] == "Y" and actions[0]["action_text"] == "1"
    assert json.loads(actions[0]["reason_text"])["displayName"] == "Native profile M-4473-1"
    assert all(a["counts_toward_metric"] is None for a in actions)
    assert (
        next(item for item in result.tables["scorecard_items"] if item["item_id"] == "M-4473-1")[
            "amendment_citation_text"
        ]
        == "H.Amdt. 255"
    )


def test_zero_office_score_is_reported_as_zero_percent():
    result, _ = acquire(change=lambda d: d["profiles"]["101"]["offices"][0].update(score=0))
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "0%"


@pytest.mark.parametrize(
    "failure",
    [
        "duplicate_roster",
        "wrong_profile_id",
        "missing_current_office",
        "not_current",
        "incomplete_empty_profile",
        "duplicate_history",
        "unknown_history",
        "wrong_history_type",
        "wrong_detail_title",
    ],
)
def test_source_completeness_and_identity_conflicts_refuse(failure):
    def change(d):
        p = d["profiles"]["101"]
        if failure == "duplicate_roster":
            d["roster"].append(deepcopy(d["roster"][0]))
        elif failure == "wrong_profile_id":
            p["id"] = 999
        elif failure == "missing_current_office":
            p["offices"][0]["id"] = 999
        elif failure == "not_current":
            p["offices"][0]["isCurrent"] = False
        elif failure == "incomplete_empty_profile":
            d["profiles"]["102"]["score"] = 0
        elif failure == "duplicate_history":
            p["offices"][0]["scorecards"][0]["scores"].append(deepcopy(p["offices"][0]["scorecards"][0]["scores"][0]))
        elif failure == "unknown_history":
            p["offices"][0]["scorecards"][0]["scores"][0]["criterionId"] = "M-4473-999"
        elif failure == "wrong_history_type":
            p["offices"][0]["scorecards"][0]["scores"][0]["positionType"] = "Custom Action"
        elif failure == "wrong_detail_title":
            d["details"]["M-4473-1"]["displayName"] = "Other title"

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


@pytest.mark.parametrize("kind", ["roster", "profile", "criterion", "catalog"])
def test_reread_requires_exact_full_native_profile_and_catalog(kind):
    def drift(url, n, value):
        if n != 2:
            return
        if kind == "roster" and "/Governments/USA/Officials?" in url:
            value[0]["party"] = "Other"
        if kind == "profile" and "/Politicians/101?" in url:
            value["profile"]["displayName"] = "Changed"
        if kind == "criterion" and "/Criteria/M-4473-1?" in url:
            value["explanationHtml"] = "Changed"
        if kind == "catalog" and "active=false" in url:
            value[-1]["name"] = "113th Congress (2013-2014)"

    with pytest.raises(ScorecardSourceError, match="changed during reread"):
        acquire(drift=drift)
