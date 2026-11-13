"""Literal archive admission; live cohort qualification stays in retained evidence."""

import csv
import io
import zipfile

import pytest

from spicy_docs.sources.usaspending_awards import UsaspendingArchiveError, digest, read_transaction_archive

HEADER = [
    "assistance_transaction_unique_key",
    "assistance_award_unique_key",
    "action_date",
    "action_date_fiscal_year",
    "federal_action_obligation",
    "awarding_agency_code",
    "last_modified_date",
    "unknown_extension",
]
ROW = ["T1", "A1", "2025-01-02", "2025", "-12.34", "513", "2026-01-01", ""]


def original(header=HEADER, rows=None, name="records.csv"):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(header)
    writer.writerows([ROW] if rows is None else rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, b"\xef\xbb\xbf" + stream.getvalue().encode())
    return out.getvalue()


def read(body, **kwargs):
    return read_transaction_archive(body, sha256=digest(body), award_family="assistance", **kwargs)


def test_literal_cells_extensions_multiline_coordinates_and_valid_empty():
    result = read(original(rows=[ROW, [*ROW[:-1], 'literal "quote"\nnext line']]))
    assert result.rows[0].cells[4:] == ("-12.34", "513", "2026-01-01", "")
    assert (result.rows[1].line_start, result.rows[1].line_end) == (3, 4)
    assert result.members[0].added_columns == ("unknown_extension",)
    assert result.members[0].missing_columns
    assert result.rows[1].cells[-1] == 'literal "quote"\nnext line'
    assert read(original(rows=[])).rows == ()


@pytest.mark.parametrize(
    "body",
    [
        original(header=[*HEADER, HEADER[0]], rows=[[*ROW, "other"]]),
        original(header=HEADER[1:], rows=[ROW[1:]]),
        original(rows=[ROW[:-1]]),
        original(header=[*HEADER, "subaward_number"], rows=[[*ROW, "S1"]]),
        original(header=[*HEADER, "contract_transaction_unique_key"], rows=[[*ROW, "C1"]]),
        original(name="../records.csv"),
        original(name="funding.json"),
        original()[:-20],
    ],
)
def test_header_grain_member_and_truncation_refuse_atomically(body):
    with pytest.raises(UsaspendingArchiveError):
        read(body)


def test_identity_row_expansion_and_duplicate_member_bounds():
    body = original(rows=[ROW, ROW])
    with pytest.raises(UsaspendingArchiveError, match="max_rows"):
        read(body, max_rows=1)
    with pytest.raises(UsaspendingArchiveError):
        read(body, max_decoded_bytes=10)
    with pytest.raises(UsaspendingArchiveError, match="SHA-256"):
        read_transaction_archive(body, sha256="sha256:" + "0" * 64, award_family="assistance")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a/records.csv", b"a")
        archive.writestr("b/records.csv", b"b")
    with pytest.raises(UsaspendingArchiveError, match="repeats"):
        read(out.getvalue())


def test_corrupt_ignored_tail_is_not_a_partial_success():
    body = bytearray(original())
    # Corrupt the member payload while preserving the ZIP directory.
    body[50] ^= 0xFF
    with pytest.raises((UsaspendingArchiveError, zipfile.BadZipFile)):
        read(bytes(body))
