"""Measure the opinion Markdown converter on a seeded sample of a retained CourtListener opinions export.

Not part of the gate: it reads the export's first ``--head`` records (about a minute and 4 GB of RSS for 100,000)
and writes one JSON of evidence. The sample keeps every record of the head whose text falls back to ``html`` or
``plain_text`` or has none, plus a seeded reservoir of ``html_with_citations`` records up to ``--sample``.

Every count is read back independently of the converter: element survival compares lxml's count of the source's
structural elements with marko's (GFM + footnote) count of the Markdown; the citation pairs marko finds are compared
with the ``data-id`` anchors lxml finds in the HTML; markdown-it's CommonMark preset is reported beside marko as the
dialect warning and is not a pass criterion. Determinism converts each record twice here and once in spawned
processes, and compares SHA-256 digests.

    uv run --frozen python scripts/measure_opinion_markdown.py --export <opinions-*.csv.bz2> --out <result.json>
"""

from __future__ import annotations

import argparse
import collections
import hashlib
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


def html_counts(doc: str) -> tuple[collections.Counter, list[int]]:
    """The source's structural elements by tag, and the ``data-id`` of each outermost citation span in order."""
    c: collections.Counter = collections.Counter()
    anchors: list[int] = []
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
                if (el.get("data-id") or "").isdigit():
                    anchors.append(int(el.get("data-id")))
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


def _plain(el) -> str:
    kids = getattr(el, "children", "")
    if isinstance(kids, str):
        return kids
    name = type(el).__name__
    if name == "LineBreak":
        return " "
    return "" if name == "FootnoteRef" else "".join(_plain(k) for k in kids)


def md_counts(md: str) -> tuple[collections.Counter, list[int]]:
    """marko's count of the same elements, and the ``opinion:`` ids of its links in order."""
    c: collections.Counter = collections.Counter()
    links: list[int] = []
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
            if el.dest.startswith("opinion:"):
                links.append(int(el.dest[8:]))
    return c, links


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
    """Every fallback/no-text record of the export's first ``head`` and a seeded reservoir of the rest."""
    rng = random.Random(SEED)
    kept: list[dict] = []
    reservoir: list[dict] = []
    seen = 0
    dump = CourtListenerLocalDump(export, columns=["id", *om.SOURCE_COLUMNS], parse_workers=4, work_dir=work_dir)
    population: collections.Counter = collections.Counter()
    batches = dump.iter_batches()
    try:
        for row in itertools.islice((row for batch in batches for row in batch.to_pylist()), head):
            source = next((c for c in om.SOURCE_COLUMNS if row[c] and row[c].strip()), om.NO_TEXT)
            population[source] += 1
            if source != "html_with_citations":
                kept.append(row)
                continue
            seen += 1
            if len(reservoir) < size:
                reservoir.append(row)
            elif (j := rng.randrange(seen)) < size:
                reservoir[j] = row
    finally:
        batches.close()
    drawn = rng.sample(reservoir, max(0, min(len(reservoir), size - len(kept))))
    rows = sorted(drawn + kept, key=lambda r: int(r["id"]))
    return rows, {"head_records": sum(population.values()), "head_population": dict(population)}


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
    docs_pairs_equal = depth = 0
    classes: collections.Counter = collections.Counter()
    for row, text in zip(rows, first, strict=True):
        classes[text.text_source] += 1
        if text.text_source in ("none", "plain_text"):
            continue
        doc = row[text.text_source]
        depth = max(depth, _depth(doc))
        (h, anchors), (m, links) = html_counts(doc), md_counts(text.markdown)
        oid = int(row["id"])
        pairs["html"].update((oid, x) for x in anchors)
        pairs["md"].update((oid, x) for x in links)
        pairs["mdit"].update((oid, x) for x in mdit_opinion_links(text.markdown))
        docs_pairs_equal += collections.Counter(anchors) == collections.Counter(links)
        for k in KEYS:
            totals[k]["html"] += h[k]
            totals[k]["md"] += m[k]
            totals[k]["lost"] += max(0, h[k] - m[k])
            totals[k]["extra"] += max(0, m[k] - h[k])
            by_source[text.text_source][k][0] += h[k]
            by_source[text.text_source][k][1] += max(0, h[k] - m[k])
    for v in totals.values():
        v["lost_share"] = round(v["lost"] / v["html"], 4) if v["html"] else None
    return {
        "opinions": len(rows),
        "by_text_source": dict(classes),
        "converter": om.converter_identity(),
        "convert_mb_s_single_core": round(in_bytes / cpu / 1e6, 2),
        "max_element_depth": depth,
        "determinism": {
            "same_process_identical": sum(a == b for a, b in zip(digests, second, strict=True)),
            "spawned_process_identical": sum(a == b for a, b in zip(digests, spawned, strict=True)),
            "digest_of_all": hashlib.sha256("".join(digests).encode()).hexdigest(),
        },
        "elements": totals,
        "lost_by_text_source": {s: {k: v for k, v in d.items() if v[0]} for s, d in by_source.items()},
        "citation_pairs": {
            "html_anchors": len(pairs["html"]),
            "marko": len(pairs["md"]),
            "only_in_html": len(pairs["html"] - pairs["md"]),
            "only_in_marko": len(pairs["md"] - pairs["html"]),
            "docs_anchor_multiset_equal": docs_pairs_equal,
            "markdown_it_commonmark": len(pairs["mdit"]),
            "markdown_it_missing_vs_html": len(pairs["html"] - pairs["mdit"]),
        },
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
    print(json.dumps({k: result[k] for k in ("by_text_source", "determinism", "citation_pairs")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
