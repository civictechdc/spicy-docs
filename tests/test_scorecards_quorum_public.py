"""Synthetic native JSON/CSV witnesses exercise complete public-sheet admission."""

import copy
import json

import pytest

from spicy_docs.sources.scorecards import quorum_public as quorum
from spicy_docs.sources.scorecards.common import (
    Bundle,
    ScorecardContext,
    ScorecardEdition,
    ScorecardSourceError,
    SourceDocument,
)
from spicy_docs.transport.captured import CapturedBodyResponse

SLUG = "SyntheticPublicSheet"


def document(body, url="https://www.quorum.us/api/sheet/" + SLUG + "/", identifier="json"):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode()
    return SourceDocument(
        identifier, CapturedBodyResponse(url, url, 200, "application/json", "2026-10-04T00:00:00Z", body)
    )


def column(identifier, name, kind="custom_number", hidden=False, data=None, order=None):
    return {
        "id": identifier,
        "name": name,
        "column_type": kind,
        "order": identifier if order is None else order,
        "column_data_type": "decimal",
        "should_hide_column_on_public": hidden,
        "archived": False,
        "source_columns": [],
        "data": data or {},
    }


def payload():
    return {
        "id": 1,
        "is_public": True,
        "public_password": None,
        "archived": False,
        "can_fit_in_memory": True,
        "data_type": "person",
        "public_slug": SLUG,
        "name": "Synthetic Sheet",
        "row_count": 2,
        "rows": {"filters": []},
        "row_data": [
            {"id": 101, "firstname": "Avery", "lastname": "Rose", "name": "Rep. Avery Rose (D-CA-1)"},
            {"id": 202, "firstname": "Robin", "lastname": "Lane", "name": "Rep. Robin Lane (R-NY-2)"},
        ],
        "columns": [
            column(1, "State", "field"),
            column(2, "Score", "sum_of_columns"),
            column(3, "Adjustment", hidden=True, data={"101": "-14", "202": None, "999": "30"}),
            column(4, "Weighted", "multiplication_of_columns", hidden=True),
        ],
    }


CSV = b"Synthetic Sheet,State,Score\nRep. Avery Rose (D-CA-1),CA,42.0\nRep. Robin Lane (R-NY-2),NY,\n"


def decode(data=None, exported=CSV):
    return quorum.decode(document(payload() if data is None else data), document(exported, identifier="csv"), SLUG)


def test_complete_sheet_preserves_reported_score_blank_hidden_negative_cache_and_dependencies():
    data = payload()
    data["columns"][1]["source_columns"] = ["/api/column/3/", "/api/column/4/"]
    data["columns"][3]["source_columns"] = ["/api/column/3/"]
    data["columns"][2]["custom_tag"] = {"default_value": "0", "description": "Native default remains configuration"}
    sheet = decode(data)
    ctx = ScorecardContext(lambda _url: None, lambda *_args, **_kw: None)
    bundle = Bundle(
        ScorecardEdition("test", "1", sheet.json_document.url, "Synthetic"),
        ctx,
        sheet.json_document,
        publisher_name="Synthetic",
        parser_version="test/1",
        rendition_rule="test/1",
        homepage=sheet.json_document.url,
    )
    metrics = quorum.append_measurements(
        bundle, sheet, "House", {"sum_of_columns", "custom_number", "multiplication_of_columns"}, {2}, {2: "points"}
    )
    assert len(metrics) == 3
    ratings = bundle.tables["scorecard_member_ratings"]
    assert {(r["publisher_member_key"], r["metric_id"], r["value_text"]) for r in ratings} == {
        ("House:101", "House:2", "42.0"),
        ("House:101", "House:3", "-14"),
    }
    assert len(bundle.tables["scorecard_metric_components"]) == 3
    metadata = json.loads(bundle.tables["scorecard_methodologies"][1]["methodology_text"])
    assert metadata["cache_outside_selected_roster"] == {"999": "30"}
    assert metadata["cache_null_member_ids"] == ["202"]
    assert metadata["custom_tag"]["default_value"] == "0"
    assert all(r["publisher_member_key"] != "House:999" for r in ratings)
    assert quorum.member_context(data["row_data"][0], sheet, sheet.csv_rows[0])["district"] == "1"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(row_count=3),
        lambda d: d.update(row_count=0),
        lambda d: d.update(is_public=False),
        lambda d: d.update(public_password="locked"),
        lambda d: d.update(can_fit_in_memory=False),
        lambda d: d["row_data"].append(copy.deepcopy(d["row_data"][0])),
        lambda d: d["row_data"][1].update(id=101),
        lambda d: d["row_data"][1].update(name=d["row_data"][0]["name"]),
        lambda d: d["columns"][1].update(order=d["columns"][0]["order"]),
        lambda d: d["columns"][1].update(id=1),
        lambda d: d["columns"][1].update(archived=True),
        lambda d: d["columns"][2]["data"].update({"101": True}),
        lambda d: d["columns"][2]["data"].update({"101": ["unexpected"]}),
    ],
)
def test_json_population_or_visibility_drift_refuses(change):
    data = payload()
    change(data)
    with pytest.raises(ScorecardSourceError):
        decode(data)


@pytest.mark.parametrize(
    "exported",
    [
        b"",
        CSV.replace(b"Score", b"Different"),
        CSV.splitlines(keepends=True)[0],
        CSV.replace(b",CA,42.0", b",CA"),
        CSV.replace(b"Avery Rose", b"Avery Roze"),
        CSV + b"Rep. Extra Member (D-CA-3),CA,100\n",
    ],
)
def test_csv_truncation_population_and_column_drift_refuses(exported):
    with pytest.raises(ScorecardSourceError):
        decode(exported=exported)


def test_cache_metadata_timestamps_do_not_hide_a_rating_or_configuration_change():
    first = payload()
    first["updated"] = "old"
    second = copy.deepcopy(first)
    second["updated"] = "new"
    assert quorum.semantic_facts(decode(first)) == quorum.semantic_facts(decode(second))
    second["columns"][2]["data"]["101"] = "-15"
    assert quorum.semantic_facts(decode(first)) != quorum.semantic_facts(decode(second))


@pytest.mark.parametrize("reference", ["/api/column/999/", "/api/column/1/", "not-a-column"])
def test_formula_with_unselected_or_unknown_dependency_refuses(reference):
    data = payload()
    data["columns"][1]["source_columns"] = [reference]
    sheet = decode(data)
    bundle = Bundle(
        ScorecardEdition("test", "1", sheet.json_document.url, "Synthetic"),
        ScorecardContext(lambda _url: None, lambda *_args, **_kw: None),
        sheet.json_document,
        publisher_name="Synthetic",
        parser_version="test/1",
        rendition_rule="test/1",
        homepage=sheet.json_document.url,
    )
    with pytest.raises(ScorecardSourceError):
        quorum.append_measurements(bundle, sheet, "House", {"sum_of_columns", "custom_number"}, {2}, {})


def test_publisher_wrapper_requires_one_exact_public_sheet_and_html_end():
    body = f'<html><iframe data-src="https://www.quorum.us/spreadsheet/external/{SLUG}/"></iframe></html>'.encode()
    assert quorum.external_slug(document(body)) == SLUG
    for broken in (
        body[:-7],
        body.replace(b"https:", b"http:"),
        body.replace(b"www.quorum.us", b"example.com"),
        body.replace(b"</html>", body + b"</html>"),
    ):
        with pytest.raises(ScorecardSourceError):
            quorum.external_slug(document(broken))
