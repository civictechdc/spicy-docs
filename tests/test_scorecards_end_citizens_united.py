"""Synthetic source-shape and completeness checks for ECU's original HTML lists."""

from dataclasses import replace

import pytest

from spicy_docs.sources.scorecards import end_citizens_united as ecu
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def html(
    *,
    senate="Example Senator [D-NY] - A+",
    house="Example Member, CA-0 9 (R) - F",
    criteria="Disclosed qualitative criteria.",
):
    return (
        "<html><body><h1>End Citizens United 2026</h1><h1>Anti-Corruption Scorecard</h1>"
        "<h5>119th Congress</h5><section><h2>U.S. SENATE</h2><ul>"
        + senate
        + "</ul></section><section><h2>U.S. HOUSE OF REPRESENTATIVES</h2><ul>"
        + house
        + "</ul></section><section><h2>SCORING CRITERIA</h2><h5>"
        + criteria
        + "</h5></section></body></html>"
    ).encode()


def page(senate="Example Senator [D-NY] - A+", house="Example Member, CA-0 9 (R) - F"):
    return html(senate="<li><p>" + senate + "</p></li>", house="<li><p>" + house + "</p></li>")


def context(*bodies, status=200):
    captures = []
    source = iter(bodies)

    def fetch(url):
        return CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", next(source))

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def test_full_grade_lists_and_partial_methodology_keep_source_values():
    ctx, _ = context(page(), page(), page())
    assert ecu.list_scorecards(ctx) == (ecu.EDITION,)
    result = ecu.acquire_scorecard(ecu.EDITION, ctx)
    assert [m["district"] for m in result.tables["scorecard_members"]] == [None, "0 9"]
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["A+", "F"]
    assert all(r["value_number"] is None for r in result.tables["scorecard_member_ratings"])
    assert result.tables["scorecard_items"] == []
    assert result.tables["scorecard_member_item_results"] == []
    assert result.tables["scorecard_methodologies"][0]["disclosure_status"] == "partial"


@pytest.mark.parametrize(
    "body",
    [
        page()[:-7],
        page().replace(b"2026", b"2027"),
        page().replace(b"119th", b"118th"),
        html(senate="", house="<li>Example, CA-01 (D) - A</li>"),
        page().replace(b" - A+", b" - 94%"),
        page().replace(
            b"<li><p>Example Senator [D-NY] - A+</p></li>",
            b"<li>Example Senator [D-NY] - A+</li><li>Example Senator [D-NY] - A+</li>",
        ),
        page().replace(b"<h5>Disclosed qualitative criteria.</h5>", b""),
        page().replace(b"U.S. HOUSE OF REPRESENTATIVES", b"Unknown chamber"),
    ],
)
def test_missing_or_changed_source_shape_refuses(body):
    ctx, _ = context(body)
    with pytest.raises(ScorecardSourceError):
        ecu.acquire_scorecard(ecu.EDITION, ctx)


def test_changed_grade_during_reread_refuses_complete_replacement():
    ctx, captures = context(page(), page(house="Example Member, CA-0 9 (R) - A"))
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        ecu.acquire_scorecard(ecu.EDITION, ctx)
    assert len(captures) == 2


@pytest.mark.parametrize("status", [404, 403, 500])
def test_failed_listing_is_not_empty_success(status):
    ctx, captures = context(page(), status=status)
    with pytest.raises(ScorecardSourceError):
        ecu.list_scorecards(ctx)
    assert len(captures) == 1


def test_unsupported_edition_refuses_before_fetch():
    ctx, captures = context()
    with pytest.raises(ScorecardSourceError):
        ecu.acquire_scorecard(replace(ecu.EDITION, year="2025"), ctx)
    assert not captures


def test_grade_changes_do_not_change_native_member_keys():
    results = []
    for body in (page(), page(house="Example Member, CA-0 9 (R) - A+")):
        ctx, _ = context(body, body)
        results.append(ecu.acquire_scorecard(ecu.EDITION, ctx).tables["scorecard_members"])
    assert [m["publisher_member_key"] for m in results[0]] == [m["publisher_member_key"] for m in results[1]]


def test_source_locators_select_exact_rows_across_wrapped_headings_and_multiple_lists():
    from lxml import html as xpath_html

    body = (
        page()
        .replace(
            b"Example Senator [D-NY] - A+</p></li>",
            b"Example Senator [D-NY] - A+</p></li></ul><ul><li>Second Senator [R-CA] - F</li>",
        )
        .replace(b"<h2>U.S. SENATE</h2>", b"<h2><span>U.S. SENATE</span></h2>")
    )
    body = body.replace(b"<h5>Disclosed", b"<div><h5>Disclosed").replace(b"criteria.</h5>", b"criteria.</h5></div>")
    ctx, _ = context(body, body)
    result = ecu.acquire_scorecard(ecu.EDITION, ctx)
    document = xpath_html.fromstring(body)
    for row in result.tables["scorecard_members"]:
        nodes = document.xpath(row["source_path"])
        assert len(nodes) == 1
        assert row["member_name"] in nodes[0].text_content()
    method = result.tables["scorecard_methodologies"][0]
    nodes = document.xpath(method["source_path"])
    assert len(nodes) == 1
    assert nodes[0].text_content() == method["methodology_text"]
