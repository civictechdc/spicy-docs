"""Source continuation, legend conflicts and literal legacy Chamber values."""

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import us_chamber_legacy_html as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards/us_chamber_legacy_html"


def acquire(year="2008", *, mutation=None, repeat=None, status=200, resolved=None):
    first = {ch: (FIXTURES / (year + "-" + ch + ".html")).read_bytes() for ch in ("house", "senate")}
    if mutation:
        mutation(first)
    second = first.copy()
    if repeat:
        repeat(second)
    pending = {reader.source_url(year, ch): [first[ch], second[ch]] for ch in first}
    records = []

    def fetch(url):
        return CapturedBodyResponse(
            url, resolved or url, status, "text/html", "2026-10-04T00:00:00Z", pending[url].pop(0)
        )

    def capture(response, *, stage):
        records.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(records))}

    return reader.acquire_scorecard(reader.edition(year), ScorecardContext(fetch, capture)), records


def edit(data, chamber, operation):
    html = BeautifulSoup(data[chamber], "html.parser")
    operation(html)
    data[chamber] = str(html).encode()


def grid_row(html):
    return html.select_one(".field-item > table:nth-of-type(2) tr:nth-child(2)")


@pytest.mark.parametrize("year", ["2007", "2008", "2009", "2010"])
def test_complete_named_grids_preserve_literal_context_and_acquired_archive_urls(year):
    result, captures = acquire(year)
    tables = result.tables
    assert len(captures) == 4
    assert len(tables["scorecard_members"]) == (2 if year == "2007" else 3)
    assert len(tables["scorecard_items"]) == 4 and len(tables["scorecard_metrics"]) == 4
    assert len(tables["scorecard_member_ratings"]) == (4 if year == "2007" else 6)
    urls = {"synthetic-" + str(n): response.resolved_url for n, (response, _) in enumerate(captures, 1)}
    assert all(row["source_url"] == urls[row["capture_id"]] for rows in tables.values() for row in rows)
    methods = [json.loads(row["methodology_text"]) for row in tables["scorecard_methodologies"]]
    assert methods[0]["source_custody"]["original_publisher_url"] == reader.original(year, "house")
    assert methods[0]["source_custody"]["archive_url"] == reader.source_url(year, "house")
    assert tables["scorecards"][0]["congress_text"] is None
    assert all(
        row["publisher_member_id"] is None and row["identifiers_json"] == "[]" for row in tables["scorecard_members"]
    )
    assert all(row["roll_number_text"] is None and row["congress_text"] is None for row in tables["scorecard_items"])
    assert not tables["scorecard_metric_items"]
    assert all(
        row["metric_id"] is None and row["action_text"] is None for row in tables["scorecard_member_item_results"]
    )


def test_house_table_continuation_inherits_state_and_does_not_create_members_from_cont_headings():
    result, _ = acquire()
    members = result.tables["scorecard_members"]
    assert [(m["member_name"], m["state"], m["district"], m["party"]) for m in members] == [
        ("Example", "ALABAMA", "1", "(R)"),
        ("Carried", "ALABAMA", "2", "(D)"),
        ("Example", "ALABAMA", None, "(R)"),
    ]
    assert "table:nth-of-type(3) tr:nth-child(1)" in members[1]["source_path"]
    method = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert [s for s in method["literal_state_headings"] if "(cont.)" in s] == [
        "CALIFORNIA (cont.)",
        "FLORIDA (cont.)",
        "OHIO (cont.)",
    ]


def test_explicit_2007_vacancy_and_insufficient_votes_keep_source_reason_and_native_na_normalization():
    result, _ = acquire("2007")
    cells = result.tables["scorecard_member_item_results"]
    assert cells[0]["result_text"] == "*" and cells[0]["reason_text"] == "Seat vacant on date of the vote"
    assert cells[1]["result_text"] == "?" and cells[1]["reason_text"] == "No recorded vote"
    rating = result.tables["scorecard_member_ratings"][1]
    assert rating["value_text"] == "N/A" and rating["value_number"] is None
    assert json.loads(rating["notes_text"])["literal_source_value"] == "NA"
    method = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert "during 2007, the second session of the 110th Congress" in method["literal_legend_rows"][0][3]


@pytest.mark.parametrize("year", ["2009", "2010"])
def test_copied_2008_period_legend_remains_distinct_from_later_edition_score_headers(year):
    result, _ = acquire(year)
    method = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert method["literal_legend_rows"][0][2] == "'08%"
    assert "during 2008, the second session of the 110th Congress" in method["literal_legend_rows"][0][3]
    assert result.tables["scorecard_metrics"][0]["name"] == year + "%"
    cumulative = result.tables["scorecard_metrics"][1]
    assert cumulative["name"] == ("2009 Cum" if year == "2009" else "Culm %")
    assert cumulative["period_text"].endswith("through 2008.")


def test_blank_and_present_cells_remain_distinct_without_official_action_inference():
    result, _ = acquire()
    cells = result.tables["scorecard_member_item_results"]
    assert cells[0]["result_text"] == "" and "not disclosed" in cells[0]["reason_text"]
    assert cells[1]["result_text"] == "P" and cells[1]["reason_text"] == 'Voted "present"'
    assert cells[1]["action_text"] is None


def test_narratives_uppercase_citations_and_multiple_actions_do_not_invent_target_or_roll():
    result, _ = acquire("2009")
    items = result.tables["scorecard_items"]
    assert items[0]["bill_citation_text"] == "H.RES. 7"
    assert items[0]["item_id"] != items[1]["item_id"]
    assert all(i["publisher_position_text"] is None and i["roll_number_text"] is None for i in items)
    method = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert (
        "supported an underlying bill but opposed this amendment"
        in method["literal_item_narratives"][0]["narrative_text"]
    )
    assert "Literal narrative for source action 1" in method["literal_item_narratives"][0]["narrative_text"]
    member = next(m for m in result.tables["scorecard_members"] if m["chamber_text"] == "Senate")
    assert member["member_name"] == "Example"
    assert json.loads(member["notes_text"])["literal_source_identity_columns"][:3] == ["", "Example", ""]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda h: h.select_one(".field-item > table:nth-of-type(3)").decompose(),
        lambda h: grid_row(h).td.decompose(),
        lambda h: h.select_one(".field-item > table:nth-of-type(2) tr:first-child a").__setitem__("href", "#other"),
        lambda h: h.select_one('a[id="2"]').decompose(),
        lambda h: h.select_one('a[id="2"]').__setitem__("id", "3"),
        lambda h: grid_row(h).insert_after(grid_row(h).__copy__()),
        lambda h: h.select_one("link[rel=canonical]").__setitem__("href", "https://example.com/source"),
        lambda h: h.select_one(".field-item").append(h.new_tag("input")),
        lambda h: setattr(
            h.select_one(".field-item > table:first-of-type tr:first-child td:nth-child(2)"),
            "string",
            "Reversed meaning",
        ),
    ],
)
def test_incomplete_or_changed_legacy_source_refuses(mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutation=lambda data: edit(data, "house", mutation))


def test_missing_middle_state_or_continuation_context_refuses():
    def remove_middle(h):
        next(r for r in h.select(".field-item > table tr") if r.get_text(" ", strip=True) == "MAINE").decompose()

    with pytest.raises(ScorecardSourceError, match="state/member inventory"):
        acquire(mutation=lambda data: edit(data, "house", remove_middle))
    with pytest.raises(ScorecardSourceError):
        acquire(
            mutation=lambda data: data.__setitem__("house", data["house"].replace(b"OHIO (cont.)", b"FLORIDA (cont.)"))
        )


def test_changed_narrative_or_population_and_missing_html_trailer_refuse():
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(
            repeat=lambda data: data.__setitem__(
                "senate", data["senate"].replace(b"Literal narrative", b"Changed narrative")
            )
        )
    with pytest.raises(ScorecardSourceError):
        acquire(repeat=lambda data: edit(data, "house", lambda h: grid_row(h).decompose()))
    with pytest.raises(ScorecardSourceError):
        acquire(mutation=lambda data: data.__setitem__("house", data["house"].replace(b"</html>", b"")))


@pytest.mark.parametrize(
    "options",
    [{"status": 404}, {"resolved": "https://web.archive.org/web/20160204090210id_/https://example.com/source"}],
)
def test_missing_or_unrelated_custody_is_not_zero_members(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)
