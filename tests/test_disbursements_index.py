"""Reporting intervals use stated dates, including malformed publisher labels."""

import pytest

from spicy_docs.sources.disbursements_index import read_report_period


@pytest.mark.parametrize(
    ("text", "chamber", "start", "end", "issues"),
    [
        ("April 1, 2026 to June 30, 2026", "house", "2026-04-01", "2026-06-30", ()),
        ("October 1, 2025 to March 31, 2026", "senate", "2025-10-01", "2026-03-31", ()),
        ("April 1, 2011 through September 30, 2011", "senate", "2011-04-01", "2011-09-30", ()),
        ("April 1, 2023 to June, 2023", "house", "2023-04-01", None, ("incomplete_period",)),
        ("April, 2023 to June 30, 2023", "house", None, None, ("incomplete_period",)),
        ("October 1, 2013 through December 30, 2013", "house", "2013-10-01", "2013-12-30", ("non_quarter_period",)),
        ("January 1, 2023 to February 29, 2023", "house", "2023-01-01", None, ("invalid_calendar_date",)),
        (
            "October 1, 2025 to March 31, 2025",
            "senate",
            "2025-10-01",
            "2025-03-31",
            ("reversed_period", "non_semiannual_period"),
        ),
        ("2026q2_singlevolume.pdf", "house", None, None, ("incomplete_period",)),
        ("April 1, 2026 June 30, 2026 July 1, 2026", "house", None, None, ("ambiguous_period",)),
    ],
)
def test_source_dates_are_read_without_silent_calendar_repair(text, chamber, start, end, issues):
    result = read_report_period(text, chamber=chamber)
    assert (result.period_start, result.period_end, result.period_issues) == (start, end, issues)


def test_chamber_is_explicit():
    with pytest.raises(ValueError, match="chamber"):
        read_report_period("April 1, 2026 to June 30, 2026", chamber="unknown")
