"""Synthetic complete-card boundaries and literal publisher-grade semantics."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import drug_policy_action as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/drug_policy_action"


@pytest.fixture(autouse=True)
def synthetic_population(monkeypatch):
    monkeypatch.setattr(reader, "REVIEWED_ROWS", 3)


def acquire(*, mutate=None, repeat=None, status=200, resolved=None, max_requests=4):
    bodies = {name: (FIXTURE / (name + ".html")).read_bytes() for name in ("index", "list")}
    if mutate:
        mutate(bodies)
    second = dict(bodies)
    if repeat:
        repeat(second)
    queues = {url: [bodies[name], second[name]] for url, name in ((reader.INDEX, "index"), (reader.LIST, "list"))}
    captures = []

    def fetch(url):
        return CapturedBodyResponse(
            url, resolved or url, status, "text/html", "2026-10-04T00:00:00Z", queues[url].pop(0)
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    result = reader.acquire_scorecard(reader.edition(), ScorecardContext(fetch, capture, max_requests=max_requests))
    return result.tables, captures


def edit(bodies, name, operation):
    html = BeautifulSoup(bodies[name], "html.parser")
    operation(html)
    bodies[name] = str(html).encode()


def test_complete_grade_cohort_keeps_publisher_ids_literal_districts_and_unknowns():
    tables, captures = acquire()
    assert len(captures) == 4
    members = tables["scorecard_members"]
    assert [m["publisher_member_id"] for m in members] == ["A100001", "B100002", "C100003"]
    assert [m["state"] for m in members] == ["Texas", "Illinois", "Montana"]
    assert [m["district"] for m in members] == ["36", "1", "1"]
    assert [json.loads(m["identifiers_json"]) for m in members] == [
        [{"scheme": "bioguide_id", "value": m["publisher_member_id"]}] for m in members
    ]
    assert all(m["party"] is None and m["eligibility_text"] is None for m in members)
    assert "Montana's 1st District" in json.loads(members[2]["notes_text"])["native_from"]["text"]
    ratings = tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["F", "I", "A"]
    assert all(r["value_number"] is None and r["value_status_text"] is None and r["rank_text"] is None for r in ratings)
    assert json.loads(ratings[1]["notes_text"])["grade_definition"]["text"].startswith("Incomplete.")
    card = tables["scorecards"][0]
    assert card["year_text"] == "2016" and card["congress_text"] is None and card["session_text"] is None
    assert card["edition_label_text"] == reader.BANNER
    assert tables["scorecard_metrics"][0]["is_primary"] is None
    assert tables["scorecard_metrics"][0]["value_unit_text"] is None
    assert not tables["scorecard_items"] and not tables["scorecard_member_item_results"]
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    assert len(json.loads(tables["scorecard_snapshots"][0]["capture_roles_json"])) == 4


@pytest.mark.parametrize("name", ["index", "list"])
def test_incomplete_html_refuses(name):
    with pytest.raises(ScorecardSourceError, match="incomplete"):
        acquire(mutate=lambda b: b.__setitem__(name, b[name].replace(b"</html>", b"")))


@pytest.mark.parametrize(
    "operation",
    [
        lambda s: s.select(".rep-list-row")[-1].decompose(),
        lambda s: s.select(".rep-list-row")[0].insert_after(s.select(".rep-list-row")[0].__copy__()),
        lambda s: (
            s.select(".rep-list-row")[1]
            .select_one(".name-link")
            .__setitem__("href", "legislator.php?bioguide_id=A100001&list=1")
        ),
        lambda s: setattr(s.select_one(".grade-small .grade-sym"), "string", "A+"),
        lambda s: setattr(s.select_one(".from"), "string", "Representative from Synthetic State"),
        lambda s: setattr(s.select_one(".rep-list h1"), "string", "Some Representatives"),
        lambda s: s.select_one(".rep-list").append(s.new_tag("select")),
        lambda s: s.select_one(".rep-list-row").append(s.new_tag("span", attrs={"class": "score-tooltiptext"})),
        lambda s: s.select_one(".name").__setitem__("title", "New source note"),
        lambda s: s.body.append(s.new_tag("div", attrs={"class": "pagination"})),
    ],
)
def test_truncated_repeated_filtered_or_unreviewed_native_shape_refuses(operation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda b: edit(b, "list", operation))


@pytest.mark.parametrize(
    "name,old,new",
    [
        ("list", b"Synthetic Alpha", b"Changed Alpha"),
        ("list", b"example.org/A100001.jpg", b"example.org/new.jpg"),
        ("list", b"Copyright", b"New copyright"),
        ("list", b"Incomplete. Synthetic missed-vote", b"Incomplete. Changed missed-vote"),
        ("index", b"Bounded synthetic guide introduction", b"Changed guide introduction"),
        ("index", b"Bounded synthetic advocacy context", b"Changed advocacy context"),
        ("index", b"Senate grades are not disclosed", b"Changed Senate scope statement"),
    ],
)
def test_reread_checks_every_native_rating_identity_image_and_authored_context(name, old, new):
    with pytest.raises(ScorecardSourceError, match="reread"):
        acquire(repeat=lambda b: b.__setitem__(name, b[name].replace(old, new)))


def test_source_owned_list_link_and_method_agreement_are_required():
    with pytest.raises(ScorecardSourceError, match="route"):
        acquire(mutate=lambda b: b.__setitem__("index", b["index"].replace(b'href="list.php"', b'href="filtered.php"')))
    with pytest.raises(ScorecardSourceError, match="disagree"):
        acquire(mutate=lambda b: b.__setitem__("list", b["list"].replace(b"Synthetic 80%", b"Synthetic 81%")))


def test_valid_grade_change_on_reread_refuses():
    with pytest.raises(ScorecardSourceError, match="reread"):
        acquire(
            repeat=lambda b: edit(b, "list", lambda s: setattr(s.select_one(".grade-small .grade-sym"), "string", "B"))
        )


@pytest.mark.parametrize(
    "options",
    [
        {"status": 404},
        {"status": 403},
        {"resolved": "https://web.archive.org/web/2016id_/http://example.org/"},
        {"max_requests": 3},
    ],
)
def test_unavailable_source_wrong_custody_or_insufficient_budget_never_becomes_empty(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_unqualified_edition_metadata_refuses_before_acquisition():
    with pytest.raises(ScorecardSourceError, match="selection"):
        reader.acquire_scorecard(
            replace(reader.edition(), congress="114"), ScorecardContext(lambda u: None, lambda r, stage: {})
        )
    assert reader.list_scorecards(None) == (reader.edition(),)
