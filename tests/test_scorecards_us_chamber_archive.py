"""Archival source authority, complete native grids, and literal Chamber observations."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources.scorecards import us_chamber_archive as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/us_chamber_archive/synthetic.json"


def context(*, mutate=None, repeat=None, status=200, script=None, index=None, resolved=None):
    source = json.loads(FIXTURE.read_text())
    if mutate:
        mutate(source)
    declaration = "\n".join(
        [
            reader.VOTE_LEGEND_DECLARATION,
            *reader.DISPLAY_RULES,
            *[
                "var " + variable + " = '" + reader.JSON_PATH + suffix + "';"
                for variable, suffix in (
                    ("houseData", "house.json"),
                    ("senateData", "senate.json"),
                    ("houseBills", "bills/house.json"),
                    ("senateBills", "bills/senate.json"),
                )
            ],
        ]
    ).encode()
    markup = (
        '<html><head><link rel="canonical" href="' + reader.INDEX + '"></head>'
        '<body><h1 class="page-title">How They Voted ' + reader.TITLE + '</h1><div id="htv_app"></div>'
        '<script>"sites\\/all\\/modules\\/custom\\/htv_vue\\/js\\/dist\\/htv_app.js":1</script></body></html>'
    ).encode()
    bodies = {"index": index or markup, "renderer": script or declaration}
    bodies.update({name: json.dumps(value).encode() for name, value in source.items()})
    stable = deepcopy(bodies)
    if repeat:
        repeat(stable)
    queues = {reader.URLS[name]: [body, stable[name]] for name, body in bodies.items()}
    calls = []

    def fetch(url):
        calls.append(url)
        target = resolved or url
        return CapturedBodyResponse(url, target, status, "application/json", "2026-10-04T00:00:00Z", queues[url].pop(0))

    captures = []

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    return ScorecardContext(fetch, capture), calls


def acquire(**kwargs):
    ctx, calls = context(**kwargs)
    return reader.acquire_scorecard(reader.EDITION, ctx), calls


def test_complete_native_arrays_preserve_ratings_blanks_symbols_and_source_custody():
    result, calls = acquire()
    assert len(calls) == 12
    tables = result.tables
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_items"]) == 5
    assert len(tables["scorecard_member_item_results"]) == 9
    assert len(tables["scorecard_member_ratings"]) == 8
    annual = [row for row in tables["scorecard_member_ratings"] if row["metric_id"] == "annual"]
    assert [(row["value_text"], row["value_number"]) for row in annual] == [
        ("S", None),
        ("50%", "50"),
        ("N/A", None),
        ("50%", "50"),
    ]
    assert json.loads(annual[2]["notes_text"])["literal_source_value"] == "n/a"
    cumulative = [row for row in tables["scorecard_member_ratings"] if row["metric_id"] == "cumulative"]
    assert cumulative[0]["value_text"] == "" and cumulative[0]["value_number"] is None
    assert cumulative[2]["value_text"] == "0%" and cumulative[2]["value_number"] == "0"
    cells = tables["scorecard_member_item_results"]
    assert [row["result_text"] for row in cells] == ["+", "s", "-", "?", "", "", "+", "p", "-"]
    assert all(row["action_text"] is None and row["counts_toward_metric"] is None for row in cells)
    assert cells[0]["reason_text"] == '"Correct" vote'
    assert cells[4]["reason_text"].startswith("Empty native cell")
    assert all(
        row["source_url"] == calls[int(row["capture_id"].removeprefix("synthetic-")) - 1]
        for rows in tables.values()
        for row in rows
    )
    method = json.loads(tables["scorecard_methodologies"][0]["methodology_text"])
    assert method["source_custody"]["index"]["archive_url"] == reader.URLS["index"]
    assert method["source_custody"]["index"]["archive_timestamp"] == "20190703155934"


def test_duplicate_publisher_ids_keep_distinct_contexts_without_bioguide_assertion():
    result, _ = acquire()
    members = result.tables["scorecard_members"]
    duplicated = [row for row in members if row["publisher_member_id"] == "T000469"]
    assert len(duplicated) == 2
    assert duplicated[0]["publisher_member_key"] != duplicated[1]["publisher_member_key"]
    assert all(row["identifiers_json"] == "[]" for row in duplicated)
    result2, _ = acquire(mutate=lambda data: data["house"].reverse())
    assert {row["publisher_member_key"] for row in result2.tables["scorecard_members"]} == {
        row["publisher_member_key"] for row in members
    }


def test_multiple_actions_on_one_bill_and_nomination_keep_independent_item_scope():
    result, _ = acquire()
    items = result.tables["scorecard_items"]
    passage, conference, nomination = items[2:]
    assert passage["bill_citation_text"] == conference["bill_citation_text"] == "H.R. 6"
    assert passage["item_id"] != conference["item_id"]
    assert (passage["roll_number_text"], conference["roll_number_text"]) == ("210", "221")
    assert conference["publisher_position_text"] is None
    assert passage["publisher_position_text"] == "supports"
    assert items[1]["publisher_position_text"] == "urges your support"
    assert nomination["bill_citation_text"] is None
    assert json.loads(nomination["references_json"])[0]["kind"] == "nomination"
    assert nomination["item_date_text"] is None
    assert (nomination["congress_text"], nomination["session_text"]) == ("115", "2")
    assert items[0]["congress_text"] is None and items[0]["session_text"] is None
    assert result.tables["scorecard_metric_components"] == []
    assert [row["name"] for row in result.tables["scorecard_metrics"]] == ["Annual Score", "Cumulative Score"]


@pytest.mark.parametrize(
    "case",
    [
        "unknown-field",
        "missing-cell",
        "unknown-symbol",
        "missing-item",
        "duplicate-context",
        "truncated-item",
        "roll-link-mismatch",
        "grade-conversion",
        "district-type",
        "unknown-chamber",
    ],
)
def test_incomplete_or_drifted_native_source_refuses(case):
    def mutate(source):
        if case == "unknown-field":
            source["house"][0]["hidden_score"] = "20%"
        elif case == "missing-cell":
            del source["house"][0]["2"]
        elif case == "unknown-symbol":
            source["house"][0]["1"] = "Y"
        elif case == "missing-item":
            source["bills/house"].pop()
        elif case == "duplicate-context":
            source["house"].append(deepcopy(source["house"][0]))
        elif case == "truncated-item":
            del source["bills/senate"][0]["roll"]
        elif case == "roll-link-mismatch":
            source["bills/senate"][0]["roll"] = 211
        elif case == "grade-conversion":
            source["house"][0]["annual"] = "A+"
        elif case == "district-type":
            source["house"][0]["district"] = True
        elif case == "unknown-chamber":
            source["house"][0]["chamber"] = "state-house"

    with pytest.raises(ScorecardSourceError):
        acquire(mutate=mutate)


def test_changed_archival_reread_refuses_the_whole_snapshot():
    def repeat(bodies):
        members = json.loads(bodies["house"])
        members[0]["annual"] = "100%"
        bodies["house"] = json.dumps(members).encode()

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(repeat=repeat)


@pytest.mark.parametrize("status", [404, 429, 500])
def test_unavailable_original_archive_is_not_an_empty_edition(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


def test_archive_redirect_must_retain_selected_publisher_source_identity():
    with pytest.raises(ScorecardSourceError, match="escaped"):
        acquire(resolved="https://web.archive.org/web/20190703155934id_/https://www.uschamber.com/other")


def test_native_renderer_mapping_or_symbol_semantics_drift_refuses():
    with pytest.raises(ScorecardSourceError, match="semantics changed"):
        acquire(script=b"unknown renderer")


def test_altered_native_symbol_mapping_refuses_with_unchanged_legend_prose():
    altered = "\n".join([reader.VOTE_LEGEND_DECLARATION, *reader.DISPLAY_RULES]).replace(
        "'+': ['support', 'Support']", "'+': ['oppose', 'Oppose']"
    )
    declarations = "\n".join(
        "var " + variable + " = '" + reader.JSON_PATH + suffix + "';"
        for variable, suffix in (
            ("houseData", "house.json"),
            ("senateData", "senate.json"),
            ("houseBills", "bills/house.json"),
            ("senateBills", "bills/senate.json"),
        )
    )
    assert ' = "Correct" vote' in altered and ' = "Wrong" vote' in altered
    with pytest.raises(ScorecardSourceError, match="semantics changed"):
        acquire(script=(altered + "\n" + declarations).encode())


def test_wrong_archived_edition_refuses_before_acquisition():
    ctx, calls = context()
    with pytest.raises(ScorecardSourceError, match="2018"):
        reader.acquire_scorecard(replace(reader.EDITION, year="2019"), ctx)
    assert calls == []


def test_discovery_checks_original_index_and_app_authority():
    ctx, calls = context()
    assert reader.list_scorecards(ctx) == (reader.EDITION,)
    assert calls == [reader.URLS["index"], reader.URLS["renderer"]]
