"""Bounded synthetic examples of the named original Teamsters Capwiz syntax."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import teamsters
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/teamsters/115-house.html"


@pytest.fixture(autouse=True)
def bounded_scope(monkeypatch):
    monkeypatch.setattr(teamsters, "POPULATIONS", {"AL": 2, "MP": 1})


def acquire(
    *,
    mutate=None,
    repeat=None,
    status=200,
    content_type="text/html",
    resolved=None,
    empty=False,
    truncated=False,
    selected=None,
):
    bodies = []
    for operation in (mutate, repeat or mutate):
        html = BeautifulSoup(FIXTURE.read_bytes(), "html.parser")
        if operation:
            operation(html)
        body = str(html).encode()
        bodies.append(b"" if empty else body[:-7] if truncated else body)
    chosen = selected or teamsters.edition(teamsters.EDITION)
    captures = []

    def fetch(url):
        return CapturedBodyResponse(url, resolved or url, status, content_type, "2026-10-05T00:00:00Z", bodies.pop(0))

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    return teamsters.acquire_scorecard(chosen, ScorecardContext(fetch, capture)).tables, captures


def test_complete_native_house_keeps_replacements_delegate_blank_and_publisher_ids():
    tables, captures = acquire()
    assert len(captures) == 2
    members = tables["scorecard_members"]
    assert [m["publisher_member_id"] for m in members] == ["100", "101", "200"]
    assert [m["district"] for m in members] == ["1", "1", "AL"]
    assert members[-1]["state"] == "MP"
    assert all(m["identifiers_json"] == "[]" for m in members)
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["100%", None, "0%"]
    blank = json.loads(tables["scorecard_member_ratings"][1]["notes_text"])
    assert blank["text"] == "" and blank["source_path"].endswith("/td[4]")
    assert tables["scorecards"][0]["year_text"] is None
    assert tables["scorecards"][0]["congress_text"] == "115"
    assert tables["scorecards"][0]["session_text"] == "2"
    metric = tables["scorecard_metrics"][0]
    assert metric["is_primary"] is None and metric["scale_text"] is None
    actions = tables["scorecard_member_item_results"]
    assert [a["result_text"] for a in actions] == ["✔", "NV", "0", "0", "S", "❌"]
    assert all(a["action_text"] is None and a["counts_toward_metric"] is None for a in actions)
    assert [a["reason_text"] for a in actions] == [teamsters.LEGEND[a["result_text"]] for a in actions]
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_items_keep_exact_positions_native_links_and_repeated_bill_occurrences():
    tables, _ = acquire()
    items = tables["scorecard_items"]
    assert [i["publisher_item_id"] for i in items] == ["80532746", "79921631"]
    assert [i["publisher_position_text"] for i in items] == ["No", "no"]
    assert [i["roll_number_text"] for i in items] == ["159", "11"]
    for i in items:
        refs = json.loads(i["references_json"])
        assert refs[0]["source_path"].endswith("/span[1]/a/@href")
        assert i["position_basis"] == "explicit" and i["position_source_path"].endswith(
            "/dd[" + str(items.index(i) + 1) + "]"
        )
    refs = json.loads(items[1]["references_json"])
    assert [r["citation_text"] for r in refs if r["kind"] == "bill"] == ["H.R. 986", "H.R. 986"]
    assert all(i["weight_number"] is None for i in tables["scorecard_metric_items"])


def test_full_remaining_context_and_empty_notes_are_retained():
    tables, _ = acquire()
    method = next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "native-rendition-context")
    context = json.loads(method["methodology_text"])
    assert "Senate Changes During This Congress" in context["text"]
    assert "Synthetic Senator" in context["text"] and "<td></td>" in context["html"]
    assert 'id="votes"' not in context["html"]
    assert context["source_custody"]["archive_timestamp"] == "20210416160812"
    assert context["source_custody"]["original_publisher_url"] == teamsters.ORIGINAL


def first_member(html):
    return html.select_one("#STATE_AL_100")


MUTATIONS = [
    lambda h: first_member(h).decompose(),
    lambda h: first_member(h).find_all("td")[-1].decompose(),
    lambda h: first_member(h).append("Additional exclusion"),
    lambda h: h.select_one("table#votes").append("Additional source note"),
    lambda h: h.select_one("table#votes").append(h.new_tag("thead")),
    lambda h: h.select_one("#STATE_AL_101").__setitem__("id", "STATE_AL_100"),
    lambda h: first_member(h).select_one("a").__setitem__("href", "bio/?id=other"),
    lambda h: first_member(h).select_one("a").append(h.new_tag("span", title="Exclusion")),
    lambda h: first_member(h).find_all("td")[1].append(h.new_tag("span", title="Excluded")),
    lambda h: setattr(first_member(h).find_all("td")[1], "string", "NEW"),
    lambda h: setattr(first_member(h).find_all("td")[-1], "string", "A+"),
    lambda h: setattr(first_member(h).select_one("a"), "string", "Other (D-NY-1)"),
    lambda h: first_member(h).find_all("td")[0].insert(0, "New eligibility"),
    lambda h: h.select_one("#STATE_MP_spacer_2").decompose(),
    lambda h: h.select_one("select option[value='MP']").decompose(),
    lambda h: h.select_one("dl#keyvotes dd").decompose(),
    lambda h: h.select_one("dl#keyvotes").append("New explanation"),
    lambda h: h.select_one("dl#keyvotes dd a").unwrap(),
    lambda h: h.select_one("dl#keyvotes dd a").__setitem__("href", "https://other.example/item"),
    lambda h: h.select_one("dl#keyvotes dd span").unwrap(),
    lambda h: h.select_one("#STATE_MP_0 a").__setitem__("title", "Other item"),
    lambda h: h.select_one("#STATE_MP_0 a").__setitem__("href", "vote.xc?other"),
    lambda h: setattr(h.select_one("#grid h1"), "string", "Different Congress"),
    lambda h: setattr(h.select_one(".cwh2 h2"), "string", "U.S. Senate 115th Congress, Second Session"),
    lambda h: setattr(h.select_one("#legend dd"), "string", "Different meaning"),
    lambda h: h.select_one("dl#keyvotes dd div").append(" The Teamsters urged a No vote."),
]


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("reread_only", [False, True])
def test_incomplete_or_unreviewed_native_shape_refuses(operation, reread_only):
    with pytest.raises(ScorecardSourceError):
        acquire(**({"repeat": operation} if reread_only else {"mutate": operation}))


@pytest.mark.parametrize(
    "selector", ["#house_footnote td", "#senate_footnote td", "footer", "#STATE_AL_0 th", "dl#keyvotes dd div"]
)
def test_stable_authored_addition_is_retained_and_reread_drift_refuses(selector):
    def append(html):
        html.select_one(selector).append(" Additional publisher explanation")

    tables, _ = acquire(mutate=append)
    assert any("Additional publisher explanation" in m["methodology_text"] for m in tables["scorecard_methodologies"])
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(repeat=append)


def test_comments_are_nonvisible_but_member_attributes_and_source_cell_locators_survive():
    tables, _ = acquire(repeat=lambda h: first_member(h).insert(0, Comment("Nonvisible")))
    native = json.loads(tables["scorecard_members"][0]["notes_text"])
    assert native["cells"][0]["attributes"] == {"class": ["firstcol"]}
    assert native["member_href"] == "bio/?id=100"
    assert native["cells"][0]["source_path"].endswith("/tr[2]/td[1]")


@pytest.mark.parametrize(
    "options",
    [
        {"status": 404},
        {"status": 403},
        {"empty": True},
        {"content_type": None},
        {"content_type": "application/json"},
        {"truncated": True},
        {"resolved": "https://web.archive.org/other"},
    ],
)
def test_acquisition_failure_is_not_an_empty_success(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_named_metadata_cannot_be_substituted_or_archive_year_promoted():
    with pytest.raises(ScorecardSourceError, match="metadata"):
        acquire(selected=replace(teamsters.edition(teamsters.EDITION), year="2021"))
    with pytest.raises(ScorecardSourceError):
        teamsters.edition("115-2-senate-unrecovered")
    with pytest.raises(ScorecardSourceError):
        teamsters.edition("114-2-house-catalog-only")


def test_catalog_lists_only_the_named_qualified_rendition():
    def unexpected_fetch(url):
        raise AssertionError("Named recovered catalogue should not fetch an unselected source")

    context = ScorecardContext(unexpected_fetch, lambda response, **kwargs: {})
    assert teamsters.list_scorecards(context) == (teamsters.edition(teamsters.EDITION),)
