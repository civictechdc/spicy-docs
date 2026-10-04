"""Synthetic publisher grids check attribution, incomplete reads and native scoring shapes."""

import csv
import io
import json
from pathlib import Path

import pytest

from spicy_docs.sources.scorecards import ffrf_action, frc_action, quorum_public
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures" / "scorecards" / "quorum"


def page(inner):
    return ("<html><body>" + inner + "</body></html>").encode()


def public_frame(slug):
    return '<iframe data-src="https://www.quorum.us/spreadsheet/external/' + slug + '/"></iframe>'


def sheet(publisher, chamber):
    return json.loads((FIXTURES / (publisher + "-" + chamber.lower() + ".json")).read_text())


def exported(data):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    columns = sorted((c for c in data["columns"] if not c["should_hide_column_on_public"]), key=lambda c: c["order"])
    writer.writerow([data["name"]] + [column["name"] for column in columns])
    for ordinal, member in enumerate(data["row_data"]):
        row = [member["name"]]
        for column in columns:
            name, kind = column["name"], column["column_type"]
            if name in {"State", "State Abbreviation"}:
                value = ["CA", "NY"][ordinal]
            elif name == "Party":
                value = ["Democrat", "Republican"][ordinal]
            elif name == "Last Name":
                value = member["lastname"]
            elif name == "District Number":
                value = "98" if ordinal == 0 else "2"
            elif name == "Next Election Year":
                value = "2028"
            elif kind in {"stance_record", "voting_record", "sponsorship_record", "caucus_membership"}:
                value = ["Support" if kind == "stance_record" else "Original Cosponsor", ""][ordinal]
            else:
                value = ["42.0", ""][ordinal]
            row.append(value)
        writer.writerow(row)
    return out.getvalue().encode()


def frc_wrapper(chamber, slug):
    body = '<div class="scorecard"><div class="header-text">Welcome to the FRC Action Vote Scorecard for 2026, the Second Session of the 119th Congress! Literal scope.</div>'
    body += '<ul class="dropdown-menu"><li><a href="https://www.frcaction.org/index.cfm?i=ARCHIVE&amp;f=PG21B08">118TH Congress Second Session</a></li></ul>'
    body += (
        '<div class="scorecard-section"><div class="hidden-xs"><h4>'
        + chamber
        + " - 119th 1st Session Vote Descriptions</h4></div></div>"
    )
    for ordinal, title in enumerate(frc_action.ALIASES[chamber].values(), 1):
        href = (
            f"https://clerk.house.gov/Votes/2026{ordinal:03}"
            if chamber == "House"
            else f"https://www.senate.gov/legislative/LIS/roll_call_votes/vote1192/vote_119_2_{ordinal:05}.htm"
        )
        body += f'<div class="modal" id="modal_Synthetic{ordinal}"><h4 class="modal-title">{title}</h4><div class="modal-body">S. Amdt. 12 to S. 34 and S. 56. (Passed on 1/8/2026, Roll Call No. {ordinal}) FRC Action supported this Bill.</div><div class="modal-footer"><a href="{href}">Final Vote</a></div></div>'
    return page(body + public_frame(slug) + "</div>")


def ffrf_method(chamber):
    groups = {}
    for ordinal, (_title, label, target) in enumerate(ffrf_action.ITEMS[chamber].values(), 1):
        groups.setdefault(target if target != label else None, []).append((ordinal, label))
    body = (
        '<div class="elementor-widget-text-editor">All '
        + chamber
        + " members are awarded points. As of August 4, 2026, the scoring criteria are:<ul>"
    )
    for group, rows in groups.items():
        if group:
            body += "<li>" + group + "<ul>"
        for ordinal, label in rows:
            if label == "Congressional Freethought Membership":
                anchor = label
                weight = "30% of total score"
            else:
                href = (
                    f"https://www.congress.gov/bill/119th-congress/{chamber.lower()}-bill/{ordinal}"
                    if "sponsoring" in (group or "").lower()
                    else f"https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_{ordinal:05}.htm"
                )
                anchor = '<a href="' + href + '">' + label + "</a>"
                weight = "14%"
            body += "<li>" + anchor + " (" + weight + ")</li>"
        if group:
            body += "</ul></li>"
    return page(body + "</ul>Literal source grade categories.</div>")


def bodies(module):
    publisher = module.EDITION.publisher_id
    result = {}
    for chamber, url in module.ROUTES.items():
        data = sheet(publisher, chamber)
        slug = data["public_slug"]
        result[url] = (
            frc_wrapper(chamber, slug)
            if module is frc_action
            else page("<h2>Dynamic " + chamber + " Scorecard</h2>" + public_frame(slug))
        )
        result[quorum_public.json_url(slug)] = json.dumps(data).encode()
        result[quorum_public.csv_url(slug)] = exported(data)
        if module is ffrf_action:
            result[module.METHODS[chamber]] = ffrf_method(chamber)
    if module is frc_action:
        result[module.INDEX] = result[module.ROUTES["Senate"]]
    else:
        result[module.PERIOD_NOTICE] = page(
            '<meta property="article:published_time" content="2025-07-23T16:01:59+00:00">'
            "<h1>FFRF Action Fund launches 2025-2026 Dynamic House Scorecard on state-church issues</h1>"
            '<div class="elementor-widget-theme-post-content"><p>The FFRF Action Fund is pleased to announce its 2025-2026 Dynamic House Scorecard.</p>'
            "<p>Source notice states a comprehensive evaluation of the 119th Congress.</p></div>"
        )
    return result


def context(data, *, reread=None, status=200):
    captures, visits = [], {}

    def fetch(url):
        visits[url] = visits.get(url, 0) + 1
        body = (reread or {}).get(url, data[url]) if visits[url] > 1 else data[url]
        return CapturedBodyResponse(url, url, status, "text/plain", "2026-10-04T00:00:00Z", body)

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "capture-" + str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def test_frc_complete_grid_preserves_caption_conflict_blanks_missing_descriptions_and_compound_citations():
    ctx, captures = context(bodies(frc_action))
    tables = frc_action.acquire_scorecard(frc_action.EDITION, ctx).tables
    assert len(captures) == 12
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_items"]) == 10
    assert len(tables["scorecard_member_item_results"]) == 20
    assert (
        len([r for r in tables["scorecard_member_ratings"] if r["metric_id"] in {"House:2001580", "Senate:2144167"}])
        == 2
    )
    assert next(r for r in tables["scorecard_members"] if r["publisher_member_key"] == "House:101")["district"] == "98"
    assert any(r["result_text"] == "" and r["action_text"] is None for r in tables["scorecard_member_item_results"])
    missing = [r for r in tables["scorecard_items"] if r["publisher_item_id"] in {"2143869", "2143870"}]
    assert all(r["publisher_position_text"] is None and r["roll_number_text"] is None for r in missing)
    observed = tables["scorecard_items"][0]
    assert observed["bill_citation_text"] is None
    assert observed["amendment_citation_text"] == "S. Amdt. 12"
    assert len(json.loads(observed["references_json"])) == 4
    periods = json.loads(tables["scorecards"][0]["periods_json"])
    assert {period["session_text"] for period in periods} == {"Second", "1st"}
    assert tables["scorecards"][0]["session_text"] == "Second"
    assert tables["scorecards"][0]["publisher_edition_key"] is None
    assert any('"synthetic_scope":"test-only"' in row["methodology_text"] for row in tables["scorecard_methodologies"])


def test_frc_lists_all_advertised_editions_but_unqualified_pdf_acquisition_refuses():
    ctx, _ = context(bodies(frc_action))
    editions = frc_action.list_scorecards(ctx)
    assert len(editions) == 2 and editions[1].edition_id == "118-2"
    assert editions[1].year is None and not editions[1].is_current
    with pytest.raises(ScorecardSourceError, match="qualified DocSpec"):
        frc_action.acquire_scorecard(editions[1], ctx)


def test_ffrf_published_scores_weights_negative_adjustments_and_source_formula_gaps_are_distinct():
    ctx, captures = context(bodies(ffrf_action))
    tables = ffrf_action.acquire_scorecard(ffrf_action.EDITION, ctx).tables
    assert len(captures) == 18
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_items"]) == 12
    assert len(tables["scorecard_member_item_results"]) == 24
    primary = {row["metric_id"] for row in tables["scorecard_metrics"] if row["is_primary"] == "true"}
    assert primary == {"House:2127545", "Senate:2109456"}
    assert {r["value_text"] for r in tables["scorecard_member_ratings"] if r["metric_id"] in primary} == {"42.0"}
    assert any(r["value_text"] == "-14" for r in tables["scorecard_member_ratings"])
    assert all(r["publisher_member_key"] not in {"House:999", "Senate:999"} for r in tables["scorecard_member_ratings"])
    assert len(tables["scorecard_metric_components"]) == 25
    assert all(r["weight_number"] in {"14", "30"} for r in tables["scorecard_metric_items"])
    assert all(r["contribution_number"] is None for r in tables["scorecard_member_item_results"])
    assert tables["scorecards"][0]["year_text"] is None
    assert tables["scorecards"][0]["publisher_edition_key"] is None
    assert tables["scorecards"][0]["timespan_text"] == "2025-2026"
    assert any(
        period["chamber_text"] == "House" and "2025-2026" in period["period_text"]
        for period in json.loads(tables["scorecards"][0]["periods_json"])
    )
    assert all(
        r["effective_at_text"] == "August 4, 2026"
        for r in tables["scorecard_methodologies"]
        if r["methodology_id"].endswith("publisher-method")
    )
    assert any(r["result_text"] == "" and r["action_text"] is None for r in tables["scorecard_member_item_results"])


@pytest.mark.parametrize("module", [frc_action, ffrf_action])
@pytest.mark.parametrize("status", [404, 403, 502])
def test_transport_status_never_becomes_zero_scorecards(module, status):
    ctx, captures = context(bodies(module), status=status)
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        module.acquire_scorecard(module.EDITION, ctx)
    assert len(captures) == 1


@pytest.mark.parametrize("module", [frc_action, ffrf_action])
def test_complete_source_reread_score_drift_refuses(module):
    data = bodies(module)
    url = quorum_public.csv_url(sheet(module.EDITION.publisher_id, "House")["public_slug"])
    ctx, _ = context(data, reread={url: data[url].replace(b"42.0", b"43.0")})
    with pytest.raises(ScorecardSourceError, match="changed"):
        module.acquire_scorecard(module.EDITION, ctx)


@pytest.mark.parametrize("module", [frc_action, ffrf_action])
def test_csv_eof_cut_is_refused_before_any_bundle_can_close(module):
    data = bodies(module)
    url = quorum_public.csv_url(sheet(module.EDITION.publisher_id, "House")["public_slug"])
    data[url] = b"\n".join(data[url].splitlines()[:-1])
    with pytest.raises(ScorecardSourceError, match="CSV"):
        module.acquire_scorecard(module.EDITION, context(data)[0])


def test_frc_unreviewed_alias_refuses_instead_of_linking_by_ordinal():
    data = bodies(frc_action)
    url = frc_action.ROUTES["House"]
    data[url] = data[url].replace(b"Stopping Indoctrination", b"Different Legislation")
    with pytest.raises(ScorecardSourceError, match="narrative titles"):
        frc_action.acquire_scorecard(frc_action.EDITION, context(data)[0])


def test_ffrf_method_item_missing_refuses_instead_of_dropping_weight():
    data = bodies(ffrf_action)
    url = ffrf_action.METHODS["House"]
    data[url] = data[url].replace(b"Do No Harm Act", b"Different Act")
    with pytest.raises(ScorecardSourceError, match="scoring items"):
        ffrf_action.acquire_scorecard(ffrf_action.EDITION, context(data)[0])


def test_ffrf_changed_preferred_action_group_refuses():
    data = bodies(ffrf_action)
    url = ffrf_action.METHODS["House"]
    data[url] = data[url].replace(b"Co-Sponsoring:", b"Voting Against:")
    with pytest.raises(ScorecardSourceError, match="preferred action"):
        ffrf_action.acquire_scorecard(ffrf_action.EDITION, context(data)[0])


@pytest.mark.parametrize("module", [frc_action, ffrf_action])
def test_source_member_and_column_list_order_does_not_change_stable_source_keys(module):
    original = bodies(module)
    first = module.acquire_scorecard(module.EDITION, context(original)[0]).tables
    reordered = dict(original)
    for chamber in module.ROUTES:
        slug = sheet(module.EDITION.publisher_id, chamber)["public_slug"]
        url = quorum_public.json_url(slug)
        data = json.loads(reordered[url])
        data["columns"].reverse()
        data["row_data"].reverse()
        reordered[url] = json.dumps(data).encode()
        grid = list(csv.reader(io.StringIO(reordered[quorum_public.csv_url(slug)].decode(), newline="")))
        out = io.StringIO(newline="")
        csv.writer(out).writerows(grid[:1] + list(reversed(grid[1:])))
        reordered[quorum_public.csv_url(slug)] = out.getvalue().encode()
    second = module.acquire_scorecard(module.EDITION, context(reordered)[0]).tables
    for table, identifier in [
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_items", "item_id"),
        ("scorecard_metrics", "metric_id"),
    ]:
        assert {r[identifier] for r in first[table]} == {r[identifier] for r in second[table]}


def test_ffrf_current_period_notice_cannot_be_joined_from_another_congress():
    data = bodies(ffrf_action)
    data[ffrf_action.PERIOD_NOTICE] = data[ffrf_action.PERIOD_NOTICE].replace(b"119th Congress", b"118th Congress")
    with pytest.raises(ScorecardSourceError, match="period cannot"):
        ffrf_action.acquire_scorecard(ffrf_action.EDITION, context(data)[0])
