"""Offline streaming bulk ZIP tests for SEC EDGAR submissions.zip and companyfacts.zip."""

import io
import json
import zipfile
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from spicy_docs.sources import sec_edgar as sec

FIXTURES = Path(__file__).parent / "fixtures/sec_edgar"


def _make_zip(members: list[tuple[str, bytes]], *, compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as zf:
        for name, data in members:
            zf.writestr(name, data)
    return buf.getvalue()


def test_iter_submissions_zip_streams_root_and_continuation_and_preserves_amendments(tmp_path):
    apple = json.loads((FIXTURES / "submissions.json").read_bytes())
    continuation_payload = deepcopy(apple["filings"]["recent"])
    continuation_payload["accessionNumber"] = [
        "0000320193-22-000108",
        "0000320193-21-000105",
        "0000320193-20-000096",
        "0000320193-19-000119",
    ]
    apple["filings"]["files"] = [
        {
            "name": "CIK0000320193-submissions-001.json",
            "filingCount": 4,
            "filingFrom": "2019-11-01",
            "filingTo": "2022-11-01",
        }
    ]
    other = deepcopy(apple)
    other["cik"] = "0000789019"
    other["name"] = "MICROSOFT CORP"
    other["filings"]["files"] = []
    other["filings"]["recent"]["accessionNumber"] = [
        "0000789019-24-000010",
        "0000789019-23-000011",
        "0000789019-23-000012",
        "0000789019-23-000013",
    ]

    zip_path = tmp_path / "submissions.zip"
    zip_path.write_bytes(
        _make_zip(
            [
                ("CIK0000320193.json", json.dumps(apple).encode()),
                ("CIK0000320193-submissions-001.json", json.dumps(continuation_payload).encode()),
                ("CIK0000789019.json", json.dumps(other).encode()),
            ]
        )
    )

    members = list(sec.iter_submissions_zip(zip_path))
    assert [(m.member_name, m.issuer_cik, m.continuation) for m in members] == [
        ("CIK0000320193.json", "0000320193", None),
        ("CIK0000320193-submissions-001.json", "0000320193", "CIK0000320193-submissions-001.json"),
        ("CIK0000789019.json", "0000789019", None),
    ]
    root_page = members[0].page
    assert root_page.metadata["name"] == "Apple Inc."
    assert root_page.rows[0]["accessionNumber"] == "0000320193-24-000123"
    assert root_page.rows[2]["reportDate"] == ""
    assert root_page.rows[3]["form"] == "8-K/A"
    assert len(members[1].page.rows) == 4

    filtered = list(sec.iter_submissions_zip(zip_path, ciks=["789019"]))
    assert [m.issuer_cik for m in filtered] == ["0000789019"]
    assert filtered[0].page.metadata["name"] == "MICROSOFT CORP"


def test_iter_companyfacts_zip_preserves_units_periods_instants_and_multiplicity(tmp_path):
    apple_facts = json.loads((FIXTURES / "companyfacts.json").read_bytes())
    # Add competing/amended observation on the exact same instant and null value to verify multiplicity survives.
    apple_facts["facts"]["us-gaap"]["Assets"]["units"]["USD"].append(
        {
            "end": "2024-09-28",
            "val": 364980000123,
            "accn": "0000320193-25-000080",
            "fy": 2025,
            "fp": "FY",
            "form": "10-K/A",
            "filed": "2025-11-10",
        }
    )
    other_facts = {
        "cik": 789019,
        "entityName": "MICROSOFT CORP",
        "facts": {
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "label": "Shares Outstanding",
                    "description": "Shares",
                    "units": {
                        "shares": [
                            {
                                "end": "2024-06-30",
                                "val": 7430000000,
                                "accn": "0000789019-24-000010",
                                "form": "10-K",
                                "filed": "2024-07-30",
                            }
                        ]
                    },
                }
            }
        },
    }

    zip_path = tmp_path / "companyfacts.zip"
    zip_path.write_bytes(
        _make_zip(
            [
                ("CIK0000320193.json", json.dumps(apple_facts).encode()),
                ("CIK0000789019.json", json.dumps(other_facts).encode()),
            ]
        )
    )

    members = list(sec.iter_companyfacts_zip(zip_path))
    assert [(m.member_name, m.issuer_cik) for m in members] == [
        ("CIK0000320193.json", "0000320193"),
        ("CIK0000789019.json", "0000789019"),
    ]
    all_obs = list(sec.fact_observations(members[0].companyfacts))
    # Instants lack 'start', durations retain 'start' and 'end', competing observations on same end date all survive.
    assets_obs = [obs for obs in all_obs if obs[1] == "Assets"]
    assert len(assets_obs) == 11
    assert "start" not in assets_obs[0][5]
    assert assets_obs[-1][5]["form"] == "10-K/A"
    assert assets_obs[-1][5]["val"] == 364980000123
    eps_obs = [obs for obs in all_obs if obs[1] == "EarningsPerShareDiluted"]
    assert eps_obs[0][2] == "USD/shares"
    assert eps_obs[0][5]["start"] == "2022-09-25" and eps_obs[0][5]["end"] == "2023-09-30"
    assert isinstance(eps_obs[0][5]["val"], Decimal)


def test_bulk_zip_streams_member_by_member_without_reading_full_archive_into_memory():
    apple_sub = (FIXTURES / "submissions.json").read_bytes()
    body = _make_zip([("CIK0000320193.json", apple_sub)])

    class _SeekableNoReadAll(io.BytesIO):
        def read(self, size=-1):
            if size is None or size < 0:
                raise AssertionError("bulk reader must not read the whole archive into memory")
            return super().read(size)

    stream = _SeekableNoReadAll(body)
    members = list(sec.iter_submissions_zip(stream))
    assert len(members) == 1 and members[0].issuer_cik == "0000320193"


def test_bulk_zip_refuses_corrupt_unexpected_oversized_and_mismatched_entries():
    apple_sub = (FIXTURES / "submissions.json").read_bytes()
    apple_facts = (FIXTURES / "companyfacts.json").read_bytes()

    # Unexpected entry name
    with pytest.raises(sec.EdgarError, match="unexpected entry"):
        list(sec.iter_submissions_zip(_make_zip([("README.txt", b"hi")])))

    # Nested path / directory traversal
    with pytest.raises(sec.EdgarError, match="nested or unsafe"):
        list(sec.iter_companyfacts_zip(_make_zip([("sub/CIK0000320193.json", apple_facts)])))

    # Directory entry
    with pytest.raises(sec.EdgarError, match="directory"):
        list(sec.iter_companyfacts_zip(_make_zip([("CIK0000320193/", b"")])))

    # Unsupported compression
    with pytest.raises(sec.EdgarError, match="compression"):
        list(sec.iter_companyfacts_zip(_make_zip([("CIK0000320193.json", apple_facts)], compression=zipfile.ZIP_BZIP2)))

    # Zero CIK
    with pytest.raises(sec.EdgarError, match="numeric CIK"):
        list(sec.iter_companyfacts_zip(_make_zip([("CIK0000000000.json", apple_facts)])))

    # Continuation inside companyfacts.zip
    with pytest.raises(sec.EdgarError, match="unexpected entry"):
        list(sec.iter_companyfacts_zip(_make_zip([("CIK0000320193-submissions-001.json", apple_facts)])))

    # Member exceeds max_member_bytes
    with pytest.raises(sec.EdgarError, match="max_member_bytes"):
        list(sec.iter_submissions_zip(_make_zip([("CIK0000320193.json", apple_sub)]), max_member_bytes=128))

    # Corrupt CRC inside ZIP
    stored = _make_zip([("CIK0000320193.json", apple_sub)], compression=zipfile.ZIP_STORED)
    corrupt = stored.replace(b"Apple Inc.", b"Apple Xnc.")
    with pytest.raises(sec.EdgarError, match="cannot be read"):
        list(sec.iter_submissions_zip(corrupt))

    # Member filename CIK disagrees with JSON body CIK
    with pytest.raises(sec.EdgarError, match="identity"):
        list(sec.iter_submissions_zip(_make_zip([("CIK0000789019.json", apple_sub)])))

    # Non-seekable stream refused
    class _NonSeekable(io.BytesIO):
        def seekable(self):
            return False

    with pytest.raises(sec.EdgarError, match="seekable"):
        list(sec.iter_submissions_zip(_NonSeekable(stored)))
