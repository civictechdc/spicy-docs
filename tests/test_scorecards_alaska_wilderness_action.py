"""Synthetic native-sheet identity, period, signed values and full-source refusals."""

import csv
import io
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import alaska_wilderness_action as awa
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, key
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/alaska_wilderness_action"


@pytest.fixture(autouse=True)
def synthetic_source_bounds(monkeypatch):
    monkeypatch.setattr(awa, "REVIEWED_ROWS", 3)
    monkeypatch.setattr(awa, "REVIEWED_FLAGS", {"House": 1, "Senate": 1, "": 1})
    monkeypatch.setattr(awa, "RENDERER_SHA256", sha256((FIXTURE / "renderer.js").read_bytes()).hexdigest())


def csv_body(rows=None):
    rows = rows or [
        list(awa.HEADERS),
        ["Example Senator", "D", "Oregon", "117%", "Senate", "1040", "Oregon", "202-555-0100", "", "", ""],
        ["Example House", "R", "Wyoming", "-7%", "House", "791", "WY01", "202-555-0101", "", "", ""],
        ["Example Native Blank", "R", "Wyoming", "0%", "", "", "WY01", "", "", "", ""],
    ]
    output = io.StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerows(rows)
    # The real gviz source reaches CSV EOF without a final newline.
    return output.getvalue().rstrip("\n").encode()


def bodies():
    return {
        awa.AUTHORITY: (FIXTURE / "authority.html").read_bytes(),
        awa.RENDERER: (FIXTURE / "renderer.js").read_bytes(),
        awa.TITLE: (FIXTURE / "title.html").read_bytes(),
        awa.CSV: csv_body(),
    }


def acquire(*, initial=None, reread=None, response_change=None, max_requests=8, max_bytes=1024**2):
    first = bodies()
    if initial:
        initial(first)
    second = dict(first)
    if reread:
        reread(second)
    seen, captures = set(), []

    def fetch(url):
        values = second if url in seen else first
        seen.add(url)
        media = "text/csv" if url == awa.CSV else "text/javascript" if url == awa.RENDERER else "text/html"
        response = CapturedBodyResponse(url, url, 200, media, "2026-10-05T00:00:00Z", values[url])
        return response_change(response) if response_change else response

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    result = awa.acquire_scorecard(
        awa.EDITION, ScorecardContext(fetch, capture, max_requests=max_requests, max_bytes=max_bytes)
    )
    return result.tables, captures


def edit(values, url, operation):
    tree = BeautifulSoup(values[url], "html.parser")
    operation(tree)
    values[url] = str(tree).encode()


def csv_edit(values, operation):
    rows = list(csv.reader(io.StringIO(values[awa.CSV].decode())))
    operation(rows)
    values[awa.CSV] = csv_body(rows)


def test_complete_native_sheet_preserves_signed_scores_blank_flags_and_every_cell():
    tables, captures = acquire()
    assert len(captures) == 8
    assert len(tables["scorecard_members"]) == len(tables["scorecard_member_ratings"]) == 3
    assert len(tables["scorecard_metrics"]) == 1 and len(tables["scorecard_methodologies"]) == 4
    ratings = tables["scorecard_member_ratings"]
    assert [(r["value_text"], r["value_number"]) for r in ratings] == [("117%", "117"), ("-7%", "-7"), ("0%", "0")]
    assert tables["scorecard_metrics"][0]["name"] == "SCOREGOESHERE"
    assert tables["scorecard_metrics"][0]["period_text"] is None
    assert tables["scorecard_metrics"][0]["is_primary"] is None
    assert not tables["scorecard_items"] and not tables["scorecard_member_item_results"]
    assert not tables["scorecard_metric_items"] and not tables["scorecard_metric_components"]
    card = tables["scorecards"][0]
    assert all(
        card[field] is None
        for field in ["year_text", "congress_text", "session_text", "timespan_text", "published_at_text"]
    )
    blank = tables["scorecard_members"][-1]
    assert blank["chamber_text"] == blank["publisher_member_id"] == ""
    assert blank["identifiers_json"] == "[]"
    assert blank["publisher_member_key"] == key(
        "native-name-state-district-v1", "Example Native Blank", "Wyoming", "WY01"
    )
    first = tables["scorecard_members"][0]
    assert first["district"] == "Oregon" and first["chamber_text"] == "Senate"
    assert json.loads(first["identifiers_json"]) == [{"scheme": "alaska_wilderness_action_sheet_uid", "value": "1040"}]
    notes = json.loads(blank["notes_text"])
    assert len(notes["headers"]) == len(notes["native_values"]) == len(notes["field_paths"]) == 11
    assert notes["native_values"][4:] == ["", "", "WY01", "", "", "", ""]
    assert notes["field_paths"][-1] == "csv:record=4;column=11"
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    context = json.loads(tables["scorecard_methodologies"][0]["methodology_text"])
    assert context["archived_offering_label"] == "2016 National Congressional Scorecard"
    assert "separate" in context["sheet_period_disclosure"]
    assert "Synthetic identity context." in context["regions"][3]["text"]


@pytest.mark.parametrize("when", ["initial", "reread"])
@pytest.mark.parametrize(
    "operation",
    [
        lambda rows: rows.pop(),
        lambda rows: rows.append(rows[1].copy()),
        lambda rows: rows[1].__setitem__(5, "791"),
        lambda rows: rows[1].__setitem__(8, "New source note"),
        lambda rows: rows[0].__setitem__(3, "2016 Annual Score"),
        lambda rows: rows[1].__setitem__(4, ""),
        lambda rows: rows[1].__setitem__(3, "A+"),
        lambda rows: rows[1].__setitem__(5, "official-id-inferred"),
        lambda rows: rows[1].__setitem__(0, ""),
        lambda rows: rows[1].append("Extra undisclosed column"),
    ],
)
def test_changed_partial_csv_or_unknown_columns_refuse_whole_scope(when, operation):
    with pytest.raises(ScorecardSourceError):
        acquire(**{when: lambda b: csv_edit(b, operation)})


@pytest.mark.parametrize("when", ["initial", "reread"])
@pytest.mark.parametrize(
    "url,selector,operation",
    [
        (awa.AUTHORITY, ".entry-content a", lambda h, n: n.__setitem__("href", "https://example.org/other.pdf")),
        (awa.AUTHORITY, "#text-3 .textwidget", lambda h, n: setattr(n, "string", "Alaska Wilderness League only")),
        (awa.AUTHORITY, "#post-41", lambda h, n: n.append("New source score exclusion")),
        (awa.AUTHORITY, "footer.row", lambda h, n: n.append("New source score exclusion")),
        (awa.TITLE, "#doc-title", lambda h, n: n.append("2016")),
        (awa.TITLE, "#top-bar", lambda h, n: n.append("New score note")),
        (awa.TITLE, "body", lambda h, n: n.append("New score note")),
        (awa.TITLE, "#sheets-viewport", lambda h, n: n.append("New score note")),
    ],
)
def test_source_identity_selection_and_structural_notes_refuse(when, url, selector, operation):
    with pytest.raises(ScorecardSourceError):
        acquire(**{when: lambda b: edit(b, url, lambda h: operation(h, h.select_one(selector)))})


@pytest.mark.parametrize(
    "url,operation",
    [
        (awa.AUTHORITY, lambda h: h.select_one(".entry-content p").append("Added original methodology note")),
        (awa.AUTHORITY, lambda h: h.select_one("#post-41 > header").__setitem__("title", "Source exclusion")),
        (awa.AUTHORITY, lambda h: h.select_one("#post-41 > footer p").append("Source exclusion")),
        (awa.TITLE, lambda h: h.select_one("#doc-title").__setitem__("title", "Source exclusion")),
    ],
)
def test_all_retained_original_context_must_agree_on_reread(url, operation):
    with pytest.raises(ScorecardSourceError):
        acquire(reread=lambda b: edit(b, url, operation))


def test_every_native_csv_field_must_agree_on_reread():
    for index in range(8):

        def change(rows, field=index):
            rows[1][field] = {3: "116%", 4: "House", 5: "123"}.get(field, rows[1][field] + " changed")
            if field == 4:
                rows[2][field] = "Senate"

        with pytest.raises(ScorecardSourceError):
            acquire(reread=lambda b: csv_edit(b, change))


def test_selected_renderer_body_change_refuses_before_rows():
    with pytest.raises(ScorecardSourceError):
        acquire(initial=lambda b: b.__setitem__(awa.RENDERER, b[awa.RENDERER] + b"// New filtering"))


@pytest.mark.parametrize(
    "transform",
    [
        lambda r: replace(r, status_code=404),
        lambda r: replace(r, status_code=403),
        lambda r: replace(r, status_code=429),
        lambda r: replace(r, status_code=502),
        lambda r: replace(r, body=b""),
        lambda r: replace(r, body=r.body[:100]),
        lambda r: replace(r, body=b"<html>Challenge</html>"),
        lambda r: replace(r, content_type="application/json"),
        lambda r: replace(r, resolved_url="https://example.org/unrelated"),
        lambda r: replace(r, requested_url=r.requested_url + "&filtered=1"),
    ],
)
def test_error_answers_never_become_zero_members(transform):
    with pytest.raises(ScorecardSourceError):
        acquire(response_change=transform)


@pytest.mark.parametrize("limits", [{"max_requests": 7}, {"max_bytes": 100}])
def test_existing_shared_acquisition_limits(limits):
    with pytest.raises(ScorecardSourceError):
        acquire(**limits)


def test_source_comments_are_not_visible_notes_and_csv_eof_does_not_require_newline():
    tables, _ = acquire(
        initial=lambda b: edit(
            b, awa.AUTHORITY, lambda h: h.select_one("#post-41").append(Comment("Synthetic invisible comment"))
        )
    )
    assert len(tables["scorecard_members"]) == 3


def test_named_sheet_is_not_an_exhaustive_year_catalog():
    assert awa.list_scorecards(None) == (awa.EDITION,)
    with pytest.raises(ScorecardSourceError):
        awa.acquire_scorecard(replace(awa.EDITION, year="2016"), None)


def test_missing_uid_identity_survives_native_row_sorting_with_actual_locators():
    original, _ = acquire()
    reordered, _ = acquire(initial=lambda b: csv_edit(b, lambda rows: rows.insert(1, rows.pop())))
    before = {r["member_name"]: r for r in original["scorecard_members"]}
    after = {r["member_name"]: r for r in reordered["scorecard_members"]}
    assert {name: r["publisher_member_key"] for name, r in before.items()} == {
        name: r["publisher_member_key"] for name, r in after.items()
    }
    blank = "Example Native Blank"
    assert before[blank]["publisher_member_key"] == key("native-name-state-district-v1", blank, "Wyoming", "WY01")
    assert before[blank]["source_path"] == "csv:record=4"
    assert after[blank]["source_path"] == "csv:record=2"
    assert after[blank]["publisher_member_id"] == "" and after[blank]["identifiers_json"] == "[]"
    assert json.loads(after[blank]["notes_text"])["field_paths"][0] == "csv:record=2;column=1"
    assert sorted((r["publisher_member_key"], r["value_text"]) for r in original["scorecard_member_ratings"]) == sorted(
        (r["publisher_member_key"], r["value_text"]) for r in reordered["scorecard_member_ratings"]
    )


@pytest.mark.parametrize("when", ["initial", "reread"])
def test_missing_uid_tuple_ambiguity_refuses_even_when_other_occurrence_has_uid(when):
    def duplicate(rows):
        for column in (0, 2, 6):
            rows[2][column] = rows[3][column]

    with pytest.raises(ScorecardSourceError):
        acquire(**{when: lambda b: csv_edit(b, duplicate)})


def test_missing_uid_tuple_remains_literal_without_name_normalization():
    def spelling(rows):
        rows[3][0] = "Example: M. Native  Blank"
        rows[3][2] = "Native State"
        rows[3][6] = "X:01"

    tables, _ = acquire(initial=lambda b: csv_edit(b, spelling))
    assert tables["scorecard_members"][-1]["publisher_member_key"] == key(
        "native-name-state-district-v1", "Example: M. Native  Blank", "Native State", "X:01"
    )


@pytest.mark.parametrize("when", ["initial", "reread"])
@pytest.mark.parametrize(
    "operation",
    [
        lambda h, n: n.insert(0, "Synthetic source exclusion"),
        lambda h, n: n.insert(0, BeautifulSoup("<p>Synthetic source exclusion</p>", "html.parser").p),
        lambda h, n: n.__setitem__("title", "Synthetic source exclusion"),
        lambda h, n: n.__setitem__("data-eligibility", "Synthetic source exclusion"),
        lambda h, n: n.select_one(".textwidget").extract(),
    ],
)
def test_original_sheet_wrapper_notes_attributes_or_structure_refuse(when, operation):
    with pytest.raises(ScorecardSourceError):
        acquire(**{when: lambda b: edit(b, awa.AUTHORITY, lambda h: operation(h, h.select_one("#text-5")))})


def test_complete_original_sheet_wrapper_is_retained_with_source_locator_and_comments_allowed():
    tables, _ = acquire(
        initial=lambda b: edit(b, awa.AUTHORITY, lambda h: h.select_one("#text-5").append(Comment("Not visible")))
    )
    context = json.loads(tables["scorecard_methodologies"][0]["methodology_text"])
    wrapper = next(r for r in context["regions"] if r["source_path"] == "#text-5")
    assert '<article class="large-12 columns widget widget_text" id="text-5">' in wrapper["html"]
    assert "<!--Not visible-->" in wrapper["html"] and "Not visible" not in wrapper["text"]
    assert 'class="textwidget"' in wrapper["html"]
