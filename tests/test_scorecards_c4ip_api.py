"""Complete declared C4IP API scopes, source literals and refusal behavior."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import c4ip_api
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def sources():
    member = {
        "bioguideId": "A000001",
        "member_name": "Example, Anne",
        "state": "CA",
        "party": "Democrat",
        "chamber": "House",
        "in_congress": True,
        "score": "A-",
    }
    bill = {
        "id": 8,
        "identifier": "HR42-118",
        "title": "Example Bill",
        "congress_number": 118,
        "bill_type": "HR",
        "bill_number": 42,
        "introduced": "2023-02-01",
        "impact_on_score": "Greatly Increase",
        "notes": "Publisher rationale.",
    }
    detail = {
        **member,
        "district": "09",
        "current_score": "A-",
        "prior_score": "N/A",
        "current_score_year": 2025,
        "previous_score_year": 2024,
        "sponsored_bills": [],
        "cosponsored_bills": [bill],
    }
    return {
        c4ip_api.INDEX: b"<main>2026 Interactive Scorecard</main><script>const configFileUrl='https://scorecard.c4ip.org/config.txt';const rootUrl='https://scorecard.c4ip.org/';</script>",
        c4ip_api.APP_CONFIG: b"assets/index-Synthetic.js\nassets/index-Synthetic.css\n",
        c4ip_api.APP
        + "assets/index-Synthetic.js": b'https://cscp.c4ip.org;token=`synthetic-public-app-token`;headers:{"X-API-Key":token}',
        c4ip_api.API + "/public/members/browse?skip=0&limit=100": {
            "members": [member],
            "total": 1,
            "skip": 0,
            "limit": 100,
        },
        c4ip_api.API + "/public/bills?skip=0&limit=100": {"bills": [bill], "total": 1, "latest_congress_number": 119},
        c4ip_api.API + "/public/members/A000001/complete": detail,
    }


def context(payloads, mutate_recheck=False, requests=None):
    visits = {}

    def fetch(url):
        visits[url] = visits.get(url, 0) + 1
        value = deepcopy(payloads[url])
        if mutate_recheck and visits[url] == 2 and isinstance(value, dict) and "members" in value:
            value["members"][0]["score"] = "B"
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        return CapturedBodyResponse(url, url, 200, "application/json", "2026-10-04T00:00:00Z", body)

    def request(url, *, method, content, request_headers):
        assert url.startswith(c4ip_api.API + "/") and method == "GET" and content is None
        assert request_headers == {
            "X-API-Key": "synthetic-public-app-token",
            "Origin": "https://c4ip.org",
            "Referer": "https://c4ip.org/",
        }
        if requests is not None:
            requests.append(url)
        return fetch(url)

    return ScorecardContext(fetch, lambda response, **kwargs: {"capture_id": str(uuid4())}, fetch_request=request)


def test_complete_grade_and_bill_relationship_scope():
    result = c4ip_api.acquire_scorecard(c4ip_api.EDITION, context(sources()))
    validate_scorecard_bundle(result.tables)
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"A-", "N/A"}
    assert {r["period_text"] for r in result.tables["scorecard_metrics"]} == {"2025", "2024"}
    assert json.loads(result.tables["scorecard_members"][0]["identifiers_json"]) == [
        {"scheme": "bioguide", "value": "A000001"}
    ]
    item = result.tables["scorecard_items"][0]
    assert item["item_kind_text"] == "bill" and item["congress_text"] == "118"
    assert item["roll_number_text"] is None
    action = result.tables["scorecard_member_item_results"][0]
    assert action["result_text"] == "cosponsored_bills"
    assert action["metric_id"] is None and action["contribution_number"] is None
    assert not result.tables["scorecard_metric_items"]


@pytest.mark.parametrize(
    "mutation",
    [
        "short_catalog",
        "wrong_offset",
        "wrong_detail_identity",
        "changed_current_grade",
        "unlisted_bill",
        "changed_bill",
        "repeated_action",
        "bad_grade",
        "edition_drift",
        "bootstrap_drift",
        "external_script",
        "missing_grade_field",
    ],
)
def test_refuses_incomplete_or_inconsistent_source(mutation):
    payloads = sources()
    members = payloads[c4ip_api.API + "/public/members/browse?skip=0&limit=100"]
    detail = payloads[c4ip_api.API + "/public/members/A000001/complete"]
    if mutation == "short_catalog":
        members["total"] = 2
    elif mutation == "wrong_offset":
        members["skip"] = 1
    elif mutation == "wrong_detail_identity":
        detail["state"] = "AZ"
    elif mutation == "changed_current_grade":
        detail["current_score"] = "B"
    elif mutation == "unlisted_bill":
        detail["cosponsored_bills"][0] = {**detail["cosponsored_bills"][0], "id": 9}
    elif mutation == "changed_bill":
        detail["cosponsored_bills"][0] = {**detail["cosponsored_bills"][0], "congress_number": 119}
    elif mutation == "repeated_action":
        detail["cosponsored_bills"] *= 2
    elif mutation == "bad_grade":
        detail["prior_score"] = 0
    elif mutation == "edition_drift":
        payloads[c4ip_api.INDEX] = b"<main>2027 Interactive Scorecard</main>"
    elif mutation == "bootstrap_drift":
        payloads[c4ip_api.INDEX] = b"<main>2026 Interactive Scorecard</main>"
    elif mutation == "external_script":
        payloads[c4ip_api.APP_CONFIG] = b"https://unrelated.invalid/client.js\nassets/index-Synthetic.css\n"
    elif mutation == "missing_grade_field":
        detail.pop("prior_score")
    with pytest.raises(ScorecardSourceError):
        c4ip_api.acquire_scorecard(c4ip_api.EDITION, context(payloads))


def test_refuses_changed_repeated_catalog():
    with pytest.raises(ScorecardSourceError, match="catalog changed"):
        c4ip_api.acquire_scorecard(c4ip_api.EDITION, context(sources(), mutate_recheck=True))


def test_public_application_header_is_read_without_credentials_in_urls():
    headers = c4ip_api.public_app_headers(
        b'https://cscp.c4ip.org;token=`synthetic-public-app-token`;headers:{"X-API-Key":token}'
    )
    assert headers["X-API-Key"] == "synthetic-public-app-token"
    assert headers["Origin"] == "https://c4ip.org"
    with pytest.raises(ScorecardSourceError, match="configuration changed"):
        c4ip_api.public_app_headers(b'headers:{"X-API-Key":missing}')


def test_normal_app_headers_only_reach_original_api_host():
    requests = []
    result = c4ip_api.acquire_scorecard(c4ip_api.EDITION, context(sources(), requests=requests))
    assert len(requests) == 5
    public = json.dumps(result.tables)
    assert "synthetic-public-app-token" not in public
    roles = json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])
    assert {"app-config", "app-client-script"}.issubset({group for row in roles for group in row["field_groups"]})


def test_api_headers_need_explicit_injected_request_transport():
    ctx = context(sources())
    ctx.fetch_request = None
    with pytest.raises(ScorecardSourceError, match="transport failed"):
        c4ip_api.acquire_scorecard(c4ip_api.EDITION, ctx)
