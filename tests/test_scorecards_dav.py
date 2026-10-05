"""Synthetic complete native shapes; full national originals qualify privately."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import dav
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/dav"


@pytest.fixture(autouse=True)
def bounded_scope(monkeypatch):
    monkeypatch.setattr(
        dav,
        "REVIEWED_ROWS",
        {
            "110-2-house-archived-native": {"house": {"AL": 2, "AK": 1}},
            "109-2-both-archived-native": {"senate": {"AL": 1, "AK": 1}, "house": {"AL": 2, "AK": 1}},
        },
    )


def acquire(
    congress="110",
    *,
    mutate=None,
    repeat=None,
    status=200,
    resolved=None,
    empty=False,
    selected=None,
    content_type="text/html",
    truncated=False,
):
    native = (FIXTURE / (congress + ".html")).read_bytes()
    bodies = []
    for operation in (mutate, repeat or mutate):
        html = BeautifulSoup(native, "html.parser")
        if operation:
            operation(html)
        body = str(html).encode()
        bodies.append(b"" if empty else body[:-7] if truncated else body)
    chosen = selected or dav.edition(congress + "-2-" + ("house" if congress == "110" else "both") + "-archived-native")
    captures = []

    def fetch(url):
        return CapturedBodyResponse(url, resolved or url, status, content_type, "2026-10-05T00:00:00Z", bodies.pop(0))

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    result = dav.acquire_scorecard(chosen, ScorecardContext(fetch, capture))
    return result.tables, captures


def test_complete_house_preserves_replacements_blank_scores_and_native_results():
    tables, captures = acquire()
    assert len(captures) == 2
    assert [m["publisher_member_id"] for m in tables["scorecard_members"]] == ["100", "101", "200"]
    assert [m["district"] for m in tables["scorecard_members"]] == ["1", "1", "AL"]
    assert len({m["publisher_member_key"] for m in tables["scorecard_members"]}) == 3
    assert len(tables["scorecard_member_item_results"]) == 6
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["100%", None, "100%"]
    assert tables["scorecard_metrics"][0]["is_primary"] is None
    assert all(
        r["action_text"] is None and r["counts_toward_metric"] is None for r in tables["scorecard_member_item_results"]
    )
    assert all(m["identifiers_json"] == "[]" for m in tables["scorecard_members"])
    assert tables["scorecards"][0]["year_text"] is None
    assert tables["scorecards"][0]["session_text"] == "2"
    assert all(i["publisher_position_text"] == "+" for i in tables["scorecard_items"])
    assert tables["scorecard_items"][0]["position_source_path"].endswith("/tr[2]/td[1]")
    refs = json.loads(tables["scorecard_items"][0]["references_json"])
    assert [r["citation_text"] for r in refs if r["kind"] == "bill"] == ["H.R. 42", "H.R. 42"]
    method = next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "native-rendition-context")
    context = json.loads(method["methodology_text"])
    assert "Publisher note" in context["text"] and "Synthetic prior member:" in context["text"]
    assert 'id="votes"' not in context["html"]
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_both_chambers_keep_missing_target_and_at_large_district_unknown():
    tables, _ = acquire("109")
    assert len(tables["scorecard_members"]) == 5
    assert len(tables["scorecard_items"]) == 9
    assert len(tables["scorecard_member_item_results"]) == 22
    assert all(i["publisher_position_text"] is None and i["position_basis"] is None for i in tables["scorecard_items"])
    assert all(
        m["district"] is None
        for m in tables["scorecard_members"]
        if m["chamber_text"] == "senate" or m["state"] == "AK"
    )
    assert len({m["publisher_member_key"] for m in tables["scorecard_members"]}) == 5


def first_member(html):
    return html.select_one("tr#STATE_AL_100")


MUTATIONS = [
    lambda h: first_member(h).decompose(),
    lambda h: first_member(h).find_all("td")[-1].decompose(),
    lambda h: setattr(first_member(h).find_all("td")[1], "string", "UNKNOWN"),
    lambda h: setattr(first_member(h).find_all("td")[-1], "string", "A+"),
    lambda h: first_member(h).append("Additional exclusion note"),
    lambda h: h.select_one("table#votes").append("Additional source note"),
    lambda h: h.select_one("table#votes").append(h.new_tag("thead")),
    lambda h: h.select_one("table#votes tr").append("Header note"),
    lambda h: h.select_one("select option[value='AK']").decompose(),
    lambda h: h.select_one("dl#keyvotes dd").decompose(),
    lambda h: h.select_one("dl#keyvotes").append("New item note"),
    lambda h: h.select_one("tr#STATE_AK_0 a").__setitem__("title", "Different vote"),
    lambda h: h.select_one("tr#STATE_AK_0 a").__setitem__("href", "vote.xc?different"),
    lambda h: h.select_one("dl#keyvotes dd a").__setitem__("href", "https://elsewhere.example/item"),
    lambda h: first_member(h).find_all("td")[0].append(h.new_tag("span", title="New eligibility")),
    lambda h: first_member(h).find_all("td")[1].append(h.new_tag("span", title="New exclusion")),
    lambda h: h.select_one("tr#STATE_AL_101").__setitem__("id", "STATE_AL_100"),
    lambda h: setattr(first_member(h).find_all("td")[0], "string", "Synthetic Name (D-NY-1)"),
    lambda h: setattr(h.select_one("#grid h1"), "string", "Different Congress"),
    lambda h: setattr(h.select_one("#legend dd"), "string", "Different glyph meaning"),
]


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("reread_only", [False, True])
def test_unknown_or_incomplete_source_refuses_initial_and_reread(operation, reread_only):
    with pytest.raises(ScorecardSourceError):
        acquire(**({"repeat": operation} if reread_only else {"mutate": operation}))


@pytest.mark.parametrize("selector", ["#house_footnote td", "footer", "tr#STATE_AK_0 th"])
def test_stable_authored_context_is_retained_and_changed_reread_refuses(selector):
    def add_note(html):
        html.select_one(selector).append(" Additional source explanation")

    tables, _ = acquire(mutate=add_note)
    assert any("Additional source explanation" in m["methodology_text"] for m in tables["scorecard_methodologies"])
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(repeat=add_note)


def test_stable_header_attributes_survive_with_exact_mixed_cell_locators():
    def add_attribute(html):
        html.select_one("tr#STATE_AL_0 th")["title"] = "Source state note"

    tables, _ = acquire(mutate=add_attribute)
    method = next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "house:native-grid-context")
    state_header = next(
        h
        for h in json.loads(method["methodology_text"])["headers_and_spacers"]
        if h["attributes"].get("id") == "STATE_AL_0"
    )
    assert state_header["cells"][0]["source_path"].endswith("/th[1]")
    assert state_header["cells"][1]["source_path"].endswith("/td[1]")
    assert state_header["cells"][0]["attributes"]["title"] == "Source state note"


def test_comments_do_not_hide_visible_notes_or_change_source_facts():
    tables, _ = acquire(repeat=lambda h: first_member(h).insert(0, Comment("Nonvisible comment")))
    assert len(tables["scorecard_members"]) == 3


@pytest.mark.parametrize(
    "options",
    [
        {"status": 404},
        {"status": 403},
        {"empty": True},
        {"resolved": "https://web.archive.org/other"},
        {"content_type": None},
        {"content_type": "application/json"},
        {"truncated": True},
    ],
)
def test_acquisition_failures_never_become_empty_success(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_named_scope_metadata_cannot_be_substituted():
    with pytest.raises(ScorecardSourceError, match="metadata"):
        acquire(selected=replace(dav.edition("110-2-house-archived-native"), publisher_id="dav_minnesota"))
    with pytest.raises(ScorecardSourceError):
        dav.edition("2009-unrecovered")


def test_detail_link_wrapper_drift_refuses_instead_of_emitting_wrong_direct_locator():
    def wrap_link(html):
        html.select_one("dl#keyvotes dd a").wrap(html.new_tag("span"))

    with pytest.raises(ScorecardSourceError, match="observed direct description"):
        acquire("109", mutate=wrap_link)


def test_named_periods_select_their_original_detail_link_structure():
    for congress in ("110", "109"):
        tables, _ = acquire(congress)
        suffix = "/span[1]/a/@href" if congress == "110" else "/a/@href"
        for item in tables["scorecard_items"]:
            assert json.loads(item["references_json"])[0]["source_path"].endswith(suffix)


def test_house_detail_span_structure_drift_refuses():
    def unwrap_link(html):
        html.select_one("dl#keyvotes dd > span").unwrap()

    with pytest.raises(ScorecardSourceError, match="observed direct span"):
        acquire("110", mutate=unwrap_link)
