"""Synthetic publisher-shaped fixtures for LCV and AFL; no retained publisher bodies."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import replace
from urllib.parse import urlencode
from uuid import uuid4
from xml.sax.saxutils import escape

import pytest

from spicy_docs.sources.scorecards import afl_cio, lcv
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, SourceDocument
from spicy_docs.transport.captured import CapturedBodyResponse


def encoded_csv(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows(rows)
    return stream.getvalue().encode()


def document(body, url="https://www.lcv.org/synthetic"):
    return SourceDocument(
        "synthetic-capture", CapturedBodyResponse(url, url, 200, "text/plain", "2026-10-03T00:00:00Z", body)
    )


def context(payloads):
    def fetch(url):
        value = payloads[url]
        status, body = value if isinstance(value, tuple) else (200, value)
        return CapturedBodyResponse(url, url, status, "application/octet-stream", "2026-10-03T00:00:00Z", body)

    return ScorecardContext(fetch, lambda response, **kwargs: {"capture_id": str(uuid4())})


def lcv_sources():
    members = []
    member_html = []
    items = []
    payloads = {}
    for number, chamber in enumerate(("Senate", "House"), 1):
        member_url = lcv.BASE + "/moc/synthetic-" + chamber.lower() + "/"
        item_url = lcv.BASE + "/roll-call-vote/synthetic-" + chamber.lower() + "/"
        members += [
            [chamber],
            lcv.MEMBER_HEADER,
            ["Synthetic State"],
            ["Synthetic", chamber, "X", "", "0", "na", member_url],
        ]
        member_html.append(
            f'<li class="congress-item"><a class="card-link" href="{member_url}"></a>'
            '<div class="congress-year-score"><b class="year">2025</b><b class="data-score">0%</b></div>'
            '<div class="congress-lifetime-score"><b class="data-score">N/A</b></div></li>'
        )
        items += [[chamber + " Votes"], lcv.ITEM_HEADER, ["Synthetic " + chamber, "2025", str(number), item_url]]
        payloads[item_url] = (
            f'<form class="ajax-form"><input type="hidden" name="export-post-id" value="{number}">'
            '<input type="hidden" name="export-type" value="rcv"></form>'
            f'<li class="congress-item" data-vote-type="pro"><a class="card-link" href="{member_url}"></a></li>'
        ).encode()
        params = {
            "export": "true",
            "sort": "state-a-z",
            "voteOption": "",
            "export-post-id": str(number),
            "export-type": "rcv",
        }
        payloads[item_url + "?" + urlencode(params)] = encoded_csv(
            [
                ["Vote Title", "Synthetic " + chamber],
                ["Year", "2025"],
                ["Roll Call Vote Number", str(number)],
                ["Pro-Environment Vote", "Yes"],
                ["Congress", chamber],
                ["Vote Type", "Scorecard Vote"],
                [],
                ["Votes"],
                lcv.RESULT_HEADER,
                ["Synthetic State"],
                ["Synthetic State", "Synthetic", chamber, "X", "", "999", "999", "pro", member_url],
            ]
        )
    payloads[lcv.MEMBERS + "?" + urlencode(lcv.MEMBER_QUERY)] = encoded_csv(members)
    payloads[lcv.MEMBERS + "?session_year=2025"] = "".join(member_html).encode()
    payloads[lcv.VOTES + "?" + urlencode(lcv.VOTE_QUERY)] = encoded_csv(items)
    payloads[lcv.VOTES + "?session_year=2025"] = "".join(
        f'<a href="{row[-1]}">Item</a>' for row in items if len(row) == 4 and row[1] == "2025"
    ).encode()
    payloads[lcv.METHODOLOGY] = (
        b'<li><a class="uk-accordion-title">How does LCV calculate scores?</a>'
        b'<div class="uk-accordion-content"><p><a id="score-calculation"></a>'
        b"Synthetic annual scores formula.</p><p>Lifetime scores use a synthetic formula.</p>"
        b"<p>Other rules omitted from selected excerpts.</p></div></li>"
    )
    return payloads


def test_lcv_complete_export_retains_literal_values_and_every_result():
    result = lcv.acquire_scorecard(lcv.EDITION, context(lcv_sources()))
    ratings = result.tables["scorecard_member_ratings"]
    assert [row["value_text"] for row in ratings] == ["0", "na", "0", "na"]
    assert all(row["value_text"] != "999" for row in ratings)
    assert len(result.tables["scorecard_member_item_results"]) == 2
    assert {row["result_text"] for row in result.tables["scorecard_member_item_results"]} == {"pro"}
    assert lcv.list_scorecards(context(lcv_sources())) == (lcv.EDITION,)
    assert {row["item_date_text"] for row in result.tables["scorecard_items"]} == {"2025"}
    assert all(row["congress_text"] is None and row["session_text"] is None for row in result.tables["scorecard_items"])
    assert len(result.tables["scorecard_methodologies"]) == 2
    assert all(row["disclosure_status"] == "partial" for row in result.tables["scorecard_methodologies"])
    assert {row["methodology_id"] for row in result.tables["scorecard_metrics"]} == {
        "annual-calculation",
        "lifetime-calculation",
    }


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_html_member",
        "wrong_year",
        "wrong_detail_year",
        "result_disagreement",
        "missing_result",
        "http_404",
        "csv_cut",
        "methodology_missing",
        "methodology_drift",
    ],
)
def test_lcv_refuses_incomplete_or_changed_source(mutation):
    payloads = lcv_sources()
    html_url = lcv.MEMBERS + "?session_year=2025"
    result_url = next(url for url in payloads if "export-post-id=1" in url)
    if mutation == "missing_html_member":
        payloads[html_url] = payloads[html_url].split(b"</li>")[0] + b"</li>"
    elif mutation == "wrong_year":
        payloads[html_url] = payloads[html_url].replace(b"2025", b"2026")
    elif mutation == "wrong_detail_year":
        payloads[result_url] = payloads[result_url].replace(b"Year,2025", b"Year,2024")
    elif mutation == "result_disagreement":
        payloads[result_url] = payloads[result_url].replace(b",pro,", b",anti,")
    elif mutation == "missing_result":
        payloads[result_url] = payloads[result_url].split(b"Synthetic State,Synthetic")[0]
    elif mutation == "methodology_missing":
        payloads[lcv.METHODOLOGY] = (404, b"Missing")
    elif mutation == "methodology_drift":
        payloads[lcv.METHODOLOGY] = payloads[lcv.METHODOLOGY].replace(b"Lifetime scores", b"Other scores")
    elif mutation == "http_404":
        payloads[result_url] = (404, b"Missing")
    else:
        payloads[result_url] += b'"unterminated'
    with pytest.raises(ScorecardSourceError):
        lcv.acquire_scorecard(lcv.EDITION, context(payloads))


def test_lcv_source_ids_do_not_depend_on_snapshot_or_row_position():
    first = lcv.acquire_scorecard(lcv.EDITION, context(lcv_sources()))
    reordered = lcv_sources()
    for query, group_size in (
        (lcv.MEMBERS + "?" + urlencode(lcv.MEMBER_QUERY), 4),
        (lcv.VOTES + "?" + urlencode(lcv.VOTE_QUERY), 3),
    ):
        rows = list(csv.reader(io.StringIO(reordered[query].decode())))
        reordered[query] = encoded_csv(rows[group_size:] + rows[:group_size])
    second = lcv.acquire_scorecard(lcv.EDITION, context(reordered))
    assert first.snapshot_id != second.snapshot_id
    for table, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        before = {row[field]: row for row in first.tables[table]}
        after = {row[field]: row for row in second.tables[table]}
        assert before.keys() == after.keys()
        assert [row[field] for row in first.tables[table]] != [row[field] for row in second.tables[table]]
        if table == "scorecard_members":
            assert all(before[key]["source_path"] != after[key]["source_path"] for key in before)


@pytest.mark.parametrize("body", [b"", b"<html>Challenge</html>", b"Senate\n"])
def test_lcv_csv_eof_is_not_completeness(body):
    with pytest.raises(ScorecardSourceError):
        lcv.parse_members(document(body))


def workbook(rows, *, dimension=None, formula=False):
    shared = list(dict.fromkeys(value for row in rows for value in row))
    strings = "".join(f"<si><t>{escape(value)}</t></si>" for value in shared)
    xml_rows = []
    for row_number, row in enumerate(rows, 1):
        cells = "".join(
            f'<c r="{afl_cio._column(i)}{row_number}" t="s">'
            + ("<f>1+1</f>" if formula and row_number == 2 and i == 1 else "")
            + f"<v>{shared.index(value)}</v></c>"
            for i, value in enumerate(row, 1)
        )
        xml_rows.append(f'<row r="{row_number}">{cells}</row>')
    namespace = afl_cio.NS["x"]
    dimension = dimension or f"A1:{afl_cio._column(len(rows[0]))}{len(rows)}"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(
            "xl/workbook.xml", f'<workbook xmlns="{namespace}"><sheets><sheet name="Synthetic"/></sheets></workbook>'
        )
        archive.writestr("xl/sharedStrings.xml", f'<sst xmlns="{namespace}">{strings}</sst>')
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{namespace}"><dimension ref="{dimension}"/><sheetData>{"".join(xml_rows)}</sheetData></worksheet>',
        )
    return output.getvalue()


def afl_sources():
    house_items = [
        ("repeat-early", "Repeated bill"),
        ("repeat-late", "Repeated bill"),
        ("letter", "Letter to the publisher"),
    ]
    senate_items = [("nomination", "Nomination of Synthetic Person")]

    def index_table(chamber, items):
        return (
            "<table><tbody>"
            + "".join(
                f'<tr><td class="views-field-title"><a href="/scorecard/votes/2025/{chamber}/{slug}">{title}</a></td></tr>'
                for slug, title in items
            )
            + "</tbody></table>"
        )

    payloads = {
        afl_cio.INDEX: (
            '<select class="scorecard-year"><option value="2025">2025</option></select>'
            '<div class="view-scorecard-key-votes js-view-dom-id-synthetic"></div>' + index_table("house", house_items)
        ).encode()
    }
    query = urlencode(
        {
            "view_name": "scorecard_key_votes",
            "view_display_id": "votes_list",
            "view_args": "2025/Senate",
            "view_path": "/node/4341",
            "view_dom_id": "synthetic",
            "pager_element": "0",
            "_wrapper_format": "drupal_ajax",
        }
    )
    payloads[afl_cio.BASE + "/views/ajax?" + query] = json.dumps(
        [{"data": index_table("senate", senate_items)}]
    ).encode()
    payloads[afl_cio.WITNESS] = (
        "<h1>Rep. Mark Amodei</h1><table><tbody>"
        + "".join(
            f'<tr><td class="views-field-title"><a href="/scorecard/votes/2025/house/{slug}">{title}</a></td>'
            f'<td class="views-field-right-wrong"><span>{result}</span></td></tr>'
            for (slug, title), result in zip(house_items, ["Right", "Wrong", "Absent"], strict=True)
        )
        + "</tbody></table>"
    ).encode()
    for chamber, items in [("house", house_items), ("senate", senate_items)]:
        for slug, title in items:
            description = (
                'Working people supported this letter. A "no" vote indicates a signed letter.'
                if slug == "letter"
                else "Working people opposed this action."
            )
            payloads[afl_cio.BASE + f"/scorecard/votes/2025/{chamber}/{slug}"] = (
                f'<div class="scorecard_vote"><h1 class="scorecard-title">{title}</h1>'
                '<h6 class="scorecard-title">January 1, 2025 | Synthetic citation</h6>'
                f'<div class="col-md-8">{description}</div></div>'
            ).encode()
    payloads[afl_cio.BASE + "/scorecard/export/2025/house?_format=xlsx"] = workbook(
        [
            [
                "Name",
                "State",
                "District",
                "Party",
                "Score",
                "Lifetime Score",
                "Repeated bill (H.R. 4)",
                "Repeated bill (H.R. 4)",
                "Letter to the publisher",
            ],
            ["Rep. Mark Amodei", "NV", "2", "Synthetic", "25%", "50%", "✓", "ｘ", "◯"],
            ["Rep. Synthetic Person", "ZZ", "1", "Synthetic", "0%", "0%", "", "ｘ", "◯"],
        ]
    )
    payloads[afl_cio.BASE + "/scorecard/export/2025/senate?_format=xlsx"] = workbook(
        [
            ["Name", "State", "Party", "Score", "Lifetime Score", "Nomination of Synthetic Person (PN1-1)"],
            ["Sen. Synthetic Person", "ZZ", "Synthetic", "0%", "0%", "ｘ"],
        ]
    )
    return payloads


def test_afl_complete_workbooks_keep_ambiguous_bill_occurrences_and_letter_semantics():
    result = afl_cio.acquire_scorecard(afl_cio.EDITION, context(afl_sources()))
    assert len(result.tables["scorecard_members"]) == 3
    assert len(result.tables["scorecard_member_item_results"]) == 7
    assert len([row for row in result.tables["scorecard_items"] if row["title"] == "Repeated bill"]) == 2
    assert any(
        '"no" vote indicates a signed letter' in row["methodology_text"]
        for row in result.tables["scorecard_methodologies"]
    )
    assert any(row["result_text"] == "" for row in result.tables["scorecard_member_item_results"])


@pytest.mark.parametrize(
    "mutation", ["ambiguous", "missing_catalog_item", "bad_dimension", "formula", "bad_glyph", "404", "wrong_year"]
)
def test_afl_refuses_ambiguous_or_incomplete_source(mutation):
    payloads = afl_sources()
    workbook_url = afl_cio.BASE + "/scorecard/export/2025/house?_format=xlsx"
    if mutation == "ambiguous":
        payloads[afl_cio.WITNESS] = payloads[afl_cio.WITNESS].replace(b"Wrong", b"Right")
    elif mutation == "missing_catalog_item":
        payloads[afl_cio.INDEX] = payloads[afl_cio.INDEX].replace(
            b'<a href="/scorecard/votes/2025/house/letter">Letter to the publisher</a>', b""
        )
    elif mutation in {"bad_dimension", "formula", "bad_glyph"}:
        rows, _ = afl_cio.parse_workbook(payloads[workbook_url], "House")
        if mutation == "bad_glyph":
            rows[1][-1] = "?"
        payloads[workbook_url] = workbook(
            rows, dimension="A1:I999" if mutation == "bad_dimension" else None, formula=mutation == "formula"
        )
    elif mutation == "404":
        payloads[workbook_url] = (404, b"Missing")
    else:
        payloads[afl_cio.INDEX] = payloads[afl_cio.INDEX].replace(b'value="2025"', b'value="2026"')
    with pytest.raises(ScorecardSourceError):
        afl_cio.acquire_scorecard(afl_cio.EDITION, context(payloads))


@pytest.mark.parametrize("adapter", [lcv, afl_cio])
def test_explicit_unsupported_historical_edition_refuses_before_acquisition(adapter):
    with pytest.raises(ScorecardSourceError, match="qualified"):
        adapter.acquire_scorecard(replace(adapter.EDITION, edition_id="2024", year="2024"), context({}))
