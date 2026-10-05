"""Synthetic CQ native-table completeness, literal cells, notes and drift boundaries."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import congressional_quarterly as cq
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/congressional_quarterly/table.html"


@pytest.fixture(autouse=True)
def bounded_population(monkeypatch):
    house = {"ALABAMA": 2, "NORTH DAKOTA": 1, "NORTHERN MARIANAS": 1, "WASHINGTON": 1}
    monkeypatch.setattr(
        cq, "REVIEWED_STATE_COUNTS", {i: house if i in {"547", "553"} else {"ALABAMA": 3} for i in cq.HEADINGS}
    )
    monkeypatch.setattr(cq, "GROUP_EXCEPTIONS", {"553": {4: "NORTH DAKOTA", 6: "NORTHERN MARIANAS"}})


def bodies(kind):
    output = {}
    for chamber, identifier in cq.KINDS[kind].items():
        definitions = cq.DEFINITIONS[kind]
        chatter = "<br/>".join(
            "<strong>" + label + "</strong> Synthetic definition " + str(n) + "." for n, label in enumerate(definitions)
        )
        chatter += "<br/><strong>KEY: Republicans</strong> Democrats" + (
            " <em>independents</em>" if chamber == "Senate" else ""
        )
        meta = {
            "table_id": identifier,
            "headline": cq.HEADINGS[identifier],
            "columns": "4",
            "visible": "t",
            "sortable": "f",
            "wrapper": "cq",
            "chatter": chatter,
            "source": "Source: Synthetic CQ vote study",
            "footnotes": "*Synthetic procedural exception",
            "created_on": "2026-03-06",
            "published_on": None,
            "notes": "Literal synthetic publication note",
        }
        rows = []
        states = cq.REVIEWED_STATE_COUNTS[identifier]
        for state, count in states.items():
            group_class = (
                "" if identifier == "553" and state in {"NORTH DAKOTA", "NORTHERN MARIANAS"} else "bolded shaded"
            )
            rows.append(
                '<tr class="'
                + group_class
                + '"><td class="">'
                + state
                + "</td>"
                + '<td class="centered"></td>' * 3
                + "</tr>"
            )
            for ordinal in range(count):
                name = "Example " + state.title() + (" Alpha" if ordinal == 0 else " Beta")
                if chamber == "Senate" and ordinal == 2:
                    name = "<em>Example Independent</em>"
                elif ordinal == 0:
                    name = "<strong>" + name + "</strong>"
                if chamber == "House":
                    name = ("AL" if state == "NORTH DAKOTA" else str(ordinal + 1)) + "&nbsp;&nbsp;" + name
                if identifier == "553" and state == "WASHINGTON":
                    name, values = "3&nbsp;&nbsp;Gluesenkamp PГrez, Synthetic", ["", "", ""]
                elif identifier == "547" and state == "NORTHERN MARIANAS":
                    values = ["--", "--", "0"]
                else:
                    values = ["361", "350", "97"] if kind == "participation" else ["4", "98", "99"]
                rows.append(
                    '<tr class=""><td class="">'
                    + name
                    + "</td>"
                    + "".join('<td class="centered">' + v + "</td>" for v in values)
                    + "</tr>"
                )
        extras = '<p class="footnotes">' + meta["footnotes"] + "</p>" if identifier == "548" else ""
        extras += '<p class="source">' + meta["source"] + "</p>" if kind == "presidential-support" else ""
        native = (
            FIXTURE.read_text()
            .replace("METADATA", json.dumps(meta))
            .replace("HEADING", cq.HEADINGS[identifier])
            .replace("CHATTER", chatter)
            .replace("IDENTIFIER", identifier)
            .replace(
                "HEADERS",
                "".join(
                    '<th class="col' + str(n) + '">' + h + "</th>" for n, h in enumerate(cq.HEADERS[identifier], 1)
                ),
            )
            .replace("ROWS", "".join(rows))
            .replace("EXTRAS", extras)
        )
        output[cq.ORIGIN + identifier] = native.encode()
    return output


def acquire(kind="participation", *, mutate=None, reread=None, response_change=None, max_requests=4, max_bytes=1024**2):
    initial = bodies(kind)
    if mutate:
        mutate(initial)
    repeated = dict(initial)
    if reread:
        reread(repeated)
    seen, captures = set(), []

    def fetch(url):
        selected = repeated if url in seen else initial
        seen.add(url)
        response = CapturedBodyResponse(
            url, url, 200, "text/html; charset=utf-8", "2026-10-05T00:00:00Z", selected[url]
        )
        return response_change(response) if response_change else response

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    result = cq.acquire_scorecard(
        cq.edition(kind), ScorecardContext(fetch, capture, max_requests=max_requests, max_bytes=max_bytes)
    )
    return result.tables, captures


def edit(values, operation, *, identifier="553"):
    url = cq.ORIGIN + identifier
    tree = BeautifulSoup(values[url], "html.parser")
    operation(tree)
    values[url] = str(tree).encode()


@pytest.mark.parametrize("kind", cq.KINDS)
def test_complete_named_tables_keep_every_metric_and_native_identity(kind):
    tables, captures = acquire(kind)
    assert len(captures) == 4
    assert len(tables["scorecard_members"]) == 8
    assert len(tables["scorecard_member_ratings"]) == 24
    assert len(tables["scorecard_metrics"]) == 6 and len(tables["scorecard_methodologies"]) == 2
    assert not tables["scorecard_items"] and not tables["scorecard_member_item_results"]
    assert not tables["scorecard_metric_items"]
    assert all(m["is_primary"] is None and m["scale_text"] is None for m in tables["scorecard_metrics"])
    assert all(m["publisher_member_id"] is None and m["identifiers_json"] == "[]" for m in tables["scorecard_members"])
    assert {m["party"] for m in tables["scorecard_members"]} == {"Republicans", "Democrats", "independents"}
    assert tables["scorecards"][0]["year_text"] == "2025"
    assert tables["scorecards"][0]["congress_text"] is None and tables["scorecards"][0]["session_text"] is None
    assert tables["scorecards"][0]["published_at_text"] is None
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    methods = [json.loads(m["methodology_text"]) for m in tables["scorecard_methodologies"]]
    assert all(m["metadata"]["created_on"] == "2026-03-06" for m in methods)
    assert all("All Rights Reserved." in m["footer"]["text"] for m in methods)
    assert all(m["metadata"]["notes"] == "Literal synthetic publication note" for m in methods)
    if kind == "participation":
        member = next(m for m in tables["scorecard_members"] if "PГrez" in m["member_name"])
        blank = [
            r for r in tables["scorecard_member_ratings"] if r["publisher_member_key"] == member["publisher_member_key"]
        ]
        assert len(blank) == 3 and all(r["value_text"] == "" and r["value_number"] is None for r in blank)
        assert sum(m["value_unit_text"] == "votes" for m in tables["scorecard_metrics"]) == 4
        assert [s["label"] for s in methods[0]["states"]][1:3] == ["NORTH DAKOTA", "NORTHERN MARIANAS"]
    else:
        assert (
            sum(r["value_text"] == "--" and r["value_number"] is None for r in tables["scorecard_member_ratings"]) == 2
        )
        assert {m["value_unit_text"] for m in tables["scorecard_metrics"]} == {"percent"}
        assert methods[1]["extra_context"][0]["text"] == "*Synthetic procedural exception"


@pytest.mark.parametrize("stage", ["initial", "reread"])
@pytest.mark.parametrize(
    "operation",
    [
        lambda h: h.select_one("tbody > tr:last-child").decompose(),
        lambda h: h.select_one("tbody").append(h.select_one("tbody > tr:nth-of-type(2)").__copy__()),
        lambda h: h.select_one("tbody > tr").append("Source exclusion note"),
        lambda h: h.select_one("thead").append("Source exclusion note"),
        lambda h: h.select_one("thead > tr").__setitem__("title", "Source exclusion note"),
        lambda h: h.select_one("tbody > tr:nth-of-type(2)").__setitem__("data-note", "Source note"),
        lambda h: h.select_one("#tableToolContainer").append("Source exclusion note"),
        lambda h: h.select_one("#contentArea").append("Source exclusion note"),
        lambda h: h.select_one("#bigWhiteBoxWrapper").append(h.new_tag("p")),
        lambda h: h.select_one("table").append(h.new_tag("tfoot")),
        lambda h: h.select_one("table").__setitem__("data-next-page", "2"),
        lambda h: h.select_one("tbody > tr:nth-of-type(4)").__setitem__("class", "bolded shaded"),
        lambda h: h.select_one("tbody > tr:nth-of-type(9)").__setitem__("class", "bolded shaded"),
        lambda h: h.select_one("td.centered").__setitem__("colspan", "2"),
        lambda h: h.select_one("p").append(h.new_tag("a", href="https://example.org/notes")),
    ],
)
def test_structural_notes_partial_population_and_group_misclassification_refuse(stage, operation):
    options = {"mutate" if stage == "initial" else "reread": lambda b: edit(b, operation)}
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


@pytest.mark.parametrize(
    "operation",
    [
        lambda h: h.select_one("tbody > tr:nth-of-type(2) > td:nth-of-type(2)").__setattr__("string", "96"),
        lambda h: h.select_one("tbody > tr:nth-of-type(2) > td:nth-of-type(1) > strong").__setattr__(
            "string", "Changed name"
        ),
        lambda h: h.select_one("#Wrapperfooter").append("New source exclusion"),
        lambda h: h.select_one("#contentArea > script").__setattr__("string", "// new filter"),
        lambda h: h.select_one("script").__setattr__(
            "string",
            h.select_one("script").string.replace("Literal synthetic publication note", "Updated explanatory note"),
        ),
    ],
)
def test_full_native_values_and_context_reread_must_agree(operation):
    with pytest.raises(ScorecardSourceError):
        acquire(reread=lambda b: edit(b, operation))


def test_definitions_and_footnote_changed_only_on_reread_refuse():
    def change(values):
        url = cq.ORIGIN + "548"
        values[url] = values[url].replace(b"Synthetic procedural exception", b"Changed procedural exception")

    with pytest.raises(ScorecardSourceError):
        acquire("presidential-support", reread=change)


@pytest.mark.parametrize(
    "transform",
    [
        lambda r: replace(r, status_code=404),
        lambda r: replace(r, status_code=403),
        lambda r: replace(r, status_code=502),
        lambda r: replace(r, body=b""),
        lambda r: replace(r, body=b"<html>Challenge</html>"),
        lambda r: replace(r, body=r.body[:-32]),
        lambda r: replace(r, content_type="application/json"),
        lambda r: replace(r, resolved_url="https://example.org/table"),
        lambda r: replace(r, resolved_url=r.resolved_url + "&filtered=1"),
        lambda r: replace(r, requested_url=r.requested_url + "&filtered=1"),
    ],
)
def test_failed_source_never_becomes_empty_success(transform):
    with pytest.raises(ScorecardSourceError):
        acquire(response_change=transform)


@pytest.mark.parametrize("options", [{"max_requests": 3}, {"max_bytes": 100}])
def test_shared_request_and_byte_bounds(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_comments_and_whitespace_in_structure_do_not_become_member_rows():
    before, _ = acquire()
    after, _ = acquire(
        mutate=lambda b: edit(b, lambda h: h.select_one("tbody").insert(0, Comment("synthetic comment")))
    )
    assert [dict(r, snapshot_id=None) for r in before["scorecard_members"]] == [
        dict(r, snapshot_id=None) for r in after["scorecard_members"]
    ]


def test_named_selection_is_not_a_publisher_wide_catalogue():
    assert tuple(e.edition_id for e in cq.list_scorecards(None)) == (
        "2025-presidential-support-native-tables",
        "2025-participation-native-tables",
    )
    with pytest.raises(ScorecardSourceError):
        cq.edition("perfect-attendance-subset")
    with pytest.raises(ScorecardSourceError):
        cq.acquire_scorecard(replace(cq.edition("participation"), year="2026"), None)
