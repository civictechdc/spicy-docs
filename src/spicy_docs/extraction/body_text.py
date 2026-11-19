"""One text derivation per fetched rendition, so every caller reads one text.

Five renditions (``xml``, ``uslm``, ``htm``, ``txt``, ``pdf``): the markup and
text branches share ``normalize_gpo_glyphs``' glyph rules, while the PDF branch
is ``DocumentExtractor`` with ``NativeText`` plus ``normalize_gpo_pages``, which
is why this module lives in ``extraction`` and imports no ``sources`` module
(the fetched body is read structurally as a :class:`FetchedBody`). A BILLS
``xml`` body declares an external DOCTYPE, allowed explicitly here -- the reader
still loads no resource and refuses every entity declaration; ``htm`` whitespace
inside ``<pre>`` is the document's layout, so its text is taken verbatim and no
blank line is dropped, while only PDF text carries ``[[Page N]]`` markers, form
feeds and ``VerDate`` footers. Every branch is O(B) time and O(B + T) space,
one pass per rule; no network request and no file write.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Protocol

from spicy_docs.reading.markup import (
    MAX_EVENTS,
    MarkupEvent,
    MarkupRead,
    html_charset,
    read_html_events,
    read_xml_events,
)

from .font_glyphs import FontGlyphCount, page_counts
from .gpo_normalize import GpoCleanupRecord, normalize_gpo_glyphs, normalize_gpo_pages
from .model import PageResult

#: The derivation each rendition gets. Keys are
#: ``sources.govinfo.bodies.PACKAGE_BODY_FORMATS``'s own names.
RENDITION_DERIVATIONS: dict[str, str] = {
    "xml": "markup-reader",
    "uslm": "markup-reader",
    "htm": "markup-reader",
    "txt": "text-rendition-cleanup",
    "pdf": "pdf-extraction-gpo-normalized",
}

#: The media types each rendition may arrive as, restated from
#: ``PACKAGE_BODY_FORMATS`` rather than imported (see the module docstring).
RENDITION_MEDIA_TYPES: dict[str, tuple[str, ...]] = {
    "htm": ("text/html",),
    "xml": ("application/xml", "text/xml"),
    "uslm": ("application/xml", "text/xml"),
    "txt": ("text/plain",),
    "pdf": ("application/pdf",),
}

#: HTML elements whose text is document metadata, not body text. Measured:
#: ``<title>`` is present in all four GovInfo ``htm`` bodies and restates the
#: report's own printed title (591, 703, 80 and 77 characters); keeping it
#: would put a second, differently-wrapped copy of the heading above the
#: document's first line.
METADATA_ELEMENTS = frozenset({"title"})

#: Every HTML element whose content the ``htm`` branch leaves out: the metadata
#: above, and four a browser does not show as text -- code, CSS, the
#: ``<noscript>`` fallback and ``<template>`` markup. Without them a committee
#: web page's text opened on its JSON-LD and CSS (ct-chc4); the GovInfo bodies
#: measured carry at most one empty ``<script>``. HTML names only: an XML
#: vocabulary may give ``<style>`` a meaning of its own. The measurements, and
#: the cases where this walk and a browser part ways, are in
#: ``docs/decisions.md``: "An HTML body's script, CSS, ``<noscript>`` and
#: ``<template>`` content is not body text".
HTM_DROPPED_ELEMENTS = METADATA_ELEMENTS | {"script", "style", "noscript", "template"}

#: HTML elements :func:`marked_events` breaks a line for: the long-standing
#: block-level list (``address`` to ``ul``) with ``<br>``, ``<tr>``, ``<td>``,
#: ``<th>`` and ``<option>``. Inline elements are absent on purpose. Why these,
#: and what they cost: ``docs/decisions.md``, "An HTML block element between
#: two texts breaks the line".
HTM_BLOCK_ELEMENTS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "details",
        "dialog",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "option",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)
_VERBATIM_ELEMENTS = frozenset({"pre"})
#: A character of visible text: not whitespace, and not the end-of-text marker ``_cleanup`` deletes.
_VISIBLE = re.compile(r"[^\s\x1a]")

_PDF_MEDIA_TYPE = "application/pdf"


class BodyTextError(ValueError):
    """A rendition cannot be turned into text under its own derivation."""


@dataclass(frozen=True, slots=True)
class RenditionCleanupRule:
    """One named rule, the artifact it removes and the renditions it runs on."""

    name: str
    artifact: str
    renditions: tuple[str, ...]


#: Every rule the non-PDF branches apply, each measured above zero on a real
#: publisher response (module docstring). The PDF branch's own rules are
#: ``gpo_normalize.METADATA_RULES``; nothing is duplicated between the two.
RENDITION_CLEANUP_RULES: tuple[RenditionCleanupRule, ...] = (
    RenditionCleanupRule(
        "metadata_element",
        "HTML <title> (document metadata restating the printed heading) and <script>, <style>, "
        "<noscript> and <template>; bibliographic metadata only in qualified Congressional bill XML or GPO USLM",
        ("htm", "xml", "uslm"),
    ),
    RenditionCleanupRule(
        "element_line_break",
        "An element boundary, kept as a line break so text from two elements never runs together: "
        "every generic XML element; qualified legislative XML block elements; "
        "in htm, a block-level element or <br> outside <pre> with visible text on both sides",
        ("xml", "uslm", "htm"),
    ),
    RenditionCleanupRule(
        "whitespace_only_line",
        "Generic XML pretty-print indentation between elements; qualified legislative XML and ordinary HTML "
        "collapse template whitespace while HTML preformatted layout stays intact",
        ("xml", "uslm"),
    ),
    RenditionCleanupRule(
        "line_ending",
        "CRLF/CR line endings (27,717 in CDIR-2026-02-20.txt)",
        ("xml", "htm", "txt"),
    ),
    RenditionCleanupRule(
        "end_of_text_marker",
        "GPO's trailing U+001A SUB terminator (1 each in the CRPT-113hrpt135 and -113srpt77 htm bodies)",
        ("xml", "htm", "txt"),
    ),
    RenditionCleanupRule(
        "gpo_quote_pair",
        "GPO's ``/'' typewriter quote pairs, collapsed to one double quote so the htm and PDF "
        "renditions of one document spell a quotation the same way",
        ("xml", "htm", "txt"),
    ),
    RenditionCleanupRule(
        "trailing_space",
        "Trailing spaces left by GPO's fixed-width columns (19,077 lines in CDIR-2026-02-20.txt); "
        "leading spaces are the layout and are kept",
        ("xml", "htm", "txt"),
    ),
)


@dataclass(frozen=True, slots=True)
class RenditionCleanup:
    """What the markup and text branches read and removed, rule by rule.

    Markup counts are zero for a ``txt`` body; ``whitespace_only_lines`` is
    zero outside the generic XML branch. ``metadata_element_chars`` counts HTML
    dropped content or bibliographic metadata in qualified legislative XML.
    ``element_line_breaks`` counts the line breaks either markup branch added.
    ``quote_pairs_collapsed`` counts only GPO's backtick/apostrophe typewriter
    pairs; a PDF's curly-doubled spelling is collapsed by the same shared rule
    but counted by the PDF branch's ``GpoCleanupRecord`` instead.
    ``source_encoding`` and ``encoding_basis`` record the HTML reader's explicit
    choice; other renditions leave them unset. Raw source bytes are unchanged.
    """

    markup_events: int
    markup_elements: int
    text_events: int
    metadata_element_chars: int
    element_line_breaks: int
    whitespace_only_lines: int
    line_endings_normalized: int
    end_of_text_markers: int
    quote_pairs_collapsed: int
    trailing_space_lines: int
    source_encoding: str | None = None
    encoding_basis: str | None = None


@dataclass(frozen=True, slots=True)
class BodyText:
    """One rendition's parser-ready text and the account of how it was made.

    ``pages`` is the per-page text for a PDF, in reading order, and ``None``
    for every other rendition: a GovInfo ``htm``, ``xml`` or ``txt`` body
    states no page boundary (measured: no form feed and no ``[[Page N]]``
    marker in any of the eight bodies sampled), so page attribution would be
    invented. ``record`` is a :class:`RenditionCleanup` for the markup and
    text branches and a ``GpoCleanupRecord`` for the PDF branch.
    """

    text: str
    pages: tuple[str, ...] | None
    rendition: str
    media_type: str
    byte_size: int
    derivation: str
    record: GpoCleanupRecord | RenditionCleanup


class _BodyIdentity(Protocol):
    media_type: str
    byte_size: int


class _BodyCapture(Protocol):
    body: bytes
    content_type: str | None


class FetchedBody(Protocol):
    """The three facts ``body_text`` needs from a fetched body.

    ``sources.govinfo.body_acquisition.GovInfoPackageBody`` satisfies this, and
    so would a bill-text body that states the same three things, which is why
    it is structural rather than an import: ``extraction`` stays below
    ``sources``.
    """

    format: str
    body: _BodyIdentity
    body_capture: _BodyCapture


class _Extractor(Protocol):
    def extract(self, source: bytes, *, media_type: str) -> Iterator[PageResult]: ...


def _checked_rendition(rendition: object) -> str:
    """The rendition name, or a refusal naming the ones supported."""
    if not isinstance(rendition, str) or rendition not in RENDITION_DERIVATIONS:
        supported = ", ".join(RENDITION_DERIVATIONS)
        raise BodyTextError(f"rendition must be one of {supported}")
    return rendition


def _checked_media_type(rendition: str, media_type: str | None) -> str:
    """Return the normalized media type, or refuse a body whose type contradicts its rendition.

    A missing type defaults to the rendition's first accepted type; a mismatch is
    the publisher answering with something else, which the acquirer already refuses
    and this refuses again for a caller holding bytes from elsewhere.
    """
    allowed = RENDITION_MEDIA_TYPES[rendition]
    if media_type is None:
        return allowed[0]
    if not isinstance(media_type, str):
        raise BodyTextError("media_type must be a string or None")
    exact = media_type.partition(";")[0].strip().casefold()
    if exact not in allowed:
        raise BodyTextError(f"{rendition} body media type is {exact or 'absent'}, not one of {', '.join(allowed)}")
    return exact


def _cleanup(raw: str) -> tuple[str, dict[str, int]]:
    """The rules every non-PDF rendition shares, with what each one found.

    Each rule is counted against the text as that rule sees it, so two rules never
    claim the same character: trailing spaces are counted after line-ending
    normalization, or every CRLF line would also read as one.
    """
    text = normalize_gpo_glyphs(raw)
    counts = {
        "line_endings_normalized": raw.count("\r"),
        "end_of_text_markers": text.count("\x1a"),
        # One pair is one collapsed quotation mark, whichever way GPO spelled
        # it; normalize_gpo_glyphs has already collapsed them, so they are
        # counted on the way in.
        "quote_pairs_collapsed": raw.count("``") + raw.count("''"),
        "trailing_space_lines": sum(1 for line in text.split("\n") if line.strip() and line != line.rstrip()),
    }
    text = text.replace("\x1a", "")
    return "\n".join(line.rstrip() for line in text.split("\n")), counts


def _open_depth(depth: int, event: MarkupEvent, names: frozenset[str]) -> int:
    """How many ``names`` elements are open once ``event`` is read."""
    if event.name in names:
        if event.kind == "start":
            return depth + 1
        if event.kind == "end":
            return max(depth - 1, 0)
    return depth


def marked_events(
    events: Iterable[MarkupEvent], *, dropped: frozenset[str] = frozenset(), blocks: frozenset[str] = frozenset()
) -> Iterator[tuple[MarkupEvent, bool, bool]]:
    """Each event with two marks for a text event: its text is left out, and a line break belongs before it.

    Left out: the text is inside a ``dropped`` element. Only a container
    swallows text: the reader reports a self-closing ``<title/>`` or
    ``<script/>`` as ``empty``, with no end tag, so counting it open would
    swallow the whole body. One never closed does swallow the rest, and
    ``metadata_element_chars`` says how much.

    Line break: a ``blocks`` element started or ended since visible text was
    put on the current line, and this text would continue that line. The break
    is all this adds. It does not collapse or move source whitespace, and where
    that already breaks the line it adds nothing, so it makes no blank line
    and no leading or trailing newline. (``_cleanup`` then strips the spaces a
    break leaves at a line's end, as it does any other.) Inside ``<pre>``
    nothing is a boundary: its text is the layout. Neither is anything inside a
    ``dropped`` element.

    Shared with ``reconstruction.evidence`` for its literal source lines.
    Derived prose may further normalize whitespace and navigation controls;
    this walk preserves source runs and byte spans.
    """
    depth = verbatim = 0
    line_has_text = pending = False
    for event in events:
        if event.kind != "text" or event.text is None:
            was_verbatim = verbatim
            was_dropped = depth
            depth = _open_depth(depth, event, dropped)
            if not depth and not was_dropped:
                verbatim = _open_depth(verbatim, event, _VERBATIM_ELEMENTS)
            if line_has_text and not depth and event.name in blocks and not (was_verbatim and verbatim):
                pending = True
            yield event, False, False
            continue
        if depth or not blocks:
            yield event, bool(depth), False
            continue
        text = event.text
        first = _VISIBLE.search(text)
        lead = len(text) if first is None else first.start()
        source_break = "\n" in text[:lead] or "\r" in text[:lead]
        line_break = pending and lead < len(text) and not source_break
        if source_break or line_break:
            pending = False
        last = max(text.rfind("\n"), text.rfind("\r"))
        visible = _VISIBLE.search(text, last + 1) is not None
        line_has_text = visible if last >= 0 or line_break else line_has_text or visible
        yield event, False, line_break


# Native legislative XML uses these containers for non-body bibliographic facts.
XML_DROPPED_ELEMENTS = frozenset({"metadata", "dublinCore", "meta"})
# Only known inline vocabulary can join tokens. Unknown fields keep boundaries.
_XML_INLINE_ELEMENTS = frozenset(
    {
        "b",
        "i",
        "em",
        "strong",
        "span",
        "sup",
        "sub",
        "ref",
        "inline",
        "quotedText",
        "date",
        "term",
        "shortTitle",
        "def",
        "amendingAction",
        "cosponsor",
        "external-xref",
        "internal-xref",
        "quote",
        "short-title",
    }
)
_NAVIGATION_ELEMENTS = frozenset({"nav", "menu"})
_ASCII_SPACE = " \t\n\f"
_HTML_SPACE = re.compile(r"[ \t\n\f]+")
_INLINE_PUNCTUATION = tuple(".,;:!?)]}")
_XML_INDENTED_PUNCTUATION = re.compile(r"(?<![ \t\n\f])[ \t\f]*+\n[ \t\n\f]*+(?=[.,;:!?)\]}])")
_GPO_USLM_NAMESPACE = "http://schemas.gpo.gov/xml/uslm"
_FOREIGN_XML_BLOCK = "#foreign-xml-block"


def _read_markup(data: bytes, *, xml: bool, media_type: str | None) -> MarkupRead:
    """Read XML or HTML events with CRLF and lone CR normalized to LF.

    XML 1.0 section 2.11 and HTML input-stream preprocessing both turn ``\\r\\n``
    and ``\\r`` into ``\\n`` before markup is interpreted. ``reading.markup``
    retains original byte spans, leaving ``\\r`` in HTML text events and
    splitting XML text events across non-literal ``\\r\\n``/``\\r`` spans;
    normalizing and coalescing adjacent text events here gives every downstream
    walk one ``\\n`` representation.
    """
    read = (
        read_xml_events(data, allow_external_doctype=True, allow_empty_internal_subset=True)
        if xml
        else read_html_events(
            data,
            max_depth=MAX_EVENTS,
            encoding_policy="declared-or-windows-1252",
            declared_charsets=html_charset(media_type) if media_type is not None else (),
        )
    )
    events: list[MarkupEvent] = []
    text_parts: list[str] = []
    text_start = 0
    for event in read.events:
        if event.kind == "text" and event.text is not None:
            if not text_parts:
                text_start = event.byte_start
            text_parts.append(event.text.replace("\r\n", "\n").replace("\r", "\n"))
            continue
        if text_parts:
            events.append(MarkupEvent("text", text_start, text="".join(text_parts)))
            text_parts.clear()
        events.append(event)
    if text_parts:
        events.append(MarkupEvent("text", text_start, text="".join(text_parts)))
    return replace(read, events=tuple(events))


def _legislative_namespace(read: MarkupRead) -> str | None:
    """Qualify a vocabulary before removing metadata or joining inline text.

    An arbitrary XML field named metadata is still source content. The native
    bill path requires the explicit Congressional DTD declaration retained in
    the publisher fixture; GPO USLM identifies its vocabulary by namespace.
    Neither declaration loads a resource.
    """
    if (read.root_expanded_name or "").startswith("{" + _GPO_USLM_NAMESPACE + "}"):
        return _GPO_USLM_NAMESPACE
    native_dtds = {
        "bill": "-//US Congress//DTDs/bill.dtd//EN",
        "amendment-doc": "-//US Congress//DTDs/amend v2.8 20020720//EN",
    }
    if read.root_expanded_name in native_dtds:
        for event in read.events:
            if event.kind == "declaration" and event.name == "doctype":
                attributes = dict(event.attributes)
                if (attributes.get("name"), attributes.get("public")) == (
                    read.root_expanded_name,
                    native_dtds[read.root_expanded_name],
                ):
                    return ""
    return None


def _legislative_events(
    read: MarkupRead, namespace: str, *, dropped: frozenset[str], inline: frozenset[str]
) -> Iterator[MarkupEvent]:
    """Resolve local names for the selected vocabulary without changing raw events.

    Foreign fields remain visible with conservative element breaks. Scoped
    namespace declarations, including prefix rebinding, govern each start/end.
    """
    scopes: list[dict[str, str]] = [{}]
    for event in read.events:
        if event.kind == "start":
            scopes.append(scopes[-1] | dict(event.namespace_declarations))
        if event.kind in {"start", "end", "empty"}:
            prefix, _, local = (event.name or "").rpartition(":")
            known = local in inline or local in dropped
            name = local if known and scopes[-1].get(prefix, "") == namespace else _FOREIGN_XML_BLOCK
            yield replace(event, name=name)
        else:
            yield event
        if event.kind == "end":
            scopes.pop()


def _only_preformatted_body(events: Iterable[MarkupEvent]) -> bool:
    """Keep the established GovInfo pre-only layout, not a website's surrounding template."""
    dropped = verbatim = 0
    found = False
    for event in events:
        if event.kind == "text" and event.text is not None:
            if not dropped and not verbatim and _VISIBLE.search(event.text):
                return False
        else:
            was_dropped = dropped
            dropped = _open_depth(dropped, event, HTM_DROPPED_ELEMENTS)
            if not dropped and not was_dropped:
                verbatim = _open_depth(verbatim, event, _VERBATIM_ELEMENTS)
                found = found or bool(verbatim)
    return found


def _markup_text(read: MarkupRead, *, xml: bool) -> tuple[str, dict[str, int]]:
    """Read body prose with structural breaks, preserving HTML preformatted layout."""
    if not xml and _only_preformatted_body(read.events):
        return _verbatim_markup_text(read, xml=False)
    namespace = _legislative_namespace(read) if xml else None
    if xml and namespace is None:
        return _verbatim_markup_text(read, xml=True)
    parts: list[str] = []
    text_events = metadata_chars = breaks = markers = 0
    depth = verbatim = navigation = 0
    boundary = False
    adjacent_control = False
    explicit_space = False
    dropped = XML_DROPPED_ELEMENTS if xml else HTM_DROPPED_ELEMENTS
    inline = _XML_INLINE_ELEMENTS
    if namespace == "" and read.root_expanded_name == "amendment-doc":
        # The qualified House amendment's administrative container holds editor
        # identities, local file paths and save history, not amendment prose.
        # Other pre-form facts and display=no fields remain source content.
        dropped = dropped | {"meta-house"}
        inline = inline | {"sponsor"}
    blocks = frozenset({_FOREIGN_XML_BLOCK}) if xml else HTM_BLOCK_ELEMENTS
    events = (
        _legislative_events(read, namespace, dropped=dropped, inline=inline) if namespace is not None else read.events
    )
    for event in events:
        if event.kind != "text" or event.text is None:
            was_verbatim = verbatim
            was_dropped = depth
            depth = _open_depth(depth, event, dropped)
            if depth or was_dropped:
                continue
            if xml and event.kind in {"start", "end", "empty"} and event.name in blocks:
                explicit_space = False
            if not xml:
                verbatim = _open_depth(verbatim, event, _VERBATIM_ELEMENTS)
                navigation = _open_depth(navigation, event, _NAVIGATION_ELEMENTS)
            if not depth and not (was_verbatim and verbatim):
                if event.name in blocks:
                    boundary = True
                # Anchors in prose can mark only part of a word. Their tags
                # do not supply whitespace. Navigation labels and actual
                # buttons are controls, so their boundaries may separate words.
                if not xml and (event.name == "button" or (navigation and event.name == "a")):
                    adjacent_control = True
            continue
        if depth:
            metadata_chars += len(event.text)
            continue
        text_events += 1
        # The print EOF marker is not visible content and cannot consume a
        # pending block boundary. Keep its cleanup count after removing it here.
        markers += event.text.count("\x1a")
        visible_text = event.text.replace("\x1a", "")
        if not visible_text:
            continue
        if not verbatim and not visible_text.strip(_ASCII_SPACE):
            if xml and "\n" not in visible_text:
                explicit_space = True
            if parts and not parts[-1].endswith((" ", "\n")):
                parts.append(" ")
            continue
        if xml:
            stripped_left = visible_text.lstrip(_ASCII_SPACE)
            leading = visible_text[: len(visible_text) - len(stripped_left)]
            stripped = stripped_left.rstrip(_ASCII_SPACE)
            trailing = stripped_left[len(stripped) :]
            if leading and "\n" not in leading:
                explicit_space = True
            if "\n" in stripped:
                stripped = _XML_INDENTED_PUNCTUATION.sub("", stripped)
            value = (" " if leading else "") + _HTML_SPACE.sub(" ", stripped) + (" " if trailing else "")
            if not boundary and stripped.startswith(_INLINE_PUNCTUATION) and not explicit_space:
                # Pretty-printed inline XML can put a newline and indentation
                # before sentence punctuation; drop it while keeping explicit
                # horizontal source spaces (and non-breaking spaces, which stay
                # outside _ASCII_SPACE).
                if parts and parts[-1].endswith(" "):
                    if parts[-1] == " ":
                        parts.pop()
                    else:
                        parts[-1] = parts[-1][:-1]
                value = value.lstrip(" ")
            explicit_space = bool(trailing and "\n" not in trailing)
        else:
            value = visible_text if verbatim else _HTML_SPACE.sub(" ", visible_text)
        if boundary and parts and not parts[-1].endswith("\n"):
            # Source whitespace outside pre is a separator, not document layout.
            parts.append("\n")
            breaks += 1
        elif adjacent_control and parts and value and value[0].isalnum() and parts[-1][-1:].isalnum():
            parts.append(" ")
        if not verbatim and (not parts or parts[-1].endswith((" ", "\n"))):
            value = value.lstrip(" ")
        if not value:
            continue
        parts.append(value)
        boundary = adjacent_control = False
    text, counts = _cleanup("".join(parts))
    counts["end_of_text_markers"] += markers
    # Do not strip an HTML pre's original leading/trailing layout.
    if not any(event.name == "pre" for event in read.events) or xml:
        text = text.strip()
    counts |= {
        "markup_events": len(read.events),
        "markup_elements": read.element_count,
        "text_events": text_events,
        "metadata_element_chars": metadata_chars,
        "element_line_breaks": breaks,
        "whitespace_only_lines": 0,
    }
    return text, counts


def _verbatim_markup_text(read: MarkupRead, *, xml: bool) -> tuple[str, dict[str, int]]:
    """Walk one markup read's text in document order.

    For XML an element boundary closes the current line, so text from two elements
    never runs together and pretty-print whitespace-only lines are dropped; for
    HTML the text is taken verbatim, because a GovInfo body is a ``<pre>`` block
    whose whitespace is the layout, and a line is broken only where
    :func:`marked_events` says a block-level element would glue two texts.
    """
    parts: list[str] = []
    text_events = metadata_chars = breaks = 0
    marks = {} if xml else {"dropped": HTM_DROPPED_ELEMENTS, "blocks": HTM_BLOCK_ELEMENTS}
    for event, left_out, line_break in marked_events(read.events, **marks):
        if event.kind == "text" and event.text is not None:
            if left_out:
                metadata_chars += len(event.text)
                continue
            if line_break:
                parts.append("\n")
                breaks += 1
            text_events += 1
            parts.append(event.text)
        elif xml and event.kind in {"start", "empty", "end"} and parts and not parts[-1].endswith("\n"):
            parts.append("\n")
            breaks += 1
    text, counts = _cleanup("".join(parts))
    blank = 0
    if xml:
        lines = text.split("\n")
        kept = [line for line in lines if line]
        blank = len(lines) - len(kept)
        text = "\n".join(kept)
    counts |= {
        "markup_events": len(read.events),
        "markup_elements": read.element_count,
        "text_events": text_events,
        "metadata_element_chars": metadata_chars,
        "element_line_breaks": breaks,
        "whitespace_only_lines": blank,
    }
    return text, counts


def _pdf_text(data: bytes, extractor: _Extractor | None) -> tuple[str, tuple[str, ...], GpoCleanupRecord]:
    """Extract, then normalize; refuses a PDF that yields no page, and joins pages with one ``\\n``."""
    if extractor is None:
        from .api import DocumentExtractor, NativeText

        extractor = DocumentExtractor(NativeText())
    raw: list[str] = []
    glyphs: list[FontGlyphCount] = []
    for number, result in enumerate(extractor.extract(data, media_type=_PDF_MEDIA_TYPE), start=1):
        raw.append(result.text)
        # Recounted from the retained PyMuPDF spans rather than parsed from issue prose; per page,
        # so no page's raw output outlives its turn.
        for observation in result.content.observations:
            if observation.id == "native" and observation.configuration.get("backend") == "pymupdf":
                glyphs.extend(page_counts(number, observation.raw))
    if not raw:
        raise BodyTextError("pdf body yielded no page")
    pages, record = normalize_gpo_pages(raw)
    record = replace(record, font_glyphs=tuple(glyphs))
    # One "\n" per page boundary, the same join report_blocks._flatten uses,
    # so a caller that passes `text` and one that passes `pages` agree.
    return "\n".join(pages), pages, record


def rendition_text(
    data: bytes,
    *,
    rendition: str,
    media_type: str | None = None,
    byte_size: int | None = None,
    extractor: _Extractor | None = None,
) -> BodyText:
    """Derive parser-ready text from one rendition's exact bytes.

    ``rendition`` is one of ``xml``, ``uslm``, ``htm``, ``txt`` or ``pdf``; the
    derivation it gets is ``RENDITION_DERIVATIONS[rendition]`` and is never
    inferred from the bytes. ``media_type`` is checked against the rendition
    when given. ``byte_size`` defaults to ``len(data)`` and exists so a caller
    holding the publisher's own stated size can record that instead.

    ``extractor`` replaces the PDF branch's default
    ``DocumentExtractor(NativeText())`` -- for a test, or for a document whose
    pages need another strategy. It is imported only when a PDF arrives, so
    reading a text rendition loads no PDF library.
    """
    if not isinstance(data, bytes) or not data:
        raise BodyTextError("body must be nonempty bytes")
    name = _checked_rendition(rendition)
    exact_media_type = _checked_media_type(name, media_type)
    size = len(data) if byte_size is None else byte_size
    decoding: dict[str, str | None] = {}
    if name == "pdf":
        text, pages, gpo_record = _pdf_text(data, extractor)
        return BodyText(
            text=text,
            pages=pages,
            rendition=name,
            media_type=exact_media_type,
            byte_size=size,
            derivation=RENDITION_DERIVATIONS[name],
            record=gpo_record,
        )
    if name == "txt":
        try:
            raw = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise BodyTextError("txt body must be UTF-8") from error
        text, counts = _cleanup(raw)
        counts |= {
            "markup_events": 0,
            "markup_elements": 0,
            "text_events": 0,
            "metadata_element_chars": 0,
            "element_line_breaks": 0,
            "whitespace_only_lines": 0,
        }
    else:
        # uslm takes the same branch as xml: both are well-formed XML read by
        # the same generic markup reader, whatever vocabulary each declares
        # (module docstring).
        xml = name in {"xml", "uslm"}
        # A BILLS XML body declares an external DOCTYPE; allowing it is a
        # statement that the declaration is inert, not a fetch: the reader
        # never loads the resource and still refuses every entity. Some House
        # originals include an empty [] subset, accepted only after proving
        # the exact subset contains no declarations or other content.
        # HTML depth is bounded by the event bound alone: this walk builds no
        # tree, and an unclosed tag is not nesting. GPO prints literal
        # ``<bullet>`` tags it never closes inside a body's ``<pre>`` -- 297 in
        # CRPT-112hrpt747, 308 in CRPT-118hrpt963 -- which the generic depth
        # of 256 refused. XML keeps its depth: its tags are balanced.
        read = _read_markup(data, xml=xml, media_type=media_type)
        text, counts = _markup_text(read, xml=xml)
        decoding = {"source_encoding": read.source_encoding, "encoding_basis": read.encoding_basis}
    return BodyText(
        text=text,
        pages=None,
        rendition=name,
        media_type=exact_media_type,
        byte_size=size,
        derivation=RENDITION_DERIVATIONS[name],
        record=RenditionCleanup(**counts, **decoding),
    )


def body_text(body: FetchedBody, *, extractor: _Extractor | None = None) -> BodyText:
    """Derive text from a fetched body, reading its rendition off the body itself.

    Takes anything that states the three facts :class:`FetchedBody` names --
    ``GovInfoPackageBody`` does -- so the chosen format, its retained
    ``Content-Type`` (including any transport charset), its proved media type
    and its exact bytes come from the fetch that proved them rather than from a
    caller's guess. All the work is :func:`rendition_text`'s.
    """
    for attribute in ("format", "body", "body_capture"):
        if not hasattr(body, attribute):
            raise BodyTextError(f"body must state {attribute}; see FetchedBody")
    for attribute in ("media_type", "byte_size"):
        if not hasattr(body.body, attribute):
            raise BodyTextError(f"body.body must state {attribute}; see FetchedBody")
    for attribute in ("body", "content_type"):
        if not hasattr(body.body_capture, attribute):
            raise BodyTextError(f"body.body_capture must state {attribute}; see FetchedBody")
    name = _checked_rendition(body.format)
    if not isinstance(body.body.media_type, str):
        raise BodyTextError("body.body.media_type must be a string")
    proved_media_type = _checked_media_type(name, body.body.media_type)
    content_type = body.body_capture.content_type
    if content_type is not None and _checked_media_type(name, content_type) != proved_media_type:
        raise BodyTextError("body.body.media_type disagrees with body.body_capture.content_type")
    return rendition_text(
        body.body_capture.body,
        rendition=name,
        media_type=content_type if content_type is not None else proved_media_type,
        byte_size=body.body.byte_size,
        extractor=extractor,
    )


__all__ = [
    "HTM_BLOCK_ELEMENTS",
    "HTM_DROPPED_ELEMENTS",
    "METADATA_ELEMENTS",
    "RENDITION_CLEANUP_RULES",
    "RENDITION_DERIVATIONS",
    "RENDITION_MEDIA_TYPES",
    "BodyText",
    "BodyTextError",
    "FetchedBody",
    "RenditionCleanup",
    "RenditionCleanupRule",
    "body_text",
    "rendition_text",
]
