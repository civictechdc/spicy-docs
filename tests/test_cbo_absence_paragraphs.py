"""The publisher's single-newline HTML paragraphs keep their own reasons."""

import re
from hashlib import sha256
from pathlib import Path

import pytest

from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.interpretation.cbo_estimates import read_cbo_estimate

FIXTURE = Path(__file__).parent / "fixtures/cbo_estimates/CRPT-119hrpt758.htm"
REASON = """    1. Cost of Legislation and the Congressional Budget Act. Pursuant
to clause 3(c)(2) of House rule XIII and section 308(a) of the
Congressional Budget Act of 1974, and pursuant to clause 3(c)(3) of
House rule XIII and section 402 of the Congressional Budget Act of
1974, the Committee has requested but not received from the Director of
the Congressional Budget Office a budgetary analysis and a cost
estimate of this bill."""


def _old_paragraphs(text):
    """Frozen prior blank-line scanner; independent of the changed pattern."""
    start = 0
    for boundary in re.finditer(r"\n{2,}", text):
        yield start, boundary.start()
        start = boundary.end()
    yield start, len(text)


def test_retained_html_reason_ends_before_the_next_indented_paragraph():
    original = FIXTURE.read_bytes()
    assert sha256(original).hexdigest() == "bf716d85bc680819ae654c2cd3f0b4e1d2fd309dab1e0bb28f30b63722d052e6"
    text = rendition_text(original, rendition="htm", media_type="text/html").text
    assert REASON + "\n    2. General Performance" in text
    # The old scanner returned nearly the whole report, including unrelated law.
    old = [text[a:b].strip() for a, b in _old_paragraphs(text) if REASON in text[a:b]]
    assert len(old) == 1 and len(old[0]) == 12416
    finding = read_cbo_estimate(text)
    assert finding.absence_reason == REASON.strip()
    start = text.index(REASON)
    assert finding.absence_span == (start, start + len(REASON))
    assert finding.absence_rule == "not_received"
    assert not finding.report_states_estimate and not finding.letters


def test_a_soft_wrap_stays_inside_the_reason():
    text = "    1. The Congressional Budget Office estimate\nwas not available when this report was filed.\n    2. Another paragraph."
    finding = read_cbo_estimate(text)
    assert finding.absence_reason == text[: text.index("\n    2.")].strip()


def test_cbo_and_absence_words_in_different_paragraphs_are_not_one_reason():
    text = "    1. The Congressional Budget Office supplied its estimate.\n    2. The separate witness statement was not available."
    assert read_cbo_estimate(text).absence_reason is None


@pytest.mark.parametrize("rendition", ("htm", "txt"))
def test_four_space_continuation_without_numbering_keeps_the_whole_reason(rendition):
    text = "    The Congressional Budget Office estimate\n    was not available when this report was filed."
    original = (f"<html><body><pre>{text}</pre></body></html>" if rendition == "htm" else text).encode()
    derived = rendition_text(original, rendition=rendition).text
    assert read_cbo_estimate(derived).absence_reason == text.strip()


def test_blank_line_boundary_and_unindented_continuations_keep_prior_scanner_units():
    text = "A preface.\n\nThe Congressional Budget Office estimate\nwas not available in time.\n\nNext paragraph."
    old = list(_old_paragraphs(text))
    finding = read_cbo_estimate(text)
    assert finding.absence_span == old[1]
    assert finding.absence_reason == text[slice(*old[1])].strip()
