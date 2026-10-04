"""Native ILA periods, signed weights, threshold flags and stable complete arrays."""

import json
from collections import Counter
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import ila_catalogue as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def encoded(value):
    return json.dumps(value).encode().replace(b'"75.1234567890123456789"', b"75.1234567890123456789")


def fixture():
    loader = reader.BASE + "/_next/static/chunks/pages/_app-abc123.js"
    organization = {
        "id": "1",
        "name": "Institute for Legislative Analysis",
        "host": "analysis.limitedgov.org",
        "settings": {"website": "https://scorecard.limitedgov.org/", "title": "Congressional Vote Record Index"},
    }
    periods = [{"label": y, "value": y} for y in ["2025", "2024"]] + [{"label": "Lifetime", "value": "lifetime"}]
    couples = [{"state": "US", "year": year} for year in [2024, 2025]]
    data = {
        reader.INDEX: b'<html><script id="__NEXT_DATA__" type="application/json">'
        + encoded(
            {
                "page": "/",
                "props": {
                    "pageProps": {"organization": organization, "origin": reader.BASE, "yearsAndStates": couples}
                },
            }
        )
        + b'</script><script src="/_next/static/chunks/pages/_app-abc123.js"></script></html>',
        loader: b"/api/leaderboardPage/leaderboardData?organizationId= &state= &year= &needCongressAndState= /api/legislationPage/articles?organizationId= /api/legislatorScorecard/categories?organizationId=",
        reader.METHOD: b'<div class="entry-content"><div class="et_pb_text_inner"><h1>Methodology</h1><p>The Limited Government Index utilizes voting records on a percentage scale.</p><div>Native policy exclusions apply.</div></div></div>',
        reader.CATEGORIES: encoded({"categories": [{"id": 1, "name": "Education"}, {"id": 27, "name": "Culture"}]}),
    }
    members = []
    for chamber, identifier in [("House", "native-1"), ("Senate", "native-2")]:
        member = dict.fromkeys(reader.MEMBER_FIELDS)
        member.update(
            id=identifier,
            name="Native " + chamber,
            party="R",
            district="04" if chamber == "House" else "",
            state="US",
            chamber=chamber,
            score="75.1234567890123456789",
            points=-2,
            total=17,
            votes=2,
            weightSum=3,
            meetsThreshold=chamber == "House",
            rank=1,
        )
        member["from"] = "FL"
        members.append(member)
    for period in ["2024", "2025", "lifetime"]:
        data[reader.leaderboard_url(period)] = encoded(
            {
                "people": members,
                "maxYearMatch": True,
                "uniqueParties": ["All", "R"],
                "uniqueYears": periods,
                "stateYearCoupling": couples,
            }
        )
    items = []
    for year, chamber in [(2024, "House"), (2025, "Senate")]:
        item = dict.fromkeys(reader.ARTICLE_FIELDS)
        item.update(
            articleId=f"native-{year}",
            title="Repeated bill action",
            description="Native amendment narrative",
            ilaPosition="Oppose is the Limited Government Position",
            weight=-2 if year == 2024 else 3,
            categories=["Education"],
            year=year,
            chamber=chamber,
            billNumber="H.R.1 (Native amendment)",
            state="US",
            status="Undefined",
            inFavor=42,
            opposed=55,
        )
        items.append(item)
    data[reader.ARTICLES] = encoded(
        {
            "articles": items,
            "uniqueCategories": ["Education"],
            "uniqueYears": [2024, 2025],
            "categoryPairs": [{"id": 1, "name": "Education"}],
        }
    )
    return data, loader


def run(data, period="2024", *, mutate=None, status=None):
    seen = Counter()

    def fetch(url):
        seen[url] += 1
        return CapturedBodyResponse(
            url,
            url,
            status(url) if status else 200,
            "application/json" if "/api/" in url else "text/html",
            "2026-10-04T00:00:00Z",
            mutate(url, seen[url], data[url]) if mutate else data[url],
        )

    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())})
    editions = reader.list_scorecards(context)
    return reader.acquire_scorecard(next(e for e in editions if e.edition_id == period + "-api-catalogue"), context)


def test_literal_native_precision_negative_weights_and_threshold_flags():
    data, _ = fixture()
    result = run(data)
    validate_scorecard_bundle(result.tables)
    ratings = result.tables["scorecard_member_ratings"]
    assert len(ratings) == 10
    assert all(r["value_text"] == "75.1234567890123456789" for r in ratings if r["metric_id"] == "score")
    assert any(r["value_status_text"] == "false" and r["value_number"] is not None for r in ratings)
    assert result.tables["scorecard_metric_items"][0]["weight_text"] == "-2"
    assert result.tables["scorecard_member_item_results"] == []
    members = result.tables["scorecard_members"]
    assert all(m["state"] == "FL" for m in members)
    assert all(json.loads(m["identifiers_json"])[0]["scheme"] == "limitedgov.org:person" for m in members)
    item = result.tables["scorecard_items"][0]
    assert item["publisher_item_id"] == "native-2024"
    assert item["bill_citation_text"] == "H.R.1 (Native amendment)"
    assert item["roll_number_text"] is None and item["congress_text"] is None
    assert item["publisher_position_text"] == "Oppose is the Limited Government Position"
    assert json.loads(item["references_json"])[0]["citation_text"] == item["bill_citation_text"]
    assert any(
        "Native policy exclusions apply." in r["methodology_text"] for r in result.tables["scorecard_methodologies"]
    )


def test_lifetime_retains_every_item_and_native_period_without_year_inference():
    data, _ = fixture()
    result = run(data, "lifetime")
    assert len(result.tables["scorecard_items"]) == 2
    assert result.tables["scorecards"][0]["year_text"] is None
    assert all(m["period_text"] == "Lifetime" for m in result.tables["scorecard_metrics"])


def test_native_empty_name_keeps_identity_and_rating_without_name_invention():
    data, _ = fixture()
    raw = json.loads(data[reader.leaderboard_url("2024")])
    raw["people"][0]["name"] = ""
    data[reader.leaderboard_url("2024")] = encoded(raw)
    result = run(data)
    member = result.tables["scorecard_members"][0]
    assert member["member_name"] == "" and member["publisher_member_id"] == "native-1"
    assert len(result.tables["scorecard_member_ratings"]) == 10


@pytest.mark.parametrize(
    "fault",
    [
        "duplicate-member",
        "partial-member",
        "empty-roster",
        "wrong-state",
        "threshold-text",
        "unknown-period",
        "missing-period",
    ],
)
def test_roster_or_period_drift_refuses_entire_snapshot(fault):
    data, _ = fixture()
    for period in ["2024", "2025", "lifetime"]:
        raw = json.loads(data[reader.leaderboard_url(period)])
        if fault == "duplicate-member":
            raw["people"].append(raw["people"][0])
        elif fault == "partial-member":
            del raw["people"][0]["weightSum"]
        elif fault == "empty-roster":
            raw["people"] = []
        elif fault == "wrong-state":
            raw["people"][0]["state"] = "FL"
        elif fault == "threshold-text":
            raw["people"][0]["meetsThreshold"] = "false"
        elif fault == "unknown-period":
            raw["uniqueYears"].append({"label": "2023", "value": "2023"})
        elif fault == "missing-period":
            raw["stateYearCoupling"] = [{"state": "US", "year": 2025}]
        data[reader.leaderboard_url(period)] = encoded(raw)
    with pytest.raises(ScorecardSourceError):
        run(data)


@pytest.mark.parametrize(
    "fault",
    [
        "duplicate-item",
        "partial-item",
        "unknown-category",
        "wrong-category-id",
        "missing-year",
        "bad-weight",
        "empty-items",
    ],
)
def test_item_array_and_category_reconciliation_refuse_source_drift(fault):
    data, _ = fixture()
    raw = json.loads(data[reader.ARTICLES])
    if fault == "duplicate-item":
        raw["articles"].append(raw["articles"][0])
    elif fault == "partial-item":
        del raw["articles"][0]["ilaPosition"]
    elif fault == "unknown-category":
        raw["articles"][0]["categories"] = ["Unknown"]
    elif fault == "wrong-category-id":
        raw["categoryPairs"][0]["id"] = 27
    elif fault == "missing-year":
        raw["uniqueYears"] = [2025]
    elif fault == "bad-weight":
        raw["articles"][0]["weight"] = "approx. -2"
    elif fault == "empty-items":
        raw["articles"] = []
    data[reader.ARTICLES] = encoded(raw)
    with pytest.raises(ScorecardSourceError):
        run(data)


@pytest.mark.parametrize("target", ["roster", "articles", "categories", "loader", "app", "methodology"])
def test_stable_rereads_cover_all_authoritative_inputs(target):
    data, loader = fixture()
    url = {
        "roster": reader.leaderboard_url("2024"),
        "articles": reader.ARTICLES,
        "categories": reader.CATEGORIES,
        "loader": loader,
        "app": reader.INDEX,
        "methodology": reader.METHOD,
    }[target]

    def mutate(requested, count, body):
        threshold = 3 if target == "app" else 2
        if requested != url or count < threshold:
            return body
        if target == "loader":
            return body + b" modified-native-code"
        if target == "app":
            return body.replace(b"Congressional Vote Record Index", b"Changed Title")
        if target == "methodology":
            return body.replace(b"percentage scale", b"percentage scale changed")
        raw = json.loads(body)
        if target == "roster":
            raw["people"][0]["points"] = 99
        elif target == "articles":
            raw["articles"][0]["weight"] = -3
        else:
            raw["categories"][1]["name"] = "Changed unused category"
        return encoded(raw)

    with pytest.raises(ScorecardSourceError):
        run(data, mutate=mutate)


def test_transport_failure_and_challenge_html_do_not_establish_absence():
    data, _ = fixture()
    with pytest.raises(ScorecardSourceError):
        run(data, status=lambda url: 500 if url == reader.ARTICLES else 200)
    data[reader.ARTICLES] = b"<html><p>Please enable Javascript</p></html>"
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_native_keys_remain_stable_when_source_arrays_reorder():
    data, _ = fixture()
    first = run(data, "lifetime")
    for url in [reader.ARTICLES, *[reader.leaderboard_url(p) for p in ["2024", "2025", "lifetime"]]]:
        raw = json.loads(data[url])
        field = "articles" if url == reader.ARTICLES else "people"
        raw[field] = list(reversed(raw[field]))
        data[url] = encoded(raw)
    second = run(data, "lifetime")
    for table, field in [("scorecard_items", "item_id"), ("scorecard_members", "publisher_member_key")]:
        assert {r[field] for r in first.tables[table]} == {r[field] for r in second.tables[table]}
