"""GPO symbol-font glyphs mapped by font in native PDF text, and codes a font's Unicode map omits.

Every PDF here is a page cut from a retained original with its embedded fonts kept; provenance,
sha256 and the visual check behind each table entry are in ``fixtures/gpo_symbol_font/README.md``.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from spicy_docs.extraction import DocumentExtractor, NativeText
from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.extraction.font_glyphs import FONT_GLYPHS, FontGlyphCount, map_line

FIXTURES = Path(__file__).parents[1] / "fixtures/gpo_symbol_font"


def pages(name: str):
    return list(DocumentExtractor(NativeText()).extract((FIXTURES / name).read_bytes(), media_type="application/pdf"))


def issues(result, code: str) -> list[str]:
    return [issue.message for o in result.content.observations for issue in o.issues if issue.code == code]


def test_the_cbo_table_reads_negative_amounts_with_positive_and_zero_cells_unchanged() -> None:
    """CRPT-105hrpt149 p525, the visually checked original: every ``¥`` is a printed minus."""
    lines = pages("CRPT-105hrpt149.pdf")[0].text.splitlines()
    budget = lines.index("Estimated Budget Authority ......................................")
    assert lines[budget + 1 : budget + 7] == ["-772", "-977", "-1,226", "-1,221", "-1,109", "-1,095"]
    proposed = lines.index("Proposed Changes:")
    assert lines[proposed + 2 : proposed + 4] == ["0", "-136"]  # zero cell untouched
    section8 = lines.index("Spending Under Current Law: 1")
    assert lines[section8 + 2 : section8 + 4] == ["3,550", "10,286"]  # positive cells untouched
    assert "¥" not in "\n".join(lines)


def test_the_raw_spans_keep_the_literal_glyph_and_the_issue_names_rule_and_count() -> None:
    result = pages("CRPT-105hrpt149.pdf")[0]
    native = result.content.observations[0]
    spans = [s["text"] for b in native.raw["blocks"] for line in b.get("lines", []) for s in line["spans"]]
    assert sum(text.count("¥") for text in spans) == 56
    assert issues(result, "font-glyph-mapped") == ["gpo-sdd-minus: BGsddV01 '¥' -> '-' x56"]


@pytest.mark.parametrize(
    ("fixture", "page", "expected_line", "messages"),
    [
        ("CRPT-107hrpt66.pdf", 0, None, ["gpo-sdd-minus: BGsddV01 '¥' -> '-' x6"]),
        (
            "CRPT-106hrpt436-pt1.pdf",
            0,
            "[subparagraph (B)] subparagraphs (B), (C), and (D).",
            ["gpo-sdd-bold-bracket: BGsddV01 '¿' -> ']' x2", "gpo-sdd-bold-bracket: BGsddV01 'ø' -> '[' x2"],
        ),
        ("CRPT-106hrpt436-pt1.pdf", 1, "○", ["gpo-sdd-end-mark: BGsddV01 'Æ' -> '○' x1"]),
        (
            "CHRG-111hhrg48030.pdf",
            0,
            "1 http://science.house.gov/publications/hearings_markups_details.aspx?NewsID=2134",
            ["gpo-sdd-underscore: BGsddV01 '¥' -> '_' x2"],
        ),
        ("CHRG-109hhrg28627.pdf", 0, None, ["gpo-sdd-underscore: BGsddV01 '¥' -> '_' x13"]),
        (
            "CRPT-105hrpt149.pdf",
            1,
            None,
            ["gpo-sdd-italic-bracket: BGsddV01 'ƒ' -> '[' x4", "gpo-sdd-italic-bracket: BGsddV01 '≈' -> ']' x1"],
        ),
        ("CRPT-106hrpt479.pdf", 0, None, ["gpo-sdd-plus: BGsddV01 '∂' -> '+' x1"]),
        ("CHRG-109hhrg20735.pdf", 0, None, ["gpo-sdd-fraction: BGsddV01 'd' -> '¾' x2"]),
        (
            "CHRG-109hhrg20735.pdf",
            1,
            "Our budget is still about ⅔ to ⅓ weighted toward energy efficiency",
            ["gpo-sdd-fraction: AGsddV01 'B' -> '⅓' x1", "gpo-sdd-fraction: BGsddV01 'o' -> '⅔' x1"],
        ),
        ("CHRG-116hhrg36188.pdf", 0, None, ["gpo-sdd-sub-bullet: BGsddV01 '»' -> '◦' x5"]),
        ("CHRG-116hhrg36188.pdf", 1, None, ["gpo-sdd-ligature: CGsddV01 '#' -> 'æ' x1"]),
        ("CHRG-116hhrg35231.pdf", 0, None, ["gpo-sdd-euro: CGsddV01 'Ö' -> '€' x1"]),
        ("CHRG-110hhrg34040.pdf", 0, None, ["gpo-sdd-euro: CGsddV01 '÷' -> '€' x3"]),
        ("CHRG-111hhrg50914.pdf", 0, None, ["gpo-sdd-ornament: AGsddV01 '(' -> '' x1"]),
    ],
)
def test_each_table_entry_maps_on_its_real_page(fixture, page, expected_line, messages) -> None:
    result = pages(fixture)[page]
    if expected_line is not None:
        assert expected_line in result.text.splitlines()
    assert issues(result, "font-glyph-mapped") == messages
    assert issues(result, "font-glyph-unresolved") == []


def test_the_hearing_cover_ornament_is_dropped_and_the_raw_span_keeps_it() -> None:
    """CHRG-111hhrg50914 p1: AGsddV01 ``(`` draws the cover seal; it carries no text and is removed."""
    result = pages("CHRG-111hhrg50914.pdf")[0]
    lines = result.text.splitlines()
    committee = lines.index("Printed for the use of the Committee on Foreign Affairs")
    assert lines[committee + 1] == "Available via the World Wide Web: http://www.foreignaffairs.house.gov/"
    native = result.content.observations[0]
    spans = [s for b in native.raw["blocks"] for line in b.get("lines", []) for s in line["spans"]]
    assert [s["text"] for s in spans if s["font"] == "AGsddV01"] == ["("]


def test_every_table_entry_has_a_fixture_page() -> None:
    """A table row added without a real page fails here."""
    seen = set()
    for fixture in FIXTURES.glob("*.pdf"):
        for result in pages(fixture.name):
            for o in result.content.observations:
                tally: Counter = Counter()
                for block in o.raw["blocks"]:
                    for line in block.get("lines", ()):
                        map_line(line["spans"], tally)
                seen |= {(font, original) for font, original, _, _ in tally}
    assert seen == {(font, char) for font, table in FONT_GLYPHS.items() for char in table}


@pytest.mark.parametrize(
    ("fixture", "glyph", "count"), [("CRPT-106hrpt478.pdf", "Ø", 12), ("BILLS-117HR6448RH-RCP117-65.pdf", "◊", 1)]
)
def test_unresolved_glyphs_stay_as_extracted_and_are_flagged(fixture, glyph, count) -> None:
    result = pages(fixture)[0]
    assert result.text.count(glyph) == count
    assert issues(result, "font-glyph-unresolved") == [f"gpo-sdd-unresolved: BGsddV01 {glyph!r} -> 'kept' x{count}"]


def test_a_yen_from_any_other_font_passes_through() -> None:
    """CRECB-1989-pt4-10-1 p17: an OCR text layer in Times-Roman reads a printed 2½ as ``2¥2``."""
    result = pages("CRECB-1989-pt4-10-1.pdf")[0]
    assert "2¥2 hours longer, is going to be some-" in result.text.splitlines()
    assert result.content.observations[0].issues == ()


#: Reviewed BGsddV01 ``¥`` decisions from the 414 retained GPO PDFs that carry a GPO symbol font: every one
#: with both neighbours alphanumeric or ``/`` (read from the line; identifier, exponent and arithmetic lines
#: rendered) plus the URL edges and minus controls rendered on their own (fixture README). Each keeps the
#: measured size and baseline of the ``¥`` span and its neighbours. The printed character is not derived
#: from the rule under test.
DECISIONS = json.loads((FIXTURES / "yen_decisions.json").read_text(encoding="utf-8"))


def _spans(case) -> list[dict]:
    """The ``¥`` span and its neighbours as PyMuPDF reports them, text split at the ``¥``."""
    line, index = case["line"], case["index"]
    parts = [
        (case["before"], line[:index]),
        (case["yen"] | {"font": "BGsddV01"}, "¥"),
        (case["after"], line[index + 1 :]),
    ]
    return [
        {"font": span["font"], "size": span["size"], "origin": (0.0, span["origin_y"]), "text": text}
        for span, text in parts
        if span is not None and text
    ]


def test_the_underscore_rule_agrees_with_every_reviewed_decision() -> None:
    wrong = []
    for case in DECISIONS:
        got = map_line(_spans(case), Counter())[case["index"]]
        if got != case["printed"]:
            wrong.append((case["package"], case["page"], case["line"], got, case["printed"]))
    assert wrong == []
    assert Counter(case["printed"] for case in DECISIONS) == {"_": 182, "-": 20}


def test_a_letter_minus_letter_at_text_size_stays_a_minus() -> None:
    """The underscore is read from GPO's drawing (small, below the baseline), never from the letters around it."""
    text = {"font": "Times-Roman", "size": 8.0, "origin": (0.0, 100.0)}
    line = [
        text | {"text": "A"},
        {"font": "BGsddV01", "size": 8.0, "origin": (0.0, 100.0), "text": "¥"},
        text | {"text": "B"},
    ]
    assert map_line(line, Counter()) == "A-B"
    lowered = {"font": "BGsddV01", "size": 5.7, "origin": (0.0, 101.14), "text": "¥"}
    assert map_line([line[0], lowered, line[2]], Counter()) == "A_B"
    raised = lowered | {"origin": (0.0, 97.6)}  # an exponent: small but above the baseline
    assert map_line([line[0], raised, line[2]], Counter()) == "A-B"


def test_the_ordinary_consumer_keeps_the_mapping_record() -> None:
    """``rendition_text`` is how hosts read a PDF: the minus reaches its text and the record names each
    mapping's page, original, replacement and rule, from the retained spans."""
    body = rendition_text((FIXTURES / "CRPT-105hrpt149.pdf").read_bytes(), rendition="pdf")
    assert "-772" in body.text.splitlines() and "¥" not in body.text
    assert body.record.font_glyphs == (
        FontGlyphCount(1, "BGsddV01", "¥", "-", "gpo-sdd-minus", 56),
        FontGlyphCount(2, "BGsddV01", "ƒ", "[", "gpo-sdd-italic-bracket", 4),
        FontGlyphCount(2, "BGsddV01", "≈", "]", "gpo-sdd-italic-bracket", 1),
    )


def test_a_pdf_without_a_gpo_symbol_font_has_an_empty_record() -> None:
    body = rendition_text((FIXTURES / "CRECB-1989-pt4-10-1.pdf").read_bytes(), rendition="pdf")
    assert body.record.font_glyphs == ()


# ---------------------------------------------------------------------------
# ss-iidu: codes a simple font draws but its ToUnicode map omits.
# ---------------------------------------------------------------------------


def test_a_code_missing_from_the_unicode_map_is_flagged_on_its_line() -> None:
    """House hearing advocacy submission 72a970b3 p1: Calibri's map skips 0x23, the "ti" ligature, so
    MuPDF emits the code itself: "Pa#ents", "Nego#ate"."""
    first = pages("advocacy-72a970b3.pdf")[0]
    flagged = issues(first, "unmapped-glyph-code")
    assert flagged == ["line 2: Calibri code 0x23 has no Unicode map entry; extracted as '#'"]
    native = first.content.observations[0]
    assert native.blocks[2].text.startswith("Subject: Pa#ents and Employers Agree")
    assert [i.box for i in native.issues if i.code == "unmapped-glyph-code"] == [native.blocks[2].box]


def test_a_real_hash_from_a_font_without_a_unicode_map_is_not_flagged() -> None:
    """Page 3 of the same object prints ``###`` in Helvetica (MacRomanEncoding, no ToUnicode)."""
    third = pages("advocacy-72a970b3.pdf")[1]
    assert "###" in third.text.splitlines()
    assert issues(third, "unmapped-glyph-code") == []


def test_gpo_symbol_fonts_raise_no_unmapped_code_issue() -> None:
    for fixture in FIXTURES.glob("[BC]*.pdf"):
        for result in pages(fixture.name):
            assert issues(result, "unmapped-glyph-code") == [], fixture.name


def _helvetica_page(*, encoding: str | None = None, to_unicode: bytes | None = b"", differences: str | None = None):
    """A one-line "AB#" Helvetica page whose font gets an explicit width table and the given ToUnicode
    stream (``None`` points ToUnicode at a non-stream object) and ``/Differences`` array (indirect)."""
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "AB#", fontname="helv")
    font = page.get_fonts()[0][0]
    target = document.get_new_xref()
    document.update_object(target, "<<>>" if to_unicode is not None else "null")
    if to_unicode is not None:
        document.update_stream(target, to_unicode)
    if differences is not None:
        array = document.get_new_xref()
        document.update_object(array, differences)
        encoding = f"<</Type/Encoding/Differences {array} 0 R>>"
    document.xref_set_key(font, "Encoding", encoding or "null")
    document.xref_set_key(font, "ToUnicode", f"{target} 0 R")
    document.xref_set_key(font, "FirstChar", "32")
    document.xref_set_key(font, "LastChar", "70")
    document.xref_set_key(font, "Widths", "[" + " ".join(["500"] * 39) + "]")
    return next(DocumentExtractor(NativeText()).extract(document.tobytes(), media_type="application/pdf"))


AB_MAP = b"2 beginbfchar\n<41> <0041>\n<42> <0042>\nendbfchar"


def test_an_indirect_differences_array_is_followed() -> None:
    """``/Differences`` may be an indirect array; a code it names is resolved, not flagged."""
    named = _helvetica_page(to_unicode=AB_MAP, differences="[35 /numbersign]")
    assert named.text == "AB#"
    assert issues(named, "unmapped-glyph-code") == [] and issues(named, "unmapped-glyph-check-skipped") == []
    unnamed = _helvetica_page(to_unicode=AB_MAP, differences="[65 /A /B]")
    assert issues(unnamed, "unmapped-glyph-code") == [
        "line 0: Helvetica code 0x23 has no Unicode map entry; extracted as '#'"
    ]


def test_a_tounicode_reference_to_a_non_stream_is_a_font_without_a_map() -> None:
    result = _helvetica_page(to_unicode=None)
    assert result.text == "AB#"
    assert [issue.code for o in result.content.observations for issue in o.issues] == []


def test_an_unreadable_unicode_map_skips_the_check_and_keeps_the_text() -> None:
    """Detection is advisory: a malformed map (odd-length hex target) fails open and is flagged."""
    result = _helvetica_page(to_unicode=b"1 beginbfchar\n<41> <004>\nendbfchar")
    assert result.text == "@B#"  # MuPDF's own reading of the odd target <004>, unchanged by the check
    assert issues(result, "unmapped-glyph-check-skipped") == ["Helvetica: font dictionary or Unicode map unreadable"]
    assert issues(result, "unmapped-glyph-code") == []


@pytest.mark.parametrize("error", [OverflowError, IndexError, "FzErrorBase"])
def test_any_font_read_failure_skips_the_check_and_keeps_the_text(monkeypatch, error) -> None:
    """Every error a malformed font can raise while read fails open, MuPDF's own included."""
    from pymupdf.mupdf import FzErrorBase

    from spicy_docs.extraction import font_glyphs

    raised = FzErrorBase if error == "FzErrorBase" else error

    def fails(document, xref):
        raise raised.__new__(raised)

    monkeypatch.setattr(font_glyphs, "unmapped_codes", fails)
    result = pages("advocacy-72a970b3.pdf")[0]
    assert "Calibri: font dictionary or Unicode map unreadable" in issues(result, "unmapped-glyph-check-skipped")
    assert issues(result, "unmapped-glyph-code") == []


class _Reader:
    """A fake ImageBackend: records each crop and reads it as one line."""

    def __init__(self):
        self.images = []

    def recognize(self, image):
        from spicy_docs.extraction import Box, Recognition, TextBlock

        self.images.append(image)
        text = "Subject: Patients and Employers Agree: Congress Must Allow Medicare to Negotiate for All Americans"
        return Recognition(text, {"backend": "fake"}, {}, (TextBlock(text, Box()),))


def test_unmapped_glyph_lines_are_routed_to_one_region_grown_over_the_line_they_touch() -> None:
    """72a970b3 p1: the flagged subject line's crop touches its wrapped 'Americans', so both are read."""
    from spicy_docs.extraction import NativeWithRegions

    backend = _Reader()
    source = (FIXTURES / "advocacy-72a970b3.pdf").read_bytes()
    first, third = DocumentExtractor(NativeWithRegions(backend, unmapped_glyphs=True)).extract(
        source, media_type="application/pdf"
    )
    assert [o.id for o in first.content.observations] == ["native", "region-1"]
    native, region = first.content.observations
    assert region.inspected_region.contains(native.blocks[2].box)
    assert region.inspected_region.contains(native.blocks[3].box)
    assert not region.inspected_region.intersects(native.blocks[4].box)
    lines = first.text.splitlines()
    assert "Pa#ents" not in first.text and "Americans" not in lines
    assert lines[2].startswith("Subject: Patients and Employers Agree")
    assert [o.id for o in third.content.observations] == ["native"] and len(backend.images) == 1


def test_routing_is_opt_in_and_defaults_to_the_stacks_docling_with_apple_vision() -> None:
    from spicy_docs.extraction import Docling, NativeWithRegions

    backend = _Reader()
    source = (FIXTURES / "advocacy-72a970b3.pdf").read_bytes()
    first = next(DocumentExtractor(NativeWithRegions(backend)).extract(source, media_type="application/pdf"))
    assert [o.id for o in first.content.observations] == ["native"] and backend.images == []
    default = NativeWithRegions(unmapped_glyphs=True).backend
    assert isinstance(default, Docling) and default.settings.ocr_engine == "ocrmac"


def test_repair_gpo_symbol_mojibake_repairs_section_dashes_and_bgsdd_tokens() -> None:
    from spicy_docs.extraction.font_glyphs import (
        repair_gpo_symbol_mojibake,
        repair_gpo_symbol_mojibake_with_rules,
    )

    sample = (
        "U.S. GOVERNMENT PUBLISHING OFFICE\n"
        "(a) IN GENERAL.ÑThe organization exempt under Æ 501(c)(3) and ÆÆ 101Ð105 "
        "(see H. Rept. 118Ð123, pp. 12 Ð 15) Ñ after review Ñ is amendedÑ\n"
        "STAT¥UNUSED at https://house.gov/hearings¥markups.aspx øomitted text¿ and ƒitalic note≈ "
        "for Medicare∂Choice (¥12.5 percent). Æ"
    )
    repaired, rules = repair_gpo_symbol_mojibake_with_rules(sample)
    assert repair_gpo_symbol_mojibake(sample) == repaired
    assert "§ 501(c)(3)" in repaired
    assert "§§ 101–105" in repaired
    assert "118–123, pp. 12 – 15" in repaired
    assert "IN GENERAL.—The" in repaired
    assert ") — after review — is amended—\n" in repaired
    assert "STAT_UNUSED" in repaired
    assert "hearings_markups.aspx" in repaired
    assert "[omitted text]" in repaired
    assert "[italic note]" in repaired
    assert "Medicare+Choice" in repaired
    assert "(-12.5 percent)" in repaired
    assert repaired.endswith(". ○")
    assert {"gpo_section_sign", "gpo_en_dash", "gpo_em_dash"} <= set(rules)


@pytest.mark.parametrize(
    "clean_foreign_or_currency_text",
    [
        "Ærø, Ðinh, Ñ",
        "Foreign names like Ærø, Ðinh, Ñ should not be modified.",
        "Nordic and Vietnamese witnesses: Søren Jørgensen from Ærø, Bjørn Æthelred, and Nguyễn Ðinh Ðức.",
        "Spanish terms: Señor Muñoz from ESPAÑA, el Niño in Ñuble, and the Spanish letter Ñ.",
        "CURRICULUM VITÆ 2024 and shares closed at ¥208.50 (US$29.90) with ≈ 30 percent growth.",
    ],
)
def test_repair_gpo_symbol_mojibake_has_zero_false_positives_on_nordic_and_foreign_names(
    clean_foreign_or_currency_text: str,
) -> None:
    from spicy_docs.extraction.font_glyphs import repair_gpo_symbol_mojibake_with_rules

    repaired, rules = repair_gpo_symbol_mojibake_with_rules(clean_foreign_or_currency_text, is_gpo=True)
    assert repaired == clean_foreign_or_currency_text
    assert rules == ()
