"""Original composite weights, source participation gaps, contradictory symbols and complete scope."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources.scorecards import us_chamber_2019 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/us_chamber_2019/synthetic.json"


def context(*, mutate=None, repeat=None, status=200, script=None, method=None, resolved=None):
    source = json.loads(FIXTURE.read_text())
    if mutate:
        mutate(source)
    markup = (
        '<html><head><link rel="canonical" href="'
        + reader.INDEX
        + '"></head><body><h1 class="page-title">How They Voted 2019</h1><div id="htv_app"></div><script>"sites\\/all\\/modules\\/custom\\/htv_vue\\/js\\/dist\\/static\\/js\\/app.js":1</script></body></html>'
    ).encode()
    prose = (
        f"{reader.COMPOSITE}\n{reader.PERIOD}\n"
        "includes 18 House and nine Senate votes\n"
        "It does not reset for a break in service or from a move from one chamber to the other.\n"
        f"performance of all other members of their party\n{reader.BONUS}"
    )
    method_html = ('<html><body><div class="field-name-body">' + prose + "</div></body></html>").encode()
    bodies = {
        "index": markup,
        "renderer": script or "\n".join(reader.DISPLAY_RULES).encode(),
        "method": method or method_html,
    }
    bodies.update({name: json.dumps(value).encode() for name, value in source.items()})
    stable = deepcopy(bodies)
    if repeat:
        repeat(stable)
    queues = {reader.URLS[name]: [body, stable[name]] for name, body in bodies.items()}
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(
            url, resolved or url, status, "application/json", "2026-10-04T00:00:00Z", queues[url].pop(0)
        )

    captures = []

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    return ScorecardContext(fetch, capture), calls


def acquire(**kwargs):
    ctx, calls = context(**kwargs)
    return reader.acquire_scorecard(reader.EDITION, ctx), calls


def test_complete_composite_preserves_published_metrics_component_weights_and_real_period():
    result, calls = acquire()
    tables = result.tables
    assert len(calls) == 14
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_member_ratings"]) == 15
    assert len(tables["scorecard_metrics"]) == 5
    assert len(tables["scorecard_items"]) == 31
    assert len(tables["scorecard_member_item_results"]) == 50
    assert [
        (row["component_metric_id"], row["weight_text"], row["weight_number"])
        for row in tables["scorecard_metric_components"]
    ] == [("votesscore", "80%", "80"), ("leadershipscore", "10%", "10"), ("bipartisanshipscore", "10%", "10")]
    edition = tables["scorecards"][0]
    assert edition["year_text"] == "2019" and edition["congress_text"] == "116"
    assert edition["timespan_text"] == reader.PERIOD
    assert "January of 2020" in json.loads(edition["periods_json"])[0]["period_text"]
    na = next(row for row in tables["scorecard_member_ratings"] if row["value_text"] == "N/A")
    assert na["value_number"] is None and na["value_status_text"] == "N/A"
    assert json.loads(na["notes_text"])["literal_source_value"] == "NA"
    annual = [row for row in tables["scorecard_member_ratings"] if row["metric_id"] == "annual"]
    assert all(row["value_text"] == "43%" for row in annual)
    assert json.loads(annual[0]["notes_text"])["additional_credit_disclosure"] == reader.BONUS
    assert json.loads(annual[1]["notes_text"])["additional_credit_disclosure"] is None
    assert all(
        row["source_url"] == calls[int(row["capture_id"].removeprefix("synthetic-")) - 1]
        for rows in tables.values()
        for row in rows
    )


def test_catalog_only_item_has_no_invented_results_and_leadership_has_no_invented_roll():
    result, _ = acquire()
    tables = result.tables
    missing = next(row for row in tables["scorecard_items"] if row["publisher_item_id"] == "hl41")
    assert missing["bill_citation_text"] == "H.R. 99"
    assert missing["roll_number_text"] is None and missing["congress_text"] is None and missing["session_text"] is None
    assert not [row for row in tables["scorecard_member_item_results"] if row["item_id"] == missing["item_id"]]
    assert [row["metric_id"] for row in tables["scorecard_metric_items"] if row["item_id"] == missing["item_id"]] == [
        "leadershipscore"
    ]
    counts = json.loads(tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["catalog_without_disclosed_cells"] == {"house": ["hl41"], "senate": []}
    assert all(row["weight_number"] is None for row in tables["scorecard_metric_items"])


def test_member_context_and_native_legend_keep_compound_rolls_cosponsorship_and_blank_cells():
    result, _ = acquire()
    tables = result.tables
    compound = next(row for row in tables["scorecard_items"] if row["publisher_item_id"] == "s1")
    assert compound["roll_number_text"] == "14 (2nd session)"
    assert compound["session_text"] == "2"
    assert json.loads(compound["references_json"])[1]["roll_number_text"] == "14"
    cells = tables["scorecard_member_item_results"]
    vote_blank = next(row for row in cells if row["metric_id"] == "votesscore" and row["result_text"] == "")
    assert vote_blank["reason_text"] == "No Recorded Vote" and vote_blank["action_text"] is None
    leader_blank = next(row for row in cells if row["metric_id"] == "leadershipscore" and row["result_text"] == "")
    assert leader_blank["action_text"] is None and leader_blank["reason_text"] == ""
    leader_positive = next(row for row in cells if row["metric_id"] == "leadershipscore" and row["result_text"] == "+")
    assert leader_positive["action_text"] == "Cosponsored Chamber-endorsed bill"
    assert all(row["counts_toward_metric"] is None and row["contribution_number"] is None for row in cells)
    members = tables["scorecard_members"]
    assert all(row["identifiers_json"] == "[]" and row["eligibility_text"] is None for row in members)
    assert json.loads(members[1]["notes_text"])["source_party_leader_advisory"] == reader.ADVISORY
    assert json.loads(members[0]["notes_text"])["facts"] == "Top 10% in Annual Score;#2 Leadership Score in Delegation"


def test_source_symbol_target_contradiction_survives_without_silent_correction():
    result, _ = acquire()
    tables = result.tables
    item = next(row for row in tables["scorecard_items"] if row["publisher_item_id"] == "hl20")
    assert item["publisher_position_text"] == "Oppose"
    cell = next(
        row
        for row in tables["scorecard_member_item_results"]
        if row["item_id"] == item["item_id"] and row["result_text"] == "+"
    )
    assert cell["action_text"] == "Cosponsored Chamber-endorsed bill"
    source = next(row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "native-display")
    conflicts = json.loads(source["methodology_text"])["native_leadership_position_symbol_conflicts"]
    assert len(conflicts) == 1
    assert conflicts[0]["native_symbol"] == "+" and conflicts[0]["native_position"] == "Oppose"


@pytest.mark.parametrize(
    "case",
    [
        "missing-vote",
        "missing-column",
        "unknown-field",
        "unknown-token",
        "metric-grade",
        "boolean-district",
        "duplicate-context",
        "missing-known-catalog-item",
        "new-catalog-only-item",
        "restored-catalog-grid",
        "roll-link-mismatch",
        "wrong-compound-session",
    ],
)
def test_truncated_or_unreviewed_source_shape_refuses(case):
    def mutate(source):
        if case == "missing-vote":
            source["bills/house"].pop(0)
        elif case == "missing-column":
            del source["house"][0]["h1"]
        elif case == "unknown-field":
            source["house"][0]["adjusted_score"] = "90%"
        elif case == "unknown-token":
            source["house"][0]["h1"] = "Y"
        elif case == "metric-grade":
            source["house"][0]["annual"] = "A+"
        elif case == "boolean-district":
            source["house"][0]["district"] = True
        elif case == "duplicate-context":
            source["house"].append(deepcopy(source["house"][0]))
        elif case == "missing-known-catalog-item":
            source["bills/house"].pop()
        elif case == "new-catalog-only-item":
            new = deepcopy(source["bills/house"][-1])
            new["bill_id"] = "hl42"
            source["bills/house"].append(new)
        elif case == "restored-catalog-grid":
            source["house"][0]["hl41"] = ""
        elif case == "roll-link-mismatch":
            source["bills/senate"][0]["roll"] = "15 (2nd session)"
        elif case == "wrong-compound-session":
            source["bills/senate"][0]["link"] = source["bills/senate"][0]["link"].replace("session=2", "session=1")

    with pytest.raises(ScorecardSourceError):
        acquire(mutate=mutate)


def test_native_symbol_mapping_drift_refuses_unchanged_legend_prose():
    altered = "\n".join(reader.DISPLAY_RULES).replace('"+":["endorsed","Endorsed"]', '"+":["opposed","Opposed"]')
    assert "Cosponsored Chamber-endorsed bill" in altered
    with pytest.raises(ScorecardSourceError, match="display changed"):
        acquire(script=altered.encode())


def test_source_method_weight_drift_refuses_the_full_composite():
    changed = reader.COMPOSITE.replace("80%", "70%")
    method = ('<html><body><div class="field-name-body">' + changed + reader.PERIOD + "</div></body></html>").encode()
    with pytest.raises(ScorecardSourceError, match="weights"):
        acquire(method=method)


def test_stable_reread_refuses_changed_published_component():
    def repeat(bodies):
        data = json.loads(bodies["house"])
        data[0]["annual"] = "99%"
        bodies["house"] = json.dumps(data).encode()

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(repeat=repeat)


@pytest.mark.parametrize("status", [404, 429, 500])
def test_source_failure_never_becomes_zero_members(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


def test_archive_redirection_must_retain_original_publisher_route():
    with pytest.raises(ScorecardSourceError, match="escaped"):
        acquire(resolved="https://web.archive.org/web/20201103223909id_/https://www.uschamber.com/other")


def test_wrong_edition_refuses_before_acquisition():
    ctx, calls = context()
    with pytest.raises(ScorecardSourceError, match="2019"):
        reader.acquire_scorecard(replace(reader.EDITION, year="2020"), ctx)
    assert calls == []


def test_discovery_checks_original_index_renderer_and_contemporaneous_method():
    ctx, calls = context()
    assert reader.list_scorecards(ctx) == (reader.EDITION,)
    assert calls == [reader.URLS[name] for name in ("index", "renderer", "method")]
