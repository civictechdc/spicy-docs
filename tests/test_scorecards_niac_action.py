"""Native score decimals, composite item flags, bounded CSV closure and source drift."""

import csv
import io
import json
from collections import Counter
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import niac_action as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def csv_bytes(fields, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def fixture():
    loader_url = reader.INDEX + "_next/static/chunks/933-abc123.js"
    urls = [
        reader.INDEX + "data/" + name + "?v=1234"
        for name in ["scores_wide.csv", "scores_columns_meta.csv", "manual_scoring_meta.csv"]
    ]
    columns = ["H.R.23 — Native composite action", "Manual committee amendment"]
    fields = [*reader.MEMBER_FIELDS, *reader.METRIC_FIELDS, *columns, columns[0] + "_cosponsor", columns[0] + "_absent"]
    members = []
    for identifier, chamber, name in [("S000001", "SENATE", "Native, Senate"), ("H000001", "HOUSE", "Native House")]:
        member = dict.fromkeys(fields, "")
        member.update(
            full_name=name,
            party="Democratic",
            state="Maryland",
            chamber=chamber,
            bioguide_id=identifier,
            district="04" if chamber == "HOUSE" else "",
            in_office="0" if chamber == "SENATE" else "1",
        )
        for field in reader.METRIC_FIELDS:
            member[field] = (
                "A+"
                if field.startswith("Grade")
                else "75.12345678901234567890"
                if field.startswith("Percent")
                else "4.0"
            )
        member[columns[0]] = "-2.50"
        member[columns[1]] = "2.0"
        member[columns[0] + "_cosponsor"] = "0.0"
        member[columns[0] + "_absent"] = "1"
        members.append(member)
    items = []
    for index, column in enumerate(columns):
        item = dict.fromkeys(reader.META_FIELDS, "")
        item.update(
            column=column,
            type="BILL" if index == 0 else "MANUAL",
            display_name=column,
            bill_number="H.R.23",
            categories="Iran",
            action_types="vote; cosponsor" if index == 0 else "Committee Vote",
            position_to_score="OPPOSE" if index == 0 else "SUPPORT",
            points="-2.50" if index == 0 else "4",
            tracker_only="1" if index == 0 else "0",
            congress_url="https://www.congress.gov/bill/119th-congress/house-bill/23" if index == 0 else "",
        )
        items.append(item)
    return {
        reader.PUBLISHER: f'<html><a href="{reader.INDEX}">NIAC Action Congressional Scorecard</a></html>'.encode(),
        reader.INDEX: b'<html><h1>NIAC Action Scorecard</h1><script src="/_next/static/chunks/933-abc123.js"></script></html>',
        loader_url: b'let t="".concat(e,"?v=").concat("1234");n("/data/scores_wide.csv");n("/data/scores_columns_meta.csv");n("/data/manual_scoring_meta.csv");',
        urls[0]: csv_bytes(fields, members),
        urls[1]: csv_bytes(reader.META_FIELDS, items),
        urls[2]: csv_bytes(
            ["label", "score", "custom_scoring_description"],
            [
                {
                    "label": "Native manual action",
                    "score": "2.0",
                    "custom_scoring_description": "Supported amendment but supported bill",
                }
            ],
        ),
    }, urls


def run(data, *, mutate=None, status=None, resolved=None):
    seen = Counter()

    def fetch(url):
        seen[url] += 1
        body = mutate(url, seen[url], data[url]) if mutate else data[url]
        return CapturedBodyResponse(
            url,
            resolved(url) if resolved else url,
            status(url) if status else 200,
            "text/csv" if ".csv" in url else "text/html",
            "2026-10-04T00:00:00Z",
            body,
        )

    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())})
    edition = reader.list_scorecards(context)[0]
    return reader.acquire_scorecard(edition, context)


def test_native_points_grades_and_flags_survive_without_official_action_inference():
    data, _ = fixture()
    result = run(data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 2
    assert len(result.tables["scorecard_metrics"]) == 16
    assert len(result.tables["scorecard_member_ratings"]) == 32
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert result.tables["scorecards"][0]["year_text"] is None
    ratings = result.tables["scorecard_member_ratings"]
    assert any(r["value_number"] == "75.12345678901234567890" for r in ratings)
    assert all(r["value_number"] is None for r in ratings if r["value_text"] == "A+")
    outcomes = result.tables["scorecard_member_item_results"]
    assert any(r["contribution_number"] == "-2.50" and json.loads(r["reason_text"])["absent"] == "1" for r in outcomes)
    assert all(r["action_text"] is None for r in outcomes)
    assert any(json.loads(m["notes_text"])["in_office"] == "0" for m in result.tables["scorecard_members"])
    items = result.tables["scorecard_items"]
    assert any(i["item_kind_text"] == "Committee Vote" for i in items)
    assert all(i["roll_number_text"] is None for i in items)
    assert any(ref["kind"] == "url" for i in items for ref in json.loads(i["references_json"]))
    assert any(
        p["counts_toward_metric"] == "false" and p["weight_text"] == "-2.50"
        for p in result.tables["scorecard_metric_items"]
    )


def test_member_keys_do_not_depend_on_source_row_order():
    data, urls = fixture()
    first = run(data)
    fields, rows = reader._csv(type("Document", (), {"body": data[urls[0]]})())
    data[urls[0]] = csv_bytes(fields, list(reversed(rows)))
    second = run(data)
    assert {m["publisher_member_key"] for m in first.tables["scorecard_members"]} == {
        m["publisher_member_key"] for m in second.tables["scorecard_members"]
    }


def test_blank_item_points_do_not_become_zero_or_official_actions():
    data, urls = fixture()
    fields, rows = reader._csv(type("Document", (), {"body": data[urls[0]]})())
    rows[0]["Manual committee amendment"] = ""
    rows[1]["H.R.23 — Native composite action"] = ""
    data[urls[0]] = csv_bytes(fields, rows)
    result = run(data)
    outcomes = result.tables["scorecard_member_item_results"]
    assert len(outcomes) == 4
    assert any(
        r["result_text"] == "" and r["contribution_text"] == "" and r["contribution_number"] is None for r in outcomes
    )


@pytest.mark.parametrize(
    "fault",
    [
        "truncated",
        "duplicate-header",
        "partial-row",
        "duplicate-member",
        "unknown-column",
        "bad-flag",
        "bad-grade",
        "orphan-metadata",
    ],
)
def test_incomplete_csv_or_source_shape_drift_refuses_entire_scope(fault):
    data, urls = fixture()
    if fault == "truncated":
        data[urls[0]] = data[urls[0]].rstrip(b"\n")
    elif fault == "duplicate-header":
        data[urls[0]] = data[urls[0]].replace(b"full_name,party", b"full_name,full_name", 1)
    elif fault == "partial-row":
        data[urls[0]] += b"only-one-field\n"
    elif fault == "orphan-metadata":
        data[urls[1]] = data[urls[1]].replace(b"Manual committee amendment", b"Missing native score column")
    else:
        fields, rows = reader._csv(type("Document", (), {"body": data[urls[0]]})())
        if fault == "duplicate-member":
            rows[1]["bioguide_id"] = rows[0]["bioguide_id"]
        elif fault == "unknown-column":
            fields.append("Unreviewed metric")
            for row in rows:
                row["Unreviewed metric"] = "7"
        elif fault == "bad-flag":
            rows[0]["H.R.23 — Native composite action_absent"] = "yes"
        else:
            rows[0]["Grade"] = "Gold"
        data[urls[0]] = csv_bytes(fields, rows)
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_changed_final_native_score_refuses_update():
    data, urls = fixture()
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        run(data, mutate=lambda url, n, body: body.replace(b"-2.50", b"-2.51") if url == urls[0] and n == 2 else body)


def test_http_failure_is_not_an_empty_scorecard():
    data, urls = fixture()
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        run(data, status=lambda url: 404 if url == urls[0] else 200)


def test_actual_capture_resolved_urls_support_every_row():
    data, _ = fixture()
    result = run(data, resolved=lambda url: url + ("&" if "?" in url else "?") + "original-rendition=1")
    assert all("original-rendition=1" in row["source_url"] for rows in result.tables.values() for row in rows)


def test_source_loader_change_or_broken_publisher_link_refuses():
    data, _ = fixture()
    data[reader.PUBLISHER] = b"<html>No scorecard link</html>"
    with pytest.raises(ScorecardSourceError, match="publisher"):
        run(data)


def test_native_na_normalizes_in_measurement_columns_and_retains_literal():
    data, urls = fixture()
    data[urls[0]] = data[urls[0]].replace(b"A+", b"NA")
    result = run(data)
    grades = [r for r in result.tables["scorecard_member_ratings"] if ":Grade" in r["metric_id"]]
    assert all(r["value_text"] == "N/A" and r["value_number"] is None for r in grades)
    assert all(json.loads(r["notes_text"])["native_value"] == "NA" for r in grades)


def test_explicit_zero_flags_on_empty_point_cells_are_not_omitted():
    data, urls = fixture()
    fields, rows = reader._csv(type("Document", (), {"body": data[urls[0]]})())
    rows[0]["H.R.23 — Native composite action"] = ""
    rows[0]["H.R.23 — Native composite action_cosponsor"] = "0.0"
    rows[0]["H.R.23 — Native composite action_absent"] = "0"
    data[urls[0]] = csv_bytes(fields, rows)
    result = run(data)
    point = next(
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == "bioguide:S000001" and "H.R.23" in r["item_id"]
    )
    assert point["result_text"] == point["contribution_text"] == ""
    assert point["action_text"] is None and point["eligibility_text"] is None
    assert point["contribution_number"] is None
    assert json.loads(point["reason_text"]) == {"cosponsor": "0.0", "absent": "0"}
    assert len(result.tables["scorecard_member_item_results"]) == 4
