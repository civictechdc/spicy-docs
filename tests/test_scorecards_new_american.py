"""Source report boundaries, independent native views, source conflicts and stable identities."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import new_american as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture_sources(*, product="Freedom Index", missing_score=False):
    title = product + " 119-3"
    count = 10 if product == "Freedom Index" else 6
    index = f'<html><h2><a href="https://freedomindex.us/us/report/254/">{title}</a></h2></html>'
    method = "<html><div><h3>The Scoring</h3><p>constitutional votes; fewer than five votes; lifetime score; did not vote.</p></div></html>"
    data = {reader.INDEX: index.encode(), reader.ABOUT: method.encode()}
    for code, chamber in [("H", "House"), ("S", "Senate")]:
        votes, cards = {}, []
        for i in range(count):
            identifier = str((100 if code == "H" else 200) + i)
            native = {
                "id": int(identifier),
                "title": f"{i + 21}. Action {i}",
                "impact_summary": "Source summary",
                "text_more": "<p>Rejected 48 to 50. Source narrative.</p>",
                "bill_number": "H.R. 7148",
                "rollcall_number": str(i + 11),
                "votes_for": "48",
                "votes_against": "49",
                "date_formatted": "Jan 15, 2026",
                "bill_url": "https://www.congress.gov/bill/119th-congress/house-bill/7148",
                "url_vote": f"https://freedomindex.us/us/vote/{identifier}/",
                "citation_html": "Article I Section 8",
                "citation_keys": ["Art-I_Sec-8"],
            }
            votes[identifier] = native
            cards.append(
                f'<div class="fi-vote-card" data-vote-id="{identifier}" id="vcard-{identifier}"><h3>{native["title"]}</h3>'
                '<span class="text-nowrap">Constitutional Vote: No</span><span>Cost per household: -$1,373.00/year</span></div>'
            )
        items = list(votes.values())
        glyphs = ["fa-check", "fa-xmark", "fa-minus"] + ["fa-check"] * (count - 3)
        score, number = ("N/A", "-1") if missing_score else ("47%", "47")
        district = "1st district" if code == "H" else ""
        attrs = f'data-state="CA" data-district="{district}" data-party="r" data-score="{number}"'
        link = '<a href="https://freedomindex.us/legislator/123/">Source Member</a>'
        grid = f'<div id="fi-report-grid"><div class="fi-legislator-card-vote" data-leg-id="123" {attrs}>'
        grid += f'<div class="card-header">{link}<span class="fs-7 fw-bold">{score}</span></div><div class="card-body">'
        for native, glyph in zip(items, glyphs, strict=True):
            grid += f'<div><div class="flex-grow-1">{native["title"]}</div><div class="flex-shrink-0"><i class="fas {glyph}"></i></div></div>'
        grid += "</div></div></div>"
        table = (
            "<table><thead><tr>"
            + "".join(
                f"<th>{h}</th>" for h in ["Name", "Party", "State", "Score", *[str(i + 21) for i in range(count)]]
            )
            + "</tr></thead>"
        )
        table += f'<tbody id="fi-report-table-body"><tr class="scorecard-row" {attrs}><th>{link}</th><td>R</td><td>CA</td><th>{score}</th>'
        table += "".join(f'<td class="fi-vote"><i class="fas {g}"></i></td>' for g in glyphs) + "</tr></tbody></table>"
        head = f'<html><div id="fi-report"><div class="container-xl"><h1>{title}</h1></div><div class="container-xl"><div class="row"><div class="col-12"><div class="card"><div class="card-body"><p>Literal original introduction.</p></div></div></div></div><h2>{chamber} Votes</h2>'
        tail = (
            "</div></div><script>window.fiVoteData = "
            + json.dumps(votes)
            + ";$('.fi-legislator-card-vote, .scorecard-row').each(function(){});</script></html>"
        )
        base = "https://freedomindex.us/us/report/254/chamber/" + code + "/"
        data[base], data[base + "?view=table"] = (
            (head + "".join(cards) + grid + tail).encode(),
            (head + "".join(cards) + table + tail).encode(),
        )
    return data


def run(data, *, mutate=None, status=200):
    calls, seen, captures = [], {}, []

    def fetch(url):
        calls.append(url)
        seen[url] = seen.get(url, 0) + 1
        body = data[url]
        if mutate:
            body = mutate(url, seen[url], body)
        response = CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", body)
        return response

    def retain(response, **kwargs):
        captures.append(response)
        return {"capture_id": str(uuid4())}

    context = ScorecardContext(fetch, retain)
    edition = reader.list_scorecards(context)[0]
    result = reader.acquire_scorecard(edition, context)
    return result, calls, captures


def test_literal_scores_distinct_actions_full_native_metadata_and_glyphs():
    result, calls, _ = run(fixture_sources())
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_items"]) == 20
    assert len({i["item_id"] for i in result.tables["scorecard_items"]}) == 20
    assert {i["bill_citation_text"] for i in result.tables["scorecard_items"]} == {"H.R. 7148"}
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "47%"
    assert result.tables["scorecard_member_ratings"][0]["value_number"] == "47"
    assert result.tables["scorecard_members"][0]["district"] == "1st district"
    assert (
        result.tables["scorecard_members"][0]["identifiers_json"]
        == '[{"scheme":"freedomindex.us:legislator","value":"123"}]'
    )
    assert all(i["session_text"] is None for i in result.tables["scorecard_items"])
    results = result.tables["scorecard_member_item_results"]
    assert {r["result_text"] for r in results} == reader.GLYPHS
    assert all(r["action_text"] is None for r in results)
    metadata = json.loads(
        next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "vote:100")[
            "methodology_text"
        ]
    )
    assert metadata["native_vote_json"]["votes_against"] == "49"
    assert "48 to 50" in metadata["native_vote_json"]["text_more"]
    assert "-$1,373.00/year" in metadata["native_vote_card_text"]
    assert len(calls) == 11  # Listing and ten acquisition observations.


def test_short_scorecard_remains_a_distinct_source_product():
    result, _, _ = run(fixture_sources(product="Scorecard"))
    assert len(result.tables["scorecard_items"]) == 12
    assert result.tables["scorecards"][0]["series_id"] == "new_american:Scorecard"


def test_native_official_urls_are_direct_occurrences_beside_distinct_actions_on_one_bill():
    result, _, _ = run(fixture_sources())
    items = result.tables["scorecard_items"]
    assert len({item["item_id"] for item in items}) == 20
    for item in items:
        refs = json.loads(item["references_json"])
        assert refs == [
            {
                "occurrence_id": "native-bill-url",
                "kind": "url",
                "citation_text": "https://www.congress.gov/bill/119th-congress/house-bill/7148",
                "source_path": item["source_path"] + "/bill_url",
            }
        ]
        assert not any("session_text" in ref or "roll_number_text" in ref or "year_text" in ref for ref in refs)


def test_native_na_and_sorting_sentinel_do_not_become_numeric_ratings():
    result, _, _ = run(fixture_sources(missing_score=True))
    assert all(
        r["value_text"] == "N/A" and r["value_number"] is None for r in result.tables["scorecard_member_ratings"]
    )
    assert result.tables["scorecard_member_ratings"][0]["notes_text"] == '{"native_data_score":"-1"}'


@pytest.mark.parametrize("replacement", [b"", b"<html>404 not found</html>", b"<html></html>"])
def test_empty_or_wrong_source_refuses_scope(replacement):
    data = fixture_sources()
    data["https://freedomindex.us/us/report/254/chamber/H/?view=table"] = replacement
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_http_failure_preserves_refusal_instead_of_returning_zero_editions():
    with pytest.raises(ScorecardSourceError, match="HTTP 500"):
        run(fixture_sources(), status=500)


@pytest.mark.parametrize(
    "old,new",
    [(b"fa-xmark", b"fa-question"), (b"House Votes", b"Senate Votes"), (b'data-leg-id="123"', b'data-leg-id="456"')],
)
def test_source_layout_and_identity_drift_refuse(old, new):
    data = fixture_sources()
    route = "https://freedomindex.us/us/report/254/chamber/H/"
    data[route] = data[route].replace(old, new)
    with pytest.raises(ScorecardSourceError):
        run(data)


def test_final_table_change_refuses_complete_snapshot():
    def changed(url, number, body):
        if url.endswith("H/?view=table") and number == 2:
            return body.replace(b"47%", b"48%")
        return body

    with pytest.raises(ScorecardSourceError, match="changed during"):
        run(fixture_sources(), mutate=changed)


def test_embedded_vote_property_order_is_not_source_identity():
    data = fixture_sources()
    baseline, _, _ = run(data)
    altered = deepcopy(data)
    for url, body in data.items():
        if b"window.fiVoteData =" not in body:
            continue
        before, after = body.decode().split("window.fiVoteData =", 1)
        native, end = json.JSONDecoder().raw_decode(after.lstrip())
        native = dict(reversed(list(native.items())))
        altered[url] = (before + "window.fiVoteData = " + json.dumps(native) + after.lstrip()[end:]).encode()
    reordered, _, _ = run(altered)
    assert [i["item_id"] for i in baseline.tables["scorecard_items"]] == [
        i["item_id"] for i in reordered.tables["scorecard_items"]
    ]


def test_missing_native_row_in_one_view_refuses_completeness():
    data = fixture_sources()
    route = "https://freedomindex.us/us/report/254/chamber/H/"
    data[route] = data[route].replace(b'id="fi-report-grid"', b'id="incomplete"')
    with pytest.raises(ScorecardSourceError, match="empty"):
        run(data)
