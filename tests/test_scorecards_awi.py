"""AWI aggregate HTML tests exercise original scopes and whole-snapshot refusal."""

import json
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import awi
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards/awi"


def source(name):
    return (FIXTURES / (name + ".html")).read_bytes()


def run(*, chamber="House", congress="119", change=None, status=200, policy="hash_only", listing=False):
    calls = []
    option = congress + "-" + chamber

    def fetch(url):
        calls.append(url)
        body = source("catalog") if url == awi.INDEX else source(chamber.lower())
        if congress != "119" and url != awi.INDEX:
            body = body.replace(b"119", congress.encode())
        if change:
            body = change(len(calls), url, body)
        return CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    reader = awi.AWIAggregateReader()
    if listing:
        return reader.list_scorecards(context), calls
    edition = awi._catalog(type("Document", (), {"body": source("catalog")})())[
        0 if chamber == "House" and congress == "119" else 1 if chamber == "Senate" else 2
    ]
    assert edition.edition_id == option + "-aggregate"
    return reader.acquire_scorecard(edition, context), calls


@pytest.mark.parametrize("chamber", ["House", "Senate"])
def test_complete_aggregate_preserves_native_ids_values_and_context(chamber):
    result, calls = run(chamber=chamber)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 5
    assert result.scorecard_id == "animal_welfare_institute:119-" + chamber + "-aggregate"
    assert result.tables["scorecards"][0]["publisher_edition_key"] == "119-" + chamber
    assert result.tables["scorecard_metrics"][0]["value_unit_text"] == "%"
    assert all(r["identifiers_json"] == "[]" for r in result.tables["scorecard_members"])
    assert result.tables["scorecard_items"] == result.tables["scorecard_member_item_results"] == []
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == (["94%", "-5%"] if chamber == "House" else ["67%"])
    assert [r["value_number"] for r in ratings] == (["94", "-5"] if chamber == "House" else ["67"])
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    if chamber == "House":
        assert result.tables["scorecard_members"][1]["state"] == "DC"
        assert result.tables["scorecard_members"][0]["district"] == "01"
    else:
        assert result.tables["scorecard_members"][0]["member_name"] == "Sen. Example Luj&aacute;n"


def test_historical_house_table_keeps_current_senator_display_context():
    def change(n, url, body):
        return (
            body.replace(b"Rep. Example Avery", b"Sen. Example Avery").replace(b"(R-AL-01)", b"(R-AL)")
            if url != awi.INDEX
            else body
        )

    result, _ = run(congress="118", change=change)
    member = result.tables["scorecard_members"][0]
    assert member["member_name"] == "Sen. Example Avery" and member["district"] is None
    assert member["chamber_text"] == "House" and member["period_text"] == "118th Congress"
    assert json.loads(member["notes_text"])["literal_context"] == "(R-AL)"


def test_catalog_keeps_each_explicit_chamber_edition_and_latest_flag():
    editions, calls = run(listing=True)
    assert len(calls) == 1
    assert [e.edition_id for e in editions] == ["119-House-aggregate", "119-Senate-aggregate", "118-House-aggregate"]
    assert [e.is_current for e in editions] == [True, True, False]


def test_member_ids_are_stable_across_snapshot_ids():
    first, _ = run()
    second, _ = run()
    assert [r["publisher_member_key"] for r in first.tables["scorecard_members"]] == [
        r["publisher_member_key"] for r in second.tables["scorecard_members"]
    ]


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_failure_does_not_mean_zero_scorecards(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        run(status=status)


@pytest.mark.parametrize(
    "failure",
    [
        "truncated",
        "wrong_publisher",
        "no_footer",
        "partial_columns",
        "unknown_value",
        "duplicate_id",
        "wrong_query",
        "wrong_title",
        "changed_name_order",
        "changed_reread",
        "changed_catalog",
        "pagination",
        "repaired_table",
    ],
)
def test_partial_or_changed_source_refuses(failure):
    def change(n, url, body):
        if url == awi.INDEX:
            if failure == "changed_catalog" and n == 5:
                return body.replace(b"118-House", b"117-House")
            return body
        if failure == "truncated":
            return body.removesuffix(b"</body></html>\n")
        if failure == "wrong_publisher":
            return body.replace(b" | Animal Welfare Institute", b" | Another Publisher")
        if failure == "no_footer":
            return body.replace(b"congressweb-poweredby", b"other-footer")
        if failure == "partial_columns":
            return body.replace(b"<td>94%</td>", b"")
        if failure == "unknown_value":
            return body.replace(b"94%", b"Grade A")
        if failure == "duplicate_id":
            return body.replace(b"mbr_id/502", b"mbr_id/501")
        if failure == "wrong_query":
            return body.replace(b'value="119-House"', b'value="118-House"')
        if failure == "wrong_title":
            return body.replace(b"119th Congress, House", b"119th Congress, Senate")
        if (failure == "changed_name_order" and n == 3) or (failure == "changed_reread" and n == 4):
            return body.replace(b"94%", b"95%")
        if failure == "pagination":
            return body.replace(b"</body>", b'<a rel="next" href="?page=2">Next</a></body>')
        if failure == "repaired_table":
            return body.replace(b"</table>", b"")
        return body

    with pytest.raises(ScorecardSourceError):
        run(change=change)


@pytest.mark.parametrize("listing", [False, True])
def test_public_full_bytes_require_established_rights(listing):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        run(policy="full", listing=listing)


def test_unlisted_or_wrong_native_edition_refuses():
    context = ScorecardContext(lambda url: None, lambda response, *, stage: {})
    edition = awi._catalog(type("Document", (), {"body": source("catalog")})())[0]
    with pytest.raises(ScorecardSourceError, match="exact publisher query"):
        awi.acquire_scorecard(replace(edition, source_url="https://www.congressweb.com/OTHER"), context)
