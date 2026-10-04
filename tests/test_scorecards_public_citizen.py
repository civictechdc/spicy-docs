"""Bounded synthetic original shapes; real full-grid qualification stays private."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import public_citizen as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/public_citizen"


@pytest.fixture(autouse=True)
def reviewed_synthetic_scope(monkeypatch):
    monkeypatch.setattr(reader, "HOUSE_STATE_ROWS", {"Alabama": 2, "N.H.": 1})


def acquire(chamber="house", *, mutate=None, repeat=None, status=200, resolved=None):
    data = {name: (FIXTURE / (name + ".html")).read_bytes() for name in ("map", "key", "money", chamber)}
    if mutate:
        mutate(data)
    second = dict(data)
    if repeat:
        repeat(second)
    urls = {reader.MAP: "map", reader.source_url(chamber): chamber, reader.KEY: "key", reader.MONEY: "money"}
    queues = {url: [data[name], second[name]] for url, name in urls.items()}
    captures = []

    def fetch(url):
        return CapturedBodyResponse(
            url, resolved or url, status, "text/html", "2026-10-04T00:00:00Z", queues[url].pop(0)
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    result = reader.acquire_scorecard(reader.edition(chamber), ScorecardContext(fetch, capture))
    return result.tables, captures


def edit(data, name, operation):
    html = BeautifulSoup(data[name], "html.parser")
    operation(html)
    data[name] = str(html).encode()


def test_conflicting_house_periods_preserve_all_cells_descriptions_and_financial_context():
    tables, captures = acquire()
    assert len(captures) == 8
    card = tables["scorecards"][0]
    assert card["year_text"] is None and card["congress_text"] is None
    assert card["timespan_text"] == "1997/1998"
    assert [p["period_text"] for p in json.loads(card["periods_json"])] == ["1997/1998", "1999-2000"]
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_member_item_results"]) == 45
    assert len(tables["scorecard_member_ratings"]) == 3
    assert len(tables["scorecard_items"]) == 34
    assert len(tables["scorecard_metric_items"]) == 15
    items = tables["scorecard_items"]
    assert items[0]["publisher_item_id"] == items[19]["publisher_item_id"] == "1."
    assert items[0]["item_id"] != items[19]["item_id"]
    assert not {i["item_id"] for i in items[15:]} & {r["item_id"] for r in tables["scorecard_member_item_results"]}
    assert all(i["congress_text"] is None and i["session_text"] is None for i in items)
    assert tables["scorecard_metrics"][0]["is_primary"] is None
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["8%", "67%", "67%"]
    assert [r["value_number"] for r in tables["scorecard_member_ratings"]] == ["8", "67", "67"]
    member = tables["scorecard_members"][1]
    assert member["district"] == "AL" and member["publisher_member_id"] is None
    finance = json.loads(member["notes_text"])["financial_fields"]
    assert [f["value_text"] for f in finance] == ["N/A"] * 3
    assert [f["literal_source_value"] for f in finance] == ["NA"] * 3
    assert all(f["source_path"].endswith("td[" + str(21 + n) + "]") for n, f in enumerate(finance))
    assert len(tables["scorecard_metrics"]) == 1
    zeros = [r for r in tables["scorecard_member_item_results"] if r["result_text"] == "0"]
    assert zeros and all(r["reason_text"] is None and r["action_text"] is None for r in zeros)
    assert all(r["counts_toward_metric"] is None for r in tables["scorecard_member_item_results"])
    context = json.loads(
        next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "native-rendition-context")[
            "methodology_text"
        ]
    )
    assert (
        context["source_vote_count_attribution"]["text"]
        == "Vote counts compiled by Synthetic Observer, synthetic counts"
    )
    assert context["source_key_href"].endswith("vchart98/key.htm")
    assert json.loads(items[0]["references_json"])[0]["citation_text"] == "1."
    assert json.loads(items[19]["references_json"])[0]["citation_text"] == "1"
    assert [f["action"] for f in context["source_index_forms"]] == ["allsen_1.IDC", "allhs_1.IDC"]
    assert context["source_custody"]["original_publisher_url"] == reader.original("house")
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_senate_explicit_congress_missing_anchor_literal_glyphs_and_targets():
    tables, _ = acquire("senate")
    assert tables["scorecards"][0]["congress_text"] == "106" and tables["scorecards"][0]["year_text"] is None
    assert len(tables["scorecard_items"]) == 12 and len(tables["scorecard_member_item_results"]) == 48
    assert all(i["congress_text"] == "106" and i["session_text"] is None for i in tables["scorecard_items"])
    assert tables["scorecard_items"][-1]["publisher_item_id"] == "12."
    assert tables["scorecard_items"][2]["amendment_citation_text"] == "Amdt. 29"
    assert tables["scorecard_items"][0]["publisher_position_text"] == "Yes"
    assert tables["scorecard_items"][1]["publisher_position_text"] == "No"
    assert all(i["position_basis"] == "explicit" for i in tables["scorecard_items"])
    cells = tables["scorecard_member_item_results"]
    assert {c["result_text"] for c in cells} == {"+", "-", "O", "I", "P"}
    assert all(c["action_text"] is None and c["contribution_number"] is None for c in cells)
    assert all(c["reason_text"] == "Did not vote" for c in cells if c["result_text"] == "O")
    assert all(m["district"] is None for m in tables["scorecard_members"])


@pytest.mark.parametrize("name", ["map", "key", "money", "house"])
def test_any_missing_complete_html_boundary_refuses(name):
    with pytest.raises(ScorecardSourceError, match="incomplete"):
        acquire(mutate=lambda data: data.__setitem__(name, data[name].replace(b"</html>", b"")))


@pytest.mark.parametrize(
    "mutation",
    [
        lambda s: s.select("table")[1].select("tr")[-1].decompose(),
        lambda s: s.select("table")[1].select("tr")[1].insert_after(s.select("table")[1].select("tr")[1].__copy__()),
        lambda s: s.select("table")[1].select("tr")[1].select("td")[-1].decompose(),
        lambda s: s.select("table")[1].select("tr")[0].select("a")[0].__setitem__("href", "#1"),
        lambda s: setattr(s.select("table")[1].select("tr")[1].select("td")[4], "string", "O"),
        lambda s: setattr(s.select("table")[1].select("tr")[1].select("td")[-4], "string", "A+"),
        lambda s: s.select("table")[2].select("tr")[-1].decompose(),
        lambda s: s.select("table")[2].select("a[name]")[0].__setitem__("name", "2."),
        lambda s: s.body.append(s.new_tag("form")),
        lambda s: setattr(
            s.select("table")[0].select("td")[1], "string", "Public Citizen Vote Chart U.S. House - 1999/2000"
        ),
    ],
)
def test_source_grid_identity_column_occurrence_or_filter_drift_refuses(mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda data: edit(data, "house", mutation))


@pytest.mark.parametrize(
    "name,old,new",
    [
        ("house", b"$1,234", b"$1,235"),
        ("house", b"Synthetic Observer", b"Changed Observer"),
        ("house", b"Synthetic action 1", b"Changed action 1"),
        ("house", b"Bounded synthetic item prose.", b"New publisher explanation."),
        ("house", b"PC Vote = Yes", b"PC Vote = No"),
        ("key", b"synthetic score method", b"changed score method"),
        ("money", b"Synthetic financial-period prose", b"Changed financial-period prose"),
        ("map", b"Synthetic index prose", b"Changed index prose"),
    ],
)
def test_complete_source_reread_compares_every_native_context_and_cell(name, old, new):
    with pytest.raises(ScorecardSourceError, match="reread"):
        acquire(repeat=lambda data: data.__setitem__(name, data[name].replace(old, new)))


@pytest.mark.parametrize(
    "options",
    [
        {"status": 404},
        {"status": 403},
        {"resolved": "https://web.archive.org/web/20041027040416id_/http://example.org/chart.cfm"},
    ],
)
def test_unavailable_or_unrelated_source_is_never_an_empty_edition(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_unreviewed_edition_and_changed_key_refuse():
    selected = replace(reader.edition("house"), year="1998")
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(selected, ScorecardContext(lambda u: None, lambda r, stage: {}))
    with pytest.raises(ScorecardSourceError, match="key"):
        acquire(mutate=lambda d: d.__setitem__("key", d["key"].replace(b"Did not vote", b"Absent or not in Congress")))


def test_repeated_acquisition_keeps_source_identifiers_and_all_attribution_stable():
    first, captures = acquire()
    second, _ = acquire()
    for table in first:
        assert [{k: v for k, v in row.items() if k != "snapshot_id"} for row in first[table]] == [
            {k: v for k, v in row.items() if k != "snapshot_id"} for row in second[table]
        ]
    assert all(
        row["source_url"] == captures[int(row["capture_id"].removeprefix("synthetic-")) - 1][0].resolved_url
        for rows in first.values()
        for row in rows
    )
