"""Bounded synthetic archived-original state tables; no publisher bytes."""

import json
from dataclasses import replace
from html import escape
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import national_farmers_union as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def page(*, name="Rep. Ada Example, (RD)", score="33.3%", action="Voted For", color="color: #ff0000;", groups=2):
    sections = []
    for state in ("First State", "Second State")[:groups]:
        rows = []
        for chamber, header in reader.HEADERS.items():
            rows.append("<tr>" + "".join(f"<th>{escape(c)}</th>" for c in header) + "</tr>")
            label = "Sen. Sam Sample, (R-CO) – 0.333%" if chamber == "Senate" else name
            values = [label, action, "Not Voting", "Voting Against", score]
            cells = [f"<td>{escape(values[0])}</td>"]
            for value in values[1:4]:
                cells.append(f'<td><span style="{color}">{escape(value)}</span></td>')
            cells.append(f"<td>{escape(values[-1])}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        sections.append(
            f'<div class="su-spoiler"><div class="su-spoiler-title">{state}</div><div class="su-spoiler-content"><table><tbody>{"".join(rows)}</tbody></table></div></div>'
        )
    return (
        '<title>2016 Congressional Scorecard - National Farmers Union</title><div class="entry-content">'
        "<h3>2016 Congressional Scorecard</h3><h4>Click on a state to learn how congress members</h4>"
        "<h4>voted on NFU’s most important issues.</h4>" + "".join(sections) + "</div>"
    ).encode()


def setup(monkeypatch, *, body=None, end=None, status=200):
    monkeypatch.setattr(reader, "POPULATIONS", (("First State", 1, 1), ("Second State", 1, 1)))
    body = page() if body is None else body
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(
            url, url, status, "text/html", "2026-10-04T00:00:00Z", end if end is not None and len(calls) == 2 else body
        )

    return ScorecardContext(fetch, lambda response, stage: {"capture_id": str(uuid4())}), calls


def acquire(monkeypatch, **kwargs):
    context, _ = setup(monkeypatch, **kwargs)
    return reader.acquire_scorecard(reader.EDITION, context)


def test_exact_native_values_colors_and_contexts_survive(monkeypatch):
    result = acquire(monkeypatch)
    assert len(result.tables["scorecard_members"]) == 4
    assert len(result.tables["scorecard_member_item_results"]) == 12
    assert len(result.tables["scorecard_metrics"]) == 2
    assert len(result.tables["scorecard_items"]) == 6
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["33.3%"] * 4
    assert [r["value_number"] for r in result.tables["scorecard_member_ratings"]] == ["33.3"] * 4
    member = result.tables["scorecard_members"][0]
    assert member["member_name"] == "Sam Sample"
    assert member["party"] == "R-CO"
    assert member["state"] == "First State"
    assert "0.333%" in json.loads(member["notes_text"])["native_member_label"]
    assert json.loads(member["notes_text"])["native_action_styles"] == ["color: #ff0000;"] * 3
    actions = result.tables["scorecard_member_item_results"]
    assert [r["action_text"] for r in actions[:3]] == ["Voted For", "Not Voting", "Voting Against"]
    assert all(r["contribution_number"] is None and r["counts_toward_metric"] is None for r in actions)
    assert all(
        r["publisher_position_text"] is None and r["position_basis"] == "absent"
        for r in result.tables["scorecard_items"]
    )
    assert all(
        r["roll_number_text"] is None and r["bill_citation_text"] is None and r["publisher_item_id"] is None
        for r in result.tables["scorecard_items"]
    )
    assert all(r["weight_number"] is None for r in result.tables["scorecard_metric_items"])
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"]) == {}


def test_placeholder_and_repeated_source_names_remain_distinct(monkeypatch):
    result = acquire(monkeypatch, body=page(name="Name", score="66%"))
    members = result.tables["scorecard_members"]
    unnamed = [r for r in members if r["member_name"] == "Name"]
    assert len(unnamed) == 2
    assert len({r["publisher_member_key"] for r in members}) == 4
    assert all(r["party"] is None and r["publisher_member_id"] is None and r["district"] is None for r in unnamed)
    assert all(r["value_text"] == "66%" for r in result.tables["scorecard_member_ratings"])


def test_stable_source_ids_and_exact_archival_custody(monkeypatch):
    first = acquire(monkeypatch)
    second = acquire(monkeypatch)
    assert [r["publisher_member_key"] for r in first.tables["scorecard_members"]] == [
        r["publisher_member_key"] for r in second.tables["scorecard_members"]
    ]
    assert first.snapshot_id != second.snapshot_id
    assert all(r["source_url"] == reader.ARCHIVE for rows in first.tables.values() for r in rows)
    metadata = json.loads(first.tables["scorecard_methodologies"][0]["methodology_text"])
    assert metadata["original_source_url"] == reader.ORIGINAL
    assert metadata["archival_capture_timestamp"] == reader.ARCHIVE_TIMESTAMP


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html>not a scorecard</html>",
        page(groups=1),
        page(action="Yea"),
        page(score="unknown"),
        page(color="color: #123456;"),
    ],
)
def test_incomplete_or_unreviewed_native_shapes_refuse(monkeypatch, body):
    with pytest.raises(ScorecardSourceError, match="complete reviewed|source is empty"):
        acquire(monkeypatch, body=body)


@pytest.mark.parametrize(
    "fault", ["missing-row", "duplicate-group", "header", "unexpected-table", "member-label", "title"]
)
def test_structural_layout_drift_refuses(monkeypatch, fault):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(page(), "html.parser")
    if fault == "missing-row":
        soup.select("table tr")[1].decompose()
    elif fault == "duplicate-group":
        soup.select(".su-spoiler-title")[1].string = "First State"
    elif fault == "header":
        soup.select("th")[1].string = "Different source vote"
    elif fault == "unexpected-table":
        area = soup.select_one(".entry-content")
        assert area is not None
        area.append(BeautifulSoup("<table></table>", "html.parser"))
    elif fault == "member-label":
        soup.select("td")[0].string = ""
    else:
        heading = soup.find("h3")
        assert heading is not None
        heading.string = "2018 Congressional Scorecard"
    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        acquire(monkeypatch, body=str(soup).encode())


@pytest.mark.parametrize(
    "change", [{"name": "Rep. Different Name, (RD)"}, {"score": "100%"}, {"color": "color: #339966;"}]
)
def test_native_reread_changes_refuse_before_replacement(monkeypatch, change):
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(monkeypatch, end=page(**change))


@pytest.mark.parametrize("status", [404, 500])
def test_failed_archive_response_is_not_zero_scorecards(monkeypatch, status):
    context, _ = setup(monkeypatch, status=status)
    with pytest.raises(ScorecardSourceError):
        reader.list_scorecards(context)


def test_unknown_edition_refuses_before_http(monkeypatch):
    context, calls = setup(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="outside"):
        reader.acquire_scorecard(replace(reader.EDITION, year="2018"), context)
    assert calls == []


def test_listing_validates_complete_archived_original(monkeypatch):
    context, calls = setup(monkeypatch)
    assert reader.list_scorecards(context) == (reader.EDITION,)
    assert calls == [reader.ARCHIVE]


def malformed_oklahoma():
    from copy import deepcopy

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(page(), "html.parser")
    soup.select(".su-spoiler-title")[0].string = "Oklahoma"
    header = soup.select_one("tr")
    assert header is not None
    header.select("th")[2].string = "Thune Estate"
    split = soup.new_tag("th")
    split.string = "Tax Amendment"
    header.select("th")[2].insert_after(split)
    member_row = soup.select("tr")[1]
    second = soup.new_tag("p")
    second.string = "Sen. Original Second, (R)"
    cells = [deepcopy(cell) for cell in member_row.select("td")[1:]]
    member_row.append(second)
    for cell in cells:
        member_row.append(cell)
    return soup


def test_combined_row_preserves_second_explicit_member_without_inventing_alignment(monkeypatch):
    context, _ = setup(monkeypatch, body=str(malformed_oklahoma()).encode())
    monkeypatch.setattr(reader, "POPULATIONS", (("Oklahoma", 2, 1), ("Second State", 1, 1)))
    result = reader.acquire_scorecard(reader.EDITION, context)
    members = result.tables["scorecard_members"]
    assert len(members) == 5
    second = next(member for member in members if member["member_name"] == "Original Second")
    notes = json.loads(second["notes_text"])
    assert second["source_path"].endswith("/tr[1]/p[0]")
    assert notes["native_cells"] == ["Sen. Original Second, (R)", "Voted For", "Not Voting", "Voting Against", "33.3%"]
    assert notes["native_header_cells"] == list(reader.OKLAHOMA_HEADER)
    assert notes["item_alignment_qualified"] is False
    assert len(result.tables["scorecard_member_ratings"]) == 5
    assert len(result.tables["scorecard_member_item_results"]) == 9
    assert not any(
        row["publisher_member_key"] == second["publisher_member_key"]
        for row in result.tables["scorecard_member_item_results"]
    )
    assert next(
        row
        for row in result.tables["scorecard_member_ratings"]
        if row["publisher_member_key"] == second["publisher_member_key"]
    )["source_path"].endswith("/td[8]")
    headers = [json.loads(row["methodology_text"]) for row in result.tables["scorecard_methodologies"][2:]]
    assert headers[0]["native_header_cells"] == list(reader.OKLAHOMA_HEADER)


def test_changed_combined_member_shape_refuses_instead_of_dropping_it(monkeypatch):
    soup = malformed_oklahoma()
    paragraph = soup.select("tr")[1].find("p")
    assert paragraph is not None
    paragraph.decompose()
    context, _ = setup(monkeypatch, body=str(soup).encode())
    monkeypatch.setattr(reader, "POPULATIONS", (("Oklahoma", 2, 1), ("Second State", 1, 1)))
    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        reader.acquire_scorecard(reader.EDITION, context)
