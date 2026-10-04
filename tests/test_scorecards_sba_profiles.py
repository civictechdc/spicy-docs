"""Complete SBA profile queries, term periods, exclusions and literal ledgers."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qs, urlencode

import pytest

from spicy_docs.sources.scorecards import sba_profiles as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, key
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/sba_profiles"


def acquire(
    monkeypatch,
    *,
    mutation=None,
    repeat_mutation=None,
    page_mutation=None,
    catalog_repeat=None,
    asset_changed=False,
    status=200,
    budget=100,
    preceding_reads=0,
):
    members = json.loads((FIXTURE / "members.json").read_text())
    pages = {m["url"]: (FIXTURE / (m["slug"] + ".html")).read_bytes() for m in members}
    payloads = {m["member_id"]: json.loads((FIXTURE / (m["slug"] + ".json")).read_text()) for m in members}
    if mutation:
        mutation(payloads)
    if page_mutation:
        page_mutation(pages)
    catalog = (FIXTURE / "catalog.html").read_bytes()
    asset = (FIXTURE / "catalog-client.js").read_bytes()
    monkeypatch.setattr(reader.catalog, "JAVASCRIPT_SHA256", sha256(asset).hexdigest())
    assets = {reader.catalog.JAVASCRIPT: asset}
    definitions = {}
    for chamber, value in reader.ASSETS.items():
        body = (FIXTURE / (chamber + "-client.js")).read_bytes()
        definitions[chamber] = (value[0], sha256(body).hexdigest(), *value[2:])
        assets[value[0]] = body
    monkeypatch.setattr(reader, "ASSETS", definitions)
    if asset_changed:
        assets[definitions["senate"][0]] += b"changed"
    catalog_reads = 0
    query_reads = {}
    captures = []

    class Fetch:
        def __call__(self, url):
            nonlocal catalog_reads
            if url == reader.catalog.INDEX:
                catalog_reads += 1
                body = catalog_repeat(catalog) if catalog_reads > 1 and catalog_repeat else catalog
            else:
                body = assets.get(url, pages.get(url))
            assert body is not None
            return CapturedBodyResponse(
                url, url.rstrip("/") if url in pages else url, status, "text/html", "2026-10-04T00:00:00Z", body
            )

        def request(self, url, *, method, content, request_headers):
            assert url == reader.API and method == "POST" and request_headers == reader.HEADERS
            fields = parse_qs(content.decode())
            native_id = fields.get("senator_id", fields.get("representative_id"))[0]
            member = next(m for m in members if m["member_id"] == native_id)
            _, _, _, _, action, field = reader.ASSETS[member["chamber"]]
            assert content == urlencode({"action": action, "nonce": "public123", field: native_id}).encode()
            query_reads[native_id] = query_reads.get(native_id, 0) + 1
            payload = deepcopy(payloads[native_id])
            if query_reads[native_id] > 1 and repeat_mutation:
                repeat_mutation(payload)
            return CapturedBodyResponse(
                url,
                url,
                status,
                "application/json",
                "2026-10-04T00:00:00Z",
                json.dumps(payload).encode(),
                method=method,
                request_body=content,
            )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "sba-profile-test-" + str(len(captures))}

    context = ScorecardContext(Fetch(), capture, max_requests=budget)
    for _ in range(preceding_reads):
        context.read(reader.catalog.INDEX, stage="preceding-scope", hosts=reader.catalog.HOSTS)
    result = reader.acquire_scorecard(reader.edition(), context)
    return result.tables, captures


def test_acquisition_count_excludes_prior_scopes_in_shared_context(monkeypatch):
    tables, captures = acquire(monkeypatch, preceding_reads=3)
    declared = json.loads(tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert len(captures) == 20
    assert declared["acquisition_request_count"] == 17


def test_complete_current_former_term_metrics_and_literal_json_results(monkeypatch):
    tables, captures = acquire(monkeypatch)
    assert len(captures) == 17
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_member_ratings"]) == 6
    assert len(tables["scorecard_metrics"]) == 4
    assert len(tables["scorecard_items"]) == 7
    assert len(tables["scorecard_member_item_results"]) == 9
    assert tables["scorecards"][0]["congress_text"] is None
    metrics = {m["metric_id"]: m for m in tables["scorecard_metrics"]}
    shared = "000000000000000000000101"
    assert metrics[key("senate", shared)]["period_text"] == metrics[key("house", shared)]["period_text"] == "2019-2020"
    current = metrics[key("senate", "000000000000000000000100")]
    assert current["period_text"] == "2025-2031"
    assert [p["congress_text"] for p in json.loads(current["periods_json"]) if "congress_text" in p] == [
        "119",
        "120",
        "121",
    ]
    grades = [r["value_text"] for r in tables["scorecard_member_ratings"]]
    assert grades == ["F", "", "N/A", "A+", "B", "-"]
    assert all(r["value_number"] is None for r in tables["scorecard_member_ratings"])
    assert json.loads(tables["scorecard_member_ratings"][2]["notes_text"])["literal_source_value"] == "NA"
    assert all(m["identifiers_json"] == "[]" for m in tables["scorecard_members"])
    assert all(m["publisher_member_id"] for m in tables["scorecard_members"])
    assert json.loads(tables["scorecard_members"][0]["notes_text"])["literal_native_member"]["senatorId"] == "400013"
    assert all(
        r["counts_toward_metric"] is None and r["contribution_number"] is None
        for r in tables["scorecard_member_item_results"]
    )
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None for r in tables["scorecard_metric_items"]
    )
    assert {r["participation_id"] for r in tables["scorecard_member_item_results"]} == {
        "votesScore",
        "pastVotesScore",
        "activitiesScore",
    }
    assert [r["result_text"] for r in tables["scorecard_member_item_results"]].count("") == 2
    methods = [json.loads(m["methodology_text"]) for m in tables["scorecard_methodologies"]]
    summaries = [m for m in methods if "summary" in m]
    assert len(summaries) == 6 and all("Member-specific summary" in m["summary"] for m in summaries)
    assert any("Full source detail" in m.get("literal_item", {}).get("longDesc", "") for m in methods)


def test_source_vote_collection_can_reference_a_discharge_petition(monkeypatch):
    tables, _ = acquire(monkeypatch)
    petition = next(i for i in tables["scorecard_items"] if "discharge petition" in i["title"])
    assert petition["item_kind_text"] == "vote"
    assert petition["roll_number_text"] is None and petition["congress_text"] is None
    assert json.loads(petition["references_json"])[-1]["citation_text"].endswith("DischargePetition/2025111210")
    house_vote = next(i for i in tables["scorecard_items"] if i["title"] == "H.R.1 final passage")
    assert house_vote["roll_number_text"] == "027" and house_vote["congress_text"] is None
    first, second = [i for i in tables["scorecard_items"] if i["bill_citation_text"] == "S.6"]
    assert first["item_id"] != second["item_id"]
    assert [first["roll_number_text"], second["roll_number_text"]] == ["00011", "00012"]
    assert first["amendment_citation_text"] == "Amendment #971"


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["000000000000000000000001"].__setitem__("success", False),
        lambda p: p["000000000000000000000001"]["data"]["senator"].__setitem__("_id", "000000000000000000000099"),
        lambda p: p["000000000000000000000001"]["data"]["senator"].__setitem__("state", "Maine"),
        lambda p: p["000000000000000000000001"]["data"]["currentTerm"].pop("activitiesScore"),
        lambda p: p["000000000000000000000001"]["data"]["currentTerm"]["votesScore"][0].__setitem__("voteId", None),
        lambda p: p["000000000000000000000001"]["data"]["currentTerm"]["votesScore"][0].__setitem__("score", "unknown"),
        lambda p: p["000000000000000000000001"]["data"]["currentTerm"]["votesScore"].append(
            deepcopy(p["000000000000000000000001"]["data"]["currentTerm"]["votesScore"][0])
        ),
        lambda p: p["000000000000000000000002"]["data"]["pastTerms"][0]["votesScore"][0]["voteId"].__setitem__(
            "title", "Conflicting same-ID title"
        ),
        lambda p: p["000000000000000000000002"]["data"]["pastTerms"][0]["termId"].__setitem__(
            "name", "Conflicting same-ID period"
        ),
        lambda p: p["000000000000000000000002"]["data"]["pastTerms"].clear(),
    ],
)
def test_failed_incomplete_ambiguous_or_changed_source_refuses(monkeypatch, change):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, mutation=change)


def test_full_source_stable_reread_and_budget_are_required(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(monkeypatch, repeat_mutation=lambda p: p["data"].__setitem__("hasHistoricalData", True))
    with pytest.raises(ScorecardSourceError, match="catalog changed"):
        acquire(monkeypatch, catalog_repeat=lambda b: b.replace(b">Former<", b">Current<"))
    with pytest.raises(ScorecardSourceError, match="budget"):
        acquire(monkeypatch, budget=16)
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, status=404)
    with pytest.raises(ScorecardSourceError, match="renderer"):
        acquire(monkeypatch, asset_changed=True)


def test_public_query_endpoint_cannot_be_redirected_by_page_configuration(monkeypatch):
    def changed(pages):
        url = next(iter(pages))
        pages[url] = pages[url].replace(reader.API.encode(), b"https://example.com/query")

    with pytest.raises(ScorecardSourceError, match="endpoint"):
        acquire(monkeypatch, page_mutation=changed)


def test_native_null_descriptions_and_null_grade_are_preserved(monkeypatch):
    def changed(payloads):
        first = payloads["000000000000000000000001"]["data"]["currentTerm"]
        first["rating"] = None
        item = first["activitiesScore"][0]["activityId"]
        item["shortDesc"] = item["longDesc"] = None

    tables, _ = acquire(monkeypatch, mutation=changed)
    rating = tables["scorecard_member_ratings"][0]
    assert rating["value_text"] is None and json.loads(rating["notes_text"])["literal_source_value"] is None
    assert any(
        json.loads(m["methodology_text"]).get("literal_item", {}).get("title") == "Cosign letter on H.R.1"
        and json.loads(m["methodology_text"])["literal_item"]["shortDesc"] is None
        for m in tables["scorecard_methodologies"]
    )


@pytest.mark.parametrize("field", ["rating", "score", "sbaPosition"])
def test_wrong_native_types_refuse_as_source_errors(monkeypatch, field):
    def changed(payloads):
        first = payloads["000000000000000000000001"]["data"]["currentTerm"]
        if field == "rating":
            first[field] = []
        elif field == "score":
            first["votesScore"][0][field] = []
        else:
            first["votesScore"][0]["voteId"][field] = []

    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, mutation=changed)


def test_source_unrated_notice_remains_distinct_from_available_json_activity(monkeypatch):
    def page(pages):
        url = next(iter(pages))
        html = pages[url].decode()
        for snippet in [
            '<strong id="termRating"></strong>',
            '<div id="termSummary"></div>',
            '<table id="votesTable"></table>',
            '<table id="pastVotesTable"></table>',
            '<table id="activitiesTable"></table>',
        ]:
            html = html.replace(snippet, "")
        pages[url] = html.replace(
            "</section>",
            '<div class="senator-info-row newMember"></div><div class="senator-details"><p>'
            + reader.UNRATED_NOTICE
            + "</p></div></section>",
        ).encode()

    def data(payloads):
        first = payloads["000000000000000000000001"]["data"]
        first["senator"]["isNewRecord"] = True
        first["currentTerm"]["rating"] = "N/A"

    tables, _ = acquire(monkeypatch, mutation=data, page_mutation=page)
    member = tables["scorecard_members"][0]
    assert member["eligibility_text"] == reader.UNRATED_NOTICE
    assert any(
        m["methodology_text"] == reader.UNRATED_NOTICE and m["source_url"].endswith("/ann-example")
        for m in tables["scorecard_methodologies"]
    )
    assert any(
        r["publisher_member_key"] == member["publisher_member_key"] for r in tables["scorecard_member_item_results"]
    )
