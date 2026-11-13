"""CourtListener opinion bodies as Markdown, read back by an independent parser (marko, GFM + footnotes).

The fixtures are whole opinions cut from the head of the retained 2026-06-30 export; their README names each one's
record, source column and the construct it carries. Expected constructs come from the source HTML, not from this
converter's output.
"""

from __future__ import annotations

import collections
import hashlib
import html
import json
import re
import runpy
import subprocess
import sys
from pathlib import Path

import lxml.html
import marko
import pytest
from markdown_it import MarkdownIt

from spicy_docs.sources.courtlistener import opinion_markdown as om

FIXTURES = Path(__file__).parent / "fixtures" / "courtlistener_opinions"
ROWS = {path.stem: json.loads(path.read_text()) for path in sorted(FIXTURES.glob("*.json"))}
_MARKO = marko.Markdown(extensions=["footnote", "gfm"])
_UTF8 = lxml.html.HTMLParser(encoding="utf-8")


def _walk(el):
    yield el
    children = getattr(el, "children", None)
    if isinstance(children, list):
        for child in children:
            yield from _walk(child)


def _plain(el, hard: str = " ") -> str:
    """Text as a reader sees it: entities decoded, a hard line break as ``hard``, a soft one as a space."""
    name = type(el).__name__
    if name == "LineBreak":
        return " " if el.soft else hard
    if name == "InlineHTML" and el.children in {"<em>", "</em>", "<strong>", "</strong>"}:
        return ""
    children = getattr(el, "children", "")
    if isinstance(children, str):
        return html.unescape(children)
    return "" if name == "FootnoteRef" else "".join(_plain(child, hard) for child in children)


def _read_back(md: str) -> tuple[set[str], list[tuple[str, str]]]:
    """The element kinds marko finds, and its ``opinion:``/``cite:`` links as (destination, text) in order."""
    kinds, links = set(), []
    for el in _walk(_MARKO.parse(md)):
        kinds.add(type(el).__name__)
        if type(el).__name__ == "InlineHTML" and el.children in {"<em>", "<strong>"}:
            kinds.add("Emphasis" if el.children == "<em>" else "StrongEmphasis")
        if type(el).__name__ == "Link" and el.dest.startswith(
            ("opinion:", "cite:", "https://www.courtlistener.com/?type=o&q=")
        ):
            links.append((el.dest, " ".join(_plain(el).split())))
    return kinds, links


def _source_cites(doc: str) -> collections.Counter:
    """The source's outermost citation spans with text, as (``opinion:``/``cite:`` scheme and id, text)."""
    cites: collections.Counter = collections.Counter()
    for el in lxml.html.document_fromstring(doc.encode(), parser=_UTF8).iter("span"):
        is_cite = re.match(r"citation\b", el.get("class") or "")
        text = " ".join(el.text_content().split())
        if (
            is_cite
            and text
            and not any(re.match(r"citation\b", a.get("class") or "") for a in el.iterancestors("span"))
        ):
            data_id = el.get("data-id") or ""
            cites[(f"opinion:{data_id}" if data_id.isdigit() else "cite:", text)] += 1
    return cites


def _source_kinds(doc: str) -> set[str]:
    """The marko element kinds the source HTML calls for, by tag."""
    root = lxml.html.document_fromstring(doc.encode())
    tags = {el.tag for el in root.iter() if isinstance(el.tag, str) and el.text_content().strip()}
    wanted = {
        "Heading": {"h1", "h2", "h3", "h4", "h5", "h6"} & tags,
        "Quote": {"blockquote"} & tags,
        "Table": {"table"} & tags,
        "Emphasis": {"em", "i"} & tags,
        "StrongEmphasis": {"strong", "b"} & tags,
        "FootnoteDef": {"footnote", "footnotemark"} & tags or ({"a"} & tags and 'href="#fn' in doc),
    }
    return {kind for kind, present in wanted.items() if present}


@pytest.mark.parametrize("name", sorted(ROWS))
def test_every_source_construct_survives_a_marko_read_back(name: str) -> None:
    row = ROWS[name]
    text = om.select_source(row)
    kinds, links = _read_back(text.markdown)
    if text.text_source in ("html_with_citations", "html"):
        assert _source_kinds(row[text.text_source]) <= kinds
        # every citation occurrence, its text exactly as the source span's, not only each distinct cited id
        read_back = collections.Counter(
            (dest if dest.startswith("opinion:") else "cite:", cite) for dest, cite in links
        )
        assert read_back == _source_cites(row[text.text_source])
    assert [cite for _, cite in links] == [cite for _, cite, _ in text.cites]
    for (dest, _), (_, _, target) in zip(links, text.cites, strict=True):
        assert (
            dest == f"opinion:{target}"
            if target is not None
            else dest.startswith(("cite:", "https://www.courtlistener.com/?type=o&q="))
        )
    assert [text.markdown[offset - 1] for offset, _, _ in text.cites] == ["["] * len(text.cites)


def test_the_fixtures_cover_each_construct_and_source() -> None:
    """A fixture swap that drops a construct fails here rather than shrinking the test above."""
    seen: set[str] = set()
    sources = set()
    for row in ROWS.values():
        text = om.select_source(row)
        sources.add(text.text_source)
        seen |= _read_back(text.markdown)[0]
    assert sources == {"html_with_citations", "html", "plain_text", "none"}
    kinds = {"Heading", "Quote", "Table", "Emphasis", "StrongEmphasis", "FootnoteDef", "FootnoteRef", "Link"}
    assert kinds | {"LineBreak"} <= seen


def test_citation_spans_become_opinion_links_and_unresolved_ones_cite_links() -> None:
    md, cites = om.to_markdown(
        '<p>See <span class="citation" data-id="123"><a href="/opinion/123/x/">1 U.S. 1</a></span> and '
        '<span class="citation no-link"><a href="/c/U.S./2/3/">2 U.S. 3</a></span>.</p>'
    )
    assert md == "See [1 U.S. 1](opinion:123) and [2 U.S. 3](cite:U.S./2/3).\n"
    assert cites == ((5, "1 U.S. 1", 123), (33, "2 U.S. 3", None))


def test_unresolved_citation_without_a_lookup_path_keeps_a_searchable_destination() -> None:
    doc = '<p><span class="citation no-link">123 U.S. 45</span> and <span class="citation">123 U.S. 45</span></p>'
    md, cites = om.to_markdown(doc)
    _, links = _read_back(md)
    assert links == [("https://www.courtlistener.com/?type=o&q=123%20U.S.%2045", "123 U.S. 45")] * 2
    assert len(cites) == 2 and [target for _, _, target in cites] == [None, None]
    assert "(cite:)" not in md


def test_every_source_backtick_is_an_entity_and_line_markers_are_escaped() -> None:
    row = ROWS["backtick-6509750"]
    source = lxml.html.document_fromstring(row["html_with_citations"].encode(), parser=_UTF8).text_content()
    md = om.select_source(row).markdown
    assert "`" not in md
    assert md.count("&#96;") == source.count("`") > 0
    md, _ = om.to_markdown("<p>1. not a list</p><p># not a heading</p><p>- not an item</p>")
    assert md == "1\\. not a list\n\n\\# not a heading\n\n\\- not an item\n"
    assert _read_back(md)[0] >= {"Paragraph"} and not _read_back(md)[0] & {"List", "Heading"}


def test_the_rendering_is_chosen_in_order_and_no_text_is_none() -> None:
    both = {"html_with_citations": "<p>a</p>", "html": "<p>b</p>", "plain_text": "c"}
    assert om.select_source(both) == om.OpinionText("a\n", "html_with_citations", ())
    assert om.select_source({**both, "html_with_citations": " \n"}).text_source == "html"
    assert om.select_source({"html": None, "plain_text": "x *y* <z>\n\n2. w"}) == om.OpinionText(
        "x \\*y\\* \\<z>\n\n2\\. w\n", "plain_text", ()
    )
    assert om.select_source(ROWS["no_text-11209756"]) == om.OpinionText("", om.NO_TEXT, ())


def test_an_unconvertible_rendering_refuses_rather_than_returning_empty_text() -> None:
    with pytest.raises(om.OpinionMarkdownError, match="unparseable"):
        om.to_markdown("<!-- only a comment -->")
    deep = "<div>" * 5000 + "x" + "</div>" * 5000
    with pytest.raises(om.OpinionMarkdownError, match="nests deeper"):
        om.to_markdown(deep)


def _layout(text: str) -> list[tuple[int, str]]:
    """Each non-blank line as (indentation width, text), page controls dropped."""
    lines = text.replace("\x0c", "").split("\n")
    return [(len(line) - len(line.lstrip(" \t")), line.strip()) for line in lines if line.strip()]


def test_preformatted_text_keeps_its_lines_and_indentation() -> None:
    """A ``<pre>`` body (a fifth of the export) reads back line for line, indentation included; page feeds go."""
    md, _ = om.to_markdown("<pre>  IN THE COURT\n\x0c    of appeals\n1. first\n\n    next</pre>")
    assert md == "&#32; IN THE COURT\\\n&#32;   of appeals\\\n1\\. first\n\nnext\n".replace("\nnext", "\n&#32;   next")
    row = ROWS["pre_layout-4110679"]
    source = lxml.html.document_fromstring(row["html_with_citations"].encode(), parser=_UTF8).text_content()
    paragraphs = [el for el in _walk(_MARKO.parse(om.select_source(row).markdown)) if type(el).__name__ == "Paragraph"]
    assert _layout("\n".join(_plain(p, "\n") for p in paragraphs)) == _layout(source)
    assert _layout(om.plain_text_markdown("  a\n\n   b *c*\n").replace("&#32;", " ").replace("\\*", "*")) == [
        (2, "a"),
        (3, "b *c*"),
    ]


def test_emphasis_delimiters_cannot_encode_uses_exact_inline_html() -> None:
    """GFM inline HTML retains exact spans even inside a citation, with no visible formatting characters added."""
    md, cites = om.to_markdown(
        '<p>See <span class="citation" data-id="1">373 <em>A.</em>2d 1280</span>; <em>Colton,</em>'
        '<span class="citation" data-id="2">1 U.S. 1</span>; at <b>*</b>2; <i>State v.</i><i>Smith</i>.</p>'
    )
    assert md == (
        "See [373 <em>A.</em>2d 1280](opinion:1); *Colton,*[1 U.S. 1](opinion:2); "
        "at <strong>\\*</strong>2; *State v.Smith*.\n"
    )
    assert _read_back(md)[1] == [("opinion:1", "373 A.2d 1280"), ("opinion:2", "1 U.S. 1")]
    assert [cite for _, cite, _ in cites] == ["373 A.2d 1280", "1 U.S. 1"]


@pytest.mark.parametrize(
    "source,tag,emphasized,visible",
    [
        ("<p><i>“</i>word</p>", "em", "“", "“word"),
        ("<p><em>A.</em>2d</p>", "em", "A.", "A.2d"),
        ("<p>at <b>*</b>2</p>", "strong", "*", "at *2"),
    ],
)
def test_gfm_readers_preserve_flanking_emphasis_without_widening_or_added_text(source, tag, emphasized, visible):
    md, _ = om.to_markdown(source)
    for rendered in (_MARKO.convert(md), MarkdownIt("commonmark").render(md)):
        root = lxml.html.document_fromstring(rendered)
        assert [el.text_content() for el in root.iter(tag)] == [emphasized]
        assert root.text_content().strip() == visible


def test_retained_september_quote_has_its_original_exact_span():
    row = ROWS["punctuation_emphasis-7090690"]
    assert hashlib.sha256(row["html_with_citations"].encode()).hexdigest() == (
        "e836dcc2232fbc6ed12c1239750bee2e92287850fe2d3af611d35b42629c10f6"
    )
    assert "<em>“</em>as plaintiffs then" in row["html_with_citations"]
    md = om.select_source(row).markdown
    assert "<em>“</em>as plaintiffs then" in md
    for rendered in (_MARKO.convert(md), MarkdownIt("commonmark").render(md)):
        root = lxml.html.document_fromstring(rendered)
        assert (
            len(root.xpath('//em[text()="“" and starts-with(following-sibling::text()[1], "as plaintiffs then")]')) == 1
        )


def test_fidelity_counter_measures_inline_html_emphasis_as_rendered():
    checker = runpy.run_path(str(Path(__file__).parents[1] / "scripts/measure_opinion_markdown.py"))
    row = ROWS["punctuation_emphasis-7090690"]
    source, _, unreferenced = checker["html_counts"](row["html_with_citations"])
    converted, _ = checker["md_counts"](om.select_source(row).markdown, unreferenced)
    assert converted["italic_runs"] == source["italic_runs"]
    assert converted["italic_chars"] == source["italic_chars"]
    assert checker["md_counts"]("", [])[0]["italic_runs"] == 0


def _digests() -> list[str]:
    return [hashlib.sha256(om.select_source(row).markdown.encode()).hexdigest() for row in ROWS.values()]


def test_conversion_is_byte_identical_in_process_and_in_a_fresh_process() -> None:
    first, second = _digests(), _digests()
    script = (
        "import json, hashlib, sys; from pathlib import Path\n"
        "from spicy_docs.sources.courtlistener.opinion_markdown import select_source\n"
        "rows = [json.loads(p.read_text()) for p in sorted(Path(sys.argv[1]).glob('*.json'))]\n"
        "print(json.dumps([hashlib.sha256(select_source(r).markdown.encode()).hexdigest() for r in rows]))\n"
    )
    spawned = subprocess.run(
        [sys.executable, "-c", script, str(FIXTURES)],
        check=True,
        capture_output=True,
        text=True,
        env={"PYTHONHASHSEED": "12345", "PYTHONPATH": str(Path(om.__file__).parents[3])},
    )
    assert first == second == json.loads(spawned.stdout)


def test_the_version_is_pinned_to_the_code_it_names() -> None:
    """A change to the converter fails here. If what an opinion converts to can change, move
    ``OPINION_MARKDOWN_VERSION``; if it cannot, re-pin the digest. Either way the commit says which."""
    identity = om.converter_identity()
    assert (identity["converter_version"], identity["code_digest"]) == ("003", PINNED_DIGEST)
    assert identity["lxml_version"].startswith("6.")


# Version 003 preserves flanking-limited emphasis as GFM inline HTML.
# Retained 001/002 bodies keep their own identity and are not relabeled by this change.
PINNED_DIGEST = "sha256:943a097a220ae782f689bd03333a4f64cf0e5edb33fed5cff6faa5f4f0378b65"
