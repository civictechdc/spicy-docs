"""Font-keyed fixes for GPO symbol-font glyphs whose extracted characters are wrong.

GPO set signs, brackets, fractions and marks in its own symbol fonts (``BGsddV01`` and siblings) whose
glyph names, and often their ToUnicode maps, are wrong: every extractor reads a printed minus as ``¥``.
The fix is keyed on the font, never on the character alone, because the same ``¥`` from any other font
is real (or an OCR layer's misread ½): a text-level rule would corrupt those. Fonts are matched on
PyMuPDF's span font name, which already has the subset prefix (``AFDLNI+``) stripped. The table holds
the font whether or not it carries a ToUnicode map: measured over the 414 retained GPO PDFs with a
GPO symbol font, ``BGsddV01`` emits ``¥`` 6,279 times without a map and 1,075 times with one.

Every entry was checked against rendered originals (the evidence and per-entry counts are in
``tests/fixtures/gpo_symbol_font/README.md``). ``None`` as a replacement leaves the glyph as
extracted and records it as unresolved. Cost: one dict lookup per span; per-character work only
inside a span set in a listed font.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

#: Rule ids are part of the retained record; rename one only with a derivation version move.
MINUS = "gpo-sdd-minus"
URL_UNDERSCORE = "gpo-sdd-url-underscore"

#: font -> extracted character -> (printed character, rule); ``None`` keeps the glyph, flagged.
FONT_GLYPHS: Mapping[str, Mapping[str, tuple[str | None, str]]] = {
    "BGsddV01": {
        "¥": ("-", MINUS),  # ¥: printed minus; ASCII by the owner's decision
        "ø": ("[", "gpo-sdd-bold-bracket"),  # ø: black bracket, matter to be omitted
        "¿": ("]", "gpo-sdd-bold-bracket"),  # ¿
        "ƒ": ("[", "gpo-sdd-italic-bracket"),  # ƒ
        "≈": ("]", "gpo-sdd-italic-bracket"),  # ≈
        "∂": ("+", "gpo-sdd-plus"),  # ∂: "Medicare+Choice", "(+ ~ $60,000,000)"
        "d": ("¾", "gpo-sdd-fraction"),  # ¾
        "o": ("⅔", "gpo-sdd-fraction"),  # ⅔
        "»": ("◦", "gpo-sdd-sub-bullet"),  # »: open sub-bullet ◦
        "Æ": ("○", "gpo-sdd-end-mark"),  # Æ: end-of-document circle ○
        "Ø": (None, "gpo-sdd-unresolved"),  # Ø: renders blank before table amounts
        "◊": (None, "gpo-sdd-unresolved"),  # ◊: one bill page
    },
    "AGsddV01": {"B": ("⅓", "gpo-sdd-fraction")},  # ⅓; its "(" cover ornament stays as extracted
    "CGsddV01": {
        "Ö": ("€", "gpo-sdd-euro"),  # Ö
        "÷": ("€", "gpo-sdd-euro"),  # ÷
        "#": ("æ", "gpo-sdd-ligature"),  # æ, "Dædalus"
    },
}

_URL_TOKEN = re.compile(r"://|www\.|/|\.(?:pdf|html?|aspx?|cfm|php|shtml?|jsp|txt)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class FontGlyphCount:
    """How often one page's text had one glyph of one font mapped (or flagged, ``replacement`` None)."""

    page: int
    font: str
    original: str
    replacement: str | None
    rule: str
    count: int


def _url_underscore(text: str, i: int) -> bool:
    """Whether the ``¥`` at ``text[i]`` is GPO's underscore: inside a URL, path or identifier.

    Both neighbours must be alphanumeric or ``/`` (the end of a line counts after a URL that wraps);
    then either both are letters (``STAT¥UNUSED``) or the whitespace token is URL- or path-shaped.
    ``(+/¥)``, ``10¥7`` and ``cm¥2`` stay a minus. A URL continued on a line with no ``/`` or file
    extension stays a minus: a known limit.
    """
    before = text[i - 1] if i else " "
    after = text[i + 1] if i + 1 < len(text) else ""
    if not (before.isalnum() or before == "/") or not (after == "" or after.isalnum() or after == "/"):
        return False
    if before.isalpha() and after.isalpha():
        return True
    start = max(text.rfind(" ", 0, i), text.rfind("\t", 0, i)) + 1
    end = min((j for j in (text.find(" ", i), text.find("\t", i)) if j >= 0), default=len(text))
    return bool(_URL_TOKEN.search(text, start, end))


def map_line(spans: Sequence[Mapping[str, Any]], tally: Counter[tuple[str, str, str | None, str]]) -> str:
    """One native line's text with listed-font glyphs mapped, counting each mapping into ``tally``.

    ``spans`` are PyMuPDF ``dict`` spans; they are read, never changed, so the raw output keeps the
    literal glyph. A line with no span in a listed font is the plain join.
    """
    text = "".join(span["text"] for span in spans)
    if not any(span["font"] in FONT_GLYPHS for span in spans):
        return text
    out = list(text)
    position = 0
    for span in spans:
        table = FONT_GLYPHS.get(span["font"])
        if table:
            for i, char in enumerate(span["text"], position):
                entry = table.get(char)
                if entry is None:
                    continue
                replacement, rule = entry
                if rule == MINUS and _url_underscore(text, i):
                    replacement, rule = "_", URL_UNDERSCORE
                if replacement is not None:
                    out[i] = replacement
                tally[(span["font"], char, replacement, rule)] += 1
        position += len(span["text"])
    return "".join(out)


def counts(page: int, tally: Counter[tuple[str, str, str | None, str]]) -> tuple[FontGlyphCount, ...]:
    """``tally`` as sorted per-page records."""
    return tuple(FontGlyphCount(page, *key, count) for key, count in sorted(tally.items(), key=lambda kv: str(kv[0])))


def page_counts(page: int, raw: Mapping[str, Any]) -> tuple[FontGlyphCount, ...]:
    """The glyph records of one PyMuPDF ``dict`` page, recomputed from its retained spans."""
    tally: Counter[tuple[str, str, str | None, str]] = Counter()
    for block in raw.get("blocks", ()):
        for line in block.get("lines", ()):
            map_line(line["spans"], tally)
    return counts(page, tally)


__all__ = [
    "FONT_GLYPHS",
    "MINUS",
    "URL_UNDERSCORE",
    "FontGlyphCount",
    "map_line",
    "page_counts",
]
