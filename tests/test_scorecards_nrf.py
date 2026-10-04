"""Complete native NRF grids, literal source shapes, and refusal boundaries."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import nrf as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/nrf"
EDITION = reader.ScorecardEdition(
    "nrf", "119", reader.INDEX, "2025-2026 Regular Session (119th)", congress="119", chamber="both"
)


def context(*, congress="119", mutate=None, repeat=None, status=200, resolved=None, limit=2000):
    code = {"119": "2391-1848", "114": "2391-269"}[congress]
    urls = {"index": reader.INDEX}
    urls.update({ch: reader.ORIGIN + reader.GRID + code + "/" + ch for ch in ("house", "senate")})
    first = {
        name: (FIXTURE / ("index" if name == "index" else congress + "-" + name)).with_suffix(".html").read_bytes()
        for name in urls
    }
    if mutate:
        mutate(first)
    second = first.copy()
    if repeat:
        repeat(second)
    calls = []
    records = []
    queues = {url: [first[name], second[name]] for name, url in urls.items()}

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(
            url, resolved or url, status, "text/html", "2026-10-04T00:00:00Z", queues[url].pop(0)
        )

    def capture(response, *, stage):
        records.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(records))}

    return ScorecardContext(fetch, capture, max_requests=limit), calls, records


def acquire(**kwargs):
    c, calls, records = context(**kwargs)
    edition = (
        EDITION
        if kwargs.get("congress", "119") == "119"
        else replace(EDITION, edition_id="114", congress="114", title="114th Congress (2015-2016)", is_current=False)
    )
    return reader.acquire_scorecard(edition, c), calls, records


def edit(data, name, operation):
    markup = BeautifulSoup(data[name], "html.parser")
    operation(markup)
    data[name] = str(markup).encode()


def test_source_native_metric_free_grids_preserve_blank_absent_alignment_and_literal_party():
    result, calls, records = acquire()
    assert len(calls) == 6
    assert [s for _, s in records] == [
        "nrf:index",
        "nrf:house",
        "nrf:senate",
        "nrf:house-repeat",
        "nrf:senate-repeat",
        "nrf:index-repeat",
    ]
    tables = result.tables
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_items"]) == 4
    assert len(tables["scorecard_member_item_results"]) == 8
    assert not tables["scorecard_member_ratings"] and not tables["scorecard_metrics"]
    assert not tables["scorecard_metric_items"] and not tables["scorecard_metric_components"]
    rows = tables["scorecard_member_item_results"]
    assert [r["result_text"] for r in rows] == [
        "supports nrf's position",
        "absent",
        "",
        "opposes nrf's position",
        "",
        "supports nrf's position",
        "absent",
        "",
    ]
    assert all(
        r["metric_id"] is None
        and r["participation_id"] is None
        and r["action_text"] is None
        and r["counts_toward_metric"] is None
        for r in rows
    )
    assert rows[2]["reason_text"] == "blank = no data;"
    members = tables["scorecard_members"]
    assert members[1]["district"] == "0"
    assert members[2]["party"] == "null" and members[2]["district"] is None
    assert members[0]["publisher_member_id"] == members[2]["publisher_member_id"]
    assert members[0]["publisher_member_key"] != members[2]["publisher_member_key"]
    assert all(m["identifiers_json"] == "[]" for m in members)
    assert json.loads(members[2]["notes_text"])["literal_source_display"] == "Example, Alice (null-Alabama)"


def test_item_shapes_retain_exact_roll_no_invented_session_or_cosponsorship_and_linked_letters():
    result, _, _ = acquire()
    items = result.tables["scorecard_items"]
    assert [i["item_kind_text"] for i in items] == ["roll_call", "bill", "letter_signing", "cosponsorship"]
    assert items[0]["roll_number_text"] == "62" and items[0]["item_date_text"] == "5/4/2025"
    assert items[0]["session_text"] is None and items[0]["bill_citation_text"] == "H.R. 1"
    assert items[1]["roll_number_text"] is None and items[1]["item_kind_text"] == "bill"
    assert items[2]["bill_citation_text"] is None
    assert items[2]["publisher_position_text"] == "NRF Position: SUPPORT."
    assert all(i["position_basis"] == "explicit" and i["position_source_path"] for i in items)
    method = next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "house:C-2391-99003")
    facts = json.loads(method["methodology_text"])
    assert facts["linked_source_letters"] == [
        {"text": "Key vote letter", "url": "https://nrf.com/synthetic-letter.pdf"}
    ]
    assert facts["linked_letters_acquired"] is False


def test_explicit_no_data_chamber_remains_source_observation_and_committee_actions_do_not_become_floor_rolls():
    result, _, _ = acquire(congress="114")
    assert len(result.tables["scorecard_members"]) == 1
    item = result.tables["scorecard_items"][0]
    assert item["item_kind_text"] == "committee_action" and item["roll_number_text"] is None
    assert item["publisher_position_text"] is None and item["position_basis"] is None
    method = next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "senate:literal-grid")
    assert (
        json.loads(method["methodology_text"])["publisher_no_data_statement"]
        == "No data is available for the senate of this congress."
    )
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["chambers"]["senate"]["observed_complete_html_member_rows"] == 0
    assert counts["chambers"]["house"]["source_declared_member_count"] is None


def test_index_lists_both_source_period_shapes_without_inventing_a_single_year():
    c, _, _ = context()
    editions = reader.list_scorecards(c)
    assert [e.edition_id for e in editions] == ["119", "114"]
    assert [e.is_current for e in editions] == [True, False]
    assert all(e.year is None and e.chamber == "both" for e in editions)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda s: s.select_one("tbody tr td:nth-child(2)").decompose(),
        lambda s: s.select_one("thead tr").append(s.new_tag("th")),
        lambda s: s.select_one("[id='M-2391-99001']").decompose(),
        lambda s: s.select_one("tbody tr").insert_after(s.select_one("tbody tr").__copy__()),
        lambda s: s.select_one("tbody img").__setitem__("alt", "Yea"),
        lambda s: s.select_one("tbody img").__setitem__("src", "/assets/red-X-circle.svg"),
        lambda s: setattr(s.select_one("tbody tr td:nth-child(2)"), "string", "100%"),
        lambda s: s.select_one("#pageTop").append(s.new_tag("select")),
        lambda s: s.select_one("#pageTop").append(s.new_tag("div")),
        lambda s: s.select_one("[class*='_legend__'] img").__setitem__("src", "/assets/red-X-circle.svg"),
        lambda s: setattr(s.select_one("[class*='_bill_desc__'] strong"), "string", "NRF POSITION: MAYBE"),
        lambda s: s.select_one("tbody tr td:first-child a").__setitem__("href", "https://example.com/person"),
    ],
)
def test_changed_or_partial_grid_refuses_without_returning_empty_or_partial_tables(mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda data: edit(data, "house", mutation))


@pytest.mark.parametrize(
    "name,mutation",
    [
        ("house", lambda s: s.select_one("tbody tr").decompose()),
        ("senate", lambda s: s.select_one("tbody img").__setitem__("alt", "supports nrf's position")),
        ("index", lambda s: s.select_one("h2").__setattr__("string", "2027-2028 Regular Session (120th)")),
    ],
)
def test_stable_reread_reconciles_source_population_results_and_edition_links(name, mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(repeat=lambda data: edit(data, name, mutation))


def test_missing_grid_is_not_an_explicit_no_data_statement():
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda data: edit(data, "house", lambda s: s.table.decompose()))


def test_incomplete_document_and_unfinished_stream_refuse():
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda data: data.__setitem__("house", data["house"].replace(b"</main>", b"")))
    with pytest.raises(ScorecardSourceError):
        acquire(
            mutate=lambda data: data.__setitem__(
                "house",
                data["house"].replace(b"<main>", b'<div hidden id="S:0"><main>').replace(b"</main>", b"</main></div>"),
            )
        )


def test_completed_stream_and_trailing_publisher_instrumentation_are_not_false_truncation():
    def stream(data):
        data["house"] = (
            data["house"].replace(b"<main>", b'<div hidden id="S:0"><main>').replace(b"</main>", b"</main></div>")
            + b'<script>$RC("B:0","S:0")</script><script src="/.netlify/scripts/rum"></script>'
        )

    result, _, _ = acquire(mutate=stream)
    assert len(result.tables["scorecard_members"]) == 4


@pytest.mark.parametrize("options", [{"status": 404}, {"resolved": "https://example.com/grid"}, {"limit": 3}])
def test_acquisition_failure_never_becomes_zero_scorecards(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_stable_ids_do_not_depend_on_source_row_order():
    original, _, _ = acquire()

    def reverse(s):
        rows = s.select("tbody tr")
        for row in reversed(rows):
            s.tbody.append(row.extract())

    changed, _, _ = acquire(mutate=lambda data: edit(data, "house", reverse))
    assert {m["publisher_member_key"] for m in original.tables["scorecard_members"]} == {
        m["publisher_member_key"] for m in changed.tables["scorecard_members"]
    }


def test_caller_period_cannot_override_publisher_inventory():
    c, _, _ = context()
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(replace(EDITION, congress="118"), c)
