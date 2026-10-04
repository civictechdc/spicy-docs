"""Complete published grids, literal vacancy rows, historical glyphs and source refusals."""

import json
from collections import Counter
from html import escape
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import niac_action_historical as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    page = f'<html><h1>{reader.EDITION.title}</h1><div><p>NIAC Action grades members of the U.S. House and Senate.</p><p><a href="{reader.SHEET}">View the Scorecard on Google Sheets</a></p><p>✅ = NIAC ACTION SUPPORTS</p><p>❌ = NIAC ACTION OPPOSES</p>'
    catalog = '<html><div id="doc-title"><span class="name">NIAC Action Congressional Scorecard (updated 4.13.2022)</span></div><script>'
    sources = {}
    for chamber, (gid, label) in reader.TABS.items():
        page += f"<p>{'U.S. HOUSE OF REPRESENTATIVES' if chamber == 'House' else 'U.S. SENATE'}</p><p>Peace and Diplomacy</p>"
        page += "".join(
            f'<p>✅ {stem}: Literal narrative <a href="https://example.org/source-item-{ordinal}">Learn more</a></p>'
            for ordinal, stem in enumerate(reader.NARRATIVE_STEMS[chamber])
        )
        url = reader.SHEET + "/sheet?headers=false&gid=" + gid
        catalog += f'items.push({{name: "{label}", pageUrl: "{url}", gid: "{gid}"}});'
        width = 20 if chamber == "House" else 16
        prefix = (
            ["Lieu, Ted", "Grade", "", "Party", "State", "District"]
            if chamber == "House"
            else ["Member", "GRADE", "", "Party", "State"]
        )
        grid = '<html><table class="waffle"><tr>' + "<td></td>" * width + '</tr><tr><th id="' + gid + 'R0">1</th>'
        grid += "".join(f"<td>{escape(value)}</td>" for value in [*prefix, *reader.ITEM_HEADERS[chamber]])
        grid += "</tr><tr>" + "<td></td>" * width + "</tr>"
        for ordinal in range(reader.COUNTS[chamber]):
            name, grade, party = (
                ("Vacant", "N/A", "")
                if chamber == "House" and ordinal == 0
                else (f"Source Member {ordinal}", "Incomplete" if ordinal == 1 else "F", "Republican")
            )
            values = [name, grade, "", party, "California"]
            if chamber == "House":
                values.append("22nd" if ordinal == 0 else str(ordinal))
            values += ["(-)", ""] + ["(+)"] * (len(reader.ITEM_HEADERS[chamber]) - 2)
            grid += (
                f'<tr><th id="{gid}R{ordinal + 3}">{ordinal + 4}</th>'
                + "".join(f"<td>{escape(value)}</td>" for value in values)
                + "</tr>"
            )
        sources[url] = (grid + "</table></html>").encode()
    sources[reader.INDEX] = (page + "</div></html>").encode()
    sources[reader.SHEET] = (catalog + "</script></html>").encode()
    return sources


def run(data, *, mutate=None, status=None, resolved=None):
    seen = Counter()

    def fetch(url):
        seen[url] += 1
        body = mutate(url, seen[url], data[url]) if mutate else data[url]
        return CapturedBodyResponse(
            url,
            resolved(url) if resolved else url,
            status(url) if status else 200,
            "text/html",
            "2026-10-04T00:00:00Z",
            body,
        )

    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())})
    return reader.acquire_scorecard(reader.EDITION, context)


def test_all_native_sheet_cells_and_vacancies_survive_without_official_actions():
    result = run(fixture())
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 541
    assert len(result.tables["scorecard_member_ratings"]) == 541
    assert len(result.tables["scorecard_items"]) == 23
    assert len(result.tables["scorecard_member_item_results"]) == 6733
    vacancy = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Vacant")
    assert vacancy["district"] == "22nd" and vacancy["party"] is None
    assert vacancy["publisher_member_id"] is None
    assert any(
        r["value_text"] == "Incomplete" and r["value_number"] is None for r in result.tables["scorecard_member_ratings"]
    )
    assert any(r["result_text"] is None and r["reason_text"] for r in result.tables["scorecard_member_item_results"])
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    assert all(i["congress_text"] is None and i["roll_number_text"] is None for i in result.tables["scorecard_items"])
    assert all(p["weight_number"] is None for p in result.tables["scorecard_metric_items"])
    assert not result.tables["scorecard_metric_components"]


def test_sheet_targets_and_unmarked_items_do_not_import_narrative_target_flags():
    result = run(fixture())
    items = result.tables["scorecard_items"]
    assert any(i["publisher_position_text"] == "NIAC ACTION OPPOSES" for i in items)
    assert all(i["publisher_position_text"] is None for i in items if i["title"].startswith("JCPOA"))
    assert any(
        ref["kind"] == "url" and "capture:" in ref["source_path"]
        for item in items
        for ref in json.loads(item["references_json"])
    )


@pytest.mark.parametrize(
    "fault",
    [
        "truncated",
        "missing-member",
        "wrong-coordinate",
        "unknown-grade",
        "unknown-glyph",
        "missing-tab",
        "wrong-header",
        "reordered-narrative",
    ],
)
def test_incomplete_or_changed_sheet_refuses_whole_scope(fault):
    data = fixture()
    house = reader.SHEET + "/sheet?headers=false&gid=" + reader.TABS["House"][0]
    if fault == "truncated":
        data[house] = data[house].replace(b"</html>", b"")
    elif fault == "missing-member":
        from bs4 import BeautifulSoup

        document = BeautifulSoup(data[house], "html.parser")
        document.select("tr")[-1].decompose()
        data[house] = str(document).encode()
    elif fault == "wrong-coordinate":
        data[house] = data[house].replace(b'R3">4', b'R4">4', 1)
    elif fault == "unknown-grade":
        data[house] = data[house].replace(b">Incomplete<", b">Gold<", 1)
    elif fault == "unknown-glyph":
        data[house] = data[house].replace(b">(-)<", b">NV<", 1)
    elif fault == "missing-tab":
        data[reader.SHEET] = data[reader.SHEET].replace(b'gid: "2145489087"', b'gid: "7"')
    elif fault == "wrong-header":
        data[house] = data[house].replace(b"Lieu, Ted", b"Member", 1)
    else:
        data[reader.INDEX] = data[reader.INDEX].replace(b"Internet Freedom Letter", b"Unreviewed Letter", 1)
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_source_http_error_is_not_empty_historical_ratings():
    data = fixture()
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        run(data, status=lambda url: 404 if "sheet?" in url else 200)


def test_final_changed_native_glyph_refuses_update():
    data = fixture()
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        run(
            data,
            mutate=lambda url, n, body: body.replace(b">(-)<", b">(+)<", 1) if "sheet?" in url and n == 2 else body,
        )


def test_stable_source_identity_keys_and_actual_resolved_urls():
    data = fixture()
    first = run(data, resolved=lambda url: url + ("&" if "?" in url else "?") + "rendition=observed")
    second = run(data)
    assert [r["publisher_member_key"] for r in first.tables["scorecard_members"]] == [
        r["publisher_member_key"] for r in second.tables["scorecard_members"]
    ]
    assert all("rendition=observed" in row["source_url"] for rows in first.tables.values() for row in rows)


def test_native_na_normalizes_without_converting_the_grade():
    data = fixture()
    data = {url: body.replace(b">N/A<", b">NA<") for url, body in data.items()}
    result = run(data)
    rating = next(r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "N/A")
    assert rating["value_number"] is None and json.loads(rating["notes_text"])["native_value"] == "NA"
    assert rating["value_status_text"] == "N/A"
