"""Synthetic publisher layouts prove refusal and identity behavior, not live coverage."""

import hashlib
import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from html import escape
from uuid import uuid4

import pytest

from spicy_docs.extraction import Observation, PageContent, PageResult, TableObservation, TextBlock
from spicy_docs.schemas.scorecard_tables import SCORECARD_TABLES
from spicy_docs.sources.scorecards import heritage_action, nea
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def source_context(payloads, *, status=200, policy="hash_only"):
    requested, retained = [], []

    def fetch(url):
        requested.append(url)
        body = payloads(url, requested.count(url)) if callable(payloads) else payloads[url]
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        if isinstance(body, str):
            body = body.encode()
        return CapturedBodyResponse(url, url, status, "application/octet-stream", "2026-10-03T12:00:00Z", body)

    def capture(response, *, stage):
        retained.append((response, stage))
        return {"capture_id": uuid4().hex}

    context = ScorecardContext(fetch, capture, evidence_policy=policy)
    if hasattr(payloads, "documents"):
        context.pdf_extractor = FixtureExtractor(payloads)
        context.retain_extraction = lambda *args, **kwargs: {"extraction_id": str(uuid4())}
    return context, requested, retained


def identities(acquisition):
    return {
        name: {contract.key(row) for row in acquisition.tables[name]}
        for name, contract in SCORECARD_TABLES.items()
        if name != "scorecard_snapshots"
    }


def nea_html(senate, house):
    tables = []
    for headings, rows in zip(nea.HEADERS, (senate, house)):
        header = "".join(f"<th>{escape(value)}</th>" for value in headings)
        cells = "".join("<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row) + "</tr>" for row in rows)
        tables.append(f"<table><thead><tr>{header}</tr></thead><tbody>{cells}</tbody></table>")
    return (
        f"<main>NEA Legislative Report Card for the 119th Congress (2025). "
        f"Grades include disclosed votes and qualitative activity. Section with embed "
        f'<a href="{nea.GRADES}">Grades</a><a href="{nea.VOTES}">Scored votes</a>' + "".join(tables) + "</main>"
    )


class FakePage:
    def __init__(self, text="", rows=(), table_count=1):
        self.text, self.rows, self.table_count = text, list(rows), table_count


class FakePdf(list):
    pass


class PdfPayloads(dict):
    def __init__(self, data, documents):
        super().__init__(data)
        self.documents = documents


class FixtureExtractor:
    def __init__(self, payloads):
        self.payloads = payloads

    def extract(self, source, *, media_type):
        document = next(self.payloads.documents[url] for url, body in self.payloads.items() if body == source)
        for number, page in enumerate(document, 1):
            tables = ()
            if page.rows:
                table = TableObservation(
                    1,
                    None,
                    len(page.rows),
                    len(page.rows[0]),
                    tuple(tuple(row) for row in page.rows),
                    tuple(tuple(None for _ in row) for row in page.rows),
                )
                tables = (table,) * page.table_count
            block = TextBlock(page.text, observation="full")
            observation = Observation(
                "full",
                page.text,
                {"backend": "docling", "model_identity_resolved": True, "converter_identity": {"fixture": "synthetic"}},
                {"status": "SUCCESS"},
                (block,),
                tables=tables,
            )
            yield PageResult(
                {
                    "page": number,
                    "page_count": len(document),
                    "media_type": media_type,
                    "source_sha256": hashlib.sha256(source).hexdigest(),
                    "source_size_bytes": len(source),
                },
                PageContent((block,), (observation,)),
                tuple(replace(t, page=number) for t in tables),
            )


def nea_fixture(monkeypatch, *, reverse=False):
    senate = [("NES", "Synthetic Senator", "F"), ("VT", "Other Senator", "A")]
    house = [("CA", "01", "Synthetic Representative", "B"), ("AK", "At-large", "Other Representative", "A")]
    if reverse:
        senate.reverse()
        house.reverse()
    # The page counts are the adapter's explicitly qualified publisher boundary.
    grades = FakePdf([FakePage("119th Congress (2025)", senate), FakePage(rows=house)])
    grades.extend(FakePage(rows=[("NEA Grade",)]) for _ in range(11))
    blocks = [
        f"• Synthetic measure {number} (H.R. {number}) "
        f"({'Senate' if number <= 6 else 'House'} Vote 1-{number}) NEA {'supported' if number % 2 else 'opposed'}."
        for number in range(1, 13)
    ]
    votes = FakePdf([FakePage("first session of the 119th Congress (2025) " + " ".join(blocks)), FakePage()])
    documents = {nea.GRADES: grades, nea.VOTES: votes}
    payloads = PdfPayloads(
        {
            nea.INDEX: nea_html(senate, house),
            nea.GRADES: b"%PDF-1.7 synthetic grade PDF\n%%EOF",
            nea.VOTES: b"%PDF-1.7 synthetic vote PDF\n%%EOF",
        },
        documents,
    )
    return payloads, documents


def test_nea_complete_chamber_tables_reconcile_and_keep_literal_state_and_grade(monkeypatch):
    payloads, _ = nea_fixture(monkeypatch)
    context, requested, retained = source_context(payloads)
    assert nea.list_scorecards(context) == (nea.EDITION,)
    result = nea.acquire_scorecard(nea.EDITION, context)
    validate_scorecard_bundle(result.tables)
    assert set(result.tables) == set(SCORECARD_TABLES)
    assert result.tables["scorecard_members"][0]["state"] == "NES"
    grades = result.tables["scorecard_member_ratings"]
    assert {row["value_text"] for row in grades} == {"A", "B", "F"}
    assert all(row["value_number"] is None for row in grades)
    assert len(result.tables["scorecard_items"]) == 12
    assert result.tables["scorecard_member_item_results"] == []
    assert len(retained) == len(requested) == 4
    assert len(result.capture_ids) == 3  # The listing probe is not part of the edition.
    snapshot = result.tables["scorecard_snapshots"][0]
    assert snapshot["completeness_status"] == "complete"
    assert "cell-for-cell" in result.completeness_rule
    assert snapshot["evidence_policy"] == "hash_only"
    assert any(role["role"] == "corroboration" for role in json.loads(snapshot["capture_roles_json"]))


def test_nea_member_and_item_keys_survive_source_row_reordering(monkeypatch):
    payloads, _ = nea_fixture(monkeypatch)
    first = nea.acquire_scorecard(nea.EDITION, source_context(payloads)[0])
    payloads, _ = nea_fixture(monkeypatch, reverse=True)
    second = nea.acquire_scorecard(nea.EDITION, source_context(payloads)[0])
    assert identities(first) == identities(second)
    assert first.snapshot_id != second.snapshot_id


@pytest.mark.parametrize(
    "fault", ["missing_chamber", "wrong_header", "empty_table", "unsupported_grade", "missing_file"]
)
def test_nea_listing_refuses_layout_drift(monkeypatch, fault):
    payloads, _ = nea_fixture(monkeypatch)
    html = payloads[nea.INDEX]
    if fault == "missing_chamber":
        html = html[: html.rfind("<table>")] + "</main>"
    elif fault == "wrong_header":
        html = html.replace("119th Congressional Grade", "Rating", 1)
    elif fault == "empty_table":
        start, end = html.index("<tbody>"), html.index("</tbody>")
        html = html[:start] + "<tbody>" + html[end:]
    elif fault == "unsupported_grade":
        html = html.replace("<td>F</td>", "<td>A+</td>")
    else:
        html = html.replace(nea.GRADES, "https://www.nea.org/new-edition.pdf")
    payloads[nea.INDEX] = html
    with pytest.raises(ScorecardSourceError):
        nea.list_scorecards(source_context(payloads)[0])


@pytest.mark.parametrize(
    "fault",
    [
        "grade_pages",
        "grade_edition",
        "grade_tables",
        "grade_missing",
        "grade_changed",
        "vote_pages",
        "vote_edition",
        "vote_count",
        "vote_target",
        "vote_ambiguous",
    ],
)
def test_nea_refuses_incomplete_or_changed_pdf_renditions(monkeypatch, fault):
    payloads, documents = nea_fixture(monkeypatch)
    grades, votes = documents[nea.GRADES], documents[nea.VOTES]
    if fault == "grade_pages":
        grades.pop()
    elif fault == "grade_edition":
        grades[0].text = "118th Congress"
    elif fault == "grade_tables":
        grades[0].table_count = 2
    elif fault == "grade_missing":
        grades[0].rows.pop()
    elif fault == "grade_changed":
        grades[0].rows[0] = ("NE", "Synthetic Senator", "F")
    elif fault == "vote_pages":
        votes.pop()
    elif fault == "vote_edition":
        votes[0].text = votes[0].text.replace("119th", "118th")
    elif fault == "vote_count":
        votes[0].text = votes[0].text.rsplit("•", 1)[0]
    elif fault == "vote_target":
        votes[0].text = votes[0].text.replace("NEA supported", "Publisher supported", 1)
    else:
        votes[0].text = votes[0].text.replace("(Senate Vote 1-1)", "(Senate Vote 1-1) (Senate Vote 1-2)")
    with pytest.raises(ScorecardSourceError):
        nea.acquire_scorecard(nea.EDITION, source_context(payloads)[0])


def heritage_fixture(*, reverse=False):
    members = [
        {
            "congId": "source-one",
            "name": "Synthetic Member",
            "chamber": "House",
            "state": "CA",
            "district": "01",
            "party": "X",
            "score": "94",
        },
        {
            "congId": "source-two",
            "name": "Other Member",
            "chamber": "House",
            "state": "CA",
            "district": "02",
            "party": "Y",
            "score": "N/A",
        },
    ]
    if reverse:
        members.reverse()

    def api_member(member):
        row = {
            **member,
            "cong_id": member["congId"],
            "score": None if member["score"] == "N/A" else int(member["score"]),
        }
        del row["congId"]
        return row

    all_members = [api_member(member) for member in members]
    all_members.append(
        {
            "cong_id": "source-former",
            "name": "Former Member",
            "chamber": "House",
            "state": "CA",
            "district": "03",
            "party": "Z",
            "score": 75,
        }
    )
    vote = {
        "roll_id": "119-house-1-8",
        "session_title": "119",
        "title": "Synthetic vote",
        "chamber": "House",
        "number": "H.R.8",
        "preferred_vote": "yes",
    }
    cosponsor = {
        "identifier": "119-hr-9",
        "session": "119",
        "title": "Synthetic cosponsorship",
        "chamber": "House",
        "number": "H.R.9",
        "sponsor_position": "support",
    }
    vote_detail = {
        **vote,
        "yesBallots": {"data": all_members[:1]},
        "noBallots": {"data": all_members[1:2]},
        "notVotingBallots": {"data": all_members[2:]},
    }
    sponsor_detail = {**cosponsor, "sponsors": {"data": all_members[:1]}, "nonSponsors": {"data": all_members[1:]}}
    base = heritage_action.BASE
    return {
        heritage_action.EDITION.source_url: '<script>activeCongressionalSession = 119</script><members-search-results :members="'
        + escape(json.dumps(members), quote=True)
        + '"></members-search-results>',
        base + "/api/scorecard/votes?session=119": {
            "data": [vote],
            "meta": {"total": 1, "last_page": 1},
            "links": {"next": None},
        },
        base + "/api/scorecard/cosponsorships?session=119": {"data": [cosponsor], "message": "success"},
        base + "/api/scorecard/vote?rollId=119-house-1-8": {"data": vote_detail},
        base + "/api/scorecard/cosponsorship?identifier=119-hr-9": {"data": sponsor_detail},
    }


def test_heritage_reads_all_catalog_items_and_reconciles_overall_scores():
    payloads = heritage_fixture()
    context, requested, retained = source_context(payloads)
    assert heritage_action.list_scorecards(context) == (heritage_action.EDITION,)
    result = heritage_action.acquire_scorecard(heritage_action.EDITION, context)
    validate_scorecard_bundle(result.tables)
    assert Counter(requested)[heritage_action.EDITION.source_url] == 3
    assert len(retained) == len(requested) == 9
    assert len(result.capture_ids) == 8
    assert {row["item_kind_text"] for row in result.tables["scorecard_items"]} == {"roll call", "cosponsorship"}
    ratings = {row["publisher_member_key"]: row["value_text"] for row in result.tables["scorecard_member_ratings"]}
    assert ratings == {"source-one": "94", "source-two": "N/A", "source-former": "75"}
    outcomes = result.tables["scorecard_member_item_results"]
    assert len(outcomes) == 6
    assert all(row["contribution_number"] is None and row["contribution_text"] is None for row in outcomes)
    assert {row["result_text"] for row in outcomes} == {
        "yesBallots",
        "noBallots",
        "notVotingBallots",
        "sponsors",
        "nonSponsors",
    }
    assert all(
        json.loads(row["identifiers_json"])[0]["scheme"] == "cong_id" for row in result.tables["scorecard_members"]
    )
    assert "catalogs repeated unchanged" in result.completeness_rule


def test_heritage_keys_use_native_identity_independent_of_order():
    first = heritage_action.acquire_scorecard(heritage_action.EDITION, source_context(heritage_fixture())[0])
    second = heritage_action.acquire_scorecard(
        heritage_action.EDITION, source_context(heritage_fixture(reverse=True))[0]
    )
    assert identities(first) == identities(second)
    assert first.snapshot_id != second.snapshot_id


def test_heritage_senate_null_district_remains_source_null():
    payloads = heritage_fixture()

    def senate(value):
        if isinstance(value, list):
            return [senate(child) for child in value]
        if isinstance(value, dict):
            return {
                name: None if name == "district" else "Senate" if name == "chamber" else senate(child)
                for name, child in value.items()
            }
        return value

    for url, payload in payloads.items():
        if isinstance(payload, dict):
            payloads[url] = senate(payload)
        else:
            from bs4 import BeautifulSoup

            html = BeautifulSoup(payload, "html.parser")
            node = html.select_one("members-search-results")
            node[":members"] = json.dumps(senate(json.loads(node[":members"])))
            payloads[url] = str(html)
    result = heritage_action.acquire_scorecard(heritage_action.EDITION, source_context(payloads)[0])
    assert all(
        row["district"] is None and row["chamber_text"] == "Senate" for row in result.tables["scorecard_members"]
    )


@pytest.mark.parametrize("members", [[{}], ["not a member object"], [{"congId": []}]])
def test_heritage_malformed_native_member_identity_is_a_source_refusal(members):
    payload = (
        '<script>activeCongressionalSession = 119</script><members-search-results :members="'
        + escape(json.dumps(members), quote=True)
        + '"></members-search-results>'
    )
    with pytest.raises(ScorecardSourceError):
        heritage_action.list_scorecards(source_context({heritage_action.EDITION.source_url: payload})[0])


def test_heritage_wrong_detail_document_shape_is_a_source_refusal():
    payloads = heritage_fixture()
    payloads[heritage_action.BASE + "/api/scorecard/vote?rollId=119-house-1-8"] = "[]"
    with pytest.raises(ScorecardSourceError):
        heritage_action.acquire_scorecard(heritage_action.EDITION, source_context(payloads)[0])


def test_nea_missing_methodology_container_is_a_source_refusal(monkeypatch):
    payloads, _ = nea_fixture(monkeypatch)
    payloads[nea.INDEX] = payloads[nea.INDEX].replace("<main>", "<div>").replace("</main>", "</div>")
    with pytest.raises(ScorecardSourceError):
        nea.acquire_scorecard(nea.EDITION, source_context(payloads)[0])


@pytest.mark.parametrize(
    "fault", ["next_page", "last_page", "total", "wrong_period", "duplicate_item", "empty_catalog", "cosponsor_limit"]
)
def test_heritage_catalog_completeness_and_period_guards(fault):
    payloads = heritage_fixture()
    votes = payloads[heritage_action.BASE + "/api/scorecard/votes?session=119"]
    if fault == "next_page":
        votes["links"]["next"] = "?page=2"
    elif fault == "last_page":
        votes["meta"]["last_page"] = 2
    elif fault == "total":
        votes["meta"]["total"] = 2
    elif fault == "wrong_period":
        votes["data"][0]["session_title"] = "118"
    elif fault == "duplicate_item":
        votes["data"].append(deepcopy(votes["data"][0]))
        votes["meta"]["total"] = 2
    elif fault == "empty_catalog":
        votes["data"] = []
        votes["meta"]["total"] = 0
    else:
        catalog = payloads[heritage_action.BASE + "/api/scorecard/cosponsorships?session=119"]
        catalog["data"] *= 25
    with pytest.raises(ScorecardSourceError):
        heritage_action.acquire_scorecard(heritage_action.EDITION, source_context(payloads)[0])


@pytest.mark.parametrize(
    "fault",
    [
        "missing_group",
        "unexpected_group",
        "malformed_group",
        "repeated_member",
        "score_changed",
        "detail_identity",
        "detail_period",
        "title_changed",
        "empty_results",
    ],
)
def test_heritage_refuses_partial_or_conflicting_item_results(fault):
    payloads = heritage_fixture()
    detail = payloads[heritage_action.BASE + "/api/scorecard/vote?rollId=119-house-1-8"]["data"]
    if fault == "missing_group":
        del detail["notVotingBallots"]
    elif fault == "unexpected_group":
        detail["presentBallots"] = {"data": []}
    elif fault == "malformed_group":
        detail["noBallots"]["data"] = None
    elif fault == "repeated_member":
        detail["noBallots"]["data"].append(deepcopy(detail["yesBallots"]["data"][0]))
    elif fault == "score_changed":
        detail["yesBallots"]["data"][0]["score"] = 95
    elif fault == "detail_identity":
        detail["roll_id"] = "119-house-1-9"
    elif fault == "detail_period":
        detail["session_title"] = "118"
    elif fault == "title_changed":
        detail["title"] = "Different catalog item"
    else:
        for group in ("yesBallots", "noBallots", "notVotingBallots"):
            detail[group]["data"] = []
    with pytest.raises(ScorecardSourceError):
        heritage_action.acquire_scorecard(heritage_action.EDITION, source_context(payloads)[0])


@pytest.mark.parametrize("changed", ["members", "votes", "cosponsorships"])
def test_heritage_rechecks_each_population_before_acceptance(changed):
    payloads = heritage_fixture()
    selected = (
        heritage_action.EDITION.source_url
        if changed == "members"
        else heritage_action.BASE + f"/api/scorecard/{changed}?session=119"
    )

    def fetch(url, occurrence):
        payload = deepcopy(payloads[url])
        if url == selected and occurrence == 2:
            if changed == "members":
                return payload.replace("Synthetic Member", "Changed Member")
            payload["data"][0]["title"] = "Changed while reading"
        return payload

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        heritage_action.acquire_scorecard(heritage_action.EDITION, source_context(fetch)[0])


@pytest.mark.parametrize("adapter", [nea, heritage_action])
@pytest.mark.parametrize(
    "payload,status", [(b"", 200), (b"<html>Challenge page</html>", 200), (b"Missing", 404), (b"Unavailable", 502)]
)
def test_failed_or_empty_listing_is_never_zero_scorecards(adapter, payload, status):
    context, _, retained = source_context(lambda url, count: payload, status=status)
    with pytest.raises(ScorecardSourceError):
        adapter.list_scorecards(context)
    assert len(retained) == 1


@pytest.mark.parametrize("adapter", [nea, heritage_action])
def test_unqualified_historical_edition_refuses_before_network(adapter):
    context, requested, _ = source_context({})
    with pytest.raises(ScorecardSourceError, match="qualified"):
        adapter.acquire_scorecard(replace(adapter.EDITION, edition_id="118", congress="118"), context)
    assert requested == []
