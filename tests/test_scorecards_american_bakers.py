"""Explicit Bakers source meaning and completeness over bounded synthetic inputs."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import american_bakers as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

API = "https://www.votervoice.net/Api"
CLIENT = "https://www.votervoice.net/UserSite/Scripts/Scorecard.Index?v=synthetic"
EDITION = reader.ScorecardEdition(
    "american_bakers", "2351-1541", reader.INDEX, "117th Congress (2021-2022)", congress="117"
)
PREVIOUS = replace(
    EDITION, edition_id="2351-1413", title="116th Congress (2019-2020)", congress="116", is_current=False
)


def acquire(
    *,
    edition=EDITION,
    change=None,
    drift=None,
    boot_change=None,
    status=200,
    policy="hash_only",
    list_only=False,
    body_change=None,
):
    data = json.loads((Path(__file__).parent / "fixtures/scorecards/american_bakers/source.json").read_bytes())
    if change:
        change(data)
    bodies = {
        reader.INDEX: '<script src="' + reader.PLUGIN + '"></script>',
        reader.PLUGIN: "siteRootUrl: 'https://www.votervoice.net/iframes/ABA', defaultSrc: '/Home'; "
        "src: siteRootUrl + (getQuery('vvsrc') || defaultSource)",
        reader.APP: 'api: { url: "/Api", key: "synthetic-public-header" }, associationIdName: "ABA"; '
        '<script src="' + CLIENT.removeprefix("https://www.votervoice.net") + '"></script>',
        CLIENT: reader.ABSENT_DISPLAY
        + ';"/Scorecards/"+n+"/Scorings";'
        + reader.SCORE_DISPLAY
        + ";"
        + reader.SCORE_HEADING,
    }
    if boot_change:
        boot_change(bodies)
    calls, counts = [], Counter()

    def fetch(url, *, method="GET", content=None, request_headers=None):
        calls.append((url, request_headers))
        counts[url] += 1
        assert method == "GET" and content is None
        if url.startswith(API + "/"):
            assert request_headers == {
                "Authorization": "synthetic-public-header",
                "Accept-Language": "en-US",
                "VV-Language": "en-US",
            }
        else:
            assert request_headers is None
        if url in bodies:
            body, content_type = bodies[url].encode(), "text/html"
        else:
            if "/Governments?" in url:
                value = data["governments"]
            elif "/Scorecards?" in url:
                value = data["inactive"] if url.endswith("false") else data["active"]
            elif url.endswith("/Scorings"):
                value = data["scorings"][url.split("/Scorecards/")[1].split("/")[0]]
            else:
                value = data["details"][url.split("/Criteria/")[1].split("?")[0]]
            value = deepcopy(value)
            if drift:
                drift(url, counts[url], value)
            body, content_type = json.dumps(value).encode(), "application/json"
        if body_change:
            body = body_change(url, body)
        return CapturedBodyResponse(url, url, status, content_type, "2026-10-05T00:00:00Z", body)

    context = ScorecardContext(
        fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, fetch_request=fetch, evidence_policy=policy
    )
    selected = reader.AmericanBakersReader()
    result = selected.list_scorecards(context) if list_only else selected.acquire_scorecard(edition, context)
    return result, calls


def test_complete_house_preserves_score_omission_and_native_display_without_formula():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 14
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["100", "0", "N/A"]
    assert [r["value_number"] for r in ratings] == ["100", "0", None]
    assert [r["value_status_text"] for r in ratings] == [None, None, "N/A"]
    notes = json.loads(ratings[2]["notes_text"])
    assert "score" not in notes["native_scoring"] and notes["score_field_present"] is False
    assert notes["absent_score_display"]["text"] == "N/A"
    assert notes["absent_score_display"]["client_literal"] == reader.ABSENT_DISPLAY
    assert notes["absent_score_display"]["source_url"] == CLIENT
    assert notes["absent_score_display"]["source_path"].startswith("bytes:")
    assert "capture:" not in ratings[2]["notes_text"]
    assert "display_source=capture:" in ratings[2]["source_path"] and ".score;" not in ratings[2]["source_path"]
    assert json.loads(ratings[0]["notes_text"])["absent_score_display"] is None
    metric = result.tables["scorecard_metrics"][0]
    assert metric["name"] == "Score" and metric["is_primary"] is None
    assert metric["value_unit_text"] is None and metric["scale_text"] is None
    assert metric["source_url"] == CLIENT and metric["source_path"].startswith("bytes:")
    card = result.tables["scorecards"][0]
    assert card["year_text"] is None and card["session_text"] is None and card["chamber_scope_text"] == "US House"
    member = result.tables["scorecard_members"][0]
    assert member["district"] == "004" and member["period_text"] == EDITION.title
    assert json.loads(member["identifiers_json"]) == [
        {"scheme": "votervoice_occupancy_id", "value": "1"},
        {"scheme": "votervoice_politician_id", "value": "1001"},
    ]
    item = result.tables["scorecard_items"][0]
    assert item["publisher_item_id"] == "M-2351-6836" and item["publisher_position_text"] == "false"
    assert item["roll_number_text"] is None and item["session_text"] is None
    assert item["bill_citation_text"] == "HR842" and item["item_date_text"] == "3/9/2021"
    refs = json.loads(item["references_json"])
    assert refs[0]["citation_text"] == "https://clerk.house.gov/evs/2021/roll070.xml"
    assert ".legislativeMotion.externalUrls[0]" in refs[0]["source_path"]
    actions = result.tables["scorecard_member_item_results"]
    assert [r["action_text"] for r in actions] == ["For", "Against", "Other"]
    assert [r["result_text"] for r in actions] == ["1", "-1", "0"]
    assert [r["contribution_number"] for r in actions] == ["-1", "1", "0"]
    assert all(r["counts_toward_metric"] is None for r in actions)


def test_previous_complete_chamber_specific_factor_populations_and_repeated_bill():
    result, calls = acquire(edition=PREVIOUS)
    assert len(calls) == 18
    validate_scorecard_bundle(result.tables)
    assert result.tables["scorecards"][0]["chamber_scope_text"] == "both"
    assert len(result.tables["scorecard_member_item_results"]) == 7
    items = result.tables["scorecard_items"]
    assert [r["bill_citation_text"] for r in items] == ["HR2474", "HR5430", "HR5430"]
    assert len({r["item_id"] for r in items}) == 3
    assert result.tables["scorecard_members"][-1]["district"] is None
    assert len([r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "N/A"]) == 2


def test_catalog_checks_all_offered_periods_but_lists_only_qualified_renditions():
    editions, calls = acquire(list_only=True)
    assert len(calls) == 7 and editions == (EDITION, PREVIOUS)


def test_older_catalog_only_edition_refuses_before_transport():
    with pytest.raises(ScorecardSourceError, match="catalog-only"):
        acquire(edition=replace(EDITION, edition_id="2351-269"))


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_failure_cannot_be_an_empty_success(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


def test_bootstrap_refuses_full_public_retention():
    with pytest.raises(ScorecardSourceError, match="hash_only"):
        acquire(policy="full")


@pytest.mark.parametrize(
    "target,old,new",
    [
        (reader.INDEX, reader.PLUGIN, "https://example.invalid/plugin"),
        (reader.PLUGIN, "iframes/ABA", "iframes/Other"),
        (reader.PLUGIN, "defaultSrc: '/Home'", "defaultSrc: '/Scorecard'"),
        (reader.PLUGIN, "getQuery('vvsrc')", "getQuery('other')"),
        (reader.APP, 'associationIdName: "ABA"', 'associationIdName: "Other"'),
        (CLIENT, reader.ABSENT_DISPLAY, 'y=r("<td>0<\\/td>")'),
        (CLIENT, reader.SCORE_DISPLAY, "s.score.push(y)"),
        (CLIENT, reader.SCORE_HEADING, 'd.append("<th>Percent<\\/th>")'),
    ],
)
def test_native_attribution_and_display_drift_refuse(target, old, new):
    with pytest.raises(ScorecardSourceError):
        acquire(boot_change=lambda b: b.__setitem__(target, b[target].replace(old, new)))


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.__setitem__("governments", []),
        lambda d: d.__setitem__("active", []),
        lambda d: d["active"][0].__setitem__("name", "117th Congress (2021-2023)"),
        lambda d: d["active"][0].__setitem__("id", "9999-1541"),
        lambda d: d["active"][0].__setitem__("criteria", []),
        lambda d: d["active"].append(deepcopy(d["active"][0])),
        lambda d: d["active"][0]["criteria"].append(deepcopy(d["active"][0]["criteria"][0])),
        lambda d: d["scorings"]["2351-1541"].clear(),
        lambda d: d["scorings"]["2351-1541"].pop(),
        lambda d: d["scorings"]["2351-1541"].append(deepcopy(d["scorings"]["2351-1541"][0])),
        lambda d: d["scorings"]["2351-1541"][0]["factors"].clear(),
        lambda d: d["scorings"]["2351-1541"][0]["factors"][0].__setitem__("criterionId", "M-2351-9999"),
        lambda d: d["details"]["M-2351-6836"]["positions"][2]["officials"].clear(),
        lambda d: d["details"]["M-2351-6836"]["positions"][0]["officials"][0].__setitem__("occupancyId", 9999),
        lambda d: d["details"]["M-2351-6836"].__setitem__("displayName", "Different native criterion"),
        lambda d: d["details"]["M-2351-6836"]["legislativeMotion"]["associationStance"].__setitem__(
            "associationName", "Other"
        ),
        lambda d: d["scorings"]["2351-1541"][0].__setitem__("score", None),
        lambda d: d["scorings"]["2351-1541"][0].__setitem__("score", "NA"),
    ],
)
def test_stable_incomplete_or_different_shapes_refuse(change):
    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


@pytest.mark.parametrize("route", ["/Scorings", "/Criteria/", "active=true", "active=false"])
def test_complete_reread_detects_native_changes_even_when_populations_reconcile(route):
    def change(url, n, value):
        if n != 2 or route not in url:
            return
        if route == "/Scorings":
            value[0]["score"] = 99
        elif route == "/Criteria/":
            value["explanationHtml"] = "New native explanation"
        elif route == "active=true":
            value[0]["nativeAnnotation"] = "Changed"
        else:
            value[0]["nativeAnnotation"] = "Changed"

    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(drift=change)


@pytest.mark.parametrize("suffix", [b" trailing", b'{"extra":1}'])
def test_api_eof_is_required(suffix):
    with pytest.raises(ScorecardSourceError):
        acquire(body_change=lambda url, body: body + suffix if url.endswith("/Scorings") else body)


def test_native_extensions_and_source_omissions_survive_without_interpretation():
    def change(d):
        d["active"][0]["nativeAnnotation"] = "Synthetic edition context"
        d["scorings"]["2351-1541"][0]["nativeAnnotation"] = "Synthetic member context"
        d["scorings"]["2351-1541"][0]["official"].pop("party")
        d["details"]["M-2351-6836"]["nativeAnnotation"] = "Synthetic item context"

    result, _ = acquire(change=change)
    methods = result.tables["scorecard_methodologies"]
    assert json.loads(methods[0]["methodology_text"])["nativeAnnotation"] == "Synthetic edition context"
    assert json.loads(methods[1]["methodology_text"])["nativeAnnotation"] == "Synthetic item context"
    member = result.tables["scorecard_members"][0]
    assert member["party"] is None
    assert json.loads(member["notes_text"])["nativeAnnotation"] == "Synthetic member context"
