"""Literal rows from one retained USAspending transaction ZIP, before money interpretation.

Header names come from the publisher's CC0 mappings, without importing Django.
The caller selects the archive version and full/delta meaning; filenames do not
establish either. This bounded reader never acquires or combines archives.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.resources import files
from pathlib import PurePosixPath

from spicy_docs.reading.zip_archive import archive_members, open_archive, read_member


class UsaspendingArchiveError(ValueError):
    """An archive cannot establish the selected literal transaction records."""


@dataclass(frozen=True)
class TransactionMember:
    name: str
    sha256: str
    header: tuple[str, ...]
    added_columns: tuple[str, ...]
    missing_columns: tuple[str, ...]


@dataclass(frozen=True)
class TransactionRow:
    member: str
    record_number: int
    line_start: int
    line_end: int
    cells: tuple[str, ...]


@dataclass(frozen=True)
class TransactionArchive:
    sha256: str
    award_family: str
    members: tuple[TransactionMember, ...]
    rows: tuple[TransactionRow, ...]


def digest(body: bytes) -> str:
    return "sha256:" + hashlib.sha256(body).hexdigest()


@contextmanager
def _checked_archive(body, **bounds):
    try:
        with open_archive(body, **bounds) as archive:
            yield archive
    except (zipfile.BadZipFile, zlib.error) as error:
        raise UsaspendingArchiveError("USAspending ZIP is corrupt") from error


def read_transaction_archive(
    body: bytes,
    *,
    sha256: str,
    award_family: str,
    max_bytes: int = 8 * 1024 * 1024,
    max_decoded_bytes: int = 32 * 1024 * 1024,
    max_rows: int = 50_000,
) -> TransactionArchive:
    """Atomically read all CSV members, preserving blanks, signs and coordinates.

    Bounds cover the entire selected ZIP, including CRC checks of every member.
    Unknown columns survive with drift metadata. Missing identity/date/obligation
    fields, another record grain, duplicate headers and malformed rows refuse.
    Repeated native transaction keys survive here for downstream revision policy.
    """
    if award_family not in {"assistance", "contracts"}:
        raise UsaspendingArchiveError("Select assistance or contracts explicitly")
    if type(max_rows) is not int or max_rows <= 0:
        raise UsaspendingArchiveError("max_rows must be positive")
    if not isinstance(body, bytes) or digest(body) != sha256:
        raise UsaspendingArchiveError("Archive differs from its selected SHA-256")
    baseline = json.loads(files(__package__).joinpath("usaspending_transaction_headers.json").read_text())
    known = baseline["headers"][award_family]
    prefix = "assistance" if award_family == "assistance" else "contract"
    required = {
        f"{prefix}_transaction_unique_key",
        f"{prefix}_award_unique_key",
        "action_date",
        "action_date_fiscal_year",
        "federal_action_obligation",
        "awarding_agency_code",
        "last_modified_date",
    }
    members, rows = [], []
    with _checked_archive(
        body,
        max_bytes=max_bytes,
        max_entries=32,
        max_entry_bytes=max_decoded_bytes,
        max_total_bytes=max_decoded_bytes,
        error_type=UsaspendingArchiveError,
        label="USAspending transaction archive",
    ) as archive:
        for info in archive_members(archive, max_entries=32, error_type=UsaspendingArchiveError, label="USAspending"):
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts or "\\" in info.filename or name.suffix.lower() != ".csv":
                raise UsaspendingArchiveError("Transaction archive contains an unsupported member")
            raw = read_member(
                archive, info, max_bytes=max_decoded_bytes, error_type=UsaspendingArchiveError, label="USAspending CSV"
            )
            try:
                reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
                header = tuple(next(reader))
                if not all(header) or len(set(header)) != len(header) or not required <= set(header):
                    raise UsaspendingArchiveError("Transaction header is duplicate, blank or missing required fields")
                # A merged funding/award/subaward file must not masquerade as transactions.
                if any(c.startswith("subaward_") or c == "allocation_transfer_agency_identifier_code" for c in header):
                    raise UsaspendingArchiveError("Transaction header mixes another record grain")
                opposite = "contract" if prefix == "assistance" else "assistance"
                if f"{opposite}_transaction_unique_key" in header:
                    raise UsaspendingArchiveError("Transaction header mixes award families")
                members.append(
                    TransactionMember(
                        info.filename,
                        digest(raw),
                        header,
                        tuple(c for c in header if c not in known),
                        tuple(c for c in known if c not in header),
                    )
                )
                previous_line = reader.line_num
                for number, cells in enumerate(reader, 1):
                    if len(cells) != len(header):
                        raise UsaspendingArchiveError("CSV row width differs from its header")
                    rows.append(TransactionRow(info.filename, number, previous_line + 1, reader.line_num, tuple(cells)))
                    previous_line = reader.line_num
                    if len(rows) > max_rows:
                        raise UsaspendingArchiveError("Transaction archive exceeds max_rows")
            except (UnicodeError, csv.Error, StopIteration) as error:
                raise UsaspendingArchiveError("Transaction member is not a complete UTF-8 CSV") from error
    if not members:
        raise UsaspendingArchiveError("Transaction archive contains no CSV members")
    return TransactionArchive(sha256, award_family, tuple(members), tuple(rows))
