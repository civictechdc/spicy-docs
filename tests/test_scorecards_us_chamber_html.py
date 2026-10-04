"""Literal archived Chamber tables, item links, and capture custody."""

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import us_chamber_html as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/us_chamber_html"


def context(*, year="2013", mutate=None, repeat=None, status=200, resolved=None):
    first = {ch: (FIXTURE / (year + "-" + ch + ".html")).read_bytes() for ch in ("house", "senate")}
    if mutate:
        mutate(first)
    stable = first.copy()
    if repeat:
        repeat(stable)
    queues = {reader.source_url(year, ch): [first[ch], stable[ch]] for ch in first}
    records = []

    def fetch(url):
        return CapturedBodyResponse(
            url, resolved or url, status, "text/html", "2026-10-04T00:00:00Z", queues[url].pop(0)
        )

    def capture(response, *, stage):
        records.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(records))}

    return ScorecardContext(fetch, capture), records


def acquire(**kwargs):
    ctx, records = context(**kwargs)
    return reader.acquire_scorecard(reader.edition(kwargs.get("year", "2013")), ctx), records


def edit(data, ch, operation):
    html = BeautifulSoup(data[ch], "html.parser")
    operation(html)
    data[ch] = str(html).encode()


def test_full_literal_grids_keep_actual_capture_urls_percent_headers_and_unknown_token_meanings():
    result, records = acquire()
    assert len(records) == 4
    tables = result.tables
    assert len(tables["scorecard_members"]) == 2 and len(tables["scorecard_items"]) == 4
    assert len(tables["scorecard_member_ratings"]) == 4 and len(tables["scorecard_metrics"]) == 4
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["72", "84", "72%", "84"]
    assert [r["value_number"] for r in tables["scorecard_member_ratings"]] == ["72", "84", "72", "84"]
    assert [r["name"] for r in tables["scorecard_metrics"]] == ["2013%", "Cum %", "2013 %", "Cum %"]
    cells = tables["scorecard_member_item_results"]
    assert [r["result_text"] for r in cells] == ["S", "", "?", "P"]
    assert "does not disclose" in cells[0]["reason_text"] and "does not disclose" in cells[3]["reason_text"]
    assert all(r["action_text"] is None and r["counts_toward_metric"] is None and r["metric_id"] is None for r in cells)
    assert not tables["scorecard_metric_items"]
    by_id = {"synthetic-" + str(n): r.resolved_url for n, (r, _) in enumerate(records, 1)}
    assert all(row["source_url"] == by_id[row["capture_id"]] for rows in tables.values() for row in rows)
    assert all(
        row["publisher_member_id"] is None and row["identifiers_json"] == "[]" for row in tables["scorecard_members"]
    )
    assert tables["scorecard_members"][0]["district"] == "AL"
    method = json.loads(tables["scorecard_methodologies"][0]["methodology_text"])
    assert method["source_custody"]["original_publisher_url"] == reader.original("2013", "house")
    assert method["source_custody"]["archive_url"] == reader.source_url("2013", "house")
    assert tables["scorecard_methodologies"][0]["methodology_url"] == reader.original("2013", "house")


def test_explicit_rolls_amendment_nomination_and_duplicate_bill_actions_remain_distinct():
    result, _ = acquire()
    items = result.tables["scorecard_items"]
    assert [(i["congress_text"], i["session_text"], i["roll_number_text"]) for i in items] == [
        ("113", "1", "3"),
        ("113", "1", "4"),
        ("113", "1", "3"),
        ("113", "1", "4"),
    ]
    assert items[0]["bill_citation_text"] == items[1]["bill_citation_text"] == "H.R. 7"
    assert items[0]["item_id"] != items[1]["item_id"]
    assert items[2]["bill_citation_text"] is None
    assert any(
        r["kind"] == "nomination" and r["citation_text"] == "PN32" for r in json.loads(items[2]["references_json"])
    )
    assert items[3]["amendment_citation_text"] == "S.Amdt. 25" and items[3]["bill_citation_text"] == "S. 1"
    assert all(i["publisher_position_text"] is None for i in items)


@pytest.mark.parametrize("year", ["2011", "2012"])
def test_named_editions_preserve_targets_lifetime_header_and_source_senate_district(year):
    result, _ = acquire(year=year)
    assert [i["publisher_position_text"] for i in result.tables["scorecard_items"]] == ["Y", "N", "Y", "N"]
    assert all(i["position_basis"] == "explicit" for i in result.tables["scorecard_items"])
    assert [m["name"] for m in result.tables["scorecard_metrics"]] == ["%", "Lifetime", "%", "Lifetime"]
    lifetime = [m for m in result.tables["scorecard_metrics"] if m["name"] == "Lifetime"]
    assert all(m["value_unit_text"] is None for m in lifetime)
    senator = result.tables["scorecard_members"][1]
    assert senator["district"] == ("1" if year == "2012" else None)
    if year == "2012":
        rating = result.tables["scorecard_member_ratings"][1]
        assert rating["value_text"] == "N/A" and rating["value_number"] is None
        assert json.loads(rating["notes_text"])["literal_source_value"] == "n/a"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda s: s.select_one("table tr:nth-child(3) td:last-child").decompose(),
        lambda s: s.select_one("table tr:first-child a").__setitem__("href", "#other"),
        lambda s: s.select_one("table tr:nth-child(3)").insert_after(s.select_one("table tr:nth-child(3)").__copy__()),
        lambda s: setattr(s.select_one("table tr:nth-child(3) td:nth-child(4)"), "string", "Yea"),
        lambda s: setattr(s.select_one("table tr:nth-child(3) td:last-child"), "string", "A+"),
        lambda s: s.select_one('a[id="2"]').decompose(),
        lambda s: s.select_one("link[rel=canonical]").__setitem__("href", "https://example.com/other"),
        lambda s: s.select_one("table tr:last-child").decompose(),
        lambda s: s.select_one(".field-item").append(s.new_tag("select")),
        lambda s: setattr(
            s.select_one(".field-item > p:nth-child(3)"),
            "string",
            '+ "Wrong" vote, contrary to the Chamber\'s position',
        ),
    ],
)
def test_incomplete_or_changed_source_shape_refuses(mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda data: edit(data, "house", mutation))


def test_changed_target_with_unchanged_legend_requires_snapshot_requalification():
    with pytest.raises(ScorecardSourceError):
        acquire(
            year="2011",
            repeat=lambda data: data.__setitem__("senate", data["senate"].replace(b"Position: Y", b"Position: N")),
        )


def test_missing_middle_state_heading_refuses_even_with_stable_member_rows_and_final_state():
    def remove_heading(html):
        for row in html.select("table tr"):
            if row.get_text(" ", strip=True) == "MAINE":
                row.decompose()
                return
        raise AssertionError("Fixture state heading absent")

    with pytest.raises(ScorecardSourceError, match="state/member inventory"):
        acquire(mutate=lambda data: edit(data, "house", remove_heading))


def test_changed_member_population_and_missing_trailer_refuse():
    with pytest.raises(ScorecardSourceError):
        acquire(repeat=lambda data: edit(data, "house", lambda s: s.select_one("table tr:nth-child(3)").decompose()))
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda data: data.__setitem__("house", data["house"].replace(b"</html>", b"")))


@pytest.mark.parametrize(
    "options",
    [{"status": 404}, {"resolved": "https://web.archive.org/web/20140314072442id_/https://example.com/source"}],
)
def test_unavailable_or_unrelated_archived_route_is_not_zero_records(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)
