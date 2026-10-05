"""Named NAIFA selected-action syntax and source completeness refusals."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Comment

from spicy_docs.sources.scorecards import life_underwriters as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards/life_underwriters"


@pytest.fixture(autouse=True)
def bounded_scope(monkeypatch):
    monkeypatch.setattr(reader, "GROUP_COUNTS", {"YEAs": 2, "NAYs": 1, "Not Voting": 1})


def acquire(
    *,
    operation=None,
    target="votes",
    reread_only=False,
    status=200,
    content_type="text/html",
    truncated=False,
    empty=False,
    resolved=None,
    selected=None,
    charset=None,
):
    captures, seen = [], {}

    def fetch(url):
        role = next(role for role, spec in reader.SOURCES.items() if spec[0] == url)
        seen[role] = seen.get(role, 0) + 1
        html = BeautifulSoup((FIXTURES / (role + ".html")).read_bytes(), "html.parser")
        if charset:
            html.head.append(
                html.new_tag("meta", attrs={"http-equiv": "Content-Type", "content": "text/html; charset=" + charset})
            )
        if operation and role == target and (not reread_only or seen[role] == 2):
            operation(html)
        body = (
            html.decode(eventual_encoding=None).encode("ascii", "xmlcharrefreplace") if charset else str(html).encode()
        )
        return CapturedBodyResponse(
            url,
            resolved or reader.SOURCES[role][1],
            status,
            content_type,
            "2026-10-05T00:00:00Z",
            b"" if empty else body[:-7] if truncated else body,
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    chosen = selected or reader.edition(reader.EDITION_ID)
    return reader.acquire_scorecard(chosen, ScorecardContext(fetch, capture)).tables, captures


def test_selected_action_preserves_source_names_groups_null_ids_and_no_aggregate_rating():
    tables, captures = acquire()
    assert len(captures) == 6
    assert [stage for _, stage in captures] == [
        "naifa-frontline:" + role + suffix for suffix in ["-original", "-reread"] for role in reader.SOURCES
    ]
    assert [row["member_name"] for row in tables["scorecard_members"]] == [
        "Nelson",
        "Example Independent",
        "Nelson",
        "Example Nonvoter",
    ]
    assert [row["state"] for row in tables["scorecard_members"]] == ["NE", "VT", "FL", "PA"]
    assert all(
        row["publisher_member_id"] is None and row["identifiers_json"] == "[]" for row in tables["scorecard_members"]
    )
    assert len({row["publisher_member_key"] for row in tables["scorecard_members"]}) == 4
    assert [row["result_text"] for row in tables["scorecard_member_item_results"]] == [
        "YEAs",
        "YEAs",
        "NAYs",
        "Not Voting",
    ]
    assert [row["reason_text"] for row in tables["scorecard_member_item_results"]] == [
        "YEAs — 2",
        "YEAs — 2",
        "NAYs — 1",
        "Not Voting - 1",
    ]
    assert all(
        row["metric_id"] is None and row["counts_toward_metric"] is None and row["action_text"] is None
        for row in tables["scorecard_member_item_results"]
    )
    assert all(
        not tables[name]
        for name in [
            "scorecard_metrics",
            "scorecard_member_ratings",
            "scorecard_metric_items",
            "scorecard_metric_components",
        ]
    )
    assert tables["scorecard_publishers"][0]["publisher_id"] == "life_underwriters"
    assert tables["scorecard_publishers"][0]["name"] == reader.PUBLISHER
    assert tables["scorecards"][0]["series_id"] == "life_underwriters:naifa-frontline-selected-actions"
    assert tables["scorecards"][0]["publisher_name_text"] == reader.PUBLISHER
    assert tables["scorecards"][0]["published_at_text"] == "February 15, 2005"
    assert tables["scorecards"][0]["congress_text"] is None and tables["scorecards"][0]["session_text"] is None
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    assert json.loads(tables["scorecard_snapshots"][0]["source_declared_counts_json"]) == {
        "selected_action_groups": reader.GROUP_COUNTS
    }


def test_explicit_article_position_literal_date_and_bill_do_not_invent_official_roll():
    tables, _ = acquire()
    item = tables["scorecard_items"][0]
    assert item["title"] == "Class Action Fairness Act (S.5)"
    assert item["item_date_text"] == "February 10" and item["bill_citation_text"] == "S.5"
    assert item["publisher_position_text"] == "NAIFA has long supported this effort"
    assert item["position_basis"] == "explicit" and item["position_source_path"].endswith("/td[1]/p[1]")
    assert (
        item["publisher_item_id"] is None
        and item["congress_text"] is None
        and item["session_text"] is None
        and item["roll_number_text"] is None
    )
    assert (
        json.loads(item["references_json"])[1]["citation_text"] == "http://www.naifa.org/frontline/classactionvote.html"
    )


def test_all_source_context_attributes_groups_and_occurrence_locators_survive():
    tables, _ = acquire()
    methods = {row["methodology_id"]: json.loads(row["methodology_text"]) for row in tables["scorecard_methodologies"]}
    assert "<body><p>" in methods["issue-native-context"]["body"]["html"]
    assert 'width="471"' not in methods["votes-native-context"]["body"]["html"]
    assert "Synthetic original explanation 6" not in methods["article-native-context"]["body"]["text"]
    assert "Synthetic original explanation 6" in methods["selected-action-article"]["paragraphs"][5]["text"]
    assert len(methods["article-native-context"]["separately_retained_source_paths"]) == 8
    assert methods["selected-action-groups"]["pdf_link"]["attributes"]["href"] == "../pdf/classactionvote.pdf"
    assert methods["selected-action-groups"]["groups"][1]["heading"]["text"] == "NAYs — 1"
    member = json.loads(tables["scorecard_members"][0]["notes_text"])
    assert set(member) == {"label", "group", "group_ordinal", "occurrence", "native"}
    assert member["label"] == "Nelson (D-NE)" and member["occurrence"] == "1" and member["group_ordinal"] == "1"
    assert member["native"]["source_path"].endswith("/td[1]/ul[1]/li[1]")
    assert 'face="Arial"' in member["native"]["html"]
    assert tables["scorecard_member_item_results"][0]["source_path"] == member["native"]["source_path"]


VOTE_MUTATIONS = [
    lambda h: h.select_one('table[width="471"] li').decompose(),
    lambda h: h.select_one('table[width="471"]').append("Unreviewed source content"),
    lambda h: h.select_one('table[width="471"]').append(h.new_tag("thead")),
    lambda h: h.select_one('table[width="471"] ul').append("New member eligibility"),
    lambda h: h.select_one('table[width="471"] li').append(h.new_tag("span", title="Excluded")),
    lambda h: setattr(h.select_one('table[width="471"] li font'), "string", "Example (D-XX-1)"),
    lambda h: setattr(h.select_one('table[width="471"] p'), "string", "YEAs — 100"),
    lambda h: setattr(h.select_one('table[width="471"] tr td font'), "string", "Other bill"),
    lambda h: h.select_one('table[width="471"]').decompose(),
    lambda h: h.select_one('a[href="../pdf/classactionvote.pdf"]').__setitem__("href", "../pdf/other.pdf"),
    lambda h: h.body.append(h.new_tag("li")),
]


@pytest.mark.parametrize("operation", VOTE_MUTATIONS)
@pytest.mark.parametrize("reread_only", [False, True])
def test_incomplete_or_unreviewed_vote_list_refuses(operation, reread_only):
    with pytest.raises(ScorecardSourceError):
        acquire(operation=operation, reread_only=reread_only)


@pytest.mark.parametrize(
    "target,operation",
    [
        (
            "issue",
            lambda h: h.select_one('a[href="20050215_nfl_1.html"]').__setitem__("href", "different-article.html"),
        ),
        ("issue", lambda h: setattr(h.select_one("font"), "string", "February 15, 2013")),
        ("article", lambda h: setattr(h.select_one("h3"), "string", "Different article")),
        ("article", lambda h: h.select_one("td p").decompose()),
        (
            "article",
            lambda h: setattr(
                h.select_one("td p font"),
                "string",
                "Class Action Fairness Act (S.5) passed the Senate on February 10 by a vote of 1 to 2. NAIFA has long supported this effort.",
            ),
        ),
        (
            "article",
            lambda h: h.select_one('a[href="http://www.naifa.org/frontline/classactionvote.html"]').__setitem__(
                "href", "https://other.example/votes"
            ),
        ),
        ("votes", lambda h: h.select_one('img[alt="NAIFA"]').__setitem__("alt", "Other publisher")),
        ("votes", lambda h: setattr(h.footer, "string", "Other publisher source attribution")),
    ],
)
def test_linked_issue_article_and_publisher_identity_are_required(target, operation):
    with pytest.raises(ScorecardSourceError):
        acquire(target=target, operation=operation)


@pytest.mark.parametrize("target,selector", [("issue", "footer"), ("article", "td p"), ("votes", "footer")])
def test_stable_authored_context_survives_and_reread_drift_refuses(target, selector):
    def append(html):
        html.select_one(selector).append(" Additional source explanation")

    tables, _ = acquire(target=target, operation=append)
    assert any("Additional source explanation" in row["methodology_text"] for row in tables["scorecard_methodologies"])
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(target=target, operation=append, reread_only=True)


def test_nonvisible_comments_do_not_change_source_fields():
    tables, _ = acquire(
        operation=lambda h: h.select_one('table[width="471"] li').insert(0, Comment("Nonvisible")), reread_only=True
    )
    assert len(tables["scorecard_members"]) == 4


def test_literal_charset_metadata_survives_in_every_source_context():
    tables, _ = acquire(charset="iso-8859-1")
    contexts = [
        json.loads(row["methodology_text"])
        for row in tables["scorecard_methodologies"]
        if row["methodology_id"].endswith("-native-context")
    ]
    assert len(contexts) == 3
    assert all(
        BeautifulSoup(context["head"]["html"], "html.parser").meta["content"] == "text/html; charset=iso-8859-1"
        for context in contexts
    )


@pytest.mark.parametrize("target", ["issue", "article", "votes"])
def test_changed_reread_charset_metadata_refuses(target):
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(
            charset="iso-8859-1",
            target=target,
            reread_only=True,
            operation=lambda html: html.head.meta.__setitem__("content", "text/html; charset=windows-1252"),
        )


@pytest.mark.parametrize(
    "options",
    [
        {"status": 403},
        {"status": 404},
        {"empty": True},
        {"content_type": None},
        {"content_type": "application/json"},
        {"truncated": True},
        {"resolved": "https://web.archive.org/other"},
    ],
)
def test_refused_or_bad_capture_never_becomes_empty_success(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_scope_and_metadata_cannot_be_promoted_to_historical_or_official_fields():
    for name in ["historical_federal", "2005-whole-session", "2008-voting", "1970-voting-report"]:
        with pytest.raises(ScorecardSourceError, match="historical Voting Report"):
            reader.edition(name)
    for selected in [
        replace(reader.edition(reader.EDITION_ID), congress="109"),
        replace(reader.edition(reader.EDITION_ID), year="2013"),
        replace(reader.edition(reader.EDITION_ID), publisher_id="naifa"),
    ]:
        with pytest.raises(ScorecardSourceError, match="metadata"):
            acquire(selected=selected)
    context = ScorecardContext(
        lambda url: pytest.fail("Named catalog must not fetch unselected history"), lambda response, **kwargs: {}
    )
    assert reader.list_scorecards(context) == (reader.edition(reader.EDITION_ID),)
