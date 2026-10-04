"""Peace Action's native arrays, query cohorts and contradictory membership."""

import json
from collections import Counter
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import peace_action as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def encoded(value):
    return json.dumps(value).encode()


def fixture():
    loader = reader.BASE + "/wp-content/plugins/wp-congress/assets/js/wp-congress.min.js?ver=7.1.2"
    app = (
        "<title>Know the Score - Peace Action</title><h1>Peace Action’s Congressional Scorecard tracks records.</h1>"
        "<h1>Note: Only scored through summer 2024.</h1><script>var wpCongressApiSettings="
        + json.dumps({"root": reader.REST, "versionString": "wp/v2/", "key": "dummy-private-config", "nonce": "dummy"})
        + f';</script><script src="{loader}"></script>'
    ).encode()
    client = b'versionString+"legislators/" versionString+"votes/" /wp-json/wp-congress/v1/honor-roll/ nopaging:!0 d.when.apply(d,d(".vote-result").then(Math.floor(i/u*100));d.ajax({url:wpCongressApiSettings.root+wpCongressApiSettings.versionString+"votes/",'
    members = []
    for identity, name in [(1, "Native Member"), (2, "Native Duplicate Crosswalk")]:
        fields = dict.fromkeys(reader.MEMBER_FIELDS, "")
        fields.update(
            wpc_id="native-crosswalk",
            wpc_district="ocd-division/country:us/state:vt",
            wpc_state="VT",
            wpc_district_number="At-Large",
            wpc_party="I",
            wpc_in_office="on",
            wpc_score="NA" if identity == 2 else "94",
            wpc_voted_with_score="17",
            wpc_voted_against_score="1",
        )
        members.append(
            {
                "id": identity,
                "status": "publish",
                "type": "legislator",
                "title": {"rendered": name},
                "cmb2": {"wpc_legislator_details": fields},
                "link": reader.BASE + f"/legislators/{identity}/",
                "date": "2013-01-01",
                "modified": "2024-06-30",
            }
        )
    votes = []
    for identity, year in [(10, "2024"), (11, "2023"), (12, "2024")]:
        fields = dict.fromkeys(reader.VOTE_FIELDS, "")
        fields.update(
            wpc_year=year,
            wpc_date=year + "-06-01",
            wpc_chamber="house",
            wpc_position="opposed",
            wpc_why="<p>Literal source narrative.</p>",
            wpc_voted_with_us=["1", "3"],
            wpc_voted_against_us=["1", "2"],
            wpc_voted_other_us="",
            wpc_vote_uri="https://api.propublica.org/congress/v1/118/senate/sessions/2/votes/22.json",
        )
        votes.append(
            {
                "id": identity,
                "type": "vote",
                "status": "publish",
                "title": {"rendered": "Repeated bill, distinct action"},
                "cmb2": {"wpc_vote_details": fields},
                "link": reader.BASE + f"/votes/{identity}/",
            }
        )
    data = {
        reader.INDEX: app,
        loader: client,
        reader.MEMBERS: encoded(members),
        reader.IDS: encoded(["native-crosswalk", "native-crosswalk"]),
        reader.REST: encoded(
            {
                "routes": {
                    "/wp/v2/votes": {
                        "namespace": "wp/v2",
                        "endpoints": [
                            {
                                "methods": ["GET"],
                                "args": {"page": {"minimum": 1}, "per_page": {"minimum": 1, "maximum": 2}},
                            }
                        ],
                    },
                    "/wp/v2/legislators": {},
                    "/wp-congress/v1/legislator-ids": {"methods": ["GET"]},
                    "/wp-congress/v1/honor-roll": {"methods": ["GET"]},
                }
            }
        ),
        reader.votes_url(1): encoded(votes[:2]),
        reader.votes_url(2): encoded(votes[2:]),
    }
    for year in ["2023", "2024"]:
        data[reader.rating_url(year)] = encoded(
            [
                {
                    "id": 1,
                    "title": {"rendered": "Native Member"},
                    "link": members[0]["link"],
                    "photo": "",
                    "cmb2": {
                        "wpc_legislator_details": {
                            "wpc_score": 66,
                            "wpc_voted_with_score": 2,
                            "wpc_voted_against_score": 1,
                            "wpc_party": "I",
                            "wpc_state": "VT",
                            "wpc_district_number": "At-Large",
                        }
                    },
                }
            ]
        )
    return data, loader


def run(data, edition="2024-api-vote-record", *, mutate=None, status=None):
    counts = Counter()

    def fetch(url):
        counts[url] += 1
        return CapturedBodyResponse(
            url,
            url,
            status(url) if status else 200,
            "application/json" if "/wp-json/" in url else "text/html",
            "2026-10-04T00:00:00Z",
            mutate(url, counts[url], data[url]) if mutate else data[url],
        )

    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())})
    editions = reader.list_scorecards(context)
    return reader.acquire_scorecard(next(e for e in editions if e.edition_id == edition), context)


@pytest.fixture(autouse=True)
def bounded_page_size(monkeypatch):
    monkeypatch.setattr(reader, "PAGE_SIZE", 2)


def test_literal_fields_unknown_profiles_and_contradictory_groups_survive():
    data, _ = fixture()
    result = run(data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_member_ratings"]) == 3
    assert len(result.tables["scorecard_items"]) == 2
    assert len(result.tables["scorecard_member_item_results"]) == 8
    assert result.tables["scorecard_metric_items"] == []
    members = result.tables["scorecard_members"]
    assert len(members) == 3
    unknown = next(m for m in members if m["publisher_member_id"] == "3")
    assert unknown["member_name"] is None and unknown["state"] is None
    assert all(m["chamber_text"] is None for m in members)
    item = result.tables["scorecard_items"][0]
    assert item["chamber_text"] == "house"
    assert json.loads(item["references_json"])[0]["chamber_text"] == "senate"
    assert item["roll_number_text"] == "22" and item["publisher_position_text"] == "opposed"
    assert item["bill_citation_text"] is None
    occurrences = [
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == "wordpress:1" and r["item_id"] == item["item_id"]
    ]
    assert {r["result_text"] for r in occurrences} == {"wpc_voted_with_us", "wpc_voted_against_us"}
    assert all(r["metric_id"] is None and r["participation_id"] is None for r in occurrences)
    assert any('"wpc_voted_other_us":""' in m["methodology_text"] for m in result.tables["scorecard_methodologies"])
    assert "dummy-private-config" not in json.dumps(result.tables, default=str)


def test_unscoped_stored_scores_and_na_native_normalization():
    data, _ = fixture()
    tables = run(data, "api-stored-record").tables
    assert len(tables["scorecard_member_ratings"]) == 6
    assert len(tables["scorecard_items"]) == 3
    rating = next(
        r
        for r in tables["scorecard_member_ratings"]
        if r["publisher_member_key"] == "wordpress:2" and r["metric_id"] == "wpc_score"
    )
    assert rating["value_text"] == rating["value_status_text"] == "N/A"
    assert json.loads(rating["notes_text"])["native_fields"]["wpc_score"] == "NA"
    assert rating["value_number"] is None
    assert all(m["period_text"] is None for m in tables["scorecard_metrics"])
    assert len({m["publisher_member_key"] for m in tables["scorecard_members"]}) == 3


@pytest.mark.parametrize("route", [reader.MEMBERS, reader.IDS])
def test_missing_native_census_occurrence_refuses(route):
    data, _ = fixture()
    rows = json.loads(data[route])
    rows.pop()
    data[route] = encoded(rows)
    with pytest.raises(ScorecardSourceError, match="reconcile"):
        run(data)


def test_repeated_pagination_identity_refuses():
    data, _ = fixture()
    data[reader.votes_url(2)] = encoded([json.loads(data[reader.votes_url(1)])[0]])
    with pytest.raises(ScorecardSourceError, match="repeated"):
        run(data)


def test_empty_page_is_not_a_terminal_proof():
    data, _ = fixture()
    data[reader.votes_url(2)] = b"[]"
    with pytest.raises(ScorecardSourceError, match="empty success"):
        run(data)


@pytest.mark.parametrize("selected", ["members", "votes", "ratings"])
def test_native_fact_drift_refuses(selected):
    data, _ = fixture()
    route = {"members": reader.MEMBERS, "votes": reader.votes_url(1), "ratings": reader.rating_url("2024")}[selected]

    def mutate(url, occurrence, body):
        threshold = 3 if url == reader.votes_url(1) else 2
        if url == route and occurrence == threshold:
            rows = json.loads(body)
            if route == reader.MEMBERS:
                rows[0]["cmb2"]["wpc_legislator_details"]["wpc_score"] = "99"
            elif route == reader.votes_url(1):
                rows[0]["cmb2"]["wpc_vote_details"]["wpc_position"] = "favor"
            else:
                rows[0]["cmb2"]["wpc_legislator_details"]["wpc_score"] = 99
            return encoded(rows)
        return body

    with pytest.raises(ScorecardSourceError, match="changed during"):
        run(data, mutate=mutate)


@pytest.mark.parametrize(
    "malformation", ["unknown-group", "duplicate-group-id", "unexpected-fields", "false-year", "error-body"]
)
def test_changed_native_vote_shape_refuses(malformation):
    data, _ = fixture()
    rows = json.loads(data[reader.votes_url(1)])
    fields = rows[0]["cmb2"]["wpc_vote_details"]
    if malformation == "unknown-group":
        fields["wpc_voted_with_us"] = None
    elif malformation == "duplicate-group-id":
        fields["wpc_voted_with_us"] = ["1", "1"]
    elif malformation == "unexpected-fields":
        fields["new_weight"] = -1
    elif malformation == "false-year":
        fields["wpc_year"] = "lifetime"
    else:
        rows = {"error": "unavailable"}
    data[reader.votes_url(1)] = encoded(rows)
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_error_status_does_not_clear_a_scorecard():
    data, _ = fixture()
    with pytest.raises(ScorecardSourceError):
        run(data, status=lambda url: 404 if url == reader.MEMBERS else 200)


def test_client_layout_drift_and_duplicated_json_configuration_refuse():
    data, loader = fixture()
    data[loader] = data[loader].replace(b"Math.floor(i/u*100)", b"Math.round(i/u*100)")
    with pytest.raises(ScorecardSourceError, match="formula changed"):
        run(data)
    data, _ = fixture()
    data[reader.INDEX] = data[reader.INDEX].replace(b'"root":', b'"root":"ignored","root":')
    with pytest.raises(ScorecardSourceError, match="configuration changed"):
        run(data)


def test_native_route_maximum_bounds_complete_vote_walk():
    data, _ = fixture()
    schema = json.loads(data[reader.REST])
    schema["routes"]["/wp/v2/votes"]["endpoints"][0]["args"]["per_page"]["maximum"] = 1
    data[reader.REST] = encoded(schema)
    with pytest.raises(ScorecardSourceError, match="pagination bound changed"):
        run(data)


def test_explicit_zero_rating_and_query_identity_conflicts_survive():
    data, _ = fixture()
    cohort = json.loads(data[reader.rating_url("2024")])
    cohort[0]["title"]["rendered"] = "Different native query spelling"
    cohort[0]["cmb2"]["wpc_legislator_details"]["wpc_score"] = 0
    data[reader.rating_url("2024")] = encoded(cohort)
    tables = run(data).tables
    rating = next(r for r in tables["scorecard_member_ratings"] if r["metric_id"] == "wpc_score")
    assert rating["value_text"] == rating["value_number"] == "0"
    assert json.loads(rating["notes_text"])["native_title"]["rendered"] == "Different native query spelling"
    assert (
        next(r for r in tables["scorecard_members"] if r["publisher_member_id"] == "1")["member_name"]
        == "Native Member"
    )


def test_unknown_annual_query_identity_refuses():
    data, _ = fixture()
    cohort = json.loads(data[reader.rating_url("2024")])
    cohort[0]["id"] = 99
    data[reader.rating_url("2024")] = encoded(cohort)
    with pytest.raises(ScorecardSourceError, match="annual rating query identity"):
        run(data)


def test_empty_annual_cohort_cannot_clear_prior_reported_ratings():
    data, _ = fixture()
    data[reader.rating_url("2024")] = b"[]"
    with pytest.raises(ScorecardSourceError, match="empty reported annual cohort"):
        run(data)
