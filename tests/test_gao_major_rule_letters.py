"""A GAO major-rule report's letter states its agency, RINs and Federal Register citations in its opening paragraph.

Every page here is cut from the 2026-10-04 captures of the reports' product pages (``tests/fixtures/
gao_major_rule_letters/``, provenance in its README); each expected value was read by hand from the raw letter
(``letters-2026-10-04/validation*/handcheck.json``, ``early-2026-10-04/handcheck/`` and
``all-rules-2026-10-04/handcheck/`` in the corpus).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spicy_docs.schemas.tables import digest
from spicy_docs.sources.gao.decision_pages import decision_paragraphs
from spicy_docs.sources.gao.major_rule_letters import (
    LETTER_RULE,
    PAGE_LETTER,
    PDF_LETTER,
    STATED,
    STATUSES,
    GaoMajorRuleLetterError,
    LetterField,
    read_letter_text,
    read_page_letter,
    read_pdf_letter,
)

LETTERS = Path(__file__).parent / "fixtures" / "gao_major_rule_letters"
CMS = "Department of Health and Human Services, Centers for Medicare and Medicaid Services (CMS)"


def cited(letter) -> tuple[str, ...]:
    return tuple(value.value for value in letter.federal_register.values)


def page(name: str, product_id: str | None = None):
    """A cut page's letter; the listing's number for these reports is the product id in capitals."""
    product_id = product_id or name
    return read_page_letter(
        (LETTERS / f"{name}.html").read_bytes(), product_id=product_id, product_number=product_id.upper()
    )


@pytest.mark.parametrize(
    ("name", "agency", "rins", "citation"),
    [
        (
            "ogc-99-12",
            (
                "Department of the Treasury, Internal Revenue Service; Department of Labor, Pension and Welfare Benefits "
                "Administration; and the Department of Health and Human Services, Health Care Financing Administration"
            ),
            ("1545-AV52", "1210-AA63", "0938-AI17"),
            "63-57546",
        ),
        ("gao-01-300r", "Federal Communications Commission (FCC)", (), "66-2322"),
        ("gao-02-578r", "Department of Agriculture, Commodity Credit Corporation (CCC)", ("0560-AG20",), "67-12446"),
        (
            "gao-03-359r",
            "Department of Health and Human Services, Center for Medicare and Medicaid Services (CMS)",
            ("0938-AJ97",),
            "67-76684",
        ),
        (
            "gao-04-193r",
            "Department of Health and Human Services, Food and Drug Administration (FDA)",
            ("0910-AC40",),
            "68-58894",
        ),
        ("gao-05-314r", CMS, ("0938-AN08",), "70-4194"),
        ("b-329681", CMS, ("0938-AS72",), "82-55370"),
        (
            "b-333023",
            "Department of the Treasury, Internal Revenue Service (IRS)",
            ("1545-BP21", "1545-BP22"),
            "85-71998",
        ),
        (
            "b-334189",
            "Department of Health and Human Services, Centers for Disease Control and Prevention (CDC)",
            ("0920-ZA38",),
            "87-20405",
        ),
        ("b-336427", "Securities and Exchange Commission (SEC)", ("3235-AN26",), "89-47688"),
        (
            "b-338364",
            (
                "Department of the Treasury, Office of the Comptroller of the Currency (OCC), the Board of Governors of the "
                "Federal Reserve System (FRB), and the Federal Deposit Insurance Corporation (collectively, the Agencies)"
            ),
            ("1557-AF33", "7100-AH08", "3064-AG17"),
            "91-22973",
        ),
        ("b-338665", "Department of Homeland Security (DHS)", ("1615-AD19",), "91-51924"),
        (
            "b-335090",
            "Department of Labor, Employee Benefits Security Administration (DOL)",
            ("1210-AB97",),
            "88-11793",
        ),
        ("gao-09-211r", CMS, ("0938-AP17", "0938-AL80", "0938-AH17"), "73-68502"),
        (
            "b-338079",
            (
                "U.S. Department of Agriculture, Farm Service Agency and Commodity Credit Corporation (collectively, the "
                "Agencies)"
            ),
            ("0560-AI83",),
            "91-1043",
        ),
        (
            "gao-14-201r",
            "Department ofHealth and Human Services, Centers for Medicare & Medicaid Services (CMS)",
            ("0938-AR57",),
            "78-64951",
        ),
        (
            "gao-11-246r",
            "Department of Health and Human Services, Centers for Medicare & Medicaid Services (CMS)",
            ("0938-AP82", "0938-AP80"),
            None,
        ),
        ("b-336186", "Securities and Exchange Commission (SEC or the Commission)", ("3235-AM87",), "89-21668"),
        ("b-329093", "Department of Education (Education)", ("1810-AB25",), "82-22419"),
        (
            "gao-13-595r",
            (
                "Department of Homeland Security (DHS) and Department of Labor (DOL), Employment and Training "
                "Administration (the Departments)"
            ),
            ("1615-AC02", "1205-AB69"),
            "78-24047",
        ),
        ("b-338090", "Department of the Treasury, Internal Revenue Service (IRS)", ("1545-BR30",), "91-5160"),
        (
            "ogc-99-44",
            "Department of Health and Human Services, Administration for Children and Families (ACF)",
            ("0970-AB77",),
            "64-17720",
        ),
        (
            "ogc-97-39",
            (
                "Department of Treasury, Internal Revenue Service; Department of Labor, Pension and Welfare Benefits "
                "Administration; and the Department of Health and Human Services, Health Care Financing Administration "
                "(the Departments)"
            ),
            ("1545-AV05", "1210-AA54", "0938-AI08"),
            "62-16894",
        ),
        ("b-335463", "Environmental Protection Agency (EPA)", ("2060-AV45",), "88-46836"),
        ("ogc-98-65", "Securities and Exchange Commission (SEC)", (), "63-39505"),
        ("ogc-97-60", "Department of the Interior, Fish and Wildlife Service", ("1018-AE14",), "62-46420"),
        ("ogc-96-21", "Federal Communications Commission (FCC)", (), None),
        ("ogc-97-20", "Securities and Exchange Commission (SEC)", ("3235-AG42", "3235-AG77"), "62-6044"),
    ],
)
def test_the_opening_states_the_agency_the_rins_and_the_citation(name, agency, rins, citation):
    """A report on one rule states one citation: the list holds it alone."""
    letter = page(name)
    assert letter.source == PAGE_LETTER
    assert (letter.agency.value, tuple(value.value for value in letter.rins.values)) == (agency, rins)
    assert letter.rins.status == (STATED if rins else "not-stated")
    if citation is not None:
        assert cited(letter) == (citation,) and letter.federal_register.value == citation


FWS = "Department of the Interior, Fish and Wildlife Service"


@pytest.mark.parametrize(
    ("name", "agency", "rins", "citations"),
    [
        # Together: "They were published ... 61 Fed. Reg. 42979 and 61 Fed. Reg. 42970."; one RIN for both rules.
        (
            "ogc-96-47",
            "Department of Agriculture, Federal Crop Insurance Corporation",
            ("0563-AB11",),
            ("61-42979", "61-42970"),
        ),
        # "63 Fed. Reg. 40630 and 40632": a page alone; each title's own "(RIN: ...)".
        (
            "ogc-98-69",
            "Federal Crop Insurance Corporation (FCIC)",
            ("0563-AB68", "0563-AB67"),
            ("63-40630", "63-40632"),
        ),
        # "a major rule": a rule and a notice, "They were published ... 61 Fed. Reg. 59490 and 59717."
        (
            "ogc-97-9",
            "Department of Health and Human Services, Health Care Financing Administration (HCFA)",
            ("0938-AH40", "0938-AH41"),
            ("61-59490", "61-59717"),
        ),
        ("ogc-98-64", None, ("9000-AH59",), ("63-35719", "63-36120")),
        # One after another: "This latter rule was published in the Federal Register ... 62 Fed. Reg 51298."
        ("ogc-98-2", FWS, ("1018-AE14",), ("62-50660", "62-51298")),
        # "... the Department promulgated the rule establishing seasons and bag limits ... 61 Fed. Reg. 49637."
        ("ogc-96-48", FWS, ("1018-AD69",), ("61-49231", "61-49637")),
        # "major rules", two titles: "The quarantine rule was previously published ... 61 Fed. Reg. 52190."
        (
            "ogc-97-44",
            "Department of Agriculture, Animal and Plant Health Inspection Service (APHIS)",
            ("0579-AA83",),
            ("62-24746", "61-52190"),
        ),
        # In a list under "The rules are entitled:".
        (
            "ogc-99-38",
            "Department of Commerce, National Oceanic and Atmospheric Administration (NOAA)",
            ("0648-AM54", "0648-AK52", "0648-AK53", "0648-AK54"),
            ("64-14308", "64-14528", "64-14508", "64-14517"),
        ),
        # One rule "consisting of seven documents", listed; "They were published on April 8, 2016. 81 Fed. Reg.
        # 20,946; 21,002; ...". Its RIN stands in prose after the list, where the reader does not look.
        (
            "gao-16-610r",
            "Department of Labor, Employee Benefits Security Administration (EBSA)",
            (),
            ("81-20946", "81-21002", "81-21089", "81-21139", "81-21147", "81-21181", "81-21208"),
        ),
    ],
)
def test_a_report_on_several_rules_states_every_rules_rins_and_citations(name, agency, rins, citations):
    """Owner ruling 2026-10-04: every rule's values, in the letter's order, each once."""
    letter = page(name)
    assert letter.agency.value == agency
    assert (tuple(value.value for value in letter.rins.values), cited(letter)) == (rins, citations)
    assert letter.federal_register.value == citations[0]


@pytest.mark.parametrize(
    ("name", "citation", "unread"),
    [
        ("gao-12-145r", "76-54112", "76 Fed. Reg. 65,112"),  # "It was published ..., with a correction published on"
        ("gao-09-265r", "73-61512", "73 Fed. Reg. 74,070"),  # "A delay of effective date was published in the"
        ("b-329577", "82-51527", "82 Fed. Reg. 51,773"),  # "A correction which does not affect our report"
    ],
)
def test_a_second_citation_that_is_no_second_rule_is_not_read(name, citation, unread):
    """A report on one rule often cites a correction or a delay beside it; neither is a rule the report is on."""
    letter = page(name)
    assert cited(letter) == (citation,) and unread in letter.text


def test_a_page_alone_takes_the_volume_before_it_and_keeps_its_own_span():
    first, second = page("ogc-98-69").federal_register.values
    assert (first.printed, second.value, second.printed) == ("63 Fed. Reg. 40630", "63-40632", "40632")
    assert page("ogc-98-69").text[second.start - 5 : second.end + 1] == " and 40632."
    pages = page("gao-16-610r").federal_register.values
    assert [value.printed for value in pages] == [
        "81 Fed. Reg. 20,946",
        "21,002",
        "21,089",
        "21,139",
        "21,147",
        "21,181",
        "21,208",
    ]


def test_two_rins_joined_by_a_slash_are_both_read_as_printed():
    """The shared rule refuses a RIN inside a slash token; the letter's own text keeps its slash."""
    letter = page("ogc-97-20")
    assert [value.printed for value in letter.rins.values] == ["3235-AG42", "3235-AG77"]
    assert "(RIN: 3235-AG42/RIN: 3235-AG77)" in letter.text


@pytest.mark.parametrize(
    ("name", "field", "status"),
    [
        ("gao-17-392r", "agency", "unreadable"),
        ("b-331577", "rins", "unreadable"),
        ("b-336285", "rins", "not-stated"),
        ("b-336035", "federal_register", "not-published"),
        ("ogc-98-64", "agency", "no-agency-clause"),
        ("ogc-96-21", "federal_register", "no-citation"),
        ("gao-16-610r", "rins", "not-stated"),
    ],
)
def test_what_the_opening_does_not_state_as_a_value_is_empty_with_its_reason(name, field, status):
    assert getattr(page(name), field) == LetterField(status)


def test_a_rin_inside_a_dockets_parenthesis_is_read():
    letter = page("gao-10-408r")
    assert [value.value for value in letter.rins.values] == ["3804-AA94"]


def test_a_page_printing_another_reports_letter_refuses():
    """b-330560's page (an OPM rule) printed B-330546's letter, the PHMSA plastic pipe rule, on 2026-10-04."""
    with pytest.raises(GaoMajorRuleLetterError) as refused:
        page("b-330560")
    assert refused.value.reason == "not-this-letter"


def test_every_value_keeps_where_the_letter_states_it():
    for path in sorted(LETTERS.glob("*.html")):
        if path.stem == "b-330560":
            continue
        letter = page(path.stem, path.stem.removesuffix("-whole"))
        if letter is None:
            continue
        assert letter.text_sha256 == digest(letter.text)
        for field in (letter.agency, letter.rins, letter.federal_register):
            assert field.status in STATUSES
            assert bool(field.values) == (field.status == STATED)
            for value in field.values:
                assert letter.text[value.start : value.end] == value.printed
                assert value.page is None


def test_the_printed_spelling_is_kept_beside_the_folded_key():
    letter = page("b-333023")
    assert [value.printed for value in letter.rins.values] == ["1545–BP21", "1545–BP22"]
    assert letter.federal_register.values[0].printed == "85 Fed. Reg. 71998"
    assert page("gao-05-314r").federal_register.values[0].printed == "70Fed. Reg. 4194"


def test_the_cut_reads_as_the_whole_page_does():
    assert page("b-338665-whole", "b-338665") == page("b-338665")


def test_a_publication_sentence_after_the_description_is_not_read():
    """gao-07-810r states its citation in its third paragraph; the reader reads the opening and the one after."""
    letter = page("gao-07-810r")
    assert letter.federal_register.status == "no-publication-statement"
    assert letter.federal_register.value is None
    assert letter.rins.values[0].value == "2060-AK74"


def test_a_lone_br_continues_a_paragraph_and_two_end_one():
    paragraphs = decision_paragraphs((LETTERS / "gao-02-578r.html").read_bytes(), product_id="gao-02-578r")
    opening = next(paragraph for paragraph in paragraphs if paragraph.startswith("Pursuant"))
    assert "this is our report on a major rule promulgated by the Department of Agriculture" in opening
    assert opening.endswith("67 Fed. Reg. 12446.")


def test_a_page_without_the_block_has_no_letter_and_its_pdf_does():
    assert page("b-336972") is None
    letter = read_pdf_letter((LETTERS / "b-336972.pdf").read_bytes(), product_id="b-336972", product_number="B-336972")
    assert letter.source == PDF_LETTER
    assert (letter.agency.value, letter.rins.values[0].value) == ("Department of Energy (DOE)", "1904-AD79")
    assert letter.federal_register.value == "89-104616"
    assert {value.page for field in (letter.agency, letter.rins) for value in field.values} == {1}
    assert all(letter.text[value.start : value.end] == value.printed for value in letter.rins.values)


def test_a_page_printing_its_letter_without_the_opening_has_it_in_its_pdf():
    """OGC-01-6's page prints the letter as ``801( a)( 2)( A)`` and ``FCC 00- 272``; its PDF states it plainly."""
    assert {field.status for field in (page("ogc-01-6").agency, page("ogc-01-6").rins)} == {"no-opening"}
    letter = read_pdf_letter((LETTERS / "ogc-01-6.pdf").read_bytes(), product_id="ogc-01-6", product_number="OGC-01-6")
    assert (letter.source, letter.agency.value) == (PDF_LETTER, "Federal Communications Commission (FCC)")
    assert (letter.rins.status, letter.federal_register.value) == ("not-stated", "65-59350")


@pytest.mark.parametrize("number", ["B-336973", "GAO-25-999R"])
def test_a_pdf_that_does_not_state_the_listed_number_refuses(number):
    """A GAO-numbered letter's heading states only its B-file number, so the PDF must state the listed number."""
    with pytest.raises(GaoMajorRuleLetterError) as refused:
        read_pdf_letter((LETTERS / "b-336972.pdf").read_bytes(), product_id=number.lower(), product_number=number)
    assert refused.value.reason == "not-this-letter"


def test_another_products_page_refuses():
    with pytest.raises(GaoMajorRuleLetterError) as refused:
        page("ogc-99-12", product_id="ogc-99-13")
    assert refused.value.reason == "not-this-page"


OPENING = (
    "Pursuant to section 801(a)(2)(A) of title 5, United States Code, this is our report on a major rule promulgated "
    'by the Environmental Protection Agency (EPA), entitled "National Primary Drinking Water Regulations" (RIN: '
    "2040-AB75). We received the rule on January 17, 2001. It was published in the Federal Register as a final rule "
    "on January 22, 2001. 66 Fed. Reg. 6976."
)


def letter_of(text: str):
    return read_letter_text(text, product_id="gao-01-364r", product_number="GAO-01-364R", source=PAGE_LETTER)


def statuses(text: str) -> tuple[str, str, str]:
    letter = letter_of(text)
    return letter.agency.status, letter.rins.status, letter.federal_register.status


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (OPENING, (STATED, STATED, STATED)),
        ("Subject: a rule\n" + OPENING + "\nThe final rule amends 65 Fed. Reg. 1.", (STATED, STATED, STATED)),
        (OPENING.replace("Pursuant to section 801(a)(2)(A)", "Under section 801"), ("no-opening",) * 3),
        (OPENING + "\n" + OPENING, ("two-openings",) * 3),
        (OPENING.replace(", entitled", " concerning"), ("no-agency-clause", STATED, STATED)),
        (OPENING.replace("(RIN: 2040-AB75)", "(FCC 07-109)"), (STATED, "not-stated", STATED)),
        (OPENING.replace("2040-AB75", "1625-AAOO"), (STATED, "unreadable", STATED)),
        (OPENING.replace("2040-AB75)", "2040-AB75"), (STATED, "unreadable", STATED)),
        (OPENING.replace("(RIN: 2040-AB75)", "RIN: 2040-AB75,"), (STATED, "unreadable", STATED)),
        (OPENING.replace("(RIN: 2040-AB75)", "(Docket No. R-1316 and RIN: 2040-AB75)"), (STATED, STATED, STATED)),
        (
            OPENING.replace("It was published", "It has not been published").replace(" 66 Fed. Reg. 6976.", "")
            + "\nThe proposed rule appeared at 65 Fed. Reg. 38888.",
            (STATED, STATED, "not-published"),
        ),
        (OPENING.replace(" 66 Fed. Reg. 6976.", "") + "\nIt amends 65 Fed. Reg. 1.", (STATED, STATED, "no-citation")),
        (
            OPENING.replace("It was published in the Federal Register", "It appeared"),
            (STATED, STATED, "no-publication-statement"),
        ),
    ],
)
def test_a_field_the_letter_does_not_state_so_is_empty_with_its_reason(text, expected):
    assert statuses(text) == expected


def test_the_citation_after_the_publication_sentence_wins_over_an_earlier_one():
    text = OPENING.replace("It was published", "It replaces 60 Fed. Reg. 1. It was published")
    assert letter_of(text).federal_register.value == "66-6976"


def test_the_publication_paragraph_after_the_opening_is_read():
    opening, received = OPENING.split(" We received")
    text = opening + "\nWe received" + received + "\nThe final rule replaces 64 Fed. Reg. 1."
    letter = letter_of(text)
    assert letter.federal_register.value == "66-6976"
    assert letter.agency.value == "Environmental Protection Agency (EPA)"


def test_a_citation_alone_in_the_paragraph_after_the_publication_sentence_is_read():
    text = OPENING.replace(" 66 Fed. Reg. 6976.", "") + "\n66 Fed. Reg. 6976.\nThe rule amends 65 Fed. Reg. 1."
    assert letter_of(text).federal_register.value == "66-6976"
    beside = OPENING.replace(" 66 Fed. Reg. 6976.", "") + "\nThe rule amends 65 Fed. Reg. 1."
    assert letter_of(beside).federal_register.status == "no-citation"


def test_a_heading_stating_another_reports_number_refuses():
    text = "B-287156\nFebruary 5, 2001\nSubject: a rule, GAO-01-365R\n" + OPENING
    with pytest.raises(GaoMajorRuleLetterError) as refused:
        letter_of(text)
    assert refused.value.reason == "not-this-letter"
    # The B-file number of a GAO-numbered letter is another kind of number and is not compared.
    assert letter_of("B-287156\n" + OPENING).agency.status == STATED


def test_format_characters_are_not_prose():
    letter = letter_of(OPENING.replace("66 Fed.", "66\u200d Fed."))
    assert letter.federal_register.value == "66-6976" and "\u200d" not in letter.text


def test_an_opening_the_markup_cut_runs_on_to_the_end_of_its_sentence():
    """OGC-99-44's opening is three ``<p>``s; read whole, its values keep their place in the letter's text."""
    letter = page("ogc-99-44")
    start = letter.text.index("Pursuant to section")
    assert letter.text[start:].startswith(
        "Pursuant to section 801(a)(2)(A) of title 5, United States Code, this is our report\non a major rule"
    )
    assert "We received the rule\non April 21, 1999. It was published" in letter.text
    assert (
        letter.rins.values[0].printed == "0970-AB77"
        and letter.federal_register.values[0].printed == "64 Fed. Reg. 17720"
    )


CUT_AT_A_WORD = OPENING.replace("this is our report on", "this is our report\non")
CUT_AT_A_SEMICOLON = OPENING.replace("(EPA), entitled", "(EPA);\nthe Department of Energy, entitled")
CUT_AT_A_TITLE = OPENING.replace('Regulations" (RIN', "Regulations”\n(RIN").replace('"National', "“National")


@pytest.mark.parametrize(
    ("text", "agency", "rins"),
    [
        (CUT_AT_A_WORD, "Environmental Protection Agency (EPA)", ["2040-AB75"]),
        (CUT_AT_A_SEMICOLON, "Environmental Protection Agency (EPA);\nthe Department of Energy", ["2040-AB75"]),
        (CUT_AT_A_TITLE, "Environmental Protection Agency (EPA)", ["2040-AB75"]),
    ],
)
def test_a_paragraph_ending_at_a_word_a_semicolon_or_a_titles_quotation_mark_is_cut(text, agency, rins):
    letter = letter_of(text)
    assert letter.agency.values[0].printed == agency and [value.value for value in letter.rins.values] == rins
    assert letter.agency.value == " ".join(agency.split()) and letter.federal_register.value == "66-6976"


@pytest.mark.parametrize(
    "ending",
    ["on January 22, 2001. 66 Fed. Reg. 6976", "on January 22, 2001", "66 Fed. Reg. 6976.[1]", "see “the Notice.”"],
)
def test_a_sentence_left_without_its_full_stop_is_whole(ending):
    """GAO ends some openings at a page number, a year or a footnote mark; the next paragraph is not the opening."""
    opening = OPENING.replace("(RIN: 2040-AB75). ", ". ").replace("on January 22, 2001. 66 Fed. Reg. 6976.", ending)
    letter = letter_of(opening + "\nThe final rule (RIN: 2040-AB99) amends 65 Fed. Reg. 1.")
    assert (letter.agency.status, letter.rins.status) == (STATED, "not-stated")


def test_a_cut_opening_runs_on_three_paragraphs_and_no_further():
    """OGC-99-44's sentence takes two more paragraphs; a letter cut into more is not read to its end."""
    three = OPENING.replace("this is our report on a major rule", "this is our report\non\na major\nrule")
    assert statuses(three) == (STATED, STATED, STATED)
    four = OPENING.replace("this is our report on a major rule", "this is our report\non\na\nmajor\nrule")
    # The citation is still read: the publication sentence stands in the paragraph after the opening.
    assert statuses(four) == ("no-agency-clause", "not-stated", STATED)


def test_a_pdfs_blocks_are_not_run_on():
    """Only a page's markup cuts a paragraph: a PDF's text is one block to its blank line."""
    text = CUT_AT_A_WORD.replace("\n", "\n\n")
    letter = read_letter_text(text, product_id="gao-01-364r", product_number="GAO-01-364R", source=PDF_LETTER)
    assert (letter.agency.status, letter.rins.status) == ("no-agency-clause", "not-stated")
    assert letter_of(text.replace("\n\n", "\n")).agency.status == STATED


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("promulgated by", "issued by"),
        ("a major rule", "two major interim rules"),
        ("a major rule", "four major rules"),
        ("(EPA), entitled", "(EPA). The rule is entitled"),
        ("(EPA), entitled", "(EPA). The rules are entitled:"),
        ("(EPA), entitled", "(EPA). One is entitled"),
        ("(EPA), entitled", "(EPA) consisting of seven documents entitled:"),
    ],
)
def test_gaos_other_wordings_of_the_agency_clause_are_read(old, new):
    assert letter_of(OPENING.replace(old, new)).agency.value == "Environmental Protection Agency (EPA)"


@pytest.mark.parametrize(
    ("old", "new", "status"),
    [
        ("promulgated by", "filed with us by", "no-agency-clause"),
        ("a major rule", "five major rules", "no-agency-clause"),
        ("(EPA), entitled", "(EPA). Both are entitled", "unreadable"),
        ("(EPA), entitled", "Agency. It is entitled", "unreadable"),
    ],
)
def test_a_wording_the_reader_does_not_know_leaves_the_agency_empty(old, new, status):
    """A sentence ending inside the agency's words is never read through: the value would hold the next sentence."""
    assert letter_of(OPENING.replace(old, new)).agency == LetterField(status)


def test_an_abbreviations_full_stop_is_no_sentence_end():
    text = OPENING.replace("Environmental Protection Agency (EPA)", "U.S. Department of Agriculture (USDA)")
    assert letter_of(text).agency.value == "U.S. Department of Agriculture (USDA)"


SECOND = ' On February 1, 2001, we received the rule entitled "Lead and Copper" (RIN: 2040-AB99). 66 Fed. Reg. 7000.'
TWO = OPENING.replace("a major rule", "two major rules").replace("It was", "The first was") + SECOND


def test_a_letter_that_counts_its_rules_states_each_ones_citation_and_rins():
    letter = letter_of(TWO)
    assert cited(letter) == ("66-6976", "66-7000")
    assert [value.value for value in letter.rins.values] == ["2040-AB75", "2040-AB99"]
    # The same sentences in a report on one rule: the second citation and RIN are something else's.
    one = letter_of(OPENING + SECOND)
    assert cited(one) == ("66-6976",) and [value.value for value in one.rins.values] == ["2040-AB75"]


@pytest.mark.parametrize(
    ("clause", "citations"),
    [
        ("two major rules", ("66-6976", "66-7000")),
        ("four major interim rules", ("66-6976", "66-7000")),
        ("major rules", ("66-6976",)),  # the rules of one document, as seventeen letters say
        ("a major rule", ("66-6976",)),
        ("twelve major rules", ("66-6976",)),  # a count the reader does not know
    ],
)
def test_the_letters_own_count_decides_whether_later_citations_are_rules(clause, citations):
    text = OPENING.replace("a major rule", clause) + SECOND
    assert cited(letter_of(text)) == citations


def test_two_titles_after_major_rules_count_two():
    """OGC-97-44: ``report on major rules ..., entitled "A" and "B"``; an aside may follow a title (OGC-98-40)."""
    named = OPENING.replace("a major rule", "major rules")
    two = named.replace('Regulations" (RIN', 'Regulations" and "Lead and Copper" (RIN')
    aside = named.replace('Regulations" (RIN', 'Regulations" (Water rule) and "Lead and Copper" (RIN')
    for text in (two, aside):
        assert cited(letter_of(text + SECOND)) == ("66-6976", "66-7000")
    assert cited(letter_of(named + SECOND)) == ("66-6976",)
    # Two titles in a report on "a major rule" count nothing.
    assert cited(letter_of(two.replace("major rules", "a major rule") + SECOND)) == ("66-6976",)


def test_a_counted_letters_citation_before_its_publication_statement_is_not_a_rules():
    """As in a report on one rule: what the opening cites before it says a rule was published is something else."""
    earlier = TWO.replace("The first was published", "It replaces 60 Fed. Reg. 1. The first was published")
    assert cited(letter_of(earlier)) == ("66-6976", "66-7000")


def test_a_later_rin_label_outside_a_parenthesis_is_not_read():
    """A counted letter's later RINs are read where they stand as the first does, in a labelled parenthesis."""
    bare = TWO.replace("(RIN: 2040-AB99)", "under RIN 2040-AB99")
    letter = letter_of(bare)
    assert [value.value for value in letter.rins.values] == ["2040-AB75"] and cited(letter) == ("66-6976", "66-7000")


def test_a_letter_citing_more_than_it_counts_keeps_the_publication_statements_citation():
    """Two rules and three citations: one is no rule of the report, and the reader cannot tell which."""
    three = TWO + " A correction was published on March 1, 2001. 66 Fed. Reg. 12000."
    assert cited(letter_of(three)) == ("66-6976",)
    assert cited(letter_of(three.replace("two major rules", "three major rules"))) == ("66-6976", "66-7000", "66-12000")


def test_a_value_stated_twice_is_one_value_where_it_first_stands():
    """OGC-98-2 states one RIN for both its rules, in two parentheses."""
    letter = page("ogc-98-2")
    (rin,) = letter.rins.values
    opening = letter.text[letter.text.index("Pursuant") : letter.text.index("Both rules were effective")]
    assert opening.count("(RIN: 1018-AE14)") == 2 and rin.start == letter.text.index("1018-AE14")
    restated = TWO + " The first rule (RIN: 2040-AB75) took effect at once. 66 Fed. Reg. 6976."
    again = letter_of(restated.replace("two major rules", "three major rules"))
    assert [value.value for value in again.rins.values] == ["2040-AB75", "2040-AB99"]
    assert cited(again) == ("66-6976", "66-7000")


JOINT = OPENING.replace("It was published", "They were published")


@pytest.mark.parametrize(
    ("ending", "citations"),
    [
        ("66 Fed. Reg. 6976 and 6990.", ("66-6976", "66-6990")),
        ("66 Fed. Reg. 6976 and 66 Fed. Reg. 6990.", ("66-6976", "66-6990")),
        ("66 Fed. Reg. 6,976; 6,990; 7,001.", ("66-6976", "66-6990", "66-7001")),
        ("66 Fed. Reg. 6976; 67 Fed. Reg. 12 and 40.", ("66-6976", "67-12", "67-40")),
        ("66 Fed. Reg. 6976, and 6990.", ("66-6976", "66-6990")),
        ("66 Fed. Reg. 6976, 6990.", ("66-6976",)),  # a comma cites a page inside the document
        ("66 Fed. Reg. 6976 and 60 days later took effect.", ("66-6976",)),  # no sentence end after the number
        ("66 Fed. Reg. 6976 and 0.", ("66-6976",)),
        ("66 Fed. Reg. 6976. See also 66 Fed. Reg. 6990.", ("66-6976",)),
    ],
)
def test_citations_joined_by_and_or_a_semicolon_follow_a_statement_that_several_were_published(ending, citations):
    assert cited(letter_of(JOINT.replace("66 Fed. Reg. 6976.", ending))) == citations
    # "It was published": one thing was, and what is joined to its citation is not another rule.
    assert cited(letter_of(OPENING.replace("66 Fed. Reg. 6976.", ending))) == ("66-6976",)


def test_a_joined_run_is_bounded():
    pages = "; ".join(str(7000 + at) for at in range(20))
    assert len(cited(letter_of(JOINT.replace("66 Fed. Reg. 6976.", f"66 Fed. Reg. 6976; {pages}.")))) == 13


LISTED = (
    OPENING.split(", entitled")[0].replace("a major rule", "two major rules")
    + '. The rules are entitled:\n--"National Primary Drinking Water Regulations" (RIN: 2040-AB75). It was published '
    "in the Federal Register as a final rule on January 22, 2001. 66 Fed. Reg. 6976.\n"
    '--"Lead and Copper" (RIN: 2040-AB99). '
    "It was published in the Federal Register as a final rule on January 23, 2001. 66 Fed. Reg. 7000.\n"
    "The rules amend 40 C.F.R. part 141 (RIN: 2040-AB11). 65 Fed. Reg. 1."
)


def test_an_opening_that_ends_with_a_colon_runs_on_through_the_titles_listed_under_it():
    letter = letter_of(LISTED)
    assert cited(letter) == ("66-6976", "66-7000")
    assert [value.value for value in letter.rins.values] == ["2040-AB75", "2040-AB99"]
    assert letter.agency.value == "Environmental Protection Agency (EPA)"


def test_a_list_ends_at_the_first_paragraph_that_is_no_title_and_is_bounded():
    """What follows the list is not the opening; nor is the thirteenth title of a longer one."""
    untitled = LISTED.replace('\n--"Lead and Copper"', "\nThe second is Lead and Copper")
    assert cited(letter_of(untitled)) == ("66-6976",)
    head = LISTED.split("\n")[0].replace("two major", "ten major")
    item = '\n--"Rule {0}" (RIN: 2040-AC{0}). It was published in the Federal Register. 66 Fed. Reg. 70{0}.'
    long = letter_of(head + "".join(item.format(at) for at in range(10, 30)))
    assert [value.value for value in long.rins.values] == [f"2040-AC{at}" for at in range(10, 22)]


def test_only_a_colon_opens_a_list():
    """A paragraph that begins with a title is the opening's only where the opening ended at a colon."""
    text = TWO.replace(SECOND, "") + '\n"Lead and Copper" (RIN: 2040-AB99) followed. 66 Fed. Reg. 7000.'
    letter = letter_of(text)
    assert cited(letter) == ("66-6976",) and [value.value for value in letter.rins.values] == ["2040-AB75"]


def test_a_pdfs_blocks_are_not_read_as_a_list():
    text = LISTED.replace("\n", "\n\n")
    letter = read_letter_text(text, product_id="gao-01-364r", product_number="GAO-01-364R", source=PDF_LETTER)
    assert cited(letter) == ("66-6976",) and letter.rins.status == "not-stated"


def test_the_rule_is_version_three():
    """``/3`` reads every rule a report is on; a report on one rule reads as ``/2`` read it."""
    assert LETTER_RULE == "gao-major-rule-letter/3" and page("b-335463").rule == LETTER_RULE
