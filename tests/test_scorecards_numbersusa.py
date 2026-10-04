"""Synthetic original-API shapes; complete live captures stay in the private corpus."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import numbersusa
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixtures():
    base = numbersusa.BASE
    query = base + "grades/search/?congress=119"
    options = {
        "current_congress_id": 119,
        "states": [{"id": 206000, "abbreviation": "CA"}],
        "chambers": [{"id": 1, "name": "House"}, {"id": 2, "name": "Senate"}],
        "subjects": [
            {"id": "", "name": "Overall Grade"},
            {"id": "-1", "name": "Career Grade"},
            {"id": 22, "name": "All Great Solutions"},
        ],
        "congress_terms": [{"id": 119, "start_year": 2025, "end_year": 2026}],
    }
    members = [
        {
            "id": 1,
            "name": "Synthetic House",
            "state": "DC01",
            "current_score": 80,
            "congress_id": 119,
            "current_score_letter_grade": "B",
            "title": "Rep",
            "party": "X",
            "bioguide_id": "H000001",
        },
        {
            "id": 2,
            "name": "Synthetic Senate",
            "state": "CA",
            "current_score": 80,
            "congress_id": 119,
            "current_score_letter_grade": "B",
            "title": "Sen",
            "party": "X",
            "bioguide_id": "S000001",
        },
    ]

    def roster(rows):
        return {"brackets": {"B": rows, "no_grade": []}}

    payloads = {
        numbersusa.INDEX: '<script>window.NUSA_URLS={"django_api_url":"https://grades.numbersusa.org/v1"};</script>',
        base + "grades/filter-options/": options,
        base + "congress/all/": {"congress_ids": [119]},
        base + "grades/119/ranges/": {
            "grade_ranges": [{"display_grade": "B", "lower_percentage": 71, "higher_percentage": 80}]
        },
        query: roster(members),
        query + "&state=CA": roster([members[1]]),
        query + "&state=DC": roster([members[0]]),
        query + "&chamber=1": roster([members[0]]),
        query + "&chamber=2": roster([members[1]]),
        query + "&subject=22": roster(members),
        query + "&subject=-1": roster([{**member, "current_score": 75} for member in members]),
    }
    for member in members:
        member_id = member["id"]
        action = {
            "id": member_id * 10,
            "action_id": member_id * 100,
            "category_id": 16,
            "date": "2025-02-25",
            "action_header": "Member sponsored this bill",
            "action_text": "Literal rendered action prose",
            "correct_header": '<p>Cosponsor <a href="https://www.congress.gov/bill/119th-congress/house-bill/551">H.R. 551</a></p>',
            "correct_text": "Literal template {{ legislator.lastname }}",
            "correct_points": "35.0",
            "incorrect_header": None,
            "incorrect_text": None,
            "incorrect_points": "0.0",
            "is_right_answer": True,
            "order": 5,
        }

        def category(category_id, title, children, actions, display_score, display_grade, member_id=member_id):
            return {
                "title": title,
                "description": "Literal source explanation",
                "weight": "2.0",
                "literals": children,
                "actions": actions,
                "ratios": [],
                "totals": {"numerator": 0, "denominator": "2.5"},
                "nonaction_description": "Literal exclusion or nonaction explanation",
                "nonaction_is_action": 1,
                "score": {
                    "category_id": category_id,
                    "congress_id": 119,
                    "legislator": member_id,
                    "display_score": display_score,
                    "display_grade": {"display_grade": display_grade} if display_grade is not None else None,
                    "total_actions": 1,
                    "numerator": "0.0",
                    "denominator": "2.0",
                },
            }

        actions = [action]
        if member_id == 1:
            actions.append(
                {**action, "date": "2025-01-16", "action_header": "Same source definition, another dated observation"}
            )
        child = category(16, "E-Verify (GS)", [], actions, None, None)
        parent = category(22, "Support Great Solutions", [child], [], 80, "B")
        payloads[base + f"legislator/{member_id}/gradecard/119/"] = {
            "selected_congress_id": 119,
            "legislator": {
                "id": member_id,
                "bioguide_id": member["bioguide_id"],
                "firstname": "Synthetic",
                "lastname": member["title"],
            },
            "legislative_body": {"name": "House" if member["title"] == "Rep" else "Senate"},
            "overall_scores": [
                {"congress_id": 119, "score": 80, "letter_grade": "B"},
                {"congress_id": 118, "score": 90, "letter_grade": "A"},
            ],
            "categories": [parent],
        }
    return payloads


def context(payloads, *, mutate=None, status=200, max_requests=2000, content_type=None):
    calls = Counter()

    def fetch(url):
        calls[url] += 1
        data = deepcopy(payloads[url])
        if mutate:
            data = mutate(url, calls[url], data)
        body = data.encode() if isinstance(data, str) else json.dumps(data).encode()
        return CapturedBodyResponse(
            url,
            url,
            status,
            content_type or ("text/html" if isinstance(data, str) else "application/json"),
            "2026-10-04T00:00:00Z",
            body,
        )

    return ScorecardContext(
        fetch, lambda response, stage: {"capture_id": str(uuid4())}, max_requests=max_requests
    ), calls


def acquire(payloads=None, **kwargs):
    reader_context, calls = context(payloads or fixtures(), **kwargs)
    return numbersusa.acquire_scorecard(numbersusa._edition("119"), reader_context), calls


def test_complete_native_categories_career_and_actions():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 2
    assert len(result.tables["scorecard_member_ratings"]) == 16
    assert len(result.tables["scorecard_items"]) == 2
    assert len(result.tables["scorecard_member_item_results"]) == 3
    assert calls[numbersusa.BASE + "grades/search/?congress=119&state=DC"] == 1
    assert calls[numbersusa.BASE + "legislator/1/gradecard/119/"] == 2
    assert {row["weight_number"] for row in result.tables["scorecard_metric_components"]} == {"2.0"}
    for row in result.tables["scorecard_member_ratings"]:
        if row["metric_id"].endswith(":grade"):
            assert row["value_number"] is None
    results = result.tables["scorecard_member_item_results"]
    assert {json.loads(row["action_text"])["date"] for row in results} == {"2025-01-16", "2025-02-25"}
    assert all(row["contribution_number"] is None for row in results)
    assert json.loads(result.tables["scorecard_items"][0]["references_json"])[0]["citation_text"].endswith("/551")


def test_stable_identifiers_when_api_arrays_are_reordered():
    original, _ = acquire()
    payloads = fixtures()
    for url, value in payloads.items():
        if "/grades/search/" in url:
            value["brackets"]["B"].reverse()
        if "/legislator/" in url:
            value["categories"][0]["literals"][0]["actions"].reverse()
    reordered, _ = acquire(payloads)
    for table, field in (
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_items", "item_id"),
        ("scorecard_member_item_results", "result_id"),
    ):
        assert {row[field] for row in original.tables[table]} == {row[field] for row in reordered.tables[table]}


@pytest.mark.parametrize("status", [403, 404, 500])
def test_http_failures_never_produce_an_empty_snapshot(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


@pytest.mark.parametrize(
    "failure",
    [
        "empty",
        "truncated",
        "challenge",
        "duplicate",
        "pagination",
        "state",
        "chamber",
        "overall",
        "category",
        "ratio",
        "member_identity",
        "action_definition",
        "edition",
        "budget",
    ],
)
def test_incomplete_or_changed_shapes_refuse_whole_edition(failure):
    payloads = fixtures()
    query = numbersusa.BASE + "grades/search/?congress=119"
    member_url = numbersusa.BASE + "legislator/1/gradecard/119/"
    if failure == "empty":
        payloads[query]["brackets"]["B"] = []
    elif failure == "truncated":
        payloads[query] = '{"brackets":'
    elif failure == "challenge":
        payloads[query] = "<html>Just a moment</html>"
    elif failure == "duplicate":
        payloads[query]["brackets"]["B"].append(payloads[query]["brackets"]["B"][0])
    elif failure == "pagination":
        payloads[query]["next"] = "page2"
    elif failure == "state":
        payloads[query + "&state=DC"]["brackets"]["B"] = []
    elif failure == "chamber":
        payloads[query + "&chamber=1"]["brackets"]["B"] = []
    elif failure == "overall":
        payloads[member_url]["overall_scores"][0]["score"] = 81
    elif failure == "category":
        payloads[member_url]["categories"][0]["score"]["display_score"] = 81
    elif failure == "ratio":
        payloads[member_url]["categories"][0]["ratios"] = [{"unexpected": True}]
    elif failure == "member_identity":
        payloads[member_url]["legislator"]["bioguide_id"] = "OTHER"
    elif failure == "action_definition":
        payloads[member_url]["categories"][0]["literals"][0]["actions"][1]["correct_points"] = "99.0"
    elif failure == "edition":
        payloads[numbersusa.BASE + "congress/all/"]["congress_ids"] = [118]
    with pytest.raises(ScorecardSourceError):
        acquire(payloads, max_requests=2 if failure == "budget" else 2000)


@pytest.mark.parametrize(
    "route",
    [
        "legislator/1/gradecard/119/",
        "grades/search/?congress=119",
        "grades/search/?congress=119&subject=-1",
        "grades/filter-options/",
    ],
)
def test_changed_rereads_refuse_whole_edition(route):
    def mutate(url, count, data):
        if url == numbersusa.BASE + route and count == 2:
            data["drift"] = True
        return data

    with pytest.raises(ScorecardSourceError):
        acquire(mutate=mutate)


def test_listing_only_advertises_publisher_editions():
    reader_context, _ = context(fixtures())
    editions = numbersusa.list_scorecards(reader_context)
    assert editions == (numbersusa._edition("119"),)
    with pytest.raises(ScorecardSourceError, match="catalog"):
        numbersusa.acquire_scorecard(replace(editions[0], congress="118", edition_id="118"), reader_context)


def test_metadata_only_has_no_source_digest():
    reader_context, _ = context(fixtures())
    reader_context.evidence_policy = "metadata_only"
    result = numbersusa.acquire_scorecard(numbersusa._edition("119"), reader_context)
    assert result.tables["scorecard_snapshots"][0]["methodology_digest"] is None


def test_same_reader_selects_historical_member_chamber():
    payloads = fixtures()
    options = payloads[numbersusa.BASE + "grades/filter-options/"]
    options["congress_terms"].append({"id": 118, "start_year": 2023, "end_year": 2024})
    payloads[numbersusa.BASE + "congress/all/"]["congress_ids"] = [119, 118]
    historical = {}
    for url, data in payloads.items():
        if "119" not in url:
            continue
        data = deepcopy(data)
        if "brackets" in data:
            for rows in data["brackets"].values():
                for member in rows:
                    member["congress_id"] = 118
                    if member["id"] == 2:
                        member.update(title="Rep", state="CA02")
        if "/legislator/" in url:
            data["selected_congress_id"] = 118
            data["overall_scores"] = [{"congress_id": 118, "score": 80, "letter_grade": "B"}]
            data["legislative_body"]["name"] = "House"
            for category in [data["categories"][0], data["categories"][0]["literals"][0]]:
                category["score"]["congress_id"] = 118
        historical[url.replace("119", "118")] = data
    query = numbersusa.BASE + "grades/search/?congress=118"
    historical[query + "&chamber=1"] = deepcopy(historical[query])
    historical[query + "&chamber=2"] = {"brackets": {"B": [], "no_grade": []}}
    payloads.update(historical)
    reader_context, _ = context(payloads)
    editions = numbersusa.list_scorecards(reader_context)
    assert editions[1].scorecard_id == "numbersusa:118"
    assert editions[1].is_current is False
    result = numbersusa.acquire_scorecard(editions[1], reader_context)
    member = next(row for row in result.tables["scorecard_members"] if row["publisher_member_id"] == "2")
    assert (member["chamber_text"], member["district"]) == ("House", "02")
    assert result.tables["scorecards"][0]["congress_text"] == "118"
