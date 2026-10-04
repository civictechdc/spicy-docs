"""Synthetic literal app fixtures and source snapshot refusal checks."""

import json
import re
from copy import deepcopy
from dataclasses import replace

import pytest

from spicy_docs.sources.scorecards import afscme
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, key
from spicy_docs.transport.captured import CapturedBodyResponse

APP = afscme.INDEX + "dist/index-bundle.2.3.js"


def index(*, state="CA", method="AFSCME selects a few roll-call votes from Congress."):
    return (
        "<html><head><title>AFSCME Legislative Scorecard</title></head><body>"
        '<div class="header-intro"><p>' + method + "</p><p>&nbsp;</p>"
        "<p>This voting scorecard is one of the key factors used in campaign support.</p></div>"
        '<select id="change-state"><option id="' + state + '">A State</option></select>'
        '<script src="./dist/index-bundle.2.3.js"></script></body></html>'
    ).encode()


def item(slug, date, *, title=None, description="Literal description", position="Y"):
    return {
        "slug": slug,
        "nickname": "Literal nickname",
        "title": title or slug,
        "excerpt": "Literal excerpt",
        "description": description,
        "outcome": "Passed",
        "date": date,
        "afscme": position,
        "class": slug.lower().replace(".", "-"),
    }


def source():
    items = {
        "House": [item("H.R.1", "July 3, 2025"), item("S.2", "June 9, 2026")],
        "Senate": [
            item(
                "S.3012",
                "Oct. 23 & Nov. 7, 2025",
                title="Shutdown Fairness Act (S. 3012)",
                description="This score includes both the October 23 and November 7, 2025, votes.",
                position="N",
            ),
            item("Nominee", "March 3, 2025", title="Nomination of Example Nominee"),
        ],
    }
    members = {
        "House": [
            {
                "firstName": "D'Angelo",
                "lastName": 'Example "Quoted"',
                "state": "CA",
                "district": "1",
                "party": "D",
                "score": "13",
                "H.R.1": "DNV",
                "S.2": "Y",
                "bioguide_id": "E000001",
                "fotoUrl": "./photos/E000001.jpg",
            },
            {
                "firstName": "Second",
                "lastName": "Example",
                "state": "CA",
                "district": "1",
                "party": "R",
                "score": "--",
                "H.R.1": "NIO",
                "S.2": "N",
                "bioguide_id": "E000002",
                "fotoUrl": "./photos/E000002.jpg",
            },
        ],
        "Senate": [
            {
                "firstName": "Example",
                "lastName": "Senator",
                "state": "CA",
                "party": "D",
                "score": "100",
                "S.3012": "N",
                "Nominee": "Y",
                "bioguide_id": "E000003",
                "fotoUrl": "./photos/E000003.jpg",
            },
        ],
    }
    return items, members


def app(items=None, members=None):
    defaults = source()
    items = defaults[0] if items is None else items
    members = defaults[1] if members is None else members
    text = '!function(){}([function(t){var o,a=i(7),n=i(8);site.display=function(e){$("#score").html(e.score+"%")};'
    for chamber in ("Senate", "House"):
        literal = json.dumps(items[chamber], separators=(",", ":"))
        literal = re.sub(r'"([A-Za-z]+)":', r"\1:", literal)
        text += chamber.lower() + "Votes=" + literal + ";"
    text += "},"
    for chamber in afscme.CHAMBERS:
        literal = json.dumps(members[chamber], ensure_ascii=False, separators=(",", ":"))
        escaped = literal.replace("\\", "\\\\").replace("'", "\\'")
        text += "function(t){t.exports=JSON.parse('" + escaped + "')},"
    return (text.rstrip(",") + "]);\n").encode()


def context(*bodies, status=200):
    responses = iter(bodies)
    captures = []

    def fetch(url):
        return CapturedBodyResponse(
            url,
            url,
            status,
            "text/html" if url == afscme.INDEX else "text/javascript",
            "2026-10-04T00:00:00Z",
            next(responses),
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "capture-" + str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def acquire(page=None, bundle=None):
    page = index() if page is None else page
    bundle = app() if bundle is None else bundle
    ctx, captures = context(page, bundle, page, bundle)
    return afscme.acquire_scorecard(afscme.EDITION, ctx), captures


def test_complete_source_grid_preserves_native_values_ids_and_compound_items():
    ctx, captures = context(index(), app(), index(), app(), index(), app())
    assert afscme.list_scorecards(ctx) == (afscme.EDITION,)
    result = afscme.acquire_scorecard(afscme.EDITION, ctx)
    assert len(captures) == 6
    tables = result.tables
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_items"]) == 4
    assert len(tables["scorecard_member_item_results"]) == 6
    assert [row["value_text"] for row in tables["scorecard_member_ratings"]] == ["13", "--", "100"]
    assert [row["value_number"] for row in tables["scorecard_member_ratings"]] == ["13", None, "100"]
    assert tables["scorecard_members"][0]["member_name"] == 'D\'Angelo Example "Quoted"'
    assert json.loads(tables["scorecard_members"][0]["identifiers_json"]) == [
        {"scheme": "bioguide", "value": "E000001"}
    ]
    assert {row["result_text"] for row in tables["scorecard_member_item_results"]} == {"DNV", "NIO", "Y", "N"}
    assert all(row["contribution_number"] is None for row in tables["scorecard_member_item_results"])
    combined = next(row for row in tables["scorecard_items"] if row["publisher_item_id"] == "S.3012")
    dates = [ref["citation_text"] for ref in json.loads(combined["references_json"]) if ref["kind"] == "action_date"]
    assert dates == ["October 23", "November 7, 2025"]
    assert all(row["roll_number_text"] is None and row["congress_text"] is None for row in tables["scorecard_items"])
    assert any(row["item_kind_text"] == "Nomination" for row in tables["scorecard_items"])
    assert all(row["weight_number"] is None for row in tables["scorecard_metric_items"])
    assert tables["scorecards"][0]["publisher_edition_key"] is None
    assert tables["scorecards"][0]["congress_text"] is None
    assert tables["scorecard_snapshots"][0]["identity_rule_version"].endswith(":observed-item-years-edition/1")


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-result",
        "unknown-result",
        "duplicate-member",
        "unknown-member-field",
        "wrong-state",
        "unknown-score",
        "empty-array",
        "repeat-item",
        "new-item-year",
    ],
)
def test_partial_or_changed_source_shapes_refuse(mutation):
    items, members = source()
    if mutation == "missing-result":
        del members["House"][0]["H.R.1"]
    elif mutation == "unknown-result":
        members["House"][0]["H.R.1"] = "P"
    elif mutation == "duplicate-member":
        members["House"].append(deepcopy(members["House"][0]))
    elif mutation == "unknown-member-field":
        members["House"][0]["note"] = "New eligibility rule"
    elif mutation == "wrong-state":
        members["House"][0]["state"] = "NY"
    elif mutation == "unknown-score":
        members["House"][0]["score"] = "A+"
    elif mutation == "empty-array":
        members["Senate"] = []
    elif mutation == "repeat-item":
        items["House"].append(deepcopy(items["House"][0]))
    else:
        items["House"][1]["date"] = "June 9, 2027"
    with pytest.raises(ScorecardSourceError):
        acquire(bundle=app(items, members))


@pytest.mark.parametrize(
    "body",
    [
        b"<html>Challenge</html>",
        app()[:-4],
        app().replace(b"a=i(7),n=i(8)", b"a=i(8),n=i(7)"),
        app().replace(b"houseVotes=[", b"houseVotes=function(){return ["),
        app().replace(b'html(e.score+"%")', b'html(e.score+" points")'),
    ],
)
def test_incomplete_or_executable_app_refuses(body):
    with pytest.raises(ScorecardSourceError):
        acquire(bundle=body)


def test_item_text_that_looks_like_code_stays_literal():
    items, members = source()
    items["House"][0]["description"] = 'Literal {slug:ignore} and ")};doSomething();"'
    result, _ = acquire(bundle=app(items, members))
    definition = next(
        row
        for row in result.tables["scorecard_methodologies"]
        if row["methodology_id"] == key("House:H.R.1", "source-definition")
    )
    assert json.loads(definition["methodology_text"])["description"] == items["House"][0]["description"]


def test_methodology_locators_skip_source_nonbreaking_space_paragraph():
    from lxml import html as xpath_html

    result, _ = acquire()
    document = xpath_html.fromstring(index())
    for row in result.tables["scorecard_methodologies"]:
        if row["methodology_id"].startswith("selection:"):
            nodes = document.xpath(row["source_path"])
            assert len(nodes) == 1
            assert " ".join(nodes[0].text_content().split()) == row["methodology_text"]


def test_puerto_rico_publisher_row_outside_state_selector_is_preserved():
    items, members = source()
    members["House"][0]["state"] = "PR"
    result, _ = acquire(bundle=app(items, members))
    assert result.tables["scorecard_members"][0]["state"] == "PR"
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["roster_states_outside_selector"] == ["PR"]


def test_duplicate_json_fields_refuse():
    body = app().replace(b'"score":"13"', b'"score":"13","score":"100"', 1)
    with pytest.raises(ScorecardSourceError, match="repeats an object field"):
        acquire(bundle=body)


@pytest.mark.parametrize("change", ["score", "target", "methodology"])
def test_stable_reread_drift_refuses_whole_snapshot(change):
    items, members = source()
    page = index()
    if change == "score":
        members["House"][0]["score"] = "100"
    elif change == "target":
        items["House"][0]["afscme"] = "N"
    else:
        page = index(method="AFSCME selects a few roll-call votes with changed criteria.")
    ctx, _ = context(index(), app(), page, app(items, members))
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        afscme.acquire_scorecard(afscme.EDITION, ctx)


@pytest.mark.parametrize("status", [403, 404, 500])
def test_http_failure_is_not_empty_success(status):
    ctx, captures = context(index(), status=status)
    with pytest.raises(ScorecardSourceError):
        afscme.list_scorecards(ctx)
    assert len(captures) == 1


def test_unsupported_edition_refuses_before_fetch():
    ctx, captures = context()
    with pytest.raises(ScorecardSourceError):
        afscme.acquire_scorecard(replace(afscme.EDITION, edition_id="2027"), ctx)
    assert not captures


def test_score_changes_do_not_change_member_or_item_keys():
    first, _ = acquire()
    items, members = source()
    members["House"][0]["score"] = "100"
    second, _ = acquire(bundle=app(items, members))
    for table, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert [row[field] for row in first.tables[table]] == [row[field] for row in second.tables[table]]
