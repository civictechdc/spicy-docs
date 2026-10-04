"""Native law sections keep their own identities and never borrow enrolled text."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest
from lxml import etree

from spicy_docs.schemas.law_tables import shape_law
from spicy_docs.schemas.tables import TableContractError
from spicy_docs.sources.govinfo.uslm import (
    PublicLawSelection,
    UslmSourceError,
    public_law_xml_locator,
)

FIXTURES = Path(__file__).parent / "fixtures"
NS = "http://schemas.gpo.gov/xml/uslm"
SELECTION = PublicLawSelection(119, "public", 1)


def read(body, selection=SELECTION):
    return importlib.import_module("spicy_docs.sources.govinfo.law_text").read_law_sections(
        body,
        selection=selection,
        final_url=public_law_xml_locator(selection),
    )


def law(main):
    return (
        f'<pLaw xmlns="{NS}" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<meta><dc:title>Public Law 119–1</dc:title><congress>119</congress>"
        "<publicPrivate>public</publicPrivate><docNumber>1</docNumber>"
        "<citableAs>Public Law 119–1</citableAs></meta><main>" + main + "</main></pLaw>"
    ).encode()


@pytest.mark.parametrize("kind,number,count", [("public", 1, 3), ("private", 1, 1), ("private", 2, 2)])
def test_real_public_and_private_laws_have_native_section_rows(kind, number, count):
    code = "publ" if kind == "public" else "pvtl"
    body = (FIXTURES / f"uslm/plaw-119{code}{number}.xml").read_bytes()
    document = read(body, PublicLawSelection(119, kind, number))
    assert document.metadata.public_private == kind
    assert len(document.sections) == count
    assert [section.seq for section in document.sections] == list(range(count))
    assert document.sections[0].publisher_identifier == f"/us/{'pl' if kind == 'public' else 'pvtl'}/119/{number}/s1"
    assert all(section.body and not section.is_quoted for section in document.sections)
    assert "BILLS-" not in document.source_sha256
    tree = etree.fromstring(body)
    assert all(len(tree.xpath(section.native_path)) == 1 for section in document.sections)


def test_wrong_native_identity_and_challenge_body_refuse():
    with pytest.raises(UslmSourceError):
        read(law("<section><content>Text</content></section>"), PublicLawSelection(118, "public", 1))
    with pytest.raises(UslmSourceError):
        read(b"<html><body>Access denied</body></html>")


def test_mixed_inline_and_block_text_preserve_word_and_paragraph_boundaries():
    section = read(
        law(
            '<section id="s"><num value="1">SEC. 1.</num><heading>Title</heading>'
            "<content>pre<i>fix</i> &amp; tail.</content><p>Second paragraph.</p></section>"
        )
    ).sections[0]
    assert section.body == "prefix & tail.\nSecond paragraph."
    assert (section.section_number, section.section_number_value, section.heading) == ("SEC. 1.", "1", "Title")


def test_nested_quoted_sections_own_text_once_and_parent_keeps_tail():
    document = read(
        law(
            '<section id="outer" identifier="/outer"><num>1</num><heading>Parent</heading>'
            '<content>Insert:<quotedContent><section id="inner" identifier="/inner"><num>2</num>'
            "<heading>Child</heading><content>Nested text.</content></section> after nested."
            "</quotedContent> Parent tail.</content></section>"
        )
    )
    outer, inner = document.sections
    assert (outer.parent_seq, inner.parent_seq, outer.is_quoted, inner.is_quoted) == (None, 0, False, True)
    assert "Nested text." not in outer.body and "Nested text." == inner.body
    assert "after nested." in outer.body and "Parent tail." in outer.body
    assert sum(s.body.count("Nested text.") for s in document.sections) == 1


def test_missing_duplicate_labels_and_ids_keep_distinct_native_positions():
    sections = read(
        law(
            '<section id="same" identifier="/same"><num value="1">1</num><content>A</content></section>'
            '<section id="same" identifier="/same"><num value="1">1</num><content>B</content></section>'
            "<section><content>C</content></section>"
        )
    ).sections
    assert [s.body for s in sections] == ["A", "B", "C"]
    assert len({s.native_path for s in sections}) == 3
    assert "duplicate_id" in sections[0].issues and "duplicate_identifier" in sections[1].issues
    assert "duplicate_number" in sections[0].issues
    assert "missing_number" in sections[2].issues and "missing_id" in sections[2].issues


def test_hierarchy_and_namespaced_paths_are_not_derived_from_repeated_labels():
    body = law(
        "<division><num>A</num><heading>First</heading><section><num>1</num><content>A</content></section>"
        "</division><division><num>B</num><heading>Second</heading><section><num>1</num>"
        "<content>B</content></section></division>"
    )
    # A legitimate alternate prefix must not change the recognized USLM structures.
    root = etree.fromstring(body)
    prefixed = etree.Element(f"{{{NS}}}pLaw", nsmap={"u": NS, "dc": "http://purl.org/dc/elements/1.1/"})
    prefixed.extend(root)
    document = read(etree.tostring(prefixed))
    assert [s.body for s in document.sections] == ["A", "B"]
    assert [s.hierarchy[-1]["number"] for s in document.sections] == ["A", "B"]
    assert all(len(prefixed.xpath(s.native_path)) == 1 for s in document.sections)


def test_unknown_markup_keeps_text_and_reports_unknown_structure():
    section = read(law("<section><content>Known <novel>unknown</novel> tail.</content></section>")).sections[0]
    assert section.body == "Known unknown tail."
    assert "unknown_element:novel" in section.issues


def test_sectionless_nonempty_main_and_wrong_url_refuse():
    with pytest.raises(UslmSourceError, match="no native section"):
        read(law("<content>Unsupported layout.</content>"))
    reader = importlib.import_module("spicy_docs.sources.govinfo.law_text").read_law_sections
    body = law("<section><content>Text</content></section>")
    with pytest.raises(UslmSourceError):
        reader(body, selection=SELECTION, final_url=public_law_xml_locator(PublicLawSelection(119, "private", 1)))
    with pytest.raises(UslmSourceError):
        reader(body, selection=SELECTION, final_url=public_law_xml_locator(SELECTION), max_bytes=len(body) - 1)


def test_nested_nonquoted_sections_and_repeated_fields_are_not_inferred():
    document = read(
        law(
            "<level><num>A</num><heading>Division</heading><subdivision><section>"
            "<num>1</num><num>1a</num><heading>First</heading><heading>Second</heading>"
            "<content>Parent</content><section><num>2</num><content>Child</content></section>"
            "Tail</section></subdivision></level>"
        )
    )
    parent, child = document.sections
    assert not parent.is_quoted and not child.is_quoted and child.parent_seq == 0
    assert parent.body == "Parent\nTail" and child.body == "Child"
    assert parent.section_number == "1\n1a" and parent.section_number_value is None
    assert parent.heading == "First\nSecond"
    assert "multiple_number_elements" in parent.issues and "multiple_heading_elements" in parent.issues
    assert [a["element"] for a in parent.hierarchy] == ["level", "subdivision"]


def test_foreign_namespace_names_do_not_masquerade_as_native_sections():
    body = law(
        '<section xmlns:x="urn:foreign"><content>A<x:section>B</x:section>C</content>'
        "<x:quotedContent>D</x:quotedContent></section>"
    )
    document = read(body)
    assert len(document.sections) == 1 and document.sections[0].body == "ABC\nD"
    assert "unknown_element:x:section" in document.sections[0].issues
    assert "contains_quoted_content" not in document.sections[0].issues


def test_xhtml_table_cells_have_boundaries_without_splitting_inline_words():
    # PLAW-113publ79 uses XHTML th/td cells for its coverage/premium table.
    document = read(
        law(
            '<section><content><table xmlns="http://www.w3.org/1999/xhtml"><tr>'
            "<th>Coverage Level</th><th>Premium per Cwt.</th></tr><tr>"
            "<td>$4.50</td><td>$0.010</td></tr></table>pre<i>fix</i></content></section>"
        )
    )
    assert document.sections[0].body == "Coverage Level\nPremium per Cwt.\n$4.50\n$0.010\nprefix"
    assert "table_structure_rendered_as_text" in document.sections[0].issues


def test_law_text_parent_state_distinguishes_no_attempt_success_and_refusal():
    record = json.loads((FIXTURES / "listings/congress-law-119-1.json").read_text())
    entry = record["laws"][0]
    plain = shape_law(record, entry)
    assert plain["law_text_outcome"] == "not_requested" and plain["law_section_count"] is None
    reader = importlib.import_module("spicy_docs.sources.govinfo.law_text").LAW_TEXT_READER_VERSION
    parsed = shape_law(
        record,
        entry,
        law_text_outcome="parsed",
        law_text_reader_version=reader,
        law_section_count=3,
        law_body_remainder="",
        law_text_issues=("native_sections_with_main_remainder",),
    )
    assert parsed["law_section_count"] == "3" and parsed["law_text_reason"] is None
    refused = shape_law(
        record,
        entry,
        law_text_outcome="refused",
        law_text_reader_version=reader,
        law_text_reason="unsupported_law_structure",
    )
    assert refused["law_section_count"] is None
    with pytest.raises(TableContractError):
        shape_law(record, entry, law_text_outcome="parsed")


def test_law_text_url_retains_actual_capture_url_and_is_not_inferred():
    record = json.loads((FIXTURES / "listings/congress-law-119-1.json").read_text())
    entry = record["laws"][0]
    assert shape_law(record, entry)["law_text_url"] is None
    url = public_law_xml_locator(SELECTION)
    for outcome in ("parsed", "refused"):
        fields = {"law_text_outcome": outcome, "law_text_reader_version": "law-sections-uslm-v1"}
        if outcome == "parsed":
            fields.update(law_section_count=3, law_body_remainder="", law_text_issues=())
        else:
            fields.update(law_text_reason="unsupported_law_structure")
        row = shape_law(record, entry, law_text_url=url, **fields)
        assert row["law_text_url"] == url and row["url"] == record["url"]
        assert shape_law(record, entry, **fields)["law_text_url"] is None
        for invalid in (
            0,
            "",
            "/relative.xml",
            "file:///tmp/law.xml",
            "https://",
            "https://user:key@example.test/a",
            "https://example.test/a\n",
        ):
            with pytest.raises(TableContractError):
                shape_law(record, entry, law_text_url=invalid, **fields)
    with pytest.raises(TableContractError):
        shape_law(record, entry, law_text_url=url)


def test_main_remainder_retains_unsectioned_blocks_and_tails_without_section_text():
    document = read(
        law(
            "<enactingFormula>Be it enacted.</enactingFormula><division><num>A</num>"
            "<heading>Division heading</heading><appropriations><heading>Agency</heading>"
            "<content>Unsectioned appropriation.</content></appropriations>"
            "<section><num>1</num><heading>Section heading</heading><content>Section text.</content>"
            "</section>Outside tail.</division>"
        )
    )
    assert (
        document.unsectioned_body
        == "Be it enacted.\nA\nDivision heading\nAgency\nUnsectioned appropriation.\nOutside tail."
    )
    assert document.sections[0].body == "Section text."
    assert "native_sections_with_main_remainder" in document.issues


def test_section_shaper_binds_law_identity_digest_and_declared_columns():
    from spicy_docs.schemas.law_tables import LAW_SECTIONS, shape_law_section

    document = read(law('<section id="s"><num>1</num><content>Body</content></section>'))
    row = shape_law_section(document.sections[0], document=document, observed_at="2026-10-02T00:00:00Z")
    assert row["law_id"] == "119-public-1" and row["seq"] == "0"
    assert row["source_sha256"] == document.source_sha256
    assert row["body"] == "Body" and row["is_quoted"] == "false"
    assert set(row) == set(LAW_SECTIONS.columns)


# ---------------------------------------------------------------------------
# PLAW-119publ77: margin notes beside the enacted words, inline amending actions, a page break inside a sentence.
# ---------------------------------------------------------------------------

PLAW_119_77 = (FIXTURES / "uslm/plaw-119publ77.xml").read_bytes()
AMENDING_CLAUSE = (
    "Section 205(r) of the Social Security Act (42 U.S.C. 405(r)), as amended by section 801(a)(7) of title VIII of "
    "division FF of the Consolidated Appropriations Act, 2021 (Public Law 116–260), is amended by striking "
    "paragraph (11) and inserting the following:"
)


def test_margin_notes_are_print_furniture_and_amending_actions_stay_inside_the_sentence():
    """The four USLM <sidenote> notes of P.L. 119-77 are not the law's words; the amending clause is one source line."""
    document = read(PLAW_119_77, PublicLawSelection(119, "public", 77))
    short_title, section_2 = document.sections
    lines = [line for section in document.sections for line in section.body.split("\n")]
    for note in ("42 USC 1305 note.", "Contracts.", "Notification.", "42 USC 405 note."):
        assert note not in lines
    assert AMENDING_CLAUSE in lines
    # The "Contracts." note sits between two sentences of quoted paragraph (11): removing it leaves the sentences.
    assert "with such agency. The Commissioner of Social Security and the agency" in section_2.body
    remainder = document.unsectioned_body.split("\n")
    for note in ("Feb. 10, 2026", "[S. 269]", "Ending Improper Payments to Deceased People Act."):
        assert note not in remainder
    assert "print_furniture_excluded:sidenote" in short_title.issues
    assert "print_furniture_excluded:sidenote" in section_2.issues
    assert "print_furniture_excluded:sidenote" in document.issues
    assert "print_furniture_excluded:page" in section_2.issues
    assert "contains_quoted_content" in section_2.issues


def test_a_sidenote_before_the_heading_and_inside_quoted_content_is_excluded_without_gluing_words():
    document = read(
        law(
            '<section id="s"><num value="1">SEC. 1.</num><sidenote><p>42 USC 1 note.</p></sidenote>'
            "<heading>Title</heading><content>alpha<sidenote><p>Contracts.</p></sidenote> beta "
            "<quotedContent><paragraph><num>(1)</num><content>gamma. <sidenote><p>Note.</p></sidenote>delta."
            "</content></paragraph></quotedContent></content></section>"
        )
    )
    section = document.sections[0]
    assert section.body == "alpha beta\n(1)\ngamma. delta."
    assert section.heading == "Title"
    assert "print_furniture_excluded:sidenote" in section.issues


def test_an_amending_action_inside_quoted_text_or_beside_emphasis_breaks_no_line():
    section = read(
        law(
            '<section><content>by <amendingAction type="delete">striking</amendingAction> “<quotedText>is '
            '<amendingAction type="amend">amended</amendingAction></quotedText>” and <i>so</i> on.</content>'
            "</section>"
        )
    ).sections[0]
    assert section.body == "by striking “is amended” and so on."
    assert not any(issue.startswith("unknown_element") for issue in section.issues)


def test_a_newline_the_publisher_wrote_around_a_page_break_stays_a_line_break():
    """The whitespace policy: the publisher's own whitespace is kept, neither collapsed nor invented.

    P.L. 119-77 breaks "the end of subparagraph (B)" at a page turn with a literal newline after the <page>
    element, so the body shows that break; the page number itself contributes no text and is flagged. Where the
    publisher wrote a space on both sides of the furniture, both spaces stay: the reader does not re-flow text.
    """
    section = read(
        law(
            '<section><content>the end of <page identifier="/us/stat/140/746">140 STAT. 746</page>\n'
            "subparagraph (B) and</content></section>"
        )
    ).sections[0]
    assert section.body == "the end of\nsubparagraph (B) and"
    assert "print_furniture_excluded:page" in section.issues
    spaced = read(law("<section><content>the end of <page>140 STAT. 746</page> subparagraph (B)</content></section>"))
    assert spaced.sections[0].body == "the end of  subparagraph (B)"


def test_the_reader_version_names_the_margin_note_rule():
    assert (
        importlib.import_module("spicy_docs.sources.govinfo.law_text").LAW_TEXT_READER_VERSION == "law-sections-uslm-v2"
    )
