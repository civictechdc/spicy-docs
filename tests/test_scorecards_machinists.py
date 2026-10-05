"""Synthetic IAM API facts; full originals remain private under hash_only."""

import json
from copy import deepcopy
from dataclasses import replace

import pytest

from spicy_docs.sources.scorecards import machinists
from spicy_docs.sources.scorecards.common import ScorecardSourceError, validate_scorecard_bundle
from tests.test_scorecards_afp import acquire, context, fixture


def values():
    raw = fixture(machinists)
    for name in ("app", "common"):
        old = f"https://{machinists.PUBLISHER.host}/{name}.js"
        new = f"https://{machinists.PUBLISHER.host}/wp-content/plugins/rds-bt50-scorecard/public/./js/bt50-scorecard-{name}.js?ver=synthetic"
        raw[new] = raw.pop(old)
        raw[machinists.PUBLISHER.index] = (
            raw[machinists.PUBLISHER.index].replace(old, new).replace(f' id="rds-bt50-scorecard-{name}-js"', "")
        )
    members = raw[machinists.PUBLISHER.api + "legislators"]
    members[0]["score_sets"][0].update(sessionid=822, niceTitle="2024")
    members[0].update(district="XY 01", biography="Synthetic native context.", offices=[])
    info = raw[machinists.PUBLISHER.api + "bills"]["scorecards"][0]["scorecard"]
    info.update(createDate="05/14/2024", updateDate="05/28/2024", subtitle="")
    bill = raw[machinists.PUBLISHER.api + "bills"]["scorecards"][0]["bills"][0]
    bill.update(stateBillID="PN155", comments="", lastAction="Confirmed in 2023. RC# 265", lastActionDate="10/25/2024")
    detail = raw[machinists.PUBLISHER.api + "legislators/detail/?legislatorId=10&scorecardId=3709"]
    detail["sponsoredBills"] = []
    for vote in detail["billVotes"]:
        vote.update(stateBillID="PN155", motion="On the Nomination", voteDate="10/25/2023", comment="")
    detail["billVotes"][1]["motion"] = "On Cloture on the Nomination RC# 264"
    return raw


def test_named_native_period_nominations_and_source_conflicts_survive():
    raw = values()
    before = deepcopy(raw)
    result, calls = acquire(raw, machinists)
    validate_scorecard_bundle(result.tables)
    assert raw == before
    card = result.tables["scorecards"][0]
    assert result.scorecard_id == "machinists:3709"
    assert card["year_text"] == "2024" and card["congress_text"] is None
    assert {m["period_text"] for m in result.tables["scorecard_metrics"]} == {"2024"}
    items = result.tables["scorecard_items"]
    assert [i["item_kind_text"] for i in items] == ["nomination", "nomination_vote", "nomination_vote"]
    assert all(i["bill_citation_text"] is None and i["congress_text"] is None for i in items)
    assert all(json.loads(i["references_json"])[0]["citation_text"] == "PN155" for i in items)
    assert items[1]["roll_number_text"] is None
    assert items[2]["roll_number_text"] == "264"
    assert items[1]["item_date_text"] == "10/25/2023"
    native = [
        json.loads(m["methodology_text"])
        for m in result.tables["scorecard_methodologies"]
        if m["methodology_id"].startswith("native-item")
    ]
    assert native[0]["lastActionDate"] == "10/25/2024"
    assert native[0]["lastAction"] == "Confirmed in 2023. RC# 265"
    member = result.tables["scorecard_members"][0]
    assert member["publisher_member_id"] == "10"
    assert json.loads(member["notes_text"])["district"] == "XY 01"
    assert all(i["scheme"] != "bioguide" for i in json.loads(member["identifiers_json"]))
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["72.125", "72.125", "0.9910", "0"]
    for r in result.tables["scorecard_member_item_results"]:
        assert r["reason_text"] == ""
    detail = next(
        m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "native-member-detail:10"
    )
    assert json.loads(detail["methodology_text"])["billVotes"][0]["comment"] == ""
    for url in raw:
        assert calls.count(url) == (1 if not url.startswith(machinists.PUBLISHER.api) else 2)


@pytest.mark.parametrize(
    "field,value", [("sessionid", 959), ("niceTitle", "119th"), ("id", 3995), ("adjustment", [{"points": 1}])]
)
def test_native_period_or_adjustment_drift_refuses(field, value):
    raw = values()
    raw[machinists.PUBLISHER.api + "legislators"][0]["score_sets"][0][field] = value
    with pytest.raises(ScorecardSourceError):
        acquire(raw, machinists)


@pytest.mark.parametrize(
    "route", ["bills", "legislators", "styles", "legislators/detail/?legislatorId=10&scorecardId=3709"]
)
def test_second_read_native_change_refuses_complete_snapshot(route):
    def change(url, occurrence, value):
        if url == machinists.PUBLISHER.api + route and occurrence == 2:
            if route == "legislators":
                value[0]["party"] = "I"
            elif route == "bills":
                value["scorecards"][0]["bills"][0]["lastActionDate"] = "changed"
            elif route == "styles":
                value["info"] += " New source rule."
            else:
                value["billVotes"][0]["comment"] = "New exclusion."
        return value

    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(values(), machinists, change=change)


@pytest.mark.parametrize("status", [404, 500])
def test_http_failure_never_means_empty_edition(status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        acquire(values(), machinists, status={machinists.PUBLISHER.api + "legislators": status})


def test_complete_declared_catalogue_and_unknown_edition_refuse():
    raw = values()
    raw[machinists.PUBLISHER.api + "bills"]["scorecards"][0]["scorecard"]["ratedBills"] = 2
    with pytest.raises(ScorecardSourceError, match="count"):
        acquire(raw, machinists)
    ctx, _ = context(values())
    with pytest.raises(ScorecardSourceError):
        machinists.acquire_scorecard(replace(machinists.EDITION, edition_id="2022"), ctx)


def test_iam_native_client_without_script_ids_is_explicit_and_duplicate_refuses():
    raw = values()
    ctx, _ = context(raw)
    assert machinists.list_scorecards(ctx) == (machinists.EDITION,)
    script = raw[machinists.PUBLISHER.index].split("<script", 1)[1].split("</script>", 1)[0]
    raw[machinists.PUBLISHER.index] += "<script" + script + "</script>"
    with pytest.raises(ScorecardSourceError, match="application"):
        acquire(raw, machinists)
