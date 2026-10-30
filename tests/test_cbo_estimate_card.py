"""The "At A Glance" card of an archived CBO publication page, read behind its gate.

The card markup here copies the structure CBO serves (publication 62720,
CC-MAIN-2026-43): the publisher's own ``data-cbo-field``, ``data-cbo-period``
and ``data-cbo-unit`` attributes, which the parser reads instead of layout.
"""

from pathlib import Path

import pytest

from spicy_docs.sources.cbo import (
    MATCH_BILL_MONTH,
    MATCH_PAGE_PDF,
    CboCardAbsent,
    CboEstimateItem,
    CboSourceError,
    archived_publication_id,
    bill_month_document_paths,
    card_millions,
    parse_cbo_estimate_card,
    select_estimate_pdf,
)

CHALLENGE = (Path(__file__).parent / "fixtures" / "cbo" / "cbo-datadome-challenge.html").read_bytes()
URL = "https://www.cbo.gov/publication/62720"
PERIODS = ("2026", "2026-2031", "2026-2036")


def row(field, values, *, unit="millions-usd", periods=PERIODS):
    cells = "".join(
        f'<td data-cbo-cell-type="value" data-cbo-period="{period}"><p>{value}</p></td>'
        for period, value in zip(periods, values, strict=True)
    )
    return f'<tr data-cbo-unit="{unit}" data-cbo-field="{field}"><th data-cbo-cell-type="row-label">x</th>{cells}</tr>'


def question(field, answer):
    return f'<td data-cbo-field="{field}"><p>q</p></td><td data-cbo-field-value="{answer}"><p>{answer}</p></td>'


def page(*, rows=None, extra="", canonical=URL, card=True):
    rows = rows or [
        row("direct_spending_outlays", ["0", "*", "*"]),
        row("revenues", ["0", "1,234", "-5"]),
        row("increase_or_decrease_in_the_deficit", ["0", "*", "*"]),
        row("spending_subject_to_appropriation_outlays", ["0", "*", "not estimated"]),
    ]
    head = "".join(f'<th data-cbo-cell-type="column-heading"><p>{p}</p></th>' for p in PERIODS)
    table = (
        '<table class="aag-table" data-cbo-region="estimate-table"><caption data-cbo-field="title">'
        '<span data-cbo-field="at-a-glance-title">S. 4429, Connected Vehicle Security Act of 2026</span>'
        '<span data-cbo-field="at-a-glance-subtitle">As ordered reported on July 22, 2026</span></caption>'
        f'<thead><tr><th data-cbo-cell-type="label">By Fiscal Year</th>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody><tbody><tr>"
        + question("increase_net_spending", "&lt; $2.5 billion")
        + question("pay_go", "Yes")
        + "</tr><tr>"
        + question("mandate_effect_private_sector", "Yes, Cannot Determine Costs")
        + '</tr></tbody><tbody><tr class="subfooter"><td>* = between -$500,000 and $500,000.</td></tr></tbody></table>'
    )
    return (
        "<html><head><script>window.ddjskey='A5C4';</script>"
        f'<link rel="canonical" href="{canonical}" /></head><body>'
        '<a href="/system/files/2026-09/s4429.pdf">View Document</a>'
        f"{table if card else '<p>Bills for consideration under suspension</p>'}{extra}</body></html>"
    ).encode()


def test_the_card_is_read_from_the_publishers_attributes_with_every_literal_kept():
    card = parse_cbo_estimate_card(page(), publication_id="62720", archived_url=URL)
    assert card.title == "S. 4429, Connected Vehicle Security Act of 2026"
    assert card.periods == PERIODS
    assert card.measures["revenues"] == ("0", "1,234", "-5")
    assert card.measures["spending_subject_to_appropriation_outlays"][2] == "not estimated"
    assert card.answers == {
        "increase_net_spending": "< $2.5 billion",
        "pay_go": "Yes",
        "mandate_effect_private_sector": "Yes, Cannot Determine Costs",
    }
    assert card.footnotes == ("* = between -$500,000 and $500,000.",)
    assert card.documents == ("/system/files/2026-09/s4429.pdf",)


@pytest.mark.parametrize(
    ("literal", "millions"),
    [("0", 0), ("1,234", 1234), ("-5", -5), ("*", None), ("not estimated", None), ("", None), ("1,23", None)],
)
def test_card_millions_parses_only_a_stated_number(literal, millions):
    assert card_millions(literal) == millions


def test_a_genuine_page_without_a_card_is_absent_not_refused():
    with pytest.raises(CboCardAbsent):
        parse_cbo_estimate_card(page(card=False), publication_id="62720", archived_url=URL)


@pytest.mark.parametrize(
    ("body", "url", "message"),
    [
        (CHALLENGE, URL, "bot challenge"),
        (page(), "https://www.cbo.gov/publication/62589", "archived URL"),
        (page(canonical="https://www.cbo.gov/publication/1"), URL, "canonical"),
        (page(extra=page().decode().split("<body>")[1]), URL, "more than one"),
        (page(rows=[row("revenues", ["0", "0", "0"], unit="billions-usd")]), URL, "millions-usd"),
        (page(rows=[row("outlays_new", ["0", "0", "0"])]), URL, "unknown field"),
        (page(rows=[row("revenues", ["0", "0", "0"], periods=("2026", "2027", "2026-2036"))]), URL, "period"),
    ],
    ids=["challenge", "other-url", "other-canonical", "two-cards", "unit", "unknown-field", "period-mismatch"],
)
def test_the_gate_refuses_what_is_not_this_publications_card(body, url, message):
    with pytest.raises(CboSourceError, match=message) as raised:
        parse_cbo_estimate_card(body, publication_id="62720", archived_url=url)
    assert not isinstance(raised.value, CboCardAbsent)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.cbo.gov/publication/62720", "62720"),
        ("http://www.cbo.gov/publication/62720/", "62720"),
        ("https://www.cbo.gov/publication/15076?index=4882", "15076"),
        ("https://www.cbo.gov/publication/%DB%B5%DB%B8", None),
        ("https://www.cbo.gov/publication/62720/print", None),
        ("https://example.org/publication/62720", None),
    ],
)
def test_an_archived_url_names_a_publication_by_its_path_digits_only(url, expected):
    assert archived_publication_id(url) == expected


ITEM = CboEstimateItem(0, "62720", "S. 4429", "Wed, 16 Sep 2026 17:00:00 -0400", URL, None, "S. 4429")


def test_the_pages_own_pdf_link_wins_and_bill_month_is_a_flagged_single_match_fallback():
    archived = {"/system/files/2026-09/s4429.pdf", "/system/files/2026-09/hr1.pdf"}
    assert bill_month_document_paths(ITEM, 119) == ("/system/files/2026-09/s4429.pdf",)
    assert select_estimate_pdf(("/system/files/2026-09/s4429.pdf",), ITEM, 119, archived) == (
        "/system/files/2026-09/s4429.pdf",
        MATCH_PAGE_PDF,
    )
    assert select_estimate_pdf((), ITEM, 119, archived) == ("/system/files/2026-09/s4429.pdf", MATCH_BILL_MONTH)
    assert select_estimate_pdf((), ITEM, 119, {"/system/files/2026-09/hr1.pdf"}) is None
    two_linked = ("/system/files/2026-09/s4429.pdf", "/system/files/2026-09/hr1.pdf")
    assert select_estimate_pdf(two_linked, ITEM, 119, archived) is None
