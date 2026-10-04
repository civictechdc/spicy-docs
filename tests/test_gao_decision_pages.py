"""A GAO decision page's caption gives the decision's whole B-number list and the day GAO decided it.

Every page here is cut from the 2026-10-03 capture of GAO's decision pages (``tests/fixtures/gao_decision_pages/``,
provenance in its README); the listing numbers are GAO's own fields from the retained 2026-09-28 walk.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spicy_docs.interpretation.gao_decisions import decision_outcome
from spicy_docs.schemas.gao_decision_tables import shape_gao_decision
from spicy_docs.sources.gao.decision_pages import GaoDecisionPageError, read_decision_caption
from spicy_docs.sources.gao.month_in_review import (
    GaoListingScope,
    collect_listing,
    decision_numbers,
    parse_listing_page,
)

FIXTURES = Path(__file__).parent / "fixtures"
PAGES = FIXTURES / "gao_decision_pages"
CIO_SP4_ID = (
    "b-419956.184,b-419956.185,b-419956.186,b-419956.187,b-419956.188,b-419956.189,b-419956.190,b-419956.191,"
    "b-419956.192,b-419956.193,b-419956.194,b-419956.195,b-419956.196,b-419956.197,b-419956.198,b-419956.199,"
    "b-419956.201,b-419956.202,b-419956.203,et-al"
)
CIO_SP4_SECOND_ID = (
    "b-419956.200,b-419956.204,b-419956.221,b-419956.222,b-419956.224,b-419956.225,b-419956.226,b-419956.232,"
    "b-419956.236,b-419956.237,b-419956.238,b-419956.239,b-419956.243,b-419956.244,b-419956.246,b-419956.249,"
    "b-419956.250,b-419956.251,b-419956.253,et-al"
)


def read(name: str, product_id: str, listed: str | None = None):
    """The caption of one cut page, checked against what the listing kept of ``listed`` (GAO's listed number)."""
    kept = decision_numbers(listed)[0] if listed else ()
    return read_decision_caption((PAGES / name).read_bytes(), product_id=product_id, listed=kept)


def test_the_caption_states_the_numbers_and_the_day_gao_decided():
    caption = read("b-424477.html", "b-424477,b-424477.2", "B-424477,B-424477.2")
    assert (caption.numbers, caption.decided_date) == (("B-424477", "B-424477.2"), "2026-08-07")


def test_the_cut_reads_as_the_whole_page_does():
    whole = read_decision_caption((PAGES / "b-424477-whole.html").read_bytes(), product_id="b-424477,b-424477.2")
    assert whole == read("b-424477.html", "b-424477,b-424477.2")


@pytest.mark.parametrize(
    ("name", "product_id", "count", "decided"),
    [
        ("b-419956.184-et-al.html", CIO_SP4_ID, 98, "2023-06-29"),
        ("b-419956.200-et-al.html", CIO_SP4_SECOND_ID, 28, "2023-07-10"),
    ],
)
def test_the_page_completes_a_list_the_listing_ended_et_al(name, product_id, count, decided):
    """The listing kept 19 numbers of each CIO-SP4 decision; the File line states them all, hyphens typed as U+2011."""
    listed = product_id.upper().replace("ET-AL", "et al")
    kept, cut = decision_numbers(listed)
    caption = read(name, product_id, listed)
    assert cut and len(kept) == 19
    assert (len(caption.numbers), len(set(caption.numbers)), caption.decided_date) == (count, count, decided)
    assert set(kept) < set(caption.numbers)
    assert all(number.startswith("B-419956.") for number in caption.numbers)


@pytest.mark.parametrize(
    ("name", "product_id", "listed", "count", "decided"),
    [
        # The list runs on to a second line under its label.
        (
            "b-421254.html",
            "b-421254,b-421254.2,b-421254.3,b-421254.4,b-421254.5,b-421254.6,b-421254.7,b-421254.8",
            None,
            8,
            "2023-02-08",
        ),
        # A protective-order notice stands between the File and Date lines.
        ("b-421764.2.html", "b-421764.2,b-421764.3,b-421764.5", None, 3, "2023-09-29"),
        # "B 414175.15": a space typed for the hyphen.
        ("b-414175.10.html", ",".join(f"b-414175.{n}" for n in range(10, 27)), None, 17, None),
        # "B-412940.29. B-412940.30": a full stop typed between two numbers.
        ("b-412940.26.html", "b-412940.26,b-412940.27,b-412940.28,b-412940.29,b-412940.30,b-412940.31", None, 6, None),
        # GAO's dates as typed: "July 3,2018", "Sept. 1, 2021", and text run on after the year.
        ("b-416195.html", "b-416195", "B-416195", 1, "2018-07-03"),
        ("b-419742.2.html", "b-419742.2", "B-419742.2", 1, "2021-09-01"),
        ("b-422697.2.html", "b-422697.2,b-422697.5,b-422697.9,b-422697.12", None, 4, "2024-10-04"),
        # A stray "File: No file chosen" above the caption is not the caption's File line.
        ("b-422216.html", "b-422216", "B-422216", 1, "2024-02-27"),
        # "April 9. 2014", and a footnote mark after the last number.
        ("b-409009.2.html", "b-409009.2,b-409009.3", None, 2, "2014-04-09"),
        (
            "b-406265.html",
            (
                "b-406265,b-406266,b-406291,b-406291.2,b-406318.1,b-406318.2,b-406343,b-406356,b-406357,b-406369,"
                "b-406371,b-406374,b-406400,b-406404,b-406428"
            ),
            None,
            15,
            None,
        ),
        # The listing's "B-414056." was cut before its suffix; the page states B-414056.3.
        ("b-414056.html", "b-414056,b-414056.2,b-414056.", "B-414056,B-414056.2,B-414056.", 3, "2017-01-31"),
    ],
)
def test_a_caption_as_gao_typed_it_still_reads(name, product_id, listed, count, decided):
    """``listed`` defaults to the id's own numbers, which the listing states for these pages."""
    caption = read(name, product_id, listed or product_id.upper())
    assert len(caption.numbers) == count
    assert decided is None or caption.decided_date == decided
    assert all(number.startswith("B-") and " " not in number for number in caption.numbers)


@pytest.mark.parametrize(
    ("name", "product_id"),
    [
        # A Federal Vacancies Violation Letter: a page with no decision block.
        ("b-321357.html", "b-321357"),
        # A decision GAO posts without its text on the page: the listing's 252-character list stays cut.
        ("b-412940.html", "b-412940," + ",".join(f"b-412940.{n}" for n in (*range(2, 20), 23, 24, 25))),
    ],
)
def test_a_page_without_a_caption_states_nothing(name, product_id):
    assert read(name, product_id) is None


@pytest.mark.parametrize(
    ("name", "product_id", "listed", "reason"),
    [
        # The listing's typo B-4184193 (for B-418419.3) is not on the page: the page and the listing disagree.
        (
            "b-418419.html",
            "b-418419,b-418419.2,b-418419.4,b-4184193",
            "B-418419,B-418419.2,B-418419.4,B-4184193",
            "file-lacks-listed-number",
        ),
        # "B-420269.1, 420269.2": a number without its B- is not read as one; nor "B0408232.4", a zero for the hyphen.
        ("b-420269.html", "b-420269,b-420269.2", None, "unreadable-file-line"),
        (
            "b-408232.html",
            "b-408232,b-408232.2,b-408232.3,b-408232.5,b-408232.6,b-408232.4",
            None,
            "unreadable-file-line",
        ),
        # Another page's bytes under this id.
        ("b-424477.html", "b-424484,b-424484.2", None, "not-this-page"),
    ],
)
def test_a_caption_that_does_not_establish_the_list_refuses(name, product_id, listed, reason):
    with pytest.raises(GaoDecisionPageError) as refused:
        read(name, product_id, listed)
    assert refused.value.reason == reason


def test_the_row_carries_the_pages_list_and_date_and_is_no_longer_cut():
    """The CIO-SP4 row from the retained 2023 listing page: 19 numbers and cut alone; 98, not cut and dated with its
    page's caption."""
    listing = parse_listing_page(
        (FIXTURES / "listings" / "gao-month-in-review" / "2023-page-48.html").read_bytes(),
        scope=GaoListingScope(2023),
        page_index=48,
    )
    _, decisions, _ = collect_listing([listing])
    (decision,) = [item for item in decisions if item.decision_numbers_cut]
    outcome = decision_outcome(decision.status)
    alone = shape_gao_decision(decision, outcome=outcome)
    assert (len(json.loads(alone["b_numbers_json"])), alone["b_numbers_truncated"], alone["decided_date"]) == (
        19,
        "true",
        None,
    )
    caption = read("b-419956.184-et-al.html", CIO_SP4_ID, decision.product_number)
    read_row = shape_gao_decision(decision, outcome=outcome, caption=caption)
    assert (len(json.loads(read_row["b_numbers_json"])), read_row["b_numbers_truncated"], read_row["decided_date"]) == (
        98,
        "false",
        "2023-06-29",
    )
    assert {
        key: value
        for key, value in read_row.items()
        if key not in {"b_numbers_json", "b_numbers_truncated", "decided_date"}
    } == {
        key: value
        for key, value in alone.items()
        if key not in {"b_numbers_json", "b_numbers_truncated", "decided_date"}
    }
