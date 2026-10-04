"""Native ILA detail forms, every point cell, complete enumeration and drift refusals."""

import json
from collections import Counter
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import ila_details as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse
from tests.test_scorecards_ila_catalogue import encoded
from tests.test_scorecards_ila_catalogue import fixture as catalogue_fixture


def fixture():
    data, _ = catalogue_fixture()
    catalogue = reader.catalogue
    manifest = catalogue.BASE + "/_next/static/native-build/_buildManifest.js"
    member_loader = catalogue.BASE + "/_next/static/chunks/pages/lawmakers/%5Bslug%5D-abc123.js"
    data[catalogue.INDEX] = data[catalogue.INDEX].replace(
        b"</html>", b'<script src="/_next/static/native-build/_buildManifest.js"></script></html>'
    )
    data[manifest] = b'self.__BUILD_MANIFEST={"/lawmakers/[slug]":["static/chunks/pages/lawmakers/[slug]-abc123.js"]};'
    data[member_loader] = b"/api/lawmakerPage/personDetail?personId= &organizationId="
    native_items = json.loads(data[catalogue.ARTICLES])["articles"]
    for identifier, chamber in [("native-1", "House"), ("native-2", "Senate")]:
        person = dict.fromkeys(reader.PERSON_FIELDS)
        person.update(
            id=identifier,
            personId=identifier,
            name="Native " + chamber,
            role="Rep" if chamber == "House" else "Sen",
            party="R",
            district="04" if chamber == "House" else "",
            chamber=chamber,
            state="US",
            year=2026,
            districtGrade="B+",
            rawSourceData={"native_context": "Preserve original context"},
            categories=[
                {
                    "categories": ["Education"],
                    "category": "Education",
                    "points": 3,
                    "score": 0.75,
                    "votes": 2,
                    "year": 2024,
                    "total": 2,
                }
            ],
            categoriesByYear=[{"category": "Education", "score": 0.75, "year": y} for y in [2024, 2025]],
            scores=[
                {
                    "id": identifier,
                    "points": -2,
                    "score": "75.1234567890123456789",
                    "votes": 2,
                    "total": 7,
                    "year": y,
                    "is_na": 1,
                    "meetsThreshold": False,
                }
                for y in [2024, 2025]
            ],
            allScores=[
                {
                    "id": identifier,
                    "points": -2,
                    "score": "0.751234567890123456789",
                    "votes": 2,
                    "total": 7,
                    "year": y,
                    "is_na": 1,
                }
                for y in [2024, 2025]
            ],
        )
        person["from"] = "FL"
        actions = []
        for ordinal, item in enumerate(native_items):
            action = dict.fromkeys(reader.DETAIL_ARTICLE_FIELDS)
            action.update(item)
            action.update(points=-1 if ordinal == 0 else 0, role=person["role"], chamber=chamber)
            actions.append(action)
        data[reader.detail_url(identifier)] = encoded({"person": person, "personYearArticles": actions})
    return data, manifest, member_loader


def run(data, *, mutate=None, status=None, max_requests=2000):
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

    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())}, max_requests=max_requests)
    return reader.acquire_scorecard(reader.list_scorecards(context)[0], context)


def test_complete_native_detail_preserves_distinct_score_forms_zero_points_and_conflicting_chamber():
    data, _, _ = fixture()
    result = run(data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 2
    assert len(result.tables["scorecard_member_ratings"]) == 56
    assert len(result.tables["scorecard_member_item_results"]) == 4
    ratings = result.tables["scorecard_member_ratings"]
    assert any(
        r["metric_id"] == "scores:2024:score"
        and r["value_text"] == "75.1234567890123456789"
        and r["value_status_text"] == "1"
        for r in ratings
    )
    assert any(
        r["metric_id"] == "allScores:2024:score" and r["value_text"] == "0.751234567890123456789" for r in ratings
    )
    assert all(r["value_number"] is None for r in ratings if r["metric_id"] == "districtGrade")
    assert all(
        m["period_text"] is None for m in result.tables["scorecard_metrics"] if m["metric_id"].startswith("categories:")
    )
    items = {r["item_id"]: r for r in result.tables["scorecard_items"]}
    outcomes = result.tables["scorecard_member_item_results"]
    assert any(r["result_text"] == "0" and r["contribution_number"] == "0" for r in outcomes)
    assert all(r["action_text"] is None and r["eligibility_text"] is None for r in outcomes)
    assert all(r["metric_id"] is None and json.loads(r["reason_text"])["year"] in {2024, 2025} for r in outcomes)
    assert any(items[r["item_id"]]["chamber_text"] != json.loads(r["reason_text"])["chamber"] for r in outcomes)
    assert all(r["roll_number_text"] is None and r["congress_text"] is None for r in items.values())
    assert all(
        json.loads(m["notes_text"])["rawSourceData"] == {"native_context": "Preserve original context"}
        for m in result.tables["scorecard_members"]
    )


@pytest.mark.parametrize(
    "fault",
    [
        "wrong-person",
        "partial-person",
        "partial-score",
        "duplicate-score",
        "unknown-category",
        "category-year",
        "percent-fraction-period",
        "partial-action",
        "duplicate-action",
        "unknown-item",
        "native-item-conflict",
        "missing-item-coverage",
    ],
)
def test_detail_or_enumeration_shape_failure_refuses_whole_scope(fault):
    data, _, _ = fixture()
    for identifier in ["native-1", "native-2"]:
        url = reader.detail_url(identifier)
        raw = json.loads(data[url])
        if fault == "wrong-person":
            raw["person"]["personId"] = "wrong"
        elif fault == "partial-person":
            del raw["person"]["allScores"]
        elif fault == "partial-score":
            del raw["person"]["scores"][0]["is_na"]
        elif fault == "duplicate-score":
            raw["person"]["scores"].append(raw["person"]["scores"][0])
        elif fault == "unknown-category":
            raw["person"]["categories"][0]["category"] = "Unknown"
        elif fault == "category-year":
            raw["person"]["categories"][0]["year"] = 2001
        elif fault == "percent-fraction-period":
            raw["person"]["allScores"].pop()
        elif fault == "partial-action":
            del raw["personYearArticles"][0]["points"]
        elif fault == "duplicate-action":
            raw["personYearArticles"].append(raw["personYearArticles"][0])
        elif fault == "unknown-item":
            raw["personYearArticles"][0]["articleId"] = "unknown"
        elif fault == "native-item-conflict":
            raw["personYearArticles"][0]["weight"] = 99
        elif fault == "missing-item-coverage":
            raw["personYearArticles"].pop()
        data[url] = encoded(raw)
    with pytest.raises(ScorecardSourceError):
        run(data)


@pytest.mark.parametrize("field", ["points", "category-year", "context"])
def test_complete_detail_reread_compares_native_point_category_label_and_context(field):
    data, _, _ = fixture()
    target = reader.detail_url("native-1")

    def mutate(url, count, body):
        if url != target or count != 2:
            return body
        raw = json.loads(body)
        if field == "points":
            raw["personYearArticles"][0]["points"] = 1
        elif field == "category-year":
            raw["person"]["categories"][0]["year"] = 2025
        else:
            raw["person"]["rawSourceData"] = {"native_context": "Changed"}
        return encoded(raw)

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        run(data, mutate=mutate)


def test_failed_member_http_response_and_exhausted_request_budget_refuse_scope():
    data, _, _ = fixture()
    with pytest.raises(ScorecardSourceError):
        run(data, status=lambda url: 500 if url == reader.detail_url("native-2") else 200)
    with pytest.raises(ScorecardSourceError):
        run(data, max_requests=12)


def test_native_build_selection_and_detail_endpoint_are_required():
    data, manifest, member_loader = fixture()
    data[manifest] = data[manifest].replace(b'"/lawmakers/[slug]"', b'"/other"')
    with pytest.raises(ScorecardSourceError):
        run(data)
    data, _, member_loader = fixture()
    data[member_loader] = b"An unrelated loader"
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_native_person_id_is_encoded_as_one_query_value():
    assert reader.detail_url("native&organizationId=other").endswith(
        "personId=native%26organizationId%3Dother&organizationId=1"
    )


def test_native_identifiers_remain_stable_when_detail_arrays_reorder():
    data, _, _ = fixture()
    first = run(data)
    for identifier in ["native-1", "native-2"]:
        url = reader.detail_url(identifier)
        raw = json.loads(data[url])
        raw["personYearArticles"].reverse()
        for group in reader.GROUP_FIELDS:
            raw["person"][group].reverse()
        data[url] = encoded(raw)
    second = run(data)
    for table, fields in [
        ("scorecard_member_item_results", ["publisher_member_key", "item_id", "result_id"]),
        ("scorecard_member_ratings", ["publisher_member_key", "metric_id"]),
    ]:
        assert {tuple(r[f] for f in fields) for r in first.tables[table]} == {
            tuple(r[f] for f in fields) for r in second.tables[table]
        }
