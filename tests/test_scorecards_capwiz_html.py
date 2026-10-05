"""Publisher-configured syntax never broadens the existing Capwiz defaults."""

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import capwiz_html
from spicy_docs.sources.scorecards.common import ScorecardSourceError


@pytest.mark.parametrize(
    "metadata,attribute,value",
    [
        (
            '<meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1">',
            "content",
            "text/html; charset=iso-8859-1",
        ),
        ('<meta charset="windows-1252">', "charset", "windows-1252"),
    ],
)
def test_native_retains_literal_descendant_charset_metadata(metadata, attribute, value):
    head = BeautifulSoup("<head>" + metadata + "</head>", "html.parser").head
    retained = capwiz_html.native(head, "//head")
    assert retained["source_path"] == "//head" and retained["attributes"] == {}
    assert BeautifulSoup(retained["html"], "html.parser").meta[attribute] == value


def original(*, session="1", paragraph=False, context=False, prefix=""):
    href = prefix + "vote.xc?votenum=212&chamber=S&congress=109" + session + "&voteid=9150316&state=US"
    other = '<a href="http://www.now.org/congress/http://www.now.org/congress/vote.xc/?votenum=340&chamber=H&congress=1092&voteid=9148291&state=US">series of weakening amendments failed</a>'
    description = (other if context else "") + '<a alt="More" href="' + href + '">More</a>'
    if paragraph:
        description = "<p>" + description + "</p>"
    return BeautifulSoup(
        '<dl id="keyvotes"><a name="descriptions"> </a>'
        "<dt>1. Extension of Voting Rights Act (07/20/2006, Roll Call No. 212)</dt>"
        '<dd id="sc1">' + description + "</dd></dl>",
        "html.parser",
    ).dl


def test_configured_combined_sessions_keep_primary_and_context_links_distinct():
    result = capwiz_html.items(
        original(session="2", paragraph=True, context=True, prefix="http://www.now.org/congress/"),
        "senate",
        "109",
        1,
        1,
        publisher="NOW",
        sessions=("1", "2"),
        leading_description_anchor=True,
        detail_in_paragraph=True,
        contextual_links=True,
        route_prefix="http://www.now.org/congress/",
    )[0]
    assert result["session"] == "2"
    assert result["roll"] == "212"
    assert [link["role"] for link in result["links"]] == ["contextual-reference", "scored-item-detail"]
    assert result["links"][0]["attributes"]["href"].count("http://www.now.org/congress/") == 2
    assert result["references"][0]["citation_text"] == result["href"]
    assert result["references"][1]["roll_number_text"] == "212"
    assert result["references"][1]["session_text"] == "2"


def test_configured_first_session_is_not_forced_to_second():
    result = capwiz_html.items(
        original(),
        "senate",
        "109",
        1,
        1,
        publisher="NOW",
        sessions=("1", "2"),
        leading_description_anchor=True,
    )[0]
    assert result["session"] == "1"
    assert result["references"][1]["session_text"] == "1"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.select_one("dd a[alt=More]").__setitem__(
            "href", "vote.xc?votenum=999&chamber=S&congress=1092&voteid=9150316&state=US"
        ),
        lambda d: d.select_one("dd a[alt=More]").__setitem__(
            "href", "https://other.example/vote.xc?votenum=212&chamber=S&congress=1092&voteid=9150316&state=US"
        ),
        lambda d: d.select_one("dd a[alt=More]").__setitem__(
            "href", "vote.xc?votenum=212&chamber=S&congress=1093&voteid=9150316&state=US"
        ),
        lambda d: d.select_one("dd a[alt=More]").__setitem__(
            "href", "vote.xc?votenum=212&chamber=S&congress=1092&voteid=9150316&state=US&state=US"
        ),
    ],
)
def test_configured_primary_route_still_refuses_conflicts(change):
    dl = original(session="2")
    change(dl)
    with pytest.raises(ScorecardSourceError):
        capwiz_html.items(
            dl, "senate", "109", 1, 1, publisher="NOW", sessions=("1", "2"), leading_description_anchor=True
        )


def test_default_syntax_refuses_now_additions_and_first_session():
    for dl in [original(), original(session="2", paragraph=True, context=True)]:
        with pytest.raises(ScorecardSourceError):
            capwiz_html.items(dl, "senate", "109", 1, 1, publisher="DAV")
