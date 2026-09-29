"""The FEC candidate master: one row per candidate per two-year cycle, from the bulk ``cn<yy>.zip`` files.

The bulk bucket holds one file per cycle, each a ZIP whose only member is ``cn.txt``:
pipe-delimited rows with no header and literal quotes, whose fields
``cn_header_file.csv`` names. The reading rules mirror
:mod:`spicy_docs.sources.fec.committee_master` exactly: the header file is the
only statement of what each position means, quotes are data, fields stay the
publisher's literal strings, and retained bytes are read through a blob source
that verifies them by digest.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from spicy_docs.sources.fec.bulk_profile import MAX_DECODED_BYTES
from spicy_docs.sources.fec.catalog import BUCKET_URL
from spicy_docs.sources.fec.delimited import delimited_rows, selected_stream
from spicy_docs.sources.fec.originals import original_capture

#: ``cn_header_file.csv``, in order (retained 2026-09-12 as sha256:86fe00a8…).
CANDIDATE_MASTER_FIELDS: tuple[str, ...] = (
    "CAND_ID",
    "CAND_NAME",
    "CAND_PTY_AFFILIATION",
    "CAND_ELECTION_YR",
    "CAND_OFFICE_ST",
    "CAND_OFFICE",
    "CAND_OFFICE_DISTRICT",
    "CAND_ICI",
    "CAND_STATUS",
    "CAND_PCC",
    "CAND_ST1",
    "CAND_ST2",
    "CAND_CITY",
    "CAND_ST",
    "CAND_ZIP",
)
HEADER_URL = f"{BUCKET_URL}bulk-downloads/data_dictionaries/cn_header_file.csv"
#: The bulk bucket files masters from 1980; 1976/1978 exist only in the OpenFEC dump (gap 8, decision 53).
FIRST_CYCLE = 1980
ENCODING = "utf-8"
#: The one member every cycle's ZIP holds.
MEMBER = {"ordinal": 0, "name": "cn.txt"}
#: The longest committee-master row measured 408 bytes; candidate rows stay in that class.
MAX_RECORD_BYTES = 16 * 1024
#: The header file is 180 bytes.
MAX_HEADER_BYTES = 4 * 1024


def _cycle(cycle: int) -> int:
    if type(cycle) is not int or cycle < FIRST_CYCLE or cycle % 2:
        raise ValueError(f"FEC candidate master cycles are even years from {FIRST_CYCLE}")
    return cycle


def candidate_master_cycles(through: int) -> tuple[int, ...]:
    """Every cycle from 1980 through ``through``: the even years the bucket files the candidate master by."""
    return tuple(range(FIRST_CYCLE, _cycle(through) + 1, 2))


def candidate_master_url(cycle: int) -> str:
    """The bucket URL of one cycle's candidate master, ``bulk-downloads/<cycle>/cn<yy>.zip``."""
    return f"{BUCKET_URL}bulk-downloads/{_cycle(cycle)}/cn{cycle % 100:02d}.zip"


def candidate_master_header(raw: bytes) -> tuple[str, ...]:
    """Read ``cn_header_file.csv`` and refuse any field list but :data:`CANDIDATE_MASTER_FIELDS`.

    The data files carry no header, so this is the only statement of what each position means; a publisher change
    must stop a reader, not shift every column.
    """
    rows = [row for row in csv.reader(io.StringIO(raw.decode(ENCODING))) if row]
    if rows != [list(CANDIDATE_MASTER_FIELDS)]:
        raise ValueError("FEC candidate master header differs from the fields this reader maps")
    return CANDIDATE_MASTER_FIELDS


@contextmanager
def _retained(blob_source, capture: Mapping):
    """Open retained bytes by their digest, which the blob source verifies, and hold them to the stated size."""
    with blob_source.open(capture["responseSha256"]) as stream:
        size = stream.seek(0, io.SEEK_END)
        stream.seek(0)
        if size != capture["byteSize"]:
            raise ValueError("FEC retained original differs from its stated byte size")
        yield stream


def iter_candidate_master_rows(*, capture: Mapping, header_capture: Mapping, blob_source, cycle: int) -> Iterator[dict]:
    """Yield each row of one cycle's retained file as ``{cycle, fields, source}``, fields keyed by the header.

    ``capture`` and ``header_capture`` are the retained originals' capture facts: the cycle's own ZIP, requested at
    :func:`candidate_master_url`, and ``cn_header_file.csv`` at :data:`HEADER_URL`. ``blob_source`` opens each by
    its digest and must verify it, as ``rulespec_artifacts.LocalBlobSource`` does; its size must match too. The
    header is read and checked here. ``source`` gives the member's sha256 and the row's byte offset and length.

    It refuses a ZIP with any member but ``cn.txt``, a member with no rows, a row of another width, and bytes that
    are not UTF-8 or not literal pipe-delimited text. Only natural exhaustion establishes a complete parse: a
    refusal part-way stops the reader after earlier rows were yielded, so keep nothing from a file until it ends.
    """
    capture, header_capture = original_capture(capture), original_capture(header_capture)
    if capture["requestUrl"] != candidate_master_url(cycle) or capture["representation"] != "zip":
        raise ValueError("FEC candidate master capture is not this cycle's ZIP")
    if header_capture["requestUrl"] != HEADER_URL or header_capture["representation"] != "opaque":
        raise ValueError("FEC candidate master header capture is not cn_header_file.csv")
    with _retained(blob_source, header_capture) as stream:
        candidate_master_header(stream.read(MAX_HEADER_BYTES))
    rows = 0
    with (
        _retained(blob_source, capture) as original,
        selected_stream(
            original, capture=capture, member=MEMBER, max_members=1, max_decoded_bytes=MAX_DECODED_BYTES
        ) as (decoded, _, sha256),
    ):
        try:
            for row in delimited_rows(
                decoded,
                sha256=sha256,
                encoding=ENCODING,
                delimiter="|",
                quoting="literal",
                max_record_bytes=MAX_RECORD_BYTES,
            ):
                fields = row["fields"]
                if len(fields) != len(CANDIDATE_MASTER_FIELDS):
                    raise ValueError(
                        f"FEC candidate master row has {len(fields)} fields, not {len(CANDIDATE_MASTER_FIELDS)}"
                    )
                rows += 1
                yield {
                    "cycle": cycle,
                    "fields": dict(zip(CANDIDATE_MASTER_FIELDS, fields, strict=True)),
                    "source": row["source"],
                }
        except csv.Error as error:
            raise ValueError(f"FEC candidate master row is not literal pipe-delimited text: {error}") from error
    if not rows:
        raise ValueError("FEC candidate master member has no rows")


__all__ = [
    "CANDIDATE_MASTER_FIELDS",
    "FIRST_CYCLE",
    "HEADER_URL",
    "candidate_master_cycles",
    "candidate_master_header",
    "candidate_master_url",
    "iter_candidate_master_rows",
]
