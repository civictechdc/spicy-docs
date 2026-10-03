"""IJM synthetic current-edition parsing, explicitly separate from live qualification."""

from dataclasses import replace

import pytest

from spicy_docs.sources.scorecards import ijm
from spicy_docs.sources.scorecards.common import ScorecardSourceError
from tests.test_scorecards_afp import acquire, context, fixture


def test_ijm_explicit_identity_and_current_scope():
    values = fixture(ijm)
    result, _ = acquire(values, ijm)
    assert result.scorecard_id == "ijm:3995"
    assert result.tables["scorecards"][0]["title"] == "119th Congress"
    assert result.tables["scorecard_publishers"][0]["name"] == "International Justice Mission"
    ctx, _ = context(values)
    assert ijm.list_scorecards(ctx) == (ijm.EDITION,)
    with pytest.raises(ScorecardSourceError, match="current federal"):
        ijm.acquire_scorecard(replace(ijm.EDITION, edition_id="3284"), ctx)


def test_ijm_homepage_refusal_stops_before_api_calls():
    ctx, calls = context(fixture(ijm), status={ijm.PUBLISHER.index: 403})
    with pytest.raises(ScorecardSourceError):
        ijm.acquire_scorecard(ijm.EDITION, ctx)
    assert calls == [ijm.PUBLISHER.index]


def test_ijm_primary_sponsorship_retains_catalog_weight_and_displayed_action():
    values = fixture(ijm)
    detail = values[ijm.PUBLISHER.api + "legislators/detail/?legislatorId=10&scorecardId=3995"]
    detail["sponsoredBills"][0].update(primarySponsor=True, sponsorType="primary sponsor")
    result, _ = acquire(values, ijm)
    item = next(r for r in result.tables["scorecard_items"] if r["item_kind_text"] == "sponsorship")
    assert item["publisher_position_text"] is None
    weight = next(r for r in result.tables["scorecard_metric_items"] if r["item_id"] == item["item_id"])
    assert weight["weight_text"] == "3"
    assert weight["source_path"].endswith(".sponsorRating")
    assert any(r["action_text"] == "primary sponsor" for r in result.tables["scorecard_member_item_results"])


def test_ijm_retains_grade_configuration_without_fabricating_published_grades():
    import json

    values = fixture(ijm)
    result, _ = acquire(values, ijm)
    method = next(
        r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == "publisher-grade-configuration"
    )
    assert method["source_path"] == "$.rangeConfigurations"
    assert json.loads(method["methodology_text"]) == values[ijm.PUBLISHER.api + "styles"]["rangeConfigurations"]
    assert {r["metric_id"] for r in result.tables["scorecard_member_ratings"]} == {
        "score",
        "vote_index",
        "presence_score",
        "possible_score",
    }


@pytest.mark.parametrize("fault", ["flag", "missing", "short_labels", "empty_label", "scope"])
def test_ijm_grade_configuration_drift_refuses(fault):
    values = fixture(ijm)
    styles = values[ijm.PUBLISHER.api + "styles"]
    if fault == "flag":
        styles["dispayRangeLettergrades"] = False
    elif fault == "missing":
        del styles["rangeConfigurations"]
    elif fault == "short_labels":
        styles["rangeConfigurations"][0]["lettergrades"] = ["A"]
    elif fault == "empty_label":
        styles["rangeConfigurations"][0]["lettergrades"][0] = ""
    else:
        styles["rangeConfigurations"][0]["scorecardId"] = 3284
    with pytest.raises(ScorecardSourceError):
        acquire(values, ijm)


def test_ijm_configuration_does_not_weaken_afp_grade_guard():
    from spicy_docs.sources.scorecards import afp

    values = fixture(afp)
    values[afp.PUBLISHER.api + "styles"]["dispayRangeLettergrades"] = True
    with pytest.raises(ScorecardSourceError, match="grade configuration changed"):
        acquire(values, afp)


def rendered_values(adapter=ijm):
    import html
    import json

    values = fixture(adapter)
    types = {}
    for url, value in list(values.items()):
        if url.startswith(adapter.PUBLISHER.api):
            values[url] = (
                '<html><head><meta charset="utf-8"></head><body><pre>'
                + html.escape(json.dumps(value), quote=False)
                + '</pre><div class="json-formatter-container"></div></body></html>'
            )
            types[url] = None
    return values, types


def test_ijm_rendered_api_keeps_dom_captures_and_prefixes_all_source_locators():
    import json

    values, types = rendered_values()
    original = dict(values)
    result, _ = acquire(values, ijm, content_types=types)
    native, _ = acquire(fixture(ijm), ijm)
    assert values == original
    assert "rendered-pre-json" in result.tables["scorecard_snapshots"][0]["rendition_selection_rule"]
    for table, rows in result.tables.items():
        assert len(rows) == len(native.tables[table])
        for row in rows:
            assert row["source_path"].startswith("html:body/pre[1]::json:")
            for field in ("references_json", "periods_json"):
                for occurrence in json.loads(row.get(field) or "[]"):
                    assert occurrence["source_path"].startswith("html:body/pre[1]::json:")
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == [
        r["value_text"] for r in native.tables["scorecard_member_ratings"]
    ]
    assert (
        next(r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == "publisher-info")[
            "methodology_text"
        ]
        == "<p>Synthetic publisher method.</p>"
    )


@pytest.mark.parametrize(
    "fault", ["multiple_pre", "truncated", "nested_tag", "extra_body", "script", "duplicate_json", "wrong_content_type"]
)
def test_ijm_rendered_api_shape_drift_refuses(fault):
    values, types = rendered_values()
    url = ijm.PUBLISHER.api + "bills"
    if fault == "multiple_pre":
        values[url] = values[url].replace("</body>", "<pre>{}</pre></body>")
    elif fault == "truncated":
        values[url] = values[url].removesuffix("</html>")
    elif fault == "nested_tag":
        values[url] = values[url].replace("<pre>", "<pre><b></b>")
    elif fault == "extra_body":
        values[url] = values[url].replace("</body>", "<p>Not API data</p></body>")
    elif fault == "script":
        values[url] = values[url].replace("</head>", "<script>ignored()</script></head>")
    elif fault == "duplicate_json":
        values[url] = '<html><body><pre>{"scorecards":[],"scorecards":[]}</pre></body></html>'
    else:
        types[url] = "application/json"
    with pytest.raises(ScorecardSourceError):
        acquire(values, ijm, content_types=types)


def test_afp_still_refuses_rendered_api_rendition():
    from spicy_docs.sources.scorecards import afp

    values, types = rendered_values(afp)
    with pytest.raises(ScorecardSourceError, match="does not allow this rendered"):
        acquire(values, afp, content_types=types)


def test_native_and_rendered_second_pass_compare_same_literals_without_relabeling_native_rows():
    import html
    import json

    values = fixture(ijm)
    types = {url: None for url in values if url.startswith(ijm.PUBLISHER.api)}

    def change(url, count, value):
        if url in types and count == 2:
            return "<html><body><pre>" + html.escape(json.dumps(value), quote=False) + "</pre></body></html>"
        return value

    result, _ = acquire(values, ijm, content_types=types, change=change)
    assert all(not r["source_path"].startswith("html:") for rows in result.tables.values() for r in rows)
    assert "rendered-pre-json" in result.tables["scorecard_snapshots"][0]["rendition_selection_rule"]
