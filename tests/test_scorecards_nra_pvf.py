"""Synthetic NRA-PVF election contexts exercise literal values and source scope refusals."""

import json

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import nra_pvf as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

STATE = {"name": "New York", "election": "General", "date": "2026-11-03T05:00:00Z"}
EDITION = reader._edition(STATE)


def candidate(name, grade, *, incumbent=True):
    return (
        '<div class="print-candidate"><div class="candidate-grade">' + grade + "</div>"
        '<div class="candidate-name"><span class="asterisk">'
        + ("*" if incumbent else "")
        + "</span>"
        + name
        + '</div><div class="candidate-incumbent">'
        + ("Incumbent" if incumbent else "Candidate")
        + ' (DFL)</div><div class="candidate-endorsed"></div></div>'
    )


def group(scope, text, candidates):
    return (
        '<div class="election-group"><div class="election-date">Election held on Tuesday, November 3, 2026</div>'
        '<div class="related-tab" data-date="639292608000000000" data-scope="' + scope + '">' + text + "</div>"
        '<div class="election-scope-container" id="' + scope + '"><div class="election-position-container">'
        '<div class="election-location">'
        + text
        + " - 1st Congressional District</div>"
        + candidates
        + "</div></div></div>"
    )


def page(*, header="New York", incumbent=True, reverse=False, special=False):
    names = [("Literal Representative", "A-"), ("Other Representative", "AQ")]
    if reverse:
        names.reverse()
    federal = "".join(candidate(name, grade, incumbent=incumbent) for name, grade in names)
    federal += candidate("Challenger", "?", incumbent=False)
    body = "<h1>" + header + "</h1><script>var archiveCurrentState = 'New York';</script>"
    body += '<p class="incumbent_description"><span>*</span>=Incumbent</p><div class="elections-container">'
    body += '<ul class="nav-tabs"><li data-type="General">General</li>'
    if special:
        body += '<li data-type="Special_General">Special General</li>'
    body += '</ul><div id="General">' + group("U-S-House", "U.S House", federal)
    body += group("State-Senate", "State Senate", candidate("State Official", "B")) + "</div>"
    if special:
        body += (
            '<div id="Special_General">' + group("US-House", "US House", candidate("Special Official", "F")) + "</div>"
        )
    body += '</div><div id="whatGradesMeanModal"><div class="modal-body"><p>Literal synthetic grading description.</p>'
    for grade in [None, *reader.LEGEND_GRADES]:
        body += '<div class="what-grades-mean-row">'
        if grade:
            body += '<div class="what-grades-mean-grade">' + grade + "</div>"
        body += '<div class="what-grades-mean-label">Literal synthetic definition.</div></div>'
    body += "</div></div>"
    return ("<html><body>" + body + "</body></html>").encode()


def context(body=None, *, reread=None, status=200, nav=None):
    data = {reader.INDEX: json.dumps(nav if nav is not None else [STATE]).encode(), EDITION.source_url: body or page()}
    captured, visits = [], {}

    def fetch(url):
        visits[url] = visits.get(url, 0) + 1
        content = reread if reread is not None and url == EDITION.source_url and visits[url] > 1 else data[url]
        return CapturedBodyResponse(
            url,
            url,
            status,
            "application/json" if url == reader.INDEX else "text/html",
            "2026-10-05T00:00:00Z",
            content,
        )

    def retain(response, *, stage):
        captured.append((response, stage))
        return {"capture_id": "capture-" + str(len(captured))}

    return ScorecardContext(fetch, retain), captured


def test_complete_election_incumbent_scope_retains_native_grades_and_null_unstated_fields():
    ctx, captures = context(page(special=True))
    result = reader.acquire_scorecard(EDITION, ctx)
    assert len(captures) == 4
    members = result.tables["scorecard_members"]
    assert [r["member_name"] for r in members] == ["Literal Representative", "Other Representative"]
    assert {r["party"] for r in members} == {"DFL"}
    assert {r["chamber_text"] for r in members} == {"U.S House"}
    assert {r["district"] for r in members} == {"1st Congressional District"}
    assert {r["state"] for r in members} == {"New York"}
    assert all(r["publisher_member_id"] is None and r["identifiers_json"] is None for r in members)
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["A-", "AQ"]
    assert all(r["value_number"] is None for r in ratings)
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert result.tables["scorecards"][0]["publisher_edition_key"] is None
    assert result.tables["scorecard_metrics"][0]["is_primary"] is None
    assert not result.tables["scorecard_items"] and not result.tables["scorecard_member_item_results"]
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["publisher_total_count"] is None
    assert counts["observed_context_counts"] == {
        "excluded_other_election_contexts": 1,
        "all_candidate_contexts": 4,
        "federal_candidate_contexts": 3,
        "federal_incumbent_contexts": 2,
        "excluded_federal_challenger_contexts": 1,
        "excluded_nonfederal_contexts": 1,
    }


def test_blank_visible_state_heading_uses_exact_native_script_identity():
    ctx, _ = context(page(header="&nbsp;"))
    assert len(reader.acquire_scorecard(EDITION, ctx).tables["scorecard_members"]) == 2


def test_source_identity_survives_reordering_without_changing_native_names():
    first, _ = context()
    second, _ = context(page(reverse=True))
    a = reader.acquire_scorecard(EDITION, first)
    b = reader.acquire_scorecard(EDITION, second)

    def identities(result):
        return {r["member_name"]: r["publisher_member_key"] for r in result.tables["scorecard_members"]}

    assert identities(a) == identities(b)
    assert a.snapshot_id != b.snapshot_id


def test_requested_empty_incumbent_cohort_refuses_instead_of_zero_edition():
    ctx, _ = context(page(incumbent=False))
    with pytest.raises(ScorecardSourceError, match="no disclosed federal incumbents"):
        reader.acquire_scorecard(EDITION, ctx)


@pytest.mark.parametrize(
    "before,after",
    [
        (b"</html>", b""),
        (b"var archiveCurrentState = 'New York'", b"var archiveCurrentState = 'Michigan'"),
        (b"<h1>New York</h1>", b"<h1>Michigan</h1>"),
        (b"=Incumbent", b"=Candidate"),
        (b'<span class="asterisk">*</span>', b'<span class="asterisk"></span>'),
        (b"U-S-House", b"Unreviewed-Federal-Office"),
        (b"A-", b"92%"),
        (b"639292608000000000", b"missing"),
        (b"November 3, 2026", b"November 4, 2026"),
        (b"whatGradesMeanModal", b"missingGradeKey"),
        (b"candidate-grade", b"missing-grade"),
    ],
)
def test_source_layout_and_scope_drift_refuses(before, after):
    ctx, _ = context(page().replace(before, after))
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(EDITION, ctx)


def test_reread_member_loss_refuses_complete_update():
    ctx, _ = context(reread=page().replace(candidate("Other Representative", "AQ").encode(), b""))
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        reader.acquire_scorecard(EDITION, ctx)


@pytest.mark.parametrize("destination", [".election-group", "#General", "body"])
def test_unassigned_source_incumbent_refuses_instead_of_silently_omitting_row(destination):
    original = BeautifulSoup(page(), "html.parser")
    moved = original.select(".print-candidate")[1].extract()
    original.select_one(destination).append(moved)
    ctx, _ = context(str(original).encode())
    with pytest.raises(ScorecardSourceError, match="do not partition completely"):
        reader.acquire_scorecard(EDITION, ctx)


def test_hidden_template_comment_never_changes_visible_name_or_source_identity():
    first, _ = context()
    commented = page().replace(
        b"</span>Literal Representative", b"</span><!--hidden template annotation-->Literal Representative"
    )
    second, _ = context(commented)
    a = reader.acquire_scorecard(EDITION, first)
    b = reader.acquire_scorecard(EDITION, second)
    assert [(r["member_name"], r["publisher_member_key"]) for r in a.tables["scorecard_members"]] == [
        (r["member_name"], r["publisher_member_key"]) for r in b.tables["scorecard_members"]
    ]


def test_orphan_in_excluded_election_refuses_instead_of_corrupting_exclusion_count():
    original = BeautifulSoup(page(special=True), "html.parser")
    election = original.select_one("#Special_General")
    election.append(election.select_one(".print-candidate").extract())
    ctx, _ = context(str(original).encode())
    with pytest.raises(ScorecardSourceError, match="do not partition completely"):
        reader.acquire_scorecard(EDITION, ctx)


@pytest.mark.parametrize("status", [403, 404, 502])
def test_error_response_retained_and_refused(status):
    ctx, captures = context(status=status)
    with pytest.raises(ScorecardSourceError, match="HTTP " + str(status)):
        reader.acquire_scorecard(EDITION, ctx)
    assert len(captures) == 1


@pytest.mark.parametrize(
    "nav", [[], [STATE, STATE], [{**STATE, "date": "2026-99-99T05:00:00Z"}], [{**STATE, "election": "Primary"}]]
)
def test_unavailable_or_changed_navigation_never_becomes_zero_editions(nav):
    ctx, _ = context(nav=nav)
    with pytest.raises(ScorecardSourceError):
        reader.list_scorecards(ctx)


def test_discovery_does_not_claim_incumbent_availability():
    ctx, _ = context(page(incumbent=False))
    assert reader.list_scorecards(ctx) == (EDITION,)
