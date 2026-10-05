"""Synthetic committee-assessment cells and meaningful complete-source refusals."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import smart_transportation as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def page():
    paragraphs = [
        "While Infrastructure Investment and Jobs Act (IIJA) funding changes, the U.S. House Appropriations Transportation, Housing and Urban Development committee acts.",
        "The proposed 2024 budget spending bill has an effect.",
        "A synthetic policy explanation.",
        "This 2013 funding level is a comparison, not a score period.",
        "A synthetic project explanation.",
        "A synthetic fiscal explanation.",
        "SMART-TD is not in the business of endorsing one political party or the other.",
        "The earlier subcommittee used a voice vote.",
        "On Tuesday, July 18th, the full House Appropriations Committee took a vote on the THUD budget.",
        "SMART-TD’s National Legislative Department supplies an accurate scorecard of the Appropriations vote, a breakdown of the 34-27 vote.",
        "A synthetic call to action.",
        "With intervention from our SMART-TD membership we can act.",
    ]
    rows = "".join(
        f"<tr><td><strong>Mr. Example Member {r} R- A State 04</strong></td>"
        f"<td><strong>Ms. Other Member {r} R-Another State 12</strong></td></tr>"
        for r in range(1, 18)
    )
    table = f'<figure class="wp-block-table"><table><tbody>{rows}</tbody></table><figcaption>{reader.COHORT_ASSESSMENT}</figcaption></figure>'
    content = "".join(f"<p>{p}</p>" for p in paragraphs[:10]) + table
    content += "".join(f"<p>{p}</p>" for p in paragraphs[10:])
    return (
        f'<html><head><title>{reader.TITLE} - SMART Union</title><link rel="canonical" href="{reader.SOURCE_URL}"/>'
        '<meta property="article:published_time" content="2023-07-24T19:04:46+00:00"/>'
        '<meta property="article:modified_time" content="2023-07-24T19:04:47+00:00"/></head><body>'
        f'<article id="post-74708"><h1 class="entry-title">{reader.TITLE}</h1><p class="font-light">July 24, 2023</p>'
        f'<div class="entry-content"><div class="wp-block-column">{content}</div>'
        '<div class="wp-block-column"><p>Related news is outside this original assessment.</p></div></div></article>'
        "</body></html><!-- cache metadata -->"
    ).encode()


def context(bodies, *, status=200, resolved_url=None, content_type="text/html"):
    sequence = iter(bodies)
    return ScorecardContext(
        lambda url: CapturedBodyResponse(
            url, resolved_url or url, status, content_type, "2026-10-04T00:00:00Z", next(sequence)
        ),
        lambda response, stage: {"capture_id": str(uuid4())},
    )


def acquire(body=None):
    selected = page() if body is None else body
    return reader.acquire_scorecard(reader.EDITION, context([selected, selected]))


def test_literal_complete_cohort_without_invented_ratings_or_vote_ids():
    result = acquire()
    tables = result.tables
    assert len(tables["scorecard_members"]) == 34
    assert len(tables["scorecard_member_item_results"]) == 34
    assert len(tables["scorecard_methodologies"]) == 14
    assert all(
        not tables[name]
        for name in (
            "scorecard_metrics",
            "scorecard_member_ratings",
            "scorecard_metric_items",
            "scorecard_metric_components",
        )
    )
    member = tables["scorecard_members"][0]
    assert (member["member_name"], member["party"], member["state"], member["district"]) == (
        "Mr. Example Member 1",
        "R",
        "A State",
        "04",
    )
    assert member["publisher_member_id"] is None and json.loads(member["identifiers_json"]) == []
    item = tables["scorecard_items"][0]
    assert (item["title"], item["item_kind_text"], item["item_date_text"]) == (
        "THUD budget",
        "Appropriations vote",
        "Tuesday, July 18th",
    )
    assert all(
        item[field] is None
        for field in (
            "congress_text",
            "session_text",
            "roll_number_text",
            "bill_citation_text",
            "amendment_citation_text",
            "publisher_position_text",
            "publisher_item_id",
        )
    )
    assert all(
        r["result_text"] == reader.COHORT_ASSESSMENT and r["action_text"] is None
        for r in tables["scorecard_member_item_results"]
    )
    card = tables["scorecards"][0]
    assert card["published_at_text"] == "July 24, 2023"
    assert card["year_text"] is None and card["congress_text"] is None and card["timespan_text"] is None
    assert json.loads(card["periods_json"]) == []
    snapshot = tables["scorecard_snapshots"][0]
    assert json.loads(snapshot["source_declared_counts_json"]) == {"reported_committee_vote_tally_text": "34-27"}
    assert "only the complete published 34-member assessed cohort" in snapshot["rendition_selection_rule"]
    roles = json.loads(snapshot["capture_roles_json"])
    assert [r["role"] for r in roles] == ["primary", "corroboration"]


def test_native_member_whitespace_and_misspelling_survive():
    body = page().replace(b"Mr. Example Member 1 R- A State 04", "Mr. Native Valado R- A State 04\u00a0\u00a0".encode())
    row = acquire(body).tables["scorecard_members"][0]
    assert row["member_name"] == "Mr. Native Valado"
    assert json.loads(row["notes_text"])["native_member_cell"] == "Mr. Native Valado R- A State 04\u00a0\u00a0"


def test_all_native_paragraph_text_survives_without_period_inference():
    body = page().replace(
        b"A synthetic fiscal explanation.", b"A synthetic fiscal explanation. Another source qualifier is present."
    )
    result = acquire(body)
    assert any(
        "Another source qualifier is present." in r["methodology_text"]
        for r in result.tables["scorecard_methodologies"]
    )
    assert result.tables["scorecards"][0]["year_text"] is None


def test_stable_positional_source_keys_across_fresh_capture_ids():
    first, second = acquire(), acquire()
    assert first.capture_ids != second.capture_ids
    assert [r["publisher_member_key"] for r in first.tables["scorecard_members"]] == [
        r["publisher_member_key"] for r in second.tables["scorecard_members"]
    ]
    assert first.tables["scorecard_items"][0]["item_id"] == second.tables["scorecard_items"][0]["item_id"]


def test_named_edition_listing_has_no_network_or_unsupported_scope():
    assert reader.list_scorecards(None) == (reader.EDITION,)
    with pytest.raises(ScorecardSourceError, match="named original"):
        reader.acquire_scorecard(replace(reader.EDITION, edition_id="other"), None)


@pytest.mark.parametrize(
    "old,new",
    [
        (b"</html>", b""),
        (b'id="post-74708"', b'id="post-74709"'),
        (b'<h1 class="entry-title">', b'<h2 class="entry-title">'),
        (b"July 24, 2023", b"July 24, 2024"),
        (b"2023-07-24T19:04:46+00:00", b"2024-07-24T19:04:46+00:00"),
        (b'property="article:modified_time"', b'property="article:other_time"'),
        (b"voice vote", b"a new action"),
        (b"34-27 vote", b"35-27 vote"),
        (b"proposed 2024 budget spending bill", b"proposed 2025 budget spending bill"),
        (b"<tbody>", b"<thead>"),
        (b"</tbody>", b"</thead>"),
        (b">Mr. Example Member 1 R- A State 04<", b"><"),
        (b">Mr. Example Member 1 R- A State 04<", b">Mr. Example Member 2 R- A State 04<"),
        (b"R- A State 04", b"R- A State unknown"),
        (b"<td><strong>", b'<td data-score="100"><strong>'),
        (b"<figcaption>", b"<div>"),
        (b"voted against Amtrak", b"voted for Amtrak"),
    ],
)
def test_source_drift_and_incomplete_success_refuse_whole_snapshot(old, new):
    original = page()
    assert old in original
    changed = original.replace(old, new, 1)
    with pytest.raises(ScorecardSourceError):
        acquire(changed)


def test_missing_row_and_extra_table_refuse():
    for changed in (
        page().replace(
            b"<tr><td><strong>Mr. Example Member 17 R- A State 04</strong></td><td><strong>Ms. Other Member 17 R-Another State 12</strong></td></tr>",
            b"",
        ),
        page().replace(b"</figure>", b"</figure><table><tbody><tr><td>Other data</td></tr></tbody></table>"),
    ):
        with pytest.raises(ScorecardSourceError):
            acquire(changed)


def test_changed_native_cell_or_explanation_on_reread_refuses():
    for changed in (
        page().replace(b"Another State 12", b"Another State 13", 1),
        page().replace(b"A synthetic fiscal explanation.", b"A changed native qualifier."),
    ):
        with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
            reader.acquire_scorecard(reader.EDITION, context([page(), changed]))


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_transport_status_is_a_refusal_not_zero_members(status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        reader.acquire_scorecard(reader.EDITION, context([page()], status=status))


@pytest.mark.parametrize("body", [b"", b"<html><body>Challenge</body></html>", b'{"records":[]}'])
def test_empty_or_wrong_success_shape_refuses(body):
    with pytest.raises(ScorecardSourceError):
        acquire(body)


def test_wrong_original_or_content_type_refuses():
    for options in (
        {"resolved_url": "https://www.smart-union.org/another-original/"},
        {"content_type": "application/json"},
    ):
        with pytest.raises(ScorecardSourceError):
            reader.acquire_scorecard(reader.EDITION, context([page()], **options))


@pytest.mark.parametrize(
    "addition",
    [
        b"<h2>Member exceptions and adjusted assessments</h2><ul><li>One member is excluded from this assessment.</li></ul>",
        b"<h2>Additional assessment context</h2>",
        b"<ul><li>One member has an adjusted assessment.</li></ul>",
        b"A member exception is stated outside a paragraph.",
        b"<div><p>One member is excluded.</p></div>",
    ],
)
def test_unconsumed_authored_column_content_refuses(addition):
    changed = page().replace(b'<figure class="wp-block-table">', addition + b'<figure class="wp-block-table">')
    with pytest.raises(ScorecardSourceError, match="unconsumed"):
        acquire(changed)


def test_unconsumed_content_inside_table_figure_refuses():
    changed = page().replace(b"</table>", b"</table><h2>One member is excluded.</h2>")
    with pytest.raises(ScorecardSourceError, match="unconsumed"):
        acquire(changed)


def decoration():
    return (
        b'<div class="wp-block-image"><figure class="alignright size-full is-resized">'
        b'<img class="wp-image-44489" alt="" '
        b'src="https://www.smart-union.org/wp-content/uploads/2018/07/Amtrak-Southwest-Chief-@-flagstaff-az.jpg"/>'
        b"</figure></div>"
    )


def navigation():
    links = "".join(
        f'<a class="{direction}-post button" href="https://www.smart-union.org/{direction}-example/">'
        f'<span aria-hidden="true" class="">{label}</span>'
        '<span class="title screen-reader-text"><span class="title-inner">Synthetic adjacent post</span></span></a>'
        for direction, label in (("previous", "&lt; Previous"), ("next", "Next &gt;"))
    )
    return (
        '<div class="hidden lg:block"><nav aria-label="Post" role="navigation" class="pagination-single">'
        f'<div class="pagination-single-inner">{links}</div><!-- navigation wrapper --></nav></div>'
    ).encode()


def ancillary_blocks():
    return page().replace(
        b'<figure class="wp-block-table">', decoration() + navigation() + b'<figure class="wp-block-table">'
    )


def test_only_explicit_decorative_image_and_post_navigation_are_outside_assessment():
    def facts(body):
        return reader._facts(context([body]).read(reader.SOURCE_URL, stage="test", hosts=reader.HOSTS))

    assert facts(ancillary_blocks()) == facts(page())


@pytest.mark.parametrize(
    "old,new",
    [
        (b'<img class="wp-image-44489" alt=""', b'<img class="wp-image-44489" alt="One member is excluded."'),
        (b'<img class="wp-image-44489"', b'<img title="An adjusted assessment" class="wp-image-44489"'),
        (b"</figure></div>", b"<figcaption>One member is excluded.</figcaption></figure></div>"),
        (b'<nav aria-label="Post"', b'<h2>Additional assessment context</h2><nav aria-label="Post"'),
        (b"<!-- navigation wrapper -->", b"<p>One member is excluded.</p>"),
        (
            b'<div class="pagination-single-inner">',
            b'<div class="pagination-single-inner"><ul><li>An adjustment</li></ul>',
        ),
        (b'<span class="title-inner">Synthetic', b'<span class="title-inner"><strong>An assessment</strong>Synthetic'),
        (b"wp-image-44489", b"wp-image-44490"),
    ],
)
def test_assessment_content_cannot_hide_inside_ignored_blocks(old, new):
    original = ancillary_blocks()
    assert old in original
    with pytest.raises(ScorecardSourceError, match="unconsumed"):
        acquire(original.replace(old, new, 1))


@pytest.mark.parametrize("block", [decoration(), navigation()])
def test_repeated_ancillary_block_is_unreviewed_content(block):
    with pytest.raises(ScorecardSourceError, match="unconsumed"):
        acquire(
            ancillary_blocks().replace(b'<figure class="wp-block-table">', block + b'<figure class="wp-block-table">')
        )
