"""Byte witnesses retain ambiguity and do not certify document content."""

import pytest

from spicy_docs.reading.pdf_bytes import assess_pdf_bytes


def complete_pdf(prefix=b"%PDF-1.7\n"):
    offset = len(prefix)
    return (
        prefix
        + b"xref\n0 1\n0000000000 65535 f\ntrailer\n<< /Size 1 >>\nstartxref\n"
        + str(offset).encode()
        + b"\n%%EOF\n"
    )


def test_short_linearized_source_and_zero_tail_are_distinct_byte_facts():
    short = b"%PDF-1.7\n1 0 obj <</Linearized 1/L 100000>>\nstream\npartial"
    facts = assess_pdf_bytes(short)
    assert facts.byte_size == len(short) and facts.declared_linearized_bytes == 100000
    assert "shorter_than_linearized_length" in facts.issues
    assert "missing_pdf_trailer" in facts.issues
    assert facts.trailing_zero_bytes == 0
    zeros = assess_pdf_bytes(short + b"\0" * 54818)
    assert "zero_filled_tail" in zeros.issues
    assert zeros.trailing_zero_bytes == 54818 and zeros.zero_tail_scan_complete


def test_larger_appended_revision_is_not_shorter_than_old_linearization_length():
    facts = assess_pdf_bytes(complete_pdf(b"%PDF-1.7\n1 0 obj <</Linearized 1/L 20>>endobj\n"))
    assert facts.byte_size > facts.declared_linearized_bytes
    assert facts.eof_in_tail and facts.terminal_xref_offset is not None
    assert facts.issues == ()


def test_zero_suffix_budget_reports_a_lower_bound():
    facts = assess_pdf_bytes(b"%PDF-1.7\n" + b"\0" * 100000)
    assert facts.trailing_zero_bytes == 65536 and not facts.zero_tail_scan_complete
    assert "zero_filled_tail" in facts.issues


def test_reader_does_not_treat_an_earlier_eof_as_a_final_xref():
    body = complete_pdf() + b"1 0 obj\n<< /Length 2000 >>\nstream\ntruncated update"
    facts = assess_pdf_bytes(body)
    assert facts.eof_in_tail
    assert facts.terminal_xref_offset is None
    assert facts.issues == ("terminal_xref_not_verified",)


def test_empty_and_wrong_format_remain_explicit():
    assert assess_pdf_bytes(b"").issues == ("empty_pdf_response",)
    assert assess_pdf_bytes(b"<html>Not a PDF</html>").issues == ("missing_pdf_header",)
    with pytest.raises(TypeError):
        assess_pdf_bytes("%PDF-1.7")
    with pytest.raises(ValueError):
        assess_pdf_bytes(b"%PDF-1.7", trailer_window=True)


def test_a_single_terminal_zero_is_a_fact_not_a_zero_filled_tail():
    facts = assess_pdf_bytes(b"%PDF-1.7\nstream\ncompressed\x00")
    assert facts.trailing_zero_bytes == 1 and facts.zero_tail_scan_complete
    assert "zero_filled_tail" not in facts.issues
