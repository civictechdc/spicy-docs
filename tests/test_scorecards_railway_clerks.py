"""Bounded invented HTML; complete originals remain in the private qualification receipt."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import railway_clerks as rc
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def page(url, heading, content, *, department=False):
    wrapper = 'class="entry-content"' if department else 'class="text wysiwyg"'
    date = "<time>May 25, 2006</time>" if department else '<div class="entry-date">May 2, 2006</div>'
    return (
        '<html><head><link rel="canonical" href="' + url + '"><title>IAM migration host</title></head>'
        "<body><h1>" + heading + "</h1>" + date + "<div " + wrapper + ">" + content + "</div></body></html>"
    ).encode()


def cells(values):
    return "".join('<td data-native="keep">\n' + value + "\n</td>" for value in values)


def fixtures():
    headers = "<tr>" + cells(["", "1st Session", "Cumulative"]) + "</tr><tr><td></td></tr>"
    headers += "<tr>" + cells(rc.HEADERS) + "</tr>"
    marks = ["R", "W", "?", "+", "–", "I", "S", "P", "R", "W", "R"]
    rows = []
    for state in rc.STATES:
        rows.append('<tr bgcolor="#CCCCCC">' + cells([state] + [""] * 15) + "</tr>")
        for ordinal in (1, 2):
            rows.append("<tr>" + cells([f"Synthetic {state} {ordinal} (I)", *marks, "3", "2", "007", "021"]) + "</tr>")
    legend = "<table>" + "".join("<tr>" + cells(["·", line]) + "</tr>" for line in rc.LEGEND) + "</table>"
    grid = (
        '<p><img src="images/tcu/senatevotes_head.gif"></p><p>' + rc.TITLE + "</p><p>" + rc.CUMULATIVE + "</p>"
        "<p>Key to Votes:</p>" + legend + "<table>" + headers + "".join(rows) + "</table>"
        '<div class="sfsiaftrpstwpr">Share and Follow: unrelated links</div>'
    )
    caption_rows = []
    for ordinal in range(1, 12):
        caption_rows.append(
            "<tr><td><b>" + str(ordinal) + ".</b></td><td><p><u>Invented action " + str(ordinal) + " (S. J. Res 6)</u>"
            " –Using an invented explanation with S 27 and HR 10. On March 6, 2001 the motion was considered. "
            "<b>A vote against S. J. Res 6 is a right (R) vote.</b>"
            '<a href="relative-native?id=raw&amp;chamber=S">First original link</a>'
            '<a href="https://example.org/letter">Second original link</a></p></td></tr>'
        )
    captions = (
        '<p><img src="images/tcu/poitical_heading.gif"></p><p><img src="images/tcu/senatecaption_head.gif"></p>'
        "<p>THE FIRST SESSION OF THE 107<sup>TH</sup> CONGRESS</p><table>" + "".join(caption_rows) + "</table>"
    )
    identity = (
        "<p>TCU International President asks members to support the Responsible Citizens Political League (RCPL), "
        "which represents the interests of TCU members.</p>"
    )
    department = (
        "<p>Voting Records and Candidate Endorsements – TCU assesses votes during each session of Congress "
        "and develops the RCPL voting records for TCU members.</p>"
    )
    return {
        rc.GRID_URL: page(rc.GRID_URL, "US Senate Votes 1st Session", grid),
        rc.CAPTIONS_URL: page(rc.CAPTIONS_URL, "US Senate Captions", captions),
        rc.IDENTITY_URL: page(rc.IDENTITY_URL, "What is RCPL", identity),
        rc.DEPARTMENT_URL: page(rc.DEPARTMENT_URL, "About the Legislative Department", department, department=True),
    }


@pytest.fixture(autouse=True)
def bounded_population(monkeypatch):
    # Structural tests need only the endpoints; the receipt separately checks
    # the complete retained original against the production state sequence.
    monkeypatch.setattr(rc, "STATES", ("Alabama", "Wyoming"))


def context_for(bodies=None, *, replacement=None, status_at=None, final_url=None):
    bodies = fixtures() if bodies is None else bodies
    calls = []

    def fetch(url):
        ordinal = len(calls)
        calls.append(url)
        body = replacement[ordinal] if replacement and ordinal in replacement else bodies[url]
        return CapturedBodyResponse(
            url, final_url or url, 404 if ordinal == status_at else 200, "text/html", "2026-10-05T00:00:00Z", body
        )

    context = ScorecardContext(fetch, lambda *args, **kwargs: {"capture_id": str(uuid4())})
    return context, calls


def acquire(bodies=None, **options):
    context, calls = context_for(bodies, **options)
    return rc.acquire_scorecard(rc.EDITION, context), calls


def test_complete_grid_keeps_all_marks_literal_totals_and_source_contexts():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert calls == [rc.GRID_URL, rc.CAPTIONS_URL, rc.IDENTITY_URL, rc.DEPARTMENT_URL] * 2
    assert len(result.capture_ids) == 8
    assert len(result.tables["scorecard_members"]) == 4
    assert len(result.tables["scorecard_member_item_results"]) == 44
    assert len(result.tables["scorecard_member_ratings"]) == 16
    assert len(result.tables["scorecard_metrics"]) == 4
    assert {row["result_text"] for row in result.tables["scorecard_member_item_results"]} == rc.MARKS
    assert all(
        row["action_text"] is row["contribution_number"] is None
        for row in result.tables["scorecard_member_item_results"]
    )
    assert all(row["is_primary"] is row["value_unit_text"] is None for row in result.tables["scorecard_metrics"])
    assert not result.tables["scorecard_metric_items"] and not result.tables["scorecard_metric_components"]
    assert {row["value_text"] for row in result.tables["scorecard_member_ratings"]} == {"3", "2", "007", "021"}
    first = result.tables["scorecard_members"][0]
    source = json.loads(first["notes_text"])
    assert source["cells"][0]["literal_text"] == "\nSynthetic Alabama 1 (I)\n"
    assert source["cells"][0]["attributes"] == {"data-native": "keep"}
    assert source["state_source_path"].endswith("/tr[4]") and source["occurrence"] == "5"
    assert first["member_name"] == "Synthetic Alabama 1" and first["party"] == "I" and first["state"] == "Alabama"
    assert first["publisher_member_id"] is first["district"] is None and first["identifiers_json"] == "[]"
    assert "values" not in source and "member_name" not in source
    assert all(row["notes_text"] is None for row in result.tables["scorecard_member_ratings"])
    assert all(
        row["reason_text"] == next(line for line in rc.LEGEND if line.endswith(" = " + row["result_text"]))
        for row in result.tables["scorecard_member_item_results"]
    )
    context = next(row for row in result.tables["scorecard_methodologies"] if row["methodology_id"] == "grid-context")
    native = json.loads(context["methodology_text"])
    assert len(native["legend_rows"]) == len(rc.LEGEND)
    assert [row["cells"][0]["text"] for row in native["state_headers"]] == list(rc.STATES)
    assert native["grid_headers"][1]["cells"][0]["literal_text"] == ""
    assert native["displayed_cms_date_text"] == "May 2, 2006"


def test_migration_host_does_not_replace_the_source_time_publisher():
    result, _ = acquire()
    publisher, edition = result.tables["scorecard_publishers"][0], result.tables["scorecards"][0]
    assert (
        publisher["publisher_id"] == "railway_clerks" and publisher["name"] == edition["publisher_name_text"] == "TCU"
    )
    assert json.loads(publisher["aliases_json"]) == ["Responsible Citizens Political League", "RCPL"]
    assert publisher["source_url"] == rc.IDENTITY_URL
    assert edition["series_id"] == "rcpl" and edition["published_at_text"] is None
    assert edition["publisher_edition_key"] is None
    assert edition["year_text"] == "2001" and edition["session_text"] == "1"
    attribution = [
        row for row in result.tables["scorecard_methodologies"] if row["methodology_id"].startswith("publisher-")
    ]
    assert len(attribution) == 2
    assert all(json.loads(row["methodology_text"])["current_migration_host"] == "IAM Union" for row in attribution)


def test_caption_ordinals_multiple_citations_links_and_explicit_positions_survive():
    result, _ = acquire()
    items = result.tables["scorecard_items"]
    assert [item["publisher_item_id"] for item in items] == [str(n) for n in range(1, 12)]
    assert items[0]["title"] == "Invented action 1 (S. J. Res 6)"
    assert all(item["roll_number_text"] is item["amendment_citation_text"] is None for item in items)
    assert all(item["publisher_position_text"] == "A vote against S. J. Res 6 is a right (R) vote." for item in items)
    assert all(item["position_basis"] == "explicit" and item["position_source_path"] for item in items)
    refs = json.loads(items[0]["references_json"])
    assert [ref["citation_text"] for ref in refs] == [
        "S. J. Res 6",
        "S 27",
        "HR 10",
        "S. J. Res 6",
        "relative-native?id=raw&chamber=S",
        "https://example.org/letter",
    ]
    assert items[0]["bill_citation_text"] is None
    caption = next(row for row in result.tables["scorecard_methodologies"] if row["methodology_id"] == "caption:1")
    retained = json.loads(caption["methodology_text"])
    assert retained["cells"][0]["literal_text"] == "1." and len(retained["links"]) == 2
    assert 'href="relative-native?id=raw&amp;chamber=S"' in retained["cells"][1]["html"]


def test_same_display_name_keeps_distinct_source_member_occurrences():
    bodies = fixtures()
    bodies[rc.GRID_URL] = bodies[rc.GRID_URL].replace(b"Synthetic Alabama 2 (I)", b"Synthetic Alabama 1 (I)")
    result, _ = acquire(bodies)
    members = result.tables["scorecard_members"][:2]
    assert members[0]["member_name"] == members[1]["member_name"]
    assert members[0]["publisher_member_key"] != members[1]["publisher_member_key"]


@pytest.mark.parametrize("slot", range(8))
def test_failed_capture_refuses_the_whole_edition(slot):
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        acquire(status_at=slot)


@pytest.mark.parametrize("slot", range(8))
def test_empty_capture_is_not_an_empty_scorecard(slot):
    with pytest.raises(ScorecardSourceError, match="empty"):
        acquire(replacement={slot: b""})


@pytest.mark.parametrize(
    "url,old,new",
    [
        (rc.GRID_URL, "107th Congress, 1st Session", "107th Congress, 2nd Session"),
        (rc.GRID_URL, "Vote #11", "Vote #12"),
        (rc.GRID_URL, "Vote to support the RCPL position = R", "Vote to support IAM = R"),
        (rc.GRID_URL, '<td data-native="keep">\nAlabama\n</td>', '<td data-native="keep">\nUnknown State\n</td>'),
        (rc.GRID_URL, '<td data-native="keep">\n021\n</td>', ""),
        (rc.GRID_URL, '<td data-native="keep">\n3\n</td>', '<td data-native="keep">\n4\n</td>'),
        (rc.CAPTIONS_URL, "107<sup>TH</sup>", "108<sup>TH</sup>"),
        (rc.CAPTIONS_URL, "<b>11.</b>", "<b>10.</b>"),
        (rc.CAPTIONS_URL, "March 6, 2001", "March 6, 2002"),
        (rc.CAPTIONS_URL, "is a right (R) vote.", "is an unstated preferred vote."),
        (rc.IDENTITY_URL, "TCU International President", "IAM International President"),
        (rc.DEPARTMENT_URL, "RCPL voting records", "IAM ratings"),
    ],
)
def test_changed_scope_source_rows_and_attribution_refuse(url, old, new):
    bodies = fixtures()
    bodies[url] = bodies[url].replace(old.encode(), new.encode())
    with pytest.raises(ScorecardSourceError):
        acquire(bodies)


def test_invented_extra_authored_source_content_is_not_dropped():
    bodies = fixtures()
    bodies[rc.GRID_URL] = bodies[rc.GRID_URL].replace(b"<table>", b"<p>Unreviewed extra record</p><table>", 1)
    with pytest.raises(ScorecardSourceError, match="authored context"):
        acquire(bodies)


def test_changed_cumulative_total_on_reread_refuses_without_recalculating_it():
    bodies = fixtures()
    changed = bodies[rc.GRID_URL].replace(b"007", b"999")
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(bodies, replacement={4: changed})


def test_changed_caption_narrative_on_reread_refuses():
    bodies = fixtures()
    changed = bodies[rc.CAPTIONS_URL].replace(b"invented explanation", b"changed source explanation")
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(bodies, replacement={5: changed})


def test_listing_names_only_the_qualified_historical_senate_scope():
    context, calls = context_for()
    assert rc.list_scorecards(context) == (rc.EDITION,)
    assert not rc.EDITION.is_current
    assert calls == [rc.GRID_URL, rc.CAPTIONS_URL, rc.IDENTITY_URL, rc.DEPARTMENT_URL]


@pytest.mark.parametrize(
    "edition_id,chamber", [("107-1-house", "House"), ("107-2-house", "House"), ("108-2-senate", "Senate")]
)
def test_other_scopes_never_inherit_senate_completeness(edition_id, chamber):
    context, calls = context_for()
    with pytest.raises(ScorecardSourceError, match="only the qualified"):
        rc.acquire_scorecard(replace(rc.EDITION, edition_id=edition_id, chamber=chamber), context)
    assert calls == []


def test_unselected_final_url_refuses():
    with pytest.raises(ScorecardSourceError, match="outside the selected"):
        acquire(final_url="https://example.org/migrated-grid")
