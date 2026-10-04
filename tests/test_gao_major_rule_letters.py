"""A GAO major-rule report's letter states its agency, RINs and Federal Register citation in its opening paragraph.

Every page here is cut from the 2026-10-04 capture of the reports' product pages (``tests/fixtures/
gao_major_rule_letters/``, provenance in its README); each expected value was read by hand from the raw letter
(``letters-2026-10-04/validation*/handcheck.json`` in the corpus).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spicy_docs.schemas.tables import digest
from spicy_docs.sources.gao.decision_pages import decision_paragraphs
from spicy_docs.sources.gao.major_rule_letters import (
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
    ],
)
def test_the_opening_states_the_agency_the_rins_and_the_citation(name, agency, rins, citation):
    letter = page(name)
    assert letter.source == PAGE_LETTER
    assert (letter.agency.value, tuple(value.value for value in letter.rins.values)) == (agency, rins)
    assert letter.rins.status == (STATED if rins else "not-stated")
    if citation is not None:
        assert letter.federal_register.value == citation


@pytest.mark.parametrize(
    ("name", "field", "status"),
    [
        ("gao-17-392r", "agency", "unreadable"),
        ("b-331577", "rins", "unreadable"),
        ("b-336285", "rins", "not-stated"),
        ("b-336035", "federal_register", "not-published"),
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
