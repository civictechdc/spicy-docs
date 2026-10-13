"""CWA native list/grid syntax, source completeness and unchanged full rereads."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import communication_workers as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/communication_workers"
URLS = {
    reader.AUTHORITY: "authority",
    reader.SITE + "/": "application",
    reader._roster_url("House", 0): "house-0",
    reader._roster_url("House", 1): "house-1",
    reader._roster_url("Senate", 0): "senate-0",
    reader.SITE + "/votes?chamber=1&year=2025": "house-index",
    reader.SITE + "/votes?chamber=2&year=2025": "senate-index",
    reader.SITE + "/scorecard/votes/86": "item-86-0",
    reader.SITE + "/scorecard/votes/86?page=1": "item-86-1",
    reader.SITE + "/scorecard/votes/82": "item-82-0",
}


def acquire(*, mutate=None, repeat=None, status=200, resolved=None, max_requests=20):
    bodies = {name: (FIXTURE / (name + ".html")).read_bytes() for name in URLS.values()}
    if mutate:
        mutate(bodies)
    second = dict(bodies)
    if repeat:
        repeat(second)
    queue = {url: [bodies[name], second[name]] for url, name in URLS.items()}
    captures = []

    def fetch(url):
        return CapturedBodyResponse(
            url, resolved or url, status, "text/html", "2026-10-04T00:00:00Z", queue[url].pop(0)
        )

    def capture(response, *, stage):
        captures.append((response.requested_url, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    result = reader.acquire_scorecard(reader.EDITION, ScorecardContext(fetch, capture, max_requests=max_requests))
    return result.tables, captures


def edit(bodies, name, operation):
    html = BeautifulSoup(bodies[name], "html.parser")
    operation(html)
    bodies[name] = str(html).encode()


def test_complete_native_scores_and_sparse_grids_preserve_literal_values_and_unknowns():
    tables, captures = acquire()
    assert len(captures) == 20
    assert len(tables["scorecard_members"]) == 5
    assert len(tables["scorecard_member_ratings"]) == 10
    assert len(tables["scorecard_member_item_results"]) == 4
    assert not tables["scorecard_metric_items"] and not tables["scorecard_metric_components"]
    assert [m["publisher_member_id"] for m in tables["scorecard_members"]] == ["P001", "P002", "P003", "P004", "P005"]
    assert all(m["identifiers_json"] == "[]" for m in tables["scorecard_members"])
    assert tables["scorecard_members"][0]["district"] == "0"
    assert tables["scorecard_members"][-1]["district"] is None
    assert tables["scorecards"][0]["year_text"] == "2025"
    assert tables["scorecards"][0]["congress_text"] is None and tables["scorecards"][0]["session_text"] is None
    ratings = tables["scorecard_member_ratings"]
    bare = next(r for r in ratings if r["value_text"] == "%")
    blank = next(r for r in ratings if r["value_text"] is None)
    assert bare["value_number"] is None and blank["value_number"] is None
    assert json.loads(blank["notes_text"]) == {"native_cell_text": ""}
    assert all(m["is_primary"] is None for m in tables["scorecard_metrics"])
    actions = tables["scorecard_member_item_results"]
    assert [r["action_text"] for r in actions] == ["No", "Not Voting", "Yes", "No"]
    assert all(r["result_text"] is None for r in actions)
    assert not any(r["publisher_member_key"].endswith("P003") for r in actions)
    items = tables["scorecard_items"]
    assert items[0]["bill_citation_text"] == "HR42" and items[1]["bill_citation_text"] is None
    assert all(i["roll_number_text"] is None and i["congress_text"] is None for i in items)
    assert all(i["publisher_position_text"] == "This legislation is bad for working people" for i in items)
    context = json.loads(
        next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "item:82")["methodology_text"]
    )
    assert "Synthetic continuation paragraph." in context["native_detail_context"]["text"]
    assert context["native_party_cell_occurrences"][0]["party_text"] == "Independent Independent"
    assert tables["scorecard_members"][3]["party"] == "Independent"
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["evidence_policy"] == "hash_only"
    assert json.loads(snapshot["source_declared_counts_json"]) == {
        "House_roster_pages": 2,
        "Senate_roster_pages": 1,
        "item_86_pages": 2,
        "item_82_pages": 1,
    }
    assert len(json.loads(snapshot["capture_ids_json"])) == len(json.loads(snapshot["capture_roles_json"])) == 20


@pytest.mark.parametrize("name", list(URLS.values()))
def test_complete_html_boundary_is_required_for_every_input(name):
    with pytest.raises(ScorecardSourceError, match="boundary"):
        acquire(mutate=lambda b: b.__setitem__(name, b[name].replace(b"</html>", b"")))


@pytest.mark.parametrize(
    "name,old,new",
    [
        ("authority", b"Synthetic congressional accountability", b"Changed accountability"),
        ("application", b"Synthetic application explanation", b"Changed application explanation"),
        ("house-0", b"Rep. Synthetic Zeta", b"Rep. Changed Zeta"),
        ("house-0", b"100%", b"75%"),
        ("house-1", b"Synthetic session includes", b"Changed former-member scope includes"),
        ("senate-index", b"Synthetic complete index description", b"Changed index explanation"),
        ("house-index", b"Legislation", b"Changed legislative label"),
        ("house-index", b"fa-thumbs-down", b"fa-thumbs-up"),
        ("item-86-0", b"Synthetic continuation paragraph", b"Changed continuation paragraph"),
        ("item-86-1", b"Not Voting", b"No"),
        ("item-82-0", b"Independent Independent", b"Independent"),
    ],
)
def test_full_reread_checks_all_selected_native_values_context_and_party_occurrences(name, old, new):
    with pytest.raises(ScorecardSourceError, match="reread"):
        acquire(repeat=lambda b: b.__setitem__(name, b[name].replace(old, new)))


@pytest.mark.parametrize(
    "name,selector,kind",
    [
        ("house-0", ".view-content", "direct"),
        ("house-0", "tbody", "title"),
        ("house-0", "thead", "direct"),
        ("house-0", "thead", "title"),
        ("house-0", "thead > tr", "direct"),
        ("house-0", "thead > tr", "title"),
        ("house-0", "nav.pager", "direct"),
        ("house-0", "nav.pager", "title"),
        ("house-0", "nav.pager ul", "direct"),
        ("house-0", "nav.pager ul", "title"),
        ("house-0", "nav.pager li", "direct"),
        ("house-0", "nav.pager li", "title"),
        ("house-0", "nav.pager a", "title"),
        ("house-0", "nav.pager a", "aria-label"),
        ("house-0", "nav.pager span", "title"),
        ("house-0", "nav.pager span", "direct"),
        ("house-0", "tbody tr", "direct"),
        ("house-0", "td.views-field-years-score", "note"),
        ("house-0", "td.views-field-full-name a", "title"),
        ("house-index", ".views-infinite-scroll-content-wrapper", "direct"),
        ("item-86-0", "td.views-field-position", "title"),
        ("item-82-0", "tbody tr", "title"),
        ("house-0", ".view-filters form", "direct"),
        ("house-0", ".view-filters form", "note"),
        ("house-0", ".view-filters form", "title"),
        ("house-0", ".table-responsive", "title"),
        ("item-86-0", ".block--cwau-scorecard-content", "direct"),
        ("item-86-0", "#legislator-votes .col-12", "note"),
    ],
)
@pytest.mark.parametrize("reread", [False, True])
def test_unreviewed_structural_notes_and_note_attributes_refuse(name, selector, kind, reread):
    def change(bodies):
        def operation(html):
            node = html.select_one(selector)
            if kind == "direct":
                node.append("New native exclusion note.")
            elif kind == "note":
                note = html.new_tag("span")
                note.string = "New native exclusion note."
                node.append(note)
            else:
                node[kind] = "New native exclusion note."

        edit(bodies, name, operation)

    with pytest.raises(ScorecardSourceError):
        acquire(**({"repeat": change} if reread else {"mutate": change}))


@pytest.mark.parametrize(
    "name,operation",
    [
        ("house-1", lambda s: s.select_one("nav.pager a[aria-current]").__setitem__("href", "?page=0")),
        ("house-0", lambda s: s.select_one(".pager__item--next a").__setitem__("href", "?page=2")),
        ("house-0", lambda s: s.select_one(".pager__item--next").decompose()),
        ("house-0", lambda s: s.select_one("input[name=years_target_id]").__setitem__("value", "2024")),
        ("house-0", lambda s: s.select_one("input[name=name]").__setitem__("value", "Synthetic")),
        ("house-0", lambda s: s.select_one("select[name=party] option[selected]").__setitem__("value", "1")),
        (
            "house-0",
            lambda s: s.select_one("form").append(
                s.new_tag("input", attrs={"name": "unreviewed_filter", "value": "active-only"})
            ),
        ),
        ("house-0", lambda s: s.select_one("form").append(s.new_tag("label"))),
        ("house-0", lambda s: s.select_one("form").append(s.select_one("select[name=party]").__copy__())),
        ("senate-index", lambda s: s.select_one("input[name=chamber]").__setitem__("value", "1")),
        ("item-82-0", lambda s: s.select_one("select[name=vote] option[selected]").__setitem__("value", "right")),
        ("house-0", lambda s: s.select_one("tbody").clear()),
        ("house-index", lambda s: s.select_one("tbody").append(s.select_one("tbody tr").__copy__())),
        (
            "house-index",
            lambda s: s.select_one(".view-scorecard-key-votes").append(s.new_tag("nav", attrs={"class": "pager"})),
        ),
        ("house-0", lambda s: setattr(s.select_one(".c100 > span"), "string", "A+")),
        ("item-86-0", lambda s: setattr(s.select_one("td.views-field-position"), "string", "Present")),
        ("item-86-0", lambda s: setattr(s.select_one("main h1"), "string", "A different item")),
    ],
)
def test_changed_scope_duplicate_empty_or_unknown_shape_never_produces_partial_snapshot(name, operation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda b: edit(b, name, operation))


def test_duplicate_across_member_pages_refuses_instead_of_deduplicating():
    def change(b):
        b["house-1"] = b["house-1"].replace(b"P003", b"P001")

    with pytest.raises(ScorecardSourceError, match="duplicate native"):
        acquire(mutate=change)


def test_action_identity_disagreement_refuses_instead_of_joining_by_name():
    with pytest.raises(ScorecardSourceError, match="identity disagreement"):
        acquire(
            mutate=lambda b: b.__setitem__(
                "item-86-0", b["item-86-0"].replace(b"Rep. Synthetic Zeta", b"Rep. Different Zeta")
            )
        )


def test_comments_in_structural_containers_do_not_change_source_keys_or_values():
    original, _ = acquire()

    def change(b):
        edit(
            b,
            "house-0",
            lambda s: [
                n.append(Comment("Non-visible source comment"))
                for n in s.select(
                    ".view-content, tbody, tbody tr, thead, thead tr, nav.pager, nav.pager ul, nav.pager li, nav.pager a, nav.pager span"
                )
            ],
        )

    actual, _ = acquire(mutate=change)
    for name in original:
        if name == "scorecard_snapshots":
            continue

        def clean(rows):
            return [{k: v for k, v in r.items() if k != "snapshot_id"} for r in rows]

        assert clean(actual[name]) == clean(original[name])


@pytest.mark.parametrize(
    "options", [{"status": 404}, {"status": 403}, {"resolved": "https://other.invalid/"}, {"max_requests": 19}]
)
def test_transport_custody_or_budget_refusal_preserves_prior_scope(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_unsupported_selection_refuses_before_request():
    with pytest.raises(ScorecardSourceError, match="named qualified"):
        reader.acquire_scorecard(
            replace(reader.EDITION, year="2024"),
            ScorecardContext(lambda url: pytest.fail("unexpected request"), lambda r, stage: {}),
        )
    assert reader.list_scorecards(None) == (reader.EDITION,)


@pytest.mark.parametrize(
    "name,selector", [("house-1", "thead th"), ("house-1", ".block--cwafooter"), ("item-86-1", ".scorecard_vote p")]
)
def test_persistent_later_page_context_notes_refuse_instead_of_disappearing(name, selector):
    with pytest.raises(ScorecardSourceError, match="differs across source pages"):
        acquire(mutate=lambda b: edit(b, name, lambda s: s.select_one(selector).append(" New source exclusion.")))


def test_persistent_later_page_filter_context_refuses():
    with pytest.raises(ScorecardSourceError, match="differs across source pages"):
        acquire(
            mutate=lambda b: edit(
                b,
                "house-1",
                lambda s: s.select_one("input[name=name]").__setitem__("placeholder", "Only selected members"),
            )
        )


def test_complete_item_grid_headers_and_footer_are_source_located():
    tables, _ = acquire()
    context = json.loads(
        next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "item:86")["methodology_text"]
    )
    assert context["native_grid_context"]["source_path"] == ".view-scorecard-legislator-votes"
    assert context["native_grid_context"]["headers"][-1] == "Vote"
    assert context["native_grid_context"]["footer"]["source_path"] == ".block--cwafooter"
    assert "current and former" in context["native_grid_context"]["footer"]["text"]


def test_identical_full_item_scope_footer_note_is_retained_with_original_locator():
    def change(bodies):
        for name in ("item-86-0", "item-86-1"):
            edit(bodies, name, lambda s: s.select_one(".block--cwafooter").append(" Source-specific grid context."))

    tables, _ = acquire(mutate=change)
    context = json.loads(
        next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "item:86")["methodology_text"]
    )
    assert context["native_grid_context"]["footer"]["text"].endswith("Source-specific grid context.")
