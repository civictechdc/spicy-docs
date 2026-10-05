"""Synthetic FCNL source controls; complete original qualification stays private."""

import csv
import io
import json
import re
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import fcnl
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/fcnl/synthetic.json"


def inputs():
    return json.loads(FIXTURE.read_text())


def wrapper(data):
    return (
        "<html><script>window.organization = JSON.parse("
        + json.dumps(json.dumps(data["organization"]))
        + ");window.pages = JSON.parse("
        + json.dumps(json.dumps(data["pages"]))
        + ");</script></html>"
    ).encode()


def sheet_csv(sheet):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    columns = sorted(sheet["columns"], key=lambda c: c["order"])
    writer.writerow([sheet["name"]] + [c["name"] for c in columns])
    for member in sheet["row_data"]:
        values = []
        for c in columns:
            value = c["data"].get(str(member["id"]))
            values.append(
                {
                    "voting_record": {1: "Yea", 2: "Nay", 4: "Missed"},
                    "stance_record": {1: "Support", 2: "Oppose", 6: "Missed", 8: "Delegate"},
                    "sponsorship_record": {1: "Primary Sponsor", 2: "Original Cosponsor"},
                }[c["column_type"]][value]
                if value is not None and c["column_type"] in fcnl.LABELS
                else value or ""
            )
        writer.writerow([member["name"], *values])
    return stream.getvalue().encode()


def run(data=None, *, edition=fcnl.EDITION, mutate=None, max_requests=50):
    data = deepcopy(data or inputs())
    seen = {}
    captured = []

    def fetch(url):
        seen[url] = seen.get(url, 0) + 1
        if url == fcnl.INDEX:
            body, content_type, resolved = wrapper(data), "text/html", "https://fcnl.quorum.us/"
        else:
            sheet = next(s for s in data["sheets"] if s["public_slug"] in url)
            is_csv = "format=csv" in url
            body = sheet_csv(sheet) if is_csv else json.dumps(sheet).encode()
            content_type, resolved = ("text/csv" if is_csv else "application/json"), url
        response = CapturedBodyResponse(url, resolved, 200, content_type, "2026-10-05T00:00:00Z", body)
        return mutate(response, seen[url]) if mutate else response

    def capture(response, *, stage):
        identity = str(uuid4())
        captured.append((response, stage, identity))
        return {"capture_id": identity}

    context = ScorecardContext(fetch, capture, max_requests=max_requests)
    return fcnl.acquire_scorecard(edition, context), context, captured


def test_campaign_preserves_actions_context_and_blanks_without_scores():
    result, context, captured = run()
    tables = result.tables
    assert context._requests == len(captured) == 10
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_items"]) == 9
    assert len(tables["scorecard_member_item_results"]) == 18
    assert not tables["scorecard_member_ratings"]
    assert not tables["scorecard_metrics"]
    assert not tables["scorecard_metric_items"]
    assert tables["scorecards"][0]["congress_text"] is None
    assert tables["scorecards"][0]["year_text"] == "2026"
    assert all(m["period_text"] is None for m in tables["scorecard_members"])
    sponsor = next(i for i in tables["scorecard_items"] if i["item_kind_text"] == "sponsorship_record")
    assert sponsor["bill_citation_text"] == "HCon Res 51"
    assert sponsor["roll_number_text"] is None
    assert sponsor["publisher_position_text"] is None
    assert all(i["position_basis"] == "absent" for i in tables["scorecard_items"])
    assert {i["congress_text"] for i in tables["scorecard_items"]} == {"116", "118", "119"}
    contexts = [json.loads(m["methodology_text"]) for m in tables["scorecard_methodologies"]]
    page = next(m for m in contexts if "selected_page" in m)
    assert "SJ Res 83" in page["selected_page"]["widgets"][0]["props"]["content"]
    mismatch = next(i for i in tables["scorecard_items"] if "SJ Res 93" in i["title"])
    assert mismatch["roll_number_text"] is None
    exact = next(i for i in tables["scorecard_items"] if "SJ Res 90" in i["title"])
    assert exact["roll_number_text"] == "00608" and exact["session_text"] == "1"
    link = next(r for r in json.loads(exact["references_json"]) if r["kind"] == "roll_call_url")
    assert link["source_path"].startswith("capture:")
    assert link["citation_text"].endswith("vote_119_1_00608.htm")
    house = next(m for m in tables["scorecard_members"] if m["chamber_text"] == "House")
    assert house["district"] == "0" and house["state"] == "VT"
    notes = json.loads(house["notes_text"])
    assert notes["display_context"]["district"] == "1"
    assert notes["standalone_context"]["literal_value"] == "VT-0"
    assert all(json.loads(m["identifiers_json"])[0]["scheme"] == "quorum" for m in tables["scorecard_members"])
    blanks = [r for r in tables["scorecard_member_item_results"] if r["result_text"] == ""]
    assert blanks
    assert {json.loads(r["reason_text"])["cache_present"] for r in blanks} == {True, False}
    assert all(r["action_text"] is None for r in tables["scorecard_member_item_results"])


def test_historical_items_keep_current_roster_scope_separate():
    result, _, _ = run(edition=fcnl.HISTORICAL)
    assert len(result.tables["scorecard_items"]) == 5
    assert len(result.tables["scorecard_member_item_results"]) == 10
    assert result.tables["scorecards"][0]["congress_text"] == "118"
    assert all(i["congress_text"] == "118" for i in result.tables["scorecard_items"])
    assert all(m["period_text"] is None for m in result.tables["scorecard_members"])
    assert not result.tables["scorecard_member_ratings"]


def test_fresh_capture_ids_only_change_verified_source_locators():
    first, _, _ = run()
    second, _, _ = run()
    rows = first.tables["scorecard_member_item_results"]
    fresh = second.tables["scorecard_member_item_results"]
    assert first.capture_ids != second.capture_ids
    for old, new in zip(rows, fresh, strict=True):
        assert old["reason_text"] == new["reason_text"]
        assert re.sub(r"(?<=capture:)[^#]+", "<capture>", old["source_path"]) == re.sub(
            r"(?<=capture:)[^#]+", "<capture>", new["source_path"]
        )
        notes = json.loads(old["reason_text"])
        assert old["source_path"].endswith("#" + notes["cache_source_path"])
        cache_id = old["source_path"].split(";cache=capture:", 1)[1].split("#", 1)[0]
        assert cache_id in first.capture_ids


def test_reordering_raw_columns_does_not_change_stable_source_keys():
    original, _, _ = run()
    data = inputs()
    for sheet in data["sheets"]:
        sheet["columns"].reverse()
    reordered, _, _ = run(data)
    for table, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert {r[field] for r in original.tables[table]} == {r[field] for r in reordered.tables[table]}


def test_all_new_original_page_notes_are_retained_literally():
    data = inputs()
    data["pages"][0]["additional_authored_note"] = "Synthetic native qualification note."
    result, _, _ = run(data)
    page = next(
        json.loads(m["methodology_text"])["selected_page"]
        for m in result.tables["scorecard_methodologies"]
        if "selected_page" in json.loads(m["methodology_text"])
    )
    assert page["additional_authored_note"] == "Synthetic native qualification note."


@pytest.mark.parametrize(
    "kind",
    [
        "organization",
        "missing-page",
        "duplicate-page",
        "missing-sheet",
        "new-widget",
        "execute",
        "archive",
        "visibility",
        "missing-context",
        "hidden",
        "new-column-kind",
        "row-count",
        "duplicate-member",
        "source-order",
        "empty-items",
    ],
)
def test_unqualified_or_incomplete_original_scope_refuses(kind):
    data = inputs()
    if kind == "organization":
        data["organization"]["name"] = "Different organization"
    elif kind == "missing-page":
        data["pages"].pop(0)
    elif kind == "duplicate-page":
        data["pages"].append(data["pages"][0])
    elif kind == "missing-sheet":
        data["pages"][0]["widgets"].pop()
    elif kind == "new-widget":
        data["pages"][0]["widgets"].append({"widgetType": 18, "props": {"content": "Synthetic alternative"}})
    elif kind == "execute":
        data["pages"][0]["custom_javascript"] = "notLiteral()"
    elif kind == "archive":
        data["pages"][0]["archived"] = True
    elif kind == "visibility":
        data["pages"][0]["can_access"] = False
    elif kind == "missing-context":
        data["sheets"][0]["columns"].pop(0)
    elif kind == "hidden":
        data["sheets"][0]["columns"][1]["should_hide_column_on_public"] = True
    elif kind == "new-column-kind":
        data["sheets"][0]["columns"][1]["column_type"] = "computed_score"
    elif kind == "row-count":
        data["sheets"][0]["row_count"] += 1
    elif kind == "duplicate-member":
        data["sheets"][0]["row_data"][1] = data["sheets"][0]["row_data"][0]
    elif kind == "source-order":
        data["sheets"][0]["columns"][1]["order"] = 0
    elif kind == "empty-items":
        data["sheets"][0]["columns"] = data["sheets"][0]["columns"][:1]
    with pytest.raises(ScorecardSourceError):
        run(data)


@pytest.mark.parametrize(
    "ordinal,kind",
    [(n, k) for n in (1, 2) for k in ("empty", "truncate", "header", "enum", "cache", "csv-eof", "csv-order", "mime")]
    + [(2, "note")],
)
def test_native_response_drift_or_partial_inputs_refuse(ordinal, kind):
    from dataclasses import replace

    def mutate(response, at):
        if at != ordinal:
            return response
        if kind in {"empty", "truncate", "note"} and response.requested_url == fcnl.INDEX:
            if kind == "empty":
                return replace(response, body=b"")
            if kind == "truncate":
                return replace(response, body=response.body[:-7])
            if ordinal == 1:
                return response
            return replace(
                response, body=response.body.replace(b"Synthetic source disclaimer.", b"Changed disclaimer.")
            )
        if "NhDVdXjeEeQBmhXgPdbP" not in response.requested_url:
            return response
        if kind == "mime":
            return replace(response, content_type="text/html")
        if "format=csv" not in response.requested_url:
            data = json.loads(response.body)
            if kind == "header":
                data["columns"][1]["name"] = "Unmatched visible header"
            elif kind == "enum":
                data["columns"][1]["data"]["11"] = 999
            elif kind == "cache":
                data["columns"][1]["data"]["11"] = 2
            else:
                return response
            return replace(response, body=json.dumps(data).encode())
        if kind == "csv-eof":
            return replace(response, body=response.body.splitlines(keepends=True)[0])
        if kind == "csv-order":
            lines = response.body.splitlines(keepends=True)
            return replace(response, body=b"".join([lines[0], lines[2], lines[1]]))
        return response

    with pytest.raises(ScorecardSourceError):
        run(mutate=mutate)


@pytest.mark.parametrize("status", [403, 404, 429, 502])
def test_failed_original_is_preserved_as_refusal_not_empty_edition(status):
    from dataclasses import replace

    with pytest.raises(ScorecardSourceError):
        run(mutate=lambda response, at: replace(response, status_code=status))


def test_request_budget_refuses_partial_scopes():
    with pytest.raises(ScorecardSourceError, match="budget"):
        run(max_requests=9)


def test_unselected_cache_members_remain_metadata_not_new_rows():
    data = inputs()
    data["sheets"][0]["columns"][1]["data"]["99"] = 1
    result, _, _ = run(data)
    assert len(result.tables["scorecard_members"]) == 4
    assert all(m["publisher_member_id"] != "99" for m in result.tables["scorecard_members"])
    metadata = [json.loads(m["methodology_text"]) for m in result.tables["scorecard_methodologies"]]
    assert any(m.get("cache_outside_selected_roster") == {"99": 1} for m in metadata)


def test_literal_assignment_refuses_duplicate_and_invalid_json_without_executing():
    from dataclasses import replace

    def duplicate(response, at):
        if response.requested_url == fcnl.INDEX:
            return replace(
                response, body=response.body.replace(b"</script>", b';window.pages = JSON.parse("[]");</script>')
            )
        return response

    with pytest.raises(ScorecardSourceError):
        run(mutate=duplicate)


def test_literal_publisher_listing_and_unsupported_selector():
    fixture = inputs()
    context = ScorecardContext(
        lambda url: CapturedBodyResponse(
            url, "https://fcnl.quorum.us/", 200, "text/html", "2026-10-05T00:00:00Z", wrapper(fixture)
        ),
        lambda response, **kw: {"capture_id": str(uuid4())},
    )
    assert fcnl.list_scorecards(context) == (fcnl.EDITION, fcnl.HISTORICAL)
    from dataclasses import replace

    with pytest.raises(ScorecardSourceError):
        fcnl.acquire_scorecard(replace(fcnl.EDITION, edition_id="unknown"), context)
