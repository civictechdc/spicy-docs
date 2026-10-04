"""Synthetic House and Senate tables exercise both scores, tooltips, citations and refusals."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import freedomworks_wordpress as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

# Per chamber: edition, a native role, its state/district label and two item titles.
CHAMBERS = {
    "Senate": (reader.EDITION, "Senator", "KY", ("On S.Amdt. 1840 to H.R. 7888 (118th)", "H.R. 7888: Final passage")),
    "House": (
        reader.HOUSE_EDITION,
        "US Delegate",
        "PR-1",
        ("On S.Amdt. 1840 to H.R. 7888 (118th)", "H.Con.Res. 97: Carbon tax"),
    ),
}
COMMON_DRIFT = [
    (b"117th Congress", b"118th Congress"),
    (b'<footer class="site-footer">FreedomWorks</footer>', b""),
    (b'<option value="2022">2022</option>', b""),
    (b">Lifetime Score<", b">Annual Score<"),
    (b">75.5%<", b">grade A<"),
    (b'id="101"', b'id="100"'),
    (b"/legislator/100/", b"/legislator/99/"),
    (b'class="legislator-card gop-card"', b'class="legislator-card unknown-card"'),
    (b'value="gop">Republican', b'value="gop">Unknown'),
    (b'name="state"><option value="0"', b'name="state"><option selected value="KY"'),
    (b'<input name="search"/>', b'<input name="search" value="Smith"/>'),
    (b">Voted For Freedom<", b">Unclear<"),
    (b'class="bill-vote yes-vote"', b'class="bill-vote no-vote"'),
    (b"<th>Official</th>", b"<th>Name</th>"),
]
CHAMBER_DRIFT = {
    "Senate": [(b">Senator<", b">Representative<")],
    "House": [(b">US Delegate<", b">Senator<"), (b">PR-1<", b">PR<")],
}


def page(chamber, role=None, place=None, titles=None):
    _, native_role, native_place, native_titles = CHAMBERS[chamber]
    role, place, titles = role or native_role, place or native_place, titles or native_titles
    columns = "".join(f"<th>{t}</th>" for t in titles)
    rows = "".join(
        f'<tr><td><article class="legislator-card gop-card" id="{i}">'
        f'<p class="card-name"><a href="/scorecard/legislator/{i}/">Same Smith</a></p>'
        f'<p class="card-meta"><span class="meta-item">{role}</span><span class="meta-item">{place}</span></p>'
        '<ul class="card-scores"><li class="card-score trending-up"><span class="score-title">Lifetime Score</span>'
        '<strong>75.5%</strong></li><li class="card-score"><span class="score-title">Session Score</span>'
        "<strong>60%</strong></li></ul></article></td>"
        + "".join(
            f'<td><h2 class="bill-title">{t}</h2><p class="bill-vote yes-vote">Voted For Freedom</p></td>'
            for t in titles
        )
        + "</tr>"
        for i in (100, 101)
    )
    return (
        f'<title>{chamber} Scorecard - FreedomWorks</title><div class="overview-heading">'
        f'<p class="page-lead">117th Congress</p><h1><span class="top-line">{chamber}</span>Scorecard 42.5%</h1></div>'
        f'<section class="legislator-vote-feed"><h2 class="feed-title">{chamber} Key Votes</h2>'
        '<select name="state"><option value="0">State</option></select>'
        '<select id="party-filter" name="party"><option value="0">Party</option>'
        '<option value="gop">Republican</option><option value="dem">Democrat</option>'
        '<option value="ind">Independent</option></select>'
        '<input name="search"/><table id="vote-table"><thead><th>Official</th>'
        + columns
        + "</thead><tbody>"
        + rows
        + "</tbody></table></section>"
        '<select id="year-dropdown">'
        + "".join(f'<option value="{y}">{y}</option>' for y in range(2022, 2012, -1))
        + '</select><footer class="site-footer">FreedomWorks</footer>'
    ).encode()


@pytest.fixture(autouse=True)
def bounded_counts(monkeypatch):
    monkeypatch.setattr(reader, "REVIEWED_COUNTS", {"Senate": (2, 2), "House": (2, 2)})


@pytest.fixture(params=sorted(CHAMBERS))
def chamber(request):
    return request.param


def context(bodies, status=200):
    sequence = iter(bodies)
    return ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00+00:00", next(sequence)),
        lambda response, stage: {"capture_id": str(uuid4())},
    )


def acquire(chamber, body, end=None):
    edition = CHAMBERS[chamber][0]
    return reader.acquire_scorecard(edition, context((body, body if end is None else end))).tables


def test_literal_values_mixed_periods_unlabeled_ids_and_metric_free_grid(chamber):
    tables = acquire(chamber, page(chamber))
    assert tables["scorecards"][0]["congress_text"] == "117"
    assert tables["scorecards"][0]["year_text"] is None
    assert [r["congress_text"] for r in tables["scorecard_items"]] == ["118", None]
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["75.5%", "60%", "75.5%", "60%"]
    assert [r["value_number"] for r in tables["scorecard_member_ratings"]] == ["75.5", "60", "75.5", "60"]
    assert [r["publisher_member_id"] for r in tables["scorecard_members"]] == ["100", "101"]
    assert all(r["identifiers_json"] == "[]" for r in tables["scorecard_members"])
    assert tables["scorecard_metric_items"] == []
    assert all(
        r["metric_id"] is None and r["participation_id"] is None for r in tables["scorecard_member_item_results"]
    )
    assert all(
        r["publisher_position_text"] is None and r["roll_number_text"] is None for r in tables["scorecard_items"]
    )
    assert len({r["item_id"] for r in tables["scorecard_items"]}) == 2
    if chamber == "House":
        assert all(r["state"] == "PR" and r["district"] == "1" for r in tables["scorecard_members"])
        assert all(json.loads(r["notes_text"])["district_text"] == "PR-1" for r in tables["scorecard_members"])
    else:
        assert all(r["state"] == "KY" and r["district"] is None for r in tables["scorecard_members"])


def test_neither_score_is_designated_primary(chamber):
    metrics = acquire(chamber, page(chamber))["scorecard_metrics"]
    assert [(r["metric_id"], r["name"], r["value_unit_text"]) for r in metrics] == [
        ("lifetime", "Lifetime Score", "%"),
        ("session", "Session Score", "%"),
    ]
    assert all(r["is_primary"] is None for r in metrics)


def test_title_citations_use_the_shared_grammar(chamber):
    titles = ("On S.Amdt. 1840 to H.R. 7888 (118th)", "S.J.Res 23 and H.Con.Res. 97 under 600 U.S. 10")
    items = acquire(chamber, page(chamber, titles=titles))["scorecard_items"]
    refs = [json.loads(r["references_json"]) for r in items]
    assert [(r["kind"], r["citation_text"]) for r in refs[0]] == [("amendment", "S.Amdt. 1840"), ("bill", "H.R. 7888")]
    assert refs[0][0]["amendment_citation_text"] == "S.Amdt. 1840" and refs[0][1]["bill_citation_text"] == "H.R. 7888"
    assert [r["citation_text"] for r in refs[1]] == ["S.J.Res 23", "H.Con.Res. 97"]
    assert all(r["source_path"] == f"html:#vote-table/thead/th[{i}]" for i, rs in enumerate(refs, 1) for r in rs)


def test_na_normalizes_both_native_columns_preserving_literal(chamber):
    tables = acquire(chamber, page(chamber).replace(b">60%<", b">NA<"))
    row = tables["scorecard_member_ratings"][1]
    assert row["value_text"] == row["value_status_text"] == "N/A"
    assert json.loads(row["notes_text"])["value"] == "NA"


@pytest.mark.parametrize(
    ("scope", "before", "after"),
    [(c, *d) for c in sorted(CHAMBERS) for d in COMMON_DRIFT + CHAMBER_DRIFT[c]],
)
def test_drift_refuses(scope, before, after):
    source = page(scope)
    changed = source.replace(before, after)
    assert changed != source
    with pytest.raises(ScorecardSourceError):
        acquire(scope, changed)


def test_missing_row_and_column_refuse(chamber):
    soup = BeautifulSoup(page(chamber), "html.parser")
    soup.select("tbody tr")[0].decompose()
    with pytest.raises(ScorecardSourceError):
        acquire(chamber, str(soup).encode())
    soup = BeautifulSoup(page(chamber), "html.parser")
    soup.select("tbody tr td")[1].decompose()
    with pytest.raises(ScorecardSourceError):
        acquire(chamber, str(soup).encode())


def test_changed_reread_refuses(chamber):
    source = page(chamber)
    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(chamber, source, source.replace(b">60%<", b">61%<"))


@pytest.mark.parametrize("status", [404, 500])
def test_failed_acquisition_refuses(chamber, status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        reader.acquire_scorecard(CHAMBERS[chamber][0], context((page(chamber),), status))


def test_unknown_edition_refuses_before_acquisition(chamber):
    with pytest.raises(ScorecardSourceError, match="not been qualified"):
        reader.acquire_scorecard(replace(CHAMBERS[chamber][0], year="2024"), context(()))


def test_stable_identifiers_across_opaque_receipts(chamber):
    first, second = acquire(chamber, page(chamber)), acquire(chamber, page(chamber))
    for table, field in (("scorecard_items", "item_id"), ("scorecard_members", "publisher_member_key")):
        assert [r[field] for r in first[table]] == [r[field] for r in second[table]]


def test_list_checks_both_native_chambers_and_refuses_failed_house():
    senate, house = page("Senate"), page("House")
    assert reader.list_scorecards(context((senate, house))) == reader.EDITIONS
    changed = house.replace(b'<footer class="site-footer">FreedomWorks</footer>', b"")
    with pytest.raises(ScorecardSourceError):
        reader.list_scorecards(context((senate, changed)))


@pytest.mark.parametrize("role", ["US Representative", "US Resident Commissioner", "US Delegate"])
def test_all_native_house_roles_are_retained(role):
    tables = acquire("House", page("House", role=role))
    assert all(json.loads(r["notes_text"])["role"] == role for r in tables["scorecard_members"])


def test_multiple_actions_on_same_bill_have_distinct_literal_ids():
    titles = ("On S.Amdt. 1840 to H.R. 7888 (118th)", "H.R. 7888: Final passage")
    tables = acquire("House", page("House", titles=titles))
    assert len({r["item_id"] for r in tables["scorecard_items"]}) == 2
    assert all(
        any(c["kind"] == "bill" and c["citation_text"] == "H.R. 7888" for c in json.loads(r["references_json"]))
        for r in tables["scorecard_items"]
    )


def test_duplicate_districts_preserve_distinct_native_member_ids():
    tables = acquire("House", page("House"))
    assert [r["district"] for r in tables["scorecard_members"]] == ["1", "1"]
    assert len({r["publisher_member_key"] for r in tables["scorecard_members"]}) == 2


def test_native_tooltip_occurrences_preserve_literal_text_and_locator(chamber):
    body = page(chamber).replace(
        b"<strong>60%</strong>",
        b'<strong>60%</strong><span class="score-tooltiptext">N/A</span>'
        b'<span class="score-tooltiptext">Publisher explanation.</span>',
    )
    tables = acquire(chamber, body)
    rating = tables["scorecard_member_ratings"][1]
    assert json.loads(rating["notes_text"])["tooltip_occurrences"] == [
        {"text": "N/A", "source_path": "html:#vote-table/tbody/tr[0]/.card-scores/li[1]/.score-tooltiptext[0]"},
        {
            "text": "Publisher explanation.",
            "source_path": "html:#vote-table/tbody/tr[0]/.card-scores/li[1]/.score-tooltiptext[1]",
        },
    ]
    assert rating["value_text"] == "60%"
    assert tables["scorecard_members"][0]["eligibility_text"] is None
    assert all(row["eligibility_text"] is None for row in tables["scorecard_member_item_results"])


def test_tooltip_change_on_reread_refuses(chamber):
    body = page(chamber).replace(
        b"<strong>60%</strong>", b'<strong>60%</strong><span class="score-tooltiptext">N/A</span>'
    )
    end = body.replace(
        b'class="score-tooltiptext">N/A', b'class="score-tooltiptext">Member was excluded from this score.'
    )
    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(chamber, body, end)


def test_blank_tooltip_is_a_literal_occurrence(chamber):
    body = page(chamber).replace(
        b"<strong>60%</strong>", b'<strong>60%</strong><span class="score-tooltiptext"></span>'
    )
    notes = json.loads(acquire(chamber, body)["scorecard_member_ratings"][1]["notes_text"])
    assert notes["tooltip_occurrences"][0]["text"] == ""
