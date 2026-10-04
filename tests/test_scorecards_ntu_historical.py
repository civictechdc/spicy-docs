"""Named native HTML scopes, literal exclusions and count conflicts; source drift refuses updates."""

from collections import Counter
from uuid import uuid4

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import ntu_historical as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture(year="2022"):
    year = str(year)
    archive = '<html><h1>Past Congressional Ratings</h1><div class="rich-text-content">'
    for y in reader.REVIEWED:
        c, session = (
            ("115", "1st")
            if y == "2017"
            else ("115", "2nd")
            if y == "2018"
            else ("116", "1st")
            if y == "2019"
            else ("116", "2nd")
            if y == "2020"
            else ("117", "1st")
            if y == "2021"
            else ("117", "2nd")
        )
        archive += f'<a href="{reader.BASE}/ratecongress/page/ntu-rates-congress-{session}-session-of-the-{c}th-congress">{y}: {session} Session of the {c}th Congress</a>'
    archive += "</div></html>"
    document = BeautifulSoup(archive, "html.parser")
    link = next(a for a in document.select("a") if a.get_text().startswith(year))
    title = "NTU Rates Congress: " + link.get_text().split(": ", 1)[1]
    vurl = reader.BASE + f"/ratecongress/page/{year}-rates-congress-vote-list"
    width = 4 if year == "2022" else 3
    states = sorted(reader.STATES)
    tables = ""
    for chamber, total in zip(["Senate", "House"], reader.REVIEWED[year][:2], strict=True):
        columns = []
        counts = {s: total // len(states) + (i < total % len(states)) for i, s in enumerate(states)}
        for subset in [states[:17], states[17:34], states[34:]]:
            column = []
            for state in subset:
                column.append([state] + [""] * (width - 1))
                for ordinal in range(counts[state]):
                    name = "Same" if ordinal < 2 else f"Member {ordinal}"
                    names = [name, "Source"] if width == 4 else [name]
                    score, grade = ("80%*", "A") if ordinal == 0 else ("N/A", "") if ordinal == 1 else ("40%", "D")
                    if chamber == "House" and state == states[0] and ordinal == 0 and year == "2022":
                        names, score, grade = ["Pelosi", "Nancy"], "", ""
                    column.append([*names, score, grade])
                if (year, chamber, state) in {
                    ("2019", "House", states[0]),
                    ("2020", "House", states[0]),
                    ("2022", "Senate", states[0]),
                }:
                    column.append([""] * (width - 2) + ["14%", ""])
                column.append(["State Average"] + [""] * (width - 3) + ["60%", ""])
            columns.append(column)
        tables += f"<h3>{chamber}</h3><table>"
        for ri in range(max(map(len, columns))):
            values = [v for col in columns for v in (col[ri] if ri < len(col) else [""] * width)]
            tables += "<tr>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>"
        tables += "</table>"
    s_count, h_count = reader.REVIEWED[year][2:]
    declared = {"2018": (39, 168), "2020": (17, 178)}.get(year, (s_count, h_count))
    ratings = (
        f'<html><h1>{title}</h1><div class="rich-text-content"><p>A total of {declared[0]} Senate and {declared[1]} House votes were selected.</p>'
        f'<p>Taxpayer Score; N/A: score and grade not issued. *: weighted vote exclusion.</p><a href="{vurl}">Vote list</a>{tables}</div></html>'
    )
    votes = f'<html><h1>{year} NTU Rates Congress Vote List</h1><div class="rich-text-content"><table>'
    if year == "2017":
        votes += (
            "<tr><td></td><td>HOUSE</td><td></td><td></td><td></td><td>SENATE</td><td></td></tr><tr></tr><tr></tr><tr>"
        )
        votes += "".join(f"<td>Column{i}</td>" for i in range(1, 8)) + "</tr>"
    elif year == "2018":
        votes += '<tr><td></td><td colspan="2">Senate</td><td></td><td></td><td colspan="2"></td><td>House</td><td></td></tr>'
    elif year in {"2019", "2020", "2021"}:
        label = " Votes" if year == "2021" else ""
        votes += f'<tr><td colspan="3">House{label}</td><td></td><td colspan="3">Senate{label}</td></tr>'
    if year == "2018":
        votes += '<tr><td colspan="2">Vote Number</td><td>Taxpayers’ Position</td><td>Weight</td><td></td><td>Vote Number</td><td colspan="2">Taxpayers’ Position</td><td>Weight</td></tr>'
    else:
        headers = (
            ["House Roll Call #", "NTU Position", "NTU Weight", "", "Senate Roll Call #", "NTU Position", "NTU Weight"]
            if year == "2022"
            else ["Vote Number", "Taxpayers' Position", "Weight", "", "Vote Number", "Taxpayers' Position", "Weight"]
        )
        votes += "<tr>" + "".join(f"<td>{h}</td>" for h in headers) + "</tr>"
    for i in range(max(h_count, s_count)):
        h = (
            [
                f"119-{i + 1}" if year == "2019" else f"h{year}-{i + 1}" if year in {"2017", "2018"} else str(i + 1),
                "y",
                "9",
            ]
            if i < h_count
            else ["", "", ""]
        )
        s = [f"s{year}-{i + 1}" if year in {"2017", "2018"} else str(i + 1), "n", "27"] if i < s_count else ["", "", ""]
        if year == "2018":
            votes += f'<tr><td colspan="2">{s[0]}</td><td>{s[1]}</td><td>{s[2]}</td><td></td><td>{h[0]}</td><td colspan="2">{h[1]}</td><td>{h[2]}</td></tr>'
        else:
            votes += "<tr>" + "".join(f"<td>{v}</td>" for v in [*h, "", *s]) + "</tr>"
    votes += "</table></div></html>"
    return {reader.INDEX: archive.encode(), link["href"]: ratings.encode(), vurl: votes.encode()}, link["href"], vurl


def run(data, year="2022", *, mutate=None, status=200, resolved=None):
    seen = Counter()

    def fetch(url):
        seen[url] += 1
        body = mutate(url, seen[url], data[url]) if mutate else data[url]
        return CapturedBodyResponse(
            url, resolved(url) if resolved else url, status, "text/html", "2026-10-04T00:00:00Z", body
        )

    context = ScorecardContext(fetch, lambda response, **kwargs: {"capture_id": str(uuid4())})
    edition = next(e for e in reader.list_scorecards(context) if e.year == str(year))
    return reader.acquire_scorecard(edition, context)


@pytest.mark.parametrize("year", reader.REVIEWED)
def test_every_reviewed_html_shape_is_closed_and_retains_exact_weights(year):
    data, _, _ = fixture(year)
    result = run(data, year)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == sum(reader.REVIEWED[year][:2])
    assert len(result.tables["scorecard_items"]) == sum(reader.REVIEWED[year][2:])
    assert {r["weight_text"] for r in result.tables["scorecard_metric_items"]} == {"9", "27"}
    assert all(r["weight_text"] == r["weight_number"] for r in result.tables["scorecard_metric_items"])
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])


def test_blank_measurements_keep_unscored_members_without_inventing_ratings():
    data, _, _ = fixture()
    result = run(data)
    pelosi = next(m for m in result.tables["scorecard_members"] if m["member_name"] == "Pelosi Nancy")
    assert not [
        r
        for r in result.tables["scorecard_member_ratings"]
        if r["publisher_member_key"] == pelosi["publisher_member_key"]
    ]
    assert all(
        m["publisher_member_id"] is None and m["party"] is None and m["district"] is None
        for m in result.tables["scorecard_members"]
    )
    assert any(
        r["value_text"] == "N/A" and r["value_number"] is None for r in result.tables["scorecard_member_ratings"]
    )
    assert any(
        r["value_text"] == "80%*" and r["value_number"] == "80" for r in result.tables["scorecard_member_ratings"]
    )
    assert any('"label":""' in r["methodology_text"] for r in result.tables["scorecard_methodologies"])


def test_same_state_duplicate_names_remain_separate_source_occurrences():
    data, _, _ = fixture("2018")
    result = run(data, "2018")
    matches = [
        m
        for m in result.tables["scorecard_members"]
        if m["state"] == "Alabama" and m["chamber_text"] == "House" and m["member_name"] == "Same"
    ]
    assert len(matches) == 2
    assert {m["publisher_member_key"] for m in matches} == {"House:Alabama:Same:1", "House:Alabama:Same:2"}
    second = run(data, "2018")
    assert [m["publisher_member_key"] for m in second.tables["scorecard_members"]] == [
        m["publisher_member_key"] for m in result.tables["scorecard_members"]
    ]


def test_ambiguous_native_house_citation_is_preserved_without_correcting_its_prefix():
    data, _, _ = fixture("2019")
    result = run(data, "2019")
    house = next(i for i in result.tables["scorecard_items"] if i["chamber_text"] == "House")
    assert house["publisher_item_id"] == house["roll_number_text"] == "119-1"
    assert house["congress_text"] == "116" and house["session_text"] == "1"


@pytest.mark.parametrize("year,declared", [("2018", '"House":168'), ("2020", '"House":178')])
def test_named_html_rendition_keeps_introductory_count_conflicts(year, declared):
    data, _, _ = fixture(year)
    result = run(data, year)
    snapshot = result.tables["scorecard_snapshots"][0]
    assert declared in snapshot["source_declared_counts_json"]
    assert "no complete full-edition item methodology" in snapshot["completeness_rule"]


@pytest.mark.parametrize(
    "fault", ["state", "member", "grade", "weight", "duplicate-vote", "html-eof", "extra-leading-row"]
)
def test_incomplete_or_unreviewed_native_source_refuses_entire_scope(fault):
    data, ratings_url, votes_url = fixture()
    url = votes_url if fault in {"weight", "duplicate-vote", "extra-leading-row"} else ratings_url
    soup = BeautifulSoup(data[url], "html.parser")
    if fault == "state":
        soup.find("td", string="Alabama").string = "Unknown State"
    elif fault == "member":
        soup.find("td", string="Pelosi").parent.decompose()
    elif fault == "grade":
        soup.find("td", string="A").string = "Platinum"
    elif fault == "weight":
        soup.find("td", string="27").string = ""
    elif fault == "duplicate-vote":
        cells = soup.find("table").find_all("tr")[2].find_all("td")
        cells[0].string = "1"
    elif fault == "extra-leading-row":
        row = soup.new_tag("tr")
        cell = soup.new_tag("td")
        cell.string = "Unexpected field"
        row.append(cell)
        soup.find("table").insert(0, row)
    data[url] = str(soup).encode()
    if fault == "html-eof":
        data[url] = data[url].replace(b"</html>", b"")
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_stable_reread_compares_rating_values_before_issuing_snapshot():
    data, ratings_url, _ = fixture()

    def mutate(url, observed, body):
        return body.replace(b"80%*", b"81%*", 1) if url == ratings_url and observed == 2 else body

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        run(data, mutate=mutate)


def test_http_failure_preserves_failed_acquisition_instead_of_empty_edition():
    data, _, _ = fixture()
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        run(data, status=404)


def test_standalone_na_normalizes_native_rating_without_losing_its_source_spelling():
    data, ratings_url, _ = fixture()
    data[ratings_url] = data[ratings_url].replace(b"N/A", b"NA")
    result = run(data)
    assert any(
        r["value_text"] == "N/A" and r["value_number"] is None for r in result.tables["scorecard_member_ratings"]
    )
    assert any('"native_score_text":"NA"' in m["notes_text"] for m in result.tables["scorecard_members"])


def test_row_custody_uses_actual_resolved_response_urls():
    data, ratings_url, votes_url = fixture()
    result = run(data, resolved=lambda url: url + "?publisher-rendered=1")
    assert {m["source_url"] for m in result.tables["scorecard_members"]} == {ratings_url + "?publisher-rendered=1"}
    assert {i["source_url"] for i in result.tables["scorecard_items"]} == {votes_url + "?publisher-rendered=1"}
