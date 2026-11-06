"""Native House payments, summaries and headerless continuations from retained pages."""

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from spicy_docs.reading.house_disbursements_pdf import iter_house_disbursements_pages

FIXTURES = Path(__file__).parent / "fixtures/house_disbursements"
PROVENANCE = json.loads((FIXTURES / "pdf-review-provenance.json").read_text())["excerpts"]


def read(year):
    source = next(source for source in PROVENANCE if source["file"].startswith(f"house-{year}-"))
    body = (FIXTURES / source["file"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
    pages = iter_house_disbursements_pages(
        body,
        report_period_start=date.fromisoformat(source["report_period_start"]),
        report_period_end=date.fromisoformat(source["report_period_end"]),
        source_page_numbers=dict(enumerate(source["original_pages"], 1)),
    )
    return {page["source_page"]: page for page in pages}


def test_printed_ditto_and_separate_money_columns_keep_their_source_witnesses():
    page = read(2009)[9]
    summary = next(row for row in page["records"] if row["row_kind"] == "summary")
    assert summary["description"] == "PRINTING AND REPRODUCTION"
    assert summary["ytd_amount"] == summary["qtd_amount"] == "80.00"
    assert summary["amount"] is None
    ditto = next(row for row in page["records"] if row["amount"] == "3876.75")
    assert ditto["vendor_name"] == "STRATTON DESIGN SOURCE, INC."
    assert ditto["raw_fields"]["vendor_name"].startswith("DO ")
    assert ditto["service_start_date"] == "2006-10-04"
    assert ditto["normalizations"][0]["rule"] == "printed-ditto-payee"
    assert ditto["normalizations"][0]["witness"]["source_page"] == 9


def test_negative_credit_and_blank_transfer_payee_remain_separate_transactions():
    page = read(2015)[12]
    credit = next(row for row in page["records"] if row["amount"] == "-242.75")
    assert credit["row_kind"] == "transaction" and credit["transaction_date"] == "2015-11-06"
    assert credit["vendor_name"] == "HALEY, KATHERINE C."
    assert credit["document"] == "00822410" and credit["data_source"] == "AP"
    transfer = next(row for row in page["records"] if row["amount"] == "5960.80")
    assert transfer["vendor_name"] is None and transfer["document"] == "PIX0053371"
    assert transfer["description"] == "PHOTOGRAPHIC (TRANSFER)"
    salary = next(row for row in page["records"] if row["vendor_name"] == "STRONG,ASHLEE A")
    assert salary["amount"] == "25000.00"
    assert salary["document"] is salary["data_source"] is salary["transaction_date"] is None
    assert salary["service_start_date"] == "2015-11-01"


def test_headerless_pages_inherit_columns_and_context_only_with_contiguous_printed_pages():
    pages = read(2015)
    assert pages[11]["header_basis"] == pages[13]["header_basis"] == "previous_contiguous_printed_page"
    assert pages[11]["printed_page"] == "3"
    assert all(row["organization"] == "OFFICE OF THE SPEAKER" for row in pages[11]["records"])
    assert all(row["cost_category"] == "PERSONNEL COMPENSATION" for row in pages[11]["records"])
    assert pages[13]["records"][-1]["row_kind"] == "organization_total"
    assert pages[13]["records"][-1]["qtd_amount"] == "1705746.19"
    assert all(row["program"] is None for row in pages[50]["records"])
    assert all("program_context_unresolved" in row["issues"] for row in pages[50]["records"])


def test_blank_date_transfer_keeps_its_data_source_voucher_and_blank_payee():
    body = (FIXTURES / "house-2015-blank-date-transfer.pdf").read_bytes()
    provenance = json.loads((FIXTURES / "house-2015-blank-date-transfer.provenance.json").read_text())
    assert "sha256:" + hashlib.sha256(body).hexdigest() == provenance["fixture_sha256"]
    (page,) = iter_house_disbursements_pages(
        body,
        report_period_start=date(2015, 10, 1),
        report_period_end=date(2015, 12, 31),
        source_page_numbers={1: 1506},
    )
    transfer = next(row for row in page["records"] if row["document"] == "FRM0053014")
    assert transfer["data_source"] == "GL" and transfer["amount"] == "31.00"
    assert transfer["vendor_name"] is transfer["transaction_date"] is None
    assert transfer["service_start_date"] is transfer["service_end_date"] is None
    assert transfer["description"] == "FRAMING (TRANSFER)"
    assert transfer["raw_fields"]["transaction_date"] == ""


def test_typesetting_shift_starts_new_office_before_its_summary_and_payroll():
    pages = read(2013)
    first = pages[27]
    assert first["lines"][15]["role"] == "office_heading"
    assert first["lines"][16]["role"] == "program_heading"
    assert all(row["organization"] == "DEMOCRATIC CAUCUS" for row in first["records"] if row["line"] < 16)
    changed_section = [row for row in first["records"] if row["line"] > 16]
    changed_section.extend(pages[28]["records"])
    changed_section.extend(pages[29]["records"])
    changed_section.extend(row for row in pages[30]["records"] if row["line"] < 18)
    assert len(changed_section) == 130
    assert all(row["organization"] == "REPUBLICAN CONFERENCE" for row in changed_section)
    assert all(row["program"] == "GENERAL EXPENDITURES" for row in changed_section)
    assert all("program_context_unresolved" not in row["issues"] for row in changed_section)
    assert changed_section[-1]["row_kind"] == "organization_total"
    assert changed_section[-1]["qtd_amount"] == "344981.85"
    next_office = next(row for row in pages[30]["records"] if row["line"] > 18)
    assert next_office["organization"] == "OFFICE OF THE MAJORITY LEADER"
    assert next_office["fiscal_or_legislative_year"] == "2013"


@pytest.mark.parametrize("year", [2009, 2013, 2015])
def test_source_words_are_never_lost_or_double_counted(year):
    for page in read(year).values():
        indices = [index for line in page["lines"] for index in line["word_indices"]]
        indices.extend(page["outside_ledger_word_indices"])
        assert sorted(indices) == list(range(len(page["words"])))
