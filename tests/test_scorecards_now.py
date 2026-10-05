"""Bounded NOW native grids prove complete source scope and refusal boundaries."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import now
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards/now"


@pytest.fixture(autouse=True)
def bounded_scope(monkeypatch):
    monkeypatch.setattr(now, "REVIEWED_ROWS", {scope: {"AL": 2, "AZ": 1, "IL": 1} for scope in now.REVIEWED_ROWS})


def acquire(
    *,
    edition_id=now.EDITION_2008,
    operation=None,
    reread_only=False,
    target="house",
    status=200,
    content_type="text/html",
    truncated=False,
    resolved=None,
    selected=None,
    charset=None,
):
    seen, captures = {}, []

    def fetch(url):
        seen[url] = seen.get(url, 0) + 1
        name = "summary" if url == now.SUMMARY_URL else "house" if "house_votes" in url else "senate"
        year = "2006" if "elections2006" in url else "2008"
        html = BeautifulSoup((FIXTURES / (year + "-" + name + ".html")).read_bytes(), "html.parser")
        if charset:
            meta = html.new_tag("meta")
            meta["http-equiv"] = "Content-Type"
            meta["content"] = "text/html; charset=" + charset
            html.head.append(meta)
        if operation and name == target and (not reread_only or seen[url] == 2):
            operation(html)
        body = html.decode(eventual_encoding=None).encode()
        return CapturedBodyResponse(
            url, resolved or url, status, content_type, "2026-10-05T00:00:00Z", body[:-7] if truncated else body
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    chosen = selected or now.edition(edition_id)
    return now.acquire_scorecard(chosen, ScorecardContext(fetch, capture)).tables, captures


def test_complete_combined_grids_keep_occurrences_all_marks_and_no_aggregate_metric():
    tables, captures = acquire()
    assert len(captures) == 6
    assert len(tables["scorecard_members"]) == 8
    assert len(tables["scorecard_items"]) == 32
    assert len(tables["scorecard_member_item_results"]) == 128
    assert not tables["scorecard_metrics"] and not tables["scorecard_member_ratings"]
    assert not tables["scorecard_metric_items"]
    assert {r["result_text"] for r in tables["scorecard_member_item_results"]} == {"+", "-", "NV", "I", "P", "S"}
    assert all(
        r["metric_id"] is None and r["counts_toward_metric"] is None for r in tables["scorecard_member_item_results"]
    )
    assert all(r["identifiers_json"] == "[]" for r in tables["scorecard_members"])
    assert [r["district"] for r in tables["scorecard_members"][:2]] == ["1", "1"]
    assert len({r["publisher_member_key"] for r in tables["scorecard_members"]}) == 8
    assert tables["scorecards"][0]["session_text"] is None
    assert tables["scorecards"][0]["timespan_text"] == "110th Congress, Combined Sessions"
    assert tables["scorecards"][0]["published_at_text"] == "2008-10-17"
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_items_preserve_link_sessions_positions_and_repeated_citations():
    tables, _ = acquire()
    assert {item["session_text"] for item in tables["scorecard_items"]} == {"1", "2"}
    item = tables["scorecard_items"][0]
    assert item["publisher_position_text"] == "FOR the bill"
    assert item["position_basis"] == "explicit"
    refs = json.loads(item["references_json"])
    assert refs[0]["source_path"].endswith("/span[1]/a/@href")
    assert refs[1]["session_text"] == "1"
    assert [ref["citation_text"] for ref in refs if ref["kind"] == "bill"] == ["H.R. 9", "H.R. 9"]


def test_complete_senate_2006_keeps_doubled_context_urls_and_correct_primary_rolls():
    tables, captures = acquire(edition_id=now.EDITION_2006_SENATE)
    assert len(captures) == 2
    assert len(tables["scorecard_items"]) == 23
    assert len(tables["scorecard_member_item_results"]) == 92
    assert tables["scorecards"][0]["published_at_text"] == "2006-11-03"
    for n, roll in [(5, "212"), (10, "2")]:
        item = tables["scorecard_items"][n - 1]
        assert item["roll_number_text"] == roll
        refs = json.loads(item["references_json"])
        assert refs[1]["roll_number_text"] == roll
        assert refs[2]["kind"] == "publisher_context"
        assert refs[2]["citation_text"].count("http://www.now.org/congress/") == 2
        method = next(
            row
            for row in tables["scorecard_methodologies"]
            if row["methodology_id"] == "senate:item:" + item["publisher_item_id"]
        )
        native = json.loads(method["methodology_text"])
        assert [link["role"] for link in native["links"]] == ["contextual-reference", "scored-item-detail"]
        assert native["links"][1]["attributes"]["href"] == refs[0]["citation_text"]
        assert native["title_native"]["attributes"]["onclick"] == "expandcontent(this, 'sc" + str(n) + "')"


def test_every_authored_context_and_malformed_header_attributes_survive():
    tables, _ = acquire()
    context = next(row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "house:native-context")
    native = json.loads(context["methodology_text"])
    assert "Additional synthetic source note" in native["body"]["text"]
    assert 'name="create_date"' in native["head"]["html"]
    assert 'id="votes"' not in native["body"]["html"]
    header = next(
        row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "senate:native-grid-context"
    )
    native = json.loads(header["methodology_text"])
    assert 'rights"' in native["headers_and_spacers"][0]["cells"][3]["html"]
    member = json.loads(tables["scorecard_members"][0]["notes_text"])
    assert member["member_href"] == "bio/?id=100"
    assert member["cells"][0]["attributes"] == {"class": ["firstcol"]}


@pytest.mark.parametrize(
    "edition_id,target",
    [(now.EDITION_2008, target) for target in ("summary", "house", "senate")] + [(now.EDITION_2006_SENATE, "senate")],
)
def test_literal_charset_is_retained_and_metadata_only_reread_change_refuses(edition_id, target):
    tables, _ = acquire(edition_id=edition_id, charset="iso-8859-1")
    retained = [json.loads(row["methodology_text"]) for row in tables["scorecard_methodologies"]]
    contexts = [context for context in retained if "head" in context]
    assert contexts
    for context in contexts:
        meta = BeautifulSoup(context["head"]["html"], "html.parser").find("meta", attrs={"http-equiv": "Content-Type"})
        assert meta["content"] == "text/html; charset=iso-8859-1"

    def change_metadata(html):
        html.find("meta", attrs={"http-equiv": "Content-Type"})["content"] = "text/html; charset=windows-1252"

    with pytest.raises(ScorecardSourceError):
        acquire(
            edition_id=edition_id,
            charset="iso-8859-1",
            target=target,
            operation=change_metadata,
            reread_only=True,
        )


def test_malformed_senate_header_is_preserved_and_repair_or_new_attributes_refuse():
    def repair(html):
        html.select_one("#STATE_AL_0").select("a")[2]["title"] = (
            'Promoting Fetal "Rights" (08/02/2007, Roll Call No. 302)'
        )

    def new_attribute(html):
        html.select_one("#STATE_AL_0").select("a")[2]["new-policy"] = "Excluded"

    for operation in (repair, new_attribute):
        with pytest.raises(ScorecardSourceError, match="malformed attributes"):
            acquire(operation=operation, target="senate")


def test_additional_narrative_links_remain_contextual_and_do_not_replace_primary_roll():
    def append(html):
        anchor = html.new_tag("a", href="https://now.org/synthetic/context")
        anchor.string = "Related source account"
        html.select_one("dl#keyvotes dd").insert(0, anchor)

    tables, _ = acquire(operation=append)
    item = tables["scorecard_items"][0]
    refs = json.loads(item["references_json"])
    assert item["roll_number_text"] == "1"
    assert refs[0]["kind"] == "publisher_item"
    assert refs[2]["kind"] == "publisher_context"
    assert refs[2]["citation_text"] == "https://now.org/synthetic/context"


MUTATIONS = [
    lambda h: h.select_one("#STATE_AL_100").decompose(),
    lambda h: h.select_one("#STATE_AL_101").__setitem__("id", "STATE_AL_100"),
    lambda h: h.select_one("#STATE_AL_100 a").__setitem__("href", "bio/?id=999"),
    lambda h: h.select_one("#STATE_AL_100 td").insert(0, "Eligibility changed "),
    lambda h: setattr(h.select_one("#STATE_AL_100 a"), "string", "Other (D-NY-1)"),
    lambda h: h.select_one("#STATE_AL_100").select("td")[-1].decompose(),
    lambda h: h.select_one("#STATE_AL_100").select("td")[1].append(h.new_tag("span", title="Excluded")),
    lambda h: setattr(h.select_one("#STATE_AL_100").select("td")[1], "string", "NEW"),
    lambda h: h.select_one("#STATE_AL_spacer_2").decompose(),
    lambda h: h.select_one("option[value=IL]").decompose(),
    lambda h: h.select_one("#votes").append("New authored row"),
    lambda h: h.select_one("#votes").append(h.new_tag("thead")),
    lambda h: h.select_one("dl#keyvotes dd").decompose(),
    lambda h: h.select_one("dl#keyvotes").append("New authored explanation"),
    lambda h: h.select_one("dl#keyvotes dd span").unwrap(),
    lambda h: h.select_one("dl#keyvotes dd a").__setitem__("href", "https://other.example/vote"),
    lambda h: h.select_one("#STATE_IL_0 a").__setitem__("href", "vote.xc?other"),
    lambda h: setattr(h.select_one(".cwh2 h2"), "string", "Different Congress"),
    lambda h: h.select_one("meta[name=create_date]").__setitem__("content", "2013-04-24"),
    lambda h: setattr(h.select_one("li"), "string", "Different action meaning"),
    lambda h: h.select_one("dl#keyvotes dd").append(" A vote AGAINST the bill was correct."),
]


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("reread_only", [False, True])
def test_incomplete_or_unreviewed_native_grids_refuse(operation, reread_only):
    with pytest.raises(ScorecardSourceError):
        acquire(operation=operation, reread_only=reread_only)


@pytest.mark.parametrize("selector", ["footer", "#STATE_AL_0 th", "dl#keyvotes dd"])
def test_new_stable_context_survives_and_authored_reread_drift_refuses(selector):
    def append(html):
        html.select_one(selector).append(" Additional source context")

    tables, _ = acquire(operation=append)
    assert any("Additional source context" in row["methodology_text"] for row in tables["scorecard_methodologies"])
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(operation=append, reread_only=True)


def test_nonvisible_comment_drift_does_not_change_source_facts():
    tables, _ = acquire(
        operation=lambda h: h.select_one("#STATE_AL_100").insert(0, Comment("Nonvisible")), reread_only=True
    )
    assert len(tables["scorecard_members"]) == 8


def test_summary_witness_disagreement_refuses_and_summary_context_drift_refuses():
    def disagree(html):
        html.select_one("#STATE_AZ_200").select("td")[1].string = "NV"

    with pytest.raises(ScorecardSourceError, match="candidate witnesses"):
        acquire(operation=disagree, target="senate")
    with pytest.raises(ScorecardSourceError, match="summary source facts changed"):
        acquire(operation=lambda h: h.footer.append("New summary note"), target="summary", reread_only=True)


@pytest.mark.parametrize(
    "options",
    [
        {"status": 403},
        {"status": 404},
        {"content_type": None},
        {"content_type": "application/json"},
        {"truncated": True},
        {"resolved": "https://web.archive.org/other"},
    ],
)
def test_bad_captures_refuse_instead_of_empty_success(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_named_metadata_unknown_history_and_incomplete_house_refuse():
    with pytest.raises(ScorecardSourceError, match="metadata"):
        acquire(selected=replace(now.edition(now.EDITION_2008), year="2013"))
    for unsupported in ["109-combined-2006-house-archived-native", "2005-positions", "1998", "2026"]:
        with pytest.raises(ScorecardSourceError, match="lacks item narratives"):
            now.edition(unsupported)
    context = ScorecardContext(
        lambda url: pytest.fail("Catalog must not fetch unselected sources"), lambda response, **kwargs: {}
    )
    assert now.list_scorecards(context) == (now.edition(now.EDITION_2008), now.edition(now.EDITION_2006_SENATE))
