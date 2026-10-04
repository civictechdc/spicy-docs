"""Synthetic native API shapes exercise GOA scope, completeness and header bounds."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import goa as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

SCRIPT = "https://www.votervoice.net/UserSite/Scripts/Scorecard.Index?v=synthetic"
EDITION = reader.ScorecardEdition(
    "goa", "4358-1848", reader.INDEX, "2025-2026 Regular Session (119th)", congress="119", chamber="both"
)


def acquire(
    *, change=None, drift=None, aggregate=False, status=200, list_only=False, policy="hash_only", edition=EDITION
):
    data = json.loads((Path(__file__).parent / "fixtures/scorecards/goa/source.json").read_bytes())
    if change:
        change(data)
    calls, counts = [], Counter()
    bodies = {
        reader.INDEX: '<script src="' + reader.PLUGIN + '"></script>',
        reader.PLUGIN: "siteRootUrl: 'https://www.votervoice.net/iframes/GunOwners', defaultSrc: '/Scorecard'",
        reader.APP: 'api: { url: "/Api", key: "synthetic-public-header" }, associationIdName: "GunOwners"; '
        '<script src="' + SCRIPT.removeprefix("https://www.votervoice.net") + '"></script>',
        SCRIPT: 'y=r("<td>N/A<\\/td>");"/Scorecards/"+n+"/Scorings"',
    }

    def fetch(url, *, method="GET", content=None, request_headers=None):
        calls.append((url, request_headers))
        counts[url] += 1
        assert method == "GET" and content is None
        if url.startswith(reader.API):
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
                value = data["editions"]
            elif url.endswith("/Scorings"):
                value = data["scorings"]
            else:
                cid = url.split("/Criteria/")[1].split("?")[0]
                value = data["details"][cid]
            value = deepcopy(value)
            if drift:
                drift(url, counts[url], value)
            body, content_type = json.dumps(value).encode(), "application/json"
        return CapturedBodyResponse(url, url, status, content_type, "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(
        fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, fetch_request=fetch, evidence_policy=policy
    )
    selected = reader.GOAAggregateReader() if aggregate else reader.GOAReader()
    return (selected.list_scorecards(context) if list_only else selected.acquire_scorecard(edition, context)), calls


def test_complete_details_preserve_missing_scores_zero_effects_and_literal_action_spelling():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 16
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["100", "N/A", "0"]
    assert [r["value_number"] for r in ratings] == ["100", None, "0"]
    assert result.tables["scorecard_members"][1]["party"] is None
    assert result.tables["scorecard_members"][0]["district"] == "001"
    actions = result.tables["scorecard_member_item_results"]
    assert len(actions) == 9
    assert (
        next(r for r in actions if r["publisher_member_key"] == "1" and r["item_id"] == "C-4358-3")["action_text"]
        == "Cosponser"
    )
    assert (
        next(r for r in actions if r["publisher_member_key"] == "2" and r["item_id"] == "M-4358-1")[
            "contribution_number"
        ]
        == "-1"
    )
    assert all(r["counts_toward_metric"] is None for r in actions)
    items = result.tables["scorecard_items"]
    assert items[0]["roll_number_text"] == "3" and items[0]["item_date_text"] == "7/1/2025"
    assert items[0]["publisher_position_text"] == "true"
    assert items[2]["publisher_position_text"] is None and items[2]["bill_citation_text"] is None
    assert json.loads(items[0]["references_json"])[0]["citation_text"].startswith("http://")
    assert all(i["weight_number"] is None for i in result.tables["scorecard_metric_items"])


def test_explicit_aggregate_rendition_never_requires_or_invents_detail_fields():
    result, calls = acquire(aggregate=True, change=lambda d: d.update(details={}))
    assert len(calls) == 10 and not any("/Criteria/" in url for url, _ in calls)
    assert result.tables["scorecard_snapshots"][0]["parser_version"] == reader.aggregate_parser_version
    assert result.tables["scorecard_methodologies"] == []
    assert all(
        i["publisher_position_text"] is None and i["references_json"] == "[]" for i in result.tables["scorecard_items"]
    )
    assert result.tables["scorecard_member_item_results"][0]["action_text"] == "1"


def test_source_defined_federal_edition_identity_and_history():
    editions, _ = acquire(list_only=True)
    assert [e.congress for e in editions] == ["119", "115"]
    assert [e.is_current for e in editions] == [True, False]


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_read_cannot_be_empty_success(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


@pytest.mark.parametrize("field", ["editions", "scorings"])
def test_empty_source_arrays_refuse(field):
    with pytest.raises(ScorecardSourceError, match="complete nonempty"):
        acquire(change=lambda d: d.update({field: []}))


@pytest.mark.parametrize(
    "failure",
    [
        "duplicate_member",
        "duplicate_item",
        "duplicate_factor",
        "unknown_factor",
        "state_office",
        "missing_effect",
        "missing_group_member",
        "duplicate_group_member",
        "wrong_attribution",
        "no_federal",
    ],
)
def test_population_or_identity_inconsistency_refuses(failure):
    def change(d):
        if failure == "duplicate_member":
            d["scorings"].append(deepcopy(d["scorings"][0]))
        elif failure == "duplicate_item":
            d["editions"][0]["criteria"].append(deepcopy(d["editions"][0]["criteria"][0]))
        elif failure == "duplicate_factor":
            d["scorings"][0]["factors"].append(deepcopy(d["scorings"][0]["factors"][0]))
        elif failure == "unknown_factor":
            d["scorings"][0]["factors"][0]["criterionId"] = "M-4358-999"
        elif failure == "state_office":
            d["scorings"][0]["official"]["office"]["electedBody"] = "California Assembly"
        elif failure == "missing_effect":
            d["scorings"][0]["factors"][0].pop("effect")
        elif failure == "missing_group_member":
            d["details"]["M-4358-1"]["positions"][0]["officials"].pop()
        elif failure == "duplicate_group_member":
            d["details"]["M-4358-1"]["positions"][1]["officials"].append({"occupancyId": 1, "displayName": "Alpha"})
        elif failure == "wrong_attribution":
            d["details"]["M-4358-1"]["legislativeMotion"]["associationStance"]["associationName"] = "Other"
        elif failure == "no_federal":
            d["governments"][0]["uri"] = "./USA/CA"

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


@pytest.mark.parametrize("kind", ["catalog", "scorings", "criterion"])
def test_independent_reread_rejects_same_identity_changed_source(kind):
    def drift(url, number, value):
        if number != 2:
            return
        if kind == "catalog" and "/Scorecards?" in url:
            value[0]["criteria"][0]["name"] += " changed"
        if kind == "scorings" and url.endswith("/Scorings"):
            value[0]["score"] = 99
        if kind == "criterion" and "/Criteria/M-4358-1?" in url:
            value["explanationHtml"] = "Changed"

    with pytest.raises(ScorecardSourceError, match="changed during reread"):
        acquire(drift=drift)


def test_full_evidence_and_unadvertised_edition_refuse():
    with pytest.raises(ScorecardSourceError, match="hash_only"):
        acquire(policy="full")
    with pytest.raises(ScorecardSourceError, match="not in the original"):
        acquire(edition=replace(EDITION, congress="118"))


def test_stable_source_ids_ignore_population_order():
    before, _ = acquire()
    after, _ = acquire(change=lambda d: d["scorings"].reverse())
    for table, fields in [
        ("scorecard_members", ["publisher_member_key"]),
        ("scorecard_items", ["item_id"]),
        ("scorecard_member_item_results", ["result_id"]),
    ]:
        assert {tuple(row[field] for field in fields) for row in before.tables[table]} == {
            tuple(row[field] for field in fields) for row in after.tables[table]
        }
