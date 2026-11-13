"""Exact Senate summary replay, merged headers, notes and explicit refusals."""

import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.sources.historical_vetoes import SOURCE_URL, VetoTableError, read_veto_table

FIXTURES = Path(__file__).parent / "fixtures/historical_vetoes"
BODY = (FIXTURES / "vetoCounts-20261113.html").read_bytes()
SELECTION = json.loads((FIXTURES / "provenance.json").read_text())


def read(body=BODY, **kwargs):
    return read_veto_table(body, source_url=SOURCE_URL, observed_at=SELECTION["observed_at"], **kwargs)


def test_exact_capture_preserves_all_rows_headers_cells_notes_and_coordinates():
    table = read()
    assert table["source_sha256"] == SELECTION["response_sha256"]
    assert hashlib.sha256(BODY).hexdigest() == SELECTION["response_sha256"][7:]
    assert len(table["rows"]) == 47  # This dated publisher snapshot, not a parser floor.
    assert table["headers"][0][2]["attributes"]["colspan"] == "4"
    assert table["headers"][1][3]["text"] == "Overridden"
    grant = next(r for r in table["rows"] if "Ulysses" in r["cells"][0]["text"])
    assert grant["footnote_refs"] == ["3"]
    assert "not counted" in table["footnotes"]["3"]["text"]
    assert set(table["footnotes"]) == {"1", "2", "3", "4"}
    assert table["total"]["cells"][1]["text"] == ""
    assert table["rows"][0]["cells"][2]["text"] == "2\xa0"
    for row in [*table["rows"], table["total"]]:
        for cell in row["cells"]:
            assert BODY[cell["byte_start"] : cell["byte_end"]].decode() == cell["html"]


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        (b'colspan="4"', b'colspan="5"', "header spans"),
        (b">Overridden</th>", b">Sustained</th>", "categories"),
        (b'href="#3"', b'href="#99"', "footnote"),
        (b"<tfoot>", b"<tfoot><tr><td>extra</td></tr>", "total row"),
        (b"</table>", b"", "grouping|incomplete"),
        (b">President (Years)</th>", b">President</th>", "header"),
        (b">Overridden</th>", b">Overridden</th><td>Other</td>", "header"),
        (b'<td><a href="TrumpDJ2.htm">', b'<td colspan="2"><a href="TrumpDJ2.htm">', "merged cell"),
    ],
)
def test_changed_shape_refuses_whole(old, new, error):
    assert old in BODY
    with pytest.raises(VetoTableError, match=error):
        read(BODY.replace(old, new, 1))


def test_challenge_empty_wrong_identity_and_naive_date_do_not_become_zero_history():
    for body in (b"", b"<html><h1>Continue</h1></html>"):
        with pytest.raises(VetoTableError):
            read(body)
    with pytest.raises(VetoTableError, match="URL"):
        read_veto_table(BODY, source_url="https://example.org/", observed_at=SELECTION["observed_at"])
    with pytest.raises(VetoTableError, match="timezone"):
        read_veto_table(BODY, source_url=SOURCE_URL, observed_at="2026-11-13T12:00:00")
