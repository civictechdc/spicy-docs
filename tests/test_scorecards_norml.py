"""Synthetic current-guide fixtures verify source boundaries and refusal semantics."""

import json
from dataclasses import replace

import pytest

from spicy_docs.sources.scorecards import norml
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def page(body):
    return ("<html><body>" + body + "</body></html>").encode()


def index(names=None):
    names = names or [("CA", "California"), ("DC", "District of Columbia")]
    return page(
        '<ul class="state-list">'
        + "".join('<li><a href="states/' + state + '">' + name + "</a></li>" for state, name in names)
        + "</ul>"
    )


def method():
    return page(
        '<div id="main"><div class="padded-container">For Federal Incumbents, they are graded as:<ul>'
        + "".join(
            "<li>"
            + ("An" if grade in "AF" else "A")
            + " '"
            + grade
            + "' letter grade indicates a literal publisher criterion.</li>"
            for grade in "ABCDF"
        )
        + "</ul></div></div>"
    )


def candidate(identifier, name, score, party="D"):
    return (
        '<div class="candidate"><div class="candidate-name"><a href="/politicians/'
        + identifier
        + '">'
        + name
        + "</a><span>("
        + party
        + ')</span></div><span class="candidate-score">'
        + score
        + '</span><span class="tags"><span class="tag">MEDICAL USE</span></span><div class="candidate-text">Literal guide comment.</div></div>'
    )


def race(office, candidates):
    return '<div class="race-container"><div class="race-title">' + office + "</div>" + candidates + "</div>"


def guide(name, members):
    return page(
        '<div id="main-container"><div class="huge-title-inner">'
        + name
        + ' Guide</div></div><div id="bg-container">'
        + race("U.S. House District 1", candidate("99", "Election Candidate", "F"))
        + '<div id="elected">Your Elected Officials</div>'
        + "".join(race(office, candidate(identifier, name, grade)) for identifier, name, grade, office in members)
        + race("State Senate District 1", candidate("88", "State Official", "A"))
        + "</div>"
    )


def section(label, content):
    return '<div class="section"><div class="section-title">' + label + "</div>" + content + "</div>"


def vote(title, result, href=None):
    title = '<a href="' + href + '">' + title + "</a>" if href else title
    return (
        '<div class="vote-row"><div class="vote-name">'
        + title
        + '</div><div class="vote-result">'
        + result
        + "</div></div>"
    )


def profile(name, state, grade, office, *, extra="", votes=True):
    body = (
        '<div id="main"><div id="info-container"><span id="politician-name"><span class="candidate-score">'
        + grade
        + "</span><span>"
        + name
        + " (D - "
        + state
        + ')</span></span><div id="blurb">Literal profile summary.</div><p class="extra-info">Holds office <b>'
        + office
        + "</b></p></div>"
    )
    body += section("Comments", "<p>Literal source quotation.</p>")
    body += section(
        "Co-sponsored Legislation",
        '<p><a href="https://www.congress.gov/bill/118th-congress/house-bill/12/cosponsors">H.R.12</a> and <a href="https://www.congress.gov/bill/117th-congress/senate-bill/34/cosponsors">S.34</a></p>',
    )
    body += section("Position on Medical Marijuana", "<p>Literal policy statement.</p>")
    if votes:
        body += section(
            "Votes",
            '<div class="vote-section">'
            + vote("2019: H.R.12", "Yes")
            + vote("Repeated Amendment", "No")
            + vote("Repeated Amendment", "No")
            + "</div>",
        )
        body += section(
            "Vote Smart Key Votes",
            '<div class="vote-section">'
            + vote("HR 12: Literal Bill", "YES", "https://votesmart.org/bill/41")
            + "</div>",
        )
    body += (
        extra + section("Contact " + name, "<p>Contact excluded.</p>") + section("Address", "<p>Address excluded.</p>")
    )
    return page(body + "</div>")


def bodies():
    ca = [("1", "Example Representative", "A+", "U.S. House District 1"), ("2", "Example Senator", "B-", "U.S. Senate")]
    dc = [("3", "Example Delegate", "?", "U.S. House District Delegate")]
    data = {
        norml.INDEX: index(),
        norml.ABOUT: method(),
        norml.INDEX + "states/CA": guide("California", ca),
        norml.INDEX + "states/DC": guide("District of Columbia", dc),
    }
    for state, members in [("CA", ca), ("DC", dc)]:
        for identifier, name, grade, office in members:
            data[norml.INDEX + "politicians/" + identifier] = profile(name, state, grade, office)
    return data


def context(data=None, *, status=200, reread=None):
    data = bodies() if data is None else data
    visits = {}
    captures = []

    def fetch(url):
        visits[url] = visits.get(url, 0) + 1
        body = (reread or {}).get(url, data[url]) if visits[url] > 1 else data[url]
        return CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", body)

    def retain(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "capture-" + str(len(captures))}

    return ScorecardContext(fetch, retain), captures


def test_complete_source_keeps_literal_grades_compound_supporting_actions_and_relative_period():
    ctx, captures = context()
    result = norml.acquire_scorecard(norml.EDITION, ctx)
    tables = result.tables
    assert len(captures) == 14
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_items"]) == len(tables["scorecard_member_item_results"]) == 15
    assert [row["value_text"] for row in tables["scorecard_member_ratings"]] == ["A+", "B-", "?"]
    assert all(row["value_number"] is None for row in tables["scorecard_member_ratings"])
    assert {row["publisher_member_id"] for row in tables["scorecard_members"]} == {"1", "2", "3"}
    assert all(row["identifiers_json"] is None for row in tables["scorecard_members"])
    assert all(row["congress_text"] is None and row["roll_number_text"] is None for row in tables["scorecard_items"])
    assert all(row["publisher_item_id"] is None for row in tables["scorecard_items"])
    assert tables["scorecard_metric_items"] == []
    assert all(
        row["metric_id"] is None and row["participation_id"] is None for row in tables["scorecard_member_item_results"]
    )
    assert {row["result_text"] for row in tables["scorecard_member_item_results"]} == {
        "Yes",
        "YES",
        "No",
        "Co-sponsored Legislation",
    }
    assert len({row["item_id"] for row in tables["scorecard_items"] if row["title"] == "Repeated Amendment"}) == 6
    sponsor = next(row for row in tables["scorecard_items"] if row["title"] == "Co-sponsored Legislation")
    refs = json.loads(sponsor["references_json"])
    assert {r.get("congress_text") for r in refs if r["citation_text"].startswith("https://www.congress.gov")} == {
        "118",
        "117",
    }
    assert all(row["publisher_position_text"] is None for row in tables["scorecard_items"])
    assert tables["scorecards"][0]["publisher_edition_key"] is None
    assert tables["scorecards"][0]["year_text"] is None
    assert tables["scorecards"][0]["congress_text"] is None
    assert json.loads(tables["scorecards"][0]["periods_json"])[0]["kind"] == "relative"
    assert "Literal profile summary." in tables["scorecard_methodologies"][-1]["methodology_text"]
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["completeness_status"] == "complete"
    assert json.loads(snapshot["source_declared_counts_json"])["CA:excluded_nonfederal_officials"] == 1


def test_listing_validates_original_discovery_and_derived_item_identity_survives_whitespace():
    ctx, _ = context()
    assert norml.list_scorecards(ctx) == (norml.EDITION,)
    first = norml.acquire_scorecard(norml.EDITION, context()[0]).tables
    data = {url: body.replace(b"<body>", b"<body>\n\n") for url, body in bodies().items()}
    second = norml.acquire_scorecard(norml.EDITION, context(data)[0]).tables
    assert [r["item_id"] for r in first["scorecard_items"]] == [r["item_id"] for r in second["scorecard_items"]]


@pytest.mark.parametrize(
    "mutation",
    [
        "no-links",
        "truncated",
        "duplicate-state",
        "no-elected",
        "duplicate-member",
        "grade-drift",
        "office-drift",
        "unknown-section",
        "unknown-federal-office",
        "new-grade",
        "missing-vote-action",
        "changed-vendor-link",
        "missing-blurb",
    ],
)
def test_partial_or_changed_source_refuses(mutation):
    data = bodies()
    guide_url = norml.INDEX + "states/CA"
    profile_url = norml.INDEX + "politicians/1"
    if mutation == "no-links":
        data[norml.INDEX] = page("No states")
    elif mutation == "truncated":
        data[guide_url] = data[guide_url][:-7]
    elif mutation == "duplicate-state":
        data[norml.INDEX] = index([("CA", "California"), ("CA", "California")])
    elif mutation == "no-elected":
        data[guide_url] = data[guide_url].replace(b'id="elected"', b'id="changed"')
    elif mutation == "duplicate-member":
        data[guide_url] = data[guide_url].replace(b"/politicians/2", b"/politicians/1")
    elif mutation == "grade-drift":
        data[profile_url] = data[profile_url].replace(b">A+<", b">F<")
    elif mutation == "office-drift":
        data[profile_url] = data[profile_url].replace(b"U.S. House District 1", b"U.S. House District 2")
    elif mutation == "unknown-section":
        data[profile_url] = data[profile_url].replace(b"Comments", b"Leadership Activity")
    elif mutation == "unknown-federal-office":
        data[guide_url] = data[guide_url].replace(b"U.S. Senate", b"U.S. Unknown Office")
    elif mutation == "new-grade":
        data[guide_url] = data[guide_url].replace(b">B-<", b">99 points<")
    elif mutation == "missing-vote-action":
        data[profile_url] = data[profile_url].replace(b">YES<", b"><")
    elif mutation == "changed-vendor-link":
        data[profile_url] = data[profile_url].replace(
            b"https://votesmart.org/bill/41", b"https://unreviewed.example/bill/41"
        )
    else:
        data[profile_url] = data[profile_url].replace(b'id="blurb"', b'id="missing"')
    with pytest.raises(ScorecardSourceError):
        norml.acquire_scorecard(norml.EDITION, context(data)[0])


@pytest.mark.parametrize("route", [norml.INDEX, norml.ABOUT, norml.INDEX + "states/CA", norml.INDEX + "politicians/1"])
def test_stable_reread_refuses_changed_facts(route):
    data = bodies()
    changed = (
        data[route]
        .replace(b"Literal", b"Changed")
        .replace(b"literal", b"changed")
        .replace(b"California", b"Changed state")
    )
    if route == norml.INDEX:
        changed = index([("CA", "California"), ("NY", "New York")])
    with pytest.raises(ScorecardSourceError):
        norml.acquire_scorecard(norml.EDITION, context(data, reread={route: changed})[0])


def test_source_http_failure_and_unqualified_edition_refuse():
    with pytest.raises(ScorecardSourceError):
        norml.acquire_scorecard(norml.EDITION, context(status=404)[0])
    with pytest.raises(ScorecardSourceError):
        norml.acquire_scorecard(replace(norml.EDITION, year="2026"), context()[0])


def test_only_observed_massachusetts_cross_page_alias_is_allowed():
    body = guide("Massachusetts", [("1", "Example", "A", "U.S. Senate")])
    ctx, _ = context({norml.INDEX: body})
    doc = ctx.read(norml.INDEX, stage="synthetic", hosts=norml.HOSTS)
    assert norml._guide(doc, "MA", "Massachussetts")[0][0]["state"] == "MA"
    with pytest.raises(ScorecardSourceError):
        norml._guide(doc, "MA", "Unreviewed label")
