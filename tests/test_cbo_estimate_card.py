"""The "At A Glance" card of an archived CBO publication page, read behind its gate.

The synthetic card copies the structure CBO serves on tagged pages
(publication 62720, CC-MAIN-2026-43): the publisher's own ``data-cbo-*``
attributes. The retained captures under ``fixtures/cbo/archive`` cover both
markups CBO has served the card in; the older untagged one is read by CBO's
own row labels.
"""

from pathlib import Path

import pytest

from spicy_docs.sources.cbo import (
    MARKUP_LEGACY,
    MARKUP_TAGGED,
    MATCH_BILL_MONTH,
    MATCH_PAGE_PDF,
    CboCardAbsent,
    CboCostEstimatesFeed,
    CboEstimateItem,
    CboSourceError,
    archived_publication_id,
    bill_month_document_paths,
    card_millions,
    cbo_feed_bills,
    parse_cbo_estimate_card,
    select_estimate_pdf,
)
from spicy_docs.sources.congress.bill_status import BillIdentity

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


def page(*, rows=None, extra="", canonical=URL, card=True, periods=PERIODS):
    rows = rows or [
        row("direct_spending_outlays", ["0", "*", "*"]),
        row("revenues", ["0", "1,234", "-5"]),
        row("increase_or_decrease_in_the_deficit", ["0", "*", "*"]),
        row("spending_subject_to_appropriation_outlays", ["0", "*", "not estimated"]),
    ]
    head = "".join(f'<th data-cbo-cell-type="column-heading"><p>{p}</p></th>' for p in periods)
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
        (page(rows=[row("revenues", ["0", "0", "0"], unit="trillions-usd")]), URL, "millions-usd"),
        (page(rows=[row("outlays_new", ["0", "0", "0"])]), URL, "unknown field"),
        (page(rows=[row("revenues", ["0", "0", "0"], periods=("2026", "2027", "2026-2036"))]), URL, "period"),
        (page(rows=['<tr><td data-cbo-field="pay_go"><p>q</p></td></tr>']), URL, "no single answer"),
        (page(rows=[row("revenues", ["0", "0"], periods=PERIODS[:2])], periods=PERIODS[:2]), URL, "3 distinct"),
        (page(extra='<a href="http://[www.cbo.gov/system/files/2026-09/s4429.pdf">x</a>'), URL, "not a URL"),
    ],
    ids=[
        "challenge",
        "other-url",
        "other-canonical",
        "two-cards",
        "unit",
        "unknown-field",
        "period-mismatch",
        "question-without-answer",
        "two-windows",
        "unparseable-href",
    ],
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
        ("http://[www.cbo.gov/publication/62720", None),
    ],
)
def test_an_archived_url_names_a_publication_by_its_path_digits_only(url, expected):
    assert archived_publication_id(url) == expected


ITEM = CboEstimateItem(0, "62720", "S. 4429", "Wed, 16 Sep 2026 17:00:00 -0400", URL, None, "S. 4429")


def test_the_pages_own_pdf_link_wins_and_bill_month_is_a_flagged_single_match_fallback():
    archived = {"/system/files/2026-09/s4429.pdf", "/system/files/2026-09/hr1.pdf"}
    bills = cbo_feed_bills(CboCostEstimatesFeed((ITEM,)), 119).by_publication()["62720"]
    assert bills == (BillIdentity(119, "s", 4429),)
    assert bill_month_document_paths(ITEM, bills) == ("/system/files/2026-09/s4429.pdf",)
    assert bill_month_document_paths(ITEM, ()) == ()
    assert select_estimate_pdf(("/system/files/2026-09/s4429.pdf",), ITEM, bills, archived) == (
        "/system/files/2026-09/s4429.pdf",
        MATCH_PAGE_PDF,
    )
    assert select_estimate_pdf((), ITEM, bills, archived) == ("/system/files/2026-09/s4429.pdf", MATCH_BILL_MONTH)
    assert select_estimate_pdf((), ITEM, bills, {"/system/files/2026-09/hr1.pdf"}) is None
    two_linked = ("/system/files/2026-09/s4429.pdf", "/system/files/2026-09/hr1.pdf")
    assert select_estimate_pdf(two_linked, ITEM, bills, archived) is None


# --- the retained Common Crawl captures (tests/fixtures/cbo/archive/README.md) ----------------------------------------

ARCHIVE = Path(__file__).parent / "fixtures" / "cbo" / "archive"


def archived(publication_id):
    from spicy_docs.sources.web_archive import read_warc_response

    record = read_warc_response((ARCHIVE / f"cc-publication-{publication_id}.warc.gz").read_bytes())
    return record, parse_cbo_estimate_card(
        record.payload, publication_id=publication_id, archived_url=record.target_uri
    )


def test_a_genuine_page_carrying_the_x_datadome_header_passes_the_gate_and_has_no_card():
    from spicy_docs.sources.web_archive import read_warc_response

    record = read_warc_response((ARCHIVE / "cc-publication-62589.warc.gz").read_bytes())
    assert ("x-datadome", "protected") in record.publisher_headers
    with pytest.raises(CboCardAbsent):
        parse_cbo_estimate_card(record.payload, publication_id="62589", archived_url=record.target_uri)


@pytest.mark.parametrize(
    ("publication_id", "markup", "periods", "outlays", "answers"),
    [
        (
            "62720",
            MARKUP_TAGGED,
            ("2026", "2026-2031", "2026-2036"),
            ("0", "*", "*"),
            {"pay_go": "Yes", "mandate_effect_private_sector": "Yes, Cannot Determine Costs"},
        ),
        (
            "62545",
            MARKUP_TAGGED,
            ("2026", "2026-2031", "2026-2036"),
            ("0", "7", "8"),
            {"pay_go": "No", "mandate_effect_intergovernmental": "Excluded from UMRA"},
        ),
        (
            "61780",
            MARKUP_LEGACY,
            ("2025", "2025-2030", "2025-2035"),
            ("0", "0", "0"),
            {"pay_go": "No", "mandate_effect_private_sector": "Yes, Cannot Determine Costs"},
        ),
        (
            "62049",
            MARKUP_LEGACY,
            ("2026", "2026-2030", "2026-2035"),
            ("-30", "-190", "-445"),
            {"pay_go": "Yes", "mandate_effect_intergovernmental": "Yes, Under Threshold"},
        ),
    ],
)
def test_both_card_markups_read_to_the_same_fields(publication_id, markup, periods, outlays, answers):
    _, card = archived(publication_id)
    assert (card.markup, card.periods, card.measures["direct_spending_outlays"]) == (markup, periods, outlays)
    assert set(card.measures) == {
        "direct_spending_outlays",
        "revenues",
        "increase_or_decrease_in_the_deficit",
        "spending_subject_to_appropriation_outlays",
    }
    assert answers.items() <= card.answers.items() and len(card.answers) == 5
    # The footnote explains "*"; a card with no such cell (62545) prints none.
    stars = any("*" in value for values in card.measures.values() for value in values)
    assert bool(card.footnotes) == stars and all(note.startswith("* = between") for note in card.footnotes)
    assert card.documents and all(path.endswith(".pdf") for path in card.documents)


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda body: body.replace(b"<tbody>", b"").replace(b"</tbody>", b""), "no table body"),
        (lambda body: body.replace(b"<tbody>", b'<tbody><tr class="main-row"></tr>', 1), "no cells"),
    ],
    ids=["no-tbody", "empty-row"],
)
def test_a_malformed_untagged_card_is_a_refusal_not_an_exception(damage, message):
    from spicy_docs.sources.web_archive import read_warc_response

    record = read_warc_response((ARCHIVE / "cc-publication-61780.warc.gz").read_bytes())
    body = damage(record.payload)
    assert body != record.payload
    with pytest.raises(CboSourceError, match=message) as raised:
        parse_cbo_estimate_card(body, publication_id="61780", archived_url=record.target_uri)
    assert not isinstance(raised.value, CboCardAbsent)


@pytest.mark.parametrize("identifier", ["61241", "61372", "61486", "62376", "62413"])
def test_full_population_observed_units_context_and_components(identifier):
    from spicy_docs.schemas.cbo_estimate_cards import card_row
    from spicy_docs.sources.web_archive import read_warc_response

    original = Path(__file__).parent / "fixtures/cbo/archive" / f"cc-publication-{identifier}.warc.gz"
    response = read_warc_response(original.read_bytes())
    card = parse_cbo_estimate_card(response.payload, publication_id=identifier, archived_url=response.target_uri)
    row = card_row(card)
    assert len(row["windows"]) == 3 and row["unit"] == "millions-usd"
    if identifier == "61241":
        assert row["source_unit"] == "billions-usd"
        assert [w["revenues_literal"] for w in row["windows"]] == ["-0.1", "-1.8", "-4.5"]
        assert [w["revenues_millions"] for w in row["windows"]] == [-100, -1800, -4500]
    if identifier == "61486":
        assert [w["direct_spending_outlays_millions"] for w in row["windows"]] == [-197000, -176000, -774000]
        assert row["answers"]["pay_go"] == "n.a." and row["flags"]["pay_go"] is None
    if identifier in {"61372", "62413"}:
        assert all(w["spending_subject_to_appropriation_outlays_literal"] is None for w in row["windows"])
        assert any("has not reviewed" in note for note in [*row["notes"], *row["footnotes"]])
    if identifier == "62376":
        assert [w["spending_subject_to_appropriation_outlays_millions"] for w in row["windows"]] == [0, 15785, 21401]
        assert any(note.startswith("a.") for note in row["notes"])
    if identifier == "62413":
        assert [w["direct_spending_outlays_millions"] for w in row["windows"]] == [8923, 69110, 71652]
        components = row["reported_measures"][:3]
        assert [m["source_field"] for m in components] == [
            "direct_spending_outlays_homeland_security",
            "direct_spending_outlays_judiciary",
            "direct_spending_outlays_total",
        ]
        assert [m["millions"][0] for m in components] == [3901, 5022, 8923]


def test_numeric_precision_is_not_silently_lost_and_source_units_must_agree():
    assert card_millions("-0.1", source_unit="billions-usd") == -100
    with pytest.raises(CboSourceError, match="not whole millions"):
        card_millions("0.1")
    mixed = page(
        rows=[row("revenues", ["0", "1", "2"]), row("direct_spending_outlays", ["0", "1", "2"], unit="billions-usd")]
    )
    with pytest.raises(CboSourceError, match="mixed or missing"):
        parse_cbo_estimate_card(mixed, publication_id="62720", archived_url=URL)
    mismatch = page(rows=[row("revenues", ["0", "1", "2"], unit="billions-usd")]).replace(
        b"By Fiscal Year</th>", b"By Fiscal Year, Millions of Dollars</th>"
    )
    with pytest.raises(CboSourceError, match="header/row unit disagrees"):
        parse_cbo_estimate_card(mismatch, publication_id="62720", archived_url=URL)
