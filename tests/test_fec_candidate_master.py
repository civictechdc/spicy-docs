"""The FEC candidate master reader: the bytes it verifies, the header it checks, the rows it keys, and its refusals."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import pytest
from rulespec_artifacts import ArtifactVerificationError, LocalBlobSource

from spicy_docs.schemas.fec_candidate_history import FEC_CANDIDATE_HISTORY, project_candidate_master_row
from spicy_docs.sources.fec.candidate_master import (
    CANDIDATE_MASTER_FIELDS,
    HEADER_URL,
    candidate_master_cycles,
    candidate_master_header,
    candidate_master_url,
    iter_candidate_master_rows,
)

FIXTURES = Path(__file__).parent / "fixtures" / "fec" / "candidate_master"
HEADER = (FIXTURES / "cn_header_file.csv").read_bytes()


def _digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _capture(raw: bytes, url: str, representation: str) -> dict:
    return {
        "requestUrl": url,
        "observedAt": "2026-09-29T01:00:00+00:00",
        "responseSha256": _digest(raw),
        "byteSize": len(raw),
        "representation": representation,
    }


def _store(root: Path, *blobs: bytes, under: str | None = None) -> LocalBlobSource:
    for raw in blobs:
        path = root / "sha256" / (under or _digest(raw)).removeprefix("sha256:")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    return LocalBlobSource(root)


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    return buffer.getvalue()


def _rows(tmp_path: Path, raw: bytes, cycle: int = 2026, *, capture: dict | None = None, header: bytes = HEADER):
    return list(
        iter_candidate_master_rows(
            capture=capture or _capture(raw, candidate_master_url(cycle), "zip"),
            header_capture=_capture(header, HEADER_URL, "opaque"),
            blob_source=_store(tmp_path, raw, header),
            cycle=cycle,
        )
    )


def test_the_publishers_header_is_the_one_the_reader_maps():
    assert candidate_master_header(HEADER) == CANDIDATE_MASTER_FIELDS


@pytest.mark.parametrize("header", [HEADER + b"\nchanged\n", HEADER + b"\n" * 4096 + b"changed\n"])
def test_the_reader_checks_the_whole_header_before_yielding(tmp_path, header):
    with pytest.raises(ValueError, match="header (differs|exceeds)"):
        _rows(tmp_path, _zip({"cn.txt": ROW}), header=header)


def test_cycles_and_urls_are_the_buckets_even_years():
    cycles = candidate_master_cycles(2026)
    assert (cycles[0], cycles[-1], len(cycles)) == (1980, 2026, 24)
    assert candidate_master_url(2024).endswith("/bulk-downloads/2024/cn24.zip")
    for bad in (1978, 2025, "2024"):
        with pytest.raises(ValueError, match="even years"):
            candidate_master_url(bad)


def test_rows_are_keyed_by_the_header_with_their_byte_coordinates(tmp_path):
    raw = (FIXTURES / "cn26.zip").read_bytes()
    body = zipfile.ZipFile(io.BytesIO(raw)).read("cn.txt")
    rows = _rows(tmp_path, raw)
    assert [row["fields"]["CAND_ID"] for row in rows] == ["H0AL01055", "H0AL01097", "H0AL02087"]
    assert rows[0]["fields"]["CAND_ELECTION_YR"] == "2026" and rows[2]["fields"]["CAND_ST2"] == ""
    for row in rows:
        source = row["source"]
        assert source["sha256"] == _digest(body)
        line = body[source["byte_offset"] : source["byte_offset"] + source["byte_length"]]
        assert line.rstrip(b"\n").split(b"|") == [value.encode() for value in row["fields"].values()]
    assert project_candidate_master_row(rows[2])["street_2"] is None
    assert project_candidate_master_row(rows[2])["city"] == "MONTGOMERY"
    assert tuple(project_candidate_master_row(rows[0])) == FEC_CANDIDATE_HISTORY.columns


ROW = b"H0AL01055|CARL, JERRY LEE, JR|REP|2026|AL|H|01|O|C|C00697789|PO BOX 852138||MOBILE|AL|36685\n"


def test_a_blank_identity_refuses(tmp_path):
    raw = _zip({"cn.txt": ROW.replace(b"H0AL01055", b"", 1)})
    rows = _rows(tmp_path, raw)
    with pytest.raises(ValueError, match="blank CAND_ID"):
        project_candidate_master_row(rows[0])


@pytest.mark.parametrize("identity", ["   ", "H0@L01055"])
def test_an_unusable_identity_refuses_without_rewriting_the_source(tmp_path, identity):
    rows = _rows(tmp_path, _zip({"cn.txt": ROW.replace(b"H0AL01055", identity.encode(), 1)}))
    assert rows[0]["fields"]["CAND_ID"] == identity
    with pytest.raises(ValueError):
        project_candidate_master_row(rows[0])


def test_literal_quotes_duplicate_rows_and_late_refusal_keep_their_meaning(tmp_path):
    literal = ROW.replace(b"CARL, JERRY LEE, JR", b'"LITERAL QUOTES"')
    rows = _rows(tmp_path, _zip({"cn.txt": literal * 2}))
    assert [r["fields"]["CAND_NAME"] for r in rows] == ['"LITERAL QUOTES"'] * 2
    assert rows[0]["source"]["byte_offset"] == 0
    assert rows[1]["source"]["byte_offset"] == len(literal)
    with pytest.raises(ValueError, match="2 fields"):
        _rows(tmp_path, _zip({"cn.txt": literal + b"wrong|width\n"}))


@pytest.mark.parametrize(
    ("members", "match"),
    [
        ({"cn.txt": ROW, "extra.txt": ROW}, "entry count"),
        ({"other.txt": ROW}, "member identity"),
        ({"cn.txt": b""}, "no rows"),
        ({"cn.txt": b"H0AL01055|NAME|REP|2026|AL|H|01|O|C|C0000000|PO BOX||\n"}, "13 fields"),
        ({"cn.txt": ROW.replace(b"CARL", b"C\xe9RL")}, "utf-8"),
        ({"cn.txt": ROW.replace(b"CARL", b"CA\rL")}, "literal pipe-delimited"),
    ],
)
def test_the_reader_refuses_what_is_not_a_candidate_master(tmp_path, members, match):
    with pytest.raises(ValueError, match=match):
        _rows(tmp_path, _zip(members))


def test_the_reader_refuses_another_cycles_or_representations_capture(tmp_path):
    raw = _zip({"cn.txt": ROW})
    with pytest.raises(ValueError, match="not this cycle"):
        _rows(tmp_path, raw, capture=_capture(raw, candidate_master_url(2024), "zip"))
    with pytest.raises(ValueError, match="not this cycle"):
        _rows(tmp_path, raw, capture=_capture(raw, candidate_master_url(2026), "opaque"))


def test_a_redirect_cannot_change_the_selected_cycle(tmp_path):
    raw = _zip({"cn.txt": ROW})
    capture = {**_capture(raw, candidate_master_url(2026), "zip"), "resolvedUrl": candidate_master_url(2024)}
    with pytest.raises(ValueError, match="resolved to a different selected file"):
        _rows(tmp_path, raw, capture=capture)
    assert _rows(tmp_path, raw, capture={**capture, "resolvedUrl": candidate_master_url(2026)})[0]["cycle"] == 2026


def test_the_reader_verifies_the_retained_bytes_it_reads(tmp_path):
    raw = _zip({"cn.txt": ROW})
    stated = "sha256:" + "0" * 64
    source = _store(tmp_path, HEADER)
    _store(tmp_path, raw, under=stated)  # the real bytes, filed under a digest they do not have
    with pytest.raises(ArtifactVerificationError, match="content address"):
        list(
            iter_candidate_master_rows(
                capture={**_capture(raw, candidate_master_url(2026), "zip"), "responseSha256": stated},
                header_capture=_capture(HEADER, HEADER_URL, "opaque"),
                blob_source=source,
                cycle=2026,
            )
        )
    stretched = {**_capture(raw, candidate_master_url(2026), "zip"), "byteSize": len(raw) + 1}
    with pytest.raises(ValueError, match="stated byte size"):
        _rows(tmp_path / "size", raw, capture=stretched)
