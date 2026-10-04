"""National NASW authority and literal JSON shapes, using authored synthetic data."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import nasw as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

API = "https://www.votervoice.net/Api"
CLIENT = "https://www.votervoice.net/UserSite/Scripts/Scorecard.Index?v=synthetic"
EDITION = reader.ScorecardEdition(
    "nasw", "4135-1848", reader.INDEX, "2025-2026 Regular Session (119th)", congress="119"
)


def acquire(
    *, change=None, drift=None, bootstrap_change=None, status=200, list_only=False, edition=EDITION, policy="hash_only"
):
    data = json.loads((Path(__file__).parent / "fixtures/scorecards/nasw/source.json").read_bytes())
    if change:
        change(data)
    bodies = {
        reader.INDEX: '<script src="' + reader.PLUGIN + '"></script>',
        reader.PLUGIN: "siteRootUrl: 'https://www.votervoice.net/iframes/NASW', defaultSrc: '/Home'; "
        "src: siteRootUrl + (getQuery('vvsrc') || defaultSource)",
        reader.APP: 'api: { url: "/Api", key: "synthetic-public-header" }, associationIdName: "NASW"; '
        '<script src="' + CLIENT.removeprefix("https://www.votervoice.net") + '"></script>',
        CLIENT: 'y=r("<td>N/A<\\/td>");"/Scorecards/"+n+"/Scorings"',
    }
    if bootstrap_change:
        bootstrap_change(bodies)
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
                value = [] if "/4135-1541/" in url else data["scorings"]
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
    selected = reader.NASWReader()
    return (selected.list_scorecards(context) if list_only else selected.acquire_scorecard(edition, context)), calls


def test_complete_native_arrays_preserve_absence_zero_and_unconfigured_stance():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 16
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["1", "N/A", "0"]
    assert [r["value_number"] for r in ratings] == ["1", None, "0"]
    assert [r["value_status_text"] for r in ratings] == [None, "N/A", None]
    assert "score" not in json.loads(ratings[1]["notes_text"])
    metric = result.tables["scorecard_metrics"][0]
    assert metric["value_unit_text"] is None and metric["scale_text"] is None
    assert result.tables["scorecard_members"][0]["district"] == "004"
    identifiers = json.loads(result.tables["scorecard_members"][0]["identifiers_json"])
    assert [i["scheme"] for i in identifiers] == ["votervoice_occupancy_id", "votervoice_politician_id"]
    items = result.tables["scorecard_items"]
    assert items[0]["publisher_position_text"] == "false"
    assert items[0]["roll_number_text"] == "145" and items[0]["item_date_text"] == "5/22/2025"
    assert items[1]["publisher_position_text"] is None and items[1]["position_basis"] is None
    assert items[1]["roll_number_text"] is None and items[1]["item_kind_text"] == "Sponsorship"
    refs = json.loads(items[0]["references_json"])
    assert refs[0]["citation_text"] == "https://clerk.house.gov/evs/2025/roll145.xml"
    assert ".legislativeMotion.externalUrls[0]" in refs[0]["source_path"]
    actions = result.tables["scorecard_member_item_results"]
    absent = next(r for r in actions if r["publisher_member_key"] == "2" and r["item_id"] == "M-4135-1")
    assert absent["action_text"] is None and absent["result_text"] == "0"
    assert absent["contribution_text"] == "0" and absent["contribution_number"] == "0"
    assert json.loads(absent["reason_text"])["effect"] == 0
    detail = next(r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == "criterion:M-4135-1")
    assert json.loads(detail["methodology_text"])["positions"][1]["officials"][1]["occupancyId"] == 4
    assert all(r["counts_toward_metric"] is None for r in actions)


def test_native_catalog_preserves_both_active_and_inactive_periods():
    editions, _ = acquire(list_only=True)
    assert [e.edition_id for e in editions] == ["4135-1848", "4135-1729", "4135-1541"]
    assert [e.congress for e in editions] == ["119", "118", "117"]
    assert [e.is_current for e in editions] == [True, False, False]
    assert all(e.chamber is None and e.year is None for e in editions)


def test_advertised_empty_historical_population_refuses_update():
    historical = replace(
        EDITION, edition_id="4135-1541", title="117th Congress (2021-2022)", congress="117", is_current=False
    )
    with pytest.raises(ScorecardSourceError, match="complete nonempty"):
        acquire(edition=historical)


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_read_preserves_failure(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


@pytest.mark.parametrize(
    "case",
    [
        "wrong_plugin",
        "wrong_tenant",
        "wrong_default",
        "missing_query_selection",
        "wrong_association",
        "missing_client",
        "changed_absence_display",
    ],
)
def test_publisher_attribution_and_normal_client_selection_are_required(case):
    def change(bodies):
        if case == "wrong_plugin":
            bodies[reader.INDEX] = bodies[reader.INDEX].replace("JxAAAAAAAAA", "Other")
        elif case == "wrong_tenant":
            bodies[reader.PLUGIN] = bodies[reader.PLUGIN].replace("/iframes/NASW", "/iframes/NASWWV")
        elif case == "wrong_default":
            bodies[reader.PLUGIN] = bodies[reader.PLUGIN].replace("defaultSrc: '/Home'", "defaultSrc: '/Unreviewed'")
        elif case == "missing_query_selection":
            bodies[reader.PLUGIN] = bodies[reader.PLUGIN].split("; ")[0]
        elif case == "wrong_association":
            bodies[reader.APP] = bodies[reader.APP].replace('associationIdName: "NASW"', 'associationIdName: "NASWWV"')
        elif case == "missing_client":
            bodies[reader.APP] = bodies[reader.APP].split("<script")[0]
        else:
            bodies[CLIENT] = bodies[CLIENT].replace("N/A", "--")

    with pytest.raises(ScorecardSourceError):
        acquire(bootstrap_change=change)


@pytest.mark.parametrize(
    "case",
    [
        "empty_catalog",
        "empty_cohort",
        "duplicate_member",
        "duplicate_item",
        "duplicate_factor",
        "unknown_factor",
        "nonfederal_office",
        "wrong_stance_publisher",
        "duplicate_detail_member",
        "wrong_period",
        "wrong_government",
        "boolean_score",
    ],
)
def test_native_completeness_and_meaning_drift_refuse(case):
    def change(data):
        if case == "empty_catalog":
            data.update(active=[], inactive=[])
        elif case == "empty_cohort":
            data["scorings"] = []
        elif case == "duplicate_member":
            data["scorings"].append(deepcopy(data["scorings"][0]))
        elif case == "duplicate_item":
            data["active"][0]["criteria"].append(deepcopy(data["active"][0]["criteria"][0]))
        elif case == "duplicate_factor":
            data["scorings"][0]["factors"].append(deepcopy(data["scorings"][0]["factors"][0]))
        elif case == "unknown_factor":
            data["scorings"][0]["factors"][0]["criterionId"] = "M-4135-999"
        elif case == "nonfederal_office":
            data["scorings"][0]["official"]["office"]["electedBody"] = "West Virginia House"
        elif case == "wrong_stance_publisher":
            data["details"]["S-4135-2"]["legislativeMotion"]["associationStance"]["associationName"] = "Other"
        elif case == "duplicate_detail_member":
            data["details"]["M-4135-1"]["positions"][1]["officials"].append({"occupancyId": 1, "displayName": "Alpha"})
        elif case == "wrong_period":
            data["active"][0]["name"] = "2025-2027 Regular Session (119th)"
        elif case == "wrong_government":
            data["governments"][0]["uri"] = "./USA/WV"
        else:
            data["scorings"][0]["score"] = True

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


@pytest.mark.parametrize("kind", ["catalog", "scorings", "criterion"])
def test_complete_source_rereads_must_match(kind):
    def drift(url, count, data):
        if count != 2:
            return
        if kind == "catalog" and url.endswith("active=true") and "/Scorecards?" in url:
            data[0]["criteria"][0]["billNumber"] = "H.R. 999"
        elif kind == "scorings" and url.endswith("/Scorings"):
            data[0]["score"] = 0
        elif kind == "criterion" and "/Criteria/M-4135-1?" in url:
            data["explanationHtml"] = "Changed native explanation"

    with pytest.raises(ScorecardSourceError, match="changed during reread"):
        acquire(drift=drift)


def test_unsupported_public_byte_retention_and_unadvertised_scope_refuse():
    with pytest.raises(ScorecardSourceError, match="hash_only"):
        acquire(policy="full")
    with pytest.raises(ScorecardSourceError, match="outside the original"):
        acquire(edition=replace(EDITION, congress="118"))


def test_native_identifiers_stay_stable_when_only_source_order_changes():
    before, _ = acquire()
    after, _ = acquire(change=lambda data: data["scorings"].reverse())
    for table, field in [
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_items", "item_id"),
        ("scorecard_member_item_results", "result_id"),
    ]:
        assert {row[field] for row in before.tables[table]} == {row[field] for row in after.tables[table]}
