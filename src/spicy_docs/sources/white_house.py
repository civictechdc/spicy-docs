"""Bounded White House action HTML reading; source versions are not legal identities.

The index selectors follow brian14708/wh-briefings at
991ad8598a0eec7235e34cb6cf112c1e93e2e782 (CC0-1.0). No scheduler or Pandoc
dependency is adopted. Exact input bytes remain the evidence for derived text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.transport.source_acquirer import SourceAcquirer, check_final_url

INDEX_URL = "https://www.whitehouse.gov/presidential-actions/nominations-appointments/"
MAX_HTML_BYTES = 2 * 1024**2
PARSER_VERSION = "white-house-html-v2"
BODY_SELECTOR = "main .entry-content.wp-block-post-content (excluding .wp-block-whitehouse-topper)"
_ARTICLE = re.compile(r"/presidential-actions/[0-9]{4}/[0-9]{2}/[a-z0-9-]+/")


class WhiteHouseError(ValueError):
    """The requested page cannot be interpreted without guessing its meaning."""


def validate_url(url: str, *, index: bool = False) -> str:
    """Only explicit publisher article URLs or this reader's category index."""
    if not isinstance(url, str):
        raise WhiteHouseError("White House URL must be text")
    parsed = urlsplit(url)
    valid = (
        parsed.scheme == "https" and parsed.netloc == "www.whitehouse.gov" and not parsed.query and not parsed.fragment
    )
    path_ok = (
        url == INDEX_URL or re.fullmatch(re.escape(INDEX_URL) + r"page/(?:[2-9]|[1-9][0-9]+)/", url)
        if index
        else _ARTICLE.fullmatch(parsed.path)
    )
    if not valid or not path_ok:
        raise WhiteHouseError("URL is outside the selected White House route")
    return url


def _soup(body: bytes, url: str):
    from bs4 import BeautifulSoup

    if not isinstance(body, bytes) or not body or len(body) > MAX_HTML_BYTES:
        raise WhiteHouseError("White House HTML must be nonempty bounded bytes")
    try:
        soup = BeautifulSoup(body.decode("utf-8"), "html.parser")
    except UnicodeError as error:
        raise WhiteHouseError("White House HTML is not UTF-8") from error
    canonical = soup.select('link[rel="canonical"]')
    if len(canonical) != 1 or canonical[0].get("href") != url or len(soup.select("main")) != 1:
        raise WhiteHouseError("White House page identity or main content changed")
    return soup


def _one(parent, selector: str):
    selected = parent.select(selector)
    if len(selected) != 1:
        raise WhiteHouseError(f"Expected one White House {selector}")
    return selected[0]


def _time(value: str) -> datetime:
    try:
        instant = datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise WhiteHouseError("White House timestamp changed shape") from error
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise WhiteHouseError("White House timestamp needs its source offset")
    return instant


@dataclass(frozen=True)
class IndexEntry:
    source_url: str
    title: str
    published_time: str
    categories: tuple[str, ...]
    native_post_id: str


@dataclass(frozen=True)
class ActionIndex:
    source_url: str
    entries: tuple[IndexEntry, ...]
    next_url: str | None
    outcome: str


def parse_index(body: bytes, *, url: str = INDEX_URL) -> ActionIndex:
    """Read one captured page, retaining its explicit continuation or empty observation."""
    validate_url(url, index=True)
    soup = _soup(body, url)
    main = soup.select_one("main")
    rows = main.select("li.wp-block-post")
    if not rows and not main.select(".wp-block-query-no-results"):
        raise WhiteHouseError("Missing White House listing is not an empty result")
    entries = []
    for row in rows:
        link = _one(row, "h2 a")
        title = link.get_text(" ", strip=True)
        stamp = _one(row, "time[datetime]")["datetime"]
        _time(stamp)
        categories = tuple(a.get_text(" ", strip=True) for a in row.select('a[rel="tag"]'))
        post_ids = [c.removeprefix("post-") for c in row.get("class", []) if re.fullmatch(r"post-[0-9]+", c)]
        if not title or not categories or len(post_ids) != 1:
            raise WhiteHouseError("White House listing title, categories or native post identity changed")
        entries.append(IndexEntry(validate_url(link.get("href")), title, stamp, categories, post_ids[0]))
    if len({e.source_url for e in entries}) != len(entries):
        raise WhiteHouseError("White House index repeats an article URL")
    head = soup.select('link[rel="next"]')
    visible = main.select("a.wp-block-query-pagination-next")
    if len(head) > 1 or len(visible) > 1:
        raise WhiteHouseError("Ambiguous White House continuation")
    nexts = {n.get("href") for n in head + visible}
    if len(nexts) > 1:
        raise WhiteHouseError("White House continuation links disagree")
    next_url = next(iter(nexts)) if nexts else None
    if next_url:
        validate_url(next_url, index=True)
        page = 1 if url == INDEX_URL else int(url.rstrip("/").rsplit("/", 1)[1])
        if next_url != f"{INDEX_URL}page/{page + 1}/":
            raise WhiteHouseError("White House continuation did not advance one page")
    return ActionIndex(url, tuple(entries), next_url, "observed-records" if entries else "observed-empty")


def select_window(pages: tuple[ActionIndex, ...], *, start: str, end: str) -> tuple[IndexEntry, ...]:
    """Select dates from connected observed pages, refusing an unvisited continuation.

    This reports only a captured window, never historical completeness. A page
    below the lower bound ends a descending walk; otherwise the next page must
    be present. Article publication dates use the publisher's own offset.
    """
    from datetime import date

    lower, upper = date.fromisoformat(start), date.fromisoformat(end)
    if lower > upper or not pages or pages[0].source_url != INDEX_URL:
        raise WhiteHouseError("Invalid White House window or first index page")
    previous = None
    seen, result = set(), []
    for index, page in enumerate(pages):
        if index and pages[index - 1].next_url != page.source_url:
            raise WhiteHouseError("White House index pages are disconnected")
        for entry in page.entries:
            instant = _time(entry.published_time)
            if previous is not None and instant > previous:
                raise WhiteHouseError("White House index order changed; window cannot stop safely")
            previous = instant
            if entry.source_url in seen:
                raise WhiteHouseError("White House pagination repeats an article")
            seen.add(entry.source_url)
            if lower <= instant.date() <= upper:
                result.append(entry)
    if pages[-1].next_url and (previous is None or previous.date() >= lower):
        raise WhiteHouseError("White House window requires the next captured page")
    return tuple(result)


@dataclass(frozen=True)
class WhiteHouseAction:
    source_url: str
    title: str
    document_type: str
    published_time: str
    display_time: str
    modified_time: str | None
    body_text: str
    body_html: str


def parse_action(body: bytes, *, url: str) -> WhiteHouseAction:
    """Keep literal dates and source type; refuse a changed article shape, never guess from title."""
    validate_url(url)
    soup = _soup(body, url)
    content = _one(soup, "main .entry-content.wp-block-post-content")
    topper = _one(content, ".wp-block-whitehouse-topper")
    title = _one(topper, "h1").get_text(" ", strip=True)
    kind = _one(topper, ".wp-block-whitehouse-byline-subcategory a").get_text(" ", strip=True)
    display = _one(topper, "time[datetime]")["datetime"]
    published = _one(soup, 'meta[property="article:published_time"]').get("content")
    if _time(display) != _time(published):
        raise WhiteHouseError("White House display and publication instants disagree")
    mods = soup.select('meta[property="article:modified_time"]')
    if len(mods) > 1 or (mods and not mods[0].has_attr("content")):
        raise WhiteHouseError("Ambiguous White House modification time")
    modified = mods[0]["content"] if mods else None
    if modified:
        _time(modified)
    topper.decompose()
    for tag in content.select("script, style"):
        tag.decompose()
    # The selected fragment is derived HTML, not the exact captured original.
    # Shared normalization keeps inline word boundaries and punctuation while
    # separating paragraphs; a separator between all text nodes corrupts prose.
    body_html = str(content)
    text = rendition_text(body_html.encode("utf-8"), rendition="htm").text
    if not title or not kind or not text:
        raise WhiteHouseError("White House action has no title, source type or body text")
    return WhiteHouseAction(url, title, kind, published, display, modified, text, body_html)


class WhiteHouseAcquirer(SourceAcquirer):
    """Explicit bounded pages only; callers own the selection and retained captures."""

    def __init__(self, *, transport=None, max_requests: int = 4):
        from spicy_docs.transport.source_acquirer import check_request_count

        check_request_count(max_requests)
        super().__init__(
            max_requests=max_requests,
            timeout_seconds=30,
            min_request_interval_seconds=0.5,
            user_agent="spicy-docs-white-house/1.0",
            label="White House actions",
            error_type=WhiteHouseError,
            context_key="white_house_acquisition",
            keyless=True,
            transport=transport,
        )

    def acquire(self, url: str, *, index: bool = False):
        validate_url(url, index=index)

        def parse(capture, _limit):
            check_final_url(
                capture.resolved_url, url, error_type=WhiteHouseError, message="White House response changed URL"
            )
            return (parse_index if index else parse_action)(capture.body, url=url)

        return self.capture_validated(
            url,
            media_types=("text/html",),
            parse=parse,
            max_bytes=MAX_HTML_BYTES,
            unavailable=lambda c: WhiteHouseError(f"White House page unavailable: HTTP {c.status_code}"),
            context={"url": url, "operation": "index" if index else "article"},
            reset_budget=False,
            max_attempts=1,
        )
