"""Measure the opinion Markdown converter on a seeded sample of a retained CourtListener opinions export.

Not part of the gate: it reads the export's first ``--head`` records (about a minute and 4 GB of RSS for 100,000)
and writes one JSON of evidence. The sample is stratified by the rendering each record's text was made from (the
first filled of ``ORIGINS``, the publisher's own order): an equal seeded share per origin, every record whose text
falls back to ``html`` or ``plain_text`` or has none, up to ``--sample`` in all.

Every count is read back independently of the converter: element survival compares lxml's count of the source's
structural elements with marko's (GFM + footnote) count of the Markdown. Citations are compared per opinion as a
multiset of (cited id, citation text) occurrences, marko's links against lxml's outermost citation spans, and every
opinion where they differ is listed; distinct (citing, cited) pairs are reported too, but a pair set cannot see an
occurrence lost beside another of the same pair. markdown-it's CommonMark preset is reported beside marko as the
dialect warning and is not a pass criterion. Preformatted renderings (a ``<pre>`` body, or ``plain_text``) are counted
by lines and leading whitespace, source text against marko's paragraphs split at hard breaks. Determinism converts each
record twice here and once in spawned processes, and compares SHA-256 digests.

    uv run --frozen python scripts/measure_opinion_markdown.py --export <opinions-*.csv.bz2> --out <result.json>
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import html
import itertools
import json
import random
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import lxml.html
import marko
from markdown_it import MarkdownIt

from spicy_docs.sources.courtlistener import opinion_markdown as om
from spicy_docs.sources.courtlistener.local import CourtListenerLocalDump

SEED = 20261030
#: The publisher's renderings in the order CourtListener fills ``html_with_citations`` from them.
ORIGINS = ("xml_harvard", "html_anon_2020", "html_columbia", "html_lawbox", "html", "plain_text")
#: Line-start controls the converter drops from indentation (a form feed marks a page).
_PAGE_CONTROLS = dict.fromkeys(map(ord, "\x0b\x0c\x1c\x1d\x1e\x1f\x85\u2028\u2029"))
_PARSER = lxml.html.HTMLParser(encoding="utf-8", remove_comments=True, remove_pis=True, huge_tree=True)
_WS = re.compile(r"\s+")
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6", "h"}
_CITE = re.compile(r"citation\b")
KEYS = (
    "headings",
    "paragraphs",
    "blockquotes",
    "tables",
    "italic_runs",
    "italic_chars",
    "footnote_markers",
    "footnote_bodies",
    "citation_anchors",
    "images",
)


def _italic(el) -> bool:
    return el.tag in ("em", "i") or (el.tag == "emphasis" and el.get("typestyle") in ("it", "iu"))


def _footnote_body(el) -> bool:
    """A footnote body by the source's own markup: Harvard/Lawbox tags, a ``footnote`` div, or an ``fn_`` div inside
    a ``footnotes`` container; independent of how the converter resolves markers to bodies."""
    if el.tag in ("footnote", "footnote_body") or (el.tag == "div" and "footnote" in (el.get("class") or "").split()):
        return True
    return (
        el.tag == "div"
        and (el.get("id") or "").startswith("fn_")
        and any("footnotes" in (a.get("class") or "").split() for a in el.iterancestors())
    )


def html_counts(doc: str) -> tuple[collections.Counter, list[tuple[int | None, str]]]:
    """The source's structural elements by tag, and each outermost citation span with text as (data-id, text)."""
    c: collections.Counter = collections.Counter()
    anchors: list[tuple[int | None, str]] = []
    root = lxml.html.document_fromstring(doc.encode("utf-8", "replace"), parser=_PARSER)
    for el in root.iter():
        tag = el.tag
        if not isinstance(tag, str):
            continue
        has_text = bool(el.text_content().strip())
        ancestors = list(el.iterancestors())
        if tag == "img":
            c["images"] += 1
        elif not has_text:
            continue
        elif tag in _HEADINGS:
            c["headings"] += 1
        elif tag == "p" and not any(a.tag in ("td", "th") for a in ancestors):
            c["paragraphs"] += 1
        elif tag == "blockquote":
            c["blockquotes"] += 1
        elif tag == "table":
            c["tables"] += 1
        elif _italic(el) and not any(_italic(a) for a in ancestors):
            c["italic_chars"] += len(_WS.sub("", el.text_content()))
            prev = el.getprevious()
            if not (prev is not None and _italic(prev) and not (prev.tail or "")):
                c["italic_runs"] += 1
        elif tag == "span" and _CITE.match(el.get("class") or ""):
            if not any(a.tag == "span" and _CITE.match(a.get("class") or "") for a in ancestors):
                c["citation_anchors"] += 1
                data_id = el.get("data-id") or ""
                anchors.append((int(data_id) if data_id.isdigit() else None, _WS.sub(" ", el.text_content()).strip()))
        elif tag in ("footnotemark", "footnotereference"):
            c["footnote_markers"] += 1
        elif tag == "a":
            href = (el.get("href") or "").lower()
            if href.startswith("#fn") and not href.startswith("#fnr") and "ref" not in href:
                c["footnote_markers"] += 1
        if has_text and _footnote_body(el) and not any(_footnote_body(a) for a in ancestors):
            c["footnote_bodies"] += 1
    return c, anchors


_MARKO = marko.Markdown(extensions=["footnote", "gfm"])
_MDIT = MarkdownIt("commonmark")


def _walk(el, parents=()):
    yield el, parents
    kids = getattr(el, "children", None)
    if isinstance(kids, list):
        for k in kids:
            yield from _walk(k, (*parents, type(el).__name__))


def _plain(el, hard: str = " ") -> str:
    """An element's text as a reader sees it: entities decoded, a hard line break as ``hard``."""
    name = type(el).__name__
    if name == "LineBreak":
        return " " if el.soft else hard
    kids = getattr(el, "children", "")
    if isinstance(kids, str):
        return html.unescape(kids)
    return "" if name == "FootnoteRef" else "".join(_plain(k, hard) for k in kids)


def md_counts(md: str) -> tuple[collections.Counter, list[tuple[int | None, str]]]:
    """marko's count of the same elements, and its ``opinion:``/``cite:`` links as (id, text) in order."""
    c: collections.Counter = collections.Counter()
    links: list[tuple[int | None, str]] = []
    names = {"Heading": "headings", "SetextHeading": "headings", "Paragraph": "paragraphs", "Quote": "blockquotes"}
    names |= {"Table": "tables", "FootnoteRef": "footnote_markers", "FootnoteDef": "footnote_bodies"}
    for el, parents in _walk(_MARKO.parse(md)):
        name = type(el).__name__
        if name in names:
            c[names[name]] += 1
        elif name == "Emphasis" and "Emphasis" not in parents:
            c["italic_runs"] += 1
            c["italic_chars"] += len(_WS.sub("", _plain(el)))
        elif name == "Link" and el.dest.startswith(("opinion:", "cite:")):
            c["citation_anchors"] += 1
            target = int(el.dest[8:]) if el.dest.startswith("opinion:") else None
            links.append((target, _WS.sub(" ", _plain(el)).strip()))
    return c, links


def _layout(lines: list[str]) -> tuple[int, int]:
    kept = [line.rstrip() for line in lines if line.strip()]
    return len(kept), sum(len(line) - len(line.lstrip(" \t")) for line in kept)


def layout_counts(source_text: str, md: str) -> dict[str, int]:
    """Non-blank lines and leading whitespace characters of preformatted source text and of the Markdown's
    paragraphs as marko reads them (a hard break ends a line, a soft one does not)."""
    text = source_text.replace("\r\n", "\n").replace("\r", "\n").translate(_PAGE_CONTROLS)
    src_lines, src_indent = _layout(text.split("\n"))
    md_lines: list[str] = []
    for el, parents in _walk(_MARKO.parse(md)):
        if type(el).__name__ == "Paragraph" and "FootnoteDef" not in parents:
            md_lines += _plain(el, "\n").split("\n")
    lines, indent = _layout(md_lines)
    return {"source_lines": src_lines, "md_lines": lines, "source_indent": src_indent, "md_indent": indent}


def mdit_opinion_links(md: str) -> list[int]:
    """The ``opinion:`` ids markdown-it's CommonMark preset finds; footnote syntax stays text there."""
    return [
        int(child.attrs["href"][8:])
        for tok in _MDIT.parse(md)
        if tok.type == "inline"
        for child in tok.children or []
        if child.type == "link_open" and str(child.attrs.get("href", "")).startswith("opinion:")
    ]


def _digests(rows: list[dict]) -> list[str]:
    return [hashlib.sha256(om.select_source(row).markdown.encode()).hexdigest() for row in rows]


def _depth(doc: str) -> int:
    root = lxml.html.document_fromstring(doc.encode("utf-8", "replace"), parser=_PARSER)
    deepest, stack = 0, [(root, 1)]
    while stack:
        el, depth = stack.pop()
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in el)
    return deepest


def sample(export: Path, head: int, size: int, work_dir: Path | None) -> tuple[list[dict], dict]:
    """Every fallback/no-text record of the export's first ``head``, and a seeded reservoir per origin sharing the
    rest of ``size`` equally."""
    rng = random.Random(SEED)
    kept: list[dict] = []
    reservoirs: dict[str, list[dict]] = collections.defaultdict(list)
    seen: collections.Counter = collections.Counter()
    columns = ["id", *om.SOURCE_COLUMNS, *(c for c in ORIGINS if c not in om.SOURCE_COLUMNS)]
    dump = CourtListenerLocalDump(export, columns=columns, parse_workers=4, work_dir=work_dir)
    population: collections.Counter = collections.Counter()
    origins: collections.Counter = collections.Counter()
    batches = dump.iter_batches()
    try:
        for full in itertools.islice((row for batch in batches for row in batch.to_pylist()), head):
            row = {c: full[c] for c in ("id", *om.SOURCE_COLUMNS)}
            row["origin"] = next((c for c in ORIGINS if full[c] and full[c].strip()), om.NO_TEXT)
            source = next((c for c in om.SOURCE_COLUMNS if row[c] and row[c].strip()), om.NO_TEXT)
            population[source] += 1
            origins[row["origin"]] += 1
            if source != "html_with_citations":
                kept.append(row)
                continue
            reservoir = reservoirs[row["origin"]]
            seen[row["origin"]] += 1
            if len(reservoir) < size:
                reservoir.append(row)
            elif (j := rng.randrange(seen[row["origin"]])) < size:
                reservoir[j] = row
    finally:
        batches.close()
    room = max(0, size - len(kept))
    share = room // max(1, len(reservoirs))
    shuffled = {origin: rng.sample(rows, len(rows)) for origin, rows in sorted(reservoirs.items())}
    drawn = [row for rows in shuffled.values() for row in rows[:share]]
    rest = [row for rows in shuffled.values() for row in rows[share:]]  # an origin short of its share leaves room
    drawn += rng.sample(rest, min(len(rest), room - len(drawn)))
    rows = sorted(drawn + kept, key=lambda r: int(r["id"]))
    return rows, {
        "head_records": sum(population.values()),
        "head_population": dict(population),
        "head_origins": dict(origins),
    }


def measure(rows: list[dict]) -> dict:
    t0 = time.process_time()
    first = [om.select_source(row) for row in rows]
    cpu = time.process_time() - t0
    in_bytes = sum(
        len(row[t.text_source].encode()) for row, t in zip(rows, first, strict=True) if t.text_source != "none"
    )
    second = _digests(rows)
    with ProcessPoolExecutor(4) as pool:
        spawned = [h for part in pool.map(_digests, [rows[k : k + 50] for k in range(0, len(rows), 50)]) for h in part]
    digests = [hashlib.sha256(t.markdown.encode()).hexdigest() for t in first]
    totals = {k: {"html": 0, "md": 0, "lost": 0, "extra": 0} for k in KEYS}
    by_source: dict = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    pairs = {"html": set(), "md": set(), "mdit": set()}
    occurrences = collections.Counter()
    unequal: list[dict] = []
    depth = 0
    layout: dict = collections.defaultdict(collections.Counter)
    classes: collections.Counter = collections.Counter()
    origins: collections.Counter = collections.Counter()
    for row, text in zip(rows, first, strict=True):
        classes[text.text_source] += 1
        origins[row["origin"]] += 1
        if text.text_source == "plain_text":
            layout["plain_text"].update(layout_counts(row["plain_text"], text.markdown) | {"opinions": 1})
        if text.text_source in ("none", "plain_text"):
            continue
        doc = row[text.text_source]
        if doc.lstrip().startswith("<pre"):
            source_text = lxml.html.document_fromstring(doc.encode("utf-8", "replace"), parser=_PARSER).text_content()
            layout["pre"].update(layout_counts(source_text, text.markdown) | {"opinions": 1})
        depth = max(depth, _depth(doc))
        (h, anchors), (m, links) = html_counts(doc), md_counts(text.markdown)
        oid = int(row["id"])
        pairs["html"].update((oid, x) for x, _ in anchors if x is not None)
        pairs["md"].update((oid, x) for x, _ in links if x is not None)
        pairs["mdit"].update((oid, x) for x in mdit_opinion_links(text.markdown))
        source_set, md_set = collections.Counter(anchors), collections.Counter(links)
        occurrences["html"] += len(anchors)
        occurrences["marko"] += len(links)
        occurrences["opinions_equal"] += source_set == md_set
        if source_set != md_set:
            unequal.append(
                {
                    "opinion_id": oid,
                    "only_in_html": sorted(map(list, source_set - md_set), key=str)[:5],
                    "only_in_marko": sorted(map(list, md_set - source_set), key=str)[:5],
                }
            )
        for k in KEYS:
            totals[k]["html"] += h[k]
            totals[k]["md"] += m[k]
            totals[k]["lost"] += max(0, h[k] - m[k])
            totals[k]["extra"] += max(0, m[k] - h[k])
            by_source[row["origin"]][k][0] += h[k]
            by_source[row["origin"]][k][1] += max(0, h[k] - m[k])
    for v in totals.values():
        v["lost_share"] = round(v["lost"] / v["html"], 4) if v["html"] else None
    return {
        "opinions": len(rows),
        "by_text_source": dict(classes),
        "by_origin": dict(origins),
        "converter": om.converter_identity(),
        "convert_mb_s_single_core": round(in_bytes / cpu / 1e6, 2),
        "max_element_depth": depth,
        "determinism": {
            "same_process_identical": sum(a == b for a, b in zip(digests, second, strict=True)),
            "spawned_process_identical": sum(a == b for a, b in zip(digests, spawned, strict=True)),
            "digest_of_all": hashlib.sha256("".join(digests).encode()).hexdigest(),
        },
        "elements": totals,
        "lost_by_origin": {s: {k: v for k, v in d.items() if v[0]} for s, d in sorted(by_source.items())},
        "citation_pairs": {
            "html_anchors": len(pairs["html"]),
            "marko": len(pairs["md"]),
            "only_in_html": len(pairs["html"] - pairs["md"]),
            "only_in_marko": len(pairs["md"] - pairs["html"]),
            "markdown_it_commonmark": len(pairs["mdit"]),
            "markdown_it_missing_vs_html": len(pairs["html"] - pairs["mdit"]),
        },
        "citation_occurrences": {
            "html_spans": occurrences["html"],
            "marko_links": occurrences["marko"],
            "opinions_with_html": occurrences["opinions_equal"] + len(unequal),
            "opinions_id_and_text_multiset_equal": occurrences["opinions_equal"],
            "opinions_unequal": unequal,
        },
        "layout": {kind: dict(sorted(counts.items())) for kind, counts in sorted(layout.items())},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--head", type=int, default=100_000)
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--work-dir", type=Path)
    args = parser.parse_args(argv)
    t0 = time.perf_counter()
    rows, population = sample(args.export, args.head, args.sample, args.work_dir)
    result = {"export": str(args.export), "seed": SEED, **population, **measure(rows)}
    result["wall_seconds"] = round(time.perf_counter() - t0, 1)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    summary = ("by_origin", "determinism", "citation_pairs", "citation_occurrences", "layout")
    print(json.dumps({k: result[k] for k in summary}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
