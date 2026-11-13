"""Real retained White House pages, changed shapes, explicit empty and continuation refusal."""

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.white_house import (
    INDEX_URL,
    WhiteHouseAcquirer,
    WhiteHouseError,
    parse_action,
    parse_index,
    select_window,
    validate_url,
)
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures" / "white_house"
SOURCES = json.loads((FIXTURES / "provenance.json").read_text())["sources"]


def test_originals_match_provenance_and_november_window():
    for source in SOURCES:
        body = (FIXTURES / source["fixture"]).read_bytes()
        assert len(body) == source["bytes"]
        assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
    pages = tuple(parse_index((FIXTURES / s["fixture"]).read_bytes(), url=s["url"]) for s in SOURCES[:2])
    assert pages[0].next_url == SOURCES[1]["url"]
    assert pages[1].next_url == INDEX_URL + "page/3/"
    selected = select_window(pages, start="2026-11-01", end="2026-11-13")
    assert [entry.source_url for entry in selected] == [s["url"] for s in SOURCES[2:]]
    assert selected[0].native_post_id == "54610"
    for source, entry in zip(SOURCES[2:], selected, strict=True):
        action = parse_action((FIXTURES / source["fixture"]).read_bytes(), url=source["url"])
        assert action.title == entry.title
        assert action.document_type == "Nominations & Appointments"
        assert action.display_time == entry.published_time
        assert action.modified_time != action.published_time
        assert "Subscribe" not in action.body_text
    first = parse_action((FIXTURES / "november-12.html").read_bytes(), url=SOURCES[2]["url"])
    assert "Nathan Anonick" in first.body_text
    # The publisher repeats this heading; preserve it, rather than silently deduplicating source text.
    assert first.body_text.count("NOMINATIONS SENT TO THE SENATE:") == 2


@pytest.mark.parametrize(
    ("fragment", "expected"),
    [
        (
            '<p>anti<a href="/">discrimination</a> law; <em>literal</em>, punctuation.</p>',
            "antidiscrimination law; literal, punctuation.",
        ),
        ("<p><a>inter</a><a>state</a> commerce.</p>", "interstate commerce."),
        ("<p>Use <em>literal</em>, then <strong>continue</strong>.</p>", "Use literal, then continue."),
        (
            "<p>First paragraph.</p><p>Second paragraph.<br>Next line.</p>",
            "First paragraph.\nSecond paragraph.\nNext line.",
        ),
    ],
)
def test_article_body_keeps_inline_words_punctuation_and_block_breaks(fragment, expected):
    """Planted control inside a retained original; this is not new publisher evidence."""
    body = (FIXTURES / "november-12.html").read_bytes()
    original = parse_action(body, url=SOURCES[2]["url"])
    # Insert at the known end of this original's qualified article content.
    assert body.count(b"</div></main>") == 1
    changed = body.replace(b"</div></main>", fragment.encode() + b"</div></main>")
    result = parse_action(changed, url=SOURCES[2]["url"])
    assert expected in result.body_text
    assert result.body_text.endswith("\n" + expected)
    assert result.source_url == original.source_url
    assert result.published_time == original.published_time
    assert result.modified_time == original.modified_time


def test_unvisited_continuation_and_reordered_pages_refuse():
    page = parse_index((FIXTURES / "index-1.html").read_bytes())
    with pytest.raises(WhiteHouseError, match="requires the next"):
        select_window((page,), start="2026-01-01", end="2026-11-13")
    with pytest.raises(WhiteHouseError, match="first index"):
        select_window((), start="2026-11-01", end="2026-11-13")


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.replace(b'property="article:published_time"', b'property="changed"'),
        lambda b: b.replace(b"wp-block-post-content ", b"changed-content "),
        lambda b: b.replace(SOURCES[2]["url"].encode(), b"https://example.test/"),
    ],
)
def test_changed_article_shape_refuses(change):
    with pytest.raises(WhiteHouseError):
        parse_action(change((FIXTURES / "november-12.html").read_bytes()), url=SOURCES[2]["url"])


@pytest.mark.parametrize("replacement,expected", [(b"", ""), (None, None)])
def test_missing_and_empty_modification_time_stay_distinct(replacement, expected):
    import re

    body = (FIXTURES / "november-12.html").read_bytes()
    if replacement is None:
        body = re.sub(rb'<meta property="article:modified_time"[^>]+>', b"", body)
    else:
        body = re.sub(rb'(<meta property="article:modified_time" content=")[^"]*', rb"\g<1>", body)
    assert parse_action(body, url=SOURCES[2]["url"]).modified_time == expected


def test_missing_listing_is_not_valid_empty_and_next_links_must_agree():
    empty = f'<link rel="canonical" href="{INDEX_URL}"><main><div class="wp-block-query-no-results">No posts</div></main>'.encode()
    assert parse_index(empty).outcome == "observed-empty"
    with pytest.raises(WhiteHouseError, match="not an empty"):
        parse_index(empty.replace(b"wp-block-query-no-results", b"broken"))
    body = (FIXTURES / "index-1.html").read_bytes()
    with pytest.raises(WhiteHouseError, match="disagree"):
        parse_index(body.replace((INDEX_URL + "page/2/").encode(), (INDEX_URL + "page/3/").encode(), 1))


@pytest.mark.parametrize(
    "url",
    ["https://example.test/a/", INDEX_URL + "?page=2", "http://www.whitehouse.gov/presidential-actions/2026/11/x/"],
)
def test_wrong_host_scheme_and_query_refuse(url):
    with pytest.raises(WhiteHouseError):
        validate_url(url)


@pytest.mark.parametrize("status", [403, 404, 502])
def test_transport_failures_are_not_empty_observations(status):
    transport = httpx.MockTransport(lambda request: httpx.Response(status, stream=httpx.ByteStream(b"not an action")))
    with (
        WhiteHouseAcquirer(transport=transport, max_requests=1) as reader,
        pytest.raises((WhiteHouseError, CredentialRefusedError, httpx.HTTPStatusError)),
    ):
        reader.acquire(SOURCES[2]["url"])
