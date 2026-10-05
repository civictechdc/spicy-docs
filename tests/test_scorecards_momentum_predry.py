"""Synthetic Momentum occurrences, whole-snapshot refusals and tenant-safe anonymous capture."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256

import httpx
import pytest

from spicy_docs.sources.scorecards import bipac_momentum as bipac
from spicy_docs.sources.scorecards import ipaa_momentum as ipaa
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, SourceDocument
from spicy_docs.sources.scorecards.momentum_capture import MomentumCapture
from spicy_docs.transport.captured import CapturedBodyResponse
from spicy_docs.transport.credentials import CredentialRefusedError


def original():
    bill = {field: "" for field in ipaa.BILL_TEXT}
    bill.update({field: None for field in ipaa.BILL_NULLABLE})
    bill.update({field: 0 for field in ipaa.BILL_INTS})
    bill.update(
        id=10,
        BillID=100,
        site_id=1144,
        StateCode="US",
        StateBillID="HR100",
        Session="119th Congress",
        BillName="Synthetic bill",
        mbr_weight="-2.50",
    )
    vote = {field: "" for field in ipaa.VOTE_TEXT}
    vote.update({field: 0 for field in ipaa.VOTE_INTS})
    vote.update(
        id=20,
        VoteID=200,
        bill_id=10,
        Chamber="FH",
        Motion="Synthetic motion",
        mbr_position="Nay",
        mbr_weight="101.25",
        disabled="1",
        OtherVotes=None,
        mvr_summary="",
        AbsentVotes="0",
        AbstainVotes="0",
    )
    member = {
        "LegislatorID": 30,
        "KnowWhoPersonID": 300,
        "Name": "A Example",
        "Party": "",
        "District": "",
        "Vote": "Other",
        "vote_id": 20,
    }
    vote["legislators"] = [member, dict(member, Name="B Example", Vote="NA"), deepcopy(member)]
    bill["vote_records"] = [vote]
    return [bill]


def response(url, body, status=200, **kwargs):
    return CapturedBodyResponse(url, url, status, "application/json", "2026-10-05T13:00:00Z", body, **kwargs)


def context(monkeypatch, rows=None, *, mutation=None, status=200):
    rows = original() if rows is None else rows
    bodies = {url: url.encode() for url in ipaa.PINS}
    bodies[ipaa.CATALOG] = json.dumps(rows).encode()
    monkeypatch.setattr(ipaa, "PINS", {url: sha256(body).hexdigest() for url, body in bodies.items()})
    monkeypatch.setattr(ipaa, "SCOPES", {("119th Congress", "FH"): {20: 3}})
    monkeypatch.setattr(ipaa, "EDITIONS", (ipaa.EDITIONS[0],))
    captures, calls = [], []

    def fetch(url):
        calls.append(url)
        r = response(url, bodies[url], status)
        return mutation(r, calls.count(url)) if mutation else r

    def capture(r, *, stage):
        captures.append((r, stage))
        return {"capture_id": "capture-" + str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def test_literal_occurrences_and_all_native_fields_survive_without_scores(monkeypatch):
    ctx, captures = context(monkeypatch)
    assert ipaa.list_scorecards(ctx) == ipaa.EDITIONS
    tables = ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx).tables
    assert len(tables["scorecard_members"]) == 3
    assert len({m["publisher_member_key"] for m in tables["scorecard_members"]}) == 3
    assert [m["member_name"] for m in tables["scorecard_members"]] == ["A Example", "B Example", "A Example"]
    assert all(m["state"] is None and m["district"] == "" and m["party"] == "" for m in tables["scorecard_members"])
    assert [json.loads(m["notes_text"]) for m in tables["scorecard_members"]] == original()[0]["vote_records"][0][
        "legislators"
    ]
    methods = [json.loads(m["methodology_text"]) for m in tables["scorecard_methodologies"]]
    assert methods[0] == {k: v for k, v in original()[0].items() if k != "vote_records"}
    assert methods[1] == {k: v for k, v in original()[0]["vote_records"][0].items() if k != "legislators"}
    assert methods[0]["mbr_weight"] == "-2.50" and methods[1]["mbr_weight"] == "101.25"
    assert [r["action_text"] for r in tables["scorecard_member_item_results"]] == ["Other", "NA", "Other"]
    assert all(not tables[name] for name in ("scorecard_metrics", "scorecard_member_ratings", "scorecard_metric_items"))
    assert tables["scorecard_items"][0]["roll_number_text"] is None
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["evidence_policy"] == "hash_only"
    assert json.loads(snapshot["source_declared_counts_json"])["native_vote_tallies"]["20"]["OtherVotes"] is None
    assert len(captures) == 6


def test_source_reordering_keeps_occurrence_keys(monkeypatch):
    ctx, _ = context(monkeypatch)
    first = ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx).tables["scorecard_members"]
    rows = original()
    members = rows[0]["vote_records"][0]["legislators"]
    rows[0]["vote_records"][0]["legislators"] = [members[1], members[2], members[0]]
    ctx, _ = context(monkeypatch, rows)
    second = ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx).tables["scorecard_members"]
    assert sorted((m["publisher_member_key"], m["notes_text"]) for m in first) == sorted(
        (m["publisher_member_key"], m["notes_text"]) for m in second
    )


def test_zero_native_knowwho_id_stays_literal(monkeypatch):
    rows = original()
    rows[0]["vote_records"][0]["legislators"][0]["KnowWhoPersonID"] = 0
    ctx, _ = context(monkeypatch, rows)
    member = ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx).tables["scorecard_members"][0]
    assert json.loads(member["notes_text"])["KnowWhoPersonID"] == 0
    assert json.loads(member["identifiers_json"])[1] == {"scheme": "KnowWhoPersonID", "value": "0"}


@pytest.mark.parametrize(
    "problem",
    [
        "empty",
        "unknown-field",
        "tenant",
        "state",
        "bill-link",
        "member-link",
        "missing-vote",
        "short-members",
        "duplicate-vote",
        "missing-field",
        "type",
        "bool-id",
        "wrapper",
    ],
)
def test_schema_identity_and_complete_membership_refusals(monkeypatch, problem):
    rows = original()
    bill, vote = rows[0], rows[0]["vote_records"][0]
    if problem == "empty":
        rows = []
    elif problem == "unknown-field":
        vote["new"] = "unqualified"
    elif problem == "tenant":
        bill["site_id"] = 2221
    elif problem == "state":
        bill["StateCode"] = "CA"
    elif problem == "bill-link":
        vote["bill_id"] = 11
    elif problem == "member-link":
        vote["legislators"][0]["vote_id"] = 21
    elif problem == "missing-vote":
        bill["vote_records"] = []
    elif problem == "short-members":
        vote["legislators"].pop()
    elif problem == "duplicate-vote":
        bill["vote_records"].append(deepcopy(vote))
    elif problem == "missing-field":
        del vote["mvr_summary"]
    elif problem == "type":
        bill["mbr_weight"] = {"unsupported": "-2.5"}
    elif problem == "bool-id":
        vote["legislators"][0]["LegislatorID"] = True
    elif problem == "wrapper":
        rows = {"data": rows}
    ctx, _ = context(monkeypatch, rows)
    with pytest.raises(ScorecardSourceError):
        ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx)


@pytest.mark.parametrize("problem", ["truncated", "changed-pin", "reread", "redirect", "html", "http"])
def test_byte_request_and_reread_refusals(monkeypatch, problem):
    def mutation(r, count):
        if r.requested_url != ipaa.CATALOG:
            return r
        if problem == "truncated":
            return replace(r, body=r.body[:-1])
        if problem == "changed-pin" or problem == "reread" and count == 2:
            return replace(r, body=r.body + b" ")
        if problem == "redirect":
            return replace(r, resolved_url="https://admin.mplatform.io/auth/login")
        if problem == "html":
            return replace(r, content_type="text/html")
        if problem == "http":
            return replace(r, status_code=404)
        return r

    ctx, _ = context(monkeypatch, mutation=mutation)
    with pytest.raises(ScorecardSourceError):
        ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx)


@pytest.mark.parametrize("body", [b'[{"id":1,"id":2}]', b"[NaN]", b"[] trailing", b"<html>challenge</html>"])
def test_non_json_and_ambiguous_json_refuse(body):
    with pytest.raises(ScorecardSourceError):
        ipaa.parse_catalog(SourceDocument("c", response(ipaa.CATALOG, body)))


def test_unoffered_editions_and_capture_budgets_refuse(monkeypatch):
    ctx, _ = context(monkeypatch)
    with pytest.raises(ScorecardSourceError):
        ipaa.acquire_scorecard(replace(ipaa.EDITIONS[0], congress="112th Congress"), ctx)
    ctx.max_requests = 2
    with pytest.raises(ScorecardSourceError):
        ipaa.acquire_scorecard(ipaa.EDITIONS[0], ctx)


@pytest.mark.parametrize(
    "body,error",
    [
        (b"[]", bipac.BIPACOriginalUnrecovered),
        (b"{}", ScorecardSourceError),
        (b"[{}]", ScorecardSourceError),
        (b"<html>login</html>", ScorecardSourceError),
    ],
)
def test_bipac_never_succeeds_empty(body, error):
    captures = []

    def capture(r, **_):
        captures.append(r)
        return {"capture_id": str(len(captures))}

    ctx = ScorecardContext(lambda url: response(url, body), capture)
    with pytest.raises(error):
        bipac.list_scorecards(ctx)
    assert len(captures) == 1
    with pytest.raises(ScorecardSourceError):
        bipac.acquire_scorecard(None, ctx)


@pytest.mark.parametrize(
    "publisher,tenant,origin",
    [("ipaa", "ipaa1", "https://ipaagrassroots.org"), ("bipac", "bipac", "https://bipac.org")],
)
def test_anonymous_capture_separates_tenants_and_never_retains_token(publisher, tenant, origin):
    events, requests = [], []
    token = "synthetic-credential"

    def handler(request):
        requests.append(request)
        if request.method == "POST":
            assert str(request.url) == origin + "/api/auth/token"
            assert json.loads(request.content) == {"site": tenant}
            return httpx.Response(
                200,
                stream=httpx.ByteStream(json.dumps({"access_token": token}).encode()),
                headers={"Content-Type": "application/json"},
            )
        assert request.headers["Authorization"] == "Bearer " + token
        return httpx.Response(200, stream=httpx.ByteStream(b"[]"), headers={"Content-Type": "application/json"})

    with MomentumCapture(publisher, auth_event=events.append, transport=httpx.MockTransport(handler)) as fetch:
        fetch._http.min_request_interval_seconds = 0
        url = "https://admin.mplatform.io/api/v1/" + tenant + "/vr/bills?withDetail=true"
        assert fetch(url).body == b"[]"
        assert fetch(url).body == b"[]"
        with pytest.raises(ScorecardSourceError):
            fetch("https://admin.mplatform.io/api/v1/other/vr/bills?withDetail=true")
    assert len(requests) == 3 and len(events) == 1
    assert token not in json.dumps(events)


@pytest.mark.parametrize("failure", ["echo", "exception", "401", "auth-shape", "redirect"])
def test_credentials_never_escape_failure(failure):
    token = "synthetic-secret-value"

    def handler(request):
        if request.method == "POST":
            return httpx.Response(
                200,
                stream=httpx.ByteStream(
                    json.dumps({} if failure == "auth-shape" else {"access_token": token}).encode()
                ),
                headers={"Content-Type": "application/json"},
            )
        if failure == "exception":
            raise ValueError(token)
        if failure == "401":
            return httpx.Response(401, content=token.encode())
        if failure == "redirect":
            return httpx.Response(302, stream=httpx.ByteStream(b""), headers={"location": "https://example.org/"})
        return httpx.Response(200, stream=httpx.ByteStream(token.encode()))

    with MomentumCapture("bipac", auth_event=lambda _: None, transport=httpx.MockTransport(handler)) as fetch:
        fetch._http.min_request_interval_seconds = 0
        with pytest.raises((ScorecardSourceError, CredentialRefusedError)) as error:
            fetch(bipac.CATALOG)
        assert token not in str(error.value) and error.value.__suppress_context__
