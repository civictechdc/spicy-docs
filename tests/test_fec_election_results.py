"""Publisher Senate rows preserve fusion, special terms, round zeros and source text."""

import hashlib
from pathlib import Path

import pytest

from spicy_docs.sources.fec.election_results import SENATE_2022, workbook_rows

FIXTURE = Path(__file__).parent / "fixtures/fec-results-2022-senate.xlsx"


def test_complete_native_senate_cells_keep_vote_distinctions():
    body = FIXTURE.read_bytes()
    rows = list(workbook_rows(body, sha256="sha256:" + hashlib.sha256(body).hexdigest(), cycle=2022))
    senate = {r["row"]: r["cells"] for r in rows if r["sheet"] == SENATE_2022}
    assert senate[3]["P"]["value"] == "942154"  # Alabama; independently checked printed page 19.
    assert senate[20]["AC"]["value"] == "0"  # Alaska elimination is an explicit zero.
    assert any(r.get("D", {}).get("value") == "S-Unexpired Term" for r in senate.values())
    assert any(r.get("T", {}).get("value") == "3320561" for r in senate.values())
    assert any(r.get("L", {}).get("value") == "Unopposed" for r in senate.values())
    assert any(r.get("L", {}).get("value") is None for r in senate.values())
    assert len(senate) == 658  # Fixed source fixture membership, not a future publication count.


def test_changed_bytes_and_unreviewed_edition_refuse():
    body = FIXTURE.read_bytes()
    with pytest.raises(ValueError, match="digest"):
        list(workbook_rows(body + b"changed", sha256="sha256:" + hashlib.sha256(body).hexdigest(), cycle=2022))
    with pytest.raises(ValueError, match="2022 layout"):
        list(workbook_rows(body, sha256="sha256:" + hashlib.sha256(body).hexdigest(), cycle=2024))
